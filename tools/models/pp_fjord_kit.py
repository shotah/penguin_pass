# SPDX-License-Identifier: CC0-1.0
"""Shared modelling kit for the Norwegian fjord family (`pp_fjord_*.py`).

Geometry is built in Blender space (Z up, front toward +Y = glTF -Z).
Each part is a closed shell with outward winding, world-aligned UVs, and
`COLOR_0` shading kept above the 0.27 linear floor. Painted cladding reuses
one neutral board texture tinted through `baseColorFactor`; small accents
sample the shared `paint_nordic_swatches.png` sheet.
"""

from __future__ import annotations

import json
import math
import os
import random
import sys
from contextlib import contextmanager

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector, noise

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_cliff_coast_a import _fbm_periodic_grid as fbm  # noqa: E402
from pp_turf_house_a import MODELS_DIR, ROOT, TEX_DIR, export_and_verify_arch, srgb_to_lin  # noqa: E402

PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
MANIFEST = os.path.join(ROOT, "godot", "assets", "manifests", "fjord.json")
V = Vector
UP = V((0, 0, 1))


def hexf(h: int):
    return ((h >> 16 & 255) / 255, (h >> 8 & 255) / 255, (h & 255) / 255)


def save_png(name, rgb):
    n = rgb.shape[0]
    img = bpy.data.images.new("_tmp", width=n, height=n, alpha=False)
    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = np.clip(rgb, 0, 1)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = os.path.join(TEX_DIR, name)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


SWATCHES = {
    "white": 0xE4E1D8, "cream": 0xDCCBA4, "red": 0xA8322A, "falu": 0x8E2F26,
    "ochre": 0xD19A3A, "blue": 0x3E6488, "navy": 0x2E3E58, "sky": 0x8FB0C4,
    "green": 0x3F6B4A, "sage": 0x8A9C7C, "dark": 0x34363A, "iron": 0x45484C,
    "grey": 0x8C8E90, "glass": 0x3C4C5C, "glass_lit": 0x6F8CA4, "glow": 0xF0C878,
    "orange": 0xE0662A, "yellow": 0xE8C040, "wood": 0x9A7450, "wood_dark": 0x5E4634,
    "wood_pale": 0xC4A47C, "rope": 0xB8A07A, "leaf": 0x5C7A34, "pink": 0xC8608C,
    "purple": 0x7A5AA8, "copper": 0x5F8A7E, "gold": 0xC8A040, "fish": 0xB09A78,
    "stone": 0x7C7C7A, "black": 0x2E2E30, "teal": 0x3A7C80, "brown": 0x6E4A34,
    "magenta": 0xC04A9A, "violet": 0x5E58B8, "heather": 0x8A6480, "leaf_dark": 0x3E5A2C,
    "leaf_light": 0x7C9A40, "grass": 0x6A8A38, "straw": 0xB4A060, "berry": 0xD04A20,
}
SW_KEYS = list(SWATCHES)


def ensure_textures():
    n = 512
    rng = np.random.default_rng(4100)
    yy, xx = np.mgrid[0:n, 0:n] / n

    def need(name):
        return not os.path.isfile(os.path.join(TEX_DIR, name))

    if need("wood_cladding_nordic.png"):
        # Vertical board-and-batten, 12 boards per tile.
        k = 12
        b = np.floor(xx * k).astype(int)
        f = xx * k - b
        tone = rng.uniform(0.9, 1.0, k)[b]
        grain = fbm(n, 48, 4, 3, 4101)
        broad = fbm(n, 4, 4, 3, 4102)
        batten = (f < 0.24).astype(float)
        shadow = np.exp(-((f - 0.27) / 0.05) ** 2) * 0.22
        edge = np.exp(-((f - 0.02) / 0.03) ** 2) * 0.1
        v = tone * (0.93 + 0.07 * batten) * (0.92 + 0.12 * grain) * (0.95 + 0.08 * broad) - shadow + edge
        save_png("wood_cladding_nordic.png", np.repeat(v[..., None], 3, 2))
    if need("roof_slate_nordic.png"):
        rows, cols = 8, 6
        r = np.floor(yy * rows).astype(int)
        fy = yy * rows - r
        xs = xx * cols + (r % 2) * 0.5
        c = np.floor(xs).astype(int) % cols
        fx = xs - np.floor(xs)
        tone = rng.uniform(0.82, 1.12, (rows, cols))[r, c]
        grain = fbm(n, 16, 16, 3, 4111)
        # Bottom of each course (low v) casts a shadow on the course below.
        v = tone * (0.86 + 0.2 * (1 - fy)) * (0.92 + 0.16 * grain)
        v *= 1 - 0.35 * np.exp(-((1 - fy) / 0.08))
        v *= 1 - 0.25 * np.exp(-(np.minimum(fx, 1 - fx) / 0.025))
        save_png("roof_slate_nordic.png", np.repeat((v * 0.8)[..., None], 3, 2))
    if need("stone_drystone_gneiss.png"):
        # Irregular courses of rounded field stones.
        pts = []
        rows = 7
        for r in range(rows):
            cols = rng.integers(4, 6)
            off = rng.uniform()
            for c in range(cols):
                pts.append(((c + off + rng.uniform(-0.2, 0.2)) / cols % 1, (r + 0.5 + rng.uniform(-0.15, 0.15)) / rows))
        pts = np.array(pts)
        wx = xx + (fbm(n, 8, 8, 2, 4121) - 0.5) * 0.04
        wy = yy + (fbm(n, 8, 8, 2, 4122) - 0.5) * 0.04
        d1 = np.full((n, n), 9.0)
        d2 = np.full((n, n), 9.0)
        idx = np.zeros((n, n), int)
        for i, (px, py) in enumerate(pts):
            dx = np.abs(wx - px)
            dx = np.minimum(dx, 1 - dx)
            dy = np.abs(wy - py)
            dy = np.minimum(dy, 1 - dy) * 1.6
            d = np.sqrt(dx * dx + dy * dy)
            closer = d < d1
            d2 = np.where(closer, d1, np.minimum(d2, d))
            idx = np.where(closer, i, idx)
            d1 = np.minimum(d1, d)
        e = np.clip((d2 - d1) / 0.05, 0, 1)
        tone = rng.uniform(0.8, 1.15, len(pts))[idx]
        warm = rng.uniform(-0.04, 0.04, len(pts))[idx]
        grain = fbm(n, 16, 16, 3, 4123)
        v = 0.52 * tone * (0.55 + 0.45 * e ** 0.6) * (0.9 + 0.2 * grain)
        save_png("stone_drystone_gneiss.png", np.stack([v + warm, v, v - warm * 0.6], -1))
    if need("straw_hay_dried.png"):
        s1 = fbm(n, 64, 6, 3, 4131)
        s2 = fbm(n, 24, 8, 3, 4132)
        s3 = fbm(n, 4, 4, 2, 4133)
        t = np.clip(s1 * 0.5 + s2 * 0.3 + s3 * 0.2, 0, 1)[..., None]
        a, b = np.array([0.50, 0.44, 0.24]), np.array([0.80, 0.72, 0.44])
        save_png("straw_hay_dried.png", a + (b - a) * np.clip((t - 0.25) * 2, 0, 1))
    if need("wood_log_weathered.png"):
        # Horizontal grain for round logs.
        g = fbm(n, 4, 40, 3, 4141)
        g2 = fbm(n, 3, 6, 3, 4142)
        t = np.clip((g * 0.6 + g2 * 0.4 - 0.25) * 2, 0, 1)[..., None]
        a, b = np.array([0.40, 0.30, 0.22]), np.array([0.62, 0.49, 0.36])
        save_png("wood_log_weathered.png", a + (b - a) * t)
    if need("foliage_nordic_leaf.png"):
        # Soft leaf dabs in neutral grey-green, tinted per material.
        acc = np.zeros((n, n))
        for _ in range(900):
            cx, cy = rng.integers(0, n, 2)
            r = rng.integers(10, 22)
            ang = rng.uniform(0, math.pi)
            o = np.arange(-r * 2, r * 2)
            oy, ox = np.meshgrid(o, o, indexing="ij")
            u = (ox * math.cos(ang) + oy * math.sin(ang)) / (r * 1.5)
            w = (-ox * math.sin(ang) + oy * math.cos(ang)) / (r * 0.8)
            m = np.clip(1 - (u * u + w * w), 0, 1)
            val = rng.uniform(0.7, 1.0) * (0.85 + 0.15 * (oy / r))
            iy, ix = (cy + oy) % n, (cx + ox) % n
            cur = acc[iy, ix]
            acc[iy, ix] = np.where(m > 0.05, val * (0.8 + 0.2 * m), cur)
        acc = np.where(acc == 0, 0.62, acc)
        save_png("foliage_nordic_leaf.png", np.repeat(acc[..., None], 3, 2))
    if need("foliage_nordic_needle.png"):
        s1 = fbm(n, 40, 8, 3, 4151)
        s2 = fbm(n, 12, 6, 3, 4152)
        v = 0.68 + 0.32 * np.clip((s1 * 0.6 + s2 * 0.4 - 0.3) * 2.5, 0, 1)
        save_png("foliage_nordic_needle.png", np.repeat(v[..., None], 3, 2))
    if need("rock_gneiss_lichen.png"):
        a = fbm(n, 4, 4, 5, 4161)
        b = fbm(n, 3, 12, 4, 4162)
        c = fbm(n, 10, 10, 3, 4163)
        v = 0.40 + 0.22 * np.clip((a * 0.6 + b * 0.4 - 0.3) * 2.5, 0, 1)
        rgb = np.stack([v * 1.02, v, v * 0.97], -1)
        lich = np.clip((c - 0.6) * 8, 0, 1)[..., None] * 0.5
        rgb = rgb * (1 - lich) + np.array([0.62, 0.64, 0.52]) * lich
        save_png("rock_gneiss_lichen.png", rgb)
    if need("paint_nordic_swatches.png"):
        g = fbm(n, 32, 32, 2, 4171)
        rgb = np.zeros((n, n, 3))
        cell = n // 8
        for i in range(64):
            col = np.array(hexf(SWATCHES[SW_KEYS[i % len(SW_KEYS)]]))
            r, c = divmod(i, 8)
            rgb[r * cell:(r + 1) * cell, c * cell:(c + 1) * cell] = col
        save_png("paint_nordic_swatches.png", rgb * (0.96 + 0.08 * g[..., None]))


# name: (texture, tint hex or None, uv per metre, swap uv)
MATS = {
    "Clad_Falu": ("wood_cladding_nordic.png", 0x9A3328, 0.4, False),
    "Clad_Red": ("wood_cladding_nordic.png", 0xB03A2C, 0.4, False),
    "Clad_White": ("wood_cladding_nordic.png", 0xE8E6DE, 0.4, False),
    "Clad_Ochre": ("wood_cladding_nordic.png", 0xD6A040, 0.4, False),
    "Clad_Blue": ("wood_cladding_nordic.png", 0x6F8EA8, 0.4, False),
    "Clad_Sage": ("wood_cladding_nordic.png", 0x8FA088, 0.4, False),
    "Clad_Grey": ("wood_cladding_nordic.png", 0x8A847A, 0.4, False),
    "Clad_Tar": ("wood_cladding_nordic.png", 0x4E3E34, 0.4, False),
    "Clad_Brown": ("wood_cladding_nordic.png", 0x7A5A40, 0.4, False),
    "Roof_Slate": ("roof_slate_nordic.png", 0x5C626C, 0.45, False),
    "Roof_Dark": ("roof_slate_nordic.png", 0x4A4648, 0.45, False),
    "Roof_Red": ("roof_slate_nordic.png", 0xA85A40, 0.45, False),
    "Roof_Shingle": ("roof_slate_nordic.png", 0x5A4A40, 0.7, False),
    "Roof_Turf": ("roof_turf_sod.png", None, 0.3, False),
    "Stone_Dry": ("stone_drystone_gneiss.png", None, 0.45, False),
    "Stone_Ashlar": ("stone_fjord_ashlar.png", None, 0.4, False),
    "Plaster": ("plaster_fjord_lime.png", None, 0.3, False),
    "Wood_Log": ("wood_log_weathered.png", None, 0.5, False),
    "Wood_Tar": ("wood_log_weathered.png", 0x8C8078, 0.5, False),
    "Wood_Silver": ("wood_log_weathered.png", 0xB8C4D8, 0.5, False),
    "Wood_Plank": ("wood_coast_weathered.png", None, 0.5, False),
    "Wood_Deck": ("wood_harbour_timber.png", None, 0.5, False),
    "Hull_White": ("wood_coast_hull.png", None, 0.6, False),
    "Hull_Red": ("wood_coast_hull.png", 0xC0402E, 0.6, False),
    "Hull_Blue": ("wood_coast_hull.png", 0x4A78B0, 0.6, False),
    "Hull_Green": ("wood_coast_hull.png", 0x5A9A70, 0.6, False),
    "Hull_Tar": ("wood_coast_hull.png", 0x7A5C44, 0.6, False),
    "Hull_Steel": ("paint_hull_coastal.png", None, 0.25, False),
    "Hay": ("straw_hay_dried.png", None, 0.6, False),
    "Bark_Birch": ("foliage_birch_bark.png", None, 0.6, False),
    "Bark_Spruce": ("bark_spruce_coastal.png", None, 0.6, False),
    "Bark_Pine": ("bark_coast_pine.png", None, 0.6, False),
    "Foliage_Spruce": ("foliage_nordic_needle.png", 0x3E6038, 0.35, False),
    "Foliage_Pine": ("foliage_nordic_needle.png", 0x4E6A3A, 0.35, False),
    "Foliage_Birch": ("foliage_nordic_leaf.png", 0x86A840, 0.7, False),
    "Foliage_Alder": ("foliage_nordic_leaf.png", 0x62863A, 0.7, False),
    "Foliage_Moss": ("roof_turf_sod.png", None, 0.5, False),
    "Foliage_Juniper": ("foliage_nordic_leaf.png", 0x4E6A48, 1.0, False),
    "Foliage_Fern": ("foliage_nordic_leaf.png", 0x6A9038, 0.8, False),
    "Foliage_Grass": ("foliage_nordic_needle.png", 0x86A848, 0.8, False),
    "Foliage_Heather": ("foliage_nordic_leaf.png", 0x8E7480, 1.2, False),
    "Foliage_Rowan": ("foliage_nordic_leaf.png", 0x6E8A38, 0.5, False),
    "Bark_Scots": ("bark_coast_pine.png", 0xE0A878, 0.6, False),
    "Rock_Gneiss": ("rock_gneiss_lichen.png", None, 0.25, False),
    "Paint": ("paint_nordic_swatches.png", None, 0.0, False),
    "Flower_Paint": ("paint_nordic_swatches.png", None, 0.0, False),
}

_cache = {}


def material(name):
    if name in _cache:
        return _cache[name]
    tex, tint, _, _ = MATS[name]
    mat = bpy.data.materials.new(name)
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(os.path.join(TEX_DIR, tex), check_existing=True)
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"

    def mul(a, b):
        m = nt.nodes.new("ShaderNodeMix")
        m.data_type = "RGBA"
        m.blend_type = "MULTIPLY"
        m.inputs["Factor"].default_value = 1.0
        nt.links.new(a, m.inputs["A"])
        if isinstance(b, tuple):
            m.inputs["B"].default_value = b
        else:
            nt.links.new(b, m.inputs["B"])
        return m.outputs["Result"]

    col = mul(t.outputs["Color"], vc.outputs["Color"])
    if tint is not None:
        col = mul(col, tuple(srgb_to_lin(c) for c in hexf(tint)) + (1.0,))
    nt.links.new(col, bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.9
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    _cache[name] = mat
    return mat


def resolve(m):
    """'red' -> swatch on Paint; 'Clad_Red' -> material."""
    if m in MATS:
        return m, None
    if m.startswith("f:"):
        return "Flower_Paint", m[2:]
    return "Paint", m


class Kit:
    def __init__(self, seed=1):
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.col = self.bm.loops.layers.float_color.new("Col")
        self.mats = []
        self.xf = Matrix.Identity(4)
        self.rng = random.Random(seed)
        self.ao = None  # (z0, z1, floor) ground darkening
        self.bend = None  # fn(world_pos, normal) -> normal for soft foliage light
        self.bent = {}

    def r(self, a=0.0, b=1.0):
        return self.rng.uniform(a, b)

    @contextmanager
    def at(self, x=0.0, y=0.0, z=0.0, rot=0.0, scale=1.0, m=None):
        prev = self.xf
        loc = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(rot), 4, "Z") @ Matrix.Scale(scale, 4)
        self.xf = prev @ (m if m is not None else loc)
        try:
            yield self
        finally:
            self.xf = prev

    def _mi(self, name):
        if name not in self.mats:
            self.mats.append(name)
        return self.mats.index(name)

    def shell(self, verts, faces, mat, shade=1.0, smooth=False, crease=40.0, uvf=None, face_mats=None):
        """Closed shell. `shade` is a float, rgb, or fn(local_pos, normal)."""
        vs = [V(v) for v in verts]
        # Orient outward by signed volume.
        vol = 0.0
        for f in faces:
            a = vs[f[0]]
            for i in range(1, len(f) - 1):
                vol += a.dot(vs[f[i]].cross(vs[f[i + 1]]))
        if vol < 0:
            faces = [tuple(reversed(f)) for f in faces]
        bv = [self.bm.verts.new(self.xf @ v) for v in vs]
        rot = self.xf.to_3x3()
        made = []
        for fi, f in enumerate(faces):
            try:
                face = self.bm.faces.new([bv[i] for i in f])
            except ValueError:
                continue
            face.normal_update()
            made.append(face)
            name, sw = resolve(face_mats[fi] if face_mats else mat)
            face.material_index = self._mi(name)
            face.smooth = smooth
            n = face.normal
            ln = rot.inverted() @ n if callable(shade) or uvf else n
            s = MATS[name][2]
            ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
            if sw:
                i = SW_KEYS.index(sw)
                r, c = divmod(i, 8)
                cu, cv = (c + 0.5) / 8, (r + 0.5) / 8
            for lp, i in zip(face.loops, f):
                p = lp.vert.co
                if sw:
                    lp[self.uv].uv = (cu + 0.03 * math.sin(p.x * 3 + p.z), cv + 0.03 * math.sin(p.y * 3 + p.z * 2))
                elif uvf:
                    u, v = uvf(vs[i], ln)
                    lp[self.uv].uv = (u * s, v * s)
                elif az > 0.3 and az < 0.97:
                    # Roof slope: u along the eave, v up the slope.
                    h = V((-n.y, n.x, 0)).normalized()
                    upv = n.cross(h)
                    if upv.z < 0:
                        upv = -upv
                    lp[self.uv].uv = (p.dot(h) * s, p.dot(upv) * s)
                elif az >= 0.97:
                    lp[self.uv].uv = (p.x * s, p.y * s)
                elif ax >= ay:
                    lp[self.uv].uv = (p.y * s, p.z * s)
                else:
                    lp[self.uv].uv = (p.x * s, p.z * s)
                c = shade(vs[i], ln) if callable(shade) else shade
                if not isinstance(c, (tuple, list)):
                    c = (c, c, c)
                k = 1.0
                if self.ao:
                    z0, z1, fl = self.ao
                    t = min(max((p.z - z0) / (z1 - z0), 0), 1)
                    k = fl + (1 - fl) * t
                if n.z < -0.5 and not callable(shade):
                    k *= 0.8
                lp[self.col] = tuple(srgb_to_lin(min(max(ch * k, 0.57), 1.0)) for ch in c) + (1.0,)
        if self.bend:
            for f in made:
                for lp in f.loops:
                    self.bent[lp] = self.bend(lp.vert.co, f.normal).normalized()
        if smooth and crease < 180:
            lim = math.radians(crease)
            for e in {e for f in made for e in f.edges}:
                if len(e.link_faces) == 2 and e.calc_face_angle(0) > lim:
                    e.smooth = False
        return made

    # ---- primitives -------------------------------------------------
    def hexa(self, lo, hi, mat, **kw):
        f = [(3, 2, 1, 0), (4, 5, 6, 7)] + [(i, (i + 1) % 4, (i + 1) % 4 + 4, i + 4) for i in range(4)]
        return self.shell(list(lo) + list(hi), f, mat, **kw)

    def box(self, x0, x1, y0, y1, z0, z1, mat, bevel=0.0, **kw):
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        z0, z1 = sorted((z0, z1))
        if bevel <= 0:
            ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            return self.hexa([(x, y, z0) for x, y in ring], [(x, y, z1) for x, y in ring], mat, **kw)
        b = min(bevel, (x1 - x0) * 0.3, (y1 - y0) * 0.3, (z1 - z0) * 0.3)
        sub = bmesh.new()
        bmesh.ops.create_cube(sub, size=1.0)
        for v in sub.verts:
            v.co = V(((x0 + x1) / 2 + v.co.x * (x1 - x0), (y0 + y1) / 2 + v.co.y * (y1 - y0), (z0 + z1) / 2 + v.co.z * (z1 - z0)))
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=b, segments=1, affect="EDGES")
        sub.verts.index_update()
        vs = [v.co.copy() for v in sub.verts]
        fs = [tuple(v.index for v in f.verts) for f in sub.faces]
        sub.free()
        kw.setdefault("smooth", True)
        kw.setdefault("crease", 60)
        return self.shell(vs, fs, mat, **kw)

    def cbox(self, c, size, mat, **kw):
        x, y, z = c
        a, b, d = (s / 2 for s in size)
        return self.box(x - a, x + a, y - b, y + b, z - d, z + d, mat, **kw)

    def loft(self, rings, mat, caps=True, smooth=True, ring_mats=None, **kw):
        """Skin a list of equal-length rings."""
        n = len(rings[0])
        vs = [p for r in rings for p in r]
        fs, fm = [], []
        for j in range(len(rings) - 1):
            for i in range(n):
                a, b = j * n + i, j * n + (i + 1) % n
                fs.append((a, b, b + n, a + n))
                if ring_mats:
                    fm.append(ring_mats(j, i))
        if caps:
            fs.append(tuple(reversed(range(n))))
            fs.append(tuple(range((len(rings) - 1) * n, len(rings) * n)))
            if ring_mats:
                fm += [mat, mat]
        return self.shell(vs, fs, mat, smooth=smooth, face_mats=fm or None, **kw)

    def lathe(self, prof, mat, sides=12, c=(0, 0), phase=0.0, **kw):
        """prof: [(r, z), ...] bottom to top."""
        rings = []
        for r, z in prof:
            r = max(r, 0.004)
            rings.append([(c[0] + r * math.cos(phase + i * math.tau / sides), c[1] + r * math.sin(phase + i * math.tau / sides), z) for i in range(sides)])
        return self.loft(rings, mat, **kw)

    def tube(self, pts, radii, mat, sides=8, smooth=True, **kw):
        pts = [V(p) for p in pts]
        if not isinstance(radii, (list, tuple)):
            radii = [radii] * len(pts)
        d = (pts[1] - pts[0]).normalized()
        ref = UP if abs(d.z) < 0.9 else V((1, 0, 0))
        s = d.cross(ref).normalized()
        rings = []
        for i, p in enumerate(pts):
            d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            s = (s - d * s.dot(d)).normalized()
            u = d.cross(s)
            r = max(radii[i], 0.004)
            rings.append([p + (s * math.cos(a) + u * math.sin(a)) * r for a in (k * math.tau / sides for k in range(sides))])
        return self.loft(rings, mat, smooth=smooth, **kw)

    def beam(self, a, b, w, h, mat, **kw):
        a, b = V(a), V(b)
        d = (b - a).normalized()
        ref = UP if abs(d.z) < 0.95 else V((0, 1, 0))
        s = d.cross(ref).normalized() * (w / 2)
        u = s.cross(d).normalized() * (h / 2)
        ring = lambda p: [p - s - u, p + s - u, p + s + u, p - s + u]  # noqa: E731
        return self.hexa(ring(a), ring(b), mat, **kw)

    def extrude(self, poly, y0, y1, mat, **kw):
        """Extrude an XZ polygon along Y."""
        return self.loft([[(x, y, z) for x, z in poly] for y in (y0, y1)], mat, smooth=kw.pop("smooth", False), **kw)

    def extrude_x(self, poly, x0, x1, mat, **kw):
        """Extrude a YZ polygon along X."""
        return self.loft([[(x, y, z) for y, z in poly] for x in (x0, x1)], mat, smooth=kw.pop("smooth", False), **kw)

    def blob(self, c, r, mat, sub=2, rough=0.15, freq=1.5, shade=None, flat=None, **kw):
        """Lumpy ellipsoid; `r` is a radius triple."""
        t = bmesh.new()
        bmesh.ops.create_icosphere(t, subdivisions=sub, radius=1.0)
        t.verts.index_update()
        off = V((self.r(0, 50), self.r(0, 50), self.r(0, 50)))
        c = V(c)
        vs = []
        for v in t.verts:
            d = v.co.normalized()
            k = 1 + rough * noise.noise(d * freq + off) * 1.6
            z = d.z * k
            if flat is not None and z < flat:
                z = flat + (z - flat) * 0.3
            vs.append(c + V((d.x * k * r[0], d.y * k * r[1], z * r[2])))
        fs = [tuple(v.index for v in f.verts) for f in t.faces]
        t.free()
        if shade is None:
            shade = lambda p, n: 0.68 + 0.32 * min(max((p.z - c.z) / r[2] * 0.6 + 0.5, 0), 1)  # noqa: E731
        kw.setdefault("crease", 180)
        kw.setdefault("uvf", lambda p, n: (p.x + p.z * 0.5, p.y + p.z * 0.7))
        return self.shell(vs, fs, mat, shade=shade, smooth=True, **kw)

    # ---- architecture -----------------------------------------------
    def window(self, x, z, w=1.0, h=1.3, trim="white", cols=2, rows=3, shutters=None, lit=False, box=False):
        """Window on the local +Y wall plane (y=0), centred at x, sill at z."""
        hw = w / 2
        g = "glow" if lit else "glass"
        self.box(x - hw, x + hw, -0.05, 0.03, z, z + h, g)
        if not lit:
            self.extrude([(x - hw, z + h), (x - hw, z + h * 0.45), (x + hw * 0.2, z + h)], 0.0, 0.036, "glass_lit", shade=0.8)
        t = 0.11
        self.box(x - hw - t, x - hw + 0.03, -0.05, 0.1, z, z + h, trim)
        self.box(x + hw - 0.03, x + hw + t, -0.05, 0.1, z, z + h, trim)
        self.box(x - hw - t - 0.05, x + hw + t + 0.05, -0.05, 0.15, z + h - 0.02, z + h + 0.14, trim)
        self.box(x - hw - t - 0.05, x + hw + t + 0.05, -0.05, 0.18, z - 0.1, z + 0.03, trim)
        for i in range(1, cols):
            cx = x - hw + w * i / cols
            self.box(cx - 0.03, cx + 0.03, 0, 0.07, z, z + h, trim)
        for i in range(1, rows):
            cz = z + h * i / rows
            self.box(x - hw, x + hw, 0, 0.065, cz - 0.025, cz + 0.025, trim)
        if shutters:
            sw = w * 0.45
            for s in (-1, 1):
                a = x + s * (hw + t + 0.02)
                self.box(a, a + s * sw, -0.02, 0.07, z, z + h, shutters)
                for q in (0.25, 0.75):
                    self.box(a + s * 0.05, a + s * (sw - 0.05), 0.05, 0.1, z + h * q - 0.04, z + h * q + 0.04, shutters, shade=0.8)
        if box:
            self.box(x - hw, x + hw, 0.1, 0.36, z - 0.32, z - 0.1, "wood")
            for i in range(4):
                fx = x - hw + w * (i + 0.5) / 4
                self.blob((fx, 0.24, z - 0.06), (0.16, 0.13, 0.12), "leaf" if i % 2 else "red", sub=1, rough=0.2)

    def door(self, x, z, w=1.05, h=2.15, col="green", trim="white", foot=-1.6, steps=True, hood=None, double=False):
        hw = w / 2
        self.box(x - hw, x + hw, -0.05, 0.05, z, z + h, col)
        leaves = [(-hw, 0), (0, hw)] if double else [(-hw, hw)]
        for a, b in leaves:
            for q0, q1 in ((0.1, 0.42), (0.52, 0.9)):
                self.box(x + a + 0.14, x + b - 0.14, 0.03, 0.08, z + h * q0, z + h * q1, col if (double or q0 < 0.5) else "glass", shade=0.82)
        self.cbox((x + (0.1 if double else hw - 0.14), 0.1, z + 1.0), (0.06, 0.08, 0.14), "gold")
        t = 0.13
        self.box(x - hw - t, x - hw, -0.05, 0.12, z, z + h, trim)
        self.box(x + hw, x + hw + t, -0.05, 0.12, z, z + h, trim)
        self.box(x - hw - t - 0.06, x + hw + t + 0.06, -0.05, 0.16, z + h, z + h + 0.18, trim)
        if hood:
            self.extrude_x([(-0.05, z + h + 0.75), (1.0, z + h + 0.3), (1.0, z + h + 0.2), (-0.05, z + h + 0.62)], x - hw - 0.4, x + hw + 0.4, hood)
            for s in (-1, 1):
                self.beam((x + s * (hw + 0.25), 0, z + h - 0.4), (x + s * (hw + 0.25), 0.8, z + h + 0.3), 0.1, 0.1, trim)
        if steps:
            self.stairs(x, z, w + 0.6, foot)

    def stairs(self, x, z, w, foot=-1.6, land=0.8, mat="Stone_Dry"):
        hw = w / 2
        self.box(x - hw, x + hw, -0.1, land, foot, z - 0.03, mat)
        n = int((z - foot) / 0.2)
        for i in range(1, n):
            top = z - 0.03 - i * 0.2
            self.box(x - hw + 0.1, x + hw - 0.1, land + (i - 1) * 0.3, land + i * 0.3, foot, top, mat, shade=0.95)
        end = land + (n - 1) * 0.3
        for s in (-1, 1):
            a = x + s * (hw - 0.12)
            b = x + s * (hw + 0.1)
            self.extrude_x([(land - 0.05, foot), (end, foot), (end, foot + 0.3), (land - 0.05, z + 0.12)], min(a, b), max(a, b), mat, shade=0.9)

    def gable(self, L, W, z0, z1, rise, wall, roof, over=0.5, gover=0.45, thick=0.18, trim="white", rafters=True, gwall=None, cross=False):
        """Gabled block: ridge along X over length L, span W across Y. Returns ridge z."""
        hl, hw = L / 2, W / 2
        zr = z1 + rise
        self.box(-hl, hl, -hw, hw, z0, z1, wall)
        self.extrude_x([(-hw, z1 - 0.01), (hw, z1 - 0.01), (0, zr)], -hl + 0.005, hl - 0.005, gwall or wall)
        self.roof(L, W, z1, rise, roof, over, gover, thick, trim, rafters, cross)
        return zr

    def roof(self, L, W, z1, rise, roof, over=0.5, gover=0.45, thick=0.18, trim="white", rafters=True, cross=False):
        hl, hw = L / 2, W / 2
        k = rise / hw
        zr = z1 + rise
        ye = hw + over
        ze = z1 - over * k
        x0, x1 = -hl - gover, hl + gover
        turf = roof == "Roof_Turf"
        if turf:
            # Board deck, then a pillowed sod blanket.
            for s in (-1, 1):
                self.extrude_x([(0, zr), (s * ye, ze), (s * ye, ze + 0.12), (0, zr + 0.12)], x0, x1, "Wood_Tar")
            nseg = max(4, int(L / 0.9))
            prof = [(-1, 0.0), (-0.97, 0.7), (-0.8, 1.0), (-0.4, 1.05), (0, 1.1), (0.4, 1.05), (0.8, 1.0), (0.97, 0.7), (1, 0.0), (0, -0.05)]
            rings = []
            for i in range(nseg + 1):
                x = x0 + 0.08 + (x1 - x0 - 0.16) * i / nseg
                endk = 0.6 if i in (0, nseg) else 1.0
                ring = []
                for u, t in prof:
                    y = u * (ye - 0.05)
                    zb = zr - abs(y) * k + 0.1
                    wob = 0.06 * math.sin(x * 1.7 + u * 4) + 0.04 * math.sin(x * 3.1 - u * 7)
                    ring.append((x, y, zb + t * (thick + wob) * endk))
                rings.append(ring)
            self.loft(rings, roof, crease=70, shade=lambda p, n: 0.8 + 0.2 * min(max((p.z - ze) / (rise + 0.5), 0), 1))
            for s in (-1, 1):
                self.tube([(x0, s * ye, ze + 0.2), (x1, s * ye, ze + 0.2)], 0.1, "Wood_Tar", sides=6)
            top = zr + thick + 0.1
        else:
            for s in (-1, 1):
                self.extrude_x([(0, zr), (s * ye, ze), (s * ye, ze + thick), (0, zr + thick)], x0, x1, roof)
            self.extrude_x([(-0.22, zr + thick - 0.22 * k - 0.02), (0.22, zr + thick - 0.22 * k - 0.02), (0, zr + thick + 0.1)], x0 - 0.02, x1 + 0.02, roof, shade=0.8)
            top = zr + thick
            if trim:
                for s in (-1, 1):
                    self.box(x0, x1, s * ye - 0.04, s * ye + 0.04, ze - 0.08, ze + thick * 0.6, trim)
        if trim:
            for x in (x0, x1):
                for s in (-1, 1):
                    ext = 0.45 if cross else 0.0
                    a = V((x, s * (ye + 0.05), ze + 0.02))
                    b = V((x, -s * ext, zr + 0.05 + ext * k + (0.1 if cross else 0)))
                    self.beam(a, b, 0.08, 0.26 if not turf else 0.34, trim)
        if rafters:
            n = max(3, int(L / 1.1))
            for i in range(n + 1):
                x = -hl + 0.2 + (L - 0.4) * i / n
                for s in (-1, 1):
                    self.beam((x, s * (hw - 0.1), z1 + 0.1 * k - 0.08), (x, s * (ye - 0.05), ze + 0.05 * k - 0.08), 0.09, 0.13, trim or "Wood_Tar", shade=0.85)
        return top

    def corners(self, L, W, z0, z1, trim="white", t=0.16):
        for sx in (-1, 1):
            for sy in (-1, 1):
                self.cbox((sx * (L / 2 - t / 2 + 0.04), sy * (W / 2 - t / 2 + 0.04), (z0 + z1) / 2), (t, t, z1 - z0), trim)

    def band(self, L, W, z, h=0.14, trim="white", out=0.05):
        self.box(-L / 2 - out, L / 2 + out, -W / 2 - out, W / 2 + out, z, z + h, trim)

    def plinth(self, L, W, top, foot=-1.6, mat="Stone_Dry", out=0.1):
        self.box(-L / 2 - out, L / 2 + out, -W / 2 - out, W / 2 + out, foot, top, mat, bevel=0.04)

    def side(self, L, W, which):
        """Frame on a wall of an L x W block: 'f' +Y, 'b' -Y, 'r' +X, 'l' -X. Local +Y points out."""
        return {
            "f": lambda: self.at(0, W / 2, 0, 0),
            "b": lambda: self.at(0, -W / 2, 0, 180),
            "r": lambda: self.at(L / 2, 0, 0, -90),
            "l": lambda: self.at(-L / 2, 0, 0, 90),
        }[which]()

    def chimney(self, x, y, z0, z1, w=0.7, mat="Plaster"):
        self.cbox((x, y, (z0 + z1) / 2), (w, w, z1 - z0), mat)
        self.cbox((x, y, z1), (w + 0.16, w + 0.16, 0.14), "Stone_Ashlar", bevel=0.03)
        self.cbox((x, y, z1 + 0.2), (w * 0.5, w * 0.5, 0.3), "dark")
        self.cbox((x, y, z1 + 0.38), (w + 0.1, w + 0.1, 0.06), "iron")

    def logs(self, L, W, z0, z1, r=0.15, mat="Wood_Log", ext=0.3):
        """Stacked notched log walls."""
        n = max(2, round((z1 - z0) / (r * 1.8)))
        st = (z1 - z0) / n
        hl, hw = L / 2, W / 2
        self.box(-hl + 0.05, hl - 0.05, -hw + 0.05, hw - 0.05, z0, z1, mat, shade=0.7)
        for i in range(n):
            z = z0 + st * (i + 0.5)
            for s in (-1, 1):
                e = ext + self.r(-0.04, 0.04)
                self.tube([(-hl - e, s * hw, z), (hl + e, s * hw, z)], r * 1.02, mat, sides=6, shade=self.r(0.85, 1.0), crease=80)
                z2 = min(z + st / 2, z1 - r * 0.6)
                self.tube([(s * hl, -hw - e, z2), (s * hl, hw + e, z2)], r * 1.02, mat, sides=6, shade=self.r(0.85, 1.0), crease=80)

    def finish(self, asset_id):
        custom = None
        if self.bent:
            self.bm.normal_update()
            custom = []
            for f in self.bm.faces:
                for lp in f.loops:
                    custom.append(self.bent.get(lp) or (lp.vert.normal.copy() if f.smooth else f.normal.copy()))
        else:
            bmesh.ops.triangulate(self.bm, faces=[f for f in self.bm.faces if len(f.verts) > 4])
        mesh = bpy.data.meshes.new(asset_id)
        self.bm.to_mesh(mesh)
        if custom:
            mesh.normals_split_custom_set(custom)
        self.bm.free()
        obj = bpy.data.objects.new(asset_id, mesh)
        bpy.context.collection.objects.link(obj)
        for m in self.mats:
            mesh.materials.append(material(m))
        mesh.color_attributes.active_color_index = 0
        mesh.color_attributes.render_color_index = 0
        return obj


# ---- export, manifest, preview ------------------------------------------
def export(obj, asset_id, kind, notes, script):
    tex_map = {MATS[m.name][0].split(".")[0]: MATS[m.name][0] for m in obj.data.materials}
    low = min(v.co.z for v in obj.data.vertices)
    st = export_and_verify_arch(obj, asset_id, tex_map, low)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    with open(path) as f:
        doc = json.load(f)
    for m in doc["materials"]:
        tint = MATS[m["name"]][1]
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [round(srgb_to_lin(c), 4) for c in hexf(tint)] + [1.0] if tint is not None else [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.9
    with open(path, "w") as f:
        json.dump(doc, f, indent=1)
        f.write("\n")
    return {
        "id": asset_id, "pack": "penguin-pass", "kind": kind,
        "path": f"res://assets/penguin-pass/models/{asset_id}.gltf", "license": "CC0-1.0",
        "triangles": st["triangles"], "height_m": st["height_m"], "footprint_radius_m": st["footprint_radius_m"],
        "origin_at_base": False, "lift_m": 0.0, "up_axis": "Y",
        "scale": "1 unit = 1 metre. The glTF node has no translation, rotation, or scale.",
        "material_count": len(st["surfaces"]), "mesh_count": 1, "alpha_cutout": False,
        "vertex_color": True, "vertex_color_use_as_albedo": True,
        "aabb_min_m": st["aabb_min_m"], "aabb_size_m": st["aabb_size_m"],
        "notes": f"{notes} tools/models/{script}.",
    }


def register(entries):
    with open(MANIFEST) as f:
        doc = json.load(f)
    new = {e["id"]: e for e in entries}
    doc["assets"] = [new.pop(a["id"], a) for a in doc["assets"]] + list(new.values())
    with open(MANIFEST, "w") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


def preview(objs, name, water=False, cols=4):
    """Contact sheet: one three-quarter view per object."""
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 16
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 480, 360
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("W")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.55, 0.7, 0.9, 1)
    bg.inputs[1].default_value = 0.9
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.0
    sun.rotation_euler = (math.radians(45), 0, math.radians(150))
    bpy.ops.mesh.primitive_plane_add(size=2000)
    g = bpy.context.active_object
    gm = bpy.data.materials.new("G")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.03, 0.12, 0.14, 1) if water else (0.12, 0.18, 0.06, 1)
    gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
    g.data.materials.append(gm)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.lens = 50
    sc.camera = cam
    tiles = []
    tmp = os.path.join(PREVIEW_DIR, f"_tmp_{name}.png")
    for o in objs:
        for p in objs:
            p.hide_render = p is not o
        co = np.array([v.co[:] for v in o.data.vertices])
        lo, hi = co.min(0), co.max(0)
        lo[2] = max(lo[2], 0)
        c = V(((lo + hi) / 2).tolist())
        rad = float(np.linalg.norm(hi - lo)) / 2
        d = V((0.62, 1.0, 0.38)).normalized()
        cam.location = c + d * rad * 3.1
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = tmp
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(tmp)
        tiles.append(np.array(im.pixels[:], dtype=np.float32).reshape(360, 480, 4))
        bpy.data.images.remove(im)
    os.remove(tmp)
    rows = math.ceil(len(tiles) / cols)
    sheet = np.ones((rows * 360, cols * 480, 4), dtype=np.float32)
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        r = rows - 1 - r
        sheet[r * 360:(r + 1) * 360, c * 480:(c + 1) * 480] = t
    out = bpy.data.images.new("_s", cols * 480, rows * 360, alpha=False)
    out.pixels.foreach_set(sheet.ravel())
    out.filepath_raw = os.path.join(PREVIEW_DIR, f"{name}.png")
    out.file_format = "PNG"
    out.save()


def run(models, script, sheet, water=False, cols=4):
    """models: [(asset_id, kind, notes, build_fn(kit))]. Pass ids after `--` to filter."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _cache.clear()
    ensure_textures()
    only = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    objs, entries = [], []
    for i, (aid, kind, notes, fn) in enumerate(models):
        if only and aid not in only:
            continue
        k = Kit(100 + i)
        fn(k)
        o = k.finish(aid)
        entries.append(export(o, aid, kind, notes, script))
        objs.append(o)
    register(entries)
    for e in entries:
        print("KIT", e["id"], e["triangles"], e["aabb_size_m"], e["material_count"])
    if not os.environ.get("NOPREVIEW"):
        preview(objs, sheet if not only else "_partial", water, min(cols, len(objs)))
