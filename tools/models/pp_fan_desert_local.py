# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_desert_local`: weathered older man, straw hat, grey moustache, leather vest (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_desert_local.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, axis_rot, cone, ell, flat, smax, smin, v3


class DesertLocal(Person):
    ASSET_ID = "pp_fan_desert_local"
    SKIN = base.hex_srgb(0xA9714C)
    SKIN_BLUSH = base.hex_srgb(0xA2553E)
    LIPS = base.hex_srgb(0x9E5E4E)
    HAIR = base.hex_srgb(0x9A9692)
    HAIR_LIGHT = base.hex_srgb(0xC6C2BC)
    BROW = base.hex_srgb(0x7C7672)
    IRIS = base.hex_srgb(0x4E3424)
    IRIS_RIM = base.hex_srgb(0x2E201A)
    SHIRT = base.hex_srgb(0xE8D9BC)
    SHIRT_TRIM = base.hex_srgb(0xCDB98F)
    VEST = base.hex_srgb(0x7E4A2E)
    DENIM = base.hex_srgb(0x4C6A8E)
    DENIM_FADE = base.hex_srgb(0x6C8AAC)
    SHOE = base.hex_srgb(0x6A4028)
    SOLE = base.hex_srgb(0x3C2C24)
    HAT = base.hex_srgb(0xE2C47E)
    HAT_BAND = base.hex_srgb(0x6A4028)
    SCARF = base.hex_srgb(0xC24A34)
    SCALE = 0.995
    LONG_SLEEVES = True
    HEM_Z = 0.868
    SHOULDER_X, BAR_X = 0.160, 0.120
    CHEST, BUST, WAIST, HIPS = 1.02, 0.0, 1.02, 0.94
    BELLY = 0.016
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 1.00, 1.14, 1.25, 0.94, 1.30
    WAVE_ARM = "L"
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2000, 360, 620

    def hair(self, P) -> np.ndarray:
        return self.side_hair(P)

    def hat(self, P) -> np.ndarray:
        return self.brim_hat(P, 0.190, 1.9, 1.22)

    def hat_band(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        crown = ell(H, self.SKULL_C + v3(0, -0.002, 0.008), self.SKULL_R * v3(1.11, 1.11, 1.22))
        return np.hypot(np.maximum(np.abs(H[:, 2] - 0.086 - 0.06 * H[:, 1]) - 0.007, 0), crown) - 0.0032

    def tee(self, P) -> np.ndarray:
        return smax(self.long_sleeved(P, self.HEM_Z), -self.neck_cut(P), 0.005)

    def scarf(self, P) -> np.ndarray:
        """Neckerchief with a small knot and two tails."""
        q = P - v3(0, 0.004, 1.400)
        ring = np.hypot(np.hypot(q[:, 0], q[:, 1] * 0.94) - 0.068, (q[:, 2] + 0.30 * np.maximum(q[:, 1], 0)) / 1.35) - 0.0150
        ring = smin(ring, ell(q, (0, 0.080, -0.030), (0.017, 0.013, 0.015)), 0.008)
        return np.min([ring, *(cone(q, (0, 0.084, -0.036), (s * 0.026, 0.100, -0.082), 0.007, 0.013) for s in (-1.0, 1.0))], axis=0)

    def outfit(self, add) -> None:
        bw = self.body_weights
        self.wear_on_head(add, "moustache", self.moustache, 260, self.HAIR_LIGHT, low=-0.09)
        self.wear_on_head(add, "hat", self.hat, 950, self.HAT, 0.21)
        self.wear_on_head(add, "hat_band", self.hat_band, 300, self.HAT_BAND)
        self.wear_top(add, 1500, flat(self.SHIRT))
        self.wear_cuffs(add, self.SHIRT_TRIM)
        add("scarf", self.scarf, (-0.11, -0.11, 1.29), (0.11, 0.14, 1.45), 0.0026, 460, flat(self.SCARF), bw)
        add("vest", self.vest, (-0.18, -0.18, 0.86), (0.18, 0.20, 1.45), 0.0032, 1250, flat(self.VEST), bw)
        self.wear_pants(add, 850)
        self.wear_shoes(add)

    def cheer_pose(self, t: float) -> dict:
        """Arms thrown wide in welcome, rising and falling twice."""
        p = 2 * math.pi * t
        up, late, body = 0.5 - 0.5 * math.cos(2 * p), 0.5 - 0.5 * math.cos(2 * p - 0.5), math.sin(p)
        pose = {"Torso": axis_rot((1, 0, 0), 1.0 + 3.0 * up) @ axis_rot((0, 1, 0), 2.5 * body), "Chest": axis_rot((1, 0, 0), 2.0 + 3.0 * up), "Head": axis_rot((1, 0, 0), 2.0 + 3.0 * late) @ axis_rot((0, 1, 0), 5.0 * body)}
        for k, s in SIDES.items():
            pose[f"Clavicle{k}"] = axis_rot((0, 1, 0), -s * (4.0 + 11.0 * up))
            pose |= self.arm_pose(k, (s * 0.90, 0.36, -0.42 + 0.78 * up), (-s * 0.05, 0.55, 1.0), 46 - 18 * up, 0, -s * (6.0 + 12.0 * late))
        return {"rot": pose, "drop": 0.018 * (1.0 - up), "shift": 0.010 * body}


if __name__ == "__main__":
    raise SystemExit(DesertLocal().main())
