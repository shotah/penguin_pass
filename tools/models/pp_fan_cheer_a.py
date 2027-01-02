# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_cheer_a`: ponytail, ringer tee, rolled jeans (Blender 5.3).

The reference person for `docs/people-style.md`. Shared sculpting, rig, loops,
and export live in `pp_people_base.py`.

Run (add `-- --only hero,face` to limit the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_cheer_a.py"
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import Person, catmull, flat, norm, rigid, unit, v3


class CheerA(Person):
    ASSET_ID = "pp_fan_cheer_a"
    SKIN = base.hex_srgb(0xE0A884)
    SKIN_BLUSH = base.hex_srgb(0xDB7F68)
    LIPS = base.hex_srgb(0xCC8472)
    HAIR = base.hex_srgb(0x70432B)
    HAIR_LIGHT = base.hex_srgb(0xA0673F)
    BROW = base.hex_srgb(0x6B4230)
    IRIS = base.hex_srgb(0x5C8A5E)
    IRIS_RIM = base.hex_srgb(0x34523E)
    TEE = base.hex_srgb(0xDD6248)
    TRIM = base.hex_srgb(0xF3E8D6)
    DENIM = base.hex_srgb(0x4C6E99)
    DENIM_FADE = base.hex_srgb(0x7E9DC0)
    CUFF = base.hex_srgb(0xA9BED4)
    SHOE = base.hex_srgb(0x3F8C90)
    SHOE_ACCENT = base.hex_srgb(0xF3E8D6)
    SOLE = base.hex_srgb(0xFAF6EE)
    SCRUNCHIE = base.hex_srgb(0x2F8F92)
    PONY = v3(0.0, -0.1120, 0.0720)
    COMBED = 20  # The scalp strands come first and melt together; the rest stay distinct.

    def _build_locks(self) -> list[tuple[np.ndarray, np.ndarray]]:
        """Hair strands combed over the skull from the hairline into the ponytail."""
        locks = []

        def comb(start, lift: float, r0: float, r1: float, sag: float = 0.0):
            a, b = unit((start - self.SKULL_C) / self.SKULL_R), unit((self.PONY - self.SKULL_C) / self.SKULL_R)
            pts = []
            for t in np.linspace(0.0, 1.0, 9):
                q = unit(a * (1 - t) + b * t) * self.SKULL_R * (1.0 + lift * math.sin(math.pi * min(1.0, 0.12 + t)))
                pts.append(self.SKULL_C + q - v3(0, 0, sag * math.sin(math.pi * t)))
            locks.append((np.array(pts), np.interp(np.linspace(0, 1, 9), [0, 0.35, 1], [r0, r1, r1 * 0.75])))

        for s in (-1.0, 1.0):
            for x, y, z, lift in (
                (0.010, 0.072, 0.098, 0.100), (0.031, 0.066, 0.092, 0.095), (0.051, 0.054, 0.080, 0.085), (0.068, 0.038, 0.062, 0.070),
                (0.080, 0.020, 0.040, 0.060), (0.086, 0.002, 0.020, 0.055), (0.084, -0.030, -0.006, 0.050), (0.072, -0.058, -0.026, 0.045),
                (0.050, -0.084, -0.040, 0.040), (0.020, -0.098, -0.044, 0.040),
            ):
                comb(v3(s * x + (0.006 if z > 0.07 else 0.0), y, z), lift, 0.0100, 0.0165)
        # Ponytail: a bundle of tapering strands with different lengths and sways.
        for dx, dy, ln, sway, r in ((0.0, 0.0, 1.0, 0.012, 0.0250), (0.016, 0.004, 0.92, 0.034, 0.0185), (-0.016, 0.002, 0.95, -0.020, 0.0185), (0.006, -0.016, 1.06, 0.022, 0.0180), (-0.008, 0.016, 0.80, -0.004, 0.0170)):
            c = [self.PONY + v3(0, 0.006, -0.002), self.PONY + v3(dx * 0.6, -0.034 + dy, 0.016), self.PONY + v3(dx * 1.3, -0.066 + dy, -0.018 * ln), self.PONY + v3(dx * 1.4 + sway * 0.5, -0.074 + dy, -0.080 * ln), self.PONY + v3(dx + sway, -0.060 + dy, -0.142 * ln), self.PONY + v3(dx * 0.4 + sway * 1.6, -0.074 + dy, -0.192 * ln)]
            locks.append((catmull(c, 14), np.interp(np.linspace(0, 1, 14), [0, 0.3, 0.65, 1], [r * 0.60, r, r * 0.85, 0.0025])))
        # Side-swept fringe and loose face-framing strands.
        for ctrl, r in (
            ([(0.014, 0.078, 0.104), (-0.016, 0.096, 0.092), (-0.046, 0.088, 0.066), (-0.070, 0.066, 0.034), (-0.080, 0.050, 0.008)], 0.0125),
            ([(0.006, 0.066, 0.114), (-0.030, 0.082, 0.098), (-0.060, 0.070, 0.070), (-0.082, 0.042, 0.036)], 0.0135),
            ([(0.018, 0.080, 0.102), (0.040, 0.088, 0.086), (0.062, 0.074, 0.060), (0.078, 0.052, 0.026)], 0.0115),
            ([(-0.074, 0.050, 0.040), (-0.088, 0.046, 0.004), (-0.090, 0.040, -0.036), (-0.080, 0.040, -0.070)], 0.0068),
            ([(0.074, 0.046, 0.040), (0.089, 0.040, 0.006), (0.093, 0.032, -0.030), (0.085, 0.034, -0.058)], 0.0062),
        ):
            locks.append((catmull(ctrl, 10), np.interp(np.linspace(0, 1, 10), [0, 0.35, 1], [r * 0.7, r, 0.0018])))
        return locks

    def scrunchie(self, P) -> np.ndarray:
        q = P - self.HEAD_C - self.PONY - v3(0, -0.006, 0.001)
        ax = unit(v3(0, -1.0, 0.35))
        along = q @ ax
        rad = q - along[:, None] * ax
        ang = np.arctan2(rad[:, 0], rad[:, 2])
        return np.hypot(norm(rad) - 0.0205, along) - 0.0092 - 0.0018 * np.sin(9.0 * ang)

    def outfit(self, add) -> None:
        hc = self.HEAD_C
        add("scrunchie", self.scrunchie, hc + self.PONY - 0.042, hc + self.PONY + 0.042, 0.0020, 130, flat(self.SCRUNCHIE), rigid("Head"))
        add("tee", self.tee, (-0.32, -0.16, 0.87), (0.32, 0.16, 1.47), 0.0030, 1540, flat(self.TEE), self.body_weights, self.tee_density)
        add("neckband", self.neckband, (-0.13, -0.12, 1.30), (0.13, 0.14, 1.47), 0.0022, 260, flat(self.TRIM), self.body_weights)
        add("sleeve_bands", self.sleeve_bands, (-0.34, -0.09, 1.12), (0.34, 0.08, 1.32), 0.0026, 300, flat(self.TRIM), self.body_weights)
        add("pants", self.pants, (-0.24, -0.15, 0.10), (0.20, 0.15, 1.02), 0.0040, 1200, self.denim_colour, self.body_weights)
        add("cuffs", self.cuffs, (-0.24, -0.11, 0.10), (0.18, 0.12, 0.18), 0.0030, 260, flat(self.CUFF), self.body_weights)
        add("shoes", self.shoes_upper, (-0.28, -0.13, 0.0), (0.19, 0.22, 0.13), 0.0028, 520, flat(self.SHOE), self.foot_weights)
        add("soles", self.shoes_sole, (-0.28, -0.13, -0.01), (0.19, 0.23, 0.06), 0.0028, 400, flat(self.SOLE), self.foot_weights, shade=0.5)
        add("shoe_trim", self.shoe_trim, (-0.28, -0.13, 0.03), (0.19, 0.22, 0.13), 0.0018, 260, self.trim_shoe_colour, self.foot_weights, shade=0.0)


if __name__ == "__main__":
    raise SystemExit(CheerA().main())
