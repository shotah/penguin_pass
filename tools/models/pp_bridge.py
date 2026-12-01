# SPDX-License-Identifier: CC0-1.0
"""A short stone-arch bridge with a wooden deck.

Small enough for one stream crossing. The deck is planks the bike would
roll over. Stone parapets sit outside a 6.4 m roadway. Not placed on a course.

The span runs along Blender Y, which is glTF Z. Width is X. The lowest stone
is Z = 0. The plank top is the riding surface.

Run:
  flatpak run org.blender.Blender --background --python tools/models/pp_bridge.py
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# Riding surface. The arch hangs below it, down to Z = 0.
DECK_Z = 2.15
# The parapet starts below the planks so the stone face covers their ends.
WALL_BASE = DECK_Z - 0.14
SPAN_HALF = 5.8
ROAD_HALF = 3.2
WALL = 0.5
ARCH_HALF = 4.4
ARCH_RISE = 1.65
# One merlon is one stone. The course is the merlon's height.
BLOCK_W = 0.55
BLOCK_H = 0.32


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def paint(name: str, width: int, height: int, pixel) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(name, width, height, alpha=False)
    buf = [0.0] * (width * height * 4)
    for y in range(height):
        for x in range(width):
            c = pixel(x / (width - 1), y / (height - 1), x, y)
            i = (y * width + x) * 4
            buf[i : i + 4] = (c[0], c[1], c[2], 1.0)
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, name)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path}")
    return path


def paint_plank() -> str:
    """Deep oak, worn in the middle, darker at the seams."""

    def pixel(u, v, _x, _y):
        seam = min(v, 1.0 - v)
        grain = 0.5 + 0.5 * math.sin(u * 46.0 + v * 3.0)
        knot = math.exp(-((u - 0.35) ** 2) / 0.01 - ((v - 0.45) ** 2) / 0.08)
        dark = (0.22, 0.09, 0.035)
        oak = (0.42, 0.20, 0.07)
        worn = (0.55, 0.30, 0.11)
        t = 0.35 + 0.65 * seam
        c = tuple(dark[i] * (1 - t) + oak[i] * t for i in range(3))
        c = tuple(c[i] * (0.86 + 0.18 * grain) for i in range(3))
        c = tuple(c[i] * (1 - 0.35 * knot) + worn[i] * 0.35 * knot for i in range(3))
        return c

    return paint("bridge_plank.png", 128, 64, pixel)


def paint_stone() -> str:
    """Chiselled granite. Four stones across and four courses, each one different."""

    def block_face(uu: float, vv: float, salt: float, mossy: float) -> tuple[float, float, float]:
        edge = min(uu, 1.0 - uu, vv, 1.0 - vv)
        if edge < 0.04:
            # Mortar holds a little moss.
            return (0.10 + 0.04 * mossy, 0.12 + 0.08 * mossy, 0.09)
        bevel = max(0.0, min(1.0, (edge - 0.04) / 0.10))
        light = (1.0 - uu) * 0.5 + vv * 0.5
        face = 0.26 + 0.12 * light
        face += (bevel - 1.0) * 0.14
        cloud = 0.5 + 0.5 * math.sin((uu + salt) * 8.0) * math.sin((vv - salt) * 6.0)
        face += (cloud - 0.5) * 0.05
        strokes = (
            (0.15 + salt * 0.2, 0.7, 0.35),
            (0.5, 0.35 + salt * 0.1, -0.5),
            (0.28, 0.22, 0.15 + salt),
        )
        for i, (ox, oy, ang) in enumerate(strokes):
            along = (uu - ox) * math.cos(ang) + (vv - oy) * math.sin(ang)
            across = abs(-(uu - ox) * math.sin(ang) + (vv - oy) * math.cos(ang))
            if 0.0 < along < 0.5 and across < 0.02:
                face -= 0.06 * (1.0 - across / 0.02)
        # Moss sits in the lower mortar and as a soft stain, not a sticker.
        moss = max(0.0, 0.18 - vv) * (0.45 + mossy)
        if mossy > 0.55:
            stain = math.sin(uu * 13.0 + salt * 8.0) * math.sin(vv * 9.0 - salt * 5.0)
            if stain > 0.25 and vv < 0.62:
                moss = max(moss, min(0.75, (stain - 0.25) * 1.6))
        face = max(0.12, min(0.48, face))
        grey = (face * 0.92, face * 0.94, face * 0.97)
        green = (0.12, 0.22, 0.10)
        return tuple(grey[i] * (1.0 - moss) + green[i] * moss for i in range(3))

    def pixel(u, v, _x, _y):
        cu = min(3, int(u * 4.0))
        cv = min(3, int(v * 4.0))
        uu = (u * 4.0) % 1.0
        vv = (v * 4.0) % 1.0
        # Running bond on alternate courses.
        if cv % 2 == 1:
            uu = (uu + 0.5) % 1.0
        salt = (cu * 0.17 + cv * 0.11) % 1.0
        mossy = 0.15 + (0.85 if (cu + cv) % 3 == 0 else 0.0) + (0.4 if cv == 0 else 0.0)
        return block_face(uu, vv, salt, min(1.0, mossy))

    return paint("bridge_stone.png", 512, 512, pixel)


def add_box(bm, uv, origin, size, material, uv_scale) -> None:
    """Axis-aligned box. origin is the minimum corner. size is (x, y, z)."""
    x0, y0, z0 = origin
    sx, sy, sz = size
    corners = [
        (x0, y0, z0),
        (x0 + sx, y0, z0),
        (x0 + sx, y0 + sy, z0),
        (x0, y0 + sy, z0),
        (x0, y0, z0 + sz),
        (x0 + sx, y0, z0 + sz),
        (x0 + sx, y0 + sy, z0 + sz),
        (x0, y0 + sy, z0 + sz),
    ]
    verts = [bm.verts.new(c) for c in corners]
    faces = (
        (0, 1, 2, 3),
        (4, 7, 6, 5),
        (0, 4, 5, 1),
        (1, 5, 6, 2),
        (2, 6, 7, 3),
        (3, 7, 4, 0),
    )
    # U along the longer horizontal edge, V up the face.
    for a, b, c, d in faces:
        try:
            face = bm.faces.new((verts[a], verts[b], verts[c], verts[d]))
        except ValueError:
            continue
        face.material_index = material
        pts = [corners[i] for i in (a, b, c, d)]
        for loop, p in zip(face.loops, pts):
            if material == 0:
                loop[uv].uv = stone_uv(pts, p)
            else:
                loop[uv].uv = ((p[0] + p[1]) * uv_scale[0], p[2] * uv_scale[1])


def arch_z(y: float, lift: float) -> float:
    t = max(-1.0, min(1.0, y / ARCH_HALF))
    return lift + ARCH_RISE * (1.0 - t * t)


def stone_uv(pts, p) -> tuple[float, float]:
    """Length uses the merlon's 0.55 m. Width uses the wall's 0.5 m thickness."""
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    zs = [q[2] for q in pts]
    dx = max(xs) - min(xs)
    dy = max(ys) - min(ys)
    dz = max(zs) - min(zs)
    # Four different stones across the sheet, four courses up.
    if dz < 0.02:
        # Top of a block: length along the bridge, width through the wall.
        return ((p[1] - min(ys)) / (BLOCK_W * 4.0), (p[0] - min(xs)) / (WALL * 4.0))
    if dx > dy:
        # End of a merlon. One stone across the wall thickness, varied by which turret.
        cell_u = int(round(min(ys) / BLOCK_W)) % 4
        cell_v = int(abs(min(ys)) * 2.0) % 4
        u = cell_u / 4.0 + (p[0] - min(xs)) / (WALL * 4.0)
        v = cell_v / 4.0 + (p[2] - min(zs)) / (BLOCK_H * 4.0)
        return (u, v)
    return (p[1] / (BLOCK_W * 4.0), p[2] / (BLOCK_H * 4.0))


def add_quad(bm, uv, corners) -> None:
    verts = [bm.verts.new(p) for p in corners]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.material_index = 0
    for loop, p in zip(face.loops, corners):
        loop[uv].uv = stone_uv(corners, p)


def add_arch(bm, uv) -> None:
    """One shallow arch. Stone fills from the curve up to the deck."""
    steps = 20
    sides = (
        (-ROAD_HALF - WALL, -ROAD_HALF),
        (ROAD_HALF, ROAD_HALF + WALL),
    )
    ys = [-ARCH_HALF + (2 * ARCH_HALF) * i / steps for i in range(steps + 1)]
    for i in range(steps):
        y_a, y_b = ys[i], ys[i + 1]
        z_a, z_b = arch_z(y_a, 0.0), arch_z(y_b, 0.0)
        for x0, x1 in sides:
            # Outer face, inner face, and the curved underside of the wall.
            add_quad(bm, uv, (
                (x0, y_a, z_a), (x0, y_b, z_b), (x0, y_b, WALL_BASE), (x0, y_a, WALL_BASE),
            ))
            add_quad(bm, uv, (
                (x1, y_b, z_b), (x1, y_a, z_a), (x1, y_a, WALL_BASE), (x1, y_b, WALL_BASE),
            ))
            add_quad(bm, uv, (
                (x0, y_a, z_a), (x1, y_a, z_a), (x1, y_b, z_b), (x0, y_b, z_b),
            ))
        # Barrel soffit across the roadway, facing down into the opening.
        add_quad(bm, uv, (
            (-ROAD_HALF, y_b, z_b),
            (ROAD_HALF, y_b, z_b),
            (ROAD_HALF, y_a, z_a),
            (-ROAD_HALF, y_a, z_a),
        ))


def add_abutments(bm, uv) -> None:
    for sign in (-1.0, 1.0):
        y0 = sign * ARCH_HALF
        y1 = sign * SPAN_HALF
        if y1 < y0:
            y0, y1 = y1, y0
        add_box(
            bm,
            uv,
            ( -ROAD_HALF - WALL, y0, 0.0),
            # Meets the parapet below the planks, so the deck gaps cannot cut the face.
            ( (ROAD_HALF + WALL) * 2, y1 - y0, WALL_BASE),
            0,
            (0.12, 0.35),
        )


def add_planks(bm, uv) -> None:
    y = -SPAN_HALF + 0.12
    index = 0
    while y < SPAN_HALF - 0.18:
        depth = 0.22 + (index % 3) * 0.02
        # A slight rise on every other plank so the seam catches the light.
        lift = 0.018 if index % 2 else 0.0
        add_box(
            bm,
            uv,
            # Tuck the ends into the walls so the deck does not leave a slot.
            (-ROAD_HALF - 0.04, y, DECK_Z - 0.09 + lift),
            (ROAD_HALF * 2 + 0.08, depth, 0.09),
            1,
            (0.35, 2.2),
        )
        y += depth + 0.055
        index += 1


def add_parapets(bm, uv) -> None:
    base = WALL_BASE
    wall_top = DECK_Z + 0.92
    for sign in (-1.0, 1.0):
        x0 = sign * ROAD_HALF
        if sign < 0:
            x0 -= WALL
        add_box(
            bm,
            uv,
            (x0, -SPAN_HALF, base),
            (WALL, SPAN_HALF * 2, wall_top - base),
            0,
            (0.14, 0.4),
        )
        # A heavier coping, then a few short merlons. Castle, not a toy fort.
        cap_x = x0 - 0.06 if sign > 0 else x0
        add_box(
            bm,
            uv,
            (cap_x if sign < 0 else x0 - 0.06, -SPAN_HALF, wall_top),
            (WALL + 0.06, SPAN_HALF * 2, 0.12),
            0,
            (0.14, 0.4),
        )
        # Pitch is two stones: one merlon, one opening, so the blocks line up.
        merlon_y = -math.floor(SPAN_HALF / BLOCK_W) * BLOCK_W
        while merlon_y < SPAN_HALF - BLOCK_W:
            add_box(
                bm,
                uv,
                (x0, merlon_y, wall_top + 0.12),
                (WALL, BLOCK_W, BLOCK_H),
                0,
                (0.14, 0.4),
            )
            merlon_y += BLOCK_W * 2.0


def build() -> bpy.types.Object:
    clear_scene()
    mesh = bpy.data.meshes.new("pp_bridge")
    obj = bpy.data.objects.new("pp_bridge", mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    add_arch(bm, uv)
    add_abutments(bm, uv)
    add_planks(bm, uv)
    add_parapets(bm, uv)
    # Quads were wound into the stone. Godot culls that side, so the face
    # toward the road and the plank tops never appeared.
    bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    for attr_name in [attr.name for attr in mesh.color_attributes]:
        mesh.color_attributes.remove(mesh.color_attributes[attr_name])
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    print(f"triangles={tris} deck_z={DECK_Z}")
    return obj


def make_material(name: str, image_path: str, roughness: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
    tex.image.reload()
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, "pp_bridge.gltf")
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
        export_vertex_color="NONE",
    )
    try:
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
        name = img.get("name") or "bridge_stone.png"
        if "plank" in name:
            name = "bridge_plank.png"
        elif not name.endswith(".png"):
            name = "bridge_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["roughnessFactor"] = 0.86 if mat.get("name") == "Stone" else 0.72
        for prim in doc["meshes"][0]["primitives"]:
            prim["attributes"].pop("COLOR_0", None)
            prim["attributes"].pop("COLOR_1", None)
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
        print(f"  prim {doc['materials'][prim['material']]['name']} tris={count} color={'COLOR_0' in prim['attributes']}")
    size = [maxs[i] - mins[i] for i in range(3)]
    return [round(v, 3) for v in mins], [round(v, 3) for v in size], tris


def render_view(obj, out_path: str) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.context.view_layer.update()
    mn = [math.inf] * 3
    mx = [-math.inf] * 3
    for v in obj.data.vertices:
        for i in range(3):
            mn[i] = min(mn[i], v.co[i])
            mx[i] = max(mx[i], v.co[i])
    from mathutils import Vector

    centre = Vector(((mn[i] + mx[i]) * 0.5 for i in range(3)))
    span = Vector((mx[i] - mn[i] for i in range(3)))
    scene = bpy.context.scene
    scene.render.resolution_x = 1100
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    world = scene.world or bpy.data.worlds.new("Preview")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.55, 0.62, 0.70, 1.0)
        bg.inputs[1].default_value = 0.85
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.4
    sun.data.color = (1.0, 0.93, 0.82)
    sun.rotation_euler = (math.radians(52), 0.0, math.radians(28))
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    dist = max(span.x, span.y) * 1.55
    cam.data.lens = 38
    # Whole arch in frame, deck still visible.
    cam.location = centre + Vector((dist * 0.62, -span.y * 0.95, span.z * 0.55))
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_start = 0.05
    cam.data.clip_end = dist * 8
    scene.camera = cam
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 16
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def main() -> int:
    stone = paint_stone()
    plank = paint_plank()
    obj = build()
    obj.data.materials.append(make_material("Stone", stone, 0.86))
    obj.data.materials.append(make_material("Plank", plank, 0.72))
    path = export_gltf(obj)
    mins, size, tris = gltf_bounds(path)
    print(f"pp_bridge tris={tris} aabb_min={mins} aabb_size={size} deck_z={DECK_Z}")
    render_view(obj, os.path.join(PREVIEW_DIR, "pp_bridge.png"))
    print("PP_BRIDGE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
