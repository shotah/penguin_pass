# SPDX-License-Identifier: CC0-1.0
"""Trees, undergrowth, wildflowers, and glacial boulders for Fjord Shelf.

Trees stand upright so scatter can spin them freely. Foliage is opaque and
carries bent normals so each crown lights as one soft volume. Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fjord_nature.py"
"""

import math
import os
import sys

import bmesh
from mathutils import noise

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_fjord_kit import UP, V, run  # noqa: E402

TAU = math.tau


def clamp(v, a=0.0, b=1.0):
    return min(max(v, a), b)


def radial(c, lift=0.45, keep=0.3):
    c = V(c)
    return lambda p, n: (p - c).normalized() * (1 - keep) + n * keep + UP * lift


def axial(lift=0.6, keep=0.3):
    return lambda p, n: V((p.x, p.y, 0)).normalized() * (1 - keep) + n * keep + UP * lift


def cone_uv(p, n):
    return (p.x * 0.8 + p.y * 0.6, p.z + p.y * 0.5 - p.x * 0.3)


def bough(k, o, a, L, w, mat, tone=1.0, droop=0.35):
    """One conifer bough: a folded, drooping spray with a toothed edge."""
    o = V(o)
    d = V((math.cos(a), math.sin(a), 0))
    s = V((-d.y, d.x, 0))
    rings = []
    for t, ww, th in ((0.0, 0.25, 0.5), (0.35, 1.0, 1.0), (0.55, 0.72, 0.85), (0.72, 0.85, 0.65), (1.0, 0.04, 0.1)):
        c = o + d * (L * t) + UP * (L * (0.12 * math.sin(t * 3.0) - droop * t * t))
        hw = w * ww
        sag = UP * (-hw * 0.45)
        rings.append([c - s * hw + sag, c + UP * (w * 0.45 * th), c + s * hw + sag, c - UP * (w * 0.3 * th)])
    k.loft(rings, mat, crease=180, uvf=cone_uv,
           shade=lambda p, n: tone * (0.6 + 0.42 * clamp((p - o).length / L)) * (0.85 if n.z < -0.3 else 1.0))


def spruce(k, H=16.0, R=3.3, tiers=11, start=1.8, arms=6):
    k.tube([(0, 0, -1.2), (0, 0, 0.4), (0, 0, H * 0.5), (0, 0, H * 0.95)], [R * 0.13, R * 0.1, R * 0.06, 0.04], "Bark_Spruce", sides=6, shade=0.8)
    k.bend = axial(0.6, 0.25)
    span = H - start
    # Dark core so the crown never shows daylight through its middle.
    k.lathe([(R * 0.3, start), (R * 0.45, start + span * 0.12), (R * 0.25, start + span * 0.55), (0.2, H - span * 0.08), (0.03, H)], "Foliage_Spruce", sides=6, shade=0.62, crease=180, uvf=cone_uv)
    for i in range(tiers):
        t = i / tiers
        z = start + 0.6 + (span - 1.2) * 0.92 * t
        L = R * (1 - t) ** 0.8 * (0.9 if i == 0 else 1.0) + 0.35
        n = arms if t < 0.55 else 5 if t < 0.8 else 4
        spin = k.r(0, TAU)
        for j in range(n):
            a = spin + (j + k.r(-0.25, 0.25)) * TAU / n
            bough(k, (0, 0, z + k.r(-0.25, 0.25)), a, L * k.r(0.85, 1.1), max(L * 0.46, 0.3), "Foliage_Spruce",
                  (0.88 + 0.14 * t) * k.r(0.94, 1.04), 0.42 - 0.3 * t)
    k.bend = None


def spruce_a(k):
    spruce(k)


def spruce_b(k):
    spruce(k, 19.0, 3.0, 12, 3.2, 5)


def spruce_young(k):
    spruce(k, 6.0, 1.8, 7, 0.3, 5)


def tufts(k, c, r, mat, crown, n=5, tone=1.0):
    """Small leaf masses breaking up the rim of a clump."""
    cc, cr = V(crown[0]), crown[1]
    c = V(c)
    k.bend = radial(cc, 0.4, 0.35)
    for i in range(n):
        a = k.r(0, TAU)
        e = k.r(-0.5, 1.0)
        d = V((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)))
        p = c + V((d.x * r[0], d.y * r[1], d.z * r[2])) * 0.85
        q = k.r(0.35, 0.5)
        k.blob(p, (r[0] * q, r[1] * q, r[2] * q), mat, sub=1, rough=0.3, freq=2.0,
               shade=lambda v, nn: tone * (0.64 + 0.38 * clamp(0.5 + (v - cc).z / cr * 0.5 + ((v - cc).length / cr - 0.6) * 0.5)))
    k.bend = None


def pad(k, c, r, mat, crown, sub=2, rough=0.3, flat=-0.5, tone=1.0, fringe=4):
    """Foliage clump shaded against the whole crown `(centre, radius)`."""
    cc, cr = V(crown[0]), crown[1]

    def shade(p, n):
        d = (p - cc) / cr
        return tone * (0.6 + 0.4 * clamp(0.45 + d.z * 0.5 + (d.length - 0.6) * 0.5))

    k.bend = radial(cc, 0.4, 0.35)
    k.blob(c, r, mat, sub=sub, rough=rough, freq=2.2, shade=shade, flat=flat)
    k.bend = None
    if fringe:
        tufts(k, c, r, mat, crown, fringe, tone)


def pine(k, H=15.0):
    """Scots pine: tall bare orange trunk, flat-topped clumped crown."""
    lean = V((0.5, 0.2, 0))
    pts = [V((0, 0, -1.2)), V((0, 0, 0.5)), V((0.1, 0, H * 0.35)), lean * 0.6 + UP * H * 0.6, lean + UP * H * 0.86]
    k.tube(pts, [0.42, 0.32, 0.26, 0.2, 0.08], "Bark_Scots", sides=7)
    crown = (lean + UP * H * 0.8, H * 0.24)
    for i in range(9):
        a = i * 2.4
        t = i / 8
        z = H * (0.6 + 0.26 * t)
        reach = H * (0.17 - 0.1 * t)
        d = V((math.cos(a), math.sin(a), 0))
        o = lean * (z / H) + UP * z
        e = o + d * reach + UP * (H * 0.08)
        k.tube([o, o + d * reach * 0.55 + UP * (H * 0.02), e], [0.13, 0.09, 0.04], "Bark_Scots", sides=4)
        s = H * k.r(0.11, 0.14)
        pad(k, e + UP * 0.3, (s * 1.2, s * 1.2, s * 0.7), "Foliage_Pine", crown, fringe=3)
    s = H * 0.15
    pad(k, lean + UP * H * 0.9, (s * 1.2, s * 1.2, s * 0.75), "Foliage_Pine", crown, fringe=3)


def broadleaf(k, H, W, bark, leaf, stems=1, clumps=11, hang=1.0, base=0.4, thick=0.2):
    """Returns the clumps as `(centre, radii)`."""
    crown = (V((0, 0, H * (base + 1) / 2 + 0.3)), max(W, H * (1 - base) / 2))
    cc = crown[0]
    tops = []
    for s in range(stems):
        a = s * TAU / stems + 0.4
        d = V((math.cos(a), math.sin(a), 0)) * (W * 0.35 if stems > 1 else 0.25)
        pts = [V((0, 0, -1.0)) + d * 0.1, d * 0.15 + UP * 0.3, d * 0.5 + UP * H * base, d + V((0.2, -0.1, 0)) + UP * H * (base + 0.2), d * 1.1 + UP * H * 0.82]
        k.tube(pts, [thick * 1.4, thick * 1.1, thick * 0.85, thick * 0.55, 0.04], bark, sides=6)
        tops.append(pts[2])
    made = []
    for i in range(clumps):
        t = (i + 0.5) / clumps
        a = i * 2.4 + k.r(-0.3, 0.3)
        prof = math.sin(math.pi * (0.15 + 0.8 * t)) ** 0.8
        reach = W * 0.68 * prof
        d = V((math.cos(a), math.sin(a), 0))
        z = H * base + (H * (1 - base)) * (0.18 + 0.68 * t)
        e = d * reach + UP * z
        o = tops[i % stems] + UP * (H * 0.18 * t)
        if i % 2 == 0:
            k.tube([o, (o + e) / 2 + UP * 0.3, e], [thick * 0.45, thick * 0.3, 0.03], bark, sides=4)
        s = W * k.r(0.36, 0.48)
        r = (s, s, s * hang)
        pad(k, e, r, leaf, crown, rough=0.32, flat=-0.8, tone=k.r(0.9, 1.08), fringe=4)
        made.append((e, r))
    s = W * 0.5
    pad(k, cc + UP * (H * (1 - base) * 0.1), (s, s, s * hang * 1.2), leaf, crown, rough=0.25, fringe=0)
    return made


def birch(k):
    broadleaf(k, 12.0, 3.0, "Bark_Birch", "Foliage_Birch", 1, 12, 1.4, 0.32, 0.17)


def birch_multi(k):
    broadleaf(k, 9.5, 3.3, "Bark_Birch", "Foliage_Birch", 3, 11, 1.2, 0.3, 0.13)


def alder(k):
    broadleaf(k, 10.0, 3.7, "Bark_Spruce", "Foliage_Alder", 2, 11, 0.95, 0.3, 0.2)


def rowan(k):
    for c, r in broadleaf(k, 6.5, 2.6, "Bark_Spruce", "Foliage_Rowan", 1, 8, 0.9, 0.32, 0.14):
        out = V((c.x, c.y, 0)).normalized()
        for j in range(2):
            d = (out + V((k.r(-0.7, 0.7), k.r(-0.7, 0.7), k.r(-0.2, 0.6)))).normalized()
            gem(k, c + V((d.x * r[0], d.y * r[1], d.z * r[2])) * 0.95, 0.13, "f:berry")


def gem(k, c, r, mat, h=None, sides=4):
    """Cheap bipyramid for blossoms and berries."""
    c = V(c)
    h = h or r
    ring = [c + V((math.cos(i * TAU / sides) * r, math.sin(i * TAU / sides) * r, 0)) for i in range(sides)]
    vs = ring + [c + UP * h, c - UP * h]
    fs = [(i, (i + 1) % sides, sides) for i in range(sides)] + [((i + 1) % sides, i, sides + 1) for i in range(sides)]
    k.shell(vs, fs, mat, shade=lambda p, n: 0.8 + 0.2 * clamp((p.z - c.z) / h + 0.5))


def juniper(k):
    crown = ((0, 0, 0.7), 1.3)
    for i in range(6):
        a = i * 2.4
        d = 0.0 if i == 0 else 0.7
        s = k.r(0.5, 0.75)
        pad(k, (math.cos(a) * d, math.sin(a) * d, 0.55 + (0.5 if i == 0 else 0)), (s, s, s * 1.15), "Foliage_Juniper", crown, flat=-0.6)
    k.tube([(0, 0, -0.6), (0, 0, 0.5)], 0.1, "Bark_Spruce", sides=4)


def willow(k):
    crown = ((0, 0, 1.0), 1.8)
    for i in range(7):
        a = i * 2.4
        d = 0.2 if i == 0 else 1.0
        s = k.r(0.7, 1.0)
        e = V((math.cos(a) * d, math.sin(a) * d, 1.0 + k.r(0, 0.7) + (0.5 if i == 0 else 0)))
        k.tube([(0, 0, -0.6), e], [0.07, 0.03], "Bark_Spruce", sides=4)
        pad(k, e, (s, s, s * 0.85), "Foliage_Alder", crown, flat=-0.6)


def blade(k, o, a, length, width, rise, mat, segs=3, tone=1.0, thick=0.012):
    """Arching leaf or grass blade with a thin closed section."""
    o = V(o)
    d = V((math.cos(a), math.sin(a), 0))
    s = V((-d.y, d.x, 0))
    rings = []
    for i in range(segs + 1):
        t = i / segs
        p = o + d * length * t + UP * (rise * (2.0 * t - 1.1 * t * t) / 0.9)
        w = max(width * math.sin(math.pi * (0.15 + 0.85 * t)), 0.004)
        rings.append([p - s * w, p + UP * thick, p + s * w, p - UP * thick] if thick > 0.015 else [p - s * w, p + UP * thick, p + s * w])
    k.loft(rings, mat, crease=180, uvf=cone_uv, shade=lambda p, n: tone * (0.62 + 0.38 * clamp((p - o).length / max(length, rise))))


def fern(k):
    k.bend = radial((0, 0, -0.3), 0.8, 0.15)
    for i in range(9):
        a = i * TAU / 9 + k.r(-0.2, 0.2)
        L = k.r(0.7, 1.0)
        rise = k.r(0.45, 0.7)
        d = V((math.cos(a), math.sin(a), 0))
        s = V((-d.y, d.x, 0))
        rings = []
        n = 7
        for j in range(n + 1):
            t = j / n
            p = V((0, 0, -0.05)) + d * L * t + UP * (rise * (2.0 * t - 1.1 * t * t) / 0.9)
            w = max(0.17 * math.sin(math.pi * (0.12 + 0.88 * t)) * (1.0 if j % 2 else 0.6), 0.005)
            rings.append([p - s * w - UP * w * 0.3, p + UP * 0.02, p + s * w - UP * w * 0.3])
        tone = k.r(0.85, 1.05)
        k.loft(rings, "Foliage_Fern", crease=180, uvf=cone_uv, shade=lambda p, nn, tone=tone: tone * (0.62 + 0.38 * clamp(p.length / 0.9)))
    k.bend = None


def tuft(k, n=9, spread=0.25, h=0.55, mat="Foliage_Grass"):
    k.bend = radial((0, 0, -1.0), 1.0, 0.1)
    for i in range(n):
        a = i * 2.4
        o = (math.cos(a) * spread * k.r(0.2, 1), math.sin(a) * spread * k.r(0.2, 1), -0.08)
        blade(k, o, a + k.r(-0.5, 0.5), k.r(0.15, 0.4), 0.05, h * k.r(0.6, 1.2), mat, 2, k.r(0.85, 1.05))
    k.bend = None


def grass(k):
    tuft(k, 16, 0.4, 0.6)


def spike(k, o, h, col, col2, lean):
    """Lupin or fireweed flower spike."""
    o = V(o)
    top = o + V((lean[0], lean[1], h))
    mid = o.lerp(top, 0.55)
    k.tube([o, mid + UP * 0.05], 0.015, "f:grass", sides=3, smooth=False)
    prof = [(0.0, 0.03), (0.2, 0.075), (0.45, 0.07), (0.7, 0.05), (1.0, 0.008)]
    rings = []
    for j, (t, r) in enumerate(prof):
        c = mid.lerp(top, t)
        rings.append([c + V((math.cos(i * TAU / 5 + j) * r, math.sin(i * TAU / 5 + j) * r, 0)) for i in range(5)])
    k.loft(rings, col, ring_mats=lambda j, i: col2 if (i + j) % 3 == 0 else col, shade=lambda p, n: 0.8 + 0.2 * clamp((p.z - mid.z) / (h * 0.45)))


def flowers(k, cols, n=7, h=1.0, spread=0.55):
    tuft(k, 8, spread * 0.8, h * 0.5)
    for i in range(n):
        a = i * 2.4
        d = spread * math.sqrt((i + 0.5) / n)
        o = (math.cos(a) * d, math.sin(a) * d, -0.1)
        c1, c2 = cols[i % len(cols)]
        spike(k, o, h * k.r(0.8, 1.25), "f:" + c1, "f:" + c2, (o[0] * 0.2, o[1] * 0.2))


def lupins(k):
    flowers(k, [("violet", "purple"), ("purple", "violet"), ("pink", "magenta"), ("violet", "sky")])


def fireweed(k):
    flowers(k, [("magenta", "pink"), ("pink", "magenta")], 6, 1.35, 0.45)


def meadow_flowers(k):
    tuft(k, 10, 0.5, 0.4)
    for i in range(14):
        a = i * 2.4
        d = 0.6 * math.sqrt((i + 0.5) / 14)
        o = V((math.cos(a) * d, math.sin(a) * d, -0.08))
        top = o + UP * k.r(0.4, 0.65)
        k.tube([o, top], 0.012, "f:grass", sides=3, smooth=False)
        gem(k, top, 0.07, "f:" + ("yellow", "white", "yellow", "purple")[i % 4], 0.03, 5)


def heather(k):
    k.bend = radial((0, 0, -0.6), 0.6, 0.3)
    for i in range(14):
        a = i * 2.4
        d = 0.75 * math.sqrt(i / 14)
        s = k.r(0.16, 0.26)
        c = V((math.cos(a) * d, math.sin(a) * d, 0.12 + 0.15 * (1 - d)))
        k.blob(c, (s, s, s * 1.1), "Foliage_Heather" if i % 3 else "Foliage_Juniper", sub=1, rough=0.35, freq=2.5)
    k.bend = None


def boulder(k, c, r, cuts=7, sub=3, moss=0.0, tone=1.0):
    """Glacially rounded block sliced by fracture planes."""
    t = bmesh.new()
    bmesh.ops.create_icosphere(t, subdivisions=sub, radius=1.0)
    t.verts.index_update()
    off = V((k.r(0, 40), k.r(0, 40), k.r(0, 40)))
    planes = []
    for _ in range(cuts):
        a = k.r(0, TAU)
        planes.append((V((math.cos(a), math.sin(a), k.r(-0.1, 1.1))).normalized(), k.r(0.62, 0.85)))
    c = V(c)
    vs = []
    for v in t.verts:
        d = v.co.normalized()
        p = d * (1 + 0.12 * noise.noise(d * 1.3 + off) + 0.04 * noise.noise(d * 4 + off))
        for n, dist in planes:
            e = p.dot(n) - dist
            if e > 0:
                p -= n * e * 0.93
        vs.append(c + V((p.x * r[0], p.y * r[1], p.z * r[2])))
    fs = [tuple(v.index for v in f.verts) for f in t.faces]
    t.free()
    def shade(p, n):
        v = tone * (0.68 + 0.32 * clamp((p.z + 0.2) / (c.z + r[2] * 0.8 + 0.2)))
        m = clamp(((p.z - c.z) / r[2] - 0.75 + moss + noise.noise(p * 1.1 + off) * 0.8) * 3) if moss else 0.0
        return (v * (1 - 0.22 * m), v * (1 - 0.1 * m), v * (1 - 0.45 * m))

    k.shell(vs, fs, "Rock_Gneiss", smooth=True, crease=38, shade=shade,
            uvf=lambda p, n: (p.x + p.z * 0.6, p.y - p.z * 0.8))


def boulder_a(k):
    boulder(k, (0, 0, 0.5), (1.9, 1.5, 1.5), moss=0.45)


def boulder_b(k):
    boulder(k, (0, 0, 0.3), (2.6, 1.7, 1.1), cuts=6, moss=0.3)


def boulder_group(k):
    boulder(k, (0, 0, 0.3), (1.2, 1.0, 0.95), sub=2, moss=0.4)
    boulder(k, (1.5, 0.5, 0.1), (0.8, 0.7, 0.6), sub=2)
    boulder(k, (-0.9, 1.1, 0.0), (0.6, 0.5, 0.45), sub=2, moss=0.5)
    boulder(k, (0.6, -1.3, -0.05), (0.45, 0.4, 0.35), sub=2)


def erratic(k):
    boulder(k, (0, 0, 1.6), (4.2, 3.3, 3.4), cuts=8, sub=4, moss=0.4)


def log(k):
    k.tube([(-3, 0, 0.18), (0, 0.1, 0.22), (3, 0, 0.15)], [0.32, 0.27, 0.2], "Wood_Silver", sides=8)
    k.tube([(0.5, 0.1, 0.3), (1.3, 0.6, 0.9)], [0.1, 0.04], "Wood_Silver", sides=5)
    k.blob((-1.2, 0.05, 0.42), (1.0, 0.25, 0.1), "Foliage_Moss", sub=2)


def stump(k):
    k.lathe([(0.6, -0.5), (0.42, 0.15), (0.36, 0.6), (0.3, 0.62)], "Bark_Spruce", sides=9, ring_mats=lambda j, i: "Bark_Spruce")
    k.lathe([(0.31, 0.6), (0.3, 0.64)], "wood_pale", sides=9)


MODELS = [
    ("pp_fjord_spruce", "tree_conifer", "Norway spruce with drooping whorls.", spruce_a),
    ("pp_fjord_spruce_tall", "tree_conifer", "Tall narrow Norway spruce.", spruce_b),
    ("pp_fjord_spruce_young", "tree_conifer", "Young Norway spruce.", spruce_young),
    ("pp_fjord_pine", "tree_conifer", "Scots pine with a flat clumped crown.", pine),
    ("pp_fjord_birch", "tree_broadleaf", "Downy birch.", birch),
    ("pp_fjord_birch_multi", "tree_broadleaf", "Multi-stem mountain birch.", birch_multi),
    ("pp_fjord_alder", "tree_broadleaf", "Grey alder.", alder),
    ("pp_fjord_rowan", "tree_broadleaf", "Rowan in berry.", rowan),
    ("pp_fjord_juniper", "bush", "Juniper scrub.", juniper),
    ("pp_fjord_willow", "bush", "Willow thicket.", willow),
    ("pp_fjord_fern", "bush", "Bracken fern.", fern),
    ("pp_fjord_grass", "grass", "Meadow grass tuft.", grass),
    ("pp_fjord_lupins", "flower", "Garden lupins gone wild.", lupins),
    ("pp_fjord_fireweed", "flower", "Rosebay willowherb.", fireweed),
    ("pp_fjord_meadow_flowers", "flower", "Buttercups and daisies.", meadow_flowers),
    ("pp_fjord_heather", "bush", "Heather cushions.", heather),
    ("pp_fjord_boulder", "rock", "Mossy glacial boulder.", boulder_a),
    ("pp_fjord_boulder_slab", "rock", "Low glacial slab.", boulder_b),
    ("pp_fjord_boulder_group", "rock", "Group of glacial stones.", boulder_group),
    ("pp_fjord_erratic", "rock", "Large glacial erratic.", erratic),
    ("pp_fjord_log", "bush", "Fallen weathered trunk.", log),
    ("pp_fjord_stump", "bush", "Cut stump.", stump),
]

if __name__ == "__main__":
    run(MODELS, "pp_fjord_nature.py", "pp_fjord_nature", cols=6)
