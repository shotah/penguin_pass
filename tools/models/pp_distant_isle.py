# SPDX-License-Identifier: CC0-1.0
"""Sea-horizon distant island (`pp_distant_isle`).

Spec (`docs/courses/coast-kit.md`):
- Target height: +46 m above Z = 0; footprint ~280 m plan diameter.
- Buried flared apron to Z = -80.0 m so the isle seats in the sea horizon, closed bottom.
- Triangle budget: alpine massif craft (~4,836 tris), quieter silhouette than headland.
- Silhouette: low sea-horizon island hump with one calm high point, secondary rocky knob,
  zero alpine snow, stronger distant sea haze `#8FB4C4` COLOR_0.
- Reuses `rock_coast_headland.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_distant_isle.py"
"""

from __future__ import annotations

import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_massif_coast_headland as headland
from pp_mount_penguin import fbm3_np, sstep_np
from pp_massifs import HEX_RINGS, SKIRT_Z, _build_hex_disk_topology, _outer_concave_ground, smax_np

ASSET_ID = "pp_distant_isle"
MAT_NAME = "Coast_Distant_Isle"
PEAK_Z_TARGET = 46.0


def build_distant_isle(mat: bpy.types.Material) -> bpy.types.Object:
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)
    plan_mod = 1.0 + 0.12 * np.cos(2.0 * (ang + 0.25)) + 0.04 * np.sin(3.0 * ang - 0.5)
    # ~280 m wide E-W sea island by ~185 m deep
    x = ux * 130.0 * plan_mod
    y = uy * 88.0 * plan_mod

    # Calm main sea-island dome (-18, 4, +46 m) + low secondary coastal knob (+62, -6, +26 m)
    dx1 = (x + 18.0) / 86.0
    dy1 = (y - 4.0) / 62.0
    r1 = np.sqrt(dx1 * dx1 + dy1 * dy1 + 0.06)
    hump1 = 46.0 * np.exp(-1.35 * (r1 ** 1.95))

    dx2 = (x - 64.0) / 56.0
    dy2 = (y + 6.0) / 48.0
    r2 = np.sqrt(dx2 * dx2 + dy2 * dy2 + 0.06)
    knob2 = 27.0 * np.exp(-1.45 * (r2 ** 2.05))

    z = smax_np(hump1, knob2, 7.0)
    relief = (fbm3_np(x * 0.018, y * 0.018, z * 0.030, 719.3) - 0.5) * 5.0
    z = np.maximum(0.0, z + relief * sstep_np(0.08, 0.40, ur) * (1.0 - sstep_np(0.75, 1.0, ur)))

    ground_env = _outer_concave_ground(ur, start_u=0.56, power=1.60)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0
    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PEAK_Z_TARGET / z_max

    bm = bmesh.new()
    v_is_skirt = bm.verts.layers.int.new("is_skirt")
    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_is_skirt] = 1 if ur[i] >= 0.999 else 0
        disk_verts.append(v)
    for i0, i1, i2 in disk_faces:
        f = bm.faces.new((disk_verts[i0], disk_verts[i1], disk_verts[i2]))
        f.smooth = True

    perim = [disk_verts[idx] for idx in outer_ids]
    n_p = len(perim)
    cx = sum(v.co.x for v in perim) / n_p
    cy = sum(v.co.y for v in perim) / n_p
    skirt_rings = [perim]
    for scale_xy, sz in ((1.03, -32.0), (1.06, SKIRT_Z)):
        ring = []
        for pv in perim:
            v = bm.verts.new(Vector((cx + (pv.co.x - cx) * scale_xy, cy + (pv.co.y - cy) * scale_xy, sz)))
            v[v_is_skirt] = 2
            ring.append(v)
        skirt_rings.append(ring)
    for ri in range(len(skirt_rings) - 1):
        r_up, r_dn = skirt_rings[ri], skirt_rings[ri + 1]
        for k in range(n_p):
            kn = (k + 1) % n_p
            f1 = bm.faces.new((r_dn[k], r_dn[kn], r_up[kn]))
            f2 = bm.faces.new((r_dn[k], r_up[kn], r_up[k]))
            f1.smooth = True
            f2.smooth = True

    bot_ring = skirt_rings[-1]
    v_bot = bm.verts.new(Vector((cx, cy, SKIRT_Z)))
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        f = bm.faces.new((bot_ring[kn], bot_ring[k], v_bot))
        f.smooth = False

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()
    sharp_rad = math.radians(58.0)
    for e in bm.edges:
        e.smooth = True if any(v[v_is_skirt] == 1 for v in e.verts) else (e.calc_face_angle(0.0) < sharp_rad)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    headland.paint_coast_massif(obj, PEAK_Z_TARGET, haze_strength=0.46, seed=719.0)
    obj.data.update()
    return obj


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex_path = os.path.join(headland.TEX_DIR, headland.TEX_NAME)
    mat = headland.build_coast_massif_material(tex_path, MAT_NAME)
    obj = build_distant_isle(mat)
    headland.export_and_verify_massif(obj, ASSET_ID, MAT_NAME, PEAK_Z_TARGET)
    print("PP_DISTANT_ISLE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
