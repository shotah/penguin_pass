# SPDX-License-Identifier: CC0-1.0
"""Third coastal pine variant (`pp_coast_pine_c`) — low gnarled cliff-krummholz wind-bent pine.

Follows `.cursor/rules/wind-blown-flora.mdc`:
- Prevailing wind blows from -X toward +X (bare windward trunk on -X, deeply
  swept leeward boughs & scalloped opaque needle shelves streaming toward +X).
- Height: 8.60 m above Z = 0; buried roots to Z = -2.00 m; 600-1,200 tris.
- Reuses `bark_coast_pine.png` & `foliage_coast_pine.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_coast_pine_c.py"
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

ASSET_ID = "pp_coast_pine_c"
HEIGHT_M = 8.60
ROOT_DEPTH_M = 2.00


def build_coast_pine_c(bark_mat: bpy.types.Material, fol_mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Deeply wind-bent S-curved krummholz trunk hugging the onshore gale toward +X
    trunk_pts = [
        Vector((0.0, 0.0, -ROOT_DEPTH_M)),
        Vector((0.0, 0.0, -0.75)),
        Vector((0.0, 0.0, 0.0)),
        Vector((0.35, -0.10, 1.45)),
        Vector((1.25, 0.12, 3.15)),
        Vector((2.35, -0.08, 4.95)),
        Vector((3.25, 0.06, 6.55)),
        Vector((3.85, -0.02, 7.65)),
    ]
    pine_a.add_tube(
        bm, uv_layer, col_layer, trunk_pts,
        [0.48, 0.44, 0.38, 0.32, 0.25, 0.19, 0.13, 0.06],
        sides=8, mat_idx=0, root_lobes=5, flatten_bottom_z=-ROOT_DEPTH_M, seed=5.1,
    )
    pine_a.add_pine_roots(bm, uv_layer, col_layer, ROOT_DEPTH_M, base_r=0.38, seed=5.1)

    # Low trailing leeward limb sweeping almost horizontal out to +X / +Y
    low_limb = [
        Vector((1.15, 0.10, 3.00)),
        Vector((2.35, 0.95, 3.65)),
        Vector((3.55, 1.25, 4.30)),
    ]
    pine_a.add_tube(bm, uv_layer, col_layer, low_limb, [0.16, 0.11, 0.05], sides=6, mat_idx=0)

    # Second leeward limb reaching toward +X / -Y
    mid_limb = [
        Vector((2.10, -0.06, 4.65)),
        Vector((3.20, -1.05, 5.20)),
        Vector((4.15, -1.15, 5.85)),
    ]
    pine_a.add_tube(bm, uv_layer, col_layer, mid_limb, [0.14, 0.095, 0.045], sides=6, mat_idx=0)

    # Stripped windward deadwood snags on -X
    stubs = [
        (Vector((0.45, -0.06, 1.80)), Vector((-0.85, 0.28, 1.95)), 0.08),
        (Vector((1.18, 0.08, 3.10)), Vector((-0.15, -0.62, 3.25)), 0.07),
        (Vector((2.18, -0.04, 4.85)), Vector((1.05, 0.65, 5.10)), 0.06),
    ]
    for a, b, r0 in stubs:
        mid = (a + b) * 0.5 + Vector((0.0, 0.0, 0.10))
        pine_a.add_tube(bm, uv_layer, col_layer, [a, mid, b], [r0, r0 * 0.65, r0 * 0.30], sides=5, mat_idx=0)

    # 10 low, wide wind-planed scalloped needle shelves streaming toward +X
    shelves = [
        (3.40, 1.25, 4.35, 1.55, 1.20, 0.72, 0.55, 9, 1.3, 0.36),
        (2.45, 0.80, 4.65, 1.35, 1.15, 0.70, 0.42, 9, 2.5, 0.42),
        (4.05, -1.12, 5.85, 1.65, 1.25, 0.78, 0.60, 9, 3.6, 0.58),
        (2.90, -0.75, 5.75, 1.40, 1.18, 0.74, 0.45, 9, 4.8, 0.56),
        (3.85, 0.35, 6.45, 1.62, 1.30, 0.80, 0.58, 9, 5.9, 0.72),
        (2.60, 0.15, 6.55, 1.38, 1.22, 0.76, 0.40, 9, 6.4, 0.74),
        (4.55, 0.75, 6.10, 1.42, 1.12, 0.74, 0.55, 9, 7.1, 0.68),
        (4.35, -0.20, 7.15, 1.55, 1.22, 0.80, 0.56, 9, 7.7, 0.86),
        (3.45, 0.25, 7.55, 1.42, 1.15, 0.78, 0.44, 9, 8.2, 0.94),
        (4.10, -0.05, 7.95, 1.30, 1.05, 0.78, 0.42, 9, 9.4, 1.00),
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
    obj = build_coast_pine_c(bark_mat, fol_mat)
    pine_a.export_and_verify_pine(obj, ASSET_ID, HEIGHT_M, ROOT_DEPTH_M)
    print("PP_COAST_PINE_C_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
