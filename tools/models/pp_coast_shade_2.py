# SPDX-License-Identifier: CC0-1.0
"""Second coastal shade tree variant (`pp_coast_shade_2`) — twin-stem wind-sheared coastal tree.

Follows `.cursor/rules/wind-blown-flora.mdc`:
- Prevailing wind blows from -X toward +X (forked twin stems leaning gently +X,
  low wind-sheared broad dome crown streaming leeward toward +X).
- Height: 8.40 m above Z = 0; buried buttress roots to Z = -2.20 m; 2,200-3,800 tris.
- Reuses `bark_coast_shade.png` & `foliage_coast_shade.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_coast_shade_2.py"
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

ASSET_ID = "pp_coast_shade_2"
HEIGHT_M = 8.40
ROOT_DEPTH_M = 2.20


def build_shade_2(bark_mat: bpy.types.Material, fol_mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Short gnarled collar trunk splitting early into twin wind-braced stems
    base_pts = [
        Vector((0.0, 0.0, -ROOT_DEPTH_M)),
        Vector((0.0, 0.0, -0.80)),
        Vector((0.0, 0.0, 0.0)),
        Vector((0.10, 0.0, 1.35)),
    ]
    add_tube(
        bm, uv_layer, col_layer, base_pts, [0.54, 0.48, 0.42, 0.36],
        sides=10, mat_idx=0, root_lobes=5, flatten_bottom_z=-ROOT_DEPTH_M, seed=4.2,
    )

    for i in range(6):
        ang = (i / 6.0) * math.tau + 0.55
        dx, dy = math.cos(ang), math.sin(ang)
        pts = [
            Vector((dx * 0.96, dy * 0.96, -ROOT_DEPTH_M)),
            Vector((dx * 0.88, dy * 0.88, -0.60)),
            Vector((dx * 0.72, dy * 0.72, 0.14)),
            Vector((dx * 0.24, dy * 0.24, 0.90)),
        ]
        add_tube(bm, uv_layer, col_layer, pts, [0.15, 0.18, 0.17, 0.10], sides=6, mat_idx=0, flatten_bottom_z=-ROOT_DEPTH_M)

    # Stem A (+Y flank, sweeping leeward +X) & Stem B (-Y flank, sweeping leeward +X)
    stems = [
        (
            [Vector((0.08, 0.08, 1.25)), Vector((0.35, 0.78, 2.75)), Vector((0.95, 1.15, 4.35))],
            [0.26, 0.21, 0.15],
        ),
        (
            [Vector((0.08, -0.08, 1.25)), Vector((0.45, -0.72, 2.65)), Vector((1.15, -1.05, 4.20))],
            [0.28, 0.22, 0.16],
        ),
    ]
    for pts, rads in stems:
        add_tube(bm, uv_layer, col_layer, pts, rads, sides=8, mat_idx=0)

    # Radiating leeward-biased limbs from both stems
    limbs = [
        (Vector((0.85, 1.08, 4.10)), Vector((-0.65, 2.15, 5.30)), 0.14),
        (Vector((0.92, 1.12, 4.25)), Vector((2.65, 2.05, 5.55)), 0.15),
        (Vector((0.95, 1.05, 4.30)), Vector((2.35, 0.35, 6.25)), 0.14),
        (Vector((1.05, -0.98, 3.95)), Vector((-0.55, -2.05, 5.15)), 0.14),
        (Vector((1.12, -1.02, 4.15)), Vector((2.95, -1.85, 5.45)), 0.15),
        (Vector((1.15, -0.95, 4.18)), Vector((2.85, -0.25, 6.10)), 0.14),
    ]
    for p0, p1, r0 in limbs:
        mid = (p0 + p1) * 0.5 + Vector((0.15, 0.0, 0.25))
        add_tube(bm, uv_layer, col_layer, [p0, mid, p1], [r0, r0 * 0.65, r0 * 0.32], sides=6, mat_idx=0)

    # 17 sculpted wind-sheared opaque leaf cushions streaming +X (lower, wider silhouette than shade_1)
    cushions = [
        (-1.05, 1.95, 5.10, (1.42, 1.40, 1.02), 2.1, 0.45),
        (-0.95, -1.85, 4.95, (1.42, 1.38, 1.00), 3.4, 0.42),
        (-1.35, 0.05, 5.20, (1.30, 1.45, 0.98), 4.7, 0.46),
        (0.55, 2.45, 5.45, (1.58, 1.42, 1.08), 5.2, 0.52),
        (0.65, -2.35, 5.30, (1.58, 1.42, 1.06), 6.5, 0.50),
        (2.45, 2.15, 5.65, (1.78, 1.48, 1.12), 7.8, 0.58),
        (2.75, -1.95, 5.55, (1.82, 1.50, 1.12), 8.3, 0.56),
        (3.55, 0.85, 5.95, (1.75, 1.45, 1.14), 9.6, 0.64),
        (3.65, -0.85, 5.85, (1.78, 1.45, 1.14), 10.1, 0.62),
        (0.15, 1.05, 6.05, (1.60, 1.52, 1.15), 11.4, 0.70),
        (0.25, -1.05, 5.95, (1.60, 1.52, 1.14), 12.7, 0.68),
        (1.75, 1.25, 6.40, (1.75, 1.52, 1.18), 13.2, 0.78),
        (1.90, -1.15, 6.30, (1.75, 1.52, 1.18), 14.5, 0.76),
        (3.05, 0.05, 6.55, (1.72, 1.55, 1.18), 15.8, 0.82),
        (0.95, 0.0, 6.75, (1.68, 1.62, 1.20), 16.3, 0.88),
        (2.25, 0.35, 7.10, (1.68, 1.48, 1.18), 17.6, 0.96),
        (1.85, -0.45, 7.20, (1.62, 1.48, 1.18), 18.9, 1.00),
        (3.95, 0.05, 5.65, (1.62, 1.38, 1.05), 19.4, 0.58),
        (3.35, 1.65, 6.25, (1.58, 1.35, 1.10), 20.1, 0.72),
        (3.45, -1.55, 6.15, (1.58, 1.35, 1.10), 21.3, 0.70),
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
    obj = build_shade_2(bark_mat, fol_mat)
    shade_1.ASSET_ID = ASSET_ID
    shade_1.HEIGHT_M = HEIGHT_M
    shade_1.ROOT_DEPTH_M = ROOT_DEPTH_M
    shade_1.export_and_verify(obj)
    print("PP_COAST_SHADE_2_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
