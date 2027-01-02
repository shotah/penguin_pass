# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_villager`: grandmother, silver bun, cardigan, long skirt (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, rig, loops, and
export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_villager.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, axis_rot, ell, flat, mix, norm, rigid, smax, smin, smoothstep, v3


class Villager(Person):
    ASSET_ID = "pp_fan_villager"
    SCALE = 0.945
    SKIN = base.hex_srgb(0xE6B698)
    SKIN_BLUSH = base.hex_srgb(0xDC8470)
    LIPS = base.hex_srgb(0xC4706A)
    HAIR = base.hex_srgb(0x8F8D92)
    HAIR_LIGHT = base.hex_srgb(0xC4C2C4)
    BROW = base.hex_srgb(0x8E8886)
    IRIS = base.hex_srgb(0x5C86AE)
    IRIS_RIM = base.hex_srgb(0x35506E)
    CARDIGAN = base.hex_srgb(0x8A5A8C)
    CARDIGAN_RIB = base.hex_srgb(0x6E4470)
    BLOUSE = base.hex_srgb(0xF4ECDD)
    SKIRT = base.hex_srgb(0x3F5F58)
    SKIRT_HEM = base.hex_srgb(0xC9A45A)
    STOCKING = base.hex_srgb(0xB99A84)
    SHOE = base.hex_srgb(0x6B4636)
    SOLE = base.hex_srgb(0x4A3A34)
    GLASSES = base.hex_srgb(0x7A4A34)

    SHOULDER_X, BAR_X = 0.148, 0.108
    CHEST, BUST, WAIST, HIPS = 1.04, 1.25, 1.14, 1.06
    BELLY = 0.020
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 1.10, 1.14, 1.10, 1.16, 1.10
    EYE_R = 0.0225
    BROW_AT = ((0.0160, 0.0370), (0.0260, 0.0418), (0.0375, 0.0420), (0.0480, 0.0375), (0.0555, 0.0310))
    LONG_SLEEVES = True
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2050, 1250, 620
    BUN = v3(0.0, -0.100, 0.112)

    def hair(self, P) -> np.ndarray:
        """Waves brushed back from a centre line into a bun."""
        H = P - self.HEAD_C
        line = H[:, 2] - np.interp(H[:, 1], [-0.12, -0.06, -0.01, 0.02, 0.05, 0.075, 0.10], [-0.052, -0.048, 0.008, 0.030, 0.060, 0.084, 0.104])
        cap = ell(H, self.SKULL_C + v3(0, 0, 0.003), self.SKULL_R * v3(1.10, 1.09, 1.10))
        away = H - self.BUN
        cap -= 0.0060 * np.sin(13.0 * np.arctan2(away[:, 0], -away[:, 2] + 0.02) + 22.0 * norm(away)) * smoothstep(0.050, 0.095, np.hypot(away[:, 0], away[:, 2] - 0.02))
        d = smax(cap, -line, 0.014)
        q = H - self.BUN
        swirl = np.sin(3.0 * np.arctan2(q[:, 0], q[:, 2]) + 120.0 * np.hypot(q[:, 0], q[:, 2]))
        return smin(d, ell(q, (0, -0.012, 0.010), (0.046, 0.038, 0.042)) - 0.0022 * swirl, 0.006)

    def tee(self, P) -> np.ndarray:
        return smax(self.long_sleeved(P, 0.835), -self.neck_cut(P), 0.005)

    def pants_body(self, P) -> np.ndarray:
        return self.skirt_solid(P)

    def pants(self, P) -> np.ndarray:
        return self.skirt(P)

    def hem_band(self, P) -> np.ndarray:
        return np.hypot(np.maximum(np.abs(P[:, 2] - 0.382) - 0.010, 0), self.pants(P)) - 0.0040

    def leg_skin(self, P) -> np.ndarray:
        # Nothing above the hem line: knees would push through the skirt.
        return smax(super().leg_skin(P), P[:, 2] - 0.400, 0.004)

    def buttons(self, P) -> np.ndarray:
        return np.min([ell(P, p + v3(0, 0.001, 0), (0.0095, 0.0045, 0.0095)) for p in self.button_at], axis=0)

    def hair_colour(self, V, N) -> np.ndarray:
        H = V - self.HEAD_C
        return mix(self.HAIR, self.HAIR_LIGHT, np.clip(0.55 * smoothstep(0.03, 0.11, H[:, 1] + 0.4 * H[:, 2]) + 0.35 * (N[:, 2] > 0.4), 0, 1))

    def outfit(self, add) -> None:
        hc, bw = self.HEAD_C, self.body_weights
        self.button_at = self.front_line(self.tee, 0.880, 1.270, 6)
        add("glasses", self.glasses, hc + v3(-0.11, -0.02, -0.04), hc + v3(0.11, 0.12, 0.04), 0.0011, 640, flat(self.GLASSES), rigid("Head"), shade=0.0, h=0.0006)
        add("cardigan", self.tee, (-0.60, -0.18, 0.80), (0.60, 0.22, 1.47), 0.0035, 1950, flat(self.CARDIGAN), bw)
        add("blouse", self.neckband, (-0.13, -0.13, 1.30), (0.13, 0.16, 1.47), 0.0022, 260, flat(self.BLOUSE), bw)
        add("bands", self.bands, (-0.60, -0.08, 0.85), (0.60, 0.20, 1.10), 0.0030, 220, flat(self.CARDIGAN_RIB), bw)
        add("buttons", self.buttons, (-0.02, 0.05, 0.86), (0.02, 0.24, 1.29), 0.0022, 180, flat(self.BLOUSE), bw, shade=0.0)
        add("skirt", self.pants, (-0.26, -0.23, 0.33), (0.26, 0.23, 1.02), 0.0045, 1150, flat(self.SKIRT), self.skirt_weights, self.skirt_density)
        add("hem_band", self.hem_band, (-0.26, -0.23, 0.35), (0.26, 0.23, 0.42), 0.0040, 420, flat(self.SKIRT_HEM), self.skirt_weights)
        add("legs", self.leg_skin, (-0.24, -0.12, 0.07), (0.20, 0.14, 0.72), 0.0035, 420, flat(self.STOCKING), bw)
        add("shoes", self.shoes_upper, (-0.28, -0.13, 0.0), (0.19, 0.22, 0.13), 0.0028, 420, flat(self.SHOE), self.foot_weights)
        add("soles", self.shoes_sole, (-0.28, -0.13, -0.01), (0.19, 0.23, 0.06), 0.0028, 300, flat(self.SOLE), self.foot_weights, shade=0.5)

    def cheer_pose(self, t: float) -> dict:
        """Happy clapping in front of the chest, three claps per loop."""
        p = 2 * math.pi * t
        beat = 3 * p
        apart = (0.5 - 0.5 * math.cos(beat)) ** 0.8
        body = math.sin(p)
        pose = {
            "Torso": axis_rot((0, 1, 0), 3.0 * body) @ axis_rot((1, 0, 0), -2.0),
            "Chest": axis_rot((1, 0, 0), 1.0 + 1.5 * apart),
            "Head": axis_rot((0, 1, 0), 6.0 * math.sin(p + 0.5)) @ axis_rot((1, 0, 0), 2.0 - 2.0 * apart),
        }
        for k, s in SIDES.items():
            pose |= self.reach(k, (s * (0.022 + 0.090 * apart), 0.285, 1.225 + 0.015 * apart), (s * 0.5, -0.4, -1.0), -s * 30.0)
        return {"rot": pose, "drop": 0.010 - 0.006 * math.cos(beat), "shift": 0.014 * body}


if __name__ == "__main__":
    raise SystemExit(Villager().main())
