# SPDX-License-Identifier: CC0-1.0
"""Second dark coastal spruce silhouette & quay shade (`pp_spruce_2`).

Spec (`docs/courses/fjord-kit.md`):
- Role: Broader wind-flagged quay-shade coastal spruce; also `Theme.water.dock_tree_id`.
- Target height: 10.6 m above Z = 0; footprint ~5.6 x 5.0 m.
- Buried roots to Z = -2.00 m with closed bottom cap (`origin_at_base: false`, `lift_m: 0.0`).
- Triangle budget: 2,300-3,200 tris.
- Canonical wind axis: wind from -X flagging crown leeward toward +X.
- Reuses `bark_spruce_coastal.png` and `foliage_spruce_coastal.png` read-only from `pp_spruce_1`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_spruce_2.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_spruce_1 as s1

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ASSET_ID = "pp_spruce_2"
HEIGHT_M = 10.60
ROOT_DEPTH_M = 2.00
FOOTPRINT_X_M = 5.60
FOOTPRINT_Y_M = 5.00
SEED = 2719


def configure_spruce_2() -> None:
    """Configure `pp_spruce_1` module parameters read-only for the broader quay-shade silhouette."""
    s1.ASSET_ID = ASSET_ID
    s1.HEIGHT_M = HEIGHT_M
    s1.ROOT_DEPTH_M = ROOT_DEPTH_M
    s1.FOOTPRINT_X_M = FOOTPRINT_X_M
    s1.FOOTPRINT_Y_M = FOOTPRINT_Y_M
    s1.SEED = SEED

    # Broader, lower-slung coastal wind-swept quay bole with a sweeping leeward +X arc.
    def trunk_spine_2(t: float) -> Vector:
        t = s1.clamp01(t)
        z = t * HEIGHT_M
        lean_x = 1.12 * (t ** 1.48) + 0.14 * math.sin(t * math.pi * 1.4)
        sway_y = -0.26 * math.sin(t * math.pi * 1.25) + 0.08 * math.sin(t * math.pi * 2.5)
        return Vector((lean_x, sway_y, z))

    s1.trunk_spine = trunk_spine_2


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    bark_path = os.path.join(s1.TEX_DIR, s1.BARK_TEX)
    fol_path = os.path.join(s1.TEX_DIR, s1.FOLIAGE_TEX)
    assert os.path.isfile(bark_path) and os.path.isfile(fol_path), (
        "Shared spruce textures missing; run pp_spruce_1.py first"
    )

    configure_spruce_2()
    bark_mat, fol_mat = s1.make_materials(bark_path, fol_path)
    obj = s1.build_spruce(bark_mat, fol_mat)

    # Broaden quay crown slightly along X/Y while preserving exact Z = [-2.00 .. +10.60]
    mesh = obj.data
    xs = [v.co.x for v in mesh.vertices]
    ys = [v.co.y for v in mesh.vertices]
    sx = FOOTPRINT_X_M / max(max(xs) - min(xs), 1e-4)
    sy = FOOTPRINT_Y_M / max(max(ys) - min(ys), 1e-4)
    for v in mesh.vertices:
        v.co.x *= sx
        v.co.y *= sy
    mesh.update()

    stats = s1.export_asset(obj)
    stats_path = os.path.join(ROOT, "target", f"{ASSET_ID}_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    print("PP_SPRUCE_2_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
