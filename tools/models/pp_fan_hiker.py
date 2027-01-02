# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_hiker`: bearded man, beanie, shell jacket, daypack (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, rig, loops, and
export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_hiker.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, axis_rot, catmull, cone, ell, flat, gradient, mix, rigid, smax, smin, smoothstep, tube, v3


class Hiker(Person):
    ASSET_ID = "pp_fan_hiker"
    SCALE = 1.06
    SKIN = base.hex_srgb(0xC98F6B)
    SKIN_BLUSH = base.hex_srgb(0xC06A52)
    LIPS = base.hex_srgb(0xB5705F)
    HAIR = base.hex_srgb(0x4A3328)
    HAIR_LIGHT = base.hex_srgb(0x6E4E3A)
    BROW = base.hex_srgb(0x3F2C24)
    IRIS = base.hex_srgb(0x6B4A2E)
    IRIS_RIM = base.hex_srgb(0x3E2A1C)
    JACKET = base.hex_srgb(0x2F7F8C)
    JACKET_DARK = base.hex_srgb(0x235663)
    DENIM = base.hex_srgb(0x6A7049)
    DENIM_FADE = base.hex_srgb(0x868C62)
    SHOE = base.hex_srgb(0x6E4A34)
    SHOE_ACCENT = base.hex_srgb(0xD8A24A)
    SOLE = base.hex_srgb(0x4A4442)
    BEANIE = base.hex_srgb(0xC9573A)
    BEANIE_DARK = base.hex_srgb(0xA84430)
    PACK = base.hex_srgb(0xC78B3E)
    PACK_DARK = base.hex_srgb(0xA06A2C)
    STRAP = base.hex_srgb(0x5A4636)

    SHOULDER_X, BAR_X = 0.170, 0.130
    CHEST, BUST, WAIST, HIPS = 1.10, 0.0, 1.06, 0.97
    BELLY = 0.018
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 1.08, 1.16, 1.35, 0.94, 1.18
    EYE_R = 0.0225
    BROW_AT = ((0.0140, 0.0325), (0.0250, 0.0365), (0.0375, 0.0368), (0.0490, 0.0325), (0.0570, 0.0265))
    GRIP = {"L": 0.0, "R": 72.0}
    WAVE_ARM = "L"
    LONG_SLEEVES = True
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 1900, 420, 640

    # Jacket: `tee` is the torso garment every shared helper asks about.
    def tee(self, P) -> np.ndarray:
        return self.long_sleeved(P)

    def zipper(self, P) -> np.ndarray:
        d = np.full(len(P), 1e3)
        pts = []
        for z in np.linspace(0.862, 1.425, 15):
            y = 0.26
            for _ in range(50):
                q = np.array([[0.0, y, z]])
                y -= 0.8 * min(float(self.tee(q)[0]), float(self.collar(q)[0]))
            pts.append(v3(0, y - 0.001, z))
        return np.minimum(d, tube(P, pts, [0.0050] * len(pts)))

    def pack(self, P) -> np.ndarray:
        q = P - v3(0, -0.190, 1.165)
        box = lambda c, half, r: (lambda e: np.sqrt((np.maximum(e, 0) ** 2).sum(1)) + np.minimum(e.max(1), 0) - r)(np.abs(q - np.asarray(c)) - (np.asarray(half) - r))
        d = smin(box((0, 0, -0.010), (0.128, 0.072, 0.190), 0.050), ell(q, (0, -0.020, -0.090), (0.120, 0.080, 0.100)), 0.04)
        return smin(d, box((0, -0.072, -0.075), (0.088, 0.032, 0.075), 0.026), 0.008)

    def pack_lid(self, P) -> np.ndarray:
        q = P - v3(0, -0.190, 1.165)
        lid = ell(q, (0, -0.006, 0.155), (0.140, 0.092, 0.058))
        roll = cone(q, (-0.120, 0.000, 0.232), (0.120, 0.000, 0.232), 0.040, 0.040)
        return np.minimum(smax(lid, 0.122 - q[:, 2], 0.006), smax(roll, np.abs(q[:, 0]) - 0.128, 0.008))

    def strap_paths(self) -> list:
        """Strap centre lines dropped onto the jacket surface."""
        paths = []
        for s in SIDES.values():
            path = catmull([(s * 0.088, -0.125, 1.330), (s * 0.090, -0.060, 1.410), (s * 0.092, 0.010, 1.410), (s * 0.096, 0.090, 1.330), (s * 0.100, 0.125, 1.220), (s * 0.116, 0.110, 1.110), (s * 0.140, 0.020, 1.045), (s * 0.115, -0.115, 1.020)], 26)
            for _ in range(6):
                path = path - self.tee(path)[:, None] * gradient(self.tee, path, 0.002)
            paths.append(path)
        return paths

    def straps(self, P) -> np.ndarray:
        d = np.min([tube(P, path, [0.0200] * len(path)) for path in self.paths], axis=0)
        # A flat band: keep only the part of the tube lying on the jacket.
        return smax(d, np.abs(self.tee(P) - 0.001) - 0.0075, 0.003)

    def hair(self, P) -> np.ndarray:
        return self.side_hair(P)

    def beard_colour(self, V, N) -> np.ndarray:
        H = V - self.HEAD_C
        grey = 0.8 * np.exp(-(((np.abs(H[:, 0]) - 0.012) / 0.012) ** 2)) * smoothstep(-0.085, -0.105, H[:, 2])
        return mix(self.HAIR, self.HAIR_LIGHT, np.clip(grey + 0.25, 0, 1))

    def outfit(self, add) -> None:
        hc = self.HEAD_C
        self.paths = self.strap_paths()
        head = rigid("Head")
        add("beard", self.beard, hc + v3(-0.10, -0.02, -0.15), hc + v3(0.10, 0.13, 0.03), 0.0018, 750, self.beard_colour, head)
        add("beanie", self.beanie, hc + v3(-0.12, -0.15, 0.00), hc + v3(0.12, 0.12, 0.17), 0.0025, 500, flat(self.BEANIE), head)
        add("beanie_cuff", self.beanie_cuff, hc + v3(-0.12, -0.15, 0.00), hc + v3(0.12, 0.12, 0.11), 0.0022, 340, flat(self.BEANIE_DARK), head)
        add("jacket", self.tee, (-0.60, -0.17, 0.82), (0.60, 0.20, 1.47), 0.0035, 1750, flat(self.JACKET), self.body_weights)
        add("collar", self.collar, (-0.11, -0.11, 1.35), (0.11, 0.12, 1.48), 0.0026, 340, flat(self.JACKET_DARK), self.body_weights)
        add("zipper", self.zipper, (-0.02, 0.05, 0.84), (0.02, 0.20, 1.45), 0.0022, 110, flat(self.JACKET_DARK), self.body_weights)
        add("bands", self.bands, (-0.60, -0.08, 0.85), (0.60, 0.20, 1.10), 0.0030, 220, flat(self.JACKET_DARK), self.body_weights)
        add("pack", self.pack, (-0.16, -0.33, 0.93), (0.16, -0.08, 1.40), 0.0045, 480, flat(self.PACK), rigid("Chest"))
        add("pack_lid", self.pack_lid, (-0.17, -0.31, 1.26), (0.17, -0.07, 1.46), 0.0040, 360, flat(self.PACK_DARK), rigid("Chest"))
        add("straps", self.straps, (-0.17, -0.16, 0.98), (0.17, 0.16, 1.44), 0.0028, 420, flat(self.STRAP), self.body_weights)
        add("pants", self.pants, (-0.24, -0.15, 0.10), (0.20, 0.15, 1.02), 0.0040, 850, self.denim_colour, self.body_weights)
        add("boots", self.shoes_upper, (-0.28, -0.13, 0.0), (0.19, 0.22, 0.13), 0.0028, 420, flat(self.SHOE), self.foot_weights)
        add("soles", self.shoes_sole, (-0.28, -0.13, -0.01), (0.19, 0.23, 0.06), 0.0028, 320, flat(self.SOLE), self.foot_weights, shade=0.5)
        add("laces", self.shoe_trim, (-0.28, -0.13, 0.03), (0.19, 0.22, 0.13), 0.0018, 140, self.trim_shoe_colour, self.foot_weights, shade=0.0)

    def cheer_pose(self, t: float) -> dict:
        """Right fist pumping overhead while the left arm swings low."""
        p = 2 * math.pi * t
        beat = 2 * p
        drive = 0.5 - 0.5 * math.cos(beat + 0.35 * math.sin(beat))
        late = 0.5 - 0.5 * math.cos(beat - 0.55)
        body = math.sin(p)
        pose = {
            "Torso": axis_rot((1, 0, 0), -3.0 + 5.0 * late) @ axis_rot((0, 1, 0), -3.0 + 2.0 * body),
            "Chest": axis_rot((1, 0, 0), 1.0 + 3.0 * drive) @ axis_rot((0, 0, 1), 6.0 - 8.0 * drive),
            "Head": axis_rot((1, 0, 0), 2.0 + 4.0 * late) @ axis_rot((0, 1, 0), 5.0 * body),
            "ClavicleR": axis_rot((0, 1, 0), -(10.0 + 12.0 * drive)),
            "ClavicleL": axis_rot((0, 1, 0), 4.0 * late),
        }
        pose |= self.arm_pose("R", (0.80 - 0.34 * drive, 0.34, 0.10 + 0.86 * drive), (-0.20, 0.25, 1.0), 98 - 74 * drive, 0, 4)
        pose |= self.arm_pose("L", (-0.34, 0.12 - 0.18 * late, -1.0), (0.30, 1.0, 0.2), 62 + 16 * late, 0, 4)
        return {"rot": pose, "drop": 0.042 * (1.0 - drive), "shift": 0.008 * body}


if __name__ == "__main__":
    raise SystemExit(Hiker().main())
