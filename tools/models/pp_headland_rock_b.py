# SPDX-License-Identifier: CC0-1.0
"""Headland boulder B (`pp_headland_rock_b`) — lower, wider slab-and-cluster boulder.

Spec (`docs/courses/coast-kit.md`):
- Target height: 2.35 m above Z = 0; footprint ~6.10 m diameter.
- Buried flared bedrock skirt to Z = -1.60 m.
- Triangle budget: 300-800 tris.
- Parts: buried skirt, long tilted slab lobe, stacked cobble shoulder, wet toe, chamfered lip.
- Reuses `rock_coast_headland.png` read-only from `pp_cliff_coast_a`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_headland_rock_b.py"
"""

from __future__ import annotations

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as cliff_a

ASSET_ID = "pp_headland_rock_b"
TARGET_HEIGHT_M = 2.35
SKIRT_DEPTH_M = 1.60


def build_headland_rock_b(tex_path: str) -> bpy.types.Object:
    lobes = [
        # 1. Long low tilted coastal slab lobe (~2.35 m)
        cliff_a.build_rock_lobe(
            seed=907,
            radii=(2.65, 1.70, 2.35),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=3,
            taper_tilt=(0.12, 0.28),
            terrace_top=True,
            custom_planes=[
                (Vector((0.0, 0.0, 2.10)), Vector((-0.24, 0.14, 0.96))),
            ],
            bevel_width=0.10,
            offset=(-0.35, 0.05, 0.0),
            rot_deg=(1.5, -2.5, -8.0),
        ),
        # 2. Stacked broad shoulder slab (~1.75 m)
        cliff_a.build_rock_lobe(
            seed=919,
            radii=(2.10, 1.65, 1.80),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.14, 0.30),
            terrace_top=True,
            bevel_width=0.09,
            offset=(1.55, -0.45, -0.04),
            rot_deg=(-1.0, 1.5, 18.0),
        ),
        # 3. Companion cobble cluster lobe (-X) (~1.35 m)
        cliff_a.build_rock_lobe(
            seed=937,
            radii=(1.65, 1.45, 1.40),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.16, 0.32),
            terrace_top=True,
            bevel_width=0.08,
            offset=(-1.75, 0.55, -0.04),
            rot_deg=(1.0, 1.5, -32.0),
        ),
        # 4. Front low sea-worn toe shelf (~1.05 m)
        cliff_a.build_rock_lobe(
            seed=953,
            radii=(1.85, 1.35, 1.10),
            side_cuts=8,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.18, 0.34),
            terrace_top=True,
            bevel_width=0.08,
            offset=(0.25, -1.15, -0.05),
            rot_deg=(0.5, -1.0, 12.0),
        ),
        # 5. Rear low tide-worn slab tail (~1.25 m)
        cliff_a.build_rock_lobe(
            seed=971,
            radii=(1.75, 1.35, 1.30),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.16, 0.32),
            terrace_top=True,
            bevel_width=0.08,
            offset=(-0.45, 1.10, -0.05),
            rot_deg=(-1.0, 1.0, 162.0),
        ),
        # 6. Stacked upper bedding plate (~2.05 m)
        cliff_a.build_rock_lobe(
            seed=983,
            radii=(1.85, 1.30, 2.08),
            side_cuts=7,
            top_cuts=2,
            chip_cuts=2,
            taper_tilt=(0.14, 0.28),
            terrace_top=True,
            bevel_width=0.09,
            offset=(0.65, 0.45, -0.03),
            rot_deg=(1.0, -1.5, 8.0),
        ),
        # 7. Far-east cobble anchor (~0.95 m)
        cliff_a.build_rock_lobe(
            seed=997,
            radii=(1.35, 1.15, 1.00),
            side_cuts=6,
            top_cuts=1,
            chip_cuts=2,
            taper_tilt=(0.18, 0.35),
            terrace_top=True,
            bevel_width=0.07,
            offset=(2.25, 0.25, -0.06),
            rot_deg=(-0.5, 1.0, -24.0),
        ),
    ]
    return cliff_a.finalize_rock_asset(
        lobes=lobes,
        asset_id=ASSET_ID,
        tex_path=tex_path,
        target_height_m=TARGET_HEIGHT_M,
        skirt_depth_m=SKIRT_DEPTH_M,
        skirt_flare=1.10,
        wet_band_m=0.75,
        grass_cap=False,
        target_footprint_m=6.00,
    )


def main() -> int:
    cliff_a.clear_scene()
    tex_path = os.path.join(cliff_a.TEX_DIR, cliff_a.TEX_NAME)
    assert os.path.isfile(tex_path), "Run pp_cliff_coast_a.py first"
    obj = build_headland_rock_b(tex_path)
    cliff_a.export_and_verify_rock(
        obj, ASSET_ID, cliff_a.TEX_NAME, SKIRT_DEPTH_M, TARGET_HEIGHT_M
    )
    print("PP_HEADLAND_ROCK_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
