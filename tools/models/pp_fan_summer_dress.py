# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_summer_dress`: big natural curls, sundress, swaying with both arms up (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_summer_dress.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, axis_rot, ell, flat, smax


class SummerDress(Person):
    ASSET_ID = "pp_fan_summer_dress"
    SKIN = base.hex_srgb(0x7E4F36)
    SKIN_BLUSH = base.hex_srgb(0x944434)
    LIPS = base.hex_srgb(0xA04A46)
    HAIR = base.hex_srgb(0x2C1F1B)
    HAIR_LIGHT = base.hex_srgb(0x4A332A)
    BROW = base.hex_srgb(0x271B17)
    IRIS = base.hex_srgb(0x4C3020)
    IRIS_RIM = base.hex_srgb(0x2C1C14)
    DRESS = base.hex_srgb(0xF2A65A)
    DRESS_TRIM = base.hex_srgb(0xFBF0DC)
    SHOE = base.hex_srgb(0xFBF0DC)
    SHOE_ACCENT = base.hex_srgb(0xF2A65A)
    SOLE = base.hex_srgb(0xC79A62)
    SCALE = 0.985
    BARE_ARMS = True
    HEM_Z, SKIRT_Z = 0.945, 0.500
    WAIST, BUST = 0.95, 1.10
    FACE_W, JAW_W, CHEEK, NOSE = 1.05, 1.02, 1.12, 1.10
    EYE_SIZE, EYE_R = 1.06, 0.0255
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2150, 1750, 980

    def hair(self, P) -> np.ndarray:
        """A full round cloud of curls."""
        H = P - self.HEAD_C
        cloud = ell(H, (0, -0.034, 0.045), (0.150, 0.140, 0.142))
        x, y, z = (H * 92.0).T
        curls = np.sin(x + 0.8 * np.sin(z)) * np.sin(y + 0.9 * np.sin(x)) + np.sin(z + 0.7 * np.sin(y)) * np.sin(x * 0.9 + 1.3)
        face = H[:, 2] - np.interp(H[:, 1], [0.00, 0.030, 0.055, 0.080, 0.11], [-0.140, -0.020, 0.052, 0.078, 0.095])
        return smax(cloud - 0.0070 * curls, -face + 0.0040 * curls, 0.018)

    def tee(self, P) -> np.ndarray:
        return self.tank(P)

    def pants_body(self, P) -> np.ndarray:
        return self.skirt_solid(P)

    def pants(self, P) -> np.ndarray:
        return self.skirt(P)

    def leg_skin(self, P) -> np.ndarray:
        # Nothing above the hem line: knees would push through the skirt.
        return smax(super().leg_skin(P), P[:, 2] - self.SKIRT_Z - 0.050, 0.004)

    def trims(self, P) -> np.ndarray:
        return np.minimum(self.hoop(P, self.pants, self.SKIRT_Z + 0.030, 0.008, 0.0040), self.hoop(P, self.tee, 0.972, 0.012, 0.0050))

    def outfit(self, add) -> None:
        bw = self.body_weights
        self.wear_top(add, 1200, flat(self.DRESS))
        self.wear_neckband(add, self.DRESS_TRIM)
        add("skirt", self.pants, (-0.27, -0.24, 0.48), (0.27, 0.24, 1.02), 0.0045, 1000, flat(self.DRESS), self.skirt_weights, self.skirt_density)
        add("trims", self.trims, (-0.27, -0.24, 0.51), (0.27, 0.24, 1.00), 0.0045, 620, flat(self.DRESS_TRIM), self.skirt_weights)
        add("legs", self.leg_skin, (-0.24, -0.12, 0.07), (0.20, 0.14, 0.72), 0.0035, 640, flat(self.SKIN), bw)
        self.wear_shoes(add, 420, 320, 160)

    def cheer_pose(self, t: float) -> dict:
        """Dancing on the spot: hips one way, arms the other."""
        p = 2 * math.pi * t
        sway, lag = math.sin(p), math.sin(p - 0.7)
        beat = 0.5 - 0.5 * math.cos(2 * p)
        pose = {
            "Legs": axis_rot((0, 1, 0), -3.0 * sway),
            "Torso": axis_rot((0, 1, 0), 5.0 * sway) @ axis_rot((0, 0, 1), 5.0 * lag),
            "Chest": axis_rot((0, 1, 0), 4.0 * lag) @ axis_rot((1, 0, 0), 3.0),
            "Head": axis_rot((0, 1, 0), -7.0 * lag) @ axis_rot((1, 0, 0), 3.0),
        }
        for k, s in SIDES.items():
            pose[f"Clavicle{k}"] = axis_rot((0, 1, 0), -s * (15.0 + 3.0 * s * lag))
            pose |= self.arm_pose(k, (s * 0.72, 0.28, 0.62 + 0.16 * s * lag), (-s * 0.35, 0.10, 1.0), 58 + 16 * s * lag, -s * 10.0 * sway, 4)
        return {"rot": pose, "drop": 0.014 - 0.012 * beat, "shift": 0.026 * sway}


if __name__ == "__main__":
    raise SystemExit(SummerDress().main())
