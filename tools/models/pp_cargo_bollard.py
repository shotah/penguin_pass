# SPDX-License-Identifier: CC0-1.0
"""Working harbour mooring bollard (`pp_cargo_bollard`).

Harbour kit (`docs/courses/harbour-kit.md`) owns this mesh. Stout cast-iron
mooring bollard on a quay-stone footing pad, paired with `pp_quay_wall` across
`harbour_warehouse`, `harbour_crane`, `fish_market`, and `harbour_beacon`.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Target above-ground height: 1.05 m above Z = 0.
- Footprint radius <= 0.42 m.
- Buried footing closes at Z = -0.80 m (`origin_at_base: false`, `lift_m: 0.0`).
- Triangle budget: 620-900 tris, 0 inverted shells, linear COLOR_0 >= 0.27.
- Reuses `mat_forged_iron.png` and `stone_harbour_quay.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cargo_bollard.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_turf_house_a as arch

ASSET_ID = "pp_cargo_bollard"
FOOT_Z = -0.80
HEIGHT_M = 1.05

TEX_QUAY = "stone_harbour_quay.png"
TEX_IRON = "mat_forged_iron.png"

MAT_QUAY = 0
MAT_IRON = 1


def build_cargo_bollard() -> bpy.types.Object:
    """1.05 m stout cast-iron mooring bollard with buried quay-stone stem to -0.80 m."""
    b = arch.ArchBuilder()

    # 1. Buried quay-stone anchor block (-0.80 .. +0.06 m)
    b.add_cylinder(
        (0.0, 0.0),
        FOOT_Z,
        0.04,
        0.38,
        0.40,
        12,
        MAT_QUAY,
        tint=(0.86, 0.87, 0.88),
        uv_scale=0.8,
        smooth=True,
    )
    b.add_cylinder(
        (0.0, 0.0),
        0.02,
        0.08,
        0.41,
        0.38,
        12,
        MAT_QUAY,
        tint=(0.93, 0.93, 0.94),
        uv_scale=0.8,
        smooth=True,
    )

    # 2. Bolted cast-iron base flange collar + 6 hex anchor bolts
    b.add_cylinder(
        (0.0, 0.0),
        0.06,
        0.16,
        0.35,
        0.33,
        14,
        MAT_IRON,
        tint=(0.78, 0.80, 0.84),
        uv_scale=0.9,
        smooth=True,
    )
    b.add_cylinder(
        (0.0, 0.0),
        0.15,
        0.22,
        0.32,
        0.26,
        14,
        MAT_IRON,
        tint=(0.80, 0.82, 0.86),
        uv_scale=0.9,
        smooth=True,
    )
    for i in range(6):
        a = (i / 6.0) * math.tau
        bx = math.cos(a) * 0.285
        by = math.sin(a) * 0.285
        b.add_cylinder(
            (bx, by),
            0.14,
            0.205,
            0.036,
            0.034,
            6,
            MAT_IRON,
            tint=(0.86, 0.87, 0.90),
            uv_scale=1.2,
            smooth=False,
        )

    # 3. Tapered cast-iron body with deep hawser rope groove & 4 cast ribs
    b.add_cylinder(
        (0.0, 0.0),
        0.20,
        0.42,
        0.245,
        0.195,
        14,
        MAT_IRON,
        tint=(0.80, 0.82, 0.86),
        uv_scale=0.9,
        smooth=True,
    )
    # Recessed hawser rope waist (0.40 .. 0.64 m)
    b.add_cylinder(
        (0.0, 0.0),
        0.40,
        0.64,
        0.195,
        0.205,
        14,
        MAT_IRON,
        tint=(0.76, 0.78, 0.82),
        uv_scale=0.9,
        smooth=True,
    )
    # Upper flared lip beneath the mushroom head (0.62 .. 0.82 m)
    b.add_cylinder(
        (0.0, 0.0),
        0.62,
        0.82,
        0.205,
        0.295,
        14,
        MAT_IRON,
        tint=(0.84, 0.86, 0.89),
        uv_scale=0.9,
        smooth=True,
    )

    # 4 cast stiffening gusset ribs linking base collar to lower barrel
    for i in range(4):
        a = (i / 4.0) * math.tau + math.pi / 4.0
        ca, sa = math.cos(a), math.sin(a)
        b.add_beam(
            Vector((ca * 0.27, sa * 0.27, 0.16)),
            Vector((ca * 0.20, sa * 0.20, 0.42)),
            0.055,
            0.065,
            MAT_IRON,
            tint=(0.82, 0.84, 0.87),
            uv_scale=1.0,
        )

    # 4. Rounded mushroom crown & side mooring horn lugs (reaching exact +1.05 m)
    b.add_cylinder(
        (0.0, 0.0),
        0.80,
        0.92,
        0.315,
        0.305,
        14,
        MAT_IRON,
        tint=(0.88, 0.89, 0.92),
        uv_scale=0.9,
        smooth=True,
    )
    b.add_cylinder(
        (0.0, 0.0),
        0.90,
        1.00,
        0.305,
        0.205,
        14,
        MAT_IRON,
        tint=(0.92, 0.93, 0.95),
        uv_scale=0.9,
        smooth=True,
    )
    b.add_cylinder(
        (0.0, 0.0),
        0.99,
        HEIGHT_M,
        0.205,
        0.095,
        14,
        MAT_IRON,
        tint=(0.95, 0.96, 0.97),
        uv_scale=0.9,
        smooth=True,
    )
    # Twin horizontal mooring horn bosses along +/-X so silhouette reads as maritime bollard
    b.add_beam(
        Vector((-0.36, 0.0, 0.83)),
        Vector((0.36, 0.0, 0.83)),
        0.11,
        0.10,
        MAT_IRON,
        tint=(0.88, 0.89, 0.92),
        uv_scale=1.0,
    )

    mats = [
        arch.make_pbr_mat("Harbour_Quay", TEX_QUAY, roughness=0.82),
        arch.make_pbr_mat("Harbour_Iron", TEX_IRON, roughness=0.44, metallic=0.76),
    ]
    return b.finalize_object(ASSET_ID, mats)


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for fname in (TEX_QUAY, TEX_IRON):
        path = os.path.join(arch.TEX_DIR, fname)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"missing reused texture {path}")
    obj = build_cargo_bollard()
    tex_map = {
        "quay": TEX_QUAY,
        "iron": TEX_IRON,
    }
    stats = arch.export_and_verify_arch(obj, ASSET_ID, tex_map, expected_min_y=FOOT_Z)
    print("PP_CARGO_BOLLARD_OK", json.dumps(stats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
