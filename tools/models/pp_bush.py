# SPDX-License-Identifier: CC0-1.0
"""Sagebrush shrub. One mesh, two colours.

Woody trunks fork into thinner twigs until the wood disappears into a tuft
of small leaves. The branching is deterministic but uneven, from hashed
angles and lengths, so it does not fall into repeated whorls.

Forest is a darker green. Desert is the pale gray-green of the wild shrubs.

Run:
  flatpak run org.blender.Blender --background --python tools/models/pp_bush.py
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
TEX_SIZE = 128

VARIANTS = (
    ("forest", "bush_forest.png", (0.10, 0.24, 0.09), (0.16, 0.34, 0.12), (0.28, 0.42, 0.16)),
    ("desert", "bush_desert.png", (0.46, 0.48, 0.34), (0.58, 0.60, 0.44), (0.70, 0.70, 0.54)),
)

TARGET_HEIGHT_M = 1.55
TARGET_WIDTH_M = 1.9


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash_scalar(x: float, y: float = 0.0, z: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + z * 74.7) * 43758.5453)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def paint_leaf(name: str, dark, mid, tip) -> str:
    """Narrow sage leaf, three small teeth at the tip, transparent outside."""
    os.makedirs(TEX_DIR, exist_ok=True)
    size = TEX_SIZE
    img = bpy.data.images.new(name, size, size, alpha=True)
    buf = [0.0] * (size * size * 4)
    for y in range(size):
        v = y / (size - 1)
        row = y * size
        half = 0.06 + 0.16 * (v ** 0.85)
        # Three lobes at the tip: a wide center and two shoulders.
        if v > 0.72:
            lobe = abs((v - 0.72) / 0.28)
            centers = (0.5 - 0.16 * lobe, 0.5, 0.5 + 0.16 * lobe)
            half = 0.05 + 0.04 * (1.0 - lobe)
        else:
            centers = (0.5,)
        for x in range(size):
            u = x / (size - 1)
            inside = False
            for center in centers:
                if abs(u - center) < half and 0.06 < v < 0.98:
                    inside = True
                    break
            vein = abs(u - 0.5) < 0.018 and 0.12 < v < 0.8
            if inside:
                t = 0.35 + 0.65 * v
                c = (
                    dark[0] * (1 - t) + tip[0] * t,
                    dark[1] * (1 - t) + tip[1] * t,
                    dark[2] * (1 - t) + tip[2] * t,
                )
                if vein:
                    c = mid
                alpha = 1.0
            else:
                c = (0.0, 0.0, 0.0)
                alpha = 0.0
            i = (row + x) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = c[0], c[1], c[2], alpha
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    path = os.path.join(TEX_DIR, name)
    img.filepath_raw = path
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


def add_tube(bm, uv_layer, col_layer, p0, p1, r0, r1, color, sides=5) -> None:
    if (p1 - p0).length < 1e-4 or r0 < 0.0012:
        return
    tangent, bitan = frame(p1 - p0)
    rings = []
    for end, rad in ((p0, r0), (p1, max(r1, 0.0012))):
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


def add_leaflet(bm, uv_layer, col_layer, origin, along, facing, length) -> None:
    facing = facing.normalized()
    along = along - facing * along.dot(facing)
    if along.length < 1e-5:
        return
    along.normalize()
    side = facing.cross(along).normalized()
    width = length * 0.28
    steps = 6
    local = []
    for step in range(steps):
        angle = (step / steps) * math.tau
        px = math.sin(angle) * width
        py = -math.cos(angle) * length * 0.5
        if py > 0.0:
            px *= 0.55 + 0.45 * (1.0 - py / (length * 0.5))
        local.append(Vector((px, py, 0.0)))

    def world(point: Vector) -> Vector:
        return origin + side * point.x + along * point.y + facing * point.z * 0.01

    center = bm.verts.new(world(Vector((0.0, 0.0, 0.0))))
    verts = [bm.verts.new(world(point)) for point in local]
    uvs = {center: (0.5, 0.55)}
    for vert, point in zip(verts, local):
        uvs[vert] = (0.5 + point.x / (width * 2.4), 0.15 + (point.y / length + 0.5) * 0.8)
    for step in range(steps):
        nxt = verts[(step + 1) % steps]
        try:
            face = bm.faces.new((center, verts[step], nxt))
        except ValueError:
            continue
        if face.normal.dot(facing) < 0.0:
            face.normal_flip()
        face.material_index = 1
        for loop in face.loops:
            loop[uv_layer].uv = uvs[loop.vert]
            loop[col_layer] = (1.0, 1.0, 1.0, 1.0)


def add_tuft(bm, uv_layer, col_layer, tip: Vector, direction: Vector, seed: float, leaves: int | None = None) -> None:
    """A few leaves at the twig tip. A tall stack at one point reads as one blob."""
    outward = Vector((tip.x, tip.y, 0.0))
    if outward.length < 0.05:
        outward = Vector((direction.x, direction.y, 0.0))
    if outward.length < 0.02:
        outward = Vector((1.0, 0.0, 0.0))
    outward.normalize()
    count = leaves if leaves is not None else 3 + int(hash_scalar(seed, 1.7, 0.3) * 3)
    for i in range(count):
        h = hash_scalar(seed, i, 2.2)
        yaw = h * math.tau
        # Mostly up, tipped out, so a side view still sees the blade.
        lift = 0.45 + 0.4 * hash_scalar(seed, i, 4.0)
        aim = Vector((math.cos(yaw), math.sin(yaw), 0.0)) * (1.0 - lift) + Vector((0.0, 0.0, 1.0)) * lift
        aim = (aim + outward * 0.5).normalized()
        along = aim.cross(Vector((0.0, 0.0, 1.0)))
        if along.length < 0.1:
            along = aim.cross(Vector((1.0, 0.0, 0.0)))
        along.normalize()
        facing = (Vector((0.0, 0.0, 1.0)) * 0.55 + outward * 0.7 + aim * 0.45).normalized()
        offset = aim * (0.02 + 0.06 * hash_scalar(seed, i, 6.1))
        length = 0.078 + 0.04 * hash_scalar(seed, i, 8.0)
        add_leaflet(bm, uv_layer, col_layer, tip + offset, along, facing, length)


def grow(bm, uv_layer, col_layer, start, direction, radius, length, depth, seed) -> None:
    direction = direction.normalized()
    end = start + direction * length
    wood = 0.55 + 0.35 * min(depth / 5.0, 1.0)
    color = (0.22 * wood, 0.13 * wood, 0.07 * wood, 1.0)
    child_r = radius * (0.5 + 0.08 * hash_scalar(seed, depth, 5.5))
    # Below this the stick is gone. The tuft hides the tip.
    if radius >= 0.0016:
        sides = 5 if radius > 0.006 else 4
        add_tube(bm, uv_layer, col_layer, start, end, radius, max(child_r, 0.0012), color, sides=sides)
    stop = depth >= 6 or length < 0.045 or child_r < 0.0018
    if depth > 1 and hash_scalar(seed, depth, 3.3) < 0.18:
        stop = True
    if stop:
        add_tuft(bm, uv_layer, col_layer, end, direction, seed + 11.0)
        return
    children = 2 if hash_scalar(seed, depth, 1.1) < 0.72 else 3
    for i in range(children):
        h = hash_scalar(seed, depth, i + 0.5)
        spread = (i - (children - 1) / 2.0) * (0.85 + 0.45 * h)
        yaw = spread + (h - 0.5) * 0.8
        c, s = math.cos(yaw), math.sin(yaw)
        flat = Vector((direction.x, direction.y, 0.0))
        if flat.length < 0.08:
            flat = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        flat = Vector((flat.x * c - flat.y * s, flat.x * s + flat.y * c, 0.0))
        if flat.length < 1e-4:
            flat = Vector((1.0, 0.0, 0.0))
        flat.normalize()
        # Fork out, then keep some upward growth. Straight poles were the
        # old result of adding a big up vector to an already vertical stick.
        child_dir = (flat * (0.42 + 0.2 * h) + Vector((0.0, 0.0, 0.95))).normalized()
        grow(
            bm,
            uv_layer,
            col_layer,
            end,
            child_dir,
            child_r,
            length * (0.62 + 0.1 * hash_scalar(seed, i, 2.8)),
            depth + 1,
            seed + (i + 1) * 19.0 + depth,
        )


def build_plant() -> bpy.types.Object:
    clear_scene()
    mesh = bpy.data.meshes.new("pp_bush")
    obj = bpy.data.objects.new("pp_bush", mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    trunks = 7
    for i in range(trunks):
        ang = (i / trunks) * math.tau + 0.7 * hash_scalar(i, 0.4, 0.2)
        lean = 0.28 + 0.25 * hash_scalar(i, 1.3, 0.8)
        height_bias = 0.7 + 0.45 * hash_scalar(i, 2.1, 0.5)
        start = Vector((math.cos(ang) * 0.03, math.sin(ang) * 0.03, 0.0))
        direction = Vector((math.cos(ang) * lean, math.sin(ang) * lean, 1.0)).normalized()
        grow(
            bm,
            uv_layer,
            col_layer,
            start,
            direction,
            0.02 * (0.75 + 0.4 * hash_scalar(i, 4.0, 1.0)),
            0.32 * height_bias,
            0,
            3.0 + i * 8.0,
        )

    bm.to_mesh(mesh)
    bm.free()

    verts = mesh.vertices
    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    zs = [v.co.z for v in verts]
    width = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
    height = max(max(zs) - min(zs), 1e-6)
    # One scale keeps the taper. A wider horizontal scale turns twigs into logs.
    scale = TARGET_HEIGHT_M / height
    sxy = scale
    sz = scale
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    z0 = min(zs)
    for v in verts:
        v.co.x = (v.co.x - cx) * sxy
        v.co.y = (v.co.y - cy) * sxy
        v.co.z = (v.co.z - z0) * sz
    mesh.update()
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
    bsdf.inputs["Roughness"].default_value = 0.86
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    leaf = bpy.data.materials.new(name="Leaf")
    nodes = leaf.node_tree.nodes
    links = leaf.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
    tex.image.reload()
    tex.image.update()
    # A failed image must not paint the leaves white. The texture tints a
    # known green, and the alpha cuts the card.
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    bsdf.inputs["Roughness"].default_value = 0.55
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    for attr, value in (("blend_method", "CLIP"), ("alpha_threshold", 0.5), ("surface_render_method", "DITHERED")):
        if hasattr(leaf, attr):
            try:
                setattr(leaf, attr, value)
            except Exception as exc:
                print(f"material {attr}: {exc}")
    return stem, leaf


def export_gltf(obj: bpy.types.Object, variant: str, tex_name: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"pp_bush_{variant}.gltf")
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
        img["uri"] = f"../textures/{tex_name}"
        img["name"] = tex_name
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        mat["doubleSided"] = True
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        if mat.get("name") == "Leaf":
            mat["alphaMode"] = "MASK"
            mat["alphaCutoff"] = 0.5
            pbr["roughnessFactor"] = 0.55
        else:
            pbr["roughnessFactor"] = 0.86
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
        count = accessors[prim["indices"]]["count"] // 3
        tris += count
        print(f"  prim {doc['materials'][prim['material']]['name']} tris={count}")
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
        bg.inputs[0].default_value = (0.55, 0.62, 0.72, 1.0)
        bg.inputs[1].default_value = 0.85
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.0
    sun.data.color = (1.0, 0.9, 0.75)
    sun.rotation_euler = (math.radians(62), 0.0, math.radians(-30))
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    dist = max(span.x, span.z, span.y) * 3.1
    cam.data.type = "PERSP"
    cam.data.lens = 50
    # Slightly above, so the upward leaf faces are what the picture shows.
    cam.location = centre + Vector((span.x * 0.22, -dist * 0.72, span.z * 0.78))
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_start = 0.02
    cam.data.clip_end = dist * 8
    scene.camera = cam
    scene.render.film_transparent = False
    engines = ("CYCLES", "BLENDER_EEVEE", "BLENDER_EEVEE_NEXT")
    for eng in engines:
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 8
            if hasattr(scene, "eevee"):
                scene.eevee.taa_render_samples = 16
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    else:
        raise RuntimeError(f"no render engine could write {out_path}")
    for ob in (cam, sun):
        bpy.data.objects.remove(ob, do_unlink=True)
    for ob, was in previous:
        ob.hide_render = was


def main() -> int:
    paths = {}
    for _variant, tex_name, dark, mid, tip in VARIANTS:
        paths[tex_name] = paint_leaf(tex_name, dark, mid, tip)
    obj = build_plant()
    stem, _leaf = make_materials(paths["bush_forest.png"])
    obj.data.materials.append(stem)
    obj.data.materials.append(_leaf)

    copies = []
    for index, (variant, tex_name, _d, _m, _t) in enumerate(VARIANTS):
        # Swap the leaf image, export, then keep a copy for the sheet.
        leaf_mat = obj.data.materials[1]
        image = bpy.data.images.load(paths[tex_name], check_existing=True)
        for node in leaf_mat.node_tree.nodes:
            if node.type == "TEX_IMAGE":
                node.image = image
        path = export_gltf(obj, variant, tex_name)
        mins, size, tris = gltf_bounds(path)
        print(f"pp_bush_{variant} tris={tris} aabb_min={mins} aabb_size={size}")
        dup = obj.copy()
        dup.data = obj.data.copy()
        bpy.context.collection.objects.link(dup)
        dup.location.x = (index - 0.5) * (TARGET_WIDTH_M + 0.8)
        # The copy needs its own material image. data.copy shares materials
        # unless we assign a fresh leaf material.
        fresh_stem, fresh_leaf = make_materials(paths[tex_name])
        # Replacing the slots keeps the face material index. Clearing the
        # list resets every face to slot 0, which paints the leaves as wood.
        dup.data.materials[0] = fresh_stem
        dup.data.materials[1] = fresh_leaf
        copies.append(dup)
        render_view([dup], os.path.join(PREVIEW_DIR, f"pp_bush_{variant}.png"))

    obj.hide_render = True
    bpy.context.view_layer.update()
    render_view(copies, os.path.join(PREVIEW_DIR, "pp_bush_types.png"))
    # The open preview tab is the old shrub. Overwrite it with the forest sage.
    render_view([copies[0]], os.path.join(PREVIEW_DIR, "pp_bush_1.png"))
    print("PP_BUSH_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
