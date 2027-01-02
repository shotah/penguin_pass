# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_winter`: long parka with fur ruff, bobble hat, mittens, snow boots (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_winter.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_people_base import SIDES, Person, catmull, flat, norm, smin, tube, v3


class Winter(Person):
    ASSET_ID = "pp_fan_winter"
    SKIN = base.hex_srgb(0x8A5A40)
    SKIN_BLUSH = base.hex_srgb(0x9A4638)
    LIPS = base.hex_srgb(0x9C4E48)
    HAIR = base.hex_srgb(0x2A1E1B)
    HAIR_LIGHT = base.hex_srgb(0x463029)
    BROW = base.hex_srgb(0x271B18)
    IRIS = base.hex_srgb(0x4A2F20)
    IRIS_RIM = base.hex_srgb(0x2C1C14)
    PARKA = base.hex_srgb(0xD9A02E)
    PARKA_DARK = base.hex_srgb(0xA87420)
    FUR = base.hex_srgb(0xEFE3CE)
    HAT = base.hex_srgb(0x2D7A78)
    HAT_DARK = base.hex_srgb(0x1F5A5A)
    POM = base.hex_srgb(0xF4ECDF)
    MITTEN = base.hex_srgb(0xC2453F)
    DENIM = base.hex_srgb(0x3A3F52)
    DENIM_FADE = base.hex_srgb(0x4C5268)
    SHOE = base.hex_srgb(0x7C5A42)
    SOLE = base.hex_srgb(0x443C3A)
    SCALE = 0.985
    LONG_SLEEVES = True
    HEM_Z = 0.745
    WAIST, CHEST = 1.16, 1.10
    FACE_W, JAW_W, CHEEK, NOSE = 1.06, 1.04, 1.16, 1.06
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 1850, 620, 300

    def hair(self, P) -> np.ndarray:
        """Long hair falling out of the hat on both sides."""
        H = P - self.HEAD_C
        d = self.side_hair(P)
        for s in SIDES.values():
            for off, r in ((0.0, 0.0165), (-0.022, 0.0150)):
                path = catmull([(s * 0.083, off + 0.012, 0.035), (s * 0.094, off + 0.008, -0.030), (s * 0.090, off + 0.024, -0.085), (s * 0.084, off + 0.040, -0.135)], 12)
                d = smin(d, tube(H, path, np.interp(np.arange(12), [0, 7, 11], [r, r, 0.004])), 0.006)
        return d

    def arm_skin(self, P, k: str) -> np.ndarray:
        return self.mitten(P, k)

    def skin_colour(self, V, N) -> np.ndarray:
        rgb = super().skin_colour(V, N)
        rgb[V[:, 2] < 1.20] = self.MITTEN
        return rgb

    def tee(self, P) -> np.ndarray:
        """Quilted coat: soft rolls between stitched lines."""
        quilt = np.abs(np.sin(math.pi * (P[:, 2] - 0.02) / 0.088)) ** 0.5
        return self.long_sleeved(P, self.HEM_Z) - 0.0070 * (quilt - 0.5) * (np.abs(P[:, 0]) < 0.19)

    def ruff(self, P) -> np.ndarray:
        return self.hood(P, 0.0050)

    def zipper(self, P) -> np.ndarray:
        return tube(P, self.zip_at, [0.0060] * len(self.zip_at))

    def pompom(self, P) -> np.ndarray:
        q = P - self.HEAD_C - v3(0, -0.042, 0.168)
        u, v, w = (q * 210.0).T
        return norm(q) - 0.036 - 0.0035 * np.sin(u) * np.sin(v) * np.sin(w)

    def outfit(self, add) -> None:
        bw = self.body_weights
        self.zip_at = self.front_line(self.tee, self.HEM_Z + 0.02, 1.34, 16)
        self.wear_on_head(add, "beanie", self.beanie, 560, self.HAT)
        self.wear_on_head(add, "beanie_cuff", self.beanie_cuff, 360, self.HAT_DARK)
        self.wear_on_head(add, "pompom", self.pompom, 260, self.POM, low=0.10)
        self.wear_top(add, 2300, flat(self.PARKA), 0.70)
        self.wear_cuffs(add, self.PARKA_DARK)
        add("ruff", self.ruff, (-0.16, -0.20, 1.22), (0.16, 0.14, 1.47), 0.0035, 900, flat(self.FUR), bw)
        add("zipper", self.zipper, (-0.02, 0.05, 0.74), (0.02, 0.24, 1.37), 0.0026, 130, flat(self.PARKA_DARK), bw)
        self.wear_pants(add, 620)
        add("boot_shafts", self.boot_shafts, (-0.28, -0.13, 0.06), (0.20, 0.15, 0.27), 0.0035, 300, flat(self.SHOE), bw)
        self.wear_shoes(add, 340, 320)


if __name__ == "__main__":
    raise SystemExit(Winter().main())
