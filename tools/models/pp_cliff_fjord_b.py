# SPDX-License-Identifier: CC0-1.0
"""Wet-slate fjord cliff shoulder B (`pp_cliff_fjord_b`).

Spec (`docs/courses/fjord-kit.md`):
- Target above-ground height: 14.8 m; longer shoulder footprint ~10.4 x 6.4 m.
- Buried flared bedrock skirt to Blender Z = -5.50 m.
- Triangle budget: 500-800 tris.
- Reuses `rock_slate_wet.png` read-only from `pp_cliff_fjord_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cliff_fjord_b.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as rock_base
import pp_cliff_fjord_a as fjord_a

ASSET_ID = "pp_cliff_fjord_b"
TARGET_ABOVE_GROUND_M = 14.80
SKIRT_DEPTH_M = 5.50


def build_cliff_fjord_b(tex_path: str) -> bpy.types.Object:
    """Longer two-step wet-slate fjord cliff shoulder (+14.8 m, -5.5 m skirt)."""
    lobes = [
        # 1. Primary west bastion (~14.8 m)
        rock_base.build_rock_lobe(
            seed=7207,
            radii=(2.60, 1.95, 14.80),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.06, 0.17),
            terrace_top=True,
            custom_planes=[
                (Vector((-0.30, -1.45, 7.4)), Vector((0.04, -0.96, 0.24))),
                (Vector((-0.80, 0.0, 13.8)), Vector((-0.38, 0.16, 0.91))),
            ],
            bevel_width=0.13,
            offset=(-1.90, 0.0, 0.0),
            rot_deg=(0.0, -1.0, 8.0),
        ),
        # 2. Central stepped glacially scoured shoulder (~11.6 m)
        rock_base.build_rock_lobe(
            seed=7219,
            radii=(2.75, 2.05, 11.75),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.08, 0.20),
            terrace_top=True,
            bevel_width=0.12,
            offset=(0.75, 0.35, -0.04),
            rot_deg=(-0.5, 1.5, -10.0),
        ),
        # 3. East descending slate ledge (~8.6 m)
        rock_base.build_rock_lobe(
            seed=7237,
            radii=(2.55, 1.90, 8.75),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=1,
            taper_tilt=(0.10, 0.23),
            terrace_top=True,
            bevel_width=0.11,
            offset=(3.20, -0.25, -0.05),
            rot_deg=(0.5, 2.0, -22.0),
        ),
        # 4. Far-west crag tooth (~10.4 m)
        rock_base.build_rock_lobe(
            seed=7253,
            radii=(2.15, 1.75, 10.50),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.07, 0.19),
            terrace_top=False,
            custom_planes=[
                (Vector((-0.55, -0.15, 9.8)), Vector((-0.50, -0.18, 0.84))),
            ],
            bevel_width=0.12,
            offset=(-3.75, -0.35, -0.04),
            rot_deg=(1.0, -2.0, 20.0),
        ),
        # 5. Low front talus apron (~4.8 m)
        rock_base.build_rock_lobe(
            seed=7283,
            radii=(2.80, 1.85, 4.95),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=1,
            taper_tilt=(0.13, 0.27),
            terrace_top=True,
            bevel_width=0.10,
            offset=(0.15, -1.25, -0.08),
            rot_deg=(0.5, 0.5, -14.0),
        ),
        # 6. Rear hillside anchor (~6.8 m)
        rock_base.build_rock_lobe(
            seed=7307,
            radii=(2.70, 1.95, 6.95),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=1,
            taper_tilt=(0.11, 0.25),
            terrace_top=True,
            bevel_width=0.10,
            offset=(-0.45, 1.35, -0.06),
            rot_deg=(-1.0, 0.0, 155.0),
        ),
    ]
    return fjord_a.finalize_fjord_rock(
        lobes=lobes,
        asset_id=ASSET_ID,
        tex_path=tex_path,
        target_height_m=TARGET_ABOVE_GROUND_M,
        skirt_depth_m=SKIRT_DEPTH_M,
        skirt_flare=1.10,
        wet_band_m=3.6,
        turf_cap=True,
        target_footprint_m=10.4,
    )


def main() -> int:
    rock_base.clear_scene()
    tex_path = os.path.join(fjord_a.TEX_DIR, fjord_a.TEX_NAME)
    assert os.path.isfile(tex_path), f"Run pp_cliff_fjord_a.py first to author {tex_path}"
    obj = build_cliff_fjord_b(tex_path)
    fjord_a.export_and_verify_fjord_rock(
        obj, ASSET_ID, SKIRT_DEPTH_M, TARGET_ABOVE_GROUND_M, tri_min=450, tri_max=850
    )
    print("PP_CLIFF_FJORD_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
