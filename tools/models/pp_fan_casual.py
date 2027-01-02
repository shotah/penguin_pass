# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_casual`: lanky teenager, shaggy ginger hair, hoodie, calling through cupped hands (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_casual.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, axis_rot, catmull, flat, smoothstep, tube


class Casual(Person):
    ASSET_ID = "pp_fan_casual"
    SKIN = base.hex_srgb(0xEDBD9E)
    SKIN_BLUSH = base.hex_srgb(0xE0806A)
    LIPS = base.hex_srgb(0xCB7A6A)
    HAIR = base.hex_srgb(0xA9542A)
    HAIR_LIGHT = base.hex_srgb(0xCB7A42)
    BROW = base.hex_srgb(0x8A4424)
    IRIS = base.hex_srgb(0x5C8A78)
    IRIS_RIM = base.hex_srgb(0x35564A)
    HOODIE = base.hex_srgb(0x54688A)
    HOODIE_DARK = base.hex_srgb(0x3E4E6C)
    CORD = base.hex_srgb(0xF2EADB)
    DENIM = base.hex_srgb(0x8C8474)
    DENIM_FADE = base.hex_srgb(0xA59C8A)
    SHOE = base.hex_srgb(0xF0E9DB)
    SHOE_ACCENT = base.hex_srgb(0x54688A)
    SOLE = base.hex_srgb(0xFAF6EE)
    SCALE = 1.015
    LONG_SLEEVES = True
    HEM_Z = 0.855
    SHOULDER_X, BAR_X = 0.152, 0.112
    CHEST, BUST, WAIST, HIPS = 1.00, 0.0, 0.94, 0.90
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 0.98, 1.00, 1.05, 1.00, 1.05
    WAVE_ARM = "L"
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2100, 1400, 640

    def hair(self, P) -> np.ndarray:
        return self.curly_hair(P, 1.01, 72.0, 1.7)

    def tee(self, P) -> np.ndarray:
        d = self.long_sleeved(P, self.HEM_Z)
        x, y, z = P.T
        half = 0.088 - 0.35 * np.maximum(z - 0.985, 0)
        return d - 0.0080 * smoothstep(half + 0.004, half - 0.004, np.abs(x)) * smoothstep(0.905, 0.913, z) * smoothstep(1.052, 1.044, z) * (y > 0.02)

    def cords(self, P) -> np.ndarray:
        return np.min([tube(P, path, [0.0045] * len(path)) for path in self.cord_at], axis=0)

    def outfit(self, add) -> None:
        bw = self.body_weights
        self.cord_at = [self.project(catmull([(s * 0.030, 0.115, 1.345), (s * 0.034, 0.130, 1.280), (s * (0.036 + 0.004 * s), 0.135, 1.205 - 0.012 * s)], 9), self.tee) for s in SIDES.values()]
        self.wear_top(add, 1950, flat(self.HOODIE))
        add("hood", self.hood, (-0.15, -0.20, 1.22), (0.15, 0.13, 1.47), 0.0032, 640, flat(self.HOODIE_DARK), bw)
        self.wear_cuffs(add, self.HOODIE_DARK)
        add("cords", self.cords, (-0.06, 0.05, 1.17), (0.06, 0.20, 1.37), 0.0020, 200, flat(self.CORD), bw, shade=0.0)
        self.wear_pants(add, 950)
        self.wear_shoes(add, 440, 340, 180)

    def cheer_pose(self, t: float) -> dict:
        """Hands cupped round the mouth, leaning into two shouts per loop."""
        p = 2 * math.pi * t
        shout, body = (0.5 - 0.5 * math.cos(2 * p)) ** 1.5, math.sin(p)
        pose = {
            "Torso": axis_rot((1, 0, 0), 2.0 - 9.0 * shout) @ axis_rot((0, 1, 0), 3.0 * body),
            "Chest": axis_rot((1, 0, 0), 2.0 - 3.0 * shout),
            "Head": axis_rot((1, 0, 0), 1.0 + 9.0 * shout),
        }
        for k, s in SIDES.items():
            pose[f"Clavicle{k}"] = axis_rot((0, 1, 0), -s * (7.0 + 3.0 * shout))
            pose |= self.reach(k, (s * 0.108, 0.135, 1.385), (s * 0.45, 0.30, -1.0), s * 6.0)
        return {"rot": pose, "drop": 0.020 * shout, "shift": 0.010 * body}


if __name__ == "__main__":
    raise SystemExit(Casual().main())
