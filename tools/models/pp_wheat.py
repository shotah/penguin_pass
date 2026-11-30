# SPDX-License-Identifier: CC0-1.0
"""A wheat clump for a field. One mesh, ripe gold.

Stalks are thin and uneven. Each one ends in a single ear, two crossed
cards, not a stack of blades. A field is many copies of this clump.

Run:
  flatpak run org.blender.Blender --background --python tools/models/pp_wheat.py
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TEX_NAME = "wheat_ear.png"
TARGET_HEIGHT_M = 1.0


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash_scalar(x: float, y: float = 0.0, z: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + z * 74.7) * 43758.5453)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def paint_ear() -> str:
    """One ripe ear: a stem, a row of grains, and a few awns. Clear outside."""
    os.makedirs(TEX_DIR, exist_ok=True)
    w, h = 64, 192
    img = bpy.data.images.new(TEX_NAME, w, h, alpha=True)
    buf = [0.0] * (w * h * 4)
    dark = (0.45, 0.28, 0.06)
    gold = (0.78, 0.55, 0.12)
    pale = (0.90, 0.72, 0.28)
    for y in range(h):
        v = y / (h - 1)
        for x in range(w):
            u = x / (w - 1)
            dx = abs(u - 0.5)
            inside = False
            shade = gold
            if v < 0.14:
                inside = dx < 0.045
                shade = (0.40, 0.32, 0.10)
            elif v < 0.74:
                bulge = math.sin((v - 0.14) / 0.60 * math.pi)
                half = 0.05 + 0.20 * bulge
                grain = 0.5 + 0.5 * math.sin(v * 48.0)
                inside = dx < half * (0.82 + 0.18 * grain)
                t = bulge
                shade = (
                    dark[0] * (1 - t) + gold[0] * t,
                    dark[1] * (1 - t) + gold[1] * t,
                    dark[2] * (1 - t) + gold[2] * t,
                )
                if grain > 0.72 and dx < half * 0.7:
                    shade = pale
            else:
                # Five awns, thin, fanning from the top of the ear.
                along = (v - 0.74) / 0.26
                for i in range(5):
                    centre = 0.5 + (i - 2) * 0.07 * along
                    if abs(u - centre) < 0.012 and along < 0.96:
                        inside = True
                        shade = pale if i % 2 == 0 else gold
                        break
            i = (y * w + x) * 4
            if inside:
                buf[i : i + 4] = (shade[0], shade[1], shade[2], 1.0)
            else:
                buf[i : i + 4] = (0.0, 0.0, 0.0, 0.0)
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, TEX_NAME)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path}")
    return path


def frame(direction: Vector) -> tuple[Vector, Vector]:
    n = direction.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    tangent = n.cross(ref).normalized()
    bitan = n.cross(tangent).normalized()
    return tangent, bitan


def add_tube(bm, uv_layer, col_layer, p0, p1, r0, r1, color) -> None:
    if (p1 - p0).length < 1e-5 or r0 < 0.0004:
        return
    sides = 5
    tangent, bitan = frame(p1 - p0)
    rings = []
    for end, rad in ((p0, r0), (p1, max(r1, 0.0004))):
        ring = []
        for i in range(sides):
            angle = (i / sides) * math.tau
            ring.append(bm.verts.new(end + (tangent * math.cos(angle) + bitan * math.sin(angle)) * rad))
        rings.append(ring)
    for i in range(sides):
        j = (i + 1) % sides
        try:
            face = bm.faces.new((rings[0][i], rings[0][j], rings[1][j], rings[1][i]))
        except ValueError:
            continue
        face.material_index = 0
        for loop in face.loops:
            loop[uv_layer].uv = (0.5, 0.5)
            loop[col_layer] = color


def add_card(bm, uv_layer, col_layer, origin, up, right, width, height) -> None:
    up = up.normalized()
    right = right.normalized()
    corners = (
        origin - right * width * 0.5,
        origin + right * width * 0.5,
        origin + right * width * 0.5 + up * height,
        origin - right * width * 0.5 + up * height,
    )
    uvs = ((0.08, 0.02), (0.92, 0.02), (0.92, 0.98), (0.08, 0.98))
    verts = [bm.verts.new(corner) for corner in corners]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.material_index = 1
    for loop, uv in zip(face.loops, uvs):
        loop[uv_layer].uv = uv
        loop[col_layer] = (1.0, 1.0, 1.0, 1.0)


def add_stalk(bm, uv_layer, col_layer, origin, lean, height, seed) -> None:
    steps = 4
    direction = Vector((lean.x, lean.y, 1.0)).normalized()
    points = [origin.copy()]
    cursor = origin.copy()
    for step in range(steps):
        h = hash_scalar(seed, step, 1.4)
        sway = (h - 0.5) * 0.22 * ((step + 1) / steps)
        side = hash_scalar(seed, step, 2.8) * math.tau
        bend = Vector((math.cos(side) * sway, math.sin(side) * sway, 0.0))
        direction = (direction + bend).normalized()
        cursor = cursor + direction * (height / steps)
        points.append(cursor.copy())
    # Wide enough that the face shows gold. A hair-thin tube reads as a white line.
    radius = 0.014 * (0.85 + 0.3 * hash_scalar(seed, 3.0, 0.2))
    for step in range(steps):
        t = step / steps
        # Same ripe gold as the ear, a little deeper at the base so the sun does not bleach it.
        color = (
            0.55 + 0.18 * t,
            0.34 + 0.16 * t,
            0.07 + 0.04 * t,
            1.0,
        )
        r0 = radius * (1.0 - 0.45 * t)
        r1 = radius * (1.0 - 0.45 * (step + 1) / steps)
        add_tube(bm, uv_layer, col_layer, points[step], points[step + 1], r0, r1, color)
    tip = points[-1]
    up = (points[-1] - points[-2]).normalized()
    ear_h = height * (0.16 + 0.05 * hash_scalar(seed, 4.0, 0.6))
    ear_w = ear_h * 0.34
    right, _bitan = frame(up)
    twist = hash_scalar(seed, 5.0, 1.1) * math.tau
    c, s = math.cos(twist), math.sin(twist)
    axis = up
    right = Vector(
        (
            right.x * c - _bitan.x * s,
            right.y * c - _bitan.y * s,
            right.z * c - _bitan.z * s,
        )
    ).normalized()
    # Two cards, not a stack. The second is turned so the ear has a side.
    add_card(bm, uv_layer, col_layer, tip, up, right, ear_w, ear_h)
    add_card(bm, uv_layer, col_layer, tip, up, axis.cross(right).normalized(), ear_w * 0.85, ear_h)


def build_clump() -> bpy.types.Object:
    clear_scene()
    mesh = bpy.data.meshes.new("pp_wheat")
    obj = bpy.data.objects.new("pp_wheat", mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # A filled patch, not two bunches. A little shared lean, like one breeze.
    stalks = 6
    wind = Vector((0.08, 0.03, 0.0))
    for i in range(stalks):
        ang = (i / stalks) * math.tau + (hash_scalar(i, 0.3, 0.7) - 0.5) * 0.7
        rad = (0.06 + 0.40 * hash_scalar(i, 1.1, 0.4)) * (0.65 if i % 5 == 0 else 1.0)
        origin = Vector((math.cos(ang) * rad, math.sin(ang) * rad, 0.0))
        lean = wind + Vector(
            (
                (hash_scalar(i, 2.2, 0.5) - 0.5) * 0.1,
                (hash_scalar(i, 2.8, 0.9) - 0.5) * 0.1,
                0.0,
            )
        )
        height = 0.72 + 0.28 * hash_scalar(i, 3.3, 1.2)
        add_stalk(bm, uv_layer, col_layer, origin, lean, height, 2.0 + i * 5.0)

    bm.to_mesh(mesh)
    bm.free()

    verts = mesh.vertices
    zs = [v.co.z for v in verts]
    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    height = max(max(zs) - min(zs), 1e-6)
    scale = TARGET_HEIGHT_M / height
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    z0 = min(zs)
    for v in verts:
        v.co.x = (v.co.x - cx) * scale
        v.co.y = (v.co.y - cy) * scale
        v.co.z = (v.co.z - z0) * scale
    mesh.update()
    # Godot uses the first colour. A leftover white attribute was that colour,
    # so the ride drew white stalks while Blender previewed the gold.
    names = [attr.name for attr in mesh.color_attributes]
    for name in names:
        if name != "Col":
            mesh.color_attributes.remove(mesh.color_attributes[name])
    col = mesh.color_attributes.get("Col")
    if col is not None:
        mesh.color_attributes.active_color = col
        render = getattr(mesh.color_attributes, "active_render", None)
        if render is not None or hasattr(mesh.color_attributes, "active_render"):
            try:
                mesh.color_attributes.active_render = col
            except Exception as exc:
                print(f"active_render: {exc}")
    print(f"color attributes: {[attr.name for attr in mesh.color_attributes]}")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.shade_smooth()
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    print(f"triangles={tris}")
    return obj


def make_materials(image_path: str) -> tuple[bpy.types.Material, bpy.types.Material]:
    stem = bpy.data.materials.new(name="Stem")
    nodes = stem.node_tree.nodes
    links = stem.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"
    links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.8
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    ear = bpy.data.materials.new(name="Ear")
    nodes = ear.node_tree.nodes
    links = ear.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
    tex.image.reload()
    tex.image.update()
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = 0.6
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    for attr, value in (("blend_method", "CLIP"), ("alpha_threshold", 0.5), ("surface_render_method", "DITHERED")):
        if hasattr(ear, attr):
            try:
                setattr(ear, attr, value)
            except Exception as exc:
                print(f"material {attr}: {exc}")
    return stem, ear


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, "pp_wheat.gltf")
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
    )
    try:
        kw["export_vertex_color"] = "ACTIVE"
        ret = bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_vertex_color", None)
        ret = bpy.ops.export_scene.gltf(**kw)
    if ret != {"FINISHED"}:
        print(f"export warning {ret}", file=sys.stderr)
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = f"../textures/{TEX_NAME}"
        img["name"] = TEX_NAME
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        mat["doubleSided"] = True
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        if mat.get("name") == "Ear":
            mat["alphaMode"] = "MASK"
            mat["alphaCutoff"] = 0.5
            pbr["roughnessFactor"] = 0.6
        else:
            # Linear form of the ear's ripe gold. The exporter was writing a
            # white COLOR_0, which is the only vertex colour Godot uses.
            pbr["baseColorFactor"] = [0.571, 0.262, 0.013, 1.0]
            pbr["roughnessFactor"] = 0.8
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def gltf_bounds(path: str) -> tuple[list[float], list[float], int]:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    tris = 0
    for prim in doc["meshes"][0]["primitives"]:
        acc = accessors[prim["attributes"]["POSITION"]]
        bv = views[acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = bv.get("byteStride", 12)
        for i in range(acc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, start + i * stride)
            for axis, value in enumerate((x, y, z)):
                mins[axis] = min(mins[axis], value)
                maxs[axis] = max(maxs[axis], value)
        tris += accessors[prim["indices"]]["count"] // 3
        print(f"  prim {doc['materials'][prim['material']]['name']} tris={accessors[prim['indices']]['count'] // 3}")
    size = [maxs[i] - mins[i] for i in range(3)]
    return [round(v, 3) for v in mins], [round(v, 3) for v in size], tris


def render_view(objects, out_path: str) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.context.view_layer.update()
    shown = {id(ob) for ob in objects}
    previous = []
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        previous.append((ob, ob.hide_render))
        ob.hide_render = id(ob) not in shown
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for obj in objects:
        for v in obj.data.vertices:
            w = obj.matrix_world @ v.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn
    scene = bpy.context.scene
    scene.render.resolution_x = 1100
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    world = scene.world or bpy.data.worlds.new("Preview")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.62, 0.70, 0.78, 1.0)
        bg.inputs[1].default_value = 0.9
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.2
    sun.data.color = (1.0, 0.92, 0.75)
    sun.rotation_euler = (math.radians(55), 0.0, math.radians(-24))
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    dist = max(span.x, span.y, span.z) * 2.4
    cam.data.type = "PERSP"
    cam.data.lens = 50
    cam.location = centre + Vector((span.x * 0.15, -dist, span.z * 0.42))
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_start = 0.01
    cam.data.clip_end = dist * 8
    scene.camera = cam
    scene.render.film_transparent = False
    for eng in ("CYCLES", "BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 8
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    for ob in (cam, sun):
        bpy.data.objects.remove(ob, do_unlink=True)
    for ob, was in previous:
        ob.hide_render = was


def main() -> int:
    path = paint_ear()
    obj = build_clump()
    stem, ear = make_materials(path)
    obj.data.materials.append(stem)
    obj.data.materials.append(ear)
    gltf = export_gltf(obj)
    mins, size, tris = gltf_bounds(gltf)
    print(f"pp_wheat tris={tris} aabb_min={mins} aabb_size={size}")
    render_view([obj], os.path.join(PREVIEW_DIR, "pp_wheat.png"))

    # A loose patch, so the clump can be judged as a field. Not exported.
    copies = [obj]
    spots = (
        (0.42, 0.08, 0.4),
        (-0.40, 0.12, 1.1),
        (0.08, 0.38, 2.2),
        (0.46, 0.36, 0.7),
        (-0.36, 0.40, 1.8),
        (0.02, -0.34, 2.9),
    )
    for index, (x, y, yaw) in enumerate(spots):
        dup = obj.copy()
        bpy.context.collection.objects.link(dup)
        dup.location = Vector((x, y, 0.0))
        dup.rotation_euler = (0.0, 0.0, yaw)
        copies.append(dup)
    bpy.context.view_layer.update()
    render_view(copies, os.path.join(PREVIEW_DIR, "pp_wheat_field.png"))
    print("PP_WHEAT_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
