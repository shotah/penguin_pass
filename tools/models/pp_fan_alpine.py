# SPDX-License-Identifier: CC0-1.0
"""Roadside spectator `pp_fan_alpine`: blonde side braid, snowflake sweater, ringing a cowbell (Blender 5.3).

Look and contract: `docs/people-style.md`. Shared sculpting, wardrobe, rig,
loops, and export live in `pp_people_base.py`.

Run (`--draft` keeps the glTF out of the game, `--only hero,face` limits the previews):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fan_alpine.py" -- --draft
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import pp_fans_base as base
from pp_fan_cheer_a import CheerA
from pp_people_base import axis_rot, catmull, flat, rigid, smax, tube, v3


class Alpine(CheerA):
    ASSET_ID = "pp_fan_alpine"
    SKIN = base.hex_srgb(0xEBB899)
    SKIN_BLUSH = base.hex_srgb(0xE07F6C)
    LIPS = base.hex_srgb(0xCF7568)
    HAIR = base.hex_srgb(0xC79A55)
    HAIR_LIGHT = base.hex_srgb(0xE6C583)
    BROW = base.hex_srgb(0x94703E)
    IRIS = base.hex_srgb(0x4F86B0)
    IRIS_RIM = base.hex_srgb(0x2F5270)
    SWEATER = base.hex_srgb(0xB8383C)
    BAND = base.hex_srgb(0xF4ECDF)
    DENIM = base.hex_srgb(0x34415E)
    DENIM_FADE = base.hex_srgb(0x4E5E80)
    SHOE = base.hex_srgb(0x7A5236)
    SOLE = base.hex_srgb(0x3E3836)
    BELL = base.hex_srgb(0xD0A23E)
    BELL_STRAP = base.hex_srgb(0x5A3A2A)
    SCALE = 0.99
    LONG_SLEEVES = True
    HEM_Z = 0.862
    FACE_W, JAW_W, CHEEK, NOSE = 1.05, 1.02, 1.10, 0.90
    GRIP = {"L": 0.0, "R": 72.0}
    WAVE_ARM = "L"
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2050, 1700, 620
    PONY = v3(-0.045, -0.090, -0.030)

    def _build_locks(self) -> list:
        locks = super()._build_locks()
        path = catmull([(-0.050, -0.085, -0.030), (-0.088, -0.040, -0.072), (-0.098, 0.030, -0.125), (-0.088, 0.088, -0.190), (-0.080, 0.110, -0.262), (-0.078, 0.112, -0.318)], 44)
        plait = 0.0205 * (1.0 + 0.20 * np.cos(np.arange(44) * 1.15)) * np.interp(np.arange(44), [0, 34, 43], [1.0, 0.82, 0.35])
        return [*locks[: self.COMBED], *locks[self.COMBED + 5 :], (path, plait)]

    def tee(self, P) -> np.ndarray:
        return self.long_sleeved(P, self.HEM_Z)

    def stripes(self, P) -> np.ndarray:
        return np.minimum(self.hoop(P, self.tee, 1.262, 0.007, width=0.130), self.hoop(P, self.tee, 1.158, 0.007, width=0.130))

    def flakes(self, P) -> np.ndarray:
        return self.spots(P, self.tee, self.flake_at, 0.0165)

    def bell(self, P) -> np.ndarray:
        lat, n, f = self.hand_frame("R")
        q = (P - self.WRIST["R"]) @ np.column_stack([lat, n, f]) - v3(0.008, 0.026, 0.120)
        t = np.clip(q[:, 2] / 0.100, 0, 1)
        r = np.hypot(q[:, 0] / 1.15, q[:, 1] / 0.85) - (0.026 + 0.022 * t + 0.008 * t**6)
        return smax(smax(r, np.abs(q[:, 2] - 0.050) - 0.050, 0.008), -np.maximum(r + 0.007, 0.012 - q[:, 2]), 0.002)

    def bell_strap(self, P) -> np.ndarray:
        lat, n, f = self.hand_frame("R")
        q = (P - self.WRIST["R"]) @ np.column_stack([lat, n, f])
        return tube(q, catmull([(0.008, 0.026, 0.126), (-0.014, 0.022, 0.104), (-0.030, 0.014, 0.078)], 7), [0.008] * 7)

    def outfit(self, add) -> None:
        bw = self.body_weights
        self.flake_at = self.torso_spots(self.tee, [(1.210, (-48, -24, 0, 24, 48, 135, 158, 180, 202, 225))])
        self.wear_top(add, 1750, flat(self.SWEATER))
        add("collar", self.collar, (-0.12, -0.12, 1.35), (0.12, 0.13, 1.48), 0.0026, 320, flat(self.SWEATER), bw)
        self.wear_cuffs(add, self.BAND)
        add("stripes", self.stripes, (-0.17, -0.17, 1.13), (0.17, 0.19, 1.29), 0.0026, 620, flat(self.BAND), bw)
        add("flakes", self.flakes, (-0.17, -0.17, 1.18), (0.17, 0.19, 1.24), 0.0022, 300, flat(self.BAND), bw, shade=0.0)
        self.wear_pants(add)
        self.wear_shoes(add)
        pts = self.WRIST["R"] + 0.12 * self.FORE_DIR["R"]
        add("bell", self.bell, pts - 0.16, pts + 0.16, 0.0028, 380, flat(self.BELL), rigid("HandR"))
        add("bell_strap", self.bell_strap, pts - 0.12, pts + 0.12, 0.0026, 80, flat(self.BELL_STRAP), rigid("HandR"))

    def cheer_pose(self, t: float) -> dict:
        """Cowbell held high and shaken hard, four rings per loop."""
        p = 2 * math.pi * t
        ring, late, body = math.sin(4 * p), 0.5 - 0.5 * math.cos(2 * p - 0.5), math.sin(p)
        pose = {
            "Torso": axis_rot((0, 1, 0), -4.0 + 2.5 * body) @ axis_rot((1, 0, 0), -1.0 + 2.0 * late),
            "Chest": axis_rot((1, 0, 0), 2.0), "Head": axis_rot((1, 0, 0), 2.0 + 3.0 * late) @ axis_rot((0, 1, 0), 5.0 * body),
            "ClavicleR": axis_rot((0, 1, 0), -16.0 - 2.0 * ring),
        }
        pose |= self.arm_pose("R", (0.80, 0.34, 0.52), (-0.10, 0.35, 1.0), 42 + 15 * ring, 0, -26 * math.sin(4 * p - 0.9))
        pose |= self.arm_pose("L", (-0.36, 0.10, -1.0), (0.30, 1.0, 0.3), 74 + 10 * late, 0, 4)
        return {"rot": pose, "drop": 0.014 - 0.010 * math.cos(2 * p), "shift": 0.012 * body}


if __name__ == "__main__":
    raise SystemExit(Alpine().main())
