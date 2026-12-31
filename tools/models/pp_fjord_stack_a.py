# SPDX-License-Identifier: CC0-1.0
"""Cold fjord sea stack A (`pp_fjord_stack_a`) — soaring cleaved basin spire.

Spec (`docs/courses/fjord-kit.md`):
- Target above-ground height: 18.6 m; footprint ~7.4 x 6.2 m.
- Buried flared seabed skirt to Blender Z = -6.40 m (seats cleanly into fjord bed).
- Triangle budget: 600-1,200 tris.
- Dramatic vertical cleaved slate needle with companion tooth, fractured ledges,
  and wet darkened waterline splash collar.
- Reuses `rock_slate_wet.png` read-only from `pp_cliff_fjord_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fjord_stack_a.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as rock_base
import pp_cliff_fjord_a as fjord_a

ASSET_ID = "pp_fjord_stack_a"
TARGET_ABOVE_GROUND_M = 18.60
SKIRT_DEPTH_M = 6.40


def build_fjord_stack_a(tex_path: str) -> bpy.types.Object:
    """Soaring jagged Nordic fjord sea-stack monolith (+18.6 m, -6.4 m seabed skirt)."""
    lobes = [
        # 1. Primary soaring vertical cleaved slate spire (~18.6 m)
        rock_base.build_rock_lobe(
            seed=7411,
            radii=(2.10, 1.75, 18.60),
            side_cuts=8,
            top_cuts=3,
            chip_cuts=3,
            taper_tilt=(0.05, 0.16),
            terrace_top=False,
            custom_planes=[
                (Vector((-0.25, 0.0, 17.4)), Vector((-0.56, 0.20, 0.80))),
                (Vector((0.55, -0.20, 16.9)), Vector((0.54, -0.28, 0.79))),
                (Vector((0.0, -1.35, 9.2)), Vector((0.06, -0.96, 0.24))),
            ],
            bevel_width=0.13,
            offset=(-0.40, -0.10, 0.0),
            rot_deg=(1.5, -2.5, 12.0),
        ),
        # 2. Companion jagged slate fang (~13.8 m)
        rock_base.build_rock_lobe(
            seed=7433,
            radii=(1.85, 1.55, 13.95),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=3,
            taper_tilt=(0.06, 0.18),
            terrace_top=False,
            custom_planes=[
                (Vector((0.35, 0.18, 12.9)), Vector((0.52, 0.26, 0.81))),
                (Vector((-0.45, -0.20, 12.7)), Vector((-0.42, -0.22, 0.88))),
            ],
            bevel_width=0.12,
            offset=(1.45, 0.45, -0.04),
            rot_deg=(-1.0, 2.5, -18.0),
        ),
        # 3. High cantilevered fracture shoulder (~10.4 m)
        rock_base.build_rock_lobe(
            seed=7457,
            radii=(1.80, 1.55, 10.55),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.08, 0.20),
            terrace_top=True,
            bevel_width=0.11,
            offset=(-1.75, 0.40, -0.05),
            rot_deg=(1.0, -2.0, 26.0),
        ),
        # 4. Mid wave-notched sea bench (~6.2 m)
        rock_base.build_rock_lobe(
            seed=7481,
            radii=(2.10, 1.75, 6.35),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.10, 0.24),
            terrace_top=True,
            bevel_width=0.11,
            offset=(1.65, -1.05, -0.06),
            rot_deg=(0.5, 1.5, -22.0),
        ),
        # 5. Low dark tidal reef prow (~3.8 m)
        rock_base.build_rock_lobe(
            seed=7499,
            radii=(2.05, 1.65, 3.95),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.12, 0.28),
            terrace_top=True,
            bevel_width=0.10,
            offset=(-1.45, -1.25, -0.08),
            rot_deg=(1.0, -0.5, 14.0),
        ),
        # 6. Rear wave-break buttress (~5.1 m)
        rock_base.build_rock_lobe(
            seed=7523,
            radii=(1.95, 1.70, 5.25),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.11, 0.25),
            terrace_top=True,
            bevel_width=0.10,
            offset=(0.10, 1.45, -0.06),
            rot_deg=(-1.0, 0.5, 148.0),
        ),
    ]
    return fjord_a.finalize_fjord_rock(
        lobes=lobes,
        asset_id=ASSET_ID,
        tex_path=tex_path,
        target_height_m=TARGET_ABOVE_GROUND_M,
        skirt_depth_m=SKIRT_DEPTH_M,
        skirt_flare=1.18,
        wet_band_m=4.0,
        turf_cap=False,
        water_collar_z=0.0,
        target_footprint_m=7.4,
    )


def main() -> int:
    rock_base.clear_scene()
    tex_path = os.path.join(fjord_a.TEX_DIR, fjord_a.TEX_NAME)
    assert os.path.isfile(tex_path), f"Run pp_cliff_fjord_a.py first to author {tex_path}"
    obj = build_fjord_stack_a(tex_path)
    fjord_a.export_and_verify_fjord_rock(
        obj, ASSET_ID, SKIRT_DEPTH_M, TARGET_ABOVE_GROUND_M, tri_min=550, tri_max=1200
    )
    print("PP_FJORD_STACK_A_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
