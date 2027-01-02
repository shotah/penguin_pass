# SPDX-License-Identifier: CC0-1.0
"""`pp_sheep`, a black-faced alpine sheep in a full fleece. (Blender 5.3)

Shared sculpting, rig, and export live in `pp_animals_base.py`. Guide: `docs/animals.md`.

Run (`-- --draft` only renders a review sheet):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animal_sheep.py"
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

from pp_animals_base import (
    Animal,
    Loft,
    ell,
    limb,
    mix,
    painted,
    rgb,
    run,
    smin,
    smoothstep,
    torso,
    v3,
    wave,
)


class Sheep(Animal):
    asset_id = "pp_sheep"
    notes = "Black-faced alpine sheep in a full fleece."
    voxel = 0.008
    tris = 6000
    bounds = ((-0.40, -0.66, -0.03), (0.40, 1.02, 1.08))
    k_neck, k_head, k_leg = 0.09, 0.03, 0.05
    ao_scale = 0.6
    ao_depth = 0.42
    graze_head = -0.65
    graze_dip = (-0.04, 0.01)
    graze_clear = 0.04
    fleece, fleece_shade, face = 0xE9E2D0, 0xCFC3AA, 0x4A403C

    def design(self):
        self.body_l = torso([
            (-0.52, 0.64, 0.56, 0.04), (-0.48, 0.73, 0.45, 0.15), (-0.38, 0.785, 0.39, 0.22), (-0.18, 0.80, 0.36, 0.255),
            (0.05, 0.795, 0.36, 0.255), (0.22, 0.80, 0.38, 0.23), (0.33, 0.77, 0.42, 0.18), (0.40, 0.69, 0.50, 0.09), (0.42, 0.63, 0.56, 0.03),
        ], power=2.3, pear=0.08)
        self.neck_l = Loft((0.24, 0.59), (0.64, 0.80), [
            (-0.1, 0.17, 0.17, 0.16), (0.08, 0.155, 0.165, 0.145), (0.24, 0.12, 0.13, 0.11), (0.36, 0.09, 0.095, 0.08),
            (0.44, 0.062, 0.068, 0.058), (0.50, 0.02, 0.02, 0.02),
        ])
        self.head_l = H = Loft((0.65, 0.84), (0.84, 0.69), [
            (-0.05, 0.01, 0.02, 0.02), (-0.03, 0.045, 0.06, 0.058), (0.02, 0.06, 0.085, 0.072), (0.08, 0.062, 0.09, 0.070),
            (0.13, 0.058, 0.078, 0.055), (0.185, 0.050, 0.062, 0.047), (0.23, 0.042, 0.054, 0.045), (0.26, 0.026, 0.038, 0.035),
            (0.275, 0.005, 0.01, 0.012),
        ], power=2.3)
        self.muzzle = H.at(0.27, -0.01)
        self.joints = {
            "Body": v3(0, 0, 0.58), "Belly": v3(0, -0.05, 0.58), "Neck": v3(0, 0.26, 0.56), "Head": H.at(0.03, -0.03),
            "Jaw": H.at(0.08, -0.04), "EarR": H.at(0.03, 0.0, 0.062),
            "Tail": v3(0, -0.47, 0.69), "Tail2": v3(0, -0.545, 0.61), "Tail3": v3(0, -0.56, 0.52),
        }
        self.belly = (v3(0, -0.05, 0.56), v3(0.32, 0.28, 0.26))
        x = 0.115
        fl = limb(x, [
            (0.60, 0.22, 0.04, 0.04, 0.03), (0.50, 0.23, 0.07, 0.07, 0.05), (0.38, 0.235, 0.055, 0.055, 0.046),
            (0.29, 0.245, 0.036, 0.036, 0.033), (0.22, 0.25, 0.034, 0.032, 0.033), (0.18, 0.25, 0.025, 0.025, 0.024),
            (0.11, 0.248, 0.023, 0.025, 0.023), (0.08, 0.248, 0.028, 0.032, 0.028), (0.045, 0.26, 0.028, 0.026, 0.028),
            (0.03, 0.26, 0.01, 0.01, 0.01),
        ])
        self.front = dict(f=fl, hip=(x, 0.23, 0.52), knee=(x, 0.255, 0.22), ankle=(x, 0.248, 0.08), hoof=(0.031, 0.036, 0.045, 0.016))
        x = 0.125
        bl = limb(x, [
            (0.68, -0.32, 0.05, 0.05, 0.03), (0.58, -0.32, 0.11, 0.11, 0.07), (0.46, -0.32, 0.10, 0.10, 0.065),
            (0.37, -0.35, 0.06, 0.06, 0.044), (0.28, -0.385, 0.038, 0.05, 0.033), (0.23, -0.38, 0.028, 0.034, 0.026),
            (0.12, -0.365, 0.024, 0.027, 0.024), (0.085, -0.36, 0.029, 0.033, 0.029), (0.045, -0.347, 0.029, 0.026, 0.029),
            (0.03, -0.347, 0.01, 0.01, 0.01),
        ])
        self.back = dict(f=bl, hip=(x, -0.32, 0.60), knee=(x, -0.39, 0.28), ankle=(x, -0.36, 0.085), hoof=(0.032, 0.036, 0.045, 0.016))

    def wool(self, P):
        """Soft rounded locks, stretched downward the way fleece hangs."""
        x, y, z = (P * v3(30, 30, 22)).T
        a = np.sin(x + 1.4 * np.sin(y * 0.7 + 1.0)) * np.sin(y * 1.1 + 1.4 * np.sin(z * 0.8)) * np.sin(z + 1.2 * np.sin(x * 0.9))
        b = np.sin(x * 1.9 + 2.0) * np.sin(y * 1.7 + z) * np.sin(z * 1.8 + x)
        return 0.017 * np.sqrt(a * a + 0.03) + 0.004 * b + 0.008 * wave(P, 9, 2.0)

    def torso(self, P, M):
        d = self.body_l(P)
        d = smin(d, ell(P, (0, 0.30, 0.54), (0.15, 0.13, 0.15)), 0.08)
        d = smin(d, ell(M, (0.12, -0.33, 0.47), (0.11, 0.14, 0.16)), 0.08)
        d = smin(d, ell(M, (0.115, 0.23, 0.43), (0.08, 0.095, 0.12)), 0.07)
        return d - self.wool(P)

    def neck(self, P, M):
        t, _, _ = self.neck_l.frame(P)
        return self.neck_l(P) - self.wool(P) * smoothstep(0.44, 0.32, t)

    def cap(self, P):
        return ell(P, self.head_l.at(0.0, 0.02), (0.078, 0.085, 0.052), (-38, 0, 0)) - 0.6 * self.wool(P)

    def head(self, P, M):
        H = self.head_l
        d = smin(H(P), ell(M, H.at(0.09, -0.05, 0.038), (0.03, 0.05, 0.05)), 0.03)
        return smin(d, self.cap(P), 0.015)

    def paint(self, V, T, N):
        H = self.head_l
        cream, shade, face = rgb(self.fleece), rgb(self.fleece_shade), rgb(self.face)

        def base(P, N):
            w = np.clip(self.wool(P) / 0.02, 0, 1)
            c = mix(shade, cream, np.clip(0.35 + 0.5 * w + 0.3 * smoothstep(0.35, 0.8, P[:, 2]), 0, 1))
            return mix(c, rgb(0xB8A88C), 0.45 * smoothstep(0.48, 0.34, P[:, 2]))

        def bare(P):
            tn, _, _ = self.neck_l.frame(P)
            f = np.where(P[:, 1] > 0.48, 0.385 - tn, 1.0) + 0.012 * wave(P, 30)
            f = np.maximum(f, 0.010 - self.cap(P))
            return np.minimum(f, P[:, 2] - 0.315 + 0.015 * wave(P, 30, 1.0))

        def skin_c(P, N):
            t, _, _ = H.frame(P)
            return mix(face, rgb(0x6A5E58), smoothstep(0.18, 0.27, t) * (P[:, 1] > 0.55) * 0.8)

        return painted(V, T, N, base, [(bare, skin_c)])

    def extras(self):
        H = self.head_l
        face = rgb(self.face)
        self.eye(H.at(0.09, 0.012, 0.08), 0.015, iris=0x8A6A3A)
        self.spot(H.at(0.27, 0.005, 0.02), (0.010, 0.007, 0.007), rgb(0x241E1C))
        e = self.joints["EarR"]
        self.ears([e - v3(0.02, 0, 0), e + v3(0.05, 0, 0.0), e + v3(0.10, 0.01, -0.02), e + v3(0.14, 0.02, -0.045)],
                  [0.016, 0.034, 0.030, 0.006], [0.012, 0.010, 0.008, 0.004], (0, 0.5, -1), face, rgb(0x6E5C5A))
        self.tail([(0, -0.42, 0.70), (0, -0.51, 0.67), (0, -0.555, 0.59), (0, -0.565, 0.49), (0, -0.56, 0.42)],
                  [0.05, 0.055, 0.05, 0.042, 0.012], lambda V, u: mix(rgb(self.fleece) * 0.97, rgb(self.fleece_shade) * 0.95, u), n=10, sides=10)
        self.hooves(rgb(0x35302E))


ANIMALS = [Sheep]


if __name__ == "__main__":
    raise SystemExit(run([make() for make in ANIMALS]))
