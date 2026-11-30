# SPDX-License-Identifier: CC0-1.0
"""One weathered boulder, three rock types.

The mesh is shared. Granite, sandstone, and basalt are separate albedo
textures. The granite grain is resampled from the stone pixels in
Quaternius ``Rocks_Diffuse.png`` (the green field is background, not stone).
Sandstone and basalt recolour that same grain.

Run:
  flatpak run org.blender.Blender --background --python tools/models/pp_boulder.py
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
ROCKS_TEX = os.path.join(
    ROOT,
    "godot",
    "assets",
    "third_party",
    "quaternius-stylized-nature",
    "textures",
    "Rocks_Diffuse.png",
)

TARGET_WIDTH_M = 2.7
TARGET_HEIGHT_M = 1.55
TEX_SIZE = 256
PREVIEW_GAP_M = 3.6

# (name, texture filename)
ROCK_TYPES = (
    ("granite", "boulder_granite.png"),
    ("sandstone", "boulder_sandstone.png"),
    ("basalt", "boulder_basalt.png"),
)


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash_scalar(x: float, y: float, z: float = 0.0) -> float:
    v = math.sin(x * 127.1 + y * 311.7 + z * 74.7) * 43758.5453
    return _fract(v)


def mix(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return tuple(a[i] * (1.0 - t) + b[i] * t for i in range(3))  # type: ignore[return-value]


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def stone_palette() -> list[tuple[float, float, float]]:
    """Stone colours from Rocks_Diffuse. Green pixels are the atlas background."""
    img = bpy.data.images.load(ROCKS_TEX, check_existing=True)
    w, h = img.size
    px = img.pixels[:]
    found: list[tuple[float, float, float]] = []
    step = 12
    for y in range(0, h, step):
        row = y * w
        for x in range(0, w, step):
            i = (row + x) * 4
            r, g, b = px[i], px[i + 1], px[i + 2]
            if g > r + 0.07 and g > b + 0.03:
                continue
            lum = (r + g + b) / 3.0
            if lum < 0.22 or lum > 0.78:
                continue
            found.append((r, g, b))
    if len(found) < 32:
        found = [
            (0.45, 0.46, 0.44),
            (0.38, 0.40, 0.39),
            (0.55, 0.54, 0.52),
            (0.33, 0.35, 0.34),
        ]
    print(f"stone_palette={len(found)}")
    return found


def paint_textures(palette: list[tuple[float, float, float]]) -> dict[str, str]:
    os.makedirs(TEX_DIR, exist_ok=True)
    n = len(palette)
    size = TEX_SIZE
    paths: dict[str, str] = {}

    def granite_at(x: int, y: int) -> tuple[float, float, float]:
        cell = 34
        cx, cy = x // cell, y // cell
        fx = (x % cell) / cell
        fy = (y % cell) / cell
        sx = fx * fx * (3.0 - 2.0 * fx)
        sy = fy * fy * (3.0 - 2.0 * fy)

        def pick(ix: int, iy: int) -> tuple[float, float, float]:
            return palette[int(hash_scalar(ix, iy, 1.7) * (n - 1)) % n]

        c0 = mix(pick(cx, cy), pick(cx + 1, cy), sx)
        c1 = mix(pick(cx, cy + 1), pick(cx + 1, cy + 1), sx)
        c = mix(c0, c1, sy)
        lum = (c[0] + c[1] + c[2]) / 3.0
        grey = (lum * 0.90, lum * 0.93, lum * 0.96)
        c = mix(c, grey, 0.62)
        if hash_scalar(x, y, 5.5) > 0.84:
            c = mix(c, palette[int(hash_scalar(x, y, 8.0) * (n - 1)) % n], 0.55)
        return c

    tans = (
        (0.64, 0.46, 0.28),
        (0.50, 0.34, 0.20),
        (0.74, 0.56, 0.36),
        (0.58, 0.40, 0.24),
        (0.68, 0.50, 0.32),
        (0.46, 0.31, 0.18),
    )

    def sandstone_at(x: int, y: int) -> tuple[float, float, float]:
        # Nearly level beds. A small wave keeps them from looking ruled.
        y2 = y + 1.2 * math.sin(x * 0.018 + 0.4)
        bands = 8.0
        by = (y2 / size) * bands
        bi = int(math.floor(by))
        base = tans[bi % len(tans)]
        grain = granite_at(x, y)
        c = mix(base, grain, 0.22)
        frac = by - math.floor(by)
        seam = max(0.0, 1.0 - frac / 0.14) ** 2
        return tuple(ch * (1.0 - 0.10 * seam) for ch in c)  # type: ignore[return-value]

    def basalt_at(x: int, y: int) -> tuple[float, float, float]:
        nse = hash_scalar(x * 0.17, y * 0.17, 2.2)
        base = 0.12 + 0.03 * nse
        cell = 36
        cx, cy = x // cell, y // cell
        light = 0.0
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                jx, jy = cx + ox, cy + oy
                if hash_scalar(jx, jy, 4.4) < 0.72:
                    continue
                px = (jx + 0.5 + (hash_scalar(jx, jy, 1.2) - 0.5) * 0.5) * cell
                py = (jy + 0.5 + (hash_scalar(jx, jy, 2.3) - 0.5) * 0.5) * cell
                radius = 2.4 + hash_scalar(jx, jy, 3.1) * 2.2
                dist = math.hypot(x - px, y - py) / radius
                if dist < 1.0:
                    light = max(light, (1.0 - dist) ** 2)
        base += light * 0.22
        return (base * 0.92, base * 0.95, base)

    painters = {
        "boulder_granite.png": granite_at,
        "boulder_sandstone.png": sandstone_at,
        "boulder_basalt.png": basalt_at,
    }
    for name, painter in painters.items():
        img = bpy.data.images.new(name, size, size, alpha=False)
        buf = [0.0] * (size * size * 4)
        for y in range(size):
            row = y * size
            for x in range(size):
                r, g, b = painter(x, y)
                i = (row + x) * 4
                buf[i] = r
                buf[i + 1] = g
                buf[i + 2] = b
                buf[i + 3] = 1.0
        img.pixels.foreach_set(buf)
        img.file_format = "PNG"
        path = os.path.join(TEX_DIR, name)
        img.filepath_raw = path
        img.save()
        paths[name] = path
        print(f"wrote {path}")
    return paths


def lump(p: Vector) -> float:
    x, y, z = p.x, p.y, p.z
    return (
        0.30 * math.sin(x * 1.55 + 0.6) * math.cos(y * 1.25 + z * 0.35)
        + 0.20 * math.sin(y * 1.15 - x * 0.45 + 1.2)
        + 0.16 * math.cos(z * 1.35 + x * 0.7)
        + 0.07 * math.sin((x + y) * 2.3 + 0.4)
    )


def build_mesh() -> bpy.types.Object:
    clear_scene()
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=1.0, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = "pp_boulder"
    obj.data.name = "pp_boulder"
    print(f"ico_polygons={len(obj.data.polygons)}")

    bm = bmesh.new()
    bm.from_mesh(obj.data)

    for v in bm.verts:
        n = v.co.normalized()
        v.co = v.co + n * lump(v.co)
        # A smooth bulge on one side. A hard cutoff at x = 0 left a vertical crease.
        bulge = 0.5 + 0.5 * math.tanh(v.co.x * 2.2)
        v.co.x *= 1.0 + 0.16 * bulge

    zs = [v.co.z for v in bm.verts]
    z_min, z_max = min(zs), max(zs)
    span = max(z_max - z_min, 1e-6)
    for v in bm.verts:
        t = (v.co.z - z_min) / span
        if t < 0.10:
            s = 1.10
        else:
            u = (t - 0.10) / 0.90
            s = 1.04 + (0.74 - 1.04) * (u ** 0.8)
        v.co.x *= s
        v.co.y *= s

    # Even topology. Flat joint cuts and a dissolve left ridges that
    # subdivision turned into eggshell cracks.
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))

    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    width = max(max(xs) - min(xs), max(ys) - min(ys))
    height = max(zs) - min(zs)
    sxy = TARGET_WIDTH_M / max(width, 1e-6)
    sz = TARGET_HEIGHT_M / max(height, 1e-6)
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    z0 = min(zs)
    for v in bm.verts:
        v.co.x = (v.co.x - cx) * sxy
        v.co.y = (v.co.y - cy) * sxy
        v.co.z = (v.co.z - z0) * sz

    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    # One subdivision plus smooth shading rounds the flat joints without
    # melting the silhouette. Level 1 turns each triangle into four.
    surf = obj.modifiers.new(name="Subsurf", type="SUBSURF")
    surf.levels = 1
    surf.render_levels = 1
    bpy.ops.object.modifier_apply(modifier=surf.name)
    z_floor = min(v.co.z for v in obj.data.vertices)
    for vert in obj.data.vertices:
        vert.co.z -= z_floor
    bpy.ops.object.shade_smooth()
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    print(f"triangles={sum(len(p.vertices) - 2 for p in obj.data.polygons)} verts={len(obj.data.vertices)}")
    return obj


def assign_uvs(obj: bpy.types.Object, rock_id: str) -> None:
    """Continuous UVs from position, so neighbouring faces do not jump.

    Sandstone beds run with height (Blender Z, glTF Y). A higher V scale
    packs thinner beds onto the boulder so it reads as a piece of a larger bed.
    """
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data
    # Keep U inside one tile. x = 0 used to land on the texture edge, and the
    # repeat wrapped there, which drew a vertical seam down the middle.
    xs = [v.co.x for v in mesh.vertices]
    x_min, x_max = min(xs), max(xs)
    span_x = max(x_max - x_min, 1e-6)
    v_scale = 1.35 if rock_id == "sandstone" else 0.45
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            u = 0.12 + (co.x - x_min) / span_x * 0.76
            uv_data[li].uv = (u, co.z * v_scale)


def paint_vertex_colors(obj: bpy.types.Object) -> None:
    mesh = obj.data
    for layer in list(mesh.color_attributes):
        if layer.name == "Col":
            mesh.color_attributes.remove(layer)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="POINT")
    zs = [v.co.z for v in mesh.vertices]
    z_min, z_max = min(zs), max(zs)
    span = max(z_max - z_min, 1e-6)
    for i, v in enumerate(mesh.vertices):
        t = (v.co.z - z_min) / span
        down = max(0.0, -v.normal.z)
        shade = 1.0 - 0.28 * down
        r = g = b = shade
        if t < 0.16:
            u = 1.0 - t / 0.16
            r *= 1.0 - 0.22 * u
            g *= 1.0 - 0.06 * u
            b *= 1.0 - 0.32 * u
        layer.data[i].color = (r, g, b, 1.0)


def make_material(image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Rock")
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()
    output = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    mult = nodes.new(type="ShaderNodeMixRGB")
    output.location = (480, 0)
    bsdf.location = (260, 0)
    mult.location = (40, 0)
    tex.location = (-220, 40)
    img = bpy.data.images.load(image_path, check_existing=True)
    tex.image = img
    tex.interpolation = "Linear"
    mult.blend_type = "MULTIPLY"
    mult.inputs["Fac"].default_value = 1.0
    links.new(tex.outputs["Color"], mult.inputs["Color1"])
    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"
    vc.location = (-180, -160)
    links.new(vc.outputs["Color"], mult.inputs["Color2"])
    links.new(mult.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    return mat


def assign_material(obj: bpy.types.Object, mat: bpy.types.Material) -> None:
    mesh = obj.data
    if mesh.materials:
        mesh.materials[0] = mat
    else:
        mesh.materials.append(mat)


def export_gltf(obj: bpy.types.Object, rock_id: str, tex_name: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"pp_boulder_{rock_id}.gltf")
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
        try:
            kw["export_colors"] = True
        except Exception:
            pass
        ret = bpy.ops.export_scene.gltf(**kw)
    if ret != {"FINISHED"}:
        print(f"export warning {rock_id}: {ret}", file=sys.stderr)
    patch_texture_uri(path, tex_name)
    return path


def patch_texture_uri(gltf_path: str, tex_name: str) -> None:
    with open(gltf_path, encoding="utf-8") as f:
        doc = json.load(f)
    uri = f"../textures/{tex_name}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(os.path.dirname(gltf_path), old)
            if os.path.isfile(stray) and os.path.abspath(stray).startswith(MODELS_DIR):
                try:
                    os.remove(stray)
                except OSError:
                    pass
        img["uri"] = uri
        img["name"] = tex_name
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.92
        mat["name"] = "Rock"
        mat["doubleSided"] = True
    with open(gltf_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def gltf_bounds(gltf_path: str) -> tuple[list[float], list[float], int]:
    with open(gltf_path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(gltf_path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    accessors = doc["accessors"]
    views = doc["bufferViews"]
    prim = doc["meshes"][0]["primitives"][0]
    acc = accessors[prim["attributes"]["POSITION"]]
    bv = views[acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    for i in range(acc["count"]):
        x, y, z = struct.unpack_from("<3f", blob, start + i * stride)
        mins[0] = min(mins[0], x)
        mins[1] = min(mins[1], y)
        mins[2] = min(mins[2], z)
        maxs[0] = max(maxs[0], x)
        maxs[1] = max(maxs[1], y)
        maxs[2] = max(maxs[2], z)
    size = [maxs[i] - mins[i] for i in range(3)]
    idx = accessors[prim["indices"]]
    tris = idx["count"] // 3
    return [round(v, 3) for v in mins], [round(v, 3) for v in size], tris


def world_bounds(objects: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for obj in objects:
        for v in obj.data.vertices:
            w = obj.matrix_world @ v.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    return mn, mx


def aim_camera(
    cam: bpy.types.Object, centre: Vector, mn: Vector, mx: Vector, margin: float, ortho: bool
) -> None:
    """Frame the bounds. The contact sheet uses an orthographic camera."""
    span = mx - mn
    if ortho:
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = max(span.x, span.z * 1.4) * margin
        dist = max(span.x, span.y, span.z) * 3.0
    else:
        cam.data.type = "PERSP"
        cam.data.lens = 50
        hfov = 2.0 * math.atan(18.0 / 50.0)
        vfov = 2.0 * math.atan(12.0 / 50.0)
        dist = max(
            (span.x * 0.5 * margin) / math.tan(hfov * 0.5),
            (span.z * 0.5 * margin) / math.tan(vfov * 0.5),
        )
    side = span.x * (0.08 if ortho else 0.28)
    lift = span.z * 0.9 + (2.4 if ortho else 0.55)
    cam.location = centre + Vector((side, -dist, lift))
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_start = 0.02
    cam.data.clip_end = dist * 12.0


def render_still(
    objects: list[bpy.types.Object],
    out_path: str,
    centre: Vector,
    mn: Vector,
    mx: Vector,
    ortho: bool = False,
) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    scene = bpy.context.scene
    scene.render.resolution_x = 1280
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
        bg.inputs[0].default_value = (0.16, 0.16, 0.17, 1.0)
        bg.inputs[1].default_value = 1.0

    bpy.ops.object.light_add(type="SUN", location=(4.0, -3.0, 6.0))
    sun = bpy.context.active_object
    sun.data.energy = 3.2
    sun.rotation_euler = (math.radians(48), math.radians(8), math.radians(28))
    bpy.ops.object.light_add(type="AREA", location=(-3.0, 2.0, 2.5))
    fill = bpy.context.active_object
    fill.data.energy = 180.0
    fill.data.size = 4.0

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    aim_camera(cam, centre, mn, mx, margin=1.22, ortho=ortho)
    scene.camera = cam
    print(f"frame {out_path} ortho={ortho} bounds=({mn.x:.2f},{mn.z:.2f})-({mx.x:.2f},{mx.z:.2f}) cam={tuple(round(c, 2) for c in cam.location)}")

    engines = ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES")
    for eng in engines:
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            if hasattr(scene, "eevee"):
                scene.eevee.taa_render_samples = 16
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {eng}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    else:
        raise RuntimeError(f"no render engine could write {out_path}")

    for ob in (cam, sun, fill):
        bpy.data.objects.remove(ob, do_unlink=True)


def main() -> int:
    if not os.path.isfile(ROCKS_TEX):
        print(f"missing {ROCKS_TEX}", file=sys.stderr)
        return 1
    palette = stone_palette()
    textures = paint_textures(palette)
    obj = build_mesh()
    paint_vertex_colors(obj)

    for rock_id, tex_name in ROCK_TYPES:
        assign_uvs(obj, rock_id)
        mat = make_material(textures[tex_name])
        assign_material(obj, mat)
        path = export_gltf(obj, rock_id, tex_name)
        mins, size, tris = gltf_bounds(path)
        print(f"{rock_id} tris={tris} aabb_min={mins} aabb_size={size} uri=../textures/{tex_name}")

    # Contact sheet and one close view of each type.
    copies: list[bpy.types.Object] = []
    for i, (rock_id, tex_name) in enumerate(ROCK_TYPES):
        dup = obj.copy()
        dup.data = obj.data.copy()
        dup.name = f"preview_{rock_id}"
        bpy.context.collection.objects.link(dup)
        dup.location.x = (i - 1) * PREVIEW_GAP_M
        assign_uvs(dup, rock_id)
        assign_material(dup, make_material(textures[tex_name]))
        copies.append(dup)
    obj.hide_render = True
    bpy.context.view_layer.update()
    for dup in copies:
        print(f"preview {dup.name} at {tuple(round(c, 2) for c in dup.matrix_world.translation)}")

    mn, mx = world_bounds(copies)
    centre = (mn + mx) * 0.5
    render_still(
        copies, os.path.join(PREVIEW_DIR, "pp_boulder_types.png"), centre, mn, mx, ortho=True
    )

    for dup, (rock_id, _) in zip(copies, ROCK_TYPES):
        for other in copies:
            other.hide_render = other is not dup
        mn, mx = world_bounds([dup])
        centre = (mn + mx) * 0.5
        render_still(copies, os.path.join(PREVIEW_DIR, f"pp_boulder_{rock_id}.png"), centre, mn, mx)

    print("PP_BOULDER_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
