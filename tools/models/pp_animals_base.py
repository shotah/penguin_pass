# SPDX-License-Identifier: CC0-1.0
"""Shared sculpting, paint, rig, export, and previews for pasture animals (Blender 5.3).

Each `pp_animal_<kind>.py` subclasses `Animal` and lists its classes in
`ANIMALS`. `pp_animals.py` rebuilds them all. Guide: `docs/animals.md`.

An animal is one continuous body of smoothly blended distance fields, meshed
with OpenVDB, painted, and bound to one armature. The game bends the bones
itself from `pp_world::Herd`, so the files carry no clips.

- 1 unit = 1 metre. Built in Blender Z-up, facing `+Y` (glTF `-Z`), hooves at 0.
- One mesh, one skin, one matte material with `COLOR_0` over `animal_coat.png`.
- Every bone rests unrotated. Joint positions and the grazing pose go to
  `crates/pp-place/animal_rigs.json`, which `animal_rig.rs` reads.
- `-- --draft` renders review sheets to `target/shots/verify/animals/` and
  leaves the game's files alone.
"""

from __future__ import annotations

import inspect
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
from mathutils import Matrix, Vector

from pp_people_base import (
    axis_rot, bell, catmull, cone, ell, eval_field, flat, gradient, mesh_field, mix, norm, smax, smin,
    smoothstep, tube, unit, v3,  # noqa: F401  (re-exported for animal scripts)
)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
RIGS_PATH = os.path.join(ROOT, "crates", "pp-place", "animal_rigs.json")
DRAFT_DIR = os.path.join(ROOT, "target", "shots", "verify", "animals")
MANIFEST_PATH = os.path.join(ROOT, "godot", "assets", "manifests", "cast.json")

TEX_NAME = "animal_coat.png"
TEX_SIZE = 512
ROUGHNESS_MATTE = 0.96
TEX_MEAN_SRGB = 0.875  # Used to calibrate vertex colours against texture brightness

LEGS = ("FL", "FR", "BL", "BR")
BONES = (
    "Body", "Belly", "Neck", "Neck2", "Head", "Jaw", "EarL", "EarR", "Tail", "Tail2", "Tail3",
    *(f"{part}{leg}" for leg in LEGS for part in ("Leg", "Shin", "Hoof")),
)
PARENTS = {
    "Belly": "Body", "Neck": "Body", "Neck2": "Neck", "Head": "Neck2", "Jaw": "Head", "EarL": "Head",
    "EarR": "Head", "Tail": "Body", "Tail2": "Tail", "Tail3": "Tail2",
    **{f"Leg{leg}": "Body" for leg in LEGS},
    **{f"Shin{leg}": f"Leg{leg}" for leg in LEGS},
    **{f"Hoof{leg}": f"Shin{leg}" for leg in LEGS},
}
BI = {b: i for i, b in enumerate(BONES)}


# ---------------------------------------------------------------------------
# Colour, math, and deterministic noise helpers
# ---------------------------------------------------------------------------


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _fract(x: float) -> float:
    return x - math.floor(x)


def _hash2(x: int, y: int, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x = u * px
    y = v * py
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    a = _hash2(x0, y0, seed)
    b = _hash2(x1, y0, seed)
    c = _hash2(x0, y1, seed)
    d = _hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 17.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


# ---------------------------------------------------------------------------
# Shared 512x512 subtle neutral bright matte coat-grain texture
# ---------------------------------------------------------------------------


def generate_coat_texture() -> str:
    """Generate 512x512 seamless subtle neutral bright matte coat grain
    (`animal_coat.png`). Low-frequency painterly warmth/coolness variation
    strictly within sRGB luminance [0.82, 0.90] so linear COLOR_0 carries
    the exact Graphic Travel-Poster hues."""
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(TEX_NAME, TEX_SIZE, TEX_SIZE, alpha=False)
    buf = [0.0] * (TEX_SIZE * TEX_SIZE * 4)
    lum_min = 1.0
    lum_max = 0.0
    lum_sum = 0.0

    for y in range(TEX_SIZE):
        v = y / TEX_SIZE
        for x in range(TEX_SIZE):
            u = x / TEX_SIZE
            # Broad painterly tonal drift + gentle brushed directional coat grain
            broad = _fbm(u, v, 4, 4, 2, 3.7)
            brush = _fbm(u, v, 6, 16, 2, 21.1)
            tuft = _vnoise(u, v, 12, 12, 41.9)

            base = 0.872 + (broad - 0.5) * 0.036 + (brush - 0.5) * 0.022 + (tuft - 0.5) * 0.012
            warm = (broad - 0.5) * 0.010
            r = clamp01(base + warm)
            g = clamp01(base + warm * 0.35)
            b = clamp01(base - warm * 0.55)
            lum = srgb_lum((r, g, b))
            if lum < lum_min:
                lum_min = lum
            if lum > lum_max:
                lum_max = lum
            lum_sum += lum
            i = (y * TEX_SIZE + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)

    avg = lum_sum / (TEX_SIZE * TEX_SIZE)
    assert 0.80 <= lum_min and lum_max <= 0.91, (
        f"{TEX_NAME}: sRGB luma [{lum_min:.4f}, {lum_max:.4f}] out of expected bright-matte range"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, TEX_NAME)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} ({TEX_SIZE}x{TEX_SIZE}, luma min={lum_min:.3f} avg={avg:.3f} max={lum_max:.3f})")
    return path


def make_coat_material(image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="AnimalCoat")
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
    tex.image.reload()
    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = ROUGHNESS_MATTE
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# Sculpting helpers
# ---------------------------------------------------------------------------


def rgb(h: int) -> np.ndarray:
    return np.array(hex_srgb(h))


def mirror(P):
    return np.column_stack([np.abs(P[:, 0]), P[:, 1], P[:, 2]])


def wave(P, f: float, seed: float = 0.0):
    """Cheap smooth 3D noise in about [-1, 1]."""
    x, y, z = (P * f + seed * np.array([1.7, 3.1, 5.3])).T
    a = np.sin(x * 1.00 + 1.3 * np.sin(y * 0.83 + z * 0.61))
    b = np.sin(y * 1.17 + 1.2 * np.sin(z * 0.91 + x * 0.57))
    c = np.sin(z * 1.31 + 1.1 * np.sin(x * 0.77 + y * 0.69))
    return (a * b + b * c + c * a) / 1.8 + 0.25 * (a + b + c) / 3.0


def fbm(P, f: float, seed: float = 0.0):
    return wave(P, f, seed) * 0.65 + wave(P, f * 2.3, seed + 3.0) * 0.35


def patches(P, blobs, warp=0.16, seed=1.0):
    """Irregular merged coat patches from `(centre, radii)` blobs. Negative inside."""
    Q = P + warp * np.column_stack([fbm(P, 3.2, seed + i * 7) for i in range(3)])
    d = np.full(len(P), 1.0)
    for c, r in blobs:
        d = smin(d, ell(Q, c, r), 0.12)
    return d + 0.03 * wave(P, 7, seed + 20)


def _table(rows, n: int = 160):
    rows = np.asarray(rows, float)
    t = np.linspace(rows[0, 0], rows[-1, 0], n)
    # Monotone-ish cubic Hermite through unevenly spaced rows.
    x = rows[:, 0]
    out = np.empty((n, rows.shape[1] - 1))
    i = np.clip(np.searchsorted(x, t, side="right") - 1, 0, len(x) - 2)
    h = x[i + 1] - x[i]
    u = (t - x[i]) / h
    for c in range(1, rows.shape[1]):
        v = rows[:, c]
        m = np.gradient(v, x)
        a, b, ma, mb = v[i], v[i + 1], m[i] * h, m[i + 1] * h
        out[:, c - 1] = (2 * u**3 - 3 * u**2 + 1) * a + (u**3 - 2 * u**2 + u) * ma + (-2 * u**3 + 3 * u**2) * b + (u**3 - u**2) * mb
    return t, out


class Loft:
    """A body swept along a straight axis in the side plane.

    `rows` are `(t, front, back, half_width)`: distance along the axis, reach
    toward the dorsal side, reach toward the other side, and half width. The
    dorsal side is up for a forward axis and forward for a downward axis.
    """

    def __init__(self, a, b, rows, x: float = 0.0, power: float = 2.2, pear: float = 0.0):
        self.a = np.array(a, float)
        d = np.array(b, float) - self.a
        self.length = float(np.linalg.norm(d))
        self.u = d / self.length
        self.n = np.array([-self.u[1], self.u[0]])
        self.x, self.power, self.pear = x, power, pear
        self.t, self.tab = _table(rows)

    def frame(self, P):
        q = P[:, 1:] - self.a
        return q @ self.u, q @ self.n, P[:, 0] - self.x

    def at(self, t: float, s: float = 0.0, x: float = 0.0):
        yz = self.a + self.u * t + self.n * s
        return v3(self.x + x, yz[0], yz[1])

    def __call__(self, P):
        t, s, x = self.frame(P)
        f = np.clip((t - self.t[0]) / (self.t[-1] - self.t[0]), 0, 1) * (len(self.t) - 1)
        i = np.minimum(f.astype(int), len(self.t) - 2)
        w = (f - i)[:, None]
        front, back, half = (self.tab[i] * (1 - w) + self.tab[i + 1] * w).T
        h = np.maximum((front + back) * 0.5, 0.004)
        half = np.maximum(half, 0.004)
        q = (s - (front - back) * 0.5) / h
        half = half * (1.0 - self.pear * np.clip(q, -1, 1))
        p = self.power
        r = (np.abs(x / half) ** p + np.abs(q) ** p) ** (1 / p) + 1e-9
        k = np.hypot(x, q * h) / r
        k = np.where(r > 0.2, k, np.minimum(h, half))
        d = (r - 1.0) * np.minimum(k, 1.5 * np.minimum(h, half))
        over = np.maximum(np.maximum(self.t[0] - t, t - self.t[-1]), 0.0)
        return np.where(over > 0, np.hypot(np.maximum(d, 0), over), d)


def torso(rows, **kw):
    """Loft along the spine from `(y, top, bottom, half_width)` rows."""
    mid = float(np.mean([(r[1] + r[2]) / 2 for r in rows]))
    return Loft((0, mid), (1, mid), [(y, top - mid, mid - bot, w) for y, top, bot, w in rows], **kw)


def limb(x, rows, **kw):
    """Vertical loft from `(z, y, front, back, half_width)` rows, top first."""
    return Loft((0, 2.0), (0, 0), [(2.0 - z, y + f, b - y, w) for z, y, f, b, w in rows], x=x, **kw)


def project(fn, p):
    p = np.array([p], float)
    for _ in range(12):
        p = p - fn(p)[:, None] * gradient(fn, p, 0.002)
    return p[0], gradient(fn, p, 0.002)[0]


def union(fields, k):
    def fn(P):
        d = fields[0](P)
        for f in fields[1:]:
            d = smin(d, f(P), k)
        return d

    return fn


# ---------------------------------------------------------------------------
# Direct meshes for thin and small parts
# ---------------------------------------------------------------------------


def _orient(V, T, N):
    fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    if np.einsum("ij,ij->i", fn, N[T].mean(1)).sum() < 0:
        T = T[:, ::-1]
    return T


def _grid(rows, cols):
    T = []
    for i in range(rows - 1):
        for j in range(cols):
            a, b = i * cols + j, i * cols + (j + 1) % cols
            T += [(a, b, b + cols), (a, b + cols, a + cols)]
    return np.array(T)


def _normals(V, T, hint):
    T = _orient(V, T, hint)
    fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    N = np.zeros_like(V)
    for c in range(3):
        np.add.at(N, T[:, c], fn)
    return T, N / np.maximum(norm(N), 1e-12)[:, None]


def sweep(pts, ra, rb=None, side=(1, 0, 0), n: int = 10, sides: int = 8, cup: float = 0.0):
    """Closed tube along a curve. `ra` is the radius along `side`, `rb` across it.

    Returns V, T, N, and per-vertex `(along, facing)` where facing is +1 on the
    side that `cup` hollows.
    """
    ctrl = np.asarray(pts, float)
    path = catmull(ctrl, n)
    u = np.linspace(0, 1, n)
    cu = np.linspace(0, 1, len(ctrl))
    ra = np.interp(u, cu, ra)
    rb = ra if rb is None else np.interp(u, cu, rb)
    tan = np.gradient(path, axis=0)
    tan /= norm(tan)[:, None]
    V, hint, along, facing = [], [], [], []
    ang = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    for i in range(n):
        s = np.asarray(side, float)
        s = unit(s - tan[i] * (s @ tan[i]))
        o = np.cross(tan[i], s)
        for a in ang:
            ca, sa = math.cos(a), math.sin(a)
            off = s * ra[i] * ca + o * (rb[i] * sa + cup * ra[i] * (ca * ca - 0.4))
            V.append(path[i] + off)
            hint.append(s * ca + o * sa)
            along.append(u[i])
            facing.append(sa)
    V, hint = np.array(V), np.array(hint)
    T = _grid(n, sides)
    caps = []
    last = (n - 1) * sides
    for j in range(1, sides - 1):
        caps += [(0, j + 1, j), (last, last + j, last + j + 1)]
    T = np.vstack([T, caps])
    T, N = _normals(V, T, hint)
    return V, T, N, np.array(along), np.array(facing)


def blob(c, r, fwd=(0, 1, 0), up=(0, 0, 1), n: int = 10, m: int = 6):
    """Ellipsoid with radii `r` along (side, fwd, up)."""
    f = unit(np.asarray(fwd, float))
    s = unit(np.cross(f, up))
    o = np.cross(s, f)
    V = []
    for i in range(m + 1):
        th = math.pi * (0.02 + 0.96 * i / m)
        for j in range(n):
            ph = 2 * math.pi * j / n
            V.append(s * r[0] * math.sin(th) * math.cos(ph) + o * r[2] * math.sin(th) * math.sin(ph) + f * r[1] * math.cos(th))
    V = np.array(V)
    T, N = _normals(V, _grid(m + 1, n), V)
    return V + np.asarray(c), T, N


def split(V, T, N, tags, field):
    """Cut triangles along `field == 0`. Returns V, T, N, tags, and per-vertex inside flags."""
    f = field(V)
    f = np.where(np.abs(f) < 1e-5, 1e-5, f)
    outV, outN, outG, inside, outT = [], [], [], [], []
    index = {}

    def vert(key, p, nrm, g, flag):
        k = (key, g, flag)
        if k not in index:
            index[k] = len(outV)
            outV.append(p)
            outN.append(nrm)
            outG.append(g)
            inside.append(flag)
        return index[k]

    def cut(i, j, g, flag):
        a, b = min(i, j), max(i, j)
        w = min(max(f[a] / (f[a] - f[b]), 0.08), 0.92)
        nrm = N[a] * (1 - w) + N[b] * w
        return vert((a, b), V[a] * (1 - w) + V[b] * w, nrm / np.linalg.norm(nrm), g, flag)

    for tri, g in zip(T.tolist(), tags.tolist()):
        flags = [bool(f[i] < 0) for i in tri]
        if all(flags) or not any(flags):
            outT.append([vert(i, V[i], N[i], g, flags[0]) for i in tri])
            continue
        lone = next(k for k in range(3) if flags.count(flags[k]) == 1)
        a, b, c = tri[lone], tri[(lone + 1) % 3], tri[(lone + 2) % 3]
        fa = flags[lone]
        outT.append([vert(a, V[a], N[a], g, fa), cut(a, b, g, fa), cut(a, c, g, fa)])
        ab, ac = cut(a, b, g, not fa), cut(a, c, g, not fa)
        bb, cc = vert(b, V[b], N[b], g, not fa), vert(c, V[c], N[c], g, not fa)
        outT += [[ab, bb, cc], [ab, cc, ac]]
    return np.array(outV), np.array(outT), np.array(outN), np.array(outG), np.array(inside)


def painted(V, T, N, base, layers):
    """Apply crisp `(field, colour)` layers over a soft base coat."""
    tags = np.zeros(len(T), int)
    for i, (field, _) in enumerate(layers):
        V, T, N, g, inside = split(V, T, N, tags, field)
        tags = np.where(inside, i + 1, g)[T[:, 0]]
        last = np.where(inside, i + 1, g)
    C = base(V, N)
    for i, (_, colour) in enumerate(layers):
        sel = last == i + 1
        if sel.any():
            C[sel] = colour(V[sel], N[sel])
    return C, V, T, N


# ---------------------------------------------------------------------------
# One animal: skin, extras, weights, rig
# ---------------------------------------------------------------------------


def rigid(bone):
    def fn(V):
        W = np.zeros((len(V), len(BONES)))
        W[:, BI[bone]] = 1.0
        return W

    return fn


def along_chain(P, pts):
    """Arc length of the nearest point on a polyline, and the length at each joint."""
    pts = np.asarray(pts, float)
    seg = np.diff(pts, axis=0)
    ln = norm(seg)
    acc = np.concatenate([[0], np.cumsum(ln)])
    best, out = np.full(len(P), 1e9), np.zeros(len(P))
    for i in range(len(seg)):
        t = ((P - pts[i]) @ seg[i]) / ln[i] ** 2
        lo = -1e9 if i == 0 else 0.0
        hi = 1e9 if i == len(seg) - 1 else 1.0
        tc = np.clip(t, lo, hi)
        d = norm(P - pts[i] - tc[:, None] * seg[i])
        take = d < best
        best = np.where(take, d, best)
        out = np.where(take, acc[i] + tc * ln[i], out)
    return out, acc


def chain(W, mask, s, bones, cuts, soft):
    """Hand `mask` of the weight to a chain of bones split at arc lengths `cuts`."""
    W *= (1 - mask)[:, None]
    left = mask.copy()
    for b, c, k in zip(bones[:-1], cuts, soft):
        nxt = smoothstep(c - k, c + k, s)
        W[:, BI[b]] += left * (1 - nxt)
        left = left * nxt
    W[:, BI[bones[-1]]] += left


class Animal:
    """One four-legged animal. Subclass it and fill in the hooks below.

    Space is Blender metres: `+Y` forward, `+Z` up, `+X` right, hooves at 0.
    `M` arguments are `P` mirrored onto the right side.
    """

    asset_id = ""
    notes = ""
    voxel = 0.010
    tris = 7000
    bounds = ((-0.5, -1.1, -0.03), (0.5, 1.7, 1.7))
    ao_scale = 1.0
    ao_depth = 0.36
    k_neck, k_head, k_leg = 0.1, 0.05, 0.07
    # Grazing: how far the head tips down in total, how the body leans and sinks,
    # and how high the muzzle stays above the ground.
    graze_head = -0.6
    graze_dip = (-0.05, 0.03)
    graze_clear = 0.04
    neck_split = 0.7  # share of the neck bend taken at its base

    def __init__(self):
        self.parts = []
        self.joints = {}
        self.design()
        j = self.joints
        j["Neck2"] = (j["Neck"] + j["Head"]) / 2
        for leg in LEGS:
            src = self.front if leg[0] == "F" else self.back
            sx = -1.0 if leg[1] == "L" else 1.0
            for part, key in (("Leg", "hip"), ("Shin", "knee"), ("Hoof", "ankle")):
                x, y, z = src[key]
                j[part + leg] = v3(sx * x, y, z)
        j["EarL"] = j["EarR"] * v3(-1, 1, 1)

    # -- hooks --------------------------------------------------------------
    def design(self):
        """Set `joints`, `head_l`, `muzzle`, `belly`, `front`, and `back`."""
        raise NotImplementedError

    def torso(self, P, M):
        return self.body_l(P)

    def neck(self, P, M):
        return self.neck_l(P)

    def head(self, P, M):
        return self.head_l(P)

    def paint(self, V, T, N):
        """Return `(C, V, T, N)`, usually from `painted`."""
        raise NotImplementedError

    def extras(self):
        """Add eyes, ears, tail, hooves, and anything else worn or grown."""

    def jaw(self, V):
        """How much of each head vertex follows the jaw, 0 to 1."""
        t, s, _ = self.head_l.frame(V)
        L = self.head_l.length
        return smoothstep(0.35 * L, 0.62 * L, t) * smoothstep(-0.07 * L, -0.15 * L, s)

    # -- skin ---------------------------------------------------------------
    def skin(self, P):
        M = mirror(P)
        d = smin(self.torso(P, M), self.neck(P, M), self.k_neck)
        d = smin(d, self.head(P, M), self.k_head)
        d = smin(d, self.front["f"](M), self.k_leg)
        return smin(d, self.back["f"](M), self.k_leg)

    def density(self, P):
        j = self.joints
        head = smoothstep(-0.1, 0.1, (P - j["Head"]) @ unit(self.muzzle - j["Head"]))
        legs = smoothstep(j["ShinFL"][2] + 0.25 * self.ao_scale, j["ShinFL"][2], P[:, 2])
        return np.clip(0.45 + 0.55 * head + 0.2 * legs, 0.05, 1.0)

    def occlusion(self, V, N):
        total = np.zeros(len(V))
        for h, w in ((0.03, 0.3), (0.08, 0.35), (0.18, 0.35)):
            h *= self.ao_scale
            total += w * np.clip(eval_field(self.skin, V + N * h) / h, 0, 1)
        return total

    def weights(self, V):
        j, M, sc = self.joints, mirror(V), self.ao_scale
        W = rigid("Body")(V)
        dt = self.torso(V, M)

        # Breathing swells the flanks between the legs.
        c, r = self.belly
        W_b = 1 - smoothstep(0.45, 1.25, norm((V - c) / r))
        W[:, BI["Belly"]] = W_b
        W[:, BI["Body"]] -= W_b

        for end, leg in (("F", self.front), ("B", self.back)):
            dl = leg["f"](M)
            hip, knee, ankle = (v3(*leg[k]) for k in ("hip", "knee", "ankle"))
            own = smoothstep(-0.05 * sc, 0.05 * sc, dt - dl)
            free = smoothstep(0.0, 0.10 * sc, dt)
            top = smoothstep(hip[2] + 0.12 * sc, hip[2] - 0.22 * sc, V[:, 2])
            near = smoothstep(0.16 * sc, 0.04 * sc, dl)
            m = np.maximum(own * top, free * top) * near
            m = np.maximum(m, smoothstep(knee[2] + 0.12 * sc, knee[2] + 0.02 * sc, V[:, 2]) * near)
            s, acc = along_chain(M, [hip, knee, ankle, ankle + v3(0, 0.03 * sc, -0.2 * sc)])
            for side, sel in (("L", V[:, 0] < 0), ("R", V[:, 0] >= 0)):
                chain(W, m * sel, s, [f"Leg{end}{side}", f"Shin{end}{side}", f"Hoof{end}{side}"], acc[1:3], (0.06 * sc, 0.035 * sc))

        dn = np.minimum(self.neck(V, M), self.head(V, M))
        axis = unit(j["Head"] - j["Neck"])
        s = (V - j["Neck"]) @ axis
        L = np.linalg.norm(j["Head"] - j["Neck"])
        own = smoothstep(-0.10 * sc, 0.08 * sc, dt - dn)
        m = np.maximum(own, smoothstep(0.25 * L, 0.6 * L, s)) * smoothstep(-0.30 * L, 0.22 * L, s)
        hd = unit(self.muzzle - j["Head"])
        sh = (V - j["Head"]) @ unit(axis + hd)
        dh = self.head(V, M) - self.neck(V, M)
        head = np.maximum(smoothstep(-0.10 * sc, 0.08 * sc, sh), smoothstep(0.02 * sc, -0.06 * sc, dh) * smoothstep(-0.2 * sc, -0.05 * sc, sh))
        W *= (1 - m)[:, None]
        two = smoothstep(0.25 * L, 0.75 * L, s)
        W[:, BI["Neck"]] += m * (1 - head) * (1 - two)
        W[:, BI["Neck2"]] += m * (1 - head) * two
        jaw = self.jaw(V) * head
        W[:, BI["Head"]] += m * (head - jaw)
        W[:, BI["Jaw"]] += m * jaw
        return W

    def add(self, V, T, N, C, W, shade=1.0, floor=0.17):
        C = np.asarray(C, float)
        if C.ndim == 1:
            C = np.tile(C, (len(V), 1))
        if shade > 0:
            ao = 1 - self.occlusion(V, N)
            down = np.clip(-N[:, 2], 0, 1)
            C = C * (1 - shade * self.ao_depth * ao - 0.10 * shade * down)[:, None]
            C = C * (1 + np.outer(ao * shade, (-0.03, 0.0, 0.06)))
        lum = C @ np.array([0.2126, 0.7152, 0.0722])
        C = C * np.maximum(1.0, floor / np.maximum(lum, 1e-3))[:, None]
        self.parts.append((V, T, N, C, W(V) if callable(W) else W))

    def sculpt(self, fn, lo, hi, voxel, tris, colour, W, **kw):
        V, T, N = mesh_field(fn, lo, hi, voxel, tris, h=voxel * 0.5)
        self.add(V, T, N, colour(V, N), W, **kw)

    def eye(self, at, r, look=(0.8, 0.55, 0.1), iris=0x3A2A22, lid=None):
        p, n = project(self.skin, at)
        for sx in (-1, 1):
            flip = v3(sx, 1, 1)
            g = unit(n * 0.5 + unit(v3(*look)) * 0.5) * flip
            c = p * flip - g * r * 0.45
            V, T, N = blob(c, (r * 1.3, r * 0.8, r * 0.9), g, n=12, m=5)
            self.add(V, T, N, rgb(0x2A2220), rigid("Head"), shade=0, floor=0.10)
            V, T, N = blob(c + g * r * 0.42, (r * 0.9, r * 0.45, r * 0.75), g, n=10, m=4)
            self.add(V, T, N, rgb(iris), rigid("Head"), shade=0, floor=0.10)
            V, T, N = blob(c + g * r * 0.66, (r * 0.62, r * 0.28, r * 0.40), g, n=8, m=3)
            self.add(V, T, N, rgb(0x15120F), rigid("Head"), shade=0, floor=0.07)
            side = unit(np.cross(g, v3(0, 0, 1)))
            V, T, N = blob(c + g * r * 0.90 + v3(0, 0, r * 0.30) + side * r * 0.25, (r * 0.17,) * 3, g, n=6, m=3)
            self.add(V, T, N, rgb(0xF2EEE6), rigid("Head"), shade=0)
            if lid is not None:
                up = np.cross(side, g)
                arc = [c + g * r * 0.45 + side * r * 1.35 * math.cos(a) + up * r * (0.25 + 0.72 * math.sin(a)) for a in np.linspace(0.1, math.pi - 0.1, 5)]
                V, T, N, *_ = sweep(arc, [r * 0.2, r * 0.3, r * 0.32, r * 0.3, r * 0.2], side=g, n=8, sides=6)
                self.add(V, T, N, lid, rigid("Head"), shade=0.3)

    def spot(self, at, r, colour, depth=0.6, W=None):
        """Mirrored flat mark on the skin, such as a nostril."""
        p, n = project(self.skin, at)
        for sx in (-1, 1):
            flip = v3(sx, 1, 1)
            V, T, N = blob(p * flip - n * flip * r[2] * depth, r, n * flip, n=8, m=4)
            self.add(V, T, N, colour, W or rigid("Head"), shade=0, floor=0.12)

    def mouth(self, t0, t1, s, r, colour, W=None):
        """A thin lip line along both sides of the head."""
        H = self.head_l
        pts = []
        for t in np.linspace(t0, t1, 5):
            p, n = project(self.skin, H.at(t, s, 0.3 * H.length))
            pts.append(p - n * r * 0.4)
        for sx in (-1, 1):
            V, T, N, *_ = sweep([p * v3(sx, 1, 1) for p in pts], [r * 0.4, r, r, r, r * 0.6], side=(0, 0, 1), n=7, sides=5)
            self.add(V, T, N, colour, W or rigid("Head"), shade=0, floor=0.12)

    def ears(self, pts, width, thick, side, outer, inner, cup=0.35):
        for sx, b in ((-1, "EarL"), (1, "EarR")):
            flip = v3(sx, 1, 1)
            path = np.asarray(pts, float) * flip
            sd = np.asarray(side, float) * flip * sx
            V, T, N, u, face = sweep(path, width, thick, sd, n=9, sides=10, cup=cup)
            t = smoothstep(0.1, 0.7, face) * smoothstep(0.12, 0.35, u) * smoothstep(1.05, 0.8, u)
            self.add(V, T, N, mix(outer, inner, t), rigid(b), shade=0.5)

    def tail(self, pts, radii, colour, n=14, sides=8):
        V, T, N, u, _ = sweep(pts, radii, n=n, sides=sides)
        j = self.joints
        path = catmull(pts, 40)
        end = path[-1]
        s, acc = along_chain(V, [j["Tail"], j["Tail2"], j["Tail3"], end + (end - path[-4])])
        W = np.zeros((len(V), len(BONES)))
        k = 0.25 * acc[1]
        chain(W, np.ones(len(V)), s, ["Tail", "Tail2", "Tail3"], acc[1:3], (k, k))
        root = smoothstep(0.1 * acc[1], -0.3 * acc[1], s)
        W *= (1 - root)[:, None]
        W[:, BI["Body"]] += root
        self.add(V, T, N, colour(V, u), W, shade=0.6)

    def hooves(self, colour):
        for leg in (self.front, self.back):
            x, y, z = leg["ankle"]
            w, ln, h, fwd = leg["hoof"]
            for sx, side in ((-1, "L"), (1, "R")):
                for half in (-1, 1):
                    cx = sx * x + half * w * 0.47
                    cy = y + fwd
                    pts = [(cx, cy - ln * 0.2, h * 1.2), (cx, cy - ln * 0.12, h * 0.8), (cx, cy - ln * 0.03, h * 0.4), (cx, cy, 0.0)]
                    V, T, N, u, _ = sweep(pts, [w * 0.42, w * 0.50, w * 0.53, w * 0.55], [ln * 0.62, ln * 0.72, ln * 0.85, ln * 0.92], n=4, sides=8)
                    V[:, 2] = np.repeat([h * 1.2, h * 0.8, h * 0.4, 0.0], 8)
                    end = "F" if leg is self.front else "B"
                    self.add(V, T, N, mix(colour * 1.25, colour * 0.9, u), rigid(f"Hoof{end}{side}"), shade=0.3)

    def build(self):
        lo, hi = self.bounds
        V, T, N = mesh_field(self.skin, lo, hi, self.voxel, self.tris, self.density, h=self.voxel * 0.6)
        edge = np.minimum(V - lo, np.asarray(hi) - V).min()
        assert edge > self.voxel * 0.5, f"{self.asset_id}: skin touches its bounds"
        C, V, T, N = self.paint(V, T, N)
        self.add(V, T, N, C, self.weights)
        self.extras()
        print(f"{self.asset_id}: {sum(len(p[1]) for p in self.parts)} tris")
        self.solve_graze()
        return self

    # -- posing, the same sums as crates/pp-place/src/animal_rig.rs ----------
    def graze_pose(self, bend):
        dip, drop = self.graze_dip
        b1 = bend * self.neck_split
        return {
            "rot": {"Body": (dip, 0, 0), "Neck": (-b1, 0, 0), "Neck2": (b1 - bend, 0, 0), "Head": (self.graze_head + bend - dip, 0, 0)},
            "drop": drop,
        }

    def fk(self, pose):
        out = {}
        for b in BONES:
            px, yaw, roll = pose["rot"].get(b, (0, 0, 0))
            # Godot YXZ (pitch, yaw, roll) in Blender axes.
            R = axis_rot((0, 0, 1), math.degrees(yaw)) @ axis_rot((1, 0, 0), math.degrees(px)) @ axis_rot((0, -1, 0), math.degrees(roll))
            local = Matrix.Translation(Vector(self.joints[b])) @ R.to_4x4() @ Matrix.Translation(-Vector(self.joints[b]))
            if b == "Body":
                out[b] = Matrix.Translation((0, 0, -pose.get("drop", 0.0))) @ local
            else:
                out[b] = out[PARENTS[b]] @ local
        return out

    def solve_graze(self):
        """Find the neck bend that brings the muzzle down to the grass."""
        V, _, _, _, W = self.parts[0]
        pts = V[W[:, BI["Head"]] + W[:, BI["Jaw"]] > 0.9][::3]
        low = 9.0
        for bend in np.arange(0.0, 2.4, 0.005):
            M = np.array(self.fk(self.graze_pose(bend))["Head"])
            z = (pts @ M[:3, :3].T + M[:3, 3])[:, 2].min()
            low = min(low, z)
            if z < self.graze_clear:
                self.graze = round(float(bend), 3)
                print(f"{self.asset_id}: graze bend {self.graze}")
                return
        raise AssertionError(f"{self.asset_id}: muzzle stops {low:.3f} m above the grass; lengthen the neck or lower its pivot")

    def rig_row(self):
        """Joint positions as `[forward, up]` and the grazing pose, for the game."""
        j = lambda b: [round(float(self.joints[b][1]), 4), round(float(self.joints[b][2]), 4)]
        leg = lambda e: {"hip": j("Leg" + e), "knee": j("Shin" + e), "ankle": j("Hoof" + e)}
        return {
            "body": j("Body"), "front": leg("FR"), "back": leg("BR"),
            "graze_neck_rad": self.graze, "neck_split": self.neck_split, "graze_head_rad": self.graze_head,
            "graze_dip_rad": self.graze_dip[0], "graze_drop_m": self.graze_dip[1],
        }


# ---------------------------------------------------------------------------
# Rig, export, verification
# ---------------------------------------------------------------------------


def build_rig(a: Animal, mat):
    arm = bpy.data.armatures.new(f"{a.asset_id}_rig")
    rig = bpy.data.objects.new(f"{a.asset_id}_rig", arm)
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for b in BONES:
        eb = arm.edit_bones.new(b)
        eb.head = Vector(a.joints[b])
        eb.tail = eb.head + Vector((0, 0, 0.08))
        if b in PARENTS:
            eb.parent = arm.edit_bones[PARENTS[b]]
    bpy.ops.object.mode_set(mode="OBJECT")

    off, Ts = 0, []
    for V, T, *_ in a.parts:
        Ts.append(T + off)
        off += len(V)
    V, N, C, W = (np.vstack([p[i] for p in a.parts]) for i in (0, 2, 3, 4))
    T = np.vstack(Ts)
    T = T[norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])) > 1e-10]
    me = bpy.data.meshes.new(a.asset_id)
    me.from_pydata(V.tolist(), [], T.tolist())
    loops = np.empty(len(me.loops), dtype=int)
    me.loops.foreach_get("vertex_index", loops)
    uv = np.column_stack([0.5 + V[:, 1] * 0.3 + V[:, 0] * 0.2, V[:, 2] * 0.55 + V[:, 0] * 0.1])
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv[loops].ravel())
    col = me.color_attributes.new("Col", "BYTE_COLOR", "CORNER")
    rgba = np.ones((len(loops), 4))
    rgba[:, :3] = np.clip(C / TEX_MEAN_SRGB, 0.0, 1.0)[loops]
    col.data.foreach_set("color_srgb", rgba.ravel())
    me.color_attributes.active_color = col
    me.color_attributes.render_color_index = 0
    me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))
    me.normals_split_custom_set_from_vertices(N.tolist())
    me.materials.append(mat)
    obj = bpy.data.objects.new(a.asset_id, me)
    bpy.context.collection.objects.link(obj)

    keep = np.argsort(-W, axis=1)[:, :4]
    top = np.take_along_axis(W, keep, 1)
    top[top < 0.01] = 0.0
    top /= top.sum(1, keepdims=True)
    groups = [obj.vertex_groups.new(name=b) for b in BONES]
    for vi in range(len(V)):
        for bi, w in zip(keep[vi], top[vi]):
            if w > 0:
                groups[bi].add([vi], float(w), "REPLACE")
    obj.parent = rig
    obj.modifiers.new("rig", "ARMATURE").object = rig
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
    a.rig, a.obj = rig, obj
    return a


def export_animal_gltf(a: Animal) -> str:
    path = os.path.join(MODELS_DIR, f"{a.asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    for o in (a.rig, a.obj):
        o.hide_render = False
        o.select_set(True)
    bpy.context.view_layer.objects.active = a.rig
    ret = bpy.ops.export_scene.gltf(
        filepath=path, export_format="GLTF_SEPARATE", use_selection=True, export_yup=True, export_apply=False,
        export_texcoords=True, export_normals=True, export_materials="EXPORT", export_image_format="AUTO",
        export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_skins=True, export_all_influences=False,
        export_def_bones=False, export_rest_position_armature=True, export_animations=False,
    )
    if ret != {"FINISHED"}:
        raise RuntimeError(f"export failed for {a.asset_id}: {ret}")
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"], img["name"] = f"../textures/{TEX_NAME}", TEX_NAME
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    doc["extensionsUsed"] = sorted({*doc.get("extensionsUsed", []), "KHR_materials_specular"})
    for mat in doc.get("materials", []):
        mat["alphaMode"], mat["doubleSided"] = "OPAQUE", False
        mat.setdefault("pbrMetallicRoughness", {}).update(metallicFactor=0.0, roughnessFactor=ROUGHNESS_MATTE, baseColorFactor=[1.0, 1.0, 1.0, 1.0])
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")
    return path


def verify_animal_gltf(path: str, a: Animal, notes: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    prims = [p for m in doc["meshes"] for p in m["primitives"]]
    assert len(prims) == 1 and len(doc["materials"]) == 1 and len(doc["skins"]) == 1, a.asset_id
    attrs = prims[0]["attributes"]
    assert "COLOR_0" in attrs and "COLOR_1" not in attrs and "JOINTS_0" in attrs and "JOINTS_1" not in attrs
    nodes = {n.get("name"): n for n in doc["nodes"]}
    assert set(BONES) <= set(nodes), set(BONES) - set(nodes)
    for b in BONES:
        r = nodes[b].get("rotation", [0, 0, 0, 1])
        assert abs(abs(r[3]) - 1) < 1e-5, f"{b} rests rotated: {r}"
    tris = doc["accessors"][prims[0]["indices"]]["count"] // 3
    assert 3000 <= tris <= 14000, f"{a.asset_id}: {tris} triangles"
    pos = doc["accessors"][attrs["POSITION"]]
    assert abs(pos["min"][1]) < 0.005, f"{a.asset_id}: hooves at {pos['min'][1]}"
    V = np.vstack([p[0] for p in a.parts])
    size = [round(hi - lo, 3) for lo, hi in zip(pos["min"], pos["max"])]
    print(f"VERIFIED {a.asset_id}: tris={tris} size={size}")
    return {
        "id": a.asset_id, "pack": "penguin-pass", "kind": "animal",
        "path": f"res://assets/penguin-pass/models/{a.asset_id}.gltf", "license": "CC0-1.0",
        "triangles": tris, "height_m": size[1], "footprint_radius_m": round(float(np.hypot(V[:, 0], V[:, 1]).max()), 3),
        "origin_at_base": True, "lift_m": 0.0, "up_axis": "Y", "scale": "1 unit = 1 metre.",
        "material_count": 1, "mesh_count": 1, "alpha_cutout": False, "vertex_color": True, "vertex_color_use_as_albedo": False,
        "aabb_min_m": [round(v, 3) for v in pos["min"]], "aabb_size_m": size,
        "surfaces": [{"material": doc["materials"][0]["name"], "triangles": tris, "transparency": "none",
                      "alpha_scissor_threshold": None, "cull_disabled": False, "vertex_color": True}],
        "notes": f"{notes} One skinned mesh on one armature, posed live by the herd, faces glTF -Z. tools/models/{os.path.basename(inspect.getfile(type(a)))}.",
    }


# ---------------------------------------------------------------------------
# Preview poses
# ---------------------------------------------------------------------------


def plant_legs(a: Animal, pose: dict, steps: dict | None = None) -> dict:
    """Two-bone solve that puts each hoof at its rest spot plus `(forward, up, fold)`."""
    body = np.array(a.fk({"rot": {"Body": pose["rot"].get("Body", (0, 0, 0))}, "drop": pose.get("drop", 0)})["Body"])
    inv = np.linalg.inv(body)
    dip = pose["rot"].get("Body", (0, 0, 0))[0]
    for leg in LEGS:
        h, k, f = (a.joints[p + leg][1:] for p in ("Leg", "Shin", "Hoof"))
        fwd, up, fold = (steps or {}).get(leg, (0, 0, 0))
        goal = (inv @ np.array([0, f[0] + fwd, f[1] + up, 1]))[1:3]
        l1, l2 = np.linalg.norm(k - h), np.linalg.norm(f - k)
        d = min(np.linalg.norm(goal - h), (l1 + l2) * 0.999)
        ang = lambda v: math.atan2(v[0], -v[1])
        bend = 1.0 if leg[0] == "F" else -1.0
        inner = math.acos(np.clip((l1 * l1 + d * d - l2 * l2) / (2 * l1 * d), -1, 1))
        a1 = ang(goal - h) + bend * inner
        knee = h + l1 * np.array([math.sin(a1), -math.cos(a1)])
        r1 = a1 - ang(k - h)
        r2 = ang(goal - knee) - ang(f - k)
        pose["rot"] |= {f"Leg{leg}": (r1, 0, 0), f"Shin{leg}": (r2 - r1, 0, 0), f"Hoof{leg}": (-r2 - dip - fold, 0, 0)}
    return pose


def graze_pose(a: Animal) -> dict:
    pose = a.graze_pose(a.graze)
    pose["rot"] |= {"Tail": (-0.1, 0, 0.25), "Tail2": (0, 0, 0.25), "Tail3": (0, 0, 0.3)}
    return plant_legs(a, pose, {"FL": (0.16 * a.ao_scale, 0, 0), "FR": (-0.06 * a.ao_scale, 0, 0)})


def walk_pose(a: Animal) -> dict:
    s = a.ao_scale
    pose = {"rot": {"Neck": (-0.12, 0.1, 0), "Neck2": (-0.05, 0.1, 0), "Head": (0.05, 0.15, 0), "Tail": (-0.1, 0.2, 0.15), "Tail2": (0, 0.2, 0.2)}, "drop": 0.02 * s}
    return plant_legs(a, pose, {"FL": (0.12 * s, 0.11 * s, 0.6), "FR": (-0.05 * s, 0, 0), "BL": (-0.22 * s, 0, 0), "BR": (0.20 * s, 0, 0)})


def look_pose(a: Animal) -> dict:
    return plant_legs(a, {"rot": {"Neck": (0.05, 0.3, 0), "Neck2": (0.05, 0.3, 0), "Head": (0, 0.3, 0.1), "EarL": (0, 0.4, 0), "EarR": (0, 0.3, 0.3)}})


def _spawn(a: Animal, pos, yaw_deg, pose=None):
    rig = a.rig.copy()
    bpy.context.collection.objects.link(rig)
    obj = a.obj.copy()
    obj.parent = rig
    obj.modifiers["rig"].object = rig
    bpy.context.collection.objects.link(obj)
    rig.hide_render = obj.hide_render = False
    rig.location, rig.rotation_euler = pos, (0, 0, math.radians(yaw_deg))
    pose = pose or {"rot": {}}
    world = a.fk(pose)
    for pb in rig.pose.bones:
        rest = pb.bone.matrix_local
        parent = world[PARENTS[pb.name]] if pb.name in PARENTS else Matrix.Identity(4)
        pb.matrix_basis = rest.inverted() @ parent.inverted() @ world[pb.name] @ rest
    return [rig, obj]


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def _setup_studio_lighting(sky_rgba=(0.56, 0.72, 0.84, 1.0)) -> list[bpy.types.Object]:
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("AnimalStudioWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = sky_rgba
        bg.inputs[1].default_value = 0.82

    created: list[bpy.types.Object] = []
    # Warm morning alpine key light from front-left-above (camera side!)
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.75
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), math.radians(8), math.radians(-32))
    created.append(sun)

    # Cool alpine sky fill from front-right (camera side!)
    bpy.ops.object.light_add(type="AREA", location=(6.0, -9.0, 4.5))
    fill = bpy.context.active_object
    fill.data.energy = 320.0
    fill.data.size = 10.0
    fill.data.color = (0.82, 0.91, 1.0)
    fill.rotation_euler = (math.radians(65), 0.0, math.radians(28))
    created.append(fill)

    # Gentle back rim light to separate silhouettes cleanly
    bpy.ops.object.light_add(type="AREA", location=(-4.0, 8.0, 4.2))
    rim = bpy.context.active_object
    rim.data.energy = 140.0
    rim.data.size = 8.0
    rim.data.color = (1.0, 0.95, 0.86)
    rim.rotation_euler = (math.radians(-62), 0.0, math.radians(160))
    created.append(rim)
    return created


def _render_frame(out_path: str, width: int, height: int, samples: int = 36) -> None:
    scene = bpy.context.scene
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = samples
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} ({width}x{height}) with {eng}")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def _clear_preview_objects(created: list[bpy.types.Object]) -> None:
    for o in created:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)


def _still(path, cast, cam_loc, target, size, lens=50.0, samples=32):
    floor = bpy.data.materials.get("StudioPasture") or _make_simple_mat("StudioPasture", (0.30, 0.42, 0.22, 1.0))
    created = _setup_studio_lighting()
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    fl = bpy.context.active_object
    fl.data.materials.append(floor)
    created.append(fl)
    for a, pos, yaw, pose in cast:
        created += _spawn(a, pos, yaw, pose)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type, cam.data.lens = "PERSP", lens
    _aim_camera(cam, Vector(cam_loc), Vector(target))
    bpy.context.scene.camera = cam
    created.append(cam)
    _render_frame(path, *size, samples=samples)
    _clear_preview_objects(created)


def _sheet(path, tiles, cols):
    imgs = []
    for t in tiles:
        im = bpy.data.images.load(t)
        w, h = im.size
        px = np.empty(w * h * 4, np.float32)
        im.pixels.foreach_get(px)
        imgs.append(px.reshape(h, w, 4))
        bpy.data.images.remove(im)
        os.remove(t)
    imgs += [np.ones_like(imgs[0])] * (-len(imgs) % cols)
    out = np.vstack([np.hstack(imgs[i : i + cols]) for i in range(0, len(imgs), cols)][::-1])
    comp = bpy.data.images.new("Sheet", out.shape[1], out.shape[0], alpha=False)
    comp.pixels.foreach_set(out.ravel())
    comp.filepath_raw, comp.file_format = path, "PNG"
    comp.save()
    bpy.data.images.remove(comp)


def _extent(a: Animal):
    V = np.vstack([p[0] for p in a.parts])
    return V.min(0), V.max(0)


def _frame(a: Animal):
    lo, hi = _extent(a)
    k = max(hi[1] - lo[1], hi[2] * 1.5) / 2.5
    mid = (hi[1] + lo[1]) / 2
    return (0.0, -4.1 * k, 1.3 * k), (0.0, 0.0, hi[2] * 0.5), mid


def _row(animals, yaw, poses):
    """Stand animals side by side. Returns the cast and the camera that fits them."""
    cast, x, top = [], 0.0, 0.0
    for i, a in enumerate(animals):
        lo, hi = _extent(a)
        w = (hi[1] - lo[1]) * 0.95
        cast.append((a, (x + w / 2, 0, 0), yaw, poses[i % len(poses)](a)))
        x += w + 0.3
        top = max(top, hi[2])
    cast = [(a, (p[0] - x / 2, 0, 0), y, q) for a, p, y, q in cast]
    dist = max(x * 1.3, top * 4.5)
    return cast, (0.0, -dist, top * 1.4), (0.0, 0.0, top * 0.45)


def render_previews(animals):
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    stand = lambda a: None
    cast, cam, tgt = _row(animals, -122, [stand])
    _still(os.path.join(PREVIEW_DIR, "pp_animals_lineup.png"), cast, cam, tgt, (1280, 640), lens=45)
    tiles = []
    for i, a in enumerate(animals):
        tiles.append(os.path.join(PREVIEW_DIR, f"_tmp_{i}.png"))
        cam, tgt, mid = _frame(a)
        _still(tiles[-1], [(a, (-mid * 0.8, mid * 0.55, 0), -125, None)], cam, tgt, (640, 480))
    _sheet(os.path.join(PREVIEW_DIR, "pp_animals_detail.png"), tiles, 2)
    cast, cam, tgt = _row(animals, -105, [graze_pose, walk_pose, graze_pose, look_pose])
    _still(os.path.join(PREVIEW_DIR, "pp_animals_poses.png"), cast, cam, tgt, (1280, 640), lens=45)


def render_review(a: Animal, folder, samples=16):
    """One sheet: side, front, rear, grazing, walking, looking, and a face close-up."""
    os.makedirs(folder, exist_ok=True)
    cam, tgt, mid = _frame(a)
    h, k = a.joints["Head"], a.ao_scale
    face = (h[1] + 0.1 * k) * 0.7071
    shots = [(-90, None), (-130, None), (-40, None), (-100, graze_pose(a)), (-100, walk_pose(a)), (-150, look_pose(a)), (-135, "face"), (-175, None)]
    tiles = []
    for i, (yaw, pose) in enumerate(shots):
        tiles.append(os.path.join(folder, f"_tmp_{a.asset_id}_{i}.png"))
        r = math.radians(yaw)
        at = (mid * math.sin(r), -mid * math.cos(r), 0)
        if pose == "face":
            _still(tiles[-1], [(a, (0, 0, 0), yaw, None)], (face, -face - 1.5 * k, h[2] + 0.15 * k), (face, -face, h[2] - 0.1 * k), (560, 420), samples=samples)
        else:
            _still(tiles[-1], [(a, at, yaw, pose)], cam, tgt, (560, 420), samples=samples)
    _sheet(os.path.join(folder, f"{a.asset_id}.png"), tiles, 4)


def upsert_manifest(entries: list[dict]) -> None:
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = json.load(f)

    assets: list[dict] = manifest["assets"]
    by_id = {e["id"]: e for e in entries}
    seen: set[str] = set()
    for i, item in enumerate(assets):
        aid = item.get("id")
        if aid in by_id:
            assets[i] = by_id[aid]
            seen.add(aid)
    for e in entries:
        if e["id"] not in seen:
            assets.append(e)

    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    print(f"updated {MANIFEST_PATH} ({len(entries)} animal entries upserted)")


def upsert_rigs(animals) -> None:
    """Write the joints and grazing pose that `crates/pp-place/src/animal_rig.rs` reads."""
    rigs = {}
    if os.path.isfile(RIGS_PATH):
        with open(RIGS_PATH, encoding="utf-8") as f:
            rigs = json.load(f)
    rigs.update({a.asset_id: a.rig_row() for a in animals})
    with open(RIGS_PATH, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(rigs.items())), f, indent=2)
        f.write("\n")
    print(f"updated {RIGS_PATH}")


def run(animals, group: bool = False) -> int:
    """Build, export, register, and preview `animals`. `--draft` only renders review sheets."""
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    draft = "--draft" in args
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    tex = os.path.join(TEX_DIR, TEX_NAME)
    mat = make_coat_material(tex if os.path.isfile(tex) else generate_coat_texture())
    entries = []
    for a in animals:
        build_rig(a.build(), mat)
        if not draft:
            entries.append(verify_animal_gltf(export_animal_gltf(a), a, a.notes))
        a.rig.hide_render = a.obj.hide_render = True
    if not draft:
        upsert_manifest(entries)
        upsert_rigs(animals)
    if draft:
        for a in animals:
            render_review(a, DRAFT_DIR, samples=12)
    elif group:
        render_previews(animals)
    else:
        for a in animals:
            render_review(a, PREVIEW_DIR)
    print("PP_ANIMALS_OK")
    return 0
