# SPDX-License-Identifier: CC0-1.0
"""Offshore sea stack (`pp_sea_stack_a`) — craggy angular cleaved coastal spire cluster.

Spec (`docs/courses/coast-kit.md`):
- Target height: 16.5 m above Z = 0; footprint ~9.40 m diameter.
- Buried flared bedrock skirt to Z = -5.50 m (cliff contract).
- Triangle budget: 300-800 tris.
- Sculpted from interlocking cleaved coastal rock spires & stepped bedding ledges
  (dramatic angular jagged sea-stack silhouette, never a smooth cylinder or knob).
- Reuses `rock_coast_headland.png` read-only from `pp_cliff_coast_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_sea_stack_a.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as cliff_a

ASSET_ID = "pp_sea_stack_a"
TARGET_HEIGHT_M = 16.50
SKIRT_DEPTH_M = 5.50


def build_sea_stack_a(tex_path: str) -> bpy.types.Object:
    """Dramatic angular 7-tier cleaved sea-stack pinnacle cluster."""
    lobes = [
        # 1. Primary soaring angular cleaved sea-stack fang (~16.5 m)
        cliff_a.build_rock_lobe(
            seed=1103,
            radii=(2.55, 2.05, 16.50),
            side_cuts=8,
            top_cuts=3,
            chip_cuts=3,
            taper_tilt=(0.07, 0.19),
            terrace_top=False,
            custom_planes=[
                # Steep dramatic diagonal knife-crest crown (never a rounded mushroom!)
                (Vector((-0.30, 0.0, 15.2)), Vector((-0.55, 0.22, 0.80))),
                (Vector((0.65, -0.25, 14.8)), Vector((0.52, -0.30, 0.80))),
                # Sharp seaward cleavage face
                (Vector((0.0, -1.65, 8.0)), Vector((0.08, -0.95, 0.28))),
            ],
            bevel_width=0.14,
            offset=(-0.55, -0.10, 0.0),
            rot_deg=(1.5, -2.5, 14.0),
        ),
        # 2. Secondary jagged companion spire (~12.4 m) forming twin-tooth coastal stack
        cliff_a.build_rock_lobe(
            seed=1117,
            radii=(2.20, 1.85, 12.60),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.08, 0.20),
            terrace_top=False,
            custom_planes=[
                (Vector((0.40, 0.20, 11.6)), Vector((0.50, 0.28, 0.82))),
                (Vector((-0.55, -0.25, 11.4)), Vector((-0.44, -0.22, 0.87))),
            ],
            bevel_width=0.13,
            offset=(1.95, 0.55, -0.04),
            rot_deg=(-1.0, 2.5, -18.0),
        ),
        # 3. High cantilevered west shoulder crag (~9.8 m)
        cliff_a.build_rock_lobe(
            seed=1129,
            radii=(2.15, 1.80, 9.95),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.09, 0.22),
            terrace_top=True,
            bevel_width=0.12,
            offset=(-2.25, 0.45, -0.05),
            rot_deg=(1.0, -2.0, 26.0),
        ),
        # 4. Broad stepped tide-washed plinth bench (+X / -Y, ~5.6 m)
        cliff_a.build_rock_lobe(
            seed=1151,
            radii=(2.55, 2.15, 5.80),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.11, 0.25),
            terrace_top=True,
            bevel_width=0.11,
            offset=(2.35, -1.25, -0.06),
            rot_deg=(0.5, 1.5, -22.0),
        ),
        # 5. Low wave-break reef spur (-X / +Y, ~4.2 m)
        cliff_a.build_rock_lobe(
            seed=1163,
            radii=(2.35, 1.95, 4.35),
            side_cuts=7,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.13, 0.28),
            terrace_top=True,
            bevel_width=0.10,
            offset=(-2.35, 1.15, -0.06),
            rot_deg=(-1.0, -1.0, 32.0),
        ),
        # 6. Front angular tide-cut buttress (~6.4 m)
        cliff_a.build_rock_lobe(
            seed=1181,
            radii=(2.20, 1.85, 6.55),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.10, 0.24),
            terrace_top=True,
            bevel_width=0.11,
            offset=(-0.65, -1.85, -0.06),
            rot_deg=(1.5, 0.5, 8.0),
        ),
        # 7. Rear stepped coastal buttress (~7.2 m)
        cliff_a.build_rock_lobe(
            seed=1193,
            radii=(2.30, 1.95, 7.35),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.10, 0.24),
            terrace_top=True,
            bevel_width=0.11,
            offset=(0.35, 1.80, -0.06),
            rot_deg=(-1.5, -1.0, 152.0),
        ),
    ]
    return cliff_a.finalize_rock_asset(
        lobes=lobes,
        asset_id=ASSET_ID,
        tex_path=tex_path,
        target_height_m=TARGET_HEIGHT_M,
        skirt_depth_m=SKIRT_DEPTH_M,
        skirt_flare=1.14,
        wet_band_m=5.2,
        grass_cap=True,
        target_footprint_m=9.4,
    )


def main() -> int:
    cliff_a.clear_scene()
    tex_path = os.path.join(cliff_a.TEX_DIR, cliff_a.TEX_NAME)
    assert os.path.isfile(tex_path), "Run pp_cliff_coast_a.py first"
    obj = build_sea_stack_a(tex_path)
    cliff_a.export_and_verify_rock(
        obj, ASSET_ID, cliff_a.TEX_NAME, SKIRT_DEPTH_M, TARGET_HEIGHT_M
    )
    print("PP_SEA_STACK_A_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
