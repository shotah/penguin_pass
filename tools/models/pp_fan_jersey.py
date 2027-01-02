# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_jersey`: stocky man, moustache, cycling cap, polka-dot jersey (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_jersey.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, axis_rot, flat, smax


class Jersey(Person):
    ASSET_ID = "pp_fan_jersey"
    SKIN = base.hex_srgb(0xD69C74)
    SKIN_BLUSH = base.hex_srgb(0xC86A52)
    LIPS = base.hex_srgb(0xBB7062)
    HAIR = base.hex_srgb(0x3A2A22)
    HAIR_LIGHT = base.hex_srgb(0x5A4234)
    BROW = base.hex_srgb(0x33241E)
    IRIS = base.hex_srgb(0x5E4A2C)
    IRIS_RIM = base.hex_srgb(0x352A1A)
    TEE = base.hex_srgb(0xF7F2E8)
    TRIM = base.hex_srgb(0xD03A34)
    DOT = base.hex_srgb(0xD03A34)
    CAP = base.hex_srgb(0xF7F2E8)
    DENIM = base.hex_srgb(0x3E4450)
    DENIM_FADE = base.hex_srgb(0x565D6C)
    SHOE = base.hex_srgb(0xD03A34)
    SOLE = base.hex_srgb(0xF4EEE2)
    SCALE = 1.0
    SHOULDER_X, BAR_X = 0.172, 0.132
    CHEST, BUST, WAIST, HIPS = 1.14, 0.0, 1.16, 1.02
    BELLY = 0.034
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 1.16, 1.24, 1.35, 1.10, 1.28
    BROW_AT = ((0.0140, 0.0335), (0.0250, 0.0375), (0.0375, 0.0378), (0.0490, 0.0335), (0.0570, 0.0275))
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2050, 400, 860

    def hair(self, P) -> np.ndarray:
        return self.side_hair(P)

    def dots(self, P) -> np.ndarray:
        return self.spots(P, self.tee, self.dot_at, 0.0195)

    def peak(self, P) -> np.ndarray:
        return self.bill(P, 0.75)

    def cap_stripe(self, P) -> np.ndarray:
        return smax(np.abs(self.cap(P)) - 0.0026, np.abs(P[:, 0]) - 0.016, 0.002)

    def outfit(self, add) -> None:
        bw, hz = self.body_weights, self.HEAD_C[2]
        rows = [(1.300, (-38, 0, 38, 150, 180, 210)), (1.215, (-58, -20, 20, 58, 128, 160, 200, 232)), (1.125, (-42, 0, 42, 145, 180, 215)), (1.035, (-62, -21, 21, 62, 122, 160, 200, 238)), (0.950, (-42, 0, 42, 142, 180, 218))]
        self.dot_at = self.torso_spots(self.tee, rows)
        self.wear_on_head(add, "moustache", self.moustache, 260, self.HAIR, low=-0.09)
        self.wear_on_head(add, "cap", self.cap, 480, self.CAP)
        self.wear_on_head(add, "peak", self.peak, 180, self.TRIM)
        self.wear_on_head(add, "cap_stripe", self.cap_stripe, 120, self.TRIM, shade=0.0)
        self.wear_top(add, 1400, flat(self.TEE))
        self.wear_neckband(add, self.TRIM)
        self.wear_cuffs(add, self.TRIM, 280)
        add("dots", self.dots, (-0.20, -0.19, 0.90), (0.20, 0.24, 1.34), 0.0028, 900, flat(self.DOT), bw, shade=0.3)
        self.wear_pants(add)
        self.wear_shoes(add, 400, 320)

    def cheer_pose(self, t: float) -> dict:
        """Arms pumping up one after the other."""
        p = 2 * math.pi * t
        body, late = math.sin(2 * p), 0.5 - 0.5 * math.cos(2 * p - 0.5)
        pose = {"Torso": axis_rot((0, 1, 0), 4.5 * body), "Chest": axis_rot((0, 0, 1), 6.0 * body) @ axis_rot((1, 0, 0), 2.0), "Head": axis_rot((1, 0, 0), 2.0 + 3.0 * late) @ axis_rot((0, 1, 0), 5.0 * body)}
        for k, s in SIDES.items():
            up = 0.5 + 0.5 * s * math.sin(2 * p + 0.3 * math.sin(2 * p))
            pose[f"Clavicle{k}"] = axis_rot((0, 1, 0), -s * (6.0 + 15.0 * up))
            pose |= self.arm_pose(k, (s * (0.84 - 0.32 * up), 0.34, 0.05 + 0.86 * up), (-s * 0.20, 0.30, 1.0), 92 - 66 * up, 0, 4)
        return {"rot": pose, "drop": 0.018 - 0.010 * math.cos(4 * p), "shift": 0.016 * body}


if __name__ == "__main__":
    raise SystemExit(Jersey().main())
