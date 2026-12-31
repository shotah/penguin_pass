# SPDX-License-Identifier: CC0-1.0
"""Second coastal cliff crease (`pp_cliff_coast_b`) — stepped coastal shoulder with broken skyline.

Spec (`docs/courses/coast-kit.md`):
- Target height: 12.2 m above Z = 0; footprint ~12.6 m diameter.
- Buried flared bedrock skirt to Z = -5.50 m.
- Triangle budget: 300-800 tris.
- Parts: buried skirt, lower bench, upper bench, broken skyline teeth, wet toe, closed bottom.
- Reuses `rock_coast_headland.png` read-only from `pp_cliff_coast_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cliff_coast_b.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as cliff_a

ASSET_ID = "pp_cliff_coast_b"
TARGET_HEIGHT_M = 12.20
SKIRT_DEPTH_M = 5.50


def build_cliff_coast_b(tex_path: str) -> bpy.types.Object:
    lobes = [
        # 1. Upper stepped coastal shoulder bench (~12.2 m) with broken crown tooth
        cliff_a.build_rock_lobe(
            seed=701,
            radii=(2.90, 2.35, 12.20),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.07, 0.20),
            terrace_top=False,
            custom_planes=[
                (Vector((0.0, -1.90, 6.0)), Vector((0.05, -0.95, 0.26))),
                (Vector((-0.80, 0.10, 11.4)), Vector((-0.38, 0.24, 0.89))),
                (Vector((0.90, -0.10, 11.0)), Vector((0.46, -0.20, 0.86))),
            ],
            bevel_width=0.14,
            offset=(-1.10, 0.15, 0.0),
            rot_deg=(0.5, -1.5, -12.0),
        ),
        # 2. Twin skyline tooth (~10.4 m) offset east
        cliff_a.build_rock_lobe(
            seed=719,
            radii=(2.60, 2.20, 10.50),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.08, 0.21),
            terrace_top=False,
            custom_planes=[
                (Vector((0.50, 0.20, 9.8)), Vector((0.42, 0.28, 0.86))),
            ],
            bevel_width=0.13,
            offset=(2.05, 0.45, -0.05),
            rot_deg=(-1.0, 2.0, 16.0),
        ),
        # 3. Broad lower coastal bench (~6.8 m)
        cliff_a.build_rock_lobe(
            seed=733,
            radii=(3.35, 2.55, 6.95),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.11, 0.25),
            terrace_top=True,
            bevel_width=0.12,
            offset=(0.40, -1.35, -0.08),
            rot_deg=(0.5, 1.0, 6.0),
        ),
        # 4. West stepped flank shoulder (~7.6 m)
        cliff_a.build_rock_lobe(
            seed=743,
            radii=(2.75, 2.25, 7.80),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=1,
            taper_tilt=(0.10, 0.24),
            terrace_top=True,
            bevel_width=0.12,
            offset=(-2.95, -0.35, -0.06),
            rot_deg=(1.0, -1.0, 28.0),
        ),
        # 5. East lower sea-worn apron (~4.6 m)
        cliff_a.build_rock_lobe(
            seed=757,
            radii=(2.80, 2.30, 4.75),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.13, 0.28),
            terrace_top=True,
            bevel_width=0.11,
            offset=(3.10, -0.65, -0.08),
            rot_deg=(-0.5, 1.5, -22.0),
        ),
        # 6. Rear stepped headland counterweight (~8.8 m)
        cliff_a.build_rock_lobe(
            seed=769,
            radii=(2.85, 2.20, 8.95),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.09, 0.22),
            terrace_top=True,
            bevel_width=0.12,
            offset=(0.20, 1.65, -0.06),
            rot_deg=(-1.0, -1.0, 165.0),
        ),
        # 7. Far-west coastal reef shelf (~4.2 m)
        cliff_a.build_rock_lobe(
            seed=787,
            radii=(2.50, 2.00, 4.35),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.14, 0.30),
            terrace_top=True,
            bevel_width=0.10,
            offset=(-3.45, -1.05, -0.08),
            rot_deg=(1.0, -1.0, 38.0),
        ),
        # 8. Front-east fractured bedding bench (~5.5 m)
        cliff_a.build_rock_lobe(
            seed=797,
            radii=(2.45, 2.00, 5.65),
            side_cuts=6,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.12, 0.26),
            terrace_top=True,
            bevel_width=0.10,
            offset=(1.85, -1.50, -0.08),
            rot_deg=(0.5, 1.5, -16.0),
        ),
    ]
    return cliff_a.finalize_rock_asset(
        lobes=lobes,
        asset_id=ASSET_ID,
        tex_path=tex_path,
        target_height_m=TARGET_HEIGHT_M,
        skirt_depth_m=SKIRT_DEPTH_M,
        skirt_flare=1.12,
        wet_band_m=2.6,
        grass_cap=True,
        target_footprint_m=12.4,
    )


def main() -> int:
    cliff_a.clear_scene()
    tex_path = os.path.join(cliff_a.TEX_DIR, cliff_a.TEX_NAME)
    assert os.path.isfile(tex_path), "Run pp_cliff_coast_a.py first"
    obj = build_cliff_coast_b(tex_path)
    cliff_a.export_and_verify_rock(
        obj, ASSET_ID, cliff_a.TEX_NAME, SKIRT_DEPTH_M, TARGET_HEIGHT_M
    )
    print("PP_CLIFF_COAST_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
