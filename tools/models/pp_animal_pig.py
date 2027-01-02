# SPDX-License-Identifier: CC0-1.0
"""`pp_pig`, a farm pig with forward-folding ears. (Blender 5.3)

Shared sculpting, rig, and export live in `pp_animals_base.py`. Guide: `docs/animals.md`.

Run (`-- --draft` only renders a review sheet):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animal_pig.py"
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

from pp_animals_base import (
    Animal,
    Loft,
    bell,
    ell,
    fbm,
    flat,
    limb,
    mix,
    painted,
    rgb,
    run,
    smin,
    smoothstep,
    torso,
    v3,
)


class Pig(Animal):
    asset_id = "pp_pig"
    notes = "Farm pig with forward-folding ears and muddy trotters."
    voxel = 0.008
    tris = 6000
    bounds = ((-0.40, -0.72, -0.03), (0.40, 0.98, 0.95))
    k_neck, k_head, k_leg = 0.10, 0.06, 0.07
    ao_scale = 0.65
    ao_depth = 0.32
    graze_head = -0.75
    graze_dip = (-0.05, 0.01)
    graze_clear = 0.03
    hide, rose, pale = 0xE0A898, 0xD49084, 0xE8B8A8

    def design(self):
        self.body_l = torso([
            (-0.60, 0.58, 0.50, 0.04), (-0.56, 0.68, 0.40, 0.14), (-0.46, 0.75, 0.33, 0.215), (-0.28, 0.79, 0.29, 0.25),
            (-0.08, 0.805, 0.275, 0.265), (0.12, 0.80, 0.29, 0.255), (0.27, 0.785, 0.31, 0.23), (0.38, 0.73, 0.35, 0.18),
            (0.45, 0.65, 0.42, 0.10), (0.48, 0.57, 0.50, 0.03),
        ], power=2.3, pear=0.06)
        self.neck_l = Loft((0.27, 0.55), (0.55, 0.52), [
            (-0.1, 0.23, 0.23, 0.21), (0.08, 0.215, 0.21, 0.20), (0.20, 0.18, 0.18, 0.17), (0.30, 0.14, 0.14, 0.13), (0.37, 0.05, 0.05, 0.05),
        ])
        self.head_l = H = Loft((0.51, 0.58), (0.83, 0.42), [
            (-0.10, 0.04, 0.05, 0.05), (-0.05, 0.12, 0.15, 0.13), (0.03, 0.135, 0.17, 0.15), (0.11, 0.118, 0.165, 0.138),
            (0.18, 0.088, 0.13, 0.108), (0.25, 0.07, 0.095, 0.084), (0.31, 0.068, 0.075, 0.074), (0.35, 0.072, 0.07, 0.077),
            (0.365, 0.066, 0.064, 0.071),
        ], power=2.3, pear=0.12)
        self.muzzle = H.at(0.365, 0.0)
        self.joints = {
            "Body": v3(0, 0, 0.54), "Belly": v3(0, -0.08, 0.54), "Neck": v3(0, 0.28, 0.52), "Head": v3(0, 0.51, 0.53),
            "Jaw": H.at(0.12, -0.08), "EarR": H.at(0.05, 0.10, 0.095),
            "Tail": v3(0, -0.57, 0.62), "Tail2": v3(0, -0.63, 0.63), "Tail3": v3(0, -0.67, 0.60),
        }
        self.belly = (v3(0, -0.08, 0.50), v3(0.32, 0.30, 0.28))
        x = 0.14
        fl = limb(x, [
            (0.60, 0.23, 0.05, 0.05, 0.04), (0.48, 0.24, 0.10, 0.10, 0.075), (0.36, 0.25, 0.08, 0.08, 0.068),
            (0.27, 0.255, 0.058, 0.058, 0.054), (0.19, 0.26, 0.046, 0.044, 0.044), (0.13, 0.26, 0.038, 0.038, 0.037),
            (0.09, 0.26, 0.040, 0.042, 0.039), (0.055, 0.27, 0.040, 0.036, 0.039), (0.035, 0.27, 0.015, 0.015, 0.015),
        ])
        self.front = dict(f=fl, hip=(x, 0.24, 0.50), knee=(x, 0.268, 0.19), ankle=(x, 0.26, 0.09), hoof=(0.043, 0.046, 0.055, 0.015))
        x = 0.145
        bl = limb(x, [
            (0.70, -0.38, 0.06, 0.06, 0.04), (0.58, -0.38, 0.15, 0.15, 0.10), (0.44, -0.38, 0.14, 0.14, 0.10),
            (0.33, -0.40, 0.09, 0.10, 0.075), (0.24, -0.435, 0.055, 0.07, 0.050), (0.19, -0.44, 0.045, 0.055, 0.042),
            (0.13, -0.43, 0.038, 0.040, 0.037), (0.09, -0.425, 0.040, 0.043, 0.039), (0.055, -0.415, 0.040, 0.036, 0.039),
            (0.035, -0.415, 0.015, 0.015, 0.015),
        ])
        self.back = dict(f=bl, hip=(x, -0.38, 0.56), knee=(x, -0.445, 0.22), ankle=(x, -0.425, 0.09), hoof=(0.043, 0.046, 0.055, 0.015))

    def torso(self, P, M):
        d = self.body_l(P)
        d = smin(d, ell(M, (0.13, -0.39, 0.52), (0.13, 0.18, 0.20)), 0.08)  # ham
        return smin(d, ell(M, (0.14, 0.23, 0.52), (0.11, 0.14, 0.19)), 0.08)

    def head(self, P, M):
        H = self.head_l
        d = smin(H(P), ell(M, H.at(0.08, -0.10, 0.08), (0.075, 0.10, 0.09)), 0.05)  # jowl
        t, s, _ = H.frame(P)
        return d - 0.004 * np.sin(t * 110) * bell(t, 0.25, 0.05) * smoothstep(0.0, 0.04, s)

    def paint(self, V, T, N):
        H = self.head_l
        hide, rose, pale = rgb(self.hide), rgb(self.rose), rgb(self.pale)

        def base(P, N):
            t, _, _ = H.frame(P)
            c = mix(hide, pale, smoothstep(0.2, 0.9, N[:, 2]) * 0.5)
            c = mix(c, rose, np.clip(0.5 * smoothstep(0.40, 0.25, P[:, 2]) + 0.35 * fbm(P, 6, 7.0), 0, 1))
            c = mix(c, rgb(0xD08A80), 0.8 * smoothstep(0.22, 0.36, t) * (P[:, 1] > 0.6))
            mud = smoothstep(0.24, 0.06, P[:, 2] + 0.05 * fbm(P, 12, 3.0))
            return mix(c, rgb(0x8E705C), 0.75 * mud)

        def disc(P):
            t, _, _ = H.frame(P)
            return np.where(P[:, 1] > 0.7, 0.353 - t, 1.0)

        return painted(V, T, N, base, [(disc, flat(rgb(0xDE9A90)))])

    def extras(self):
        H = self.head_l
        self.eye(H.at(0.15, 0.05, 0.12), 0.017, look=(0.6, 0.8, 0.15), lid=rgb(0xC98A7E))
        self.spot(H.at(0.375, 0.0, 0.028), (0.014, 0.008, 0.018), rgb(0x5E3634), depth=0.3)
        self.mouth(0.25, 0.335, -0.05, 0.003, rgb(0x8A5650))
        e = self.joints["EarR"]
        self.ears([e - v3(0.01, 0.01, 0.03), e + v3(0.03, 0.03, 0.045), e + v3(0.07, 0.10, 0.05), e + v3(0.10, 0.16, 0.0)],
                  [0.05, 0.075, 0.062, 0.01], [0.016, 0.013, 0.010, 0.005], (1, 0, -0.7), rgb(0xDE9E90), rgb(0xCC847C), cup=0.25)
        pts = [v3(0, -0.54, 0.61), v3(0, -0.61, 0.625)]
        for i in range(9):
            a = i * 0.95
            r = 0.032 * (1 - i / 14)
            pts.append(v3(r * math.sin(a), -0.63 - 0.008 * i, 0.595 + r * math.cos(a)))
        self.tail(pts, np.linspace(0.02, 0.007, len(pts)), lambda V, u: mix(rgb(0xDC9C8E), rgb(0xCC8478), u), n=24, sides=6)
        self.hooves(rgb(0x5A4640))


ANIMALS = [Pig]


if __name__ == "__main__":
    raise SystemExit(run([make() for make in ANIMALS]))
