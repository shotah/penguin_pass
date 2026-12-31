# SPDX-License-Identifier: CC0-1.0
"""Harbour fishing boat (`pp_boat_fishing`) + shared `wood_coast_hull.png`.

Spec (`docs/courses/coast-kit.md`):
- Target height: 4.60 m to the masthead above Z = 0 waterline datum.
- Target footprint: 9.20 m length (Y, bow toward +Y -> glTF -Z), 3.10 m beam (X).
- Buried keel & hull continue to Z = -0.90 m below waterline datum (`origin_at_base: false`).
- Triangle budget: 2,000-8,000 tris.
- Parts: buried keel, straked working hull, raised sheer bow, transom stern, gunwale cap,
  foredeck & cockpit deck, thwarts, wheelhouse cabin with recessed coastal glass windows,
  roof overhang & brass/iron lantern, short working mast & boom stub, rudder, mooring bollards.
- Authors shared 512x512 seamless matte `wood_coast_hull.png`; reuses `wood_coast_weathered.png`,
  `glass_coast_lantern.png`, and `mat_forged_iron.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_boat_fishing.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_coast_pine_a import _fbm_grid, _write_png_atomic, clamp01, lerp

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_boat_fishing"
HULL_TEX = "wood_coast_hull.png"
WOOD_TEX = "wood_coast_weathered.png"
IRON_TEX = "mat_forged_iron.png"
GLASS_TEX = "glass_coast_lantern.png"
TEX_SIZE = 512

LENGTH_M = 9.20
BEAM_M = 3.10
HEIGHT_M = 4.60
KEEL_Z0 = -0.90
TRI_MIN = 2000
TRI_MAX = 8000

MAT_HULL = 0
MAT_HULL_TRIM = 1
MAT_WOOD = 2
MAT_CABIN = 3
MAT_IRON = 4
MAT_GLASS = 5


def ao_lin(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    """bmesh loop color layer is sRGB; keep every channel >= 0.60 sRGB (linear >= 0.31 > 0.27)."""
    v = max(0.62, min(1.0, v))
    return (
        max(0.59, clamp01(v - cool * 0.05 + warm * 0.03)),
        max(0.59, clamp01(v - cool * 0.015 + warm * 0.015)),
        max(0.59, clamp01(v + cool * 0.04 - warm * 0.02)),
        1.0,
    )


def ensure_hull_texture(out_dir: str, force: bool = False) -> str:
    """Author shared seamless 512x512 painted clinker hull planks `wood_coast_hull.png`."""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, HULL_TEX)
    if not force and os.path.isfile(path):
        print(f"reusing existing {path}")
        return path

    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    strakes = 8
    v_loc = (vv * strakes) % 1.0
    s_idx = np.floor(vv * strakes).astype(np.int32) % strakes
    rng = np.random.default_rng(8101)
    tone = rng.uniform(-0.045, 0.050, size=strakes).astype(np.float32)[s_idx]

    grain = _fbm_grid(n, 4, 18, 3, 8111)
    salt = _fbm_grid(n, 5, 5, 3, 8123)
    lap = np.clip(v_loc / 0.14, 0.0, 1.0)
    lap_shade = 0.72 + 0.28 * (lap * lap * (3.0 - 2.0 * lap))

    # Pale sun-bleached maritime hull white-cream so COLOR_0 can tint navy, red, or cream cleanly
    base = np.array([0.82, 0.80, 0.76], dtype=np.float32)
    rgb = base[None, None, :] * (lap_shade * (0.92 + 0.12 * grain + 0.06 * (salt - 0.5)) + tone)[:, :, None]
    rgb = np.clip(rgb, 0.24, 0.86)
    _write_png_atomic(path, rgb)
    return path


def _ensure_outward(faces: list[bmesh.types.BMFace]) -> None:
    vol6 = 0.0
    for f in faces:
        vs = f.verts
        p0 = vs[0].co
        for k in range(1, len(vs) - 1):
            vol6 += p0.dot(vs[k].co.cross(vs[k + 1].co))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()
    for f in faces:
        f.normal_update()


def _world_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    scale = 0.52 if mat_idx in (MAT_HULL, MAT_HULL_TRIM, MAT_CABIN) else 0.70
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def add_solid_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float,
    mat_idx: int,
    c_bot,
    c_top,
    per_face_uv: bool = False,
) -> None:
    co = [
        Vector((x0, y0, z0)), Vector((x1, y0, z0)), Vector((x1, y1, z0)), Vector((x0, y1, z0)),
        Vector((x0, y0, z1)), Vector((x1, y0, z1)), Vector((x1, y1, z1)), Vector((x0, y1, z1)),
    ]
    verts = [bm.verts.new(p) for p in co]
    specs = [
        [0, 3, 2, 1], [4, 5, 6, 7],
        [0, 1, 5, 4], [2, 3, 7, 6],
        [3, 0, 4, 7], [1, 2, 6, 5],
    ]
    faces = []
    for idxs in specs:
        f = bm.faces.new([verts[i] for i in idxs])
        f.material_index = mat_idx
        f.smooth = True
        faces.append(f)
    _ensure_outward(faces)
    unit_uv = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for f in faces:
        n = f.normal
        for idx_l, lp in enumerate(f.loops):
            lp[uv_layer].uv = unit_uv[idx_l % 4] if per_face_uv else _world_uv(lp.vert.co, n, mat_idx)
            lp[col_layer] = c_top if lp.vert.co.z >= 0.5 * (z0 + z1) else c_bot


def add_cylinder(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    segs: int,
    mat_idx: int,
    c0,
    c1,
) -> None:
    axis = p1 - p0
    if axis.length < 1e-6:
        return
    fwd = axis.normalized()
    ref = Vector((1.0, 0.0, 0.0)) if abs(fwd.x) < 0.9 else Vector((0.0, 1.0, 0.0))
    u = fwd.cross(ref).normalized()
    v = fwd.cross(u).normalized()
    ring0 = [bm.verts.new(p0 + (u * math.cos(i * math.tau / segs) + v * math.sin(i * math.tau / segs)) * r0) for i in range(segs)]
    ring1 = [bm.verts.new(p1 + (u * math.cos(i * math.tau / segs) + v * math.sin(i * math.tau / segs)) * r1) for i in range(segs)]
    faces = []
    for i in range(segs):
        j = (i + 1) % segs
        f = bm.faces.new([ring0[i], ring0[j], ring1[j], ring1[i]])
        f.material_index = mat_idx
        f.smooth = True
        faces.append(f)
    f_b = bm.faces.new(list(reversed(ring0)))
    f_b.material_index = mat_idx
    f_b.smooth = False
    faces.append(f_b)
    f_t = bm.faces.new(ring1)
    f_t.material_index = mat_idx
    f_t.smooth = False
    faces.append(f_t)
    _ensure_outward(faces)
    for f in faces:
        n = f.normal
        for lp in f.loops:
            lp[uv_layer].uv = _world_uv(lp.vert.co, n, mat_idx)
            t = clamp01((lp.vert.co - p0).dot(fwd) / axis.length)
            lp[col_layer] = tuple(lerp(c0[k], c1[k], t) for k in range(4))


def _hull_half_beam(s: float) -> float:
    """Half-beam along hull longitudinal parameter s in [0..1] (0=stern, 1=bow)."""
    if s < 0.15:
        return lerp(1.06, 1.42, s / 0.15)
    if s < 0.62:
        t = (s - 0.15) / 0.47
        return 1.42 + 0.13 * math.sin(t * math.pi)
    t = (s - 0.62) / 0.38
    return max(0.06, 1.42 * ((1.0 - t) ** 1.25))


def _hull_sheer_z(s: float) -> float:
    """Sheer line height above waterline datum Z = 0 (raised trawler bow)."""
    return 0.78 + 0.14 * ((1.0 - s) ** 2.0) + 0.56 * (s ** 2.2)


def add_trawler_hull(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Thick-walled closed working trawler hull with clinker-profiled sheer & buried keel."""
    n_len = 24
    half_l = LENGTH_M * 0.5  # 4.60 m (-4.60 stern to +4.60 bow)
    wall_t = 0.14

    # Cross-section stations from keel bottom (-0.90) around outer hull to sheer,
    # then down inner bulwark to cockpit deck and flat across!
    # We construct ONE closed manifold shell per longitudinal segment by lofting closed rings.
    outer_rings: list[list[bmesh.types.BMVert]] = []
    inner_rings: list[list[bmesh.types.BMVert]] = []
    station_ys: list[float] = []

    # 5 profile points from port sheer -> port chine -> keel -> stbd chine -> stbd sheer
    for i in range(n_len + 1):
        s = i / n_len
        y = -half_l + s * LENGTH_M
        station_ys.append(y)
        hb = _hull_half_beam(s)
        sz = _hull_sheer_z(s)
        chine_x = hb * 0.84
        chine_z = lerp(-0.18, 0.10, s ** 1.8)
        bilge_x = hb * 0.44
        bilge_z = lerp(-0.62, -0.35, s ** 2.2)
        keel_z = lerp(KEEL_Z0, -0.58, s ** 2.6)
        # Keep closed keel tip width >= 0.05 m for manifold robustness
        keel_x = max(0.04, hb * 0.06)

        pts_out = [
            Vector((-hb, y, sz)),
            Vector((-chine_x, y, chine_z)),
            Vector((-bilge_x, y, bilge_z)),
            Vector((-keel_x, y, keel_z)),
            Vector((keel_x, y, keel_z)),
            Vector((bilge_x, y, bilge_z)),
            Vector((chine_x, y, chine_z)),
            Vector((hb, y, sz)),
        ]
        # Inner cockpit/deck profile (solid deck at z=0.38..0.62 so hull is 100% closed & solid!)
        deck_z = 0.40 + 0.32 * (s ** 2.0)
        in_hb = max(0.02, hb - wall_t)
        pts_in = [
            Vector((in_hb, y, sz)),
            Vector((in_hb * 0.92, y, deck_z)),
            Vector((-in_hb * 0.92, y, deck_z)),
            Vector((-in_hb, y, sz)),
        ]
        ring = [bm.verts.new(p) for p in (pts_out + pts_in)]
        outer_rings.append(ring)

    n_ring = len(outer_rings[0])
    faces: list[bmesh.types.BMFace] = []
    for i in range(n_len):
        r0, r1 = outer_rings[i], outer_rings[i + 1]
        for k in range(n_ring):
            kn = (k + 1) % n_ring
            f = bm.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
            # Outer hull (k in 0..6): navy/red working hull; gunwale cap (7, 11) & deck (8..10): weathered wood
            if k in (0, 6):
                f.material_index = MAT_HULL_TRIM  # deep coastal hull top strake
            elif k in (1, 2, 3, 4, 5):
                f.material_index = MAT_HULL       # lower hull & anti-fouling red-oxide belly
            else:
                f.material_index = MAT_WOOD       # gunwale cap & cockpit plank deck
            f.smooth = True
            faces.append(f)

    # Close stern transom (i=0) and bow stem (i=n_len) cleanly
    f_stern = bm.faces.new(list(reversed(outer_rings[0])))
    f_stern.material_index = MAT_HULL_TRIM
    f_stern.smooth = False
    faces.append(f_stern)
    f_bow = bm.faces.new(outer_rings[-1])
    f_bow.material_index = MAT_HULL_TRIM
    f_bow.smooth = False
    faces.append(f_bow)

    _ensure_outward(faces)
    for f in faces:
        n = f.normal
        m = f.material_index
        for lp in f.loops:
            p = lp.vert.co
            lp[uv_layer].uv = _world_uv(p, n, m)
            if m == MAT_HULL:
                # Below waterline: terracotta anti-fouling; above: maritime harbour blue-slate (all sRGB >= 0.60)
                if p.z < 0.05:
                    lp[col_layer] = (0.86, 0.62, 0.60, 1.0)
                else:
                    lp[col_layer] = (0.62, 0.76, 0.86, 1.0)
            elif m == MAT_HULL_TRIM:
                # Crisp coastal white-cream upper sheer band
                lp[col_layer] = ao_lin(0.95, warm=0.06)
            else:
                lp[col_layer] = ao_lin(0.86, warm=0.08)

    # Heavy keel skeg & rudder hanging under stern (reaches exact KEEL_Z0 = -0.90 m)
    add_solid_box(bm, uv_layer, col_layer, -0.09, 0.09, -4.45, 3.60, KEEL_Z0, -0.45, MAT_HULL, (0.78, 0.60, 0.59, 1.0), (0.86, 0.64, 0.61, 1.0))
    add_solid_box(bm, uv_layer, col_layer, -0.06, 0.06, -4.60, -4.05, KEEL_Z0 + 0.05, 0.42, MAT_WOOD, ao_lin(0.60, cool=0.2), ao_lin(0.84, warm=0.1))

    # Gunwale rub-rails along both sides
    for i in range(n_len):
        s0, s1 = i / n_len, (i + 1) / n_len
        y0, y1 = station_ys[i], station_ys[i + 1]
        for side in (-1.0, 1.0):
            p0 = Vector((side * (_hull_half_beam(s0) + 0.02), y0, _hull_sheer_z(s0) - 0.05))
            p1 = Vector((side * (_hull_half_beam(s1) + 0.02), y1, _hull_sheer_z(s1) - 0.05))
            add_cylinder(bm, uv_layer, col_layer, p0, p1, 0.055, 0.055, 6, MAT_WOOD, ao_lin(0.76, warm=0.1), ao_lin(0.84, warm=0.1))


def add_wheelhouse_and_rig(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Working harbour wheelhouse cabin, recessed windows, short trawler mast & boom."""
    c_cab_lo = ao_lin(0.86, cool=0.06)
    c_cab_hi = ao_lin(0.98, warm=0.06)
    c_wood_lo = ao_lin(0.72, warm=0.08)
    c_wood_hi = ao_lin(0.92, warm=0.10)
    c_iron_lo = ao_lin(0.58, cool=0.20)
    c_iron_hi = ao_lin(0.82, cool=0.10)

    # Wheelhouse cabin (mid-forward: Y = -0.35..1.85, X = -0.96..0.96, Z = 0.44..2.42)
    cx0, cx1 = -0.96, 0.96
    cy0, cy1 = -0.35, 1.85
    cz0, cz1 = 0.44, 2.40
    # Lower cabin coaming box (0.44..1.42)
    add_solid_box(bm, uv_layer, col_layer, cx0, cx1, cy0, cy1, cz0, 1.42, MAT_CABIN, c_cab_lo, c_cab_hi)
    # Four corner window mullions (1.42..2.22)
    for px0, px1 in ((cx0, cx0 + 0.16), (cx1 - 0.16, cx1)):
        for py0, py1 in ((cy0, cy0 + 0.16), (cy1 - 0.16, cy1)):
            add_solid_box(bm, uv_layer, col_layer, px0, px1, py0, py1, 1.40, 2.24, MAT_CABIN, c_cab_lo, c_cab_hi)
    # Center front window mullion
    add_solid_box(bm, uv_layer, col_layer, -0.07, 0.07, cy1 - 0.16, cy1, 1.40, 2.24, MAT_CABIN, c_cab_lo, c_cab_hi)
    # Upper cabin header band (2.22..2.40)
    add_solid_box(bm, uv_layer, col_layer, cx0, cx1, cy0, cy1, 2.22, cz1, MAT_CABIN, c_cab_lo, c_cab_hi)
    # Glazed inner wheelhouse core (1.42..2.22)
    add_solid_box(
        bm, uv_layer, col_layer, cx0 + 0.08, cx1 - 0.08, cy0 + 0.08, cy1 - 0.08, 1.42, 2.22,
        MAT_GLASS, ao_lin(0.84), ao_lin(0.98), per_face_uv=True,
    )
    # Projecting weathered-timber wheelhouse roof slab & brow visor (Z = 2.38..2.56)
    add_solid_box(bm, uv_layer, col_layer, cx0 - 0.16, cx1 + 0.16, cy0 - 0.14, cy1 + 0.24, 2.38, 2.54, MAT_WOOD, c_wood_lo, c_wood_hi)
    # Cabin roof iron exhaust stack + navigation lamp box
    add_cylinder(bm, uv_layer, col_layer, Vector((0.46, 0.20, 2.52)), Vector((0.46, 0.20, 3.25)), 0.08, 0.07, 8, MAT_IRON, c_iron_lo, c_iron_hi)
    add_solid_box(bm, uv_layer, col_layer, -0.18, 0.18, 1.35, 1.72, 2.54, 2.86, MAT_IRON, c_iron_lo, c_iron_hi)
    add_solid_box(bm, uv_layer, col_layer, -0.14, 0.14, 1.40, 1.75, 2.60, 2.80, MAT_GLASS, ao_lin(0.90), ao_lin(1.00), per_face_uv=True)

    # Cockpit aft bench thwarts & wooden fish-crates in aft working deck
    add_solid_box(bm, uv_layer, col_layer, -1.06, 1.06, -3.55, -3.05, 0.56, 0.66, MAT_WOOD, c_wood_lo, c_wood_hi)
    add_solid_box(bm, uv_layer, col_layer, -1.16, -0.78, -2.50, -0.60, 0.54, 0.64, MAT_WOOD, c_wood_lo, c_wood_hi)
    add_solid_box(bm, uv_layer, col_layer, 0.78, 1.16, -2.50, -0.60, 0.54, 0.64, MAT_WOOD, c_wood_lo, c_wood_hi)
    # Fish boxes & coiled net crate on working deck
    add_solid_box(bm, uv_layer, col_layer, -0.58, 0.22, -2.20, -1.35, 0.42, 0.92, MAT_WOOD, c_wood_lo, c_wood_hi)
    add_solid_box(bm, uv_layer, col_layer, -0.25, 0.55, -1.25, -0.55, 0.42, 0.86, MAT_WOOD, c_wood_lo, c_wood_hi)

    # Foredeck winch & twin mooring cleats/bollards
    add_cylinder(bm, uv_layer, col_layer, Vector((0.0, 3.05, 0.72)), Vector((0.0, 3.05, 1.18)), 0.13, 0.10, 8, MAT_IRON, c_iron_lo, c_iron_hi)
    for bx, by, bz in ((-0.88, 2.30, 1.02), (0.88, 2.30, 1.02), (-1.12, -3.85, 0.88), (1.12, -3.85, 0.88)):
        add_cylinder(bm, uv_layer, col_layer, Vector((bx, by, bz - 0.12)), Vector((bx, by, bz + 0.18)), 0.06, 0.075, 6, MAT_IRON, c_iron_lo, c_iron_hi)

    # Short sturdy working trawler mast (Z = 0.50..4.60 m exact!) + boom stub + derrick cross-tree
    mast_y = 2.02
    add_cylinder(bm, uv_layer, col_layer, Vector((0.0, mast_y, 0.50)), Vector((0.0, mast_y, HEIGHT_M - 0.04)), 0.11, 0.065, 10, MAT_WOOD, c_wood_lo, c_wood_hi)
    # Masthead iron cap reaching exact HEIGHT_M = 4.60 m
    add_cylinder(bm, uv_layer, col_layer, Vector((0.0, mast_y, HEIGHT_M - 0.12)), Vector((0.0, mast_y, HEIGHT_M)), 0.085, 0.045, 8, MAT_IRON, c_iron_lo, c_iron_hi)
    # Cross-tree yardarm & aft cargo boom stub
    add_cylinder(bm, uv_layer, col_layer, Vector((-0.78, mast_y, 3.55)), Vector((0.78, mast_y, 3.55)), 0.045, 0.045, 6, MAT_WOOD, c_wood_lo, c_wood_hi)
    add_cylinder(bm, uv_layer, col_layer, Vector((0.0, mast_y, 2.75)), Vector((0.0, -1.65, 3.65)), 0.065, 0.048, 8, MAT_WOOD, c_wood_lo, c_wood_hi)
    # Heavy stay bars (readable thickness, never hair-thin wire)
    add_cylinder(bm, uv_layer, col_layer, Vector((0.0, mast_y, 4.15)), Vector((0.0, 4.28, 1.38)), 0.025, 0.025, 6, MAT_IRON, c_iron_lo, c_iron_hi)
    add_cylinder(bm, uv_layer, col_layer, Vector((0.0, mast_y, 4.05)), Vector((-1.32, 1.60, 1.05)), 0.024, 0.024, 6, MAT_IRON, c_iron_lo, c_iron_hi)
    add_cylinder(bm, uv_layer, col_layer, Vector((0.0, mast_y, 4.05)), Vector((1.32, 1.60, 1.05)), 0.024, 0.024, 6, MAT_IRON, c_iron_lo, c_iron_hi)

    # Interior hull timber ribs & cockpit gunwale stanchions (nautical framing detail)
    for ry in (-3.6, -2.9, -2.2, -1.5, -0.8):
        s_r = (ry + LENGTH_M * 0.5) / LENGTH_M
        hb = _hull_half_beam(s_r) - 0.16
        sz = _hull_sheer_z(s_r) - 0.04
        for side in (-1.0, 1.0):
            add_solid_box(bm, uv_layer, col_layer, side * hb - 0.04, side * hb + 0.04, ry - 0.04, ry + 0.04, 0.40, sz, MAT_WOOD, c_wood_lo, c_wood_hi)

    # Aft trawler net drum winch + twin stanchion frames
    add_cylinder(bm, uv_layer, col_layer, Vector((-0.78, -2.80, 0.92)), Vector((0.78, -2.80, 0.92)), 0.24, 0.24, 12, MAT_WOOD, c_wood_lo, c_wood_hi)
    for sx in (-0.84, 0.84):
        add_solid_box(bm, uv_layer, col_layer, sx - 0.06, sx + 0.06, -2.92, -2.68, 0.40, 1.18, MAT_IRON, c_iron_lo, c_iron_hi)

    # Cabin side handrails + hung tyre fenders along both flanks
    for side in (-1.0, 1.0):
        add_cylinder(bm, uv_layer, col_layer, Vector((side * 1.04, -0.15, 2.34)), Vector((side * 1.04, 1.65, 2.34)), 0.026, 0.026, 6, MAT_IRON, c_iron_lo, c_iron_hi)
        for fy in (-2.4, -0.4, 1.5):
            s_f = (fy + LENGTH_M * 0.5) / LENGTH_M
            fx = side * (_hull_half_beam(s_f) + 0.10)
            fz = _hull_sheer_z(s_f) - 0.30
            add_cylinder(bm, uv_layer, col_layer, Vector((fx, fy, fz - 0.22)), Vector((fx, fy, fz + 0.22)), 0.11, 0.11, 10, MAT_IRON, c_iron_lo, c_iron_hi)


def make_materials(hull_path: str) -> list[bpy.types.Material]:
    tex_map = {
        "hull": hull_path,
        "wood": os.path.join(TEX_DIR, WOOD_TEX),
        "iron": os.path.join(TEX_DIR, IRON_TEX),
        "glass": os.path.join(TEX_DIR, GLASS_TEX),
    }
    for k, p in tex_map.items():
        assert os.path.isfile(p), f"missing texture {k}: {p}"

    defs = [
        ("Coast_BoatHull", "hull", 0.78, 0.0),
        ("Coast_BoatTrim", "hull", 0.80, 0.0),
        ("Coast_WeatheredWood", "wood", 0.82, 0.0),
        ("Coast_BoatCabin", "hull", 0.82, 0.0),
        ("Coast_ForgedIron", "iron", 0.50, 0.68),
        ("Coast_LanternGlass", "glass", 0.26, 0.0),
    ]
    mats = []
    for name, key, rough, metal in defs:
        mat = bpy.data.materials.new(name=name)
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(tex_map[key], check_existing=True)
        img.colorspace_settings.name = "sRGB"
        img.reload()
        tex.image = img
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Col"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(vc.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def build_fishing_boat(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    add_trawler_hull(bm, uv_layer, col_layer)
    add_wheelhouse_and_rig(bm, uv_layer, col_layer)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for mat in mats:
        mesh.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = True

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(44.0)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def export_and_verify(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = ((img.get("name") or "") + " " + old).lower()
        if "iron" in raw:
            fname = IRON_TEX
        elif "glass" in raw or "lantern" in raw:
            fname = GLASS_TEX
        elif "weathered" in raw:
            fname = WOOD_TEX
        else:
            fname = HULL_TEX
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mname = mat.get("name", "")
        if "Iron" in mname:
            pbr["roughnessFactor"] = 0.50
            pbr["metallicFactor"] = 0.68
        elif "Glass" in mname:
            pbr["roughnessFactor"] = 0.26
            pbr["metallicFactor"] = 0.0
        else:
            pbr["roughnessFactor"] = 0.80
            pbr["metallicFactor"] = 0.0
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    mn = [math.inf] * 3
    mx = [-math.inf] * 3
    tris = 0
    min_c0 = math.inf
    max_r = 0.0
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs and "COLOR_1" not in attrs
        p_acc = doc["accessors"][attrs["POSITION"]]
        p_bv = doc["bufferViews"][p_acc["bufferView"]]
        st = p_bv.get("byteOffset", 0) + p_acc.get("byteOffset", 0)
        stride = p_bv.get("byteStride") or 12
        for i in range(p_acc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, st + i * stride)
            mn = [min(mn[k], v) for k, v in enumerate((x, y, z))]
            mx = [max(mx[k], v) for k, v in enumerate((x, y, z))]
            max_r = max(max_r, math.hypot(x, z))
        c_acc = doc["accessors"][attrs["COLOR_0"]]
        c_bv = doc["bufferViews"][c_acc["bufferView"]]
        cs = c_bv.get("byteOffset", 0) + c_acc.get("byteOffset", 0)
        comps = 4 if c_acc["type"] == "VEC4" else 3
        ctype = c_acc["componentType"]
        fmt, div, bsz = {5123: ("H", 65535.0, 2), 5126: ("f", 1.0, 4), 5121: ("B", 255.0, 1)}[ctype]
        cstride = c_bv.get("byteStride") or (comps * bsz)
        for i in range(c_acc["count"]):
            vals = struct.unpack_from(f"<{comps}{fmt}", blob, cs + i * cstride)
            min_c0 = min(min_c0, vals[0] / div, vals[1] / div, vals[2] / div)
        tris += doc["accessors"][prim["indices"]]["count"] // 3

    assert TRI_MIN <= tris <= TRI_MAX, f"{ASSET_ID}: tris={tris} outside [{TRI_MIN}..{TRI_MAX}]"
    assert min_c0 >= 0.27, f"{ASSET_ID}: COLOR_0 linear min {min_c0:.4f} < 0.27"
    assert abs(mn[1] - KEEL_Z0) <= 0.04, f"{ASSET_ID}: min_y={mn[1]:.3f}"
    assert abs(mx[1] - HEIGHT_M) <= 0.06, f"{ASSET_ID}: max_y={mx[1]:.3f}"
    stats = {
        "id": ASSET_ID,
        "triangles": tris,
        "height_m": round(mx[1] - mn[1], 3),
        "above_ground_m": round(mx[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mn],
        "aabb_size_m": [round(mx[k] - mn[k], 3) for k in range(3)],
        "min_color0_lin": round(min_c0, 3),
    }
    print(f"VERIFIED {ASSET_ID}: {json.dumps(stats)}")
    return stats


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    hull_path = ensure_hull_texture(TEX_DIR, force="--regen-tex" in sys.argv)
    mats = make_materials(hull_path)
    obj = build_fishing_boat(mats)
    export_and_verify(obj)
    print("PP_BOAT_FISHING_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
