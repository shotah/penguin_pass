# SPDX-License-Identifier: CC0-1.0
"""Farm, harbour, and trail props for Fjord Shelf.

Ground is Z = 0 and the front faces +Y (glTF -Z). Long pieces run along X. Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fjord_props.py"
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_fjord_kit import V, run  # noqa: E402
from pp_fjord_nature import gem  # noqa: E402

TAU = math.tau


def post(k, x, y, top, r=0.06, mat="Wood_Silver", foot=-0.6):
    k.tube([(x, y, foot), (x, y, top)], [r * 1.1, r * 0.85], mat, sides=5)


def hesje(k):
    """Hay drying rack: poles strung with wire and draped with hay."""
    L = 10.0
    for i in range(6):
        post(k, -L / 2 + i * 2.0, 0, 2.3, 0.05)
    for s in (-1, 1):
        k.tube([(s * L / 2, 0, 2.0), (s * (L / 2 + 1.3), 0, -0.2)], 0.015, "rope", sides=3)
    for row in range(4):
        z = 0.55 + row * 0.42
        rings = []
        n = 16
        for i in range(n + 1):
            x = -L / 2 + 0.1 + (L - 0.2) * i / n
            sag = -0.08 * abs(math.sin((x + L / 2) / 2 * math.pi))
            w = 0.2 + 0.06 * k.r()
            h = 0.26 + 0.05 * k.r()
            if i in (0, n):
                w, h = 0.08, 0.12
            c = z + sag
            rings.append([(x, -w, c - h), (x, -w * 0.8, c + h * 0.6), (x, 0, c + h), (x, w * 0.8, c + h * 0.6), (x, w, c - h), (x, 0, c - h * 0.8)])
        k.loft(rings, "Hay", crease=180, shade=lambda p, nn, z=z: 0.72 + 0.28 * min(max((p.z - z) / 0.5 + 0.5, 0), 1))


def bale(k, c, rot=0.0, col="white"):
    with k.at(*c, rot=rot):
        prof = [(0.5, -0.62), (0.68, -0.55), (0.72, -0.3), (0.72, 0.3), (0.68, 0.55), (0.5, 0.62)]
        rings = [[(x, r * math.cos(i * TAU / 14), max(r * math.sin(i * TAU / 14), -0.64)) for i in range(14)] for r, x in prof]
        k.loft(rings, col, crease=60, shade=lambda p, n: 0.78 + 0.22 * min(max(p.z / 1.4 + 0.5, 0), 1))


def bales(k):
    bale(k, (0, 0, 0.6), 10)
    bale(k, (1.6, 0.5, 0.6), -15, "cream")
    bale(k, (0.8, 0.25, 1.85), 0)


def bale_single(k):
    bale(k, (0, 0, 0.6))


def flag(k):
    """Norwegian flag on a white pole."""
    H = 10.0
    k.lathe([(0.35, -0.6), (0.3, 0.2), (0.12, 0.3)], "stone", sides=8)
    k.tube([(0, 0, 0), (0, 0, H)], [0.09, 0.05], "white", sides=8)
    gem(k, (0, 0, H + 0.08), 0.1, "gold")
    u = 0.1
    xs = [0, 3, 6, 7, 8, 9, 10, 13, 16, 19, 22]
    zs = [0, 3, 6, 7, 8, 9, 10, 13, 16]

    def col(i, j):
        x, z = xs[i], zs[j]
        if 7 <= x < 9 or 7 <= z < 9:
            return "navy"
        if 6 <= x < 10 or 6 <= z < 10:
            return "white"
        return "red"

    def pt(i, j, side):
        x = xs[i] * u
        return (0.06 + x, 0.18 * math.sin(x * 2.6) * min(x, 1.0) + side * 0.008, H - 0.1 - (16 - zs[j]) * u - 0.06 * x)

    nx, nz = len(xs), len(zs)
    vs = [pt(i, j, s) for s in (-1, 1) for j in range(nz) for i in range(nx)]
    idx = lambda i, j, s: s * nx * nz + j * nx + i  # noqa: E731
    fs, fm = [], []
    for j in range(nz - 1):
        for i in range(nx - 1):
            fs.append((idx(i, j, 0), idx(i + 1, j, 0), idx(i + 1, j + 1, 0), idx(i, j + 1, 0)))
            fs.append((idx(i, j + 1, 1), idx(i + 1, j + 1, 1), idx(i + 1, j, 1), idx(i, j, 1)))
            fm += [col(i, j)] * 2
    edge = [(i, 0) for i in range(nx)] + [(nx - 1, j) for j in range(1, nz)] + [(i, nz - 1) for i in range(nx - 2, -1, -1)] + [(0, j) for j in range(nz - 2, 0, -1)]
    for a, b in zip(edge, edge[1:] + edge[:1]):
        fs.append((idx(*b, 0), idx(*a, 0), idx(*a, 1), idx(*b, 1)))
        fm.append("red")
    k.shell(vs, fs, "red", face_mats=fm, smooth=True, crease=80)


def cairn(k):
    """Varde: a tapered column of stacked flat stones."""
    z = -0.4
    r = 0.95
    k.lathe([(0.8, -0.4), (0.3, 1.9)], "Rock_Gneiss", sides=8, shade=0.65)
    i = 0
    while z < 2.0:
        n = max(1, round(r * 5))
        for j in range(n):
            a = (j + 0.5 * (i % 2)) * TAU / n
            d = r * 0.62 if n > 2 else 0.0
            s = max(r * (0.5 if n > 2 else 1.0), 0.2)
            with k.at(math.cos(a) * d, math.sin(a) * d, z + 0.1, rot=math.degrees(a)):
                k.blob((0, 0, 0), (s * 0.9, max(s, r * 3.3 / n) if n > 2 else s, 0.13), "Rock_Gneiss", sub=1, rough=0.15, shade=k.r(0.72, 1.0))
            if n <= 2:
                break
        z += 0.2
        r = max(0.95 - max(z, 0) * 0.3, 0.3)
        i += 1
    k.blob((0, 0, z + 0.15), (0.22, 0.22, 0.3), "Rock_Gneiss", sub=1, rough=0.15)


def fish_rack(k):
    """Hjell: A-frame rack hung with drying cod."""
    L = 8.0
    for i in range(4):
        x = -L / 2 + i * L / 3
        for s in (-1, 1):
            k.tube([(x, s * 1.6, -0.5), (x, -s * 0.2, 4.2)], 0.08, "Wood_Silver", sides=5)
    for row in range(5):
        z = 1.6 + row * 0.5
        y = 1.6 - (z + 0.5) / 4.7 * 1.8
        for s in (-1, 1):
            k.tube([(-L / 2 - 0.4, s * (y + 0.1), z), (L / 2 + 0.4, s * (y + 0.1), z)], 0.05, "Wood_Silver", sides=4)
            for i in range(13):
                x = -L / 2 + 0.3 + i * 0.6 + (row % 2) * 0.2
                gem(k, (x, s * (y + 0.18), z - 0.3), 0.09, "fish" if (i + row) % 3 else "wood_pale", 0.32, 3)


def bench(k):
    for i in range(3):
        k.box(-0.9, 0.9, -0.22 + i * 0.16, -0.09 + i * 0.16, 0.42, 0.47, "Wood_Plank")
    for i in range(2):
        k.box(-0.9, 0.9, -0.3, -0.25, 0.6 + i * 0.18, 0.73 + i * 0.18, "Wood_Plank")
    for x in (-0.75, 0.75):
        k.box(x - 0.04, x + 0.04, 0.15, 0.23, -0.4, 0.43, "iron")
        k.box(x - 0.04, x + 0.04, -0.36, -0.29, -0.4, 0.92, "iron")
        k.box(x - 0.04, x + 0.04, -0.32, 0.23, 0.36, 0.42, "iron")


def picnic(k):
    for i in range(4):
        k.box(-1.0, 1.0, -0.4 + i * 0.2, -0.22 + i * 0.2, 0.72, 0.77, "Wood_Plank")
    for s in (-1, 1):
        k.box(-1.0, 1.0, s * 0.55, s * 0.85, 0.42, 0.47, "Wood_Plank")
        k.box(s * 0.7 - 0.04, s * 0.7 + 0.04, -0.85, 0.85, 0.34, 0.42, "Wood_Tar")
        for t in (-1, 1):
            k.beam((s * 0.7, t * 0.75, -0.4), (s * 0.7, t * 0.25, 0.72), 0.08, 0.1, "Wood_Tar")


def lamp(k):
    k.lathe([(0.2, -0.5), (0.18, 0.3), (0.09, 0.6), (0.06, 3.6), (0.1, 3.7)], "dark", sides=8)
    k.lathe([(0.12, 3.7), (0.24, 4.2)], "glow", sides=6, smooth=False)
    k.lathe([(0.32, 4.2), (0.05, 4.45), (0.03, 4.6)], "dark", sides=6, smooth=False)


def crates(k):
    def crate(x, y, z, col):
        k.cbox((x, y, z + 0.16), (0.8, 0.5, 0.32), col, bevel=0.02)
        k.cbox((x, y, z + 0.27), (0.83, 0.53, 0.06), col, shade=0.8)

    for i, (x, y, n) in enumerate(((0, 0, 3), (0.9, 0.1, 2), (0.4, -0.65, 1))):
        for j in range(n):
            crate(x, y, j * 0.32, ("blue", "grey", "yellow")[(i + j) % 3])
    for x, y in ((-1.0, 0.1), (-0.8, -0.7)):
        k.lathe([(0.26, 0), (0.33, 0.45), (0.26, 0.9)], "Wood_Log", sides=10, c=(x, y))
        for z in (0.2, 0.7):
            k.lathe([(0.315, z), (0.315, z + 0.05)], "iron", sides=10, c=(x, y))
    k.blob((1.9, -0.5, 0.2), (0.6, 0.5, 0.35), "green", sub=2, rough=0.3, flat=-0.6)
    for i in range(4):
        gem(k, (1.6 + i * 0.2, -0.1 - (i % 2) * 0.3, 0.45), 0.1, "orange")


def lifebuoy(k):
    post(k, 0, 0, 1.9, 0.07, "Wood_Plank")
    k.box(-0.4, 0.4, 0.05, 0.1, 0.9, 1.9, "red")
    n = 12
    rings = []
    for i in range(n + 1):
        a = i * TAU / n
        c = V((math.cos(a) * 0.28, 0.17, 1.4 + math.sin(a) * 0.28))
        d = V((math.cos(a), 0, math.sin(a)))
        rings.append([c + (d * math.cos(b) + V((0, 1, 0)) * math.sin(b)) * 0.07 for b in (j * TAU / 6 for j in range(6))])
    k.loft(rings, "orange", ring_mats=lambda j, i: "white" if j % 3 == 0 else "orange")


def woodpile(k):
    k.box(-1.5, 1.5, -0.3, 0.3, -0.3, 1.4, "Wood_Log", shade=0.7)
    for row in range(7):
        for i in range(13):
            x = -1.38 + i * 0.23 + (row % 2) * 0.08 - 0.04
            z = 0.1 + row * 0.2
            r = k.r(0.09, 0.12)
            k.tube([(x, -0.33, z), (x, 0.33 + k.r(0, 0.04), z)], r, "wood_pale", sides=5, smooth=False, shade=k.r(0.75, 1.0))
    for x in (-1.6, 1.6):
        post(k, x, 0, 1.7, 0.06, "Wood_Tar")
    k.extrude_x([(-0.6, 1.6), (0.6, 1.8), (0.6, 1.88), (-0.6, 1.68)], -1.8, 1.8, "Roof_Dark")


def skigard(k):
    """Six metres of slanted roundpole fence."""
    L = 6.0
    for i in range(4):
        x = -L / 2 + i * 2
        for s in (-1, 1):
            post(k, x, s * 0.09, 1.5, 0.045, foot=-0.8)
    for i in range(20):
        x = -L / 2 + i * 0.4 - 2.0
        a, b = V((x, 0, 0.0)), V((x + 2.4, 0, 1.15 + k.r(-0.1, 0.1)))
        if a.x < -L / 2:
            a = a.lerp(b, (-L / 2 - a.x) / 2.4)
        if b.x > L / 2:
            b = a.lerp(b, (L / 2 - a.x) / (b.x - a.x))
        k.tube([a, b], 0.045, "Wood_Silver", sides=4, shade=k.r(0.8, 1.0))


def mailbox(k):
    for x in (-0.8, 0.8):
        post(k, x, 0, 1.1, 0.06, "Wood_Tar")
    k.box(-1.0, 1.0, -0.2, 0.2, 1.0, 1.06, "Wood_Plank")
    for i, c in enumerate(("red", "green", "blue", "ochre")):
        x = -0.72 + i * 0.48
        k.box(x - 0.18, x + 0.18, -0.15, 0.15, 1.06, 1.45, c, bevel=0.02)
        k.box(x - 0.1, x + 0.1, 0.15, 0.16, 1.25, 1.32, "white")


def bus_stop(k):
    k.box(-1.6, 1.6, -0.8, -0.7, -0.6, 2.3, "Clad_Falu")
    for s in (-1, 1):
        k.box(s * 1.6 - 0.05, s * 1.6 + 0.05, -0.8, 0.6, -0.6, 2.3, "Clad_Falu")
        k.box(s * 1.6 - 0.07, s * 1.6 + 0.07, 0.55, 0.68, -0.6, 2.5, "white")
    k.extrude_x([(-1.1, 2.2), (1.0, 2.5), (1.0, 2.62), (-1.1, 2.32)], -1.9, 1.9, "Roof_Slate")
    k.box(-1.4, 1.4, -0.7, -0.3, 0.42, 0.48, "Wood_Plank")
    k.box(-1.7, 1.7, -0.9, 0.8, -0.8, 0.08, "Stone_Dry")
    post(k, 2.4, 0.6, 2.6, 0.04, "grey")
    k.box(2.15, 2.65, 0.62, 0.66, 2.1, 2.6, "yellow")


def viewpoint(k):
    """Cantilevered timber lookout reaching out toward +Y."""
    k.box(-3, 3, -3, 6, -0.25, 0.0, "Wood_Deck")
    k.box(-3.1, 3.1, -3.2, 0.5, -3.0, -0.2, "Stone_Dry")
    for x in (-2.2, 0, 2.2):
        k.beam((x, 0.3, -2.6), (x, 4.5, -0.3), 0.3, 0.35, "Wood_Tar")
    edge = [(-3, -2), (-3, 6), (3, 6), (3, -2)]
    for (ax, ay), (bx, by) in zip(edge, edge[1:]):
        n = int(math.hypot(bx - ax, by - ay) / 2)
        for i in range(n + 1):
            t = i / n
            k.cbox((ax + (bx - ax) * t, ay + (by - ay) * t, 0.55), (0.1, 0.1, 1.1), "Wood_Tar")
        k.beam((ax, ay, 1.1), (bx, by, 1.1), 0.14, 0.08, "Wood_Plank")
        for z in (0.4, 0.75):
            k.beam((ax, ay, z), (bx, by, z), 0.03, 0.03, "iron")
    k.tube([(0, 5.2, 0), (0, 5.2, 1.2)], 0.05, "iron", sides=6)
    k.cbox((0, 5.2, 1.35), (0.3, 0.4, 0.25), "green", bevel=0.04)
    with k.at(-1.5, 0.5):
        bench(k)


def tent(k, col="orange"):
    rings = []
    for y, s in ((-1.4, 0.3), (-1.0, 0.85), (-0.3, 1.0), (0.5, 0.95), (1.2, 0.6), (1.5, 0.2)):
        rings.append([(math.cos(a) * 1.0 * s, y, math.sin(a) * 1.15 * s - 0.05) for a in (i * math.pi / 8 for i in range(9))])
    k.loft(rings, col, crease=70, ring_mats=lambda j, i: "dark" if j >= 4 and 2 <= i <= 5 else col)


def tent_green(k):
    tent(k, "green")


def tractor(k):
    k.box(-0.4, 0.4, -0.6, 1.6, 0.6, 1.3, "red", bevel=0.08)
    k.box(-0.3, 0.3, 1.58, 1.63, 0.7, 1.2, "dark")
    k.box(-0.6, 0.6, -1.3, -0.2, 0.9, 1.3, "red", bevel=0.05)
    k.box(-0.55, 0.55, -1.25, -0.25, 1.3, 2.3, "glass")
    for x in (-0.55, 0.55):
        for y in (-1.25, -0.25):
            k.cbox((x, y, 1.8), (0.07, 0.07, 1.0), "dark")
    k.box(-0.65, 0.65, -1.35, -0.15, 2.3, 2.42, "white", bevel=0.04)
    k.tube([(0.3, 1.0, 1.2), (0.3, 1.0, 2.2)], 0.04, "dark", sides=5)
    for s in (-1, 1):
        for y, r, w in ((-0.8, 0.75, 0.22), (1.2, 0.45, 0.15)):
            x = s * 0.85
            k.tube([(x - w, y, r), (x + w, y, r)], r, "black", sides=14, crease=50)
            k.tube([(x - w - 0.02, y, r), (x + w + 0.02, y, r)], r * 0.55, "cream", sides=10, crease=50)


def car(k, col="blue"):
    k.box(-0.9, 0.9, -2.2, 2.2, 0.3, 0.95, col, bevel=0.15)
    lo = [(-0.8, -1.9, 0.9), (0.8, -1.9, 0.9), (0.8, 1.0, 0.9), (-0.8, 1.0, 0.9)]
    hi = [(-0.68, -1.6, 1.45), (0.68, -1.6, 1.45), (0.68, 0.4, 1.45), (-0.68, 0.4, 1.45)]
    k.hexa(lo, hi, "glass")
    k.box(-0.7, 0.7, -1.62, 0.42, 1.43, 1.52, col, bevel=0.03)
    for s in (-1, 1):
        k.beam((s * 0.8, -0.5, 0.9), (s * 0.69, -0.5, 1.45), 0.06, 0.1, col)
        k.cbox((s * 0.6, 2.2, 0.75), (0.35, 0.05, 0.12), "glow")
        k.cbox((s * 0.65, -2.2, 0.8), (0.3, 0.05, 0.12), "red")
        for y in (-1.4, 1.4):
            k.tube([(s * 0.7, y, 0.34), (s * 0.94, y, 0.34)], 0.34, "black", sides=12, crease=50)
            k.tube([(s * 0.9, y, 0.34), (s * 0.96, y, 0.34)], 0.2, "grey", sides=8, crease=50)


def car_white(k):
    car(k, "white")


def car_red(k):
    car(k, "red")


def camper(k):
    k.box(-1.1, 1.1, -3.2, 1.8, 0.45, 2.9, "white", bevel=0.12)
    k.box(-1.0, 1.0, 1.6, 3.2, 0.4, 1.3, "white", bevel=0.12)
    k.hexa([(-0.98, 1.7, 1.25), (0.98, 1.7, 1.25), (0.98, 2.9, 1.25), (-0.98, 2.9, 1.25)],
           [(-0.9, 1.7, 2.1), (0.9, 1.7, 2.1), (0.9, 2.3, 2.1), (-0.9, 2.3, 2.1)], "glass")
    k.box(-1.05, 1.05, 1.7, 2.7, 2.15, 2.85, "white", bevel=0.1)
    k.box(-1.12, 1.12, -3.1, 1.7, 1.0, 1.2, "teal")
    for y in (-2.2, -0.6, 0.8):
        k.box(-1.13, 1.13, y - 0.45, y + 0.45, 1.5, 2.1, "glass")
    for s in (-1, 1):
        for y in (-2.0, 2.3):
            k.tube([(s * 0.85, y, 0.38), (s * 1.12, y, 0.38)], 0.38, "black", sides=12, crease=50)


def hedge(k):
    for i in range(7):
        k.blob((-3 + i, 0, 0.55), (0.8, 0.6, 0.75), "Foliage_Alder", sub=2, rough=0.2, flat=-0.9)


def planter(k):
    k.box(-0.8, 0.8, -0.4, 0.4, -0.4, 0.5, "Wood_Plank", bevel=0.03)
    for i in range(5):
        k.blob((-0.6 + i * 0.3, 0, 0.6), (0.25, 0.3, 0.22), "f:leaf", sub=1, rough=0.3)
    for i in range(12):
        gem(k, (k.r(-0.7, 0.7), k.r(-0.25, 0.25), 0.8), 0.08, "f:" + ("red", "pink", "white")[i % 3])


MODELS = [
    ("pp_fjord_hesje", "prop", "Hay drying rack.", hesje),
    ("pp_fjord_bales", "prop", "Stack of wrapped silage bales.", bales),
    ("pp_fjord_bale", "prop", "Wrapped silage bale.", bale_single),
    ("pp_fjord_flag", "prop", "Norwegian flag on a pole.", flag),
    ("pp_fjord_cairn", "prop", "Stone waymarking cairn.", cairn),
    ("pp_fjord_fish_rack", "prop", "Stockfish drying rack.", fish_rack),
    ("pp_fjord_bench", "village_prop", "Bench.", bench),
    ("pp_fjord_picnic", "village_prop", "Picnic table.", picnic),
    ("pp_fjord_lamp", "village_prop", "Street lamp.", lamp),
    ("pp_fjord_crates", "village_prop", "Fish crates, barrels, and net.", crates),
    ("pp_fjord_lifebuoy", "village_prop", "Lifebuoy post.", lifebuoy),
    ("pp_fjord_woodpile", "village_prop", "Stacked firewood.", woodpile),
    ("pp_fjord_skigard", "fence", "Roundpole fence, 6 m along X.", skigard),
    ("pp_fjord_mailbox", "village_prop", "Row of rural mailboxes.", mailbox),
    ("pp_fjord_bus_stop", "village_prop", "Timber bus shelter.", bus_stop),
    ("pp_fjord_viewpoint", "prop", "Cantilevered lookout deck reaching toward -Z.", viewpoint),
    ("pp_fjord_tent", "prop", "Orange tent.", tent),
    ("pp_fjord_tent_green", "prop", "Green tent.", tent_green),
    ("pp_fjord_tractor", "prop", "Farm tractor.", tractor),
    ("pp_fjord_car", "prop", "Parked estate car.", car),
    ("pp_fjord_car_white", "prop", "Parked white car.", car_white),
    ("pp_fjord_car_red", "prop", "Parked red car.", car_red),
    ("pp_fjord_camper", "prop", "Camper van.", camper),
    ("pp_fjord_hedge", "bush", "Garden hedge, 7 m along X.", hedge),
    ("pp_fjord_planter", "village_prop", "Flower planter.", planter),
]

if __name__ == "__main__":
    run(MODELS, "pp_fjord_props.py", "pp_fjord_props", cols=6)
