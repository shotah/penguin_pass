# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_nordic`: tall man, long blond beard, patterned sweater, overhead thunder clap (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_nordic.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, axis_rot, ell, flat, smax, smin, v3


class Nordic(Person):
    ASSET_ID = "pp_fan_nordic"
    SKIN = base.hex_srgb(0xEDBC9F)
    SKIN_BLUSH = base.hex_srgb(0xE07C68)
    LIPS = base.hex_srgb(0xC97668)
    HAIR = base.hex_srgb(0xC2914E)
    HAIR_LIGHT = base.hex_srgb(0xE0B878)
    BROW = base.hex_srgb(0x9A7038)
    IRIS = base.hex_srgb(0x5A90B8)
    IRIS_RIM = base.hex_srgb(0x345A78)
    SWEATER = base.hex_srgb(0x2C4468)
    BAND = base.hex_srgb(0xF2EADB)
    BAND_B = base.hex_srgb(0xC8463C)
    DENIM = base.hex_srgb(0x5A5248)
    DENIM_FADE = base.hex_srgb(0x746A5C)
    SHOE = base.hex_srgb(0x5A4030)
    SOLE = base.hex_srgb(0x3A3430)
    HEADBAND = base.hex_srgb(0xC8463C)
    SCALE = 1.095
    LONG_SLEEVES = True
    HEM_Z = 0.862
    SHOULDER_X, BAR_X = 0.178, 0.138
    CHEST, BUST, WAIST, HIPS = 1.16, 0.0, 1.04, 0.98
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 1.08, 1.22, 1.35, 0.98, 1.20
    BROW_AT = ((0.0140, 0.0325), (0.0250, 0.0365), (0.0375, 0.0368), (0.0490, 0.0325), (0.0570, 0.0265))
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 1900, 950, 620

    def hair(self, P) -> np.ndarray:
        return self.short_hair(P)

    def long_beard(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        x, y, z = H.T
        point = ell(H, (0, 0.066, -0.128), (0.044, 0.032, 0.066)) - 0.0022 * np.sin(230.0 * x + 7.0 * np.sin(45.0 * z))
        return smin(self.beard(P), point, 0.025)

    def headband(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        shell = ell(H, self.SKULL_C + v3(0, 0, 0.004), self.SKULL_R * 1.075)
        return np.hypot(np.maximum(np.abs(H[:, 2] - 0.062 - 0.22 * H[:, 1] * (H[:, 1] < 0)) - 0.012, 0), shell) - 0.0065

    def tee(self, P) -> np.ndarray:
        return self.long_sleeved(P, self.HEM_Z)

    def stripes(self, P) -> np.ndarray:
        return np.min([self.hoop(P, self.tee, z, 0.006, width=0.138) for z in (1.285, 1.175)], axis=0)

    def diamonds(self, P) -> np.ndarray:
        q = np.min([np.abs(P - p).sum(1) for p in self.diamond_at], axis=0) * 0.70 - 0.0200
        return smax(q, np.abs(self.tee(P)) - 0.0030, 0.0015)

    def outfit(self, add) -> None:
        bw = self.body_weights
        self.diamond_at = self.torso_spots(self.tee, [(1.230, (-52, -26, 0, 26, 52, 132, 156, 180, 204, 228))])
        self.wear_on_head(add, "beard", self.long_beard, 950, self.hair_colour, low=-0.21)
        self.wear_on_head(add, "headband", self.headband, 380, self.HEADBAND)
        self.wear_top(add, 1750, flat(self.SWEATER))
        add("collar", self.collar, (-0.12, -0.12, 1.35), (0.12, 0.13, 1.48), 0.0026, 300, flat(self.SWEATER), bw)
        self.wear_cuffs(add, self.BAND_B)
        add("stripes", self.stripes, (-0.18, -0.18, 1.15), (0.18, 0.20, 1.31), 0.0026, 560, flat(self.BAND_B), bw)
        add("diamonds", self.diamonds, (-0.19, -0.18, 1.18), (0.19, 0.20, 1.28), 0.0022, 300, flat(self.BAND), bw, shade=0.0)
        self.wear_pants(add)
        self.wear_shoes(add)

    def cheer_pose(self, t: float) -> dict:
        """Slow thunder clap above the head, one big clap per loop half."""
        p = 2 * math.pi * t
        apart = (0.5 - 0.5 * math.cos(2 * p)) ** 0.7
        body = math.sin(p)
        pose = {
            "Torso": axis_rot((1, 0, 0), 1.0 + 2.0 * apart) @ axis_rot((0, 1, 0), 2.0 * body),
            "Chest": axis_rot((1, 0, 0), 2.0 + 3.0 * apart),
            "Head": axis_rot((1, 0, 0), 5.0 - 4.0 * apart),
        }
        for k, s in SIDES.items():
            pose[f"Clavicle{k}"] = axis_rot((0, 1, 0), -s * (20.0 - 6.0 * apart))
            pose |= self.reach(k, (s * (0.178 + 0.155 * apart), 0.120, 1.715 - 0.050 * apart), (s * 1.0, 0.1, 0.1), -s * (16.0 - 10.0 * apart))
        return {"rot": pose, "drop": 0.030 * apart, "shift": 0.006 * body}


if __name__ == "__main__":
    raise SystemExit(Nordic().main())
