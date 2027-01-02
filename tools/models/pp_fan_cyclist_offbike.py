# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_cyclist_offbike`: club rider in helmet, jersey and bib shorts, rolling her arm to go go go (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_cyclist_offbike.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_fan_cheer_a import CheerA
from pp_people_base import SIDES, axis_rot, catmull, ell, flat, mix, smax, smoothstep, tube, v3


class CyclistOffbike(CheerA):
    ASSET_ID = "pp_fan_cyclist_offbike"
    SKIN = base.hex_srgb(0xB97F58)
    SKIN_BLUSH = base.hex_srgb(0xB0604A)
    LIPS = base.hex_srgb(0xB0625A)
    HAIR = base.hex_srgb(0x2E211D)
    HAIR_LIGHT = base.hex_srgb(0x4C382F)
    BROW = base.hex_srgb(0x2A1E1A)
    IRIS = base.hex_srgb(0x5A3E26)
    IRIS_RIM = base.hex_srgb(0x332416)
    TEE = base.hex_srgb(0x2E9C8E)
    TRIM = base.hex_srgb(0xF2C14A)
    DENIM = base.hex_srgb(0x24272F)
    SHOE = base.hex_srgb(0xF4EFE4)
    SHOE_ACCENT = base.hex_srgb(0xF2C14A)
    SOLE = base.hex_srgb(0x3A3A40)
    SOCK = base.hex_srgb(0xF2C14A)
    HELMET = base.hex_srgb(0xF4EFE4)
    VENT = base.hex_srgb(0x2C3038)
    STRAP = base.hex_srgb(0x2C3038)
    SCALE = 1.0
    WAIST, HIPS = 0.95, 0.97
    FACE_W, JAW_W, CHEEK = 1.02, 1.04, 0.98
    PONY = v3(0.0, -0.1150, -0.0050)
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2050, 1000, 860

    def hair(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        under = np.minimum(ell(H, self.SKULL_C, self.SKULL_R * 1.07), H[:, 2] - 0.046 - 0.16 * np.minimum(H[:, 1], 0))
        return smax(super().hair(P), under, 0.005)

    def pants(self, P) -> np.ndarray:
        """Tight bib shorts to just above the knee."""
        return smax(self.pants_body(P) + 0.0040 * smoothstep(0.80, 0.62, P[:, 2]), 0.560 - P[:, 2], 0.004)

    def pants_body(self, P) -> np.ndarray:
        return super().pants_body(P) + 0.006

    def grippers(self, P) -> np.ndarray:
        return self.hoop(P, self.pants, 0.572, 0.009)

    def chest_band(self, P) -> np.ndarray:
        return np.minimum(self.hoop(P, self.tee, 1.170, 0.020, 0.0030, 0.134), self.hoop(P, self.tee, 1.122, 0.006, 0.0030, 0.134))

    def helmet_colour(self, V, N) -> np.ndarray:
        return mix(self.HELMET, self.VENT, np.clip(1.6 * self.helmet_vents(V - self.HEAD_C), 0, 1))

    def straps(self, P) -> np.ndarray:
        return np.min([tube(P, path, [0.0042] * len(path)) for path in self.strap_at], axis=0)

    def outfit(self, add) -> None:
        bw, hc = self.body_weights, self.HEAD_C
        face = lambda P: self.face_form(P - hc) - 0.002
        self.strap_at = [self.project(hc + catmull([(s * 0.086, y, 0.050), (s * 0.084, 0.010, -0.030), (s * 0.056, 0.022, -0.085), (s * 0.012, 0.036, -0.122)], 14), face) for s in SIDES.values() for y in (0.045, -0.030)]
        self.wear_on_head(add, "helmet", self.helmet, 1150, self.helmet_colour)
        self.wear_on_head(add, "straps", self.straps, 320, self.STRAP, low=-0.14, shade=0.0)
        self.wear_top(add, 1350, flat(self.TEE))
        self.wear_neckband(add, self.TRIM)
        self.wear_cuffs(add, self.TRIM, 260)
        add("chest_band", self.chest_band, (-0.17, -0.17, 1.09), (0.17, 0.19, 1.21), 0.0028, 480, flat(self.TRIM), bw)
        self.wear_shorts(add, 620, 620)
        add("grippers", self.grippers, (-0.24, -0.14, 0.54), (0.20, 0.16, 0.60), 0.0026, 240, flat(self.TEE), bw)
        add("socks", self.socks, (-0.24, -0.10, 0.08), (0.18, 0.12, 0.23), 0.0026, 280, flat(self.SOCK), bw)
        self.wear_shoes(add, 400, 300)

    def cheer_pose(self, t: float) -> dict:
        """Rolls the right arm forward to wave the rider on."""
        p = 2 * math.pi * t
        roll, late, body = 2 * p, 0.5 - 0.5 * math.cos(2 * p - 0.5), math.sin(p)
        pose = {
            "Torso": axis_rot((0, 0, 1), 7.0 + 5.0 * math.sin(roll)) @ axis_rot((1, 0, 0), -4.0),
            "Chest": axis_rot((0, 0, 1), 5.0 * math.sin(roll)), "Head": axis_rot((1, 0, 0), 2.0 + 3.0 * late) @ axis_rot((0, 1, 0), 5.0 * body),
            "ClavicleR": axis_rot((0, 1, 0), -8.0 - 6.0 * math.sin(roll)),
        }
        pose |= self.reach("R", (0.270 + 0.020 * math.cos(roll), 0.205 + 0.135 * math.cos(roll), 1.400 + 0.130 * math.sin(roll)), (1.0, -0.2, -0.5))
        pose |= self.arm_pose("L", (-0.34, 0.08, -1.0), (0.30, 1.0, 0.2), 66 + 10 * late, 0, 4)
        return {"rot": pose, "drop": 0.022 - 0.014 * math.cos(roll), "shift": 0.014 * body}


if __name__ == "__main__":
    raise SystemExit(CyclistOffbike().main())
