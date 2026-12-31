# SPDX-License-Identifier: CC0-1.0
"""Second coastal pine (`pp_coast_pine_b`) — twin-leader candelabra wind-flagged pine.

Spec (`docs/courses/coast-kit.md`):
- Target height: 11.4 m above Z = 0; footprint ~6.4 m wide.
- Buried skirt: -2.00 m fluted trunk & roots, closed bottom cap.
- Triangle budget: 600-1,200 tris.
- Parts: buried roots, short gnarled trunk, two candelabra leaders, flagged
  opaque needle shelves, lower deadwood collar.
- Reuses `bark_coast_pine.png` & `foliage_coast_pine.png` read-only from `pp_coast_pine_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_coast_pine_b.py"
"""

from __future__ import annotations

import os
import sys

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_coast_pine_a as pine_a

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_coast_pine_b"
HEIGHT_M = 11.40
ROOT_DEPTH_M = 2.00


def build_coast_pine_b(bark_mat: bpy.types.Material, fol_mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Short gnarled base trunk splitting at Z = 3.2 m into twin candelabra leaders
    base_pts = [
        Vector((0.0, 0.0, -ROOT_DEPTH_M)),
        Vector((0.0, 0.0, -0.75)),
        Vector((0.0, 0.0, 0.0)),
        Vector((0.12, 0.02, 1.70)),
        Vector((0.36, 0.0, 3.30)),
    ]
    pine_a.add_tube(
        bm, uv_layer, col_layer, base_pts, [0.46, 0.42, 0.36, 0.30, 0.26],
        sides=8, mat_idx=0, root_lobes=5, flatten_bottom_z=-ROOT_DEPTH_M, seed=3.7,
    )
    pine_a.add_pine_roots(bm, uv_layer, col_layer, ROOT_DEPTH_M, base_r=0.36, seed=3.7)

    # Primary taller leader sweeping toward +X / -Y
    l1_pts = [
        Vector((0.32, -0.02, 3.10)),
        Vector((0.92, -0.58, 5.40)),
        Vector((1.54, -0.74, 7.90)),
        Vector((2.05, -0.62, 10.10)),
        Vector((2.24, -0.52, 10.75)),
    ]
    pine_a.add_tube(bm, uv_layer, col_layer, l1_pts, [0.22, 0.17, 0.13, 0.09, 0.05], sides=7, mat_idx=0)

    # Secondary shorter candelabra leader curving +Y then flagging +X
    l2_pts = [
        Vector((0.34, 0.04, 3.15)),
        Vector((0.28, 0.85, 5.10)),
        Vector((0.88, 1.18, 7.20)),
        Vector((1.46, 1.10, 8.95)),
    ]
    pine_a.add_tube(bm, uv_layer, col_layer, l2_pts, [0.19, 0.15, 0.11, 0.06], sides=7, mat_idx=0)

    # Lower deadwood collar stubs
    stubs = [
        (Vector((0.18, 0.0, 2.35)), Vector((-0.88, -0.32, 2.10)), 0.075),
        (Vector((0.34, 0.08, 3.05)), Vector((-0.72, 0.56, 2.85)), 0.068),
        (Vector((0.72, -0.42, 4.95)), Vector((-0.25, -0.95, 4.75)), 0.060),
    ]
    for a, b, r0 in stubs:
        mid = (a + b) * 0.5 + Vector((0.0, 0.0, 0.10))
        pine_a.add_tube(bm, uv_layer, col_layer, [a, mid, b], [r0, r0 * 0.65, r0 * 0.32], sides=5, mat_idx=0)

    # 9 overlapping flagged opaque needle shelves across both candelabra leaders
    shelves = [
        # Secondary leader crown (+Y)
        (0.82, 1.35, 6.75, 1.48, 1.25, 0.84, 0.42, 8, 1.7, 0.42),
        (1.62, 1.18, 8.15, 1.56, 1.30, 0.88, 0.48, 9, 2.9, 0.62),
        (1.18, 0.96, 9.15, 1.32, 1.12, 0.82, 0.36, 8, 3.4, 0.78),
        # Primary leader crown (-Y / center)
        (1.52, -1.05, 6.95, 1.52, 1.28, 0.86, 0.45, 9, 4.2, 0.46),
        (2.38, -0.82, 8.20, 1.62, 1.34, 0.92, 0.50, 9, 5.1, 0.65),
        (0.95, -0.35, 8.45, 1.36, 1.22, 0.84, 0.32, 8, 6.3, 0.68),
        (2.18, -0.58, 9.65, 1.58, 1.28, 0.90, 0.46, 9, 7.6, 0.85),
        (1.38, -0.15, 10.15, 1.35, 1.18, 0.84, 0.36, 8, 8.8, 0.92),
        (2.15, -0.42, 10.75, 1.30, 1.10, 0.86, 0.34, 8, 9.5, 1.00),
    ]
    for cx, cy, cz, rx, ry, thick, fx, sides, sd, hn in shelves:
        pine_a.add_needle_shelf(bm, uv_layer, col_layer, Vector((cx, cy, cz)), rx, ry, thick, fx, sides, sd, hn)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    pine_a._reverse_inverted_shells(bm)

    z_max = max(v.co.z for v in bm.verts)
    if z_max > 0.1:
        sz = HEIGHT_M / z_max
        for v in bm.verts:
            if v.co.z > 0.0:
                v.co.z *= sz

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bark_mat)
    obj.data.materials.append(fol_mat)
    return obj


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bark_path = os.path.join(TEX_DIR, pine_a.BARK_TEX)
    fol_path = os.path.join(TEX_DIR, pine_a.FOLIAGE_TEX)
    assert os.path.isfile(bark_path) and os.path.isfile(fol_path), "Run pp_coast_pine_a.py first"
    bark_mat, fol_mat = pine_a.make_pine_materials(bark_path, fol_path)
    obj = build_coast_pine_b(bark_mat, fol_mat)
    pine_a.export_and_verify_pine(obj, ASSET_ID, HEIGHT_M, ROOT_DEPTH_M)
    print("PP_COAST_PINE_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
