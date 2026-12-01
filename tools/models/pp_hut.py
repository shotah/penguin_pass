# SPDX-License-Identifier: CC0-1.0
"""Small alpine refuge hut beside the road.

Stone walls, timber door and roof, gable with chimney. Origin at ground
centre, lowest stone Z = 0. Door on Blender +Y.

Run:
  flatpak run org.blender.Blender --background --python tools/models/pp_hut.py
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# Footprint outer (metres).
X0, X1 = -2.1, 2.1
Y0, Y1 = -1.6, 1.7
WALL = 0.38
EAVES = 2.35
RIDGE_Z = 4.05
RIDGE_Y = (Y0 + Y1) * 0.5
OVERHANG = 0.4

XI0, XI1 = X0 + WALL, X1 - WALL
YI0, YI1 = Y0 + WALL, Y1 - WALL

DOOR_W = 1.05
DOOR_H = 1.9
DOOR_X0, DOOR_X1 = -DOOR_W * 0.5, DOOR_W * 0.5

WIN_W = 0.55
WIN_H = 0.7
WIN_SILL = 1.15
WIN_Y0, WIN_Y1 = RIDGE_Y - WIN_W * 0.5, RIDGE_Y + WIN_W * 0.5

BLOCK_W = 0.55
BLOCK_H = 0.32

MAT_STONE = 0
MAT_ROOF = 1
MAT_DOOR = 2

STONE_TEX = os.path.join(TEX_DIR, "bridge_stone.png")


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def paint(name: str, width: int, height: int, pixel) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(name, width, height, alpha=False)
    buf = [0.0] * (width * height * 4)
    for y in range(height):
        for x in range(width):
            c = pixel(x / max(1, width - 1), y / max(1, height - 1), x, y)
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


def paint_roof() -> str:
    """Dark weathered boards, deeper brown than bridge planks."""

    def pixel(u, v, _x, _y):
        board = int(v * 14.0)
        v_loc = (v * 14.0) % 1.0
        seam = min(v_loc, 1.0 - v_loc, u, 1.0 - u)
        grain = 0.5 + 0.5 * math.sin(u * 52.0 + board * 1.7)
        dark = (0.16, 0.07, 0.028)
        mid = (0.30, 0.14, 0.05)
        if seam < 0.06:
            c = (dark[0] * 1.1, dark[1] * 1.05, dark[2])
        else:
            t = 0.4 + 0.6 * (1.0 - abs(u - 0.5) * 1.6)
            c = tuple(dark[i] * (1 - t) + mid[i] * t for i in range(3))
        c = tuple(c[i] * (0.88 + 0.22 * grain) for i in range(3))
        weather = 0.5 + 0.5 * math.sin(u * 11.0 + v * 7.0 + board)
        c = tuple(max(0.06, min(0.42, c[i] * (0.94 + 0.12 * weather))) for i in range(3))
        return c

    return paint("hut_roof.png", 256, 256, pixel)


def paint_door() -> str:
    """Darker vertical planks for door and window inset."""

    def pixel(u, v, _x, _y):
        plank = int(u * 10.0)
        u_loc = (u * 10.0) % 1.0
        seam = min(u_loc, 1.0 - u_loc)
        grain = 0.5 + 0.5 * math.sin(v * 38.0 + plank * 2.3)
        dark = (0.14, 0.06, 0.025)
        mid = (0.26, 0.11, 0.04)
        if seam < 0.08:
            c = dark
        else:
            c = tuple(dark[i] * 0.85 + mid[i] * 0.15 for i in range(3))
        c = tuple(c[i] * (0.9 + 0.2 * grain) for i in range(3))
        return tuple(max(0.05, min(0.38, x)) for x in c)

    return paint("hut_door.png", 128, 256, pixel)


def stone_uv(pts, p) -> tuple[float, float]:
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    zs = [q[2] for q in pts]
    dx = max(xs) - min(xs)
    dy = max(ys) - min(ys)
    dz = max(zs) - min(zs)
    if dz < 0.02:
        return ((p[1] - min(ys)) / (BLOCK_W * 4.0), (p[0] - min(xs)) / (WALL * 4.0))
    if dx > dy:
        cell_u = int(round(min(ys) / BLOCK_W)) % 4
        cell_v = int(abs(min(ys)) * 2.0) % 4
        u = cell_u / 4.0 + (p[0] - min(xs)) / (WALL * 4.0)
        v = cell_v / 4.0 + (p[2] - min(zs)) / (BLOCK_H * 4.0)
        return (u, v)
    return (p[1] / (BLOCK_W * 4.0), p[2] / (BLOCK_H * 4.0))


def timber_uv(p, scale_u: float, scale_v: float) -> tuple[float, float]:
    return (p[0] * scale_u + p[1] * 0.15, p[2] * scale_v)


def add_box(bm, uv, origin, size, material, uv_scale=(0.2, 0.35)) -> None:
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
    for a, b, c, d in faces:
        try:
            face = bm.faces.new((verts[a], verts[b], verts[c], verts[d]))
        except ValueError:
            continue
        face.material_index = material
        pts = [corners[i] for i in (a, b, c, d)]
        for loop, p in zip(face.loops, pts):
            if material == MAT_STONE:
                loop[uv].uv = stone_uv(pts, p)
            elif material == MAT_ROOF:
                loop[uv].uv = timber_uv(p, uv_scale[0], uv_scale[1])
            else:
                loop[uv].uv = timber_uv(p, 1.8, 0.55)


def add_quad(bm, uv, corners, material: int) -> None:
    verts = [bm.verts.new(p) for p in corners]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.material_index = material
    for loop, p in zip(face.loops, corners):
        if material == MAT_STONE:
            loop[uv].uv = stone_uv(corners, p)
        elif material == MAT_ROOF:
            loop[uv].uv = timber_uv(p, 0.18, 0.22)
        else:
            loop[uv].uv = timber_uv(p, 1.8, 0.55)


def add_walls(bm, uv) -> None:
    # Back wall (-Y).
    add_box(bm, uv, (X0, Y0, 0.0), (X1 - X0, WALL, EAVES), MAT_STONE, (0.14, 0.4))
    # Left wall (-X).
    add_box(bm, uv, (X0, YI0, 0.0), (WALL, YI1 - YI0, EAVES), MAT_STONE, (0.14, 0.4))

    # Front (+Y). YI0 is the back wall's inner face; the door wall is YI1.
    add_box(bm, uv, (X0, YI1, 0.0), (DOOR_X0 - X0, WALL, EAVES), MAT_STONE, (0.14, 0.4))
    add_box(bm, uv, (DOOR_X1, YI1, 0.0), (X1 - DOOR_X1, WALL, EAVES), MAT_STONE, (0.14, 0.4))
    add_box(bm, uv, (DOOR_X0, YI1, DOOR_H), (DOOR_W, WALL, EAVES - DOOR_H), MAT_STONE, (0.14, 0.4))

    # Right (+X) with window.
    add_box(bm, uv, (XI1, YI0, 0.0), (WALL, WIN_Y0 - YI0, EAVES), MAT_STONE, (0.14, 0.4))
    add_box(bm, uv, (XI1, WIN_Y1, 0.0), (WALL, YI1 - WIN_Y1, EAVES), MAT_STONE, (0.14, 0.4))
    add_box(bm, uv, (XI1, WIN_Y0, 0.0), (WALL, WIN_W, WIN_SILL), MAT_STONE, (0.14, 0.4))
    add_box(
        bm,
        uv,
        (XI1, WIN_Y0, WIN_SILL + WIN_H),
        (WALL, WIN_W, EAVES - (WIN_SILL + WIN_H)),
        MAT_STONE,
        (0.14, 0.4),
    )


def add_timber(bm, uv) -> None:
    inset = 0.08
    leaf_t = 0.05
    add_box(
        bm,
        uv,
        (DOOR_X0 + 0.02, Y1 - inset - leaf_t, 0.04),
        (DOOR_W - 0.04, leaf_t, DOOR_H - 0.06),
        MAT_DOOR,
    )
    beam_t = 0.16
    beam_y1 = Y1 + 0.45
    add_box(
        bm,
        uv,
        (DOOR_X0 - 0.12, Y1 - 0.02, DOOR_H + 0.12),
        (DOOR_W + 0.24, beam_y1 - (Y1 - 0.02), beam_t),
        MAT_DOOR,
        (0.25, 0.3),
    )
    win_t = 0.04
    add_box(
        bm,
        uv,
        (XI1 + inset, WIN_Y0 + 0.02, WIN_SILL + 0.02),
        (win_t, WIN_W - 0.04, WIN_H - 0.04),
        MAT_DOOR,
    )


def add_triangle(bm, uv, corners, material: int) -> None:
    if len(corners) != 3:
        return
    verts = [bm.verts.new(p) for p in corners]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.material_index = material
    pts = list(corners) + [corners[0]]
    for loop, p in zip(face.loops, corners):
        if material == MAT_STONE:
            loop[uv].uv = stone_uv(pts, p)
        elif material == MAT_ROOF:
            loop[uv].uv = timber_uv(p, 0.18, 0.22)
        else:
            loop[uv].uv = timber_uv(p, 1.8, 0.55)


def add_gable_stone(bm, uv, ex0: float, ex1: float, ey_front: float, ey_back: float) -> None:
    """Stone gable infill from the eave line up to the roof ridge at each end wall."""
    peak_drop = 0.12 * 0.85

    add_quad(
        bm,
        uv,
        ((X0, Y1, EAVES), (X1, Y1, EAVES), (X1, ey_front, EAVES), (X0, ey_front, EAVES)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((X0, ey_back, EAVES), (X1, ey_back, EAVES), (X1, Y0, EAVES), (X0, Y0, EAVES)),
        MAT_STONE,
    )

    # Left end: outer plane at the end-wall face, thickness back to the inner leaf.
    add_triangle(
        bm,
        uv,
        ((X0, ey_back, EAVES), (X0, ey_front, EAVES), (X0, RIDGE_Y, RIDGE_Z)),
        MAT_STONE,
    )
    add_triangle(
        bm,
        uv,
        ((XI0, ey_front, EAVES), (XI0, RIDGE_Y, RIDGE_Z - peak_drop), (XI0, ey_back, EAVES)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((X0, ey_back, EAVES), (XI0, ey_back, EAVES), (XI0, RIDGE_Y, RIDGE_Z - peak_drop), (X0, RIDGE_Y, RIDGE_Z)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((XI0, ey_front, EAVES), (X0, ey_front, EAVES), (X0, RIDGE_Y, RIDGE_Z), (XI0, RIDGE_Y, RIDGE_Z - peak_drop)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((XI0, ey_back, EAVES), (XI0, ey_front, EAVES), (X0, ey_front, EAVES), (X0, ey_back, EAVES)),
        MAT_STONE,
    )
    # Overhang wedge between the wall face and the roof edge.
    add_quad(
        bm,
        uv,
        ((ex0, ey_back, EAVES), (X0, ey_back, EAVES), (X0, RIDGE_Y, RIDGE_Z), (ex0, RIDGE_Y, RIDGE_Z)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((X0, ey_front, EAVES), (ex0, ey_front, EAVES), (ex0, RIDGE_Y, RIDGE_Z), (X0, RIDGE_Y, RIDGE_Z)),
        MAT_STONE,
    )

    add_triangle(
        bm,
        uv,
        ((X1, ey_front, EAVES), (X1, ey_back, EAVES), (X1, RIDGE_Y, RIDGE_Z)),
        MAT_STONE,
    )
    add_triangle(
        bm,
        uv,
        ((XI1, ey_back, EAVES), (XI1, RIDGE_Y, RIDGE_Z - peak_drop), (XI1, ey_front, EAVES)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((XI1, ey_back, EAVES), (X1, ey_back, EAVES), (X1, RIDGE_Y, RIDGE_Z), (XI1, RIDGE_Y, RIDGE_Z - peak_drop)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((X1, ey_front, EAVES), (XI1, ey_front, EAVES), (XI1, RIDGE_Y, RIDGE_Z - peak_drop), (X1, RIDGE_Y, RIDGE_Z)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((X1, ey_back, EAVES), (X1, ey_front, EAVES), (XI1, ey_front, EAVES), (XI1, ey_back, EAVES)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((X1, ey_back, EAVES), (ex1, ey_back, EAVES), (ex1, RIDGE_Y, RIDGE_Z), (X1, RIDGE_Y, RIDGE_Z)),
        MAT_STONE,
    )
    add_quad(
        bm,
        uv,
        ((ex1, ey_front, EAVES), (X1, ey_front, EAVES), (X1, RIDGE_Y, RIDGE_Z), (ex1, RIDGE_Y, RIDGE_Z)),
        MAT_STONE,
    )


def add_roof(bm, uv) -> None:
    """Gable skin: slopes, soffit, and gable-end caps along the 0.12 m edge."""
    ex0, ex1 = X0 - OVERHANG, X1 + OVERHANG
    ey_front = Y1 + OVERHANG
    ey_back = Y0 - OVERHANG
    skin = 0.12
    inner_drop = skin * 0.85
    ex0_in = ex0 + skin
    ex1_in = ex1 - skin
    ridge_in = RIDGE_Z - inner_drop
    eave_in = EAVES - inner_drop

    add_gable_stone(bm, uv, ex0, ex1, ey_front, ey_back)

    # Front slope, outer.
    add_quad(
        bm,
        uv,
        (
            (ex0, ey_front, EAVES),
            (ex1, ey_front, EAVES),
            (ex1, RIDGE_Y, RIDGE_Z),
            (ex0, RIDGE_Y, RIDGE_Z),
        ),
        MAT_ROOF,
    )
    # Back slope, outer.
    add_quad(
        bm,
        uv,
        (
            (ex1, ey_back, EAVES),
            (ex0, ey_back, EAVES),
            (ex0, RIDGE_Y, RIDGE_Z),
            (ex1, RIDGE_Y, RIDGE_Z),
        ),
        MAT_ROOF,
    )
    # Front slope, underside.
    add_quad(
        bm,
        uv,
        (
            (ex0_in, RIDGE_Y, ridge_in),
            (ex1_in, RIDGE_Y, ridge_in),
            (ex1_in, ey_front, eave_in),
            (ex0_in, ey_front, eave_in),
        ),
        MAT_ROOF,
    )
    # Back underside.
    add_quad(
        bm,
        uv,
        (
            (ex1_in, RIDGE_Y, ridge_in),
            (ex0_in, RIDGE_Y, ridge_in),
            (ex0_in, ey_back, eave_in),
            (ex1_in, ey_back, eave_in),
        ),
        MAT_ROOF,
    )
    # Left gable roof cap: outer face and inner, plus thickness along each slope edge.
    add_triangle(bm, uv, ((ex0, ey_back, EAVES), (ex0, ey_front, EAVES), (ex0, RIDGE_Y, RIDGE_Z)), MAT_ROOF)
    add_triangle(
        bm,
        uv,
        ((ex0_in, ey_front, eave_in), (ex0_in, RIDGE_Y, ridge_in), (ex0_in, ey_back, eave_in)),
        MAT_ROOF,
    )
    add_quad(
        bm,
        uv,
        (
            (ex0, ey_back, EAVES),
            (ex0_in, ey_back, eave_in),
            (ex0_in, RIDGE_Y, ridge_in),
            (ex0, RIDGE_Y, RIDGE_Z),
        ),
        MAT_ROOF,
    )
    add_quad(
        bm,
        uv,
        (
            (ex0_in, ey_front, eave_in),
            (ex0, ey_front, EAVES),
            (ex0, RIDGE_Y, RIDGE_Z),
            (ex0_in, RIDGE_Y, ridge_in),
        ),
        MAT_ROOF,
    )
    # Right gable roof cap.
    add_triangle(bm, uv, ((ex1, ey_front, EAVES), (ex1, ey_back, EAVES), (ex1, RIDGE_Y, RIDGE_Z)), MAT_ROOF)
    add_triangle(
        bm,
        uv,
        ((ex1_in, ey_back, eave_in), (ex1_in, RIDGE_Y, ridge_in), (ex1_in, ey_front, eave_in)),
        MAT_ROOF,
    )
    add_quad(
        bm,
        uv,
        (
            (ex1_in, ey_back, eave_in),
            (ex1, ey_back, EAVES),
            (ex1, RIDGE_Y, RIDGE_Z),
            (ex1_in, RIDGE_Y, ridge_in),
        ),
        MAT_ROOF,
    )
    add_quad(
        bm,
        uv,
        (
            (ex1, ey_front, EAVES),
            (ex1_in, ey_front, eave_in),
            (ex1_in, RIDGE_Y, ridge_in),
            (ex1, RIDGE_Y, RIDGE_Z),
        ),
        MAT_ROOF,
    )
    # Ridge cap strip.
    add_box(
        bm,
        uv,
        (ex0, RIDGE_Y - 0.06, RIDGE_Z - skin * 0.5),
        (ex1 - ex0, 0.12, skin),
        MAT_ROOF,
        (0.12, 0.2),
    )


def add_chimney(bm, uv) -> None:
    cx = -1.15
    cy = -0.85
    side = 0.55
    cap = 0.08
    cap_h = 0.14
    z_base = 1.85
    z_shaft_top = RIDGE_Z + 0.5
    add_box(bm, uv, (cx, cy, z_base), (side, side, z_shaft_top - z_base), MAT_STONE, (0.14, 0.35))
    add_box(
        bm,
        uv,
        (cx - cap * 0.5, cy - cap * 0.5, z_shaft_top),
        (side + cap, side + cap, cap_h),
        MAT_STONE,
        (0.14, 0.35),
    )


def build() -> bpy.types.Object:
    clear_scene()
    mesh = bpy.data.meshes.new("pp_hut")
    obj = bpy.data.objects.new("pp_hut", mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    add_walls(bm, uv)
    add_timber(bm, uv)
    add_roof(bm, uv)
    add_chimney(bm, uv)
    bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    for attr_name in [attr.name for attr in mesh.color_attributes]:
        mesh.color_attributes.remove(mesh.color_attributes[attr_name])
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    print(f"triangles={tris}")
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
    path = os.path.join(MODELS_DIR, "pp_hut.gltf")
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
    tex_map = {
        "bridge_stone.png": "bridge_stone.png",
        "hut_roof.png": "hut_roof.png",
        "hut_door.png": "hut_door.png",
    }
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name = img.get("name") or "bridge_stone.png"
        for key, out in tex_map.items():
            if key in name.lower() or key in old.lower():
                name = out
                break
        if "roof" in name.lower():
            name = "hut_roof.png"
        elif "door" in name.lower():
            name = "hut_door.png"
        elif "stone" in name.lower() or "bridge" in name.lower():
            name = "bridge_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    rough = {"Stone": 0.86, "Roof": 0.75, "Door": 0.75}
    for mat in doc.get("materials", []):
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["roughnessFactor"] = rough.get(mat.get("name"), 0.75)
        for prim in doc["meshes"][0]["primitives"]:
            prim["attributes"].pop("COLOR_0", None)
            prim["attributes"].pop("COLOR_1", None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def _read_accessor(doc: dict, blob: bytes, index: int):
    accessors = doc["accessors"]
    views = doc["bufferViews"]
    acc = accessors[index]
    bv = views[acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride") or (12 if acc["type"] == "VEC3" else 4)
    out = []
    for i in range(acc["count"]):
        if acc["type"] == "VEC3" and acc["componentType"] == 5126:
            out.append(struct.unpack_from("<3f", blob, start + i * stride))
        elif acc["type"] == "SCALAR" and acc["componentType"] == 5123:
            out.append(struct.unpack_from("<H", blob, start + i * 2)[0])
        elif acc["type"] == "SCALAR" and acc["componentType"] == 5125:
            out.append(struct.unpack_from("<I", blob, start + i * 4)[0])
    return out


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
    size = [maxs[i] - mins[i] for i in range(3)]
    return [round(v, 3) for v in mins], [round(v, 3) for v in size], tris


def check_normals(path: str) -> tuple[bool, str]:
    """Door wall Blender +Y -> glTF +Z outward; roof up (+Y); +X wall outward."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    def tri_centroid(i0, i1, i2, positions):
        p0, p1, p2 = positions[i0], positions[i1], positions[i2]
        return (
            (p0[0] + p1[0] + p2[0]) / 3,
            (p0[1] + p1[1] + p2[1]) / 3,
            (p0[2] + p1[2] + p2[2]) / 3,
        )

    def face_normal(i0: int, i1: int, i2: int, positions) -> Vector:
        a = Vector(positions[i1]) - Vector(positions[i0])
        b = Vector(positions[i2]) - Vector(positions[i0])
        n = a.cross(b)
        return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 0.0))

    def avg_normal(pred, axis: int, sign: float = 1.0) -> Vector | None:
        acc = Vector((0.0, 0.0, 0.0))
        n = 0
        for prim in doc["meshes"][0]["primitives"]:
            positions = _read_accessor(doc, blob, prim["attributes"]["POSITION"])
            indices = _read_accessor(doc, blob, prim["indices"])
            for t in range(len(indices) // 3):
                i0, i1, i2 = indices[t * 3], indices[t * 3 + 1], indices[t * 3 + 2]
                c = tri_centroid(i0, i1, i2, positions)
                if not pred(c):
                    continue
                fn = face_normal(i0, i1, i2, positions)
                if fn[axis] * sign < 0.35:
                    continue
                acc += fn
                n += 1
        if n == 0:
            return None
        return acc / n

    door_n = avg_normal(
        lambda c: c[2] > 1.45 and abs(c[0]) < 1.2 and 0.3 < c[1] < 2.2,
        axis=2,
    )
    roof_n = avg_normal(
        lambda c: 2.7 < c[1] < 3.9 and c[2] > 0.4 and abs(c[0]) < 2.3,
        axis=1,
    )
    side_n = avg_normal(
        lambda c: c[0] > 1.98 and -0.6 < c[2] < 0.9 and 0.4 < c[1] < 2.0,
        axis=0,
    )

    ok = True
    msgs = []
    if door_n is None or door_n.z < 0.35:
        ok = False
        msgs.append(f"door wall normal {door_n}")
    else:
        msgs.append(f"door ok {tuple(round(x, 3) for x in door_n)}")
    if roof_n is None or roof_n.y < 0.35:
        ok = False
        msgs.append(f"roof normal {roof_n}")
    else:
        msgs.append(f"roof ok {tuple(round(x, 3) for x in roof_n)}")
    if side_n is None or side_n.x < 0.35:
        ok = False
        msgs.append(f"side normal {side_n}")
    else:
        msgs.append(f"side ok {tuple(round(x, 3) for x in side_n)}")
    return ok, "; ".join(msgs)


def render_view(obj, out_path: str) -> None:
    """Four turns of the same hut in one frame: door, window side, back, far side."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    pitch = 7.4
    turns = (0.0, 90.0, 180.0, 270.0)
    copies: list[bpy.types.Object] = []
    for index, degrees in enumerate(turns):
        dup = obj.copy()
        dup.name = f"pp_hut_view_{index}"
        bpy.context.collection.objects.link(dup)
        dup.location.x = (index - 1.5) * pitch
        dup.rotation_euler.z = math.radians(degrees)
        copies.append(dup)
    obj.hide_render = True
    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in copies:
        for vert in dup.data.vertices:
            world = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, world.x), min(mn.y, world.y), min(mn.z, world.z)
            mx.x, mx.y, mx.z = max(mx.x, world.x), max(mx.y, world.y), max(mx.z, world.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 640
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
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.93, 0.82)
    sun.rotation_euler = (math.radians(52), 0.0, math.radians(24))
    bpy.ops.object.light_add(type="AREA", location=(0.0, -8.0, 6.0))
    fill = bpy.context.active_object
    fill.data.energy = 250.0
    fill.data.size = 8.0

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.08
    height = span.z * 1.55
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    # In front of the row and above the ridge, so each wall shows under its roof.
    cam.location = centre + Vector((0.0, span.y * 0.5 + 16.0, span.z * 1.35))
    forward = (centre - cam.location).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up)
    right.normalize()
    up = right.cross(forward).normalized()
    # Camera looks along its -Z. Columns are camera X, Y, and Z in world space.
    cam.rotation_euler = (
        Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    )
    cam.data.clip_start = 0.05
    cam.data.clip_end = 80.0
    scene.camera = cam
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def main() -> int:
    if not os.path.isfile(STONE_TEX):
        print(f"missing {STONE_TEX}", file=sys.stderr)
        return 1
    roof = paint_roof()
    door = paint_door()
    stone = STONE_TEX
    obj = build()
    obj.data.materials.append(make_material("Stone", stone, 0.86))
    obj.data.materials.append(make_material("Roof", roof, 0.75))
    obj.data.materials.append(make_material("Door", door, 0.75))
    path = export_gltf(obj)
    ok, norm_msg = check_normals(path)
    if not ok:
        print(f"NORMAL CHECK FAILED: {norm_msg}", file=sys.stderr)
        return 2
    print(f"NORMAL CHECK: {norm_msg}")
    mins, size, tris = gltf_bounds(path)
    height = size[1]
    footprint = max(size[0], size[2])
    print(f"pp_hut tris={tris} aabb_min={mins} aabb_size={size} height_m={height} footprint={footprint}")
    render_view(obj, os.path.join(PREVIEW_DIR, "pp_hut.png"))
    print("PP_HUT_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())