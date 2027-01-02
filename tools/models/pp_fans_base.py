# SPDX-License-Identifier: CC0-1.0
"""Shared paths, fabric material, manifest rows, and preview studio for the roadside fans.

`pp_people_base.py` and the `pp_fan_<name>.py` scripts import this (Blender 5.3).
The look and the mesh contract are in `docs/people-style.md`.
"""

from __future__ import annotations

import fcntl
import json
import math
import os
import sys

import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
MANIFEST_PATH = os.path.join(ROOT, "godot", "assets", "manifests", "cast.json")
TEX_NAME = "fan_fabric.png"
TEX_SIZE = 512
ROUGHNESS_MATTE = 0.96
TEX_MEAN_SRGB = 0.880  # Calibrates vertex colors against neutral fabric luma


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _fract(x: float) -> float:
    return x - math.floor(x)


def _hash2(x: int, y: int, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x, y = u * px, v * py
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    a = _hash2(x0, y0, seed)
    b = _hash2(x1, y0, seed)
    c = _hash2(x0, y1, seed)
    d = _hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val, amp, norm = 0.0, 0.5, 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 17.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def ensure_texture(force: bool = False) -> str:
    """Generate 512x512 seamless subtle neutral bright matte fabric/knit grain
    texture (`fan_fabric.png`) strictly within sRGB luma ~0.86..0.90."""
    os.makedirs(TEX_DIR, exist_ok=True)
    path = os.path.join(TEX_DIR, TEX_NAME)
    if not force and os.path.isfile(path):
        return path

    img = bpy.data.images.new(TEX_NAME, TEX_SIZE, TEX_SIZE, alpha=False)
    buf = [0.0] * (TEX_SIZE * TEX_SIZE * 4)
    lum_min, lum_max, lum_sum = 1.0, 0.0, 0.0

    for y in range(TEX_SIZE):
        v = y / TEX_SIZE
        # Subtle horizontal/vertical knit weave waves (seamless integer periods)
        weft = math.sin(v * 2.0 * math.pi * 64.0)
        for x in range(TEX_SIZE):
            u = x / TEX_SIZE
            warp = math.sin(u * 2.0 * math.pi * 64.0)
            weave = (warp * 0.5 + weft * 0.5) * 0.0055
            broad = _fbm(u, v, 4, 4, 2, 7.1)
            grain = _vnoise(u, v, 24, 24, 31.4)

            base = 0.880 + (broad - 0.5) * 0.022 + (grain - 0.5) * 0.010 + weave
            warm = (broad - 0.5) * 0.006
            r = clamp01(base + warm)
            g = clamp01(base + warm * 0.3)
            b = clamp01(base - warm * 0.45)
            lum = srgb_lum((r, g, b))
            lum_min = min(lum_min, lum)
            lum_max = max(lum_max, lum)
            lum_sum += lum
            i = (y * TEX_SIZE + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)

    avg = lum_sum / (TEX_SIZE * TEX_SIZE)
    assert 0.85 <= lum_min and lum_max <= 0.91, (
        f"{TEX_NAME}: sRGB luma [{lum_min:.4f}, {lum_max:.4f}] out of range"
    )
    img.pixels.foreach_set(buf)
    img.update()
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} ({TEX_SIZE}x{TEX_SIZE}, luma min={lum_min:.3f} avg={avg:.3f} max={lum_max:.3f})")
    return path


def make_fan_material(tex_path: str) -> bpy.types.Material:
    """Single matte opaque PBR material: `fan_fabric.png` multiplied by `COLOR_0`."""
    mat = bpy.data.materials.new(name="FanFabric")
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
    bsdf.inputs["Roughness"].default_value = ROUGHNESS_MATTE
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _uv_from_pos(p: Vector) -> tuple[float, float]:
    return (0.5 + p.x * 0.45 + p.y * 0.25, 0.5 + p.z * 0.45 + p.y * 0.15)


def upsert_manifest(entries: list[dict]) -> None:
    lock = open(f"{MANIFEST_PATH}.lock", "w")  # Fans may be built in parallel.
    fcntl.flock(lock, fcntl.LOCK_EX)
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = json.load(f)
    assets: list[dict] = manifest["assets"]
    by_id = {e["id"]: e for e in entries}
    seen: set[str] = set()
    for i, item in enumerate(assets):
        if item.get("id") in by_id:
            assets[i] = by_id[item["id"]]
            seen.add(item["id"])
    for e in entries:
        if e["id"] not in seen:
            assets.append(e)
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    os.remove(lock.name)
    lock.close()


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    fwd = (target - loc).normalized()
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()


def render_studio_scene(
    out_path: str,
    cam_loc: tuple[float, float, float],
    cam_target: tuple[float, float, float],
    width: int = 1200,
    height: int = 760,
    samples: int = 36,
) -> None:
    """Render what is in the scene on a studio floor at Z = 0."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("FanStudioWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.60, 0.75, 0.86, 1.0)
        bg.inputs[1].default_value = 0.85

    created: list[bpy.types.Object] = []
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), math.radians(8), math.radians(-30))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(5.0, -8.0, 4.2))
    fill = bpy.context.active_object
    fill.data.energy = 280.0
    fill.data.size = 9.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(65), 0.0, math.radians(28))
    created.append(fill)

    bpy.ops.object.light_add(type="AREA", location=(-3.5, 7.0, 3.8))
    rim = bpy.context.active_object
    rim.data.energy = 130.0
    rim.data.size = 7.0
    rim.data.color = (1.0, 0.95, 0.88)
    rim.rotation_euler = (math.radians(-62), 0.0, math.radians(160))
    created.append(rim)

    mat_floor = _make_simple_mat("StudioFloor", (0.36, 0.44, 0.32, 1.0))
    bpy.ops.mesh.primitive_plane_add(size=24.0, location=(0.0, 0.0, 0.0))
    fl = bpy.context.active_object
    fl.data.materials.append(mat_floor)
    created.append(fl)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 50.0
    _aim_camera(cam, Vector(cam_loc), Vector(cam_target))
    scene.camera = cam
    created.append(cam)

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = samples
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} ({width}x{height}) with {eng}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
