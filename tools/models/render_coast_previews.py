# SPDX-License-Identifier: CC0-1.0
"""Render final 2x2 verification sheets for all Tidewater / Coast glTF models
plus a wind-blown flora family lineup sheet.

Imports the actual exported glTFs from `godot/assets/penguin-pass/models/`
so every preview is a 100% WYSIWYG check of geometry, textures, UVs, and COLOR_0.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/render_coast_previews.py"
"""

from __future__ import annotations

import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# (asset_id, kind)
# kind: "building" | "prop" | "boat" | "grass" | "tree" | "rock" | "massif"
COAST_ASSETS: list[tuple[str, str]] = [
    ("pp_beach_hut_b", "building"),
    ("pp_seawall", "prop"),
    ("pp_coast_quay_deck", "prop"),
    ("pp_boat_fishing", "boat"),
    ("pp_boat_skiff", "boat"),
    ("pp_dune_grass_b", "grass"),
    ("pp_dune_grass_c", "grass"),
    ("pp_marram_clump", "grass"),
    ("pp_marram_clump_b", "grass"),
    ("pp_coast_pine_a", "tree"),
    ("pp_coast_pine_b", "tree"),
    ("pp_coast_pine_c", "tree"),
    ("pp_coast_pine_d", "tree"),
    ("pp_coast_shade_1", "tree"),
    ("pp_coast_shade_2", "tree"),
    ("pp_coast_shade_3", "tree"),
    ("pp_cliff_coast_a", "rock"),
    ("pp_cliff_coast_b", "rock"),
    ("pp_headland_rock_a", "rock"),
    ("pp_headland_rock_b", "rock"),
    ("pp_sea_stack_a", "rock"),
    ("pp_massif_coast_headland", "massif"),
    ("pp_distant_isle", "massif"),
]


def hex_lin_rgba(h: int, alpha: float = 1.0) -> tuple[float, float, float, float]:
    def s2l(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r = ((h >> 16) & 0xFF) / 255.0
    g = ((h >> 8) & 0xFF) / 255.0
    b = (h & 0xFF) / 255.0
    return (s2l(r), s2l(g), s2l(b), alpha)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_flat_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.94
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    if alpha < 0.999:
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
        elif hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def setup_world_and_lights(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("CoastPreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0xD7E6EE)
        bg.inputs[1].default_value = 0.92
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48.0), math.radians(10.0), math.radians(-32.0))

    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.name = "_prev_fill"
    fill.data.energy = 0.95
    fill.data.color = (0.76, 0.88, 0.98)
    fill.rotation_euler = (math.radians(60.0), math.radians(-12.0), math.radians(145.0))


def import_gltf_mesh(asset_id: str) -> bpy.types.Object:
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    assert os.path.isfile(path), f"Missing glTF: {path}"
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    imported = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in imported if o.type == "MESH"]
    assert meshes, f"No mesh imported from {path}"
    if len(meshes) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for m in meshes:
            m.select_set(True)
        bpy.context.view_layer.objects.active = meshes[0]
        bpy.ops.object.join()
    obj = meshes[0]
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for o in imported:
        if o != obj and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)
    obj.name = asset_id
    return obj


def world_bounds(objs: list[bpy.types.Object], clip_z0: bool = False) -> tuple[Vector, Vector]:
    bpy.context.view_layer.update()
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for ob in objs:
        for v in ob.data.vertices:
            w = ob.matrix_world @ v.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    if clip_z0:
        mn.z = max(mn.z, 0.0)
    return mn, mx


def aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    fwd = (target - loc).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()


def add_ref_post(x: float, y: float, z: float = 0.0) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.055, depth=1.80, location=(x, y, z + 0.90))
    post = bpy.context.active_object
    post.name = "_prev_ref_post"
    post.data.materials.append(make_flat_mat("_PrevRefPost", (0.92, 0.24, 0.04, 1.0)))
    return post


def render_framed(
    scene: bpy.types.Scene,
    framed: list[bpy.types.Object],
    out_path: str,
    res_x: int,
    res_y: int,
    azim_deg: float,
    elev_deg: float,
    ortho: bool = False,
    clip_z0: bool = True,
    pad: float = 1.18,
) -> None:
    mn, mx = world_bounds(framed, clip_z0=clip_z0)
    centre = (mn + mx) * 0.5
    span = mx - mn
    radius = max(span.x, span.y, span.z, 0.5) * 0.5

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    az = math.radians(azim_deg)
    el = math.radians(elev_deg)
    dir_v = Vector((math.cos(el) * math.sin(az), -math.cos(el) * math.cos(az), math.sin(el)))

    if ortho:
        cam.data.type = "ORTHO"
        cam.data.sensor_fit = "HORIZONTAL"
        aspect = res_x / res_y
        # Approximate projected width & height from bounding box
        proj_w = abs(span.x * math.cos(az)) + abs(span.y * math.sin(az))
        proj_h = span.z * math.cos(el) + (abs(span.x * math.sin(az)) + abs(span.y * math.cos(az))) * math.sin(el)
        cam.data.ortho_scale = max(proj_w * pad, proj_h * pad * aspect)
        dist = radius * 6.0 + 10.0
    else:
        cam.data.type = "PERSP"
        cam.data.lens = 38.0
        dist = max(span.x, span.y, span.z * 1.25) * 1.68 + 0.6

    cam.data.clip_start = max(0.02, dist * 0.002)
    cam.data.clip_end = max(200.0, dist * 12.0)
    aim_camera(cam, centre + dir_v * dist, centre)
    scene.camera = cam
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)


def stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p, check_existing=False) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.empty(w * h * 4, dtype=np.float32)
        im.pixels.foreach_get(px)
        canvas[oy : oy + h, ox : ox + w, :] = px.reshape(h, w, 4)
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.14
    canvas[:, w - 2 : w + 2, :3] = 0.14
    out_img = bpy.data.images.new(os.path.basename(out_path), cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    for p in paths:
        if os.path.isfile(p):
            os.remove(p)


def render_asset_sheet(asset_id: str, kind: str) -> str:
    clear_scene()
    scene = bpy.context.scene
    setup_world_and_lights(scene)
    obj = import_gltf_mesh(asset_id)

    mn_all, mx_all = world_bounds([obj], clip_z0=False)
    mn_abv, mx_abv = world_bounds([obj], clip_z0=True)
    span_xy = max(mx_all.x - mn_all.x, mx_all.y - mn_all.y, 1.0)
    max_r = max(abs(mn_all.x), abs(mx_all.x), abs(mn_all.y), abs(mx_all.y), 0.5)
    plane_sz = max(span_xy * 12.0, 24.0)

    sand_mat = make_flat_mat("_PrevSand", hex_lin_rgba(0xC2A57A))
    sea_mat = make_flat_mat("_PrevSea", hex_lin_rgba(0x1E6F86))
    sea_glass_mat = make_flat_mat("_PrevSeaGlass", hex_lin_rgba(0x4AA8B0), alpha=0.40)
    rock_slope_mat = make_flat_mat("_PrevSlope", hex_lin_rgba(0x8A8176))
    floor_mat = sea_mat if kind in ("boat", "massif") else sand_mat

    pw, ph = 800, 500
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{asset_id}_{i}.png") for i in range(4)]

    # Ground plane at Z = 0
    bpy.ops.mesh.primitive_plane_add(size=plane_sz, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.data.materials.append(floor_mat)

    use_post = kind in ("building", "prop", "boat", "grass", "tree", "rock") and span_xy < 30.0
    post = add_ref_post(-(max_r + max(0.35, span_xy * 0.14)), 0.0, 0.0) if use_post else None
    framed_single = [obj] + ([post] if post and kind != "grass" else [])

    # Panel 0 (Top-Left): Hero Front 3/4 (+Y front for buildings/boats/massifs; -Y camera side for trees/rocks)
    front_az = 148.0 if kind in ("building", "boat", "massif") else 32.0
    front_el = 14.0 if kind == "massif" else (18.0 if kind == "tree" else 20.0)
    render_framed(scene, framed_single, tmps[0], pw, ph, front_az, front_el, ortho=False, clip_z0=True)

    # Panel 1 (Top-Right): Opposite Rear/Side 3/4
    render_framed(scene, framed_single, tmps[1], pw, ph, front_az + 148.0, front_el, ortho=False, clip_z0=True)

    # Panel 2 (Bottom-Left): 4-angle orthographic turntable on Z = 0
    if post:
        post.hide_render = True
    obj.hide_render = True
    pitch = span_xy * 1.18
    dups = []
    for idx, deg in enumerate((25.0, 115.0, 205.0, 295.0)):
        dup = obj.copy()
        dup.data = obj.data
        dup.name = f"_prev_turn_{idx}"
        bpy.context.collection.objects.link(dup)
        dup.location = ((idx - 1.5) * pitch, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(deg))
        dup.hide_render = False
        dups.append(dup)
    render_framed(scene, dups, tmps[2], pw, ph, 0.0, 16.0, ortho=True, clip_z0=True, pad=1.08)
    for dup in dups:
        bpy.data.objects.remove(dup, do_unlink=True)
    obj.hide_render = False
    if post:
        post.hide_render = False

    # Panel 3 (Bottom-Right): 35-deg slope check (terrestrial) OR translucent Z=0 waterline/buried check (boats/massifs)
    if kind in ("boat", "massif"):
        ground.data.materials[0] = sea_glass_mat
        render_framed(scene, [obj], tmps[3], pw, ph, front_az + 18.0, 12.0, ortho=False, clip_z0=False)
    else:
        ground.hide_render = True
        if post:
            post.hide_render = True
        ang = math.radians(35.0)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
        slope = bpy.context.active_object
        slope.name = "_prev_slope35"
        slab_t = max(2.0, span_xy * 0.45)
        slope_w = max(span_xy * 3.2, 6.0)
        slope.scale = (slope_w, slope_w, slab_t)
        slope.rotation_euler = (-ang, 0.0, 0.0)
        slope.location = (0.0, -math.sin(ang) * slab_t * 0.5, -math.cos(ang) * slab_t * 0.5)
        slope.data.materials.append(rock_slope_mat if kind == "rock" else sand_mat)
        render_framed(scene, [obj], tmps[3], pw, ph, 138.0, 14.0, ortho=False, clip_z0=False)
        bpy.data.objects.remove(slope, do_unlink=True)

    out_path = os.path.join(PREVIEW_DIR, f"{asset_id}_final.png")
    stitch_2x2(tmps, out_path)
    print(f"rendered {out_path}")
    return out_path


def render_wind_flora_lineup() -> str:
    """Line up all 4 wind-blown coastal pines, 3 shade trees, and 5 marram variants leaning +X together."""
    clear_scene()
    scene = bpy.context.scene
    setup_world_and_lights(scene)

    bpy.ops.mesh.primitive_plane_add(size=240.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(make_flat_mat("_LineupSand", hex_lin_rgba(0xC2A57A)))

    objs = []
    # Back row: 4 wind-blown coastal pines leaning +X
    pine_ids = ["pp_coast_pine_a", "pp_coast_pine_b", "pp_coast_pine_c", "pp_coast_pine_d"]
    for i, aid in enumerate(pine_ids):
        o = import_gltf_mesh(aid)
        o.location = (-24.0 + i * 9.5, 4.5, 0.0)
        objs.append(o)
    # Right side back row: 3 wind-sheared coastal shade trees leaning +X
    shade_ids = ["pp_coast_shade_1", "pp_coast_shade_2", "pp_coast_shade_3"]
    for i, aid in enumerate(shade_ids):
        o = import_gltf_mesh(aid)
        o.location = (16.5 + i * 10.0, 4.5, 0.0)
        objs.append(o)
    # Front row: all 5 dune grass / marram clump variants leaning +X (scaled 1.8x slightly? No, true 1:1 scale!)
    grass_ids = ["pp_dune_grass_a", "pp_dune_grass_b", "pp_dune_grass_c", "pp_marram_clump", "pp_marram_clump_b"]
    for i, aid in enumerate(grass_ids):
        o = import_gltf_mesh(aid)
        o.location = (-12.0 + i * 5.2, -5.0, 0.0)
        objs.append(o)
    # 1.8 m cyclist reference post in front center
    objs.append(add_ref_post(-16.0, -4.5, 0.0))

    out_path = os.path.join(PREVIEW_DIR, "pp_coast_wind_flora_lineup.png")
    render_framed(scene, objs, out_path, 1920, 720, azim_deg=0.0, elev_deg=11.0, ortho=True, clip_z0=True, pad=1.08)
    print(f"rendered {out_path}")
    return out_path


def main() -> int:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    only = set(sys.argv[sys.argv.index("--") + 1 :]) if "--" in sys.argv else set()
    for asset_id, kind in COAST_ASSETS:
        if only and asset_id not in only:
            continue
        render_asset_sheet(asset_id, kind)
    if not only or "lineup" in only:
        render_wind_flora_lineup()
    print("COAST_PREVIEWS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
