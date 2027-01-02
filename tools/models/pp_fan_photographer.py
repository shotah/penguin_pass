# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_photographer`: slim man, glasses, pocket vest, camera (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, rig, loops, and
export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_photographer.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import Person, axis_rot, catmull, ell, flat, gradient, norm, rigid, smax, smin, tube, v3


def box(q, half, r: float) -> np.ndarray:
    e = np.abs(q) - (np.asarray(half) - r)
    return norm(np.maximum(e, 0)) + np.minimum(e.max(1), 0) - r


class Photographer(Person):
    ASSET_ID = "pp_fan_photographer"
    SCALE = 1.045
    SKIN = base.hex_srgb(0xDDAA80)
    SKIN_BLUSH = base.hex_srgb(0xCF7F62)
    LIPS = base.hex_srgb(0xBE7664)
    HAIR = base.hex_srgb(0x2C2826)
    HAIR_LIGHT = base.hex_srgb(0x4C4440)
    BROW = base.hex_srgb(0x2A2422)
    IRIS = base.hex_srgb(0x4E3424)
    IRIS_RIM = base.hex_srgb(0x2E201A)
    SHIRT = base.hex_srgb(0xE7E2D6)
    SHIRT_TRIM = base.hex_srgb(0xC9C2B2)
    VEST = base.hex_srgb(0xA98E5C)
    DENIM = base.hex_srgb(0x4A4F5C)
    DENIM_FADE = base.hex_srgb(0x666C7A)
    SHOE = base.hex_srgb(0xB0693C)
    SHOE_ACCENT = base.hex_srgb(0xF0E6D4)
    SOLE = base.hex_srgb(0xF0E6D4)
    GLASSES = base.hex_srgb(0x2F2B2C)
    CAMERA = base.hex_srgb(0x35343A)
    LENS = base.hex_srgb(0x5A7F9C)
    STRAP = base.hex_srgb(0xC8553D)

    SHOULDER_X, BAR_X = 0.162, 0.122
    CHEST, BUST, WAIST, HIPS = 1.03, 0.0, 0.96, 0.93
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 1.00, 1.10, 1.20, 0.96, 1.05
    EYE_R = 0.0225
    BROW_AT = ((0.0150, 0.0365), (0.0255, 0.0402), (0.0375, 0.0402), (0.0490, 0.0360), (0.0570, 0.0300))
    LONG_SLEEVES = True
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 1950, 1050, 600
    HEM_Z, POCKETS = 0.868, ((0.905, 1.010), (1.175, 1.255))
    CAM = v3(0.0, 0.158, 1.125)

    def hair(self, P) -> np.ndarray:
        return self.short_hair(P)

    def tee(self, P) -> np.ndarray:
        return smax(self.long_sleeved(P, self.HEM_Z), -self.neck_cut(P), 0.005)

    def camera(self, P) -> np.ndarray:
        q = P - self.CAM
        d = smin(box(q, (0.062, 0.026, 0.040), 0.009), box(q - v3(0, 0, 0.042), (0.024, 0.022, 0.016), 0.007), 0.006)
        barrel = np.hypot(q[:, 0], q[:, 2] + 0.002) - 0.030 + 0.003 * (q[:, 1] > 0.050)
        d = np.minimum(d, smax(barrel, np.abs(q[:, 1] - 0.045) - 0.032, 0.003))
        return np.minimum(d, ell(q, (0.044, 0, 0.042), (0.009, 0.009, 0.007)))

    def lens(self, P) -> np.ndarray:
        return ell(P - self.CAM, (0, 0.0765, -0.002), (0.0215, 0.0050, 0.0215))

    def strap(self, P) -> np.ndarray:
        return smax(np.min([tube(P, path, [0.0105] * len(path)) for path in self.paths], axis=0), np.abs(self.cloth(P) - 0.001) - 0.0050, 0.002)

    def cloth(self, P) -> np.ndarray:
        return np.minimum(self.tee(P), self.vest(P))

    def outfit(self, add) -> None:
        hc, bw = self.HEAD_C, self.body_weights
        self.paths = []
        for s in (-1.0, 1.0):
            path = catmull([(s * 0.056, 0.160, 1.150), (s * 0.066, 0.130, 1.230), (s * 0.080, 0.080, 1.340), (s * 0.082, 0.010, 1.400), (s * 0.060, -0.055, 1.415), (0.0, -0.085, 1.395)], 22)
            for _ in range(6):
                path = path - self.cloth(path)[:, None] * gradient(self.cloth, path, 0.002)
            self.paths.append(path)
        add("glasses", self.glasses, hc + v3(-0.11, -0.02, -0.04), hc + v3(0.11, 0.12, 0.04), 0.0011, 620, flat(self.GLASSES), rigid("Head"), shade=0.0, h=0.0006)
        add("shirt", self.tee, (-0.60, -0.17, 0.84), (0.60, 0.20, 1.47), 0.0035, 1500, flat(self.SHIRT), bw)
        add("collar", self.neckband, (-0.13, -0.13, 1.30), (0.13, 0.15, 1.47), 0.0022, 230, flat(self.SHIRT_TRIM), bw)
        add("bands", self.bands, (-0.62, -0.08, 0.85), (0.62, 0.20, 1.10), 0.0030, 220, flat(self.SHIRT_TRIM), bw)
        add("vest", self.vest, (-0.18, -0.18, 0.86), (0.18, 0.20, 1.45), 0.0032, 1350, flat(self.VEST), bw)
        add("camera", self.camera, self.CAM - v3(0.08, 0.04, 0.06), self.CAM + v3(0.08, 0.09, 0.07), 0.0022, 440, flat(self.CAMERA), rigid("Chest"))
        add("lens", self.lens, self.CAM + v3(-0.03, 0.06, -0.03), self.CAM + v3(0.03, 0.09, 0.03), 0.0020, 50, flat(self.LENS), rigid("Chest"), shade=0.0)
        add("strap", self.strap, (-0.12, -0.13, 1.12), (0.12, 0.20, 1.46), 0.0022, 360, flat(self.STRAP), bw)
        add("pants", self.pants, (-0.24, -0.15, 0.10), (0.20, 0.15, 1.02), 0.0040, 850, self.denim_colour, bw)
        add("shoes", self.shoes_upper, (-0.28, -0.13, 0.0), (0.19, 0.22, 0.13), 0.0028, 420, flat(self.SHOE), self.foot_weights)
        add("soles", self.shoes_sole, (-0.28, -0.13, -0.01), (0.19, 0.23, 0.06), 0.0028, 320, flat(self.SOLE), self.foot_weights, shade=0.5)

    def hold_camera(self, lift: float = 0.0) -> dict:
        return self.reach("L", (-0.128, 0.130, 1.060 + lift), (-0.8, -0.5, -0.7))

    def wave_pose(self, t: float) -> dict:
        pose = super().wave_pose(t)
        pose["rot"] |= self.hold_camera()
        return pose

    def cheer_pose(self, t: float) -> dict:
        """Steadies the camera and punches the free hand up twice per loop."""
        p = 2 * math.pi * t
        beat = 2 * p
        drive = 0.5 - 0.5 * math.cos(beat + 0.35 * math.sin(beat))
        late = 0.5 - 0.5 * math.cos(beat - 0.55)
        body = math.sin(p)
        pose = {
            "Torso": axis_rot((1, 0, 0), -3.0 + 5.0 * late) @ axis_rot((0, 1, 0), -4.0 + 2.0 * body),
            "Chest": axis_rot((1, 0, 0), 1.0 + 3.0 * drive) @ axis_rot((0, 0, 1), 5.0 - 6.0 * drive),
            "Head": axis_rot((1, 0, 0), 2.0 + 4.0 * late) @ axis_rot((0, 1, 0), 4.0 + 4.0 * body),
            "ClavicleR": axis_rot((0, 1, 0), -(10.0 + 12.0 * drive)),
        }
        pose |= self.arm_pose("R", (0.78 - 0.30 * drive, 0.30, 0.20 + 0.75 * drive), (-0.20, 0.20, 1.0), 84 - 66 * drive, 0, 4)
        pose |= self.hold_camera()
        return {"rot": pose, "drop": 0.040 * (1.0 - drive), "shift": 0.008 * body}


if __name__ == "__main__":
    raise SystemExit(Photographer().main())
