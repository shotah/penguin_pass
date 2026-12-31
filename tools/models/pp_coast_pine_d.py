# SPDX-License-Identifier: CC0-1.0
"""Fourth coastal pine variant (`pp_coast_pine_d`) — tall storm-bent maritime umbrella pine.

Follows `.cursor/rules/wind-blown-flora.mdc`:
- Prevailing wind blows from -X toward +X (high bare sweeping bole, broad flat-topped
  wind-flagged umbrella canopy streaming toward +X, stripped windward snags).
- Height: 15.40 m above Z = 0; buried roots to Z = -2.40 m; 600-1,200 tris.
- Reuses `bark_coast_pine.png` & `foliage_coast_pine.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_coast_pine_d.py"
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

ASSET_ID = "pp_coast_pine_d"
HEIGHT_M = 15.40
ROOT_DEPTH_M = 2.40


def build_coast_pine_d(bark_mat: bpy.types.Material, fol_mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Tall bare sweeping maritime pine bole curving smoothly toward +X
    trunk_pts = [
        Vector((0.0, 0.0, -ROOT_DEPTH_M)),
        Vector((0.0, 0.0, -0.85)),
        Vector((0.0, 0.0, 0.0)),
        Vector((-0.14, 0.04, 2.80)),
        Vector((0.12, -0.06, 5.90)),
        Vector((0.68, 0.05, 9.10)),
        Vector((1.35, -0.02, 11.80)),
        Vector((1.85, 0.02, 13.70)),
        Vector((2.15, 0.0, 14.55)),
    ]
    pine_a.add_tube(
        bm, uv_layer, col_layer, trunk_pts,
        [0.50, 0.45, 0.39, 0.32, 0.27, 0.22, 0.16, 0.10, 0.05],
        sides=8, mat_idx=0, root_lobes=5, flatten_bottom_z=-ROOT_DEPTH_M, seed=7.3,
    )
    pine_a.add_pine_roots(bm, uv_layer, col_layer, ROOT_DEPTH_M, base_r=0.39, seed=7.3)

    # High radiating crown boughs supporting the broad maritime umbrella canopy (Z = 10.5..14.0 m)
    boughs = [
        (Vector((1.05, 0.02, 10.60)), Vector((3.10, -1.35, 11.65)), 0.11),
        (Vector((1.15, 0.04, 11.00)), Vector((3.25, 1.30, 12.10)), 0.105),
        (Vector((1.45, -0.02, 12.10)), Vector((0.35, -1.15, 12.85)), 0.095),
        (Vector((1.55, 0.02, 12.40)), Vector((3.65, -0.15, 13.45)), 0.10),
        (Vector((1.70, 0.02, 13.10)), Vector((0.65, 1.10, 13.65)), 0.085),
    ]
    for a, b, r0 in boughs:
        mid = (a + b) * 0.5 + Vector((0.0, 0.0, -0.14))
        pine_a.add_tube(bm, uv_layer, col_layer, [a, mid, b], [r0, r0 * 0.68, r0 * 0.36], sides=5, mat_idx=0)

    # Two bare lower windward deadwood snags
    for a, b, r0 in (
        (Vector((0.28, -0.04, 6.80)), Vector((-0.88, 0.25, 6.55)), 0.075),
        (Vector((0.72, 0.04, 9.20)), Vector((-0.42, -0.45, 8.95)), 0.068),
    ):
        pine_a.add_tube(bm, uv_layer, col_layer, [a, (a + b) * 0.5, b], [r0, r0 * 0.65, r0 * 0.32], sides=5, mat_idx=0)

    # 8 broad high umbrella needle tables, all flagged leeward toward +X
    shelves = [
        (3.15, -1.45, 11.75, 1.75, 1.40, 0.92, 0.56, 9, 1.9, 0.55),
        (3.30, 1.40, 12.15, 1.78, 1.42, 0.94, 0.58, 9, 2.7, 0.62),
        (0.55, -1.20, 12.85, 1.45, 1.25, 0.86, 0.32, 8, 3.8, 0.72),
        (0.80, 1.15, 13.50, 1.48, 1.28, 0.88, 0.34, 8, 4.4, 0.80),
        (3.70, -0.15, 13.55, 1.92, 1.55, 0.98, 0.62, 10, 5.5, 0.84),
        (2.05, -0.85, 13.90, 1.65, 1.40, 0.94, 0.44, 9, 6.7, 0.90),
        (2.25, 0.85, 14.15, 1.65, 1.40, 0.94, 0.46, 9, 7.3, 0.94),
        (2.55, 0.0, 14.60, 1.72, 1.45, 0.96, 0.48, 9, 8.9, 1.00),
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
    obj = build_coast_pine_d(bark_mat, fol_mat)
    pine_a.export_and_verify_pine(obj, ASSET_ID, HEIGHT_M, ROOT_DEPTH_M)
    print("PP_COAST_PINE_D_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
