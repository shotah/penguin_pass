# SPDX-License-Identifier: CC0-1.0
"""Cattle: a shared `Cow` body and one subclass per breed. (Blender 5.3)

Shared sculpting, rig, and export live in `pp_animals_base.py`. Guide: `docs/animals.md`.

Run (`-- --draft` only renders a review sheet):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animal_cow.py"
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

from pp_animals_base import (
    Animal,
    Loft,
    bell,
    blob,
    cone,
    ell,
    fbm,
    flat,
    limb,
    mirror,
    mix,
    painted,
    patches,
    project,
    rgb,
    rigid,
    run,
    smax,
    smin,
    smoothstep,
    sweep,
    torso,
    v3,
)


class Cow(Animal):
    """Shared cattle body. `heavy` gives the broader mountain build."""

    voxel = 0.012
    tris = 6500
    bounds = ((-0.50, -1.0, -0.03), (0.50, 1.75, 1.62))
    k_neck, k_head, k_leg = 0.15, 0.07, 0.11
    heavy = False
    graze_head = -0.7
    graze_dip = (-0.04, 0.015)
    graze_clear = 0.07
    coat = 0x34363C
    ear_inner = 0x8C7470
    tail_root = 0xEDE8DE
    tuft = 0x34363C
    hoof = 0x3C3A38
    horn = 0.85
    udder_size = 1.0

    def design(self):
        g = self.g = 1.10 if self.heavy else 1.0
        deep = 0.03 if self.heavy else 0.0
        rows = [
            (-0.87, 1.30, 1.16, 0.05), (-0.83, 1.37, 1.02, 0.15), (-0.75, 1.405, 0.92, 0.215),
            (-0.60, 1.42, 0.84, 0.255), (-0.44, 1.41, 0.74, 0.285), (-0.24, 1.39, 0.65, 0.33),
            (-0.02, 1.38, 0.635, 0.33), (0.20, 1.39, 0.665, 0.295), (0.38, 1.415, 0.68, 0.265),
            (0.52, 1.40, 0.69, 0.23), (0.63, 1.33, 0.73, 0.175), (0.70, 1.20, 0.81, 0.11), (0.74, 1.06, 0.92, 0.04),
        ]
        self.body_l = torso([(y, t, b - deep, w * g) for y, t, b, w in rows], power=2.35, pear=0.15)

        self.neck_l = Loft((0.46, 1.04), (1.16, 1.27), [
            (-0.15, 0.33, 0.31, 0.20 * g), (0.08, 0.29, 0.30, 0.185 * g), (0.30, 0.215, 0.25, 0.145 * g),
            (0.52, 0.165, 0.20, 0.118 * g), (0.70, 0.135, 0.16, 0.105), (0.80, 0.09, 0.11, 0.08), (0.85, 0.02, 0.02, 0.02),
        ], power=2.2, pear=0.12)
        # Head axis runs from the poll down the face to the nose.
        self.head_l = H = Loft((1.17, 1.34), (1.47, 0.98), [
            (-0.08, 0.02, 0.04, 0.05), (-0.05, 0.07, 0.12, 0.105), (0.02, 0.09, 0.16, 0.128),
            (0.10, 0.092, 0.18, 0.132), (0.18, 0.088, 0.17, 0.112), (0.26, 0.08, 0.135, 0.092),
            (0.34, 0.076, 0.11, 0.088), (0.41, 0.076, 0.10, 0.102), (0.46, 0.066, 0.085, 0.102),
            (0.495, 0.04, 0.055, 0.075), (0.51, 0.01, 0.015, 0.03),
        ], power=2.7)
        self.muzzle = H.at(0.50, -0.01)
        self.joints = {
            "Body": v3(0, 0, 1.02), "Belly": v3(0, -0.08, 1.0), "Neck": v3(0, 0.50, 0.98), "Head": H.at(0.06, -0.07),
            "Jaw": H.at(0.14, -0.08), "EarR": H.at(0.04, -0.03, 0.11),
            "Tail": v3(0, -0.82, 1.35), "Tail2": v3(0, -0.905, 1.10), "Tail3": v3(0, -0.915, 0.82),
        }
        self.belly = (v3(0, -0.08, 0.92), v3(0.42, 0.40, 0.36))

        x = 0.165 * g
        fl = limb(x, [
            (1.12, 0.40, 0.06, 0.06, 0.04), (1.00, 0.42, 0.13, 0.12, 0.075), (0.86, 0.44, 0.13, 0.12, 0.088),
            (0.72, 0.43, 0.105, 0.115, 0.082), (0.60, 0.44, 0.08, 0.08, 0.066), (0.48, 0.455, 0.06, 0.056, 0.054),
            (0.41, 0.46, 0.062, 0.056, 0.058), (0.35, 0.458, 0.046, 0.046, 0.044), (0.22, 0.452, 0.038, 0.044, 0.038),
            (0.15, 0.45, 0.046, 0.056, 0.047), (0.10, 0.465, 0.046, 0.046, 0.046), (0.07, 0.475, 0.046, 0.042, 0.046),
            (0.05, 0.475, 0.02, 0.02, 0.02),
        ])
        self.front = dict(f=fl, hip=(x, 0.43, 0.95), knee=(x, 0.465, 0.41), ankle=(x, 0.452, 0.14), hoof=(0.052, 0.062, 0.075, 0.03))
        x = 0.18 * g
        bl = limb(x, [
            (1.32, -0.60, 0.08, 0.08, 0.04), (1.20, -0.60, 0.17, 0.17, 0.085), (1.05, -0.60, 0.19, 0.19, 0.105 * g),
            (0.90, -0.59, 0.18, 0.17, 0.10 * g), (0.78, -0.60, 0.145, 0.145, 0.088), (0.66, -0.66, 0.095, 0.105, 0.068),
            (0.56, -0.70, 0.07, 0.09, 0.056), (0.51, -0.71, 0.062, 0.088, 0.054), (0.44, -0.70, 0.049, 0.058, 0.044),
            (0.26, -0.675, 0.040, 0.048, 0.039), (0.16, -0.665, 0.047, 0.058, 0.048), (0.10, -0.65, 0.047, 0.047, 0.047),
            (0.07, -0.64, 0.047, 0.042, 0.047), (0.05, -0.64, 0.02, 0.02, 0.02),
        ])
        self.back = dict(f=bl, hip=(x, -0.60, 1.10), knee=(x, -0.715, 0.52), ankle=(x, -0.665, 0.15), hoof=(0.053, 0.062, 0.075, 0.03))

    def torso(self, P, M):
        g = self.g
        d = self.body_l(P)
        d = smin(d, ell(M, (0.215 * g, -0.45, 1.31), (0.075, 0.09, 0.07)), 0.08)  # hook bones
        d = smin(d, ell(M, (0.10, -0.80, 1.25), (0.06, 0.07, 0.07)), 0.07)  # pin bones
        d = smin(d, ell(M, (0.17 * g, 0.40, 1.10), (0.09, 0.13, 0.27), (-22, 0, 0)), 0.10)  # shoulder blade
        d = smin(d, ell(P, (0, 0.60, 0.80), (0.11, 0.16, 0.12)), 0.10)  # brisket
        d = smin(d, ell(P, (0, -0.10, 0.80), (0.27 * g, 0.36, 0.17)), 0.10)  # paunch
        d = smin(d, cone(P, (0, -0.70, 1.37), (0, -0.85, 1.34), 0.05, 0.035), 0.05)  # tailhead
        if not self.heavy:
            d = smax(d, -ell(M, (0.40, -0.34, 1.24), (0.10, 0.10, 0.09)), 0.08)  # hollow flank
        return d

    def neck(self, P, M):
        d = self.neck_l(P)
        return smin(d, cone(P, (0, 0.62, 0.80), (0, 1.10, 1.08), 0.07, 0.04), 0.10)  # dewlap

    def head(self, P, M):
        H = self.head_l
        d = H(P)
        d = smin(d, ell(M, H.at(0.15, -0.11, 0.065), (0.055, 0.09, 0.095)), 0.05)  # cheek
        return smin(d, ell(M, H.at(0.12, 0.035, 0.105), (0.035, 0.045, 0.04)), 0.04)  # brow

    def markings(self):
        """`(base coat, crisp layers)` for this breed."""
        raise NotImplementedError

    def paint(self, V, T, N):
        H = self.head_l

        def muzzle(P):
            t, s, _ = H.frame(P)
            return np.where(P[:, 1] > 1.2, 0.435 - t - 0.3 * np.minimum(s + 0.02, 0), 1.0)

        base, layers = self.markings()
        return painted(V, T, N, base, [*layers, (muzzle, flat(rgb(0xD2A294)))])

    def extras(self):
        H = self.head_l
        coat = rgb(self.coat)
        self.eye(H.at(0.135, 0.02, 0.14), 0.025, lid=coat * 0.85)
        self.spot(H.at(0.51, 0.012, 0.05), (0.018, 0.010, 0.012), rgb(0x5A3A36))
        self.mouth(0.40, 0.485, -0.058, 0.004, rgb(0x6A4640))
        e = self.joints["EarR"]
        self.ears([e - v3(0.03, 0, 0), e + v3(0.06, -0.01, 0.0), e + v3(0.13, 0.0, -0.015), e + v3(0.19, 0.02, -0.04)],
                  [0.025, 0.055, 0.05, 0.008], [0.02, 0.016, 0.012, 0.005], (0, 0.35, -1), coat, rgb(self.ear_inner))
        k = self.horn
        for sx in (-1, 1):
            b = H.at(0.0, 0.04, 0.09)
            pts = [b + k * v3(*o) for o in ((0, 0, 0), (0.07, 0.0, 0.02), (0.12, 0.03, 0.055), (0.135, 0.07, 0.11))]
            V, T, N, u, _ = sweep([p * v3(sx, 1, 1) for p in pts], [0.034 * k, 0.027 * k, 0.018 * k, 0.004], side=(0, 1, 0), n=8)
            self.add(V, T, N, mix(rgb(0xDCCFB0), rgb(0x5E5448), smoothstep(0.5, 1.0, u)), rigid("Head"), shade=0.4)
        self.tail([(0, -0.78, 1.36), (0, -0.86, 1.335), (0, -0.90, 1.22), (0, -0.91, 1.0), (0, -0.915, 0.75), (0, -0.92, 0.66), (0, -0.92, 0.56), (0, -0.92, 0.46)],
                  [0.04, 0.034, 0.027, 0.021, 0.019, 0.036, 0.040, 0.008], lambda V, u: mix(rgb(self.tail_root), rgb(self.tuft), smoothstep(0.66, 0.72, u)), n=18)
        self.hooves(rgb(self.hoof))

        k = self.udder_size
        uc = v3(0, -0.40, 0.69)

        def udder(P):
            d = ell(P, uc, v3(0.15, 0.19, 0.14) * k)
            M = mirror(P)
            for dy in (-0.07, 0.07):
                a = uc + v3(0.065, dy, -0.10) * k
                d = smin(d, cone(M, a, a + v3(0, 0, -0.085) * k, 0.022, 0.015), 0.03)
            return d

        self.sculpt(udder, uc - v3(0.2, 0.24, 0.26), uc + v3(0.2, 0.24, 0.18), 0.009, 320, flat(rgb(0xDDAEA2)), rigid("Body"))


class Holstein(Cow):
    asset_id = "pp_cow_holstein"
    notes = "Holstein dairy cow with crisp charcoal patches."

    def markings(self):
        H = self.head_l
        white, dark = rgb(0xEDE8DE), rgb(self.coat)
        blobs = [((-0.25, 0.10, 1.15), (0.40, 0.30, 0.38)), ((-0.30, -0.15, 0.98), (0.25, 0.18, 0.20)),
                 ((0.25, -0.50, 1.20), (0.40, 0.32, 0.34)), ((0.30, -0.30, 1.00), (0.2, 0.16, 0.18)),
                 ((0.25, 0.40, 1.15), (0.32, 0.26, 0.36)), ((-0.25, -0.70, 1.25), (0.30, 0.22, 0.26)),
                 ((0.0, 0.95, 1.22), (0.30, 0.30, 0.32)), ((-0.1, 0.62, 1.15), (0.3, 0.2, 0.3)), ((0.30, 0.02, 1.05), (0.12, 0.10, 0.10)),
                 ((0.0, -0.15, 1.45), (0.2, 0.14, 0.15))]

        def patch(P):
            d = patches(P, blobs)
            d = np.maximum(d, 0.58 - P[:, 2] + 0.08 * fbm(P, 6, 4.0))
            t, s, x = H.frame(P)
            width = 0.03 + 0.045 * bell(t, 0.10, 0.07) + 0.07 * smoothstep(0.24, 0.42, t) + 0.012 * fbm(P, 12)
            blaze = np.maximum(np.abs(x) - width, -0.03 - s)
            face = np.maximum(-blaze, t - 0.40)
            return np.where(P[:, 1] > 1.08, face, d)

        base = lambda P, N: white * (0.97 + 0.03 * fbm(P, 7))[:, None]
        return base, [(patch, lambda P, N: dark * (1.0 + 0.10 * fbm(P, 8, 2.0))[:, None])]


class Simmental(Cow):
    asset_id = "pp_cow_brown"
    notes = "Simmental mountain cow with a white face and a brass cowbell."
    heavy = True
    coat = 0x9A5A34
    ear_inner = 0xC8A88C
    tail_root = 0xEDE5D6
    tuft = 0xEDE5D6
    hoof = 0x5A4C40
    horn = 1.2
    udder_size = 0.8

    def markings(self):
        H = self.head_l
        red, deep, white = rgb(0xA8653A), rgb(0x8A4C2C), rgb(0xEDE5D6)

        def base(P, N):
            return mix(deep, red, np.clip(smoothstep(0.6, 1.4, P[:, 2]) * 0.8 + 0.3 * fbm(P, 5, 3.0), 0, 1))

        def marks(P):
            t, s, _ = H.frame(P)
            w = 0.06 * fbm(P, 6, 5.0)
            face = np.where(P[:, 1] > 1.0, -0.02 - t + 0.4 * w + 0.5 * np.maximum(-s - 0.08, 0), 1.0)
            belly = P[:, 2] - 0.72 + w + 0.6 * np.maximum(np.abs(P[:, 1] + 0.05) - 0.32, 0)
            socks = P[:, 2] - 0.34 + w
            back = patches(P, [((0.0, 0.30, 1.45), (0.16, 0.22, 0.16)), ((0.05, -0.80, 1.32), (0.22, 0.18, 0.24)),
                               ((-0.1, -0.25, 1.45), (0.14, 0.16, 0.12))], seed=6.0)
            return np.minimum.reduce([face, belly, socks, back])

        return base, [(marks, lambda P, N: white * (0.97 + 0.03 * fbm(P, 7))[:, None])]

    def extras(self):
        super().extras()
        self.collar()

    def collar(self):
        L = self.neck_l
        t0 = 0.46

        def band(P):
            t, _, _ = L.frame(P)
            d = np.abs(self.neck(P, mirror(P)) - 0.006) - 0.011
            return smax(d, np.abs(t - t0) - 0.04, 0.008)

        c = L.at(t0)
        self.sculpt(band, c - v3(0.24, 0.28, 0.45), c + v3(0.24, 0.28, 0.32), 0.007, 360, flat(rgb(0x5E3A26)), self.weights)
        low, _ = project(self.skin, L.at(t0, -0.3))
        top = low + v3(0, 0, -0.005)
        prof = [(0, 0.03), (0.03, 0.05), (0.08, 0.058), (0.14, 0.072), (0.165, 0.078), (0.17, 0.06)]
        V, T, N, u, _ = sweep([top - v3(0, 0, z) for z, _ in prof], [r for _, r in prof], [r * 0.75 for _, r in prof], n=8, sides=12)
        W = self.weights(low[None])
        self.add(V, T, N, mix(rgb(0xA87A30), rgb(0xD9AE4E), smoothstep(0.0, 0.8, u)), np.tile(W, (len(V), 1)), shade=0.4)
        V, T, N = blob(top - v3(0, 0, 0.18), (0.02, 0.02, 0.02), n=8, m=4)
        self.add(V, T, N, rgb(0x5A4A3A), np.tile(W, (len(V), 1)), shade=0)


ANIMALS = [Holstein, Simmental]


if __name__ == "__main__":
    raise SystemExit(run([make() for make in ANIMALS]))
