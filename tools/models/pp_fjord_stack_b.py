# SPDX-License-Identifier: CC0-1.0
"""Cold fjord sea stack B (`pp_fjord_stack_b`) — broad twin-shoulder basin stack.

Spec (`docs/courses/fjord-kit.md`):
- Target above-ground height: 14.2 m; footprint ~8.8 x 5.6 m.
- Buried flared seabed skirt to Blender Z = -6.40 m.
- Triangle budget: 600-1,200 tris.
- Broader twin-shoulder cleft stack distinct from `pp_fjord_stack_a`, with a
  turf-tufted high saddle and wet dark waterline collar.
- Reuses `rock_slate_wet.png` read-only from `pp_cliff_fjord_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fjord_stack_b.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as rock_base
import pp_cliff_fjord_a as fjord_a

ASSET_ID = "pp_fjord_stack_b"
TARGET_ABOVE_GROUND_M = 14.20
SKIRT_DEPTH_M = 6.40


def build_fjord_stack_b(tex_path: str) -> bpy.types.Object:
    """Broad twin-shoulder fjord sea stack (+14.2 m, -6.4 m seabed skirt)."""
    lobes = [
        # 1. Left towering slate shoulder (~14.2 m)
        rock_base.build_rock_lobe(
            seed=7603,
            radii=(2.15, 1.80, 14.20),
            side_cuts=8,
            top_cuts=3,
            chip_cuts=2,
            taper_tilt=(0.06, 0.17),
            terrace_top=False,
            custom_planes=[
                (Vector((-0.45, -0.10, 13.3)), Vector((-0.52, -0.18, 0.83))),
                (Vector((0.65, 0.10, 12.6)), Vector((0.55, 0.15, 0.82))),
            ],
            bevel_width=0.13,
            offset=(-1.95, 0.10, 0.0),
            rot_deg=(1.0, -3.0, 10.0),
        ),
        # 2. Right twin shoulder (~12.4 m, creating dramatic cleft saddle)
        rock_base.build_rock_lobe(
            seed=7621,
            radii=(2.10, 1.75, 12.50),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=3,
            taper_tilt=(0.07, 0.19),
            terrace_top=False,
            custom_planes=[
                (Vector((0.40, -0.15, 11.7)), Vector((0.48, -0.22, 0.85))),
                (Vector((-0.55, 0.15, 11.1)), Vector((-0.50, 0.18, 0.85))),
            ],
            bevel_width=0.12,
            offset=(2.10, -0.15, -0.04),
            rot_deg=(-1.0, 3.0, -14.0),
        ),
        # 3. Central saddle bridge rock (~7.6 m) linking the twin shoulders
        rock_base.build_rock_lobe(
            seed=7643,
            radii=(2.25, 1.70, 7.75),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.09, 0.22),
            terrace_top=True,
            bevel_width=0.11,
            offset=(0.05, 0.25, -0.05),
            rot_deg=(0.5, 0.5, 4.0),
        ),
        # 4. Seaward prow reef (~5.0 m)
        rock_base.build_rock_lobe(
            seed=7669,
            radii=(2.35, 1.75, 5.15),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.12, 0.26),
            terrace_top=True,
            bevel_width=0.11,
            offset=(-0.35, -1.25, -0.06),
            rot_deg=(0.5, -1.0, -16.0),
        ),
        # 5. East tidal skerry tail (~4.2 m)
        rock_base.build_rock_lobe(
            seed=7687,
            radii=(1.95, 1.55, 4.35),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.13, 0.28),
            terrace_top=True,
            bevel_width=0.10,
            offset=(3.35, 0.45, -0.08),
            rot_deg=(-0.5, 1.5, -24.0),
        ),
        # 6. West wave-cut buttress (~6.0 m)
        rock_base.build_rock_lobe(
            seed=7703,
            radii=(1.95, 1.65, 6.15),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.11, 0.25),
            terrace_top=True,
            bevel_width=0.10,
            offset=(-3.25, -0.45, -0.06),
            rot_deg=(1.0, -1.5, 22.0),
        ),
    ]
    return fjord_a.finalize_fjord_rock(
        lobes=lobes,
        asset_id=ASSET_ID,
        tex_path=tex_path,
        target_height_m=TARGET_ABOVE_GROUND_M,
        skirt_depth_m=SKIRT_DEPTH_M,
        skirt_flare=1.16,
        wet_band_m=3.8,
        turf_cap=True,
        water_collar_z=0.0,
        target_footprint_m=8.8,
    )


def main() -> int:
    rock_base.clear_scene()
    tex_path = os.path.join(fjord_a.TEX_DIR, fjord_a.TEX_NAME)
    assert os.path.isfile(tex_path), f"Run pp_cliff_fjord_a.py first to author {tex_path}"
    obj = build_fjord_stack_b(tex_path)
    fjord_a.export_and_verify_fjord_rock(
        obj, ASSET_ID, SKIRT_DEPTH_M, TARGET_ABOVE_GROUND_M, tri_min=550, tri_max=1200
    )
    print("PP_FJORD_STACK_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
