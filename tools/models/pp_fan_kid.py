# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_kid`: curly-haired child, striped socks, jumping cheer (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, rig, loops, and
export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_kid.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, axis_rot, cone, flat, smax


class Kid(Person):
    ASSET_ID = "pp_fan_kid"
    SCALE = 0.755
    HEAD_SIZE, LEG = 1.44, 0.82
    EYE_SIZE, CHIN_UP = 1.24, 0.016
    SKIN = base.hex_srgb(0x9A6444)
    SKIN_BLUSH = base.hex_srgb(0xA04E3C)
    LIPS = base.hex_srgb(0xA05A4C)
    HAIR = base.hex_srgb(0x38261F)
    HAIR_LIGHT = base.hex_srgb(0x5A3C2C)
    BROW = base.hex_srgb(0x2E201B)
    IRIS = base.hex_srgb(0x5A3A24)
    IRIS_RIM = base.hex_srgb(0x35221A)
    TEE = base.hex_srgb(0xE9B23C)
    TRIM = base.hex_srgb(0x2F6F9E)
    DENIM = base.hex_srgb(0x35689A)
    SHOE = base.hex_srgb(0xCF4B3C)
    SHOE_ACCENT = base.hex_srgb(0xF6EFE2)
    SOLE = base.hex_srgb(0xF6EFE2)
    SOCK = base.hex_srgb(0xF3ECDF)
    SOCK_STRIPE = base.hex_srgb(0xCF4B3C)

    SHOULDER_X, BAR_X = 0.138, 0.098
    CHEST, BUST, WAIST, HIPS = 0.92, 0.0, 0.96, 0.90
    BELLY = 0.012
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 1.20, 1.08, 0.90, 1.38, 0.72
    EYE_R = 0.0300
    EYE_AT = (0.0385, 0.0580, -0.0040)
    MOUTH_W = 0.0300
    BROW_AT = ((0.0175, 0.0365), (0.0270, 0.0412), (0.0385, 0.0415), (0.0490, 0.0370), (0.0560, 0.0305))
    WAVE_ARM, WAVE_BEND = "L", 27.0
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2250, 1500, 880

    def hair(self, P) -> np.ndarray:
        return self.curly_hair(P)

    def pants(self, P) -> np.ndarray:
        return self.shorts(P)

    def sock_stripes(self, P) -> np.ndarray:
        d = np.min([cone(P, self.KNEE[k], self.ANKLE[k], 0.0550, 0.0390) for k in SIDES], axis=0)
        return smax(d, np.abs(P[:, 2] - 0.186) - 0.010, 0.002)

    def outfit(self, add) -> None:
        bw = self.body_weights
        add("tee", self.tee, (-0.32, -0.16, 0.87), (0.32, 0.18, 1.47), 0.0035, 1350, flat(self.TEE), bw, self.tee_density)
        add("neckband", self.neckband, (-0.13, -0.12, 1.30), (0.13, 0.14, 1.47), 0.0022, 230, flat(self.TRIM), bw)
        add("sleeve_bands", self.sleeve_bands, (-0.34, -0.09, 1.12), (0.34, 0.08, 1.32), 0.0026, 260, flat(self.TRIM), bw)
        add("shorts", self.pants, (-0.24, -0.16, 0.52), (0.22, 0.16, 1.02), 0.0040, 720, flat(self.DENIM), bw)
        add("legs", self.leg_skin, (-0.24, -0.12, 0.07), (0.20, 0.14, 0.72), 0.0035, 620, flat(self.SKIN), bw)
        add("socks", self.socks, (-0.24, -0.10, 0.08), (0.18, 0.12, 0.23), 0.0026, 300, flat(self.SOCK), bw)
        add("sock_stripes", self.sock_stripes, (-0.24, -0.10, 0.16), (0.18, 0.12, 0.21), 0.0026, 180, flat(self.SOCK_STRIPE), bw)
        add("shoes", self.shoes_upper, (-0.28, -0.13, 0.0), (0.19, 0.22, 0.13), 0.0028, 460, flat(self.SHOE), self.foot_weights)
        add("soles", self.shoes_sole, (-0.28, -0.13, -0.01), (0.19, 0.23, 0.06), 0.0028, 340, flat(self.SOLE), self.foot_weights, shade=0.5)
        add("shoe_trim", self.shoe_trim, (-0.28, -0.13, 0.03), (0.19, 0.22, 0.13), 0.0018, 180, self.trim_shoe_colour, self.foot_weights, shade=0.0)

    def cheer_pose(self, t: float) -> dict:
        """Two star jumps per loop: crouch, spring up with both arms, land soft."""
        u = (2.0 * t) % 1.0
        side = math.sin(2 * math.pi * t)
        air = min(max((u - 0.30) / 0.45, 0.0), 1.0)
        height = 4.0 * air * (1.0 - air)
        crouch = math.sin(math.pi * u / 0.30) ** 2 if u < 0.30 else (math.sin(math.pi * (u - 0.75) / 0.25) ** 2 * 0.7 if u > 0.75 else 0.0)
        up = 0.5 - 0.5 * math.cos(2 * math.pi * (u - 0.02))
        pose = {
            "Torso": axis_rot((1, 0, 0), -9.0 * crouch + 3.0 * height) @ axis_rot((0, 1, 0), 3.0 * side),
            "Chest": axis_rot((1, 0, 0), -3.0 * crouch + 5.0 * height),
            "Head": axis_rot((1, 0, 0), 3.0 * crouch + 5.0 * height) @ axis_rot((0, 1, 0), 5.0 * side),
        }
        for k, s in SIDES.items():
            pose[f"Clavicle{k}"] = axis_rot((0, 1, 0), -s * (4.0 + 15.0 * up))
            pose |= self.arm_pose(k, (s * (0.80 - 0.10 * up), 0.26, -0.20 + 1.05 * up), (-s * 0.20, 0.25, 1.0), 78 - 58 * up, 0, 4)
        return {"rot": pose, "drop": 0.075 * crouch - 0.150 * height, "shift": 0.0, "lift": 0.150 * height + 0.035 * height * height}


if __name__ == "__main__":
    raise SystemExit(Kid().main())
