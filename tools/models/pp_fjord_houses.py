# SPDX-License-Identifier: CC0-1.0
"""Painted timber houses, farm buildings, and a stave church for Fjord Shelf.

Front doors face Blender +Y (glTF -Z). Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fjord_houses.py"
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_fjord_kit import V, run  # noqa: E402

FOOT = -1.8


def rows(k, L, W, which, xs, z, **kw):
    with k.side(L, W, which):
        for x in xs:
            k.window(x, z, **kw)


def porch(k, x, z, w, d, wall, roof, trim="white", h=2.6):
    """Open gabled porch on the local +Y wall."""
    with k.at(x, d / 2, 0, 90):
        k.box(-d / 2 - 0.1, d / 2, -w / 2, w / 2, FOOT, z, "Stone_Dry")
        for s in (-1, 1):
            k.cbox((d / 2 - 0.12, s * (w / 2 - 0.12), z + h / 2), (0.16, 0.16, h), trim)
            k.box(-d / 2, d / 2 - 0.1, s * (w / 2 - 0.12) - 0.04, s * (w / 2 - 0.12) + 0.04, z + 0.85, z + 0.95, trim)
            for i in range(5):
                px = -d / 2 + 0.25 + i * (d - 0.5) / 4
                k.cbox((px, s * (w / 2 - 0.12), z + 0.45), (0.06, 0.06, 0.85), trim)
            k.beam((d / 2 - 0.12, s * (w / 2 - 0.12), z + h - 0.6), (d / 2 - 0.12, s * (w / 2 - 0.7), z + h - 0.05), 0.08, 0.08, trim)
        k.box(d / 2 - 0.2, d / 2 - 0.04, -w / 2, w / 2, z + h - 0.2, z + h, trim)
        k.extrude_x([(-w / 2, z + h), (w / 2, z + h), (0, z + h + w * 0.42)], d / 2 - 0.2, d / 2 - 0.06, wall)
        k.roof(d + 0.6, w, z + h, w * 0.42, roof, over=0.25, gover=0.0, thick=0.12, trim=trim, rafters=False)
    with k.at(0, d - 0.6, 0):
        k.stairs(x, z, w - 0.4, FOOT, land=0.6)


def cross_gable(k, x, W, z1, w, rise, wall, roof, trim="white", depth=3.0):
    """Wall dormer rising from the front wall."""
    with k.at(x, W / 2 - depth / 2, 0, 90):
        k.box(-depth / 2, depth / 2, -w / 2, w / 2, z1 - 0.5, z1 + 1.2, wall)
        k.extrude_x([(-w / 2, z1 + 1.19), (w / 2, z1 + 1.19), (0, z1 + 1.2 + rise)], -depth / 2, depth / 2 - 0.005, wall)
        for s in (-1, 1):
            k.cbox((depth / 2 - 0.04, s * (w / 2 - 0.04), z1 + 0.6), (0.16, 0.16, 1.2), trim)
        with k.at(0.6, 0, 0):
            k.roof(depth + 1.2 - 0.6 + 0.6, w, z1 + 1.2, rise, roof, over=0.35, gover=-0.25, thick=0.16, trim=trim, rafters=False)
    with k.at(x, W / 2, 0):
        k.window(0, z1 + 0.25, 1.2, 1.3, trim, cols=2, rows=3)


def farmhouse(k):
    """Long white two-storey farmhouse."""
    k.ao = (0, 1.5, 0.75)
    L, W, z0, z1 = 13.0, 7.0, 0.8, 6.4
    wall, roof = "Clad_White", "Roof_Slate"
    k.plinth(L, W, z0, FOOT)
    zr = k.gable(L, W, z0, z1, 3.4, wall, roof, over=0.6, gover=0.5)
    k.corners(L, W, z0, z1, "sage")
    k.band(L, W, 3.55, 0.16, "sage")
    k.band(L, W, z0, 0.14, "sage")
    for s, xs in (("f", (-5, -2.6, 2.6, 5)), ("b", (-5, -2.6, 0, 2.6, 5))):
        rows(k, L, W, s, xs, 1.6, w=1.05, h=1.5, trim="sage")
        rows(k, L, W, s, (-5, -2.6, 0, 2.6, 5), 4.3, w=1.05, h=1.4, trim="sage")
    for s in "lr":
        rows(k, L, W, s, (-1.6, 1.6), 1.6, w=1.0, h=1.5, trim="sage")
        rows(k, L, W, s, (-1.6, 1.6), 4.3, w=1.0, h=1.4, trim="sage")
        rows(k, L, W, s, (0,), 6.9, w=0.9, h=1.1, trim="sage", rows=2)
    with k.side(L, W, "f"):
        k.door(0, z0, 1.3, 2.3, "green", "sage", steps=False, double=True)
        porch(k, 0, z0, 2.8, 1.8, wall, roof, "sage")
    for x in (-3.4, 3.4):
        k.chimney(x, 0, zr - 1, zr + 1.3)


def red_house(k):
    """Falu-red one-and-a-half storey house with a cross gable."""
    k.ao = (0, 1.5, 0.75)
    L, W, z0, z1 = 10.0, 7.0, 0.7, 4.9
    wall, roof = "Clad_Falu", "Roof_Dark"
    k.plinth(L, W, z0, FOOT)
    zr = k.gable(L, W, z0, z1, 3.6, wall, roof)
    k.corners(L, W, z0, z1)
    k.band(L, W, z0, 0.12)
    cross_gable(k, 0, W, z1, 3.4, 1.9, wall, roof)
    rows(k, L, W, "f", (-3.1, 3.1), 1.6, w=1.2, h=1.5, box=True)
    rows(k, L, W, "b", (-3, 0, 3), 1.6, w=1.1, h=1.5)
    for s in "lr":
        rows(k, L, W, s, (-1.5, 1.5), 1.6, w=1.1, h=1.5)
        rows(k, L, W, s, (0,), 5.3, w=1.2, h=1.3)
    with k.side(L, W, "f"):
        k.door(0, z0, 1.1, 2.2, "white", "white", steps=False)
        porch(k, 0, z0, 2.2, 1.5, wall, roof, h=2.45)
    k.chimney(-2.8, -0.6, zr - 1.5, zr + 1.1)


def ochre_house(k):
    """Tall narrow ochre merchant's house, gable to the street."""
    k.ao = (0, 1.5, 0.75)
    with k.at(rot=90):
        L, W, z0, z1 = 10.0, 6.4, 0.6, 6.6
        wall, roof = "Clad_Ochre", "Roof_Red"
        k.plinth(L, W, z0, FOOT)
        zr = k.gable(L, W, z0, z1, 3.8, wall, roof, over=0.45, gover=0.5)
        k.corners(L, W, z0, z1)
        k.band(L, W, 3.6)
        k.band(L, W, z1 - 0.1)
        with k.side(L, W, "r"):
            k.door(-1.3, z0, 1.1, 2.3, "blue", foot=FOOT, hood=roof)
            k.window(1.3, 1.5, 1.3, 1.6, cols=3)
            for x in (-1.4, 1.4):
                k.window(x, 4.4, 1.1, 1.5, box=True)
            k.window(0, 7.2, 1.0, 1.3)
            # Hoist beam.
            k.beam((0, -0.2, 9.3), (0, 1.1, 9.3), 0.16, 0.18, "Wood_Tar")
            k.tube([(0, 1.0, 9.3), (0, 1.0, 8.7)], 0.03, "rope", sides=4)
        rows(k, L, W, "l", (-1.4, 1.4), 1.5, h=1.5)
        rows(k, L, W, "l", (-1.4, 1.4), 4.4, h=1.5)
        rows(k, L, W, "l", (0,), 7.2, h=1.2)
        for s in "fb":
            rows(k, L, W, s, (-3, 0, 3), 1.5, h=1.5)
            rows(k, L, W, s, (-3, 0, 3), 4.4, h=1.5)
        k.chimney(-1.5, 0.4, zr - 1.5, zr + 1.2)


def cottage(k, wall="Clad_Blue", roof="Roof_Slate", door="ochre"):
    k.ao = (0, 1.2, 0.75)
    L, W, z0, z1 = 7.6, 5.6, 0.6, 3.5
    k.plinth(L, W, z0, FOOT)
    zr = k.gable(L, W, z0, z1, 2.9, wall, roof)
    k.corners(L, W, z0, z1)
    with k.side(L, W, "f"):
        k.door(-1.4, z0, 1.0, 2.1, door, foot=FOOT, hood=roof)
        k.window(1.5, 1.4, 1.3, 1.3, cols=3, box=True)
    rows(k, L, W, "b", (-1.8, 1.8), 1.4, w=1.1, h=1.3)
    for s in "lr":
        rows(k, L, W, s, (0,), 1.4, w=1.2, h=1.3)
        rows(k, L, W, s, (0,), 3.9, w=0.8, h=0.9, rows=2)
    # Dormer.
    with k.at(1.4, 1.2, 0, 90):
        k.gable(1.8, 1.8, 3.6, 5.3, 0.8, wall, roof, over=0.2, gover=0.2, thick=0.12, rafters=False)
        with k.side(1.8, 1.8, "r"):
            k.window(0, 4.45, 0.9, 0.75, rows=1)
    k.chimney(-1.6, -0.3, zr - 1, zr + 0.9, 0.6)


def sage_cottage(k):
    cottage(k, "Clad_Sage", "Roof_Red", "white")


def barn(k):
    """Red låve on a stone byre with a hay ramp."""
    k.ao = (0, 2.0, 0.75)
    L, W, z0, z1 = 18.0, 9.0, 2.6, 6.6
    wall, roof = "Clad_Falu", "Roof_Dark"
    k.plinth(L, W, z0, -2.0, out=0.12)
    zr = k.gable(L, W, z0, z1, 4.4, wall, roof, over=0.7, gover=0.6, thick=0.22)
    k.corners(L, W, z0, z1, t=0.2)
    k.band(L, W, z0, 0.18, out=0.16)

    def bigdoor(x, z, w, h):
        k.box(x - w / 2, x + w / 2, -0.05, 0.08, z, z + h, "Clad_Falu", shade=0.8)
        for a, b in ((x - w / 2, x), (x, x + w / 2)):
            for (p, q) in (((a, z), (b, z)), ((a, z + h), (b, z + h)), ((a, z), (a, z + h)), ((b, z), (b, z + h)), ((a, z), (b, z + h)), ((a, z + h), (b, z))):
                k.beam((p[0], 0.11, p[1]), (q[0], 0.11, q[1]), 0.06, 0.14, "white")

    with k.side(L, W, "f"):
        bigdoor(-3.5, z0 + 0.2, 3.2, 3.2)
        for x in (1.5, 4.5, 7.2):
            k.window(x, 4.0, 1.0, 1.2, rows=2)
        with k.at(0, 0.12, 0):
            for x in (1.5, 4.5, 7.2):
                k.window(x, 1.0, 0.9, 0.7, rows=1)
            k.door(-0.6, 0.1, 1.2, 2.0, "white", foot=-2.0)
        # Hay ramp on stone piers.
        k.extrude_x([(0, z0 + 0.2), (9, -0.2), (9, -0.5), (0, z0 - 0.1)], -5.0, -2.0, "Wood_Deck")
        for y in (3.0, 6.0):
            top = z0 - 0.1 - (z0 + 0.4) * y / 9
            k.box(-4.9, -2.1, y - 0.4, y + 0.4, -2.0, top + 0.1, "Stone_Dry")
        k.extrude_x([(6.4, -2.0), (9.5, -2.0), (9.5, -0.4), (6.4, 0.45)], -5.1, -1.9, "Stone_Dry")
        for x in (-5.0, -2.0):
            k.beam((x, 0, z0 + 1.1), (x, 8.5, z0 + 1.1 - 2.65), 0.1, 0.1, "white")
            for y in (0.3, 3, 5.7, 8.4):
                zb = z0 + 0.2 - (z0 + 0.4) * y / 9
                k.cbox((x, y, zb + 0.45), (0.12, 0.12, 1.0), "white")
    rows(k, L, W, "b", (-6, -2, 2, 6), 4.0, h=1.2, rows=2)
    for s in "lr":
        rows(k, L, W, s, (-2, 2), 4.0, h=1.3, rows=2)
        rows(k, L, W, s, (0,), 7.4, w=1.4, h=1.4, rows=2)
    # Bell cupola.
    k.cbox((0, 0, zr + 0.6), (1.6, 1.6, 1.8), "Clad_White")
    for a in range(4):
        with k.at(rot=a * 90):
            k.box(-0.5, 0.5, 0.78, 0.83, zr + 0.6, zr + 1.3, "dark")
    k.lathe([(1.5, zr + 1.5), (0.05, zr + 3.0)], roof, sides=4, phase=math.pi / 4, smooth=False)
    k.tube([(0, 0, zr + 2.9), (0, 0, zr + 4.0)], 0.04, "iron", sides=4)
    k.extrude([(0, zr + 3.5), (0.7, zr + 3.65), (0, zr + 3.85)], -0.02, 0.02, "iron")


def stabbur(k):
    """Storehouse raised on mushroom posts, with a jettied upper floor."""
    for x in (-1.6, 0, 1.6):
        for y in (-1.5, 1.5):
            k.lathe([(0.3, -1.4), (0.28, 0.2), (0.2, 0.3), (0.16, 0.8), (0.42, 0.85), (0.42, 0.98), (0.2, 1.05)], "Wood_Tar", sides=8, c=(x, y))
    k.box(-2.1, 2.1, -2.0, 2.0, 1.05, 1.3, "Wood_Tar")
    k.logs(3.8, 3.6, 1.3, 3.4, r=0.14)
    k.box(-2.5, 2.5, -2.5, 2.5, 3.4, 5.2, "Clad_Brown")
    for s in (-1, 1):
        for i in range(6):
            t = -2.3 + i * 0.92
            k.cbox((t, s * 2.2, 3.3), (0.18, 0.7, 0.2), "Wood_Tar")
    k.band(5, 5, 3.4, 0.16, "Wood_Tar")
    with k.at(rot=90):
        k.extrude_x([(-2.5, 5.19), (2.5, 5.19), (0, 7.0)], -2.5, 2.5, "Clad_Brown")
        k.roof(5.0, 5.0, 5.2, 1.8, "Roof_Turf", over=0.5, gover=0.5, thick=0.35, trim="Wood_Tar", cross=True)
    with k.at(0, 1.92, 0):
        k.door(0, 1.3, 1.0, 1.8, "Wood_Tar", "Wood_Tar", steps=False)
    with k.at(0, 2.5, 0):
        for x in (-1.3, 0, 1.3):
            k.window(x, 4.0, 0.5, 0.6, "Wood_Tar", cols=1, rows=2)
    # Freestanding stair, gapped to keep mice out.
    with k.at(0, 2.3, 0):
        k.stairs(0, 1.2, 1.4, -1.4, land=0.5)


def cabin(k):
    """Turf-roofed log hytte with a veranda."""
    k.ao = (0, 1.2, 0.8)
    L, W, z0, z1 = 8.0, 5.6, 0.6, 3.2
    k.plinth(L, W, z0, FOOT, out=0.2)
    k.logs(L, W, z0, z1, r=0.17)
    k.extrude_x([(-W / 2, z1 - 0.05), (W / 2, z1 - 0.05), (0, z1 + 2.0)], -L / 2, L / 2, "Clad_Brown")
    top = k.roof(L, W, z1, 2.0, "Roof_Turf", over=0.6, gover=0.7, thick=0.4, trim="Wood_Tar", cross=True)
    with k.at(0, 0.14, 0):
        with k.side(L, W, "f"):
            k.door(1.6, z0, 1.0, 2.0, "red", "white", steps=False)
            k.window(-1.6, 1.4, 1.8, 1.2, cols=3, rows=2)
    with k.at(0, -0.14, 0):
        rows(k, L, W, "b", (-2, 2), 1.4, w=1.2, h=1.1, rows=2)
    for s, d in (("r", 0.14), ("l", -0.14)):
        with k.at(d, 0, 0):
            rows(k, L, W, s, (0,), 1.4, w=1.3, h=1.1, rows=2)
        rows(k, L, W, s, (0,), 3.5, w=0.8, h=0.7, rows=1)
    # Veranda deck.
    k.box(-L / 2, L / 2, W / 2, W / 2 + 2.0, z0 - 0.2, z0 - 0.03, "Wood_Deck")
    for x in (-3.9, -1.3, 0.6, 2.6, 3.9):
        k.cbox((x, W / 2 + 1.9, (FOOT + z0 + 0.9) / 2), (0.16, 0.16, z0 + 0.9 - FOOT), "Wood_Tar")
    for a, b in ((-3.9, 0.6), (2.6, 3.9)):
        for h in (0.45, 0.85):
            k.box(a, b, W / 2 + 1.86, W / 2 + 1.94, z0 + h, z0 + h + 0.1, "Wood_Log")
    with k.at(0, W / 2 + 1.5, 0):
        k.stairs(1.6, z0, 1.8, FOOT, land=0.5)
    k.chimney(-1.8, -0.5, z1, top + 1.0, 0.9, "Stone_Dry")


def seter(k):
    """Small summer-farm hut."""
    k.ao = (0, 1.0, 0.8)
    L, W, z0, z1 = 5.0, 4.2, 0.4, 2.6
    k.plinth(L, W, z0, FOOT, out=0.2)
    with k.at(rot=90):
        k.logs(L, W, z0, z1, r=0.16, mat="Wood_Tar")
        k.extrude_x([(-W / 2, z1 - 0.05), (W / 2, z1 - 0.05), (0, z1 + 1.6)], -L / 2, L / 2, "Clad_Grey")
        top = k.roof(L, W, z1, 1.6, "Roof_Turf", over=0.5, gover=0.6, thick=0.38, trim="Wood_Tar", cross=True)
        with k.at(0.14, 0, 0), k.side(L, W, "r"):
            k.door(0.5, z0, 0.95, 1.85, "red", "white", foot=FOOT)
            k.window(-1.0, 1.2, 0.7, 0.8, rows=2)
        with k.at(0, 0.14, 0):
            rows(k, L, W, "f", (0,), 1.2, w=0.9, h=0.8, rows=2)
        k.chimney(-1.2, 0.5, z1, top + 0.8, 0.7, "Stone_Dry")


def hay_barn(k):
    """Weathered grey utløe."""
    L, W, z0, z1 = 4.6, 4.0, 0.3, 2.8
    for x in (-2.1, 2.1):
        for y in (-1.8, 1.8):
            k.cbox((x, y, -0.6), (0.6, 0.6, 1.9), "Stone_Dry", bevel=0.05)
    k.gable(L, W, z0, z1, 1.7, "Clad_Grey", "Roof_Shingle", over=0.4, gover=0.4, trim="Wood_Tar")
    k.corners(L, W, z0, z1, "Wood_Tar")
    with k.side(L, W, "f"):
        k.box(-0.8, 0.8, -0.05, 0.04, 0.5, 2.4, "dark")
        k.box(-0.75, 0.75, 0.0, 0.1, 0.5, 1.5, "Hay")
        for x in (-0.85, 0.85):
            k.box(x - 0.07, x + 0.07, -0.05, 0.14, 0.4, 2.5, "Wood_Tar")
        k.box(-0.95, 0.95, -0.05, 0.14, 2.4, 2.55, "Wood_Tar")
        k.extrude_x([(0, 0.5), (1.6, -0.1), (1.6, -0.25), (0, 0.35)], -0.7, 0.7, "Wood_Deck")


def stave_church(k):
    """Tiered stave church with dragon heads."""
    k.ao = (0, 2.0, 0.75)
    T, R = "Clad_Tar", "Roof_Shingle"

    def skirt(L, W, z, inset, rise, mat=R):
        hl, hw = L / 2, W / 2
        ring = lambda a, b, zz: [(-a, -b, zz), (a, -b, zz), (a, b, zz), (-a, b, zz)]  # noqa: E731
        k.loft([ring(hl, hw, z - 0.2), ring(hl + 0.1, hw + 0.1, z), ring(hl - inset, hw - inset, z + rise)], mat, smooth=False)

    def dragon(x, z, s, size=1.0):
        pts = [(x, 0, z - 0.3), (x + s * 0.5 * size, 0, z + 0.5 * size), (x + s * 0.7 * size, 0, z + 1.3 * size), (x + s * 1.2 * size, 0, z + 1.6 * size), (x + s * 1.8 * size, 0, z + 1.4 * size)]
        k.tube(pts, [0.2 * size, 0.18 * size, 0.15 * size, 0.17 * size, 0.05 * size], "Wood_Tar", sides=6)
        k.tube([pts[3], (x + s * 1.6 * size, 0, z + 1.05 * size)], [0.08 * size, 0.03], "Wood_Tar", sides=4)
        k.tube([pts[2], (x + s * 0.3 * size, 0, z + 1.8 * size)], [0.1 * size, 0.02], "Wood_Tar", sides=4)

    def tier(L, W, z0, z1, rise, dragons=True):
        zr = k.gable(L, W, z0, z1, rise, T, R, over=0.6, gover=0.6, thick=0.22, trim="Wood_Tar", rafters=False, cross=True)
        k.box(-L / 2 - 0.6, L / 2 + 0.6, -0.08, 0.08, zr + 0.15, zr + 0.5, "Wood_Tar")
        if dragons:
            for s in (-1, 1):
                dragon(s * (L / 2 + 0.5), zr + 0.2, s)
        for sx in (-1, 1):
            for sy in (-1, 1):
                k.tube([(sx * L / 2, sy * W / 2, z0), (sx * L / 2, sy * W / 2, z1)], 0.22, "Wood_Tar", sides=8)
        return zr

    with k.at(rot=90):
        k.plinth(15, 11, 0.6, -2.0, out=0.3)
        # Ambulatory gallery.
        k.box(-7, 7, -5, 5, 0.6, 1.7, T)
        k.box(-6.2, 6.2, -4.2, 4.2, 0.6, 4.0, T, shade=0.7)
        for i in range(15):
            x = -7 + i
            for s in (-1, 1):
                k.cbox((x, s * 5, 2.2), (0.18, 0.18, 1.2), "Wood_Tar")
        for i in range(1, 10):
            y = -5 + i
            for s in (-1, 1):
                k.cbox((s * 7, y, 2.2), (0.18, 0.18, 1.2), "Wood_Tar")
        skirt(15.4, 11.4, 2.8, 2.2, 1.8)
        k.box(-5.4, 5.4, -3.6, 3.6, 3.5, 6.2, T)
        skirt(12.4, 8.8, 6.0, 2.0, 2.2)
        zr = tier(8.0, 4.6, 7.0, 9.6, 4.0)
        for s in "fb":
            with k.side(8.0, 4.6, s):
                for x in (-2.7, -0.9, 0.9, 2.7):
                    k.window(x, 8.6, 0.4, 0.6, "Wood_Tar", cols=1, rows=1, lit=True)
        # Cross gables.
        with k.at(rot=90):
            tier(6.4, 3.4, 8.6, 9.4, 3.2)
        # Central spire.
        k.cbox((0, 0, zr + 0.2), (2.6, 2.6, 3.0), T)
        skirt(4.2, 4.2, zr + 1.4, 1.2, 1.3)
        k.cbox((0, 0, zr + 3.2), (1.8, 1.8, 1.8), T)
        skirt(3.0, 3.0, zr + 4.0, 0.9, 1.0)
        k.lathe([(0.8, zr + 4.6), (0.75, zr + 5.6), (0.95, zr + 5.7), (0.05, zr + 11.5)], R, sides=8, smooth=False)
        k.tube([(0, 0, zr + 11), (0, 0, zr + 12.8)], 0.06, "gold", sides=4)
        k.tube([(-0.4, 0, zr + 12.3), (0.4, 0, zr + 12.3)], 0.06, "gold", sides=4)
        # Apse with its own turret.
        k.lathe([(2.4, 0.6), (2.4, 5.0)], T, sides=12, c=(-7.2, 0))
        k.lathe([(2.7, -2.0), (2.7, 0.6)], "Stone_Dry", sides=12, c=(-7.2, 0))
        k.lathe([(3.0, 4.9), (1.2, 7.0), (1.1, 8.6), (1.4, 8.7), (0.05, 12.5)], R, sides=12, c=(-7.2, 0), crease=50)
        # Entrance porch.
        with k.at(7.6, 0, 0):
            zr2 = tier(2.4, 3.4, 0.6, 3.4, 2.6, dragons=False)
            dragon(1.7, zr2 + 0.2, 1, 0.8)
            with k.side(2.4, 3.4, "r"):
                k.door(0, 0.6, 1.5, 2.4, "Wood_Log", "Wood_Log", foot=-2.0, double=True)


def hotel(k):
    """Grand white fjord hotel in the Swiss-chalet style."""
    k.ao = (0, 1.5, 0.75)
    L, W, z0, z1 = 24.0, 10.0, 1.0, 10.0
    wall, roof, trim = "Clad_White", "Roof_Slate", "green"
    k.plinth(L, W, z0, -2.0)
    zr = k.gable(L, W, z0, z1, 4.6, wall, roof, over=0.9, gover=0.9, thick=0.25, trim=trim)
    k.corners(L, W, z0, z1, trim, 0.22)
    for z in (4.0, 7.0):
        k.band(L, W, z, 0.18, trim)
    xs = [-10, -7.5, -5, 5, 7.5, 10]
    for fl in range(3):
        z = 1.9 + fl * 3.0
        rows(k, L, W, "f", xs, z, w=1.2, h=1.7, trim=trim)
        rows(k, L, W, "b", xs + [-2.5, 0, 2.5], z, w=1.2, h=1.7, trim=trim)
        for s in "lr":
            rows(k, L, W, s, (-2.8, 0, 2.8), z, w=1.1, h=1.7, trim=trim)
    for s in "lr":
        rows(k, L, W, s, (-1, 1), 10.8, w=1.0, h=1.4, trim=trim)
    # Central projecting bay with tower.
    with k.at(0, 3.0, 0, 90):
        k.plinth(7.0, 7.0, z0, -2.0)
        k.gable(7.0, 7.0, z0, 12.0, 4.4, wall, roof, over=0.8, gover=0.8, thick=0.25, trim=trim)
        k.corners(7.0, 7.0, z0, 12.0, trim, 0.22)
        for z in (4.0, 7.0, 10.0):
            k.band(7.0, 7.0, z, 0.18, trim)
        with k.side(7.0, 7.0, "r"):
            k.door(0, z0, 2.0, 2.6, "green", trim, foot=-2.0, double=True, hood=roof)
            for x in (-2.3, 2.3):
                k.window(x, 1.9, 1.0, 1.7, trim)
            for z in (4.9, 7.9):
                for x in (-2.2, 0, 2.2):
                    k.window(x, z, 1.1, 1.7, trim)
            k.window(0, 10.6, 2.4, 1.3, trim, cols=4, rows=2)
            k.window(0, 12.6, 1.0, 1.4, trim)
        k.cbox((0.5, 0, 16.5), (3.0, 3.0, 4.0), wall)
        with k.at(0.5, 0, 0):
            for s in "fblr":
                rows(k, 3.0, 3.0, s, (0,), 16.9, w=1.2, h=1.2, trim=trim, rows=2)
            k.lathe([(2.7, 18.4), (2.7, 18.6), (1.2, 20.0), (0.05, 25.0)], "copper", sides=4, phase=math.pi / 4, smooth=False)
            k.tube([(0, 0, 24.5), (0, 0, 27)], 0.06, "gold", sides=4)
    # Verandas either side.
    for s in (-1, 1):
        a, b = sorted((s * 3.6, s * 11.8))
        k.box(a, b, 5, 7.4, -2.0, z0, "Stone_Dry")
        k.box(a, b, 5, 7.4, 3.9, 4.1, "white")
        k.extrude_x([(5, 7.3), (7.7, 6.8), (7.7, 6.95), (5, 7.45)], a, b, roof)
        for i in range(5):
            x = a + 0.1 + (b - a - 0.2) * i / 4
            k.cbox((x, 7.3, 4.0), (0.18, 0.18, 6.0), trim)
        for z in (z0, 4.1):
            k.box(a, b, 7.25, 7.35, z + 0.9, z + 1.0, trim)
            k.box(a, b, 7.27, 7.33, z + 0.15, z + 0.9, "Clad_White", shade=0.9)
    for x in (-8, 8):
        k.chimney(x, -1, zr - 2, zr + 1.4, 0.9)


def lodge(k):
    """Viewpoint café: dark timber under a deep mono-pitch roof with a glass front."""
    k.ao = (0, 1.5, 0.8)
    L, W, z0 = 14.0, 8.0, 0.6
    k.plinth(L, W, z0, -3.0, "Stone_Ashlar")
    # Wedge body rising toward the view (+Y).
    k.extrude_x([(-4, z0), (4, z0), (4, 6.2), (-4, 3.6)], -7, 7, "Clad_Tar")
    k.extrude_x([(-4.8, 3.34), (6.5, 7.01), (6.5, 7.4), (-4.8, 3.73)], -8, 8, "Roof_Dark")
    k.extrude_x([(-4.7, 3.3), (6.4, 6.9), (6.4, 7.0), (-4.7, 3.4)], -7.9, 7.9, "Wood_Plank")
    with k.side(L, W, "f"):
        k.box(-6.4, 6.4, -0.05, 0.04, z0 + 0.1, 5.7, "glass")
        for i in range(8):
            x = -6.4 + i * 1.6
            if i % 3 != 1:
                k.box(x + 0.1, x + 1.5, 0.0, 0.05, z0 + 0.2, 3.4, "glow", shade=(0.85, 0.8, 0.75))
            k.extrude([(x, 5.7), (x, 4.2), (x + 1.6, 5.7)], 0.0, 0.05, "glass_lit", shade=0.8)
        for i in range(9):
            k.cbox((-6.4 + i * 1.6, 0.08, 3.2), (0.14, 0.16, 5.2), "Wood_Log")
        k.box(-6.4, 6.4, 0, 0.16, 3.4, 3.55, "Wood_Log")
    for s in "lr":
        rows(k, L, W, s, (-1.5, 1.5), 1.6, w=1.6, h=1.6, trim="Wood_Log", cols=2, rows=1)
    with k.side(L, W, "b"):
        k.door(3, z0, 1.6, 2.2, "Wood_Log", "Wood_Log", foot=-2.0, double=True)
    # Cantilevered terrace.
    k.box(-8, 8, 4, 9, z0 - 0.3, z0, "Wood_Deck")
    for x in (-7.5, -2.5, 2.5, 7.5):
        k.beam((x, 4, -2.5), (x, 8.5, z0 - 0.3), 0.25, 0.3, "Wood_Tar")
        k.beam((x * 0.9, 6.0, z0), (x * 0.9, 5.2, 6.6), 0.22, 0.22, "Wood_Log")
    k.box(-8, 8, 8.9, 9.0, z0 + 1.0, z0 + 1.08, "Wood_Log")
    for h in (0.35, 0.68):
        k.box(-8, 8, 8.93, 8.97, z0 + h, z0 + h + 0.04, "iron")
    for x in (-8, 8):
        k.box(x - 0.05, x + 0.05, 4, 9, z0 + 1.0, z0 + 1.08, "Wood_Log")
        for h in (0.35, 0.68):
            k.box(x - 0.02, x + 0.02, 4, 9, z0 + h, z0 + h + 0.04, "iron")
        k.cbox((x, 6.5, z0 + 0.5), (0.08, 0.08, 1.0), "iron")
    for i in range(9):
        k.cbox((-8 + i * 2, 8.95, z0 + 0.5), (0.08, 0.08, 1.0), "iron")
    for x in (-5, -1.5, 2, 5.5):
        k.lathe([(0.05, z0), (0.05, z0 + 0.72), (0.5, z0 + 0.72), (0.5, z0 + 0.78)], "white", sides=10, c=(x, 7.2))
        for d in (-0.8, 0.8):
            k.cbox((x + d, 7.2, z0 + 0.22), (0.4, 0.4, 0.45), "red")
    k.chimney(-4, -2, 3, 7.0, 1.2, "Stone_Dry")


def mill(k):
    """Stream mill on stilts with an overshot wheel on +X."""
    L, W, z0, z1 = 5.0, 4.4, 1.2, 3.8
    k.plinth(L, W, z0, -2.0, out=0.15)
    k.logs(L, W, z0, z1, r=0.16)
    k.extrude_x([(-W / 2, z1 - 0.05), (W / 2, z1 - 0.05), (0, z1 + 1.9)], -L / 2, L / 2, "Clad_Brown")
    k.roof(L, W, z1, 1.9, "Roof_Turf", over=0.5, gover=0.6, thick=0.38, trim="Wood_Tar", cross=True)
    with k.at(0, 0.14, 0), k.side(L, W, "f"):
        k.door(-0.8, z0, 1.0, 2.0, "Wood_Tar", "white", foot=-0.4)
        k.window(1.2, 2.1, 0.8, 0.8, rows=2)
    c = V((3.4, 0, 1.6))
    R = 2.0
    for dx in (-0.4, 0.4):
        pts = [c + V((dx, R * math.cos(a), R * math.sin(a))) for a in (i * math.tau / 20 for i in range(21))]
        k.tube(pts, 0.1, "Wood_Tar", sides=5)
        for i in range(8):
            a = i * math.tau / 8
            k.beam(c + V((dx, 0, 0)), c + V((dx, R * math.cos(a), R * math.sin(a))), 0.08, 0.12, "Wood_Tar")
    for i in range(20):
        a = i * math.tau / 20
        d = V((0, math.cos(a), math.sin(a)))
        k.beam(c + d * (R - 0.45), c + d * (R + 0.1), 0.9, 0.06, "Wood_Log")
    k.tube([(2.4, 0, 1.6), (4.4, 0, 1.6)], 0.18, "Wood_Tar")
    k.box(4.2, 4.8, -0.5, 0.5, -2.0, 1.6, "Stone_Dry")
    # Flume feeding in from upstream (+Y).
    k.box(3.0, 3.8, -0.3, 9, 3.9, 4.05, "Wood_Log")
    for x in (3.0, 3.8):
        k.box(x - 0.05, x + 0.05, -0.3, 9, 3.9, 4.4, "Wood_Log")
    k.box(3.05, 3.75, -0.3, 9, 4.05, 4.25, "teal")
    for y in (4, 8.5):
        for x in (3.0, 3.8):
            k.cbox((x, y, 1.0), (0.18, 0.18, 6.0), "Wood_Tar")


def white_church(k):
    """White wooden parish church."""
    k.ao = (0, 1.5, 0.78)
    wall, roof, trim = "Clad_White", "Roof_Dark", "grey"
    with k.at(rot=90):
        L, W, z0, z1 = 16.0, 9.0, 0.8, 6.5
        k.plinth(L, W, z0, -2.0)
        k.gable(L, W, z0, z1, 5.0, wall, roof, over=0.6, gover=0.5, thick=0.22, trim=trim)
        k.corners(L, W, z0, z1, trim, 0.22)
        for s in "fb":
            with k.side(L, W, s):
                for x in (-5.4, -1.8, 1.8, 5.4):
                    k.window(x, 2.2, 1.3, 3.0, trim, cols=2, rows=5)
                    k.extrude([(x - 0.8, 5.3), (x + 0.8, 5.3), (x, 6.0)], -0.05, 0.14, trim)
        with k.at(-10, 0, 0):
            k.plinth(4.4, 6, z0, -2.0)
            k.gable(4.4, 6, z0, 5.2, 3.2, wall, roof, trim=trim, rafters=False)
            rows(k, 4.4, 6, "l", (0,), 2.2, w=1.2, h=2.2, trim=trim, rows=4)
        with k.at(9.6, 0, 0):
            k.plinth(4.4, 4.4, z0, -2.0)
            k.box(-2.2, 2.2, -2.2, 2.2, z0, 13.0, wall)
            k.corners(4.4, 4.4, z0, 13.0, trim, 0.22)
            for z in (6.5, 10.0, 12.9):
                k.band(4.4, 4.4, z, 0.25, trim, 0.12)
            for s in "fblr":
                with k.side(4.4, 4.4, s):
                    for x in (-0.7, 0.7):
                        k.box(x - 0.4, x + 0.4, -0.05, 0.05, 10.8, 12.4, "dark")
                        for i in range(5):
                            k.box(x - 0.4, x + 0.4, 0, 0.1, 10.9 + i * 0.3, 11.0 + i * 0.3, trim)
                    if s != "l":
                        k.window(0, 7.4, 1.0, 1.8, trim)
            with k.side(4.4, 4.4, "r"):
                k.door(0, z0, 1.8, 2.8, "green", trim, foot=-2.0, double=True)
                k.extrude([(-1.4, 3.8), (1.4, 3.8), (0, 4.9)], -0.05, 0.3, trim)
            k.lathe([(3.5, 13.1), (3.5, 13.3), (1.9, 15.0)], roof, sides=4, phase=math.pi / 4, smooth=False)
            k.lathe([(1.9, 14.8), (1.6, 16.5), (0.05, 25.0)], "copper", sides=8, phase=math.pi / 8, smooth=False)
            k.tube([(0, 0, 24.5), (0, 0, 27)], 0.07, "gold", sides=4)
            k.tube([(0, -0.6, 26.2), (0, 0.6, 26.2)], 0.07, "gold", sides=4)


MODELS = [
    ("pp_fjord_farmhouse", "building", "White two-storey Norwegian farmhouse with porch.", farmhouse),
    ("pp_fjord_house_red", "building", "Falu-red timber house with cross gable.", red_house),
    ("pp_fjord_house_ochre", "building", "Tall ochre merchant house, gable to the front.", ochre_house),
    ("pp_fjord_cottage_blue", "building", "Blue timber cottage with dormer.", cottage),
    ("pp_fjord_cottage_sage", "building", "Sage timber cottage with red roof.", sage_cottage),
    ("pp_fjord_barn", "building", "Red låve barn on a stone byre with hay ramp.", barn),
    ("pp_fjord_stabbur", "building", "Raised log storehouse with turf roof.", stabbur),
    ("pp_fjord_cabin", "building", "Turf-roofed log cabin with veranda.", cabin),
    ("pp_fjord_seter", "building", "Summer-farm log hut with turf roof.", seter),
    ("pp_fjord_hay_barn", "building", "Weathered grey field hay barn.", hay_barn),
    ("pp_fjord_stave_church", "building", "Tiered stave church with dragon heads.", stave_church),
    ("pp_fjord_church", "building", "White wooden parish church with copper spire.", white_church),
    ("pp_fjord_hotel", "building", "Grand white fjord hotel with tower and verandas.", hotel),
    ("pp_fjord_lodge", "building", "Viewpoint café with glass front and cantilevered terrace.", lodge),
    ("pp_fjord_mill", "building", "Log stream mill with overshot wheel on +X.", mill),
]

if __name__ == "__main__":
    run(MODELS, "pp_fjord_houses.py", "pp_fjord_houses")
