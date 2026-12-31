# SPDX-License-Identifier: CC0-1.0
"""Start-cone Horizon Hero Fjord Wall (`pp_fjord_hero_wall`).

Spec (`docs/courses/fjord-kit.md`, `docs/courses/fjord-shelf.md`):
- Target above-ground height: +512 m; footprint ~740 x 320 m.
- Buried flared concave apron to Blender Z = -100.0 m (glTF Y = -100.0 m).
- Triangle budget: 8,000-16,000 tris (HEX_RINGS = 44 hex-disk = 12,804 tris).
- Hero silhouette facing Blender `+Y` (glTF `-Z`) right down the Ferry Quay
  start sightline: dramatic Norwegian glacial citadel wall ("Trollveggen /
  Preikestolen" inspired) with twin sheer cleaved slate prow bastions framing
  a deep hanging snow-packed cirque & waterfall couloir, flanking arête spurs,
  cold coastal turf mid-ledges, and crisp snow-crowned high plateau rims.
- Reuses `rock_slate_wet.png` read-only from `pp_cliff_fjord_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fjord_hero_wall.py"
"""

from __future__ import annotations

import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_mount_penguin import fbm3_np, sstep_np
from pp_massifs import _build_hex_disk_topology, _outer_concave_ground, smax_np
import pp_massif_fjord_wall as fjord_massif

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_fjord_hero_wall"
TEX_NAME = "rock_slate_wet.png"
MAT_NAME = "Fjord_Hero_Wall"
PEAK_Z_TARGET = 380.0
SKIRT_Z = -100.0
HEX_RINGS = 44


def build_fjord_hero_wall(tex_path: str) -> bpy.types.Object:
    """Monumental start-cone Norwegian fjord citadel wall (+512 m, -100 m apron)."""
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)
    plan_mod = 1.0 + 0.08 * np.cos(2.0 * (ang - 0.08)) + 0.04 * np.sin(3.0 * ang + 0.3)
    # Broad ~1,040 m wide Norwegian Geiranger/Lysefjord glacial plateau citadel (stately table-crowned walls!)
    x = ux * 510.0 * plan_mod
    y = uy * 235.0 * plan_mod

    # 1. Broad left "Preikestolen" table-topped glacial massif bastion
    dl_x = (x + 175.0) / 215.0
    dl_y = (y + 18.0) / 122.0
    prow_left = np.exp(-((dl_x ** 4) + (dl_y ** 2))) * 415.0

    # 2. Broad right fjord headwall plateau bastion framing the central hanging U-valley
    dr_x = (x - 205.0) / 195.0
    dr_y = (y + 24.0) / 118.0
    prow_right = np.exp(-((dr_x ** 4) + (dr_y ** 2))) * 372.0

    # 3. High rear glacial ice-plateau headwall behind the hanging valley
    dc_x = (x - 8.0) / 255.0
    dc_y = (y + 82.0) / 96.0
    headwall = np.exp(-(dc_x * dc_x + dc_y * dc_y)) * 340.0

    # 4. Sweeping outer fjord cape shoulders plunging cleanly into the water
    flank_l = np.exp(-(((x + 385.0) / 145.0) ** 2 + ((y - 10.0) / 112.0) ** 2)) * 248.0
    flank_r = np.exp(-(((x - 390.0) / 140.0) ** 2 + ((y - 12.0) / 108.0) ** 2)) * 228.0

    # 5. Forward jutting square-browed glacial rock pulpit on the left prow (+Y = front)
    pulpit = np.exp(-((((x + 170.0) / 96.0) ** 4) + (((y - 68.0) / 68.0) ** 2))) * 295.0

    z = smax_np(prow_left, prow_right, 42.0)
    z = smax_np(z, headwall, 40.0)
    z = smax_np(z, flank_l, 32.0)
    z = smax_np(z, flank_r, 32.0)
    z = smax_np(z, pulpit, 26.0)

    # Smooth glacial plateau crown flattening (eliminates spiky cat-ear peaks!)
    z = 385.0 * np.tanh(z / 340.0)

    # Carve a majestic wide U-shaped hanging glacial valley & waterfall cirque down the front face (+Y)
    cirque_x = (x - 12.0) / 108.0
    cirque_y = (y - 52.0) / 108.0
    cirque = np.exp(-(cirque_x * cirque_x + cirque_y * cirque_y))
    z -= cirque * 135.0

    # Secondary steep water-carved couloir gullies
    rib_a = np.exp(-(((x + 295.0) / 42.0) ** 2)) * sstep_np(-15.0, 128.0, y)
    rib_b = np.exp(-(((x - 310.0) / 44.0) ** 2)) * sstep_np(-15.0, 128.0, y)
    z -= rib_a * 48.0 + rib_b * 42.0

    # Crisp glaciated vertical arête ribs + cleaved horizontal slate ledges
    arete = np.abs(fbm3_np(x * 0.011, y * 0.007, x * 0.004, 1109.0) - 0.5)
    cleave = fbm3_np(x * 0.007, y * 0.010, (x + y) * 0.004, 1163.0) - 0.5
    z += ((0.26 - arete) * 48.0 + cleave * 32.0) * sstep_np(30.0, 180.0, z)

    # Subtle terraced glacial cliff step near mid-height for bold sunlight catch
    z += np.sin(z * 0.025) * 6.5 * sstep_np(70.0, 260.0, z)

    # Sheer front fjord wall plunge toward +Y (glTF -Z)
    front_plunge = sstep_np(34.0, 168.0, y)
    z *= 1.0 - front_plunge * 0.34

    ground_env = _outer_concave_ground(ur, start_u=0.60, power=1.55)
    z = np.maximum(0.0, z * ground_env)
    z[ur >= 0.999] = 0.0
    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= PEAK_Z_TARGET / z_max

    mat = fjord_massif.build_fjord_massif_material(tex_path, MAT_NAME)
    obj = fjord_massif.build_massif_mesh(
        ASSET_ID, x, y, z, ur, disk_faces, outer_ids, SKIRT_Z, mat, sharp_deg=48.0
    )
    fjord_massif.paint_fjord_massif(
        obj, peak_z=PEAK_Z_TARGET, snow_start_frac=0.72, haze_strength=0.20, seed=1201.0
    )
    return obj


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    tex_path = os.path.join(TEX_DIR, TEX_NAME)
    assert os.path.isfile(tex_path), f"Run pp_cliff_fjord_a.py first to author {tex_path}"
    obj = build_fjord_hero_wall(tex_path)
    fjord_massif.export_and_verify_massif(obj, ASSET_ID, SKIRT_Z)
    print("PP_FJORD_HERO_WALL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
