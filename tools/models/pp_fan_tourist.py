# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_tourist`: cheerful round-bellied man, flowered shirt, sun hat, sunglasses (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_tourist.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, axis_rot, ell, flat, v3


class Tourist(Person):
    ASSET_ID = "pp_fan_tourist"
    SKIN = base.hex_srgb(0xE9AE90)
    SKIN_BLUSH = base.hex_srgb(0xE0705C)
    LIPS = base.hex_srgb(0xC67464)
    HAIR = base.hex_srgb(0xA9A5A2)
    HAIR_LIGHT = base.hex_srgb(0xCFCBC8)
    BROW = base.hex_srgb(0x8C8480)
    IRIS = base.hex_srgb(0x5C86AE)
    IRIS_RIM = base.hex_srgb(0x35506E)
    TEE = base.hex_srgb(0x2F93A6)
    TRIM = base.hex_srgb(0x26798A)
    FLOWER = base.hex_srgb(0xF6E7C4)
    FLOWER_B = base.hex_srgb(0xF08A5A)
    DENIM = base.hex_srgb(0xCDB489)
    SHOE = base.hex_srgb(0x8A5E3E)
    SOLE = base.hex_srgb(0x54443A)
    SOCK = base.hex_srgb(0xF4EFE4)
    HAT = base.hex_srgb(0xEADBB8)
    HAT_BAND = base.hex_srgb(0xC4553C)
    SHADES = base.hex_srgb(0x2A2A30)
    SCALE = 1.01
    SHOULDER_X, BAR_X = 0.168, 0.128
    CHEST, BUST, WAIST, HIPS = 1.14, 0.0, 1.26, 1.06
    BELLY = 0.062
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 1.24, 1.26, 1.25, 1.24, 1.22
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2000, 360, 820

    def hair(self, P) -> np.ndarray:
        return self.side_hair(P)

    def pants(self, P) -> np.ndarray:
        return self.shorts(P)

    def hat(self, P) -> np.ndarray:
        return self.brim_hat(P, 0.158)

    def hat_band(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        crown = ell(H, self.SKULL_C + v3(0, -0.002, 0.008), self.SKULL_R * v3(1.11, 1.11, 1.14))
        return np.hypot(np.maximum(np.abs(H[:, 2] - 0.080 - 0.06 * H[:, 1]) - 0.008, 0), crown) - 0.0032

    def flowers(self, P) -> np.ndarray:
        return self.spots(P, self.tee, self.flower_at[::2], 0.0210)

    def flowers_b(self, P) -> np.ndarray:
        return self.spots(P, self.tee, self.flower_at[1::2], 0.0160)

    def outfit(self, add) -> None:
        bw = self.body_weights
        rows = [(1.290, (-44, -12, 34, 148, 176, 214)), (1.205, (-56, -24, 14, 52, 130, 164, 196, 228)), (1.115, (-44, -6, 32, 64, 142, 180, 212)), (1.020, (-60, -26, 12, 48, 126, 160, 200, 234)), (0.935, (-40, -4, 34, 146, 184, 220))]
        self.flower_at = self.torso_spots(self.tee, rows)
        self.wear_on_head(add, "hat", self.hat, 820, self.HAT, 0.19)
        self.wear_on_head(add, "hat_band", self.hat_band, 300, self.HAT_BAND)
        self.wear_on_head(add, "glasses", self.glasses, 420, self.SHADES, low=-0.04, shade=0.0)
        self.wear_on_head(add, "shades", self.shades, 160, self.SHADES, low=-0.04, shade=0.0)
        self.wear_top(add, 1350, flat(self.TEE))
        self.wear_neckband(add, self.TRIM, 220)
        self.wear_cuffs(add, self.TRIM, 240)
        box = (-0.22, -0.20, 0.89), (0.22, 0.27, 1.34)
        add("flowers", self.flowers, *box, 0.0028, 460, flat(self.FLOWER), bw, shade=0.3)
        add("flowers_b", self.flowers_b, *box, 0.0028, 400, flat(self.FLOWER_B), bw, shade=0.3)
        self.wear_shorts(add, 620, 520)
        add("socks", self.socks, (-0.24, -0.10, 0.08), (0.18, 0.12, 0.23), 0.0026, 260, flat(self.SOCK), bw)
        self.wear_shoes(add, 380, 300)

    def cheer_pose(self, t: float) -> dict:
        """Both arms overhead, swaying side to side together."""
        p = 2 * math.pi * t
        sway, lag, late = math.sin(p), math.sin(p - 0.5), 0.5 - 0.5 * math.cos(2 * p - 0.5)
        pose = {
            "Torso": axis_rot((0, 1, 0), 6.0 * sway),
            "Chest": axis_rot((0, 1, 0), 5.0 * sway) @ axis_rot((1, 0, 0), 3.0),
            "Head": axis_rot((0, 1, 0), -4.0 * lag) @ axis_rot((1, 0, 0), 2.0 + 2.0 * late),
        }
        for k, s in SIDES.items():
            pose[f"Clavicle{k}"] = axis_rot((0, 1, 0), -s * 18.0)
            pose |= self.arm_pose(k, (s * 0.50 + 0.22 * lag, 0.20, 0.90), (-s * 0.30 + 0.5 * lag, 0.20, 1.0), 24 + 8 * s * lag, 0, 4)
        return {"rot": pose, "drop": 0.012 - 0.010 * math.cos(2 * p), "shift": 0.024 * sway}


if __name__ == "__main__":
    raise SystemExit(Tourist().main())
