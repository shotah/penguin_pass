# SPDX-License-Identifier: CC0-1.0
"""Render 4-panel final verification sheets (`<id>_final.png`) for all Crater Bore / volcanic glTF models.

Imports each exported `.gltf` directly (testing the exact glTF file Godot loads:
vertex colors `COLOR_0`, shared external textures, buried skirts, and bounds)
and composites a 2x2 verification sheet in `tools/models/previews/<id>_final.png`:
  - Top-Left:     Front 3/4 on studio ground (Z=0) with 1.8 m rider-scale reference post
  - Top-Right:    Rear/side 3/4 (+145 deg yaw) on studio ground (Z=0)
  - Bottom-Left:  Translucent Z=0 datum plane revealing buried skirt / rootstock
  - Bottom-Right: 35-degree volcanic hillside slope-grounding test (or high grazing-sun
                  three-quarter silhouette for horizon-scale volcano massifs)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/render_volcanic_previews.py"
"""

from __future__ import annotations

import math
import os

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

MODELS = [
    ("pp_cinder_block_a", False, False),
    ("pp_cinder_block_b", False, False),
    ("pp_basalt_column_a", False, False),
    ("pp_basalt_column_b", False, False),
    ("pp_crater_rim_rock", False, False),
    ("pp_fumarole_vent", False, False),
    ("pp_cinder_scrub_a", False, False),
    ("pp_rim_cairn", False, False),
    ("pp_volcano_hero", True, False),
    ("pp_volcano_desert", True, True),
]


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for img in list(bpy.data.images):
        bpy.data.images.remove(img)


def import_gltf_mesh(asset_id: str) -> bpy.types.Object:
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    if not os.path.isfile(path):
        raise RuntimeError(f"Missing glTF {path}")
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new_objs = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if not new_objs:
        raise RuntimeError(f"No mesh imported from {path}")
    obj = new_objs[0]
    # Remove any extra empty parent wrappers while preserving world transform
    if obj.parent is not None:
        mw = obj.matrix_world.copy()
        par = obj.parent
        obj.parent = None
        obj.matrix_world = mw
        if par.type == "EMPTY":
            bpy.data.objects.remove(par, do_unlink=True)
    return obj


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.94
        if alpha < 1.0:
            bsdf.inputs["Alpha"].default_value = alpha
    return mat


def _add_scale_post(loc: tuple[float, float, float]) -> bpy.types.Object:
    """1.80 m bright orange cyclist-height reference post standing at Z = 0..1.80 m."""
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.06, depth=1.80, location=(loc[0], loc[1], 0.90))
    post = bpy.context.active_object
    post.name = "ScalePost"
    post.data.materials.append(_make_simple_mat("ScaleOrange", (0.95, 0.32, 0.05, 1.0)))
    return post


def _add_ground_plane(size: float, z: float, mat: bpy.types.Material, tilt_deg: float = 0.0) -> bpy.types.Object:
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0.0, 0.0, z))
    pl = bpy.context.active_object
    pl.rotation_euler = (0.0, math.radians(tilt_deg), 0.0)
    pl.data.materials.append(mat)
    return pl


def _render_panel(
    framed: list[bpy.types.Object],
    out_path: str,
    res_x: int,
    res_y: int,
    elev_factor: float,
    clip_below_z0: bool,
    cam_on_pos_y: bool,
    sun_yaw_deg: float,
    sky_rgba: tuple[float, float, float, float],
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
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("FinalSheetWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = sky_rgba
        bg.inputs[1].default_value = 0.90

    lights = []
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.1
    sun.data.color = (1.0, 0.93, 0.80)
    sun.rotation_euler = (math.radians(52), 0.0, math.radians(sun_yaw_deg))
    lights.append(sun)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.24
    proj_h = (span.z * 1.08 + span.y * elev_factor) * 1.28
    vis_h = width * res_y / res_x
    if vis_h < proj_h:
        width = proj_h * res_x / res_y
    cam.data.ortho_scale = max(width, 1.5)
    dist = max(span.x, span.y, span.z) * 2.4 + 12.0
    sign_y = 1.0 if cam_on_pos_y else -1.0
    cam.location = centre + Vector((0.0, sign_y * dist, dist * elev_factor))
    fwd = (centre - cam.location).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.clip_start = 0.05
    cam.data.clip_end = dist * 6.0
    scene.camera = cam
    lights.append(cam)

    bpy.ops.render.render(write_still=True)
    for ob in lights:
        bpy.data.objects.remove(ob, do_unlink=True)


def _load_png_array(path: str) -> np.ndarray:
    img = bpy.data.images.load(path)
    w, h = img.size
    arr = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(arr)
    bpy.data.images.remove(img)
    return arr.reshape((h, w, 4))


def _save_sheet(tl: np.ndarray, tr: np.ndarray, bl: np.ndarray, br: np.ndarray, out_path: str) -> None:
    # Blender pixel rows run bottom-to-top: bottom row is [bl | br], top row is [tl | tr]
    pad = 6
    h, w, _ = tl.shape
    vsep = np.full((h, pad, 4), (0.06, 0.07, 0.09, 1.0), dtype=np.float32)
    top = np.hstack([tl, vsep, tr])
    bot = np.hstack([bl, vsep, br])
    hsep = np.full((pad, top.shape[1], 4), (0.06, 0.07, 0.09, 1.0), dtype=np.float32)
    full = np.vstack([bot, hsep, top])

    fh, fw, _ = full.shape
    img = bpy.data.images.new(os.path.basename(out_path), width=fw, height=fh, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(full.ravel())
    img.filepath_raw = out_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def render_final_sheet(asset_id: str, is_horizon: bool, is_desert: bool) -> str:
    clear_scene()
    base_obj = import_gltf_mesh(asset_id)
    base_obj.hide_render = True

    pw, ph = 640, 440
    tmp_paths = [os.path.join(PREVIEW_DIR, f"_tmp_{asset_id}_p{i}.png") for i in range(4)]

    above_r = max(
        (math.hypot(v.co.x, v.co.y) for v in base_obj.data.vertices if v.co.z >= -0.05),
        default=2.0,
    )
    floor_size = max(above_r * 10.0, 24.0)
    floor_rgba = (0.45, 0.28, 0.16, 1.0) if is_desert else (0.10, 0.09, 0.095, 1.0)
    sky_rgba = (0.64, 0.72, 0.80, 1.0) if is_desert else (0.56, 0.64, 0.72, 1.0)

    # Horizon volcanoes have their breached hero front on +Y; smaller props face -Y
    cam_pos_y = is_horizon
    sun_front = 128.0 if is_horizon else -38.0
    sun_side = 42.0 if is_horizon else -125.0

    def make_dup(name: str, yaw_deg: float) -> bpy.types.Object:
        dup = base_obj.copy()
        dup.data = base_obj.data.copy()
        dup.name = name
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        dup.location = (0.0, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        return dup

    # Panel 0 (Top-Left): Front 3/4 + 1.8 m scale post (for roadside/landmark props)
    p0_main = make_dup("p0", -16.0)
    p0_objs = [p0_main]
    if not is_horizon:
        p0_objs.append(_add_scale_post((-(above_r + 0.65), -0.4, 0.0)))
    g0 = _add_ground_plane(floor_size, 0.0, _make_simple_mat("Floor0", floor_rgba))
    _render_panel(p0_objs, tmp_paths[0], pw, ph, 0.24, True, cam_pos_y, sun_front, sky_rgba)
    for o in p0_objs + [g0]:
        bpy.data.objects.remove(o, do_unlink=True)

    # Panel 1 (Top-Right): Rear / alternate 3/4 (+140 deg yaw)
    p1_main = make_dup("p1", 140.0)
    g1 = _add_ground_plane(floor_size, 0.0, _make_simple_mat("Floor1", floor_rgba))
    _render_panel([p1_main], tmp_paths[1], pw, ph, 0.24, True, cam_pos_y, sun_front, sky_rgba)
    for o in [p1_main, g1]:
        bpy.data.objects.remove(o, do_unlink=True)

    # Panel 2 (Bottom-Left): Translucent Z=0 datum plane revealing buried bedrock skirt / roots
    p2_main = make_dup("p2", -32.0)
    g2 = _add_ground_plane(
        floor_size * 0.45,
        0.0,
        _make_simple_mat("DatumPlane", (0.20, 0.56, 0.72, 1.0), alpha=0.35),
    )
    _render_panel([p2_main], tmp_paths[2], pw, ph, 0.16, False, cam_pos_y, sun_front, sky_rgba)
    for o in [p2_main, g2]:
        bpy.data.objects.remove(o, do_unlink=True)

    # Panel 3 (Bottom-Right): 35-degree hillside slope grounding test (or high grazing-sun aerial for volcanoes)
    if is_horizon:
        p3_main = make_dup("p3", 38.0)
        g3 = _add_ground_plane(floor_size, 0.0, _make_simple_mat("Floor3", floor_rgba))
        _render_panel([p3_main], tmp_paths[3], pw, ph, 0.55, True, cam_pos_y, sun_side, sky_rgba)
        for o in [p3_main, g3]:
            bpy.data.objects.remove(o, do_unlink=True)
    else:
        p3_main = make_dup("p3", 22.0)
        g3 = _add_ground_plane(floor_size, 0.0, _make_simple_mat("Slope35", floor_rgba), tilt_deg=35.0)
        _render_panel([p3_main], tmp_paths[3], pw, ph, 0.20, False, cam_pos_y, sun_front, sky_rgba)
        for o in [p3_main, g3]:
            bpy.data.objects.remove(o, do_unlink=True)

    out_path = os.path.join(PREVIEW_DIR, f"{asset_id}_final.png")
    imgs = [_load_png_array(p) for p in tmp_paths]
    _save_sheet(imgs[0], imgs[1], imgs[2], imgs[3], out_path)
    for p in tmp_paths:
        if os.path.isfile(p):
            os.remove(p)
    return out_path


def main() -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for asset_id, is_horizon, is_desert in MODELS:
        out = render_final_sheet(asset_id, is_horizon, is_desert)
        print(f"rendered {out}")


if __name__ == "__main__":
    main()
