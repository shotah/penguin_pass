# SPDX-License-Identifier: CC0-1.0
"""Headland boulder A (`pp_headland_rock_a`) — multi-lobe coastal boulder with wet toe.

Spec (`docs/courses/coast-kit.md`):
- Target height: 3.40 m above Z = 0; footprint ~5.20 m diameter.
- Buried flared bedrock skirt to Z = -1.60 m.
- Triangle budget: 300-800 tris.
- Parts: buried skirt, primary lobe, secondary shoulder, fracture ledge, chamfered arête.
- Reuses `rock_coast_headland.png` read-only from `pp_cliff_coast_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_headland_rock_a.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as cliff_a

ASSET_ID = "pp_headland_rock_a"
TARGET_HEIGHT_M = 3.40
SKIRT_DEPTH_M = 1.60


def build_headland_rock_a(tex_path: str) -> bpy.types.Object:
    lobes = [
        # 1. Primary monumental cleaved boulder lobe (~3.40 m)
        cliff_a.build_rock_lobe(
            seed=801,
            radii=(1.95, 1.65, 3.45),
            side_cuts=8,
            top_cuts=3,
            chip_cuts=3,
            taper_tilt=(0.10, 0.24),
            terrace_top=False,
            custom_planes=[
                (Vector((0.20, -0.30, 3.05)), Vector((0.36, -0.34, 0.87))),
                (Vector((-0.55, 0.35, 2.95)), Vector((-0.44, 0.32, 0.84))),
            ],
            bevel_width=0.11,
            offset=(-0.35, 0.08, 0.0),
            rot_deg=(1.0, -2.0, 14.0),
        ),
        # 2. Stepped secondary coastal shoulder (~2.35 m)
        cliff_a.build_rock_lobe(
            seed=821,
            radii=(1.75, 1.50, 2.40),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.12, 0.28),
            terrace_top=True,
            bevel_width=0.10,
            offset=(1.15, -0.45, -0.04),
            rot_deg=(-1.0, 2.0, -24.0),
        ),
        # 3. Low angular fracture ledge & toe block (~1.45 m)
        cliff_a.build_rock_lobe(
            seed=839,
            radii=(1.60, 1.35, 1.50),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.14, 0.30),
            terrace_top=True,
            bevel_width=0.09,
            offset=(-0.85, -0.95, -0.05),
            rot_deg=(1.5, 1.0, 32.0),
        ),
        # 4. Rear counterweight outcrop (~1.85 m)
        cliff_a.build_rock_lobe(
            seed=853,
            radii=(1.55, 1.35, 1.90),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=3,
            taper_tilt=(0.13, 0.28),
            terrace_top=True,
            bevel_width=0.09,
            offset=(0.30, 0.95, -0.05),
            rot_deg=(-1.0, -1.5, 130.0),
        ),
        # 5. Side tide-split companion boulder (~1.25 m)
        cliff_a.build_rock_lobe(
            seed=877,
            radii=(1.35, 1.20, 1.30),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.15, 0.32),
            terrace_top=True,
            bevel_width=0.08,
            offset=(-1.45, 0.55, -0.05),
            rot_deg=(1.0, -1.0, -42.0),
        ),
        # 6. Upper wedged cap-stone splinter (~2.75 m)
        cliff_a.build_rock_lobe(
            seed=887,
            radii=(1.40, 1.15, 2.80),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=3,
            taper_tilt=(0.10, 0.25),
            terrace_top=False,
            custom_planes=[
                (Vector((0.20, 0.15, 2.45)), Vector((0.40, 0.25, 0.88))),
            ],
            bevel_width=0.09,
            offset=(0.55, 0.35, -0.02),
            rot_deg=(-1.0, 2.0, -12.0),
        ),
        # 7. Front-east tide cobble toe (~1.10 m)
        cliff_a.build_rock_lobe(
            seed=901,
            radii=(1.30, 1.10, 1.15),
            side_cuts=6,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.16, 0.34),
            terrace_top=True,
            bevel_width=0.08,
            offset=(1.15, -1.15, -0.06),
            rot_deg=(0.5, 1.0, 28.0),
        ),
    ]
    return cliff_a.finalize_rock_asset(
        lobes=lobes,
        asset_id=ASSET_ID,
        tex_path=tex_path,
        target_height_m=TARGET_HEIGHT_M,
        skirt_depth_m=SKIRT_DEPTH_M,
        skirt_flare=1.10,
        wet_band_m=0.85,
        grass_cap=False,
        target_footprint_m=5.10,
    )


def main() -> int:
    cliff_a.clear_scene()
    tex_path = os.path.join(cliff_a.TEX_DIR, cliff_a.TEX_NAME)
    assert os.path.isfile(tex_path), "Run pp_cliff_coast_a.py first"
    obj = build_headland_rock_a(tex_path)
    cliff_a.export_and_verify_rock(
        obj, ASSET_ID, cliff_a.TEX_NAME, SKIRT_DEPTH_M, TARGET_HEIGHT_M
    )
    print("PP_HEADLAND_ROCK_A_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
