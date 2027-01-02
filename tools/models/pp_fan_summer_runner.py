# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_summer_runner`: fun runner in visor, singlet and race number, fist pull (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_summer_runner.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_fan_cheer_a import CheerA
from pp_people_base import SIDES, axis_rot, cone, ell, flat, rigid, smax, smin, v3


class SummerRunner(CheerA):
    ASSET_ID = "pp_fan_summer_runner"
    SKIN = base.hex_srgb(0xDBA67C)
    SKIN_BLUSH = base.hex_srgb(0xCE7458)
    LIPS = base.hex_srgb(0xC47064)
    HAIR = base.hex_srgb(0x231C1B)
    HAIR_LIGHT = base.hex_srgb(0x40332F)
    BROW = base.hex_srgb(0x241C1A)
    IRIS = base.hex_srgb(0x4A3122)
    IRIS_RIM = base.hex_srgb(0x2A1C14)
    TEE = base.hex_srgb(0x8E4FA8)
    TRIM = base.hex_srgb(0xC7E04A)
    DENIM = base.hex_srgb(0x2E3142)
    SHOE = base.hex_srgb(0xC7E04A)
    SHOE_ACCENT = base.hex_srgb(0x8E4FA8)
    SOLE = base.hex_srgb(0xFAF6EE)
    SOCK = base.hex_srgb(0xFAF6EE)
    VISOR = base.hex_srgb(0xFAF6EE)
    BIB = base.hex_srgb(0xFBF8F0)
    BIB_MARK = base.hex_srgb(0xD2483C)
    SCRUNCHIE = base.hex_srgb(0xC7E04A)
    SCALE = 0.965
    BARE_ARMS = True
    HEM_Z = 0.890
    CHEST, BUST, WAIST, HIPS = 0.96, 0.85, 0.94, 0.94
    FACE_W, JAW_W, CHEEK, NOSE = 1.06, 1.02, 1.08, 0.88
    GRIP = {"L": 0.0, "R": 72.0}
    WAVE_ARM = "L"
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2150, 1400, 960

    def hair(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        under = np.minimum(ell(H, self.SKULL_C, self.SKULL_R * 1.07), 0.024 - np.abs(H[:, 2] - 0.066 - 0.10 * np.minimum(H[:, 1], 0)))
        # The strap only presses the hair down in front of the ponytail.
        return smax(super().hair(P), np.minimum(under, 0.5 * (H[:, 1] + 0.070)), 0.005)

    def tee(self, P) -> np.ndarray:
        return self.tank(P)

    def pants(self, P) -> np.ndarray:
        """Short running shorts."""
        return smax(self.shorts(P), 0.655 - P[:, 2] - 0.25 * np.maximum(np.abs(P[:, 0]) - 0.10, 0), 0.006)

    def visor(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        shell = ell(H, self.SKULL_C + v3(0, 0, 0.004), self.SKULL_R * 1.105)
        band = np.hypot(np.maximum(np.abs(H[:, 2] - 0.066 - 0.10 * np.minimum(H[:, 1], 0)) - 0.011, 0), shell) - 0.0055
        return smin(band, self.bill(P), 0.006)

    def plate(self, P, half_x: float, half_z: float, z: float, proud: float) -> np.ndarray:
        edge = np.maximum(np.abs(P[:, 0]) - half_x, np.abs(P[:, 2] - z) - half_z)
        return smax(smax(edge, np.abs(self.tee(P) - 0.001) - proud, 0.0015), -P[:, 1], 0.002)

    def bib(self, P) -> np.ndarray:
        return self.plate(P, 0.070, 0.050, 1.120, 0.0040)

    def bib_mark(self, P) -> np.ndarray:
        digits = np.min([self.plate(P - v3(x, 0, 0), 0.0070, 0.022, 1.112, 9.0) for x in (-0.036, -0.012, 0.012, 0.036)], axis=0)
        return smax(np.minimum(digits, self.plate(P, 0.064, 0.0055, 1.156, 9.0)), np.abs(self.tee(P) - 0.001) - 0.0062, 0.0015)

    def outfit(self, add) -> None:
        bw, hc = self.body_weights, self.HEAD_C
        add("scrunchie", self.scrunchie, hc + self.PONY - 0.042, hc + self.PONY + 0.042, 0.0020, 120, flat(self.SCRUNCHIE), rigid("Head"))
        self.wear_on_head(add, "visor", self.visor, 560, self.VISOR)
        self.wear_top(add, 1250, flat(self.TEE))
        self.wear_neckband(add, self.TRIM)
        add("bib", self.bib, (-0.08, 0.02, 1.06), (0.08, 0.20, 1.18), 0.0024, 160, flat(self.BIB), bw, shade=0.2)
        add("bib_mark", self.bib_mark, (-0.08, 0.02, 1.07), (0.08, 0.20, 1.18), 0.0018, 200, flat(self.BIB_MARK), bw, shade=0.0)
        self.wear_shorts(add, 560, 760)
        add("socks", self.socks, (-0.24, -0.10, 0.08), (0.18, 0.12, 0.23), 0.0026, 240, flat(self.SOCK), bw)
        self.wear_shoes(add, 440, 340, 180)

    def leg_skin(self, P) -> np.ndarray:
        """Longer bare thighs than the knee-length default."""
        thigh = np.min([cone(P, self.HIP[k] * 0.75 + self.KNEE[k] * 0.25, self.KNEE[k], 0.073, 0.047) for k in SIDES], axis=0)
        return smin(super().leg_skin(P), thigh, 0.012)

    def cheer_pose(self, t: float) -> dict:
        """A clenched fist pulled down hard: yes, yes."""
        p = 2 * math.pi * t
        pull = (0.5 - 0.5 * math.cos(2 * p + 0.5 * math.sin(2 * p)))
        late, body = 0.5 - 0.5 * math.cos(2 * p - 0.5), math.sin(p)
        pose = {
            "Torso": axis_rot((1, 0, 0), -7.0 * pull) @ axis_rot((0, 0, 1), 6.0 - 10.0 * pull),
            "Chest": axis_rot((0, 0, 1), 4.0 - 7.0 * pull), "Head": axis_rot((1, 0, 0), 2.0 + 3.0 * late) @ axis_rot((0, 1, 0), 5.0 * body),
            "ClavicleR": axis_rot((0, 1, 0), -12.0 * (1.0 - pull)),
        }
        pose |= self.reach("R", (0.235 - 0.015 * pull, 0.235 - 0.045 * pull, 1.560 - 0.330 * pull), (0.9, -0.5, -0.8))
        pose |= self.arm_pose("L", (-0.40, -0.10, -1.0), (0.25, 1.0, 0.2), 70 + 14 * late, 0, 4)
        return {"rot": pose, "drop": 0.012 + 0.036 * pull, "shift": 0.008 * body}


if __name__ == "__main__":
    raise SystemExit(SummerRunner().main())
