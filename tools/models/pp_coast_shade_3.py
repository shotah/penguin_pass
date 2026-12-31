# SPDX-License-Identifier: CC0-1.0
"""Third coastal shade tree variant (`pp_coast_shade_3`) — taller harbour-lee wind-combed tree.

Follows `.cursor/rules/wind-blown-flora.mdc`:
- Prevailing wind blows from -X toward +X (taller graceful sweeping bole, tiered
  wind-combed crown streaming toward +X).
- Height: 11.20 m above Z = 0; buried buttress roots to Z = -2.20 m; 2,200-3,800 tris.
- Reuses `bark_coast_shade.png` & `foliage_coast_shade.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_coast_shade_3.py"
"""

from __future__ import annotations

import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_coast_shade_1 as shade_1
from pp_coast_pine_a import add_tube

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_coast_shade_3"
HEIGHT_M = 11.20
ROOT_DEPTH_M = 2.20


def build_shade_3(bark_mat: bpy.types.Material, fol_mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Taller clear trunk sweeping gently toward +X
    trunk_pts = [
        Vector((0.0, 0.0, -ROOT_DEPTH_M)),
        Vector((0.0, 0.0, -0.80)),
        Vector((0.0, 0.0, 0.0)),
        Vector((0.06, -0.04, 1.80)),
        Vector((0.28, 0.06, 3.80)),
        Vector((0.68, -0.03, 5.70)),
        Vector((1.05, 0.02, 7.20)),
    ]
    add_tube(
        bm, uv_layer, col_layer, trunk_pts,
        [0.52, 0.46, 0.40, 0.34, 0.29, 0.23, 0.16],
        sides=10, mat_idx=0, root_lobes=5, flatten_bottom_z=-ROOT_DEPTH_M, seed=8.7,
    )

    for i in range(6):
        ang = (i / 6.0) * math.tau + 0.15
        dx, dy = math.cos(ang), math.sin(ang)
        pts = [
            Vector((dx * 0.96, dy * 0.96, -ROOT_DEPTH_M)),
            Vector((dx * 0.88, dy * 0.88, -0.60)),
            Vector((dx * 0.72, dy * 0.72, 0.14)),
            Vector((dx * 0.22, dy * 0.22, 1.05)),
        ]
        add_tube(bm, uv_layer, col_layer, pts, [0.15, 0.18, 0.17, 0.10], sides=6, mat_idx=0, flatten_bottom_z=-ROOT_DEPTH_M)

    # Upswept primary limbs carrying a taller, layered wind-combed canopy
    limbs = [
        (Vector((0.46, 0.02, 4.70)), Vector((-1.05, -1.45, 6.75)), 0.16),
        (Vector((0.48, 0.04, 4.90)), Vector((-0.85, 1.55, 7.05)), 0.15),
        (Vector((0.62, -0.02, 5.45)), Vector((2.65, -1.55, 7.35)), 0.17),
        (Vector((0.66, 0.02, 5.65)), Vector((2.75, 1.45, 7.60)), 0.16),
        (Vector((0.88, 0.0, 6.50)), Vector((2.45, 0.05, 8.95)), 0.15),
        (Vector((0.95, 0.02, 6.85)), Vector((0.45, -0.10, 9.25)), 0.14),
    ]
    for p0, p1, r0 in limbs:
        mid = (p0 + p1) * 0.5 + Vector((0.18, 0.0, 0.22))
        add_tube(bm, uv_layer, col_layer, [p0, mid, p1], [r0, r0 * 0.65, r0 * 0.32], sides=6, mat_idx=0)

    # 17 taller tiered opaque leaf cushions wind-combed toward +X
    cushions = [
        (-1.15, -1.40, 6.75, (1.42, 1.38, 1.12), 1.4, 0.42),
        (-0.95, 1.55, 7.05, (1.42, 1.40, 1.15), 2.8, 0.46),
        (-0.15, -2.05, 7.25, (1.48, 1.36, 1.14), 3.9, 0.50),
        (0.05, 2.15, 7.45, (1.48, 1.38, 1.16), 4.6, 0.54),
        (2.45, -1.55, 7.35, (1.72, 1.48, 1.22), 5.8, 0.52),
        (2.55, 1.45, 7.60, (1.72, 1.48, 1.22), 6.2, 0.56),
        (3.35, -0.05, 7.95, (1.70, 1.55, 1.24), 7.4, 0.62),
        (-0.75, 0.05, 7.85, (1.45, 1.48, 1.22), 8.6, 0.60),
        (0.85, -1.15, 8.45, (1.68, 1.52, 1.28), 9.2, 0.70),
        (0.95, 1.15, 8.65, (1.68, 1.52, 1.28), 10.5, 0.74),
        (2.35, -0.95, 8.65, (1.65, 1.45, 1.26), 11.8, 0.74),
        (2.45, 0.95, 8.85, (1.65, 1.45, 1.26), 12.3, 0.78),
        (3.15, 0.05, 9.05, (1.58, 1.42, 1.22), 13.7, 0.82),
        (0.25, -0.05, 9.20, (1.58, 1.55, 1.28), 14.9, 0.85),
        (1.65, -0.45, 9.55, (1.65, 1.48, 1.30), 15.4, 0.92),
        (1.75, 0.50, 9.75, (1.60, 1.45, 1.30), 16.8, 0.96),
        (1.15, 0.05, 10.05, (1.55, 1.42, 1.28), 17.2, 1.00),
        (3.65, -0.95, 8.20, (1.55, 1.38, 1.18), 18.5, 0.66),
        (3.75, 0.95, 8.35, (1.55, 1.38, 1.18), 19.7, 0.68),
        (2.65, -0.05, 9.45, (1.52, 1.40, 1.22), 20.9, 0.90),
    ]
    for cx, cy, cz, rads, sd, hn in cushions:
        shade_1.add_leaf_cushion(bm, uv_layer, col_layer, Vector((cx, cy, cz)), rads, sd, hn)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])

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
    bark_path = os.path.join(TEX_DIR, shade_1.BARK_TEX)
    fol_path = os.path.join(TEX_DIR, shade_1.FOLIAGE_TEX)
    assert os.path.isfile(bark_path) and os.path.isfile(fol_path), "Run pp_coast_shade_1.py first"
    bark_mat, fol_mat = shade_1.make_materials(bark_path, fol_path)
    obj = build_shade_3(bark_mat, fol_mat)
    shade_1.ASSET_ID = ASSET_ID
    shade_1.HEIGHT_M = HEIGHT_M
    shade_1.ROOT_DEPTH_M = ROOT_DEPTH_M
    shade_1.export_and_verify(obj)
    print("PP_COAST_SHADE_3_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
