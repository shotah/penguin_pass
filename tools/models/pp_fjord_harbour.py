# SPDX-License-Identifier: CC0-1.0
"""Waterfront buildings, piers, and boats for Fjord Shelf.

Z = 0 is the waterline. Waterfront buildings face the water with +Y
(glTF -Z); boats point their bows the same way. Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fjord_harbour.py"
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_fjord_kit import V, run  # noqa: E402

PILE = -5.0


def piles(k, xs, ys, top):
    for x in xs:
        for y in ys:
            k.tube([(x, y, PILE), (x, y, top)], 0.17, "Wood_Tar", sides=6, shade=lambda p, n: 0.65 + 0.35 * min(max(p.z / 1.5, 0), 1))
    for y in ys:
        k.box(min(xs) - 0.2, max(xs) + 0.2, y - 0.12, y + 0.12, top - 0.3, top, "Wood_Tar")


def deck(k, x0, x1, y0, y1, z):
    k.box(x0, x1, y0, y1, z - 0.15, z, "Wood_Deck", uvf=lambda p, n: (p.y, p.x + p.z))


def rorbu(k, wall="Clad_Red", roof="Roof_Dark"):
    """Fisherman's cabin on piles."""
    z = 1.8
    L, W = 7.0, 5.0
    piles(k, (-2.8, 0, 2.8), (-3.6, -1.2, 1.2, 3.6, 5.6), z - 0.15)
    deck(k, -3.1, 3.1, -3.9, 5.9, z)
    with k.at(rot=90):
        zr = k.gable(L, W, z, z + 3.0, 2.6, wall, roof, over=0.4, gover=0.4)
        k.corners(L, W, z, z + 3.0)
        with k.side(L, W, "r"):
            k.door(-0.9, z, 1.0, 2.1, "white", steps=False)
            k.window(1.1, z + 0.9, 1.1, 1.3)
            k.window(0, z + 3.4, 0.9, 1.0, rows=2)
        with k.side(L, W, "l"):
            k.window(0, z + 0.9, 1.2, 1.3)
            k.window(0, z + 3.4, 0.9, 1.0, rows=2)
        for s in "fb":
            with k.side(L, W, s):
                for x in (-1.8, 1.8):
                    k.window(x, z + 0.9, 1.1, 1.3)
        k.chimney(-1.5, 0.3, zr - 1, zr + 0.9, 0.55, "dark")
    for x in (-3.0, 3.0):
        k.box(x - 0.05, x + 0.05, 3.5, 5.8, z + 0.9, z + 1.0, "white")
        for y in (3.6, 4.7, 5.8):
            k.cbox((x, y, z + 0.5), (0.1, 0.1, 1.0), "white")
    k.box(-3.0, 1.0, 5.75, 5.85, z + 0.9, z + 1.0, "white")
    for x in (-1, 1):
        k.cbox((x, 5.8, z + 0.5), (0.1, 0.1, 1.0), "white")
    for i in range(6):
        k.box(1.6, 2.6, 5.9 + i * 0.02, 6.0 + i * 0.02, 0.2 + i * 0.3, 0.26 + i * 0.3, "Wood_Log")
    for x in (1.6, 2.6):
        k.cbox((x, 5.95, 0.6), (0.08, 0.1, 2.6), "Wood_Log")
    # Landward stone footing.
    k.box(-2.6, 2.6, -4.2, -1.5, PILE, z - 0.15, "Stone_Dry")


def rorbu_ochre(k):
    rorbu(k, "Clad_Ochre", "Roof_Slate")


def naust(k):
    """Stone-and-timber boathouse with a slipway."""
    L, W = 8.0, 5.4
    with k.at(rot=90):
        for s in (-1, 1):
            k.box(-4, 4, s * 2.3, s * 2.9, -3.0, 1.4, "Stone_Dry", bevel=0.05)
        k.box(-4.2, -3.6, -2.9, 2.9, -3.0, 1.4, "Stone_Dry")
        k.box(-4, 4, -2.7, 2.7, 1.4, 2.8, "Clad_Grey")
        k.extrude_x([(-2.7, 2.79), (2.7, 2.79), (0, 5.0)], -4, 4, "Clad_Falu")
        k.roof(L, W, 2.8, 2.2, "Roof_Turf", over=0.5, gover=0.5, thick=0.38, trim="Wood_Tar", cross=True)
        with k.side(L, W, "r"):
            k.box(-1.7, 1.7, -0.1, 0.03, -0.2, 2.7, "black")
            for s in (-1, 1):
                k.box(s * 1.7, s * 1.9, -0.1, 0.15, -0.5, 2.9, "Wood_Tar")
                with k.at(s * 1.8, 0.1, 0, s * 70):
                    k.box(0, -s * 1.6, -0.04, 0.04, 0.4, 2.6, "Clad_Falu")
            k.box(-2.0, 2.0, -0.1, 0.18, 2.7, 2.95, "Wood_Tar")
        k.extrude([(-3, 0.6), (4, 0.3), (9, -1.5), (9, -3), (-3, -3)], -1.6, 1.6, "Wood_Deck")
        for y in (-0.5, 0.5):
            k.beam((3, y, 0.42), (8.5, y, -1.25), 0.15, 0.12, "Wood_Tar")


def brygge(k):
    """Row of three tall gabled wharf warehouses."""
    z = 2.0
    k.box(-10.5, 10.5, -7, 6, PILE, z - 0.1, "Stone_Ashlar")
    piles(k, [-10 + i * 2.5 for i in range(9)], (6.5, 9.0), z - 0.15)
    deck(k, -10.5, 10.5, 5.8, 9.3, z)
    for i, (wall, h, rise) in enumerate((("Clad_Falu", 8.0, 4.2), ("Clad_Ochre", 9.0, 4.4), ("Clad_White", 7.6, 4.0))):
        x = (i - 1) * 6.8
        trim = "white" if i < 2 else "green"
        with k.at(x, -0.5, 0, 90):
            L, W = 12.0, 6.6
            k.gable(L, W, z - 0.1, z + h, rise, wall, "Roof_Red" if i != 1 else "Roof_Dark", over=0.15, gover=0.5, rafters=False, trim=trim)
            k.corners(L, W, z, z + h, trim)
            with k.side(L, W, "r"):
                k.door(0, z, 2.0, 2.6, "Wood_Tar", trim, steps=False, double=True)
                for fl in (3.4, 6.0):
                    k.door(0, z + fl, 1.4, 1.9, "Wood_Tar", trim, steps=False, double=True)
                    for wx in (-2.1, 2.1):
                        k.window(wx, z + fl + 0.3, 0.9, 1.3, trim)
                for wx in (-2.2, 2.2):
                    k.window(wx, z + 0.9, 1.0, 1.4, trim)
                k.window(0, z + h + 0.8, 1.0, 1.2, trim, rows=2)
                k.beam((0, 0, z + h + 2.8), (0, 1.6, z + h + 2.8), 0.2, 0.22, "Wood_Tar")
                k.tube([(0, 1.5, z + h + 2.8), (0, 1.5, z + 6.5)], 0.03, "rope", sides=4)
            with k.side(L, W, "l"):
                k.door(0, z, 1.6, 2.4, "Wood_Tar", trim, steps=False, double=True)
                for fl in (3.7, 6.3):
                    for wx in (-1.5, 1.5):
                        k.window(wx, z + fl, 1.0, 1.3, trim)
            if i != 1:
                with k.side(L, W, "f" if i == 0 else "b"):
                    for fl in (1.0, 3.7, 6.3):
                        for wx in (-4, -1.3, 1.3, 4):
                            k.window(wx, z + fl, 1.0, 1.3, trim)
    for x, y in ((-8, 7.5), (-7, 7.8), (5, 7.2)):
        crate(k, x, y, z)
    for x in (-9, -3, 3, 9):
        bollard(k, x, 9.0, z)


def crate(k, x, y, z, s=0.9):
    k.cbox((x, y, z + s / 2), (s, s, s), "Wood_Plank", bevel=0.03)
    for d in (-0.3, 0.3):
        k.cbox((x + d * s, y, z + s / 2), (0.08, s + 0.04, s + 0.04), "Wood_Tar")


def barrel(k, x, y, z, mat="Wood_Log"):
    k.lathe([(0.3, z), (0.38, z + 0.45), (0.3, z + 0.9)], mat, sides=10, c=(x, y))
    for h in (0.2, 0.68):
        k.lathe([(0.365, z + h), (0.37, z + h + 0.06)], "iron", sides=10, c=(x, y))


def bollard(k, x, y, z):
    k.lathe([(0.22, z), (0.15, z + 0.15), (0.14, z + 0.45), (0.22, z + 0.5), (0.2, z + 0.6)], "iron", sides=8, c=(x, y))


def pier(k):
    """Timber jetty running 16 m out along +Y."""
    z = 1.4
    ys = [-2 + i * 3 for i in range(7)]
    piles(k, (-1.2, 1.2), ys, z - 0.15)
    deck(k, -1.4, 1.4, -2.5, 16.5, z)
    deck(k, -4, 4, 13.5, 16.5, z + 0.01)
    piles(k, (-3.8, 3.8), (13.8, 16.2), z - 0.15)
    for y in ys:
        for x in (-1.3, 1.3):
            if y < 13:
                k.tube([(x, y, z - 0.2), (x, y, z + 0.5)], 0.12, "Wood_Tar", sides=6)
    for x in (-3.5, 3.5):
        bollard(k, x, 16.1, z)
    k.tube([(3.6, 14, z), (3.6, 14, z + 3.2), (3.0, 14, z + 3.4)], 0.06, "iron", sides=6)
    k.lathe([(0.12, z + 2.9), (0.18, z + 3.2), (0.05, z + 3.35)], "glow", sides=8, c=(3.0, 14))
    barrel(k, -3, 14.3, z)
    crate(k, -2.2, 14.2, z, 0.7)


def ferry_quay(k):
    """Concrete ferry berth with linkspan, running out along +Y. Deck at 3 m."""
    z = 3.0
    k.box(-6, 6, -6, 22, PILE - 2, z, "Stone_Ashlar", bevel=0.08)
    k.box(-6.1, 6.1, -6, 22.1, z - 0.4, z + 0.02, "grey")
    for y in range(0, 22, 4):
        for x in (-6.15, 6.15):
            k.cbox((x, y, 1.2), (0.3, 0.5, 3.4), "Wood_Tar")
        bollard(k, 5.5, y + 1, z)
        bollard(k, -5.5, y + 1, z)
    # Linkspan and gantry.
    k.extrude_x([(22, z), (30, 1.6), (30, 1.3), (22, z - 0.4)], -3.5, 3.5, "iron")
    for x in (-4.2, 4.2):
        k.box(x - 0.4, x + 0.4, 21, 22, z, z + 8, "yellow")
        k.beam((x, 21.5, z + 7.5), (x * 0.8, 28, 2.0), 0.12, 0.12, "iron")
    k.box(-4.6, 4.6, 21.1, 21.9, z + 7.4, z + 8.2, "yellow")
    # Dolphins.
    for y in (34, 46):
        for a in range(5):
            t = a * math.tau / 5
            k.tube([(7 + math.cos(t) * 1.2, y + math.sin(t) * 1.2, PILE), (7 + math.cos(t) * 0.5, y + math.sin(t) * 0.5, 4.5)], 0.3, "Wood_Tar", sides=6)
        k.lathe([(1.0, 3.0), (1.0, 3.4)], "iron", sides=8, c=(7, y))
    # Waiting shelter.
    with k.at(-3.5, 4, 0, 90):
        k.gable(5, 3, z, z + 2.6, 1.2, "Clad_Red", "Roof_Dark", over=0.4, gover=0.3, rafters=False)
        k.corners(5, 3, z, z + 2.6)
        with k.side(5, 3, "b"):
            k.window(-1.2, z + 0.9, 1.4, 1.2, cols=3, rows=1)
            k.door(1.2, z, 1.0, 2.1, "white", steps=False)


def light(k):
    """Small harbour light on a stone cairn."""
    k.lathe([(2.6, -3.0), (2.2, 0.5), (1.6, 2.0)], "Stone_Dry", sides=10)
    k.lathe([(1.3, 2.0), (1.0, 5.5)], "white", sides=12)
    k.lathe([(1.25, 3.0), (1.14, 4.3)], "red", sides=12)
    k.lathe([(1.5, 5.5), (1.5, 5.7)], "iron", sides=12)
    k.lathe([(0.7, 5.7), (0.7, 6.8)], "glow", sides=8)
    for i in range(8):
        a = i * math.tau / 8
        k.tube([(0.72 * math.cos(a), 0.72 * math.sin(a), 5.7), (0.72 * math.cos(a), 0.72 * math.sin(a), 6.8)], 0.04, "red", sides=4)
        k.tube([(1.4 * math.cos(a), 1.4 * math.sin(a), 5.7), (1.4 * math.cos(a), 1.4 * math.sin(a), 6.5)], 0.03, "iron", sides=4)
    k.tube([(1.4 * math.cos(i * math.tau / 12), 1.4 * math.sin(i * math.tau / 12), 6.5) for i in range(13)], 0.03, "iron", sides=4)
    k.lathe([(0.95, 6.8), (0.8, 7.1), (0.3, 7.6), (0.05, 8.0)], "red", sides=12)


# ---- boats ----------------------------------------------------------------
def hull(k, L, B, depth, sheer, draft, mat, deck_mat="Wood_Deck", double=False, inner=None, n=14, stripe=None, keel=None):
    """Lofted hull along Y. Returns a function giving (half beam, sheer z) at t in 0..1."""

    def sec(t):
        if double:
            b = math.sin(math.pi * min(max(t, 0.0), 1.0)) ** 0.75
        else:
            b = (0.72 + 0.28 * math.sin(min(t / 0.45, 1) * math.pi / 2)) if t < 0.45 else max(math.cos((t - 0.45) / 0.55 * math.pi / 2), 0) ** 0.8
        s = depth + sheer * ((2 * t - 1) ** 2 if double else max(t - 0.3, 0) ** 2 * 2 + 0.3 * max(0.3 - t, 0))
        return max(b * B / 2, 0.03), s

    rings = []
    for i in range(n + 1):
        t = i / n
        y = (t - 0.5) * L
        b, s = sec(t)
        endk = min(1.0, b / (B * 0.25))
        d = draft * (0.35 + 0.65 * endk)
        half = [(0.0, -d), (0.55, -d * 0.8), (0.85, -d * 0.25), (0.95, s * 0.25), (1.0, s * 0.7), (1.03, s)]
        ring = [(-u * b, y, z) for u, z in reversed(half[1:])] + [(u * b, y, z) for u, z in half]
        if inner:
            fl = max(s - inner, 0.1)
            ring += [(0.9 * b, y, s), (0.75 * b, y, fl), (-0.75 * b, y, fl), (-0.9 * b, y, s)]
        else:
            ring += [(0.0, y, s + 0.05)]
        rings.append(ring)
    m = len(rings[0])

    def rm(j, i):
        if i >= 10:
            return mat if inner and i in (10, m - 1) else deck_mat
        band = min(i, 9 - i)  # 0 at gunwale
        if band == 0 and stripe:
            return stripe
        if band >= 3 and keel:
            return keel
        return mat

    k.loft(rings, mat, ring_mats=rm, crease=50, uvf=lambda p, n: (p.y, p.z + p.x * 0.3))
    return sec


def rowboat(k, mat="Hull_White", stripe="blue"):
    L = 5.2
    hull(k, L, 1.7, 0.55, 0.4, 0.3, mat, "Wood_Plank", double=True, inner=0.4, stripe=stripe)
    for y in (-1.2, 0.1, 1.3):
        w = 0.68 if abs(y) < 1 else 0.55
        k.box(-w, w, y - 0.14, y + 0.14, 0.42, 0.47, "Wood_Plank")
    for s in (-1, 1):
        k.tube([(s * 0.3, -1.6, 0.55), (s * 0.45, 1.4, 0.6)], 0.03, "wood_pale", sides=4)
        k.cbox((s * 0.3, -1.7, 0.55), (0.14, 0.6, 0.03), "wood_pale")


def rowboat_green(k):
    rowboat(k, "Hull_Green", "white")


def fishing_boat(k, mat="Hull_White", stripe="red"):
    """Sjark: wheelhouse forward, working deck aft."""
    L = 11.0
    hull(k, L, 3.8, 1.3, 0.9, 1.2, mat, stripe=stripe, keel="falu")
    k.box(-1.1, 1.1, 0.2, 2.8, 1.2, 3.4, "white", bevel=0.06)
    k.box(-1.3, 1.3, 0.0, 3.1, 3.4, 3.55, stripe, bevel=0.04)
    for s in "fblr":
        with k.at(0, 1.5, 0):
            with k.side(2.2, 2.6, s):
                k.box(-0.8, 0.8, -0.02, 0.03, 2.5, 3.15, "glass")
                k.box(-0.03, 0.03, 0, 0.05, 2.5, 3.15, "white")
    k.tube([(0, 1.2, 3.5), (0, 1.2, 7.0)], [0.09, 0.05], "white", sides=6)
    k.tube([(-0.9, 1.2, 5.8), (0.9, 1.2, 5.8)], 0.05, "white", sides=4)
    k.cbox((0, 1.2, 6.2), (1.0, 0.15, 0.15), "dark")
    k.tube([(0, 1.2, 5.0), (0, -3.5, 3.6)], 0.05, "white", sides=4)
    for s in (-1, 1):
        k.tube([(0, 1.2, 6.8), (s * 1.7, 0.5, 1.4)], 0.02, "dark", sides=3)
        k.tube([(s * 1.5, -4.6, 1.3), (s * 1.3, -4.6, 3.4)], 0.07, "iron", sides=5)
    k.tube([(-1.3, -4.6, 3.4), (1.3, -4.6, 3.4)], 0.07, "iron", sides=5)
    k.tube([(-0.8, -3.2, 1.9), (0.8, -3.2, 1.9)], 0.5, "green", sides=10)
    for i, c in enumerate(("blue", "orange", "blue")):
        k.cbox((0.8 - (i % 2) * 1.6, -1.2 - i * 0.3, 1.55), (0.8, 0.55, 0.4), c)
    k.blob((-1.0, -2.2, 1.6), (0.25, 0.25, 0.25), "orange", sub=1, rough=0)
    k.blob((1.2, -2.3, 1.65), (0.28, 0.28, 0.28), "orange", sub=1, rough=0)


def fishing_boat_b(k):
    fishing_boat(k, "Hull_Blue", "white")


def ferry(k):
    """Double-ended car ferry."""
    L, B = 46.0, 12.0
    hull(k, L, B, 2.6, 0.3, 2.5, "Hull_Steel", "grey", double=True, n=20, stripe="white", keel="falu")
    for s in (-1, 1):
        k.box(s * 4.2, s * 5.8, -14, 14, 2.5, 6.0, "white", bevel=0.1)
        for i in range(12):
            y = -12 + i * 2.18
            k.box(s * 5.75, s * 5.84, y, y + 1.5, 4.2, 5.2, "glass")
    k.box(-5.8, 5.8, -11, 11, 7.2, 7.6, "white")
    for s in (-1, 1):
        k.box(s * 4.6, s * 5.6, -11, 11, 6.0, 7.2, "white")
    k.box(-4.6, 4.6, -9, 9, 7.6, 10.0, "white", bevel=0.1)
    for s in (-1, 1):
        for i in range(10):
            y = -8.3 + i * 1.68
            k.box(s * 4.55, s * 4.64, y, y + 1.4, 8.4, 9.5, "glass")
        k.box(-4, 4, s * 8.95, s * 9.04, 8.4, 9.5, "glass")
    k.box(-5, 5, -9.5, 9.5, 10.0, 10.25, "white")
    k.box(-2.6, 2.6, -3, 3, 10.2, 12.6, "white", bevel=0.1)
    k.box(-2.66, 2.66, -3.06, 3.06, 11.3, 12.2, "glass")
    k.box(-6, 6, -1, 1, 10.2, 10.5, "white")
    k.box(-3, 3, -3.4, 3.4, 12.6, 12.85, "navy")
    k.tube([(0, 0, 12.8), (0, 0, 17)], [0.15, 0.08], "white", sides=6)
    k.cbox((0, 0, 15.5), (3, 0.2, 0.2), "white")
    for s in (-1, 1):
        k.box(s * 3.4 - 0.7, s * 3.4 + 0.7, -6.5, -4.5, 10.2, 13.2, "red", bevel=0.2)
        k.box(s * 3.4 - 0.72, s * 3.4 + 0.72, -6.52, -4.48, 12.5, 13.25, "dark", bevel=0.2)
        for y in (-6, 0, 6):
            k.tube([(s * 5.3, y - 1.5, 8.2), (s * 5.3, y + 1.5, 8.2)], 0.5, "orange", sides=8)
    # Cars on deck.
    cols = ["red", "blue", "white", "grey", "green", "yellow"]
    for i in range(8):
        x, y = (-1.8, 1.8)[i % 2], (-17, -12.5, 12.5, 17)[i // 2]
        c = cols[i % 6]
        k.cbox((x, y, 3.2), (1.8, 4.0, 0.8), c, bevel=0.15)
        k.cbox((x, y - 0.2, 3.85), (1.5, 2.2, 0.6), "glass", bevel=0.12)
    for s in (-1, 1):
        k.extrude_x([(s * 20, 2.7), (s * 24.5, 4.5), (s * 24.5, 4.8), (s * 20, 3.0)], -2.5, 2.5, "iron")


def cruise(k):
    """Coastal express steamer."""
    L, B = 90.0, 16.0
    hull(k, L, B, 6.0, 2.0, 4.0, "black", "Wood_Deck", n=24, stripe="white", keel="red")
    # Red sheer line.
    k.loft([[(sx * w, y, z) for sx, z in ((-1, 6.0), (1, 6.0), (1, 6.5), (-1, 6.5))] for y, w in ((-44, 5.9), (-30, 7.6), (-5, 8.25), (10, 7.6), (25, 5.6))], "red", smooth=False)

    def tier(w, y0, y1, z0, z1, rake=3.0):
        def ring(z, sh):
            pts = []
            for i in range(9):
                a = math.pi * i / 8
                pts.append((w * math.cos(a), y1 - rake - sh + rake * math.sin(a), z))
            for i in range(9):
                a = math.pi + math.pi * i / 8
                pts.append((w * math.cos(a), y0 + 2 + 2 * math.sin(a), z))
            return pts
        zm0, zm1 = z0 + (z1 - z0) * 0.4, z0 + (z1 - z0) * 0.78
        k.loft([ring(z0, 0), ring(zm0, 0.2), ring(zm1, 0.4), ring(z1, 0.5)], "white", ring_mats=lambda j, i: "glass" if j == 1 else "white", crease=50)

    tier(7.6, -40, 30, 6.0, 9.0, 6)
    tier(7.2, -36, 27, 9.0, 11.8, 5)
    tier(6.6, -28, 24, 11.8, 14.6, 5)
    tier(7.8, 14, 22, 14.6, 17.2, 3)
    tier(5.0, -14, 12, 14.6, 17.0, 3)
    for s in (-1, 1):
        for i in range(5):
            y = -18 + i * 6.5
            k.tube([(s * 7.6, y - 2.6, 12.6), (s * 7.6, y - 1.8, 12.6), (s * 7.6, y + 1.8, 12.6), (s * 7.6, y + 2.6, 12.6)], [0.3, 1.0, 1.0, 0.3], "orange", sides=8)
    rings = [[(2.2 * math.cos(a) * sc, -6 + off + 4.5 * math.sin(a) * sc, z) for a in (i * math.tau / 12 for i in range(12))] for z, off, sc in ((16.5, 0, 1), (21, -1.5, 0.95), (22.5, -2, 0.93), (24, -2.5, 0.9))]
    k.loft(rings, "red", ring_mats=lambda j, i: ("red", "white", "black")[j])
    k.tube([(0, 16, 17), (0, 14, 25)], [0.3, 0.12], "white", sides=6)
    k.cbox((0, 14.6, 22.5), (5, 0.3, 0.3), "white")


def sailboat(k):
    hull(k, 10.0, 3.2, 1.0, 0.3, 0.8, "Hull_White", "white", stripe="navy", keel="navy")
    k.loft([[(-1, -1.5, 1.0), (1, -1.5, 1.0), (0.8, 2.5, 1.0), (-0.8, 2.5, 1.0)], [(-0.8, -1.3, 1.6), (0.8, -1.3, 1.6), (0.5, 1.8, 1.5), (-0.5, 1.8, 1.5)]], "white", smooth=False)
    for s in (-1, 1):
        k.beam((s * 0.93, -1.0, 1.3), (s * 0.75, 1.6, 1.28), 0.08, 0.22, "glass")
    k.tube([(0, 1.0, 1.4), (0, 1.0, 14.5)], [0.1, 0.06], "grey", sides=6)
    k.tube([(0, 1.0, 2.4), (0.5, -3.2, 2.4)], 0.07, "grey", sides=5)

    def sail(a, b, c, belly):
        a, b, c = V(a), V(b), V(c)
        n = 5
        # Closed thin sail: front and back grids.
        front, back = [], []
        idx = {}
        for i in range(n + 1):
            for j in range(n + 1 - i):
                u, v = i / n, j / n
                p = a + (b - a) * u + (c - a) * v
                bulge = belly * math.sin(math.pi * min(u + v * 0.5, 1)) * math.sin(math.pi * min(v + 0.15, 1)) * (1 if i + j < n else 0.3)
                idx[i, j] = len(front)
                front.append(p + V((bulge + 0.03, 0, 0)))
                back.append(p + V((bulge - 0.03, 0, 0)))
        m = len(front)
        fs = []
        for i in range(n):
            for j in range(n - i):
                t = (idx[i, j], idx[i + 1, j], idx[i, j + 1])
                fs += [t, tuple(q + m for q in reversed(t))]
                if i + j < n - 1:
                    t = (idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1])
                    fs += [t, tuple(q + m for q in reversed(t))]
        edge = [idx[i, 0] for i in range(n)] + [idx[n - i, i] for i in range(n)] + [idx[0, n - i] for i in range(n)]
        for q in range(len(edge)):
            e0, e1 = edge[q], edge[(q + 1) % len(edge)]
            fs.append((e1, e0, e0 + m, e1 + m))
        k.shell(front + back, fs, "white", smooth=True, crease=80)

    sail((0, 0.9, 2.6), (0.5, -3.1, 2.6), (0, 0.9, 14.2), 0.5)
    sail((0, 4.8, 1.5), (0.9, 1.4, 2.0), (0, 1.15, 12.5), 0.6)


def longship(k):
    """Clinker longship with a striped square sail."""
    L = 20.0
    sec = hull(k, L, 4.6, 1.1, 1.6, 0.8, "Hull_Tar", "Wood_Deck", double=True, inner=0.6, n=18, stripe="ochre")
    for s in (-1, 1):
        k.tube([(0, s * 9.6, 1.5), (0, s * 10.4, 3.0), (0, s * 10.5, 4.2), (0, s * 10.0, 4.9), (0, s * 9.5, 4.7)], [0.25, 0.2, 0.17, 0.14, 0.08], "Wood_Tar", sides=6)
    for i in range(12):
        t = 0.2 + i * 0.6 / 11
        b, z = sec(t)
        y = (t - 0.5) * L
        for s in (-1, 1):
            k.tube([(s * (b * 1.03), y, z - 0.15), (s * (b * 1.03 + 0.08), y, z - 0.15)], 0.42, ("red", "yellow")[i % 2], sides=10, smooth=False)
    k.tube([(0, 0, 0.5), (0, 0, 13)], [0.2, 0.1], "Wood_Log", sides=8)
    k.tube([(-5, 0.3, 11.5), (5, 0.3, 11.5)], 0.1, "Wood_Log", sides=6)
    cols, rws = 8, 5
    vs, fs, fm = [], [], []

    def P(i, j, o):
        u, v = i / cols, j / rws
        return ((u - 0.5) * 9.6 * (1 + 0.1 * v), 0.4 + o + 1.8 * math.sin(math.pi * u) * math.sin(math.pi * min(v * 0.9 + 0.05, 1)), 11.4 - v * 7.5)

    for o in (0.04, -0.04):
        vs += [P(i, j, o) for j in range(rws + 1) for i in range(cols + 1)]
    m = (cols + 1) * (rws + 1)
    I = lambda i, j: j * (cols + 1) + i  # noqa: E731
    for j in range(rws):
        for i in range(cols):
            q = (I(i, j), I(i + 1, j), I(i + 1, j + 1), I(i, j + 1))
            fs += [q, tuple(a + m for a in reversed(q))]
            fm += [("red", "cream")[i % 2]] * 2
    edge = [I(i, 0) for i in range(cols)] + [I(cols, j) for j in range(rws)] + [I(cols - i, rws) for i in range(cols)] + [I(0, rws - j) for j in range(rws)]
    for q in range(len(edge)):
        a, b = edge[q], edge[(q + 1) % len(edge)]
        fs.append((b, a, a + m, b + m))
        fm.append("cream")
    k.shell(vs, fs, "cream", smooth=True, crease=80, face_mats=fm)
    for s in (-1, 1):
        k.tube([(0, 0, 12.8), (0, s * 9.5, 2.6)], 0.03, "rope", sides=3)


def kayak(k):
    hull(k, 4.6, 0.7, 0.22, 0.12, 0.12, "orange", "yellow", double=True, n=10)
    k.lathe([(0.3, 0.2), (0.28, 0.3)], "dark", sides=8)
    k.tube([(-1.1, 0.3, 0.45), (1.1, -0.3, 0.45)], 0.025, "dark", sides=4)
    for s in (-1, 1):
        k.cbox((s * 1.05, -s * 0.29, 0.45), (0.4, 0.16, 0.03), "white")


MODELS = [
    ("pp_fjord_rorbu", "building", "Red fisherman's cabin on piles; waterline at 0, deck toward the water.", rorbu),
    ("pp_fjord_rorbu_ochre", "building", "Ochre fisherman's cabin on piles; waterline at 0.", rorbu_ochre),
    ("pp_fjord_naust", "building", "Stone and timber boathouse with slipway; waterline at 0.", naust),
    ("pp_fjord_brygge", "building", "Row of gabled wharf warehouses; waterline at 0.", brygge),
    ("pp_fjord_pier", "prop", "Timber T-jetty running out along -Z; waterline at 0.", pier),
    ("pp_fjord_ferry_quay", "prop", "Ferry berth with linkspan; deck 3 m above the waterline.", ferry_quay),
    ("pp_fjord_light", "prop", "Small red and white harbour light on a cairn.", light),
    ("pp_fjord_rowboat", "prop", "Clinker færing rowboat.", rowboat),
    ("pp_fjord_rowboat_green", "prop", "Green clinker rowboat.", rowboat_green),
    ("pp_fjord_sjark", "prop", "White coastal fishing boat.", fishing_boat),
    ("pp_fjord_sjark_blue", "prop", "Blue coastal fishing boat.", fishing_boat_b),
    ("pp_fjord_ferry", "prop", "Double-ended car ferry.", ferry),
    ("pp_fjord_steamer", "prop", "Coastal express ship.", cruise),
    ("pp_fjord_sailboat", "prop", "Sloop under sail.", sailboat),
    ("pp_fjord_longship", "prop", "Clinker longship with striped sail.", longship),
    ("pp_fjord_kayak", "prop", "Sea kayak.", kayak),
]

if __name__ == "__main__":
    run(MODELS, "pp_fjord_harbour.py", "pp_fjord_harbour", water=True)
