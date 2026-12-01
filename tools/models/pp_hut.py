# SPDX-License-Identifier: CC0-1.0
"""Small alpine refuge hut beside the road.

Stone walls on a stepped plinth, recessed timber door with Z-brace and doorstep,
mullioned windows with shutters, open overhanging shingle gable roof with
exposed timber purlins, and a corbelled stone chimney.

Origin at ground centre, lowest stone Z = 0.
Blender +Y (glTF -Z) is the front door wall (faces the road in-game).
Blender +X (glTF +X) is the approaching gable end (faces the oncoming rider).

Run:
  flatpak run org.blender.Blender --background --python tools/models/pp_hut.py
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# Main stone wall outer footprint (metres).
X0, X1 = -2.10, 2.10
Y0, Y1 = -1.65, 1.65
WALL = 0.36
XI0, XI1 = X0 + WALL, X1 - WALL
YI0, YI1 = Y0 + WALL, Y1 - WALL

# Stepped stone foundation plinth (1 stone course tall).
PLINTH_H = 0.32
PLINTH_OUT = 0.05

# Roof geometry: steep alpine gable, open overhang past the stone walls.
RIDGE_Y = 0.0
RIDGE_Z = 4.26
ROOF_SLOPE = 0.90
ROOF_DZ = 0.20  # vertical slab thickness (~0.149 m perpendicular)
OVERHANG_X = 0.44
OVERHANG_Y = 0.34
EX0, EX1 = X0 - OVERHANG_X, X1 + OVERHANG_X
EY0, EY1 = Y0 - OVERHANG_Y, Y1 + OVERHANG_Y


def roof_top_z(y: float) -> float:
    return RIDGE_Z - ROOF_SLOPE * abs(y - RIDGE_Y)


def roof_bot_z(y: float) -> float:
    return roof_top_z(y) - ROOF_DZ


# Top of the stone side walls meets the underside of the roof slab cleanly.
WALL_TOP = roof_bot_z(Y1)

# Doorway on front (+Y) wall, slightly left of centre to pair with a front window.
DOOR_W = 1.02
DOOR_X0 = -1.16
DOOR_X1 = DOOR_X0 + DOOR_W
STEP_H = 0.14
DOOR_TOP = 2.02

# Front (+Y) window, right of the door with generous pier for open shutters.
FWIN_X0, FWIN_X1 = 0.58, 1.28
FWIN_Z0, FWIN_Z1 = 1.12, 1.90

# Back (-Y) window, centred.
BWIN_X0, BWIN_X1 = -0.34, 0.34
BWIN_Z0, BWIN_Z1 = 1.18, 1.88

# Approaching gable (+X) main window, centred in Y.
SWIN_Y0, SWIN_Y1 = -0.38, 0.38
SWIN_Z0, SWIN_Z1 = 1.08, 1.92

# Stone block dimensions matching bridge_stone.png (4x4 atlas).
BLOCK_W = 0.55
BLOCK_H = 0.32

MAT_STONE = 0
MAT_ROOF = 1
MAT_TIMBER = 2
MAT_WINDOW = 3

STONE_TEX = os.path.join(TEX_DIR, "bridge_stone.png")


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def _hash2(a: int, b: int) -> float:
    v = math.sin(a * 127.1 + b * 311.7) * 43758.5453123
    return v - math.floor(v)


def paint(name: str, width: int, height: int, pixel) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(name, width, height, alpha=False)
    buf = [0.0] * (width * height * 4)
    for y in range(height):
        for x in range(width):
            c = pixel(x / width, y / height, x, y)
            i = (y * width + x) * 4
            buf[i : i + 4] = (c[0], c[1], c[2], 1.0)
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, name)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path}")
    return path


def paint_roof() -> str:
    """Seamlessly tileable weathered alpine larch/cedar wood shingles (512x512)."""
    rows = 8
    cols = 8

    def pixel(u: float, v: float, _x: int, _y: int) -> tuple[float, float, float]:
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        # Stagger alternate shingle courses by half a shake plus subtle jitter.
        u_shift = (u + (0.5 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_shift * cols) % cols
        u_loc = (u_shift * cols) % 1.0

        h_tone = _hash2(col, row)
        h_warm = _hash2(col + 19, row + 7)
        h_moss = _hash2(col + 41, row + 23)

        # Weathered dark alpine cedar/larch shingles (distinct from warmer oak trim).
        base_r = 0.26 + 0.10 * h_tone + 0.035 * h_warm
        base_g = 0.14 + 0.055 * h_tone + 0.02 * h_warm
        base_b = 0.085 + 0.035 * h_tone

        # Vertical wood grain along the slope (v).
        grain = (
            0.55 * math.sin(u_loc * 26.0 + h_tone * 9.0 + math.sin(v_loc * 6.0) * 0.6)
            + 0.45 * math.sin(u_loc * 58.0 + h_warm * 17.0)
        )
        grain_f = 0.91 + 0.11 * (0.5 + 0.5 * grain)

        # Horizontal overlap shadow at the butt edge (v_loc near 0) and sunlit bevel.
        if v_loc < 0.09:
            shade = 0.42 + 0.30 * (v_loc / 0.09)
        elif v_loc < 0.16:
            # Slight bright bevel right above the course shadow.
            shade = 1.08 - 0.08 * ((v_loc - 0.09) / 0.07)
        else:
            # Gentle gradient darkening slightly toward the upper lap.
            shade = 1.02 - 0.18 * ((v_loc - 0.16) / 0.84)

        # Vertical gap between adjacent shakes.
        gap = min(u_loc, 1.0 - u_loc)
        if gap < 0.035:
            shade *= 0.45 + 0.45 * (gap / 0.035)

        r = base_r * grain_f * shade
        g = base_g * grain_f * shade
        b = base_b * grain_f * shade

        # Subtle alpine lichen / moss tint on a few shingle butts.
        if h_moss > 0.72 and v_loc < 0.32:
            m = (1.0 - v_loc / 0.32) * (h_moss - 0.72) * 1.35
            m = max(0.0, min(0.38, m))
            r = r * (1.0 - m) + 0.18 * m
            g = g * (1.0 - m) + 0.24 * m
            b = b * (1.0 - m) + 0.13 * m

        return (max(0.05, min(0.65, r)), max(0.04, min(0.50, g)), max(0.03, min(0.38, b)))

    return paint("hut_roof.png", 512, 512, pixel)


def paint_timber() -> str:
    """Seamlessly tileable warm weathered alpine timber planks (512x512).

    Saved as hut_door.png (reused for door, frames, shutters, purlins, fascia).
    Planks run vertically along V, 6 planks across U.
    """
    planks = 6

    def pixel(u: float, v: float, _x: int, _y: int) -> tuple[float, float, float]:
        plank = int(u * planks) % planks
        u_loc = (u * planks) % 1.0
        h1 = _hash2(plank, 3)
        h2 = _hash2(plank + 11, 17)

        # Warm weathered alpine oak matching bridge_plank.png family, slightly brighter than roof.
        r = 0.40 + 0.10 * h1
        g = 0.24 + 0.065 * h1 + 0.015 * h2
        b = 0.115 + 0.035 * h1

        # Fine grain running along V.
        wave = math.sin(v * 2.0 * math.pi * 2.0 + h2 * 6.28) * 0.25
        g1 = math.sin((u_loc * 18.0 + wave) * math.pi + h1 * 12.0)
        g2 = math.sin((u_loc * 42.0 - wave * 0.5) * math.pi + h2 * 19.0)
        grain = 0.89 + 0.14 * (0.5 + 0.3 * g1 + 0.2 * g2)

        # Occasional subtle wood knot (periodic in V).
        kv = (v - (0.2 + 0.6 * h2)) % 1.0
        if kv > 0.5:
            kv -= 1.0
        ku = u_loc - (0.35 + 0.30 * h1)
        knot = math.exp(-(ku * ku) / 0.008 - (kv * kv) / 0.0035)

        # Crisp bevelled plank seam.
        edge = min(u_loc, 1.0 - u_loc)
        if edge < 0.045:
            seam = 0.38 + 0.35 * (edge / 0.045)
        elif edge < 0.10:
            seam = 0.82 + 0.18 * ((edge - 0.045) / 0.055)
        else:
            seam = 1.0

        # Subtle weather darkening along V (periodic).
        weather = 0.94 + 0.06 * math.sin(v * 2.0 * math.pi + h1 * 6.28)

        scale = grain * seam * weather * (1.0 - 0.28 * knot)
        return (
            max(0.06, min(0.65, r * scale)),
            max(0.04, min(0.50, g * scale)),
            max(0.02, min(0.35, b * scale)),
        )

    return paint("hut_door.png", 512, 512, pixel)


def paint_window() -> str:
    """Stylized alpine glass pane (256x256): cool slate-blue with sky reflection
    and soft warm hearth undertone so it reads as glass without specular."""

    def pixel(u: float, v: float, _x: int, _y: int) -> tuple[float, float, float]:
        # Cool alpine glass base with warm hearth glow toward lower centre.
        warm = math.exp(-((u - 0.5) ** 2) / 0.22 - ((v - 0.26) ** 2) / 0.17)
        r = 0.14 + 0.42 * warm + 0.06 * v
        g = 0.21 + 0.29 * warm + 0.09 * v
        b = 0.29 + 0.06 * warm + 0.12 * v

        # Soft diagonal pale-sky reflection bands (upper-left to mid-right).
        diag = u * 0.85 + v * 0.65
        streak1 = math.exp(-((diag - 0.92) ** 2) / 0.009)
        streak2 = math.exp(-((diag - 1.16) ** 2) / 0.0035) * 0.65
        refl = max(0.0, min(1.0, (streak1 + streak2) * (0.40 + 0.60 * v)))
        r = r * (1.0 - 0.50 * refl) + 0.72 * (0.50 * refl)
        g = g * (1.0 - 0.50 * refl) + 0.80 * (0.50 * refl)
        b = b * (1.0 - 0.50 * refl) + 0.88 * (0.50 * refl)

        # Darken frame perimeter slightly for recessed ambient occlusion.
        edge = min(u, 1.0 - u, v, 1.0 - v)
        ao = 0.55 + 0.45 * min(1.0, edge / 0.11)
        return (
            max(0.04, min(0.82, r * ao)),
            max(0.05, min(0.84, g * ao)),
            max(0.07, min(0.88, b * ao)),
        )

    return paint("hut_window.png", 256, 256, pixel)


def _face_normal(pts) -> Vector:
    a = Vector(pts[1]) - Vector(pts[0])
    b = Vector(pts[2]) - Vector(pts[0])
    n = a.cross(b)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def stone_uv(normal: Vector, p) -> tuple[float, float]:
    """Uniform world-aligned stone UVs matching bridge_stone.png (4x4 blocks).

    Every wall, gable, plinth, and chimney face gets identical 0.55 m x 0.32 m
    stones and continuous running courses with zero per-box offset resets.
    """
    ax, ay, az = abs(normal.x), abs(normal.y), abs(normal.z)
    if az >= ax and az >= ay:
        return (p[0] / (BLOCK_W * 4.0), p[1] / (BLOCK_W * 4.0))
    if ay >= ax:
        return (p[0] / (BLOCK_W * 4.0), p[2] / (BLOCK_H * 4.0))
    return (p[1] / (BLOCK_W * 4.0), p[2] / (BLOCK_H * 4.0))


def roof_uv(p) -> tuple[float, float]:
    """True-scale slope UVs along the roof pitch (zero diagonal shear)."""
    # Distance up the slope from the eave line so shingle butts face downslope.
    slope_cos = 1.0 / math.sqrt(1.0 + ROOF_SLOPE * ROOF_SLOPE)
    slope_s = (EY1 - abs(p[1] - RIDGE_Y)) / slope_cos
    return (p[0] / 1.9, slope_s / 1.9)


def timber_box_uv(normal: Vector, p, origin, size, grain_axis: str = "auto") -> tuple[float, float]:
    """Orientation-aware timber UVs so plank grain always runs along the board."""
    sx, sy, sz = size
    ax, ay, az = abs(normal.x), abs(normal.y), abs(normal.z)
    if grain_axis == "auto":
        # Grain runs along the longest dimension of the piece.
        if sz >= sx and sz >= sy:
            grain_axis = "z"
        elif sx >= sy:
            grain_axis = "x"
        else:
            grain_axis = "y"

    # Local coordinates relative to box origin keep planks centred on doors/shutters.
    lx = p[0] - origin[0]
    ly = p[1] - origin[1]
    lz = p[2] - origin[2]

    if grain_axis == "z":
        across = lx if ay >= ax else ly
        along = lz
    elif grain_axis == "x":
        across = lz if ay >= az else ly
        along = lx
    else:
        across = lz if ax >= az else lx
        along = ly

    # Scale: ~0.18 m per plank across U (6 planks per 1.08 m), 1.4 m per V repeat.
    return (across / 1.08, along / 1.4)


def add_face(bm, uv, corners, material: int, expected_normal, uv_fn) -> None:
    """Create one outward-facing polygon; flips winding if needed to match expected_normal."""
    pts = list(corners)
    exp = Vector(expected_normal)
    if _face_normal(pts).dot(exp) < 0.0:
        pts.reverse()
    verts = [bm.verts.new(p) for p in pts]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.material_index = material
    n = _face_normal(pts)
    for loop, p in zip(face.loops, pts):
        loop[uv].uv = uv_fn(n, p)


def add_box(
    bm,
    uv,
    origin: tuple[float, float, float],
    size: tuple[float, float, float],
    material: int,
    grain_axis: str = "auto",
) -> None:
    """Axis-aligned box with true outward CCW winding on all 6 faces."""
    x0, y0, z0 = origin
    sx, sy, sz = size
    if sx <= 1e-6 or sy <= 1e-6 or sz <= 1e-6:
        return
    corners = [
        (x0, y0, z0),
        (x0 + sx, y0, z0),
        (x0 + sx, y0 + sy, z0),
        (x0, y0 + sy, z0),
        (x0, y0, z0 + sz),
        (x0 + sx, y0, z0 + sz),
        (x0 + sx, y0 + sy, z0 + sz),
        (x0, y0 + sy, z0 + sz),
    ]
    verts = [bm.verts.new(c) for c in corners]
    # All 6 faces wound CCW looking from OUTSIDE the box.
    faces = (
        ((0, 3, 2, 1), Vector((0.0, 0.0, -1.0))),
        ((4, 5, 6, 7), Vector((0.0, 0.0, 1.0))),
        ((0, 1, 5, 4), Vector((0.0, -1.0, 0.0))),
        ((1, 2, 6, 5), Vector((1.0, 0.0, 0.0))),
        ((2, 3, 7, 6), Vector((0.0, 1.0, 0.0))),
        ((3, 0, 4, 7), Vector((-1.0, 0.0, 0.0))),
    )
    for (a, b, c, d), n in faces:
        try:
            face = bm.faces.new((verts[a], verts[b], verts[c], verts[d]))
        except ValueError:
            continue
        face.material_index = material
        pts = [corners[i] for i in (a, b, c, d)]
        for loop, p in zip(face.loops, pts):
            if material == MAT_STONE:
                loop[uv].uv = stone_uv(n, p)
            elif material == MAT_ROOF:
                loop[uv].uv = roof_uv(p)
            elif material == MAT_TIMBER:
                loop[uv].uv = timber_box_uv(n, p, origin, size, grain_axis)
            else:
                # Window glass box: map front/back or left/right to (0..1, 0..1).
                if abs(n.y) >= abs(n.x):
                    loop[uv].uv = ((p[0] - x0) / sx, (p[2] - z0) / sz)
                else:
                    loop[uv].uv = ((p[1] - y0) / sy, (p[2] - z0) / sz)


def add_plinth_and_walls(bm, uv) -> None:
    """Stepped stone plinth, doorstep, and four stone walls with clean openings."""
    px0, px1 = X0 - PLINTH_OUT, X1 + PLINTH_OUT
    py0, py1 = Y0 - PLINTH_OUT, Y1 + PLINTH_OUT

    # Stepped plinth (Z = 0..PLINTH_H), split cleanly around the doorway.
    add_box(bm, uv, (px0, py0, 0.0), (px1 - px0, YI0 - py0, PLINTH_H), MAT_STONE)
    add_box(bm, uv, (px0, YI0, 0.0), (XI0 - px0, YI1 - YI0, PLINTH_H), MAT_STONE)
    add_box(bm, uv, (XI1, YI0, 0.0), (px1 - XI1, YI1 - YI0, PLINTH_H), MAT_STONE)
    add_box(bm, uv, (px0, YI1, 0.0), (DOOR_X0 - px0, py1 - YI1, PLINTH_H), MAT_STONE)
    add_box(bm, uv, (DOOR_X1, YI1, 0.0), (px1 - DOOR_X1, py1 - YI1, PLINTH_H), MAT_STONE)

    # Door threshold and projecting stone doorstep.
    add_box(bm, uv, (DOOR_X0, YI1, 0.0), (DOOR_W, Y1 - YI1, STEP_H), MAT_STONE)
    add_box(
        bm,
        uv,
        (DOOR_X0 - 0.14, Y1, 0.0),
        (DOOR_W + 0.28, 0.44, STEP_H),
        MAT_STONE,
    )

    # Back wall (-Y) with centred back window.
    add_box(bm, uv, (X0, Y0, PLINTH_H), (BWIN_X0 - X0, WALL, WALL_TOP - PLINTH_H), MAT_STONE)
    add_box(bm, uv, (BWIN_X1, Y0, PLINTH_H), (X1 - BWIN_X1, WALL, WALL_TOP - PLINTH_H), MAT_STONE)
    add_box(
        bm,
        uv,
        (BWIN_X0, Y0, PLINTH_H),
        (BWIN_X1 - BWIN_X0, WALL, BWIN_Z0 - PLINTH_H),
        MAT_STONE,
    )
    add_box(
        bm,
        uv,
        (BWIN_X0, Y0, BWIN_Z1),
        (BWIN_X1 - BWIN_X0, WALL, WALL_TOP - BWIN_Z1),
        MAT_STONE,
    )

    # Far left wall (-X), solid masonry.
    add_box(bm, uv, (X0, YI0, PLINTH_H), (WALL, YI1 - YI0, WALL_TOP - PLINTH_H), MAT_STONE)

    # Front wall (+Y) with doorway and front window.
    add_box(bm, uv, (X0, YI1, PLINTH_H), (DOOR_X0 - X0, WALL, WALL_TOP - PLINTH_H), MAT_STONE)
    add_box(
        bm,
        uv,
        (DOOR_X0, YI1, DOOR_TOP),
        (DOOR_W, WALL, WALL_TOP - DOOR_TOP),
        MAT_STONE,
    )
    add_box(
        bm,
        uv,
        (DOOR_X1, YI1, PLINTH_H),
        (FWIN_X0 - DOOR_X1, WALL, WALL_TOP - PLINTH_H),
        MAT_STONE,
    )
    add_box(
        bm,
        uv,
        (FWIN_X0, YI1, PLINTH_H),
        (FWIN_X1 - FWIN_X0, WALL, FWIN_Z0 - PLINTH_H),
        MAT_STONE,
    )
    add_box(
        bm,
        uv,
        (FWIN_X0, YI1, FWIN_Z1),
        (FWIN_X1 - FWIN_X0, WALL, WALL_TOP - FWIN_Z1),
        MAT_STONE,
    )
    add_box(bm, uv, (FWIN_X1, YI1, PLINTH_H), (X1 - FWIN_X1, WALL, WALL_TOP - PLINTH_H), MAT_STONE)

    # Approaching right wall (+X) with main side window.
    add_box(bm, uv, (XI1, YI0, PLINTH_H), (WALL, SWIN_Y0 - YI0, WALL_TOP - PLINTH_H), MAT_STONE)
    add_box(bm, uv, (XI1, SWIN_Y1, PLINTH_H), (WALL, YI1 - SWIN_Y1, WALL_TOP - PLINTH_H), MAT_STONE)
    add_box(
        bm,
        uv,
        (XI1, SWIN_Y0, PLINTH_H),
        (WALL, SWIN_Y1 - SWIN_Y0, SWIN_Z0 - PLINTH_H),
        MAT_STONE,
    )
    add_box(
        bm,
        uv,
        (XI1, SWIN_Y0, SWIN_Z1),
        (WALL, SWIN_Y1 - SWIN_Y0, WALL_TOP - SWIN_Z1),
        MAT_STONE,
    )


def add_gable_walls(bm, uv) -> None:
    """Two recessed stone gable prisms (X0..XI0 and XI1..X1) tucked cleanly
    inside the roof slab thickness so nothing pokes through the roof."""
    peak_z = roof_bot_z(RIDGE_Y) + 0.04
    for xa, xb in ((X0, XI0), (XI1, X1)):
        # Outer (-X on left, +X on right) and inner triangle faces.
        add_face(
            bm,
            uv,
            ((xa, Y0, WALL_TOP), (xa, Y1, WALL_TOP), (xa, RIDGE_Y, peak_z)),
            MAT_STONE,
            (-1.0, 0.0, 0.0),
            stone_uv,
        )
        add_face(
            bm,
            uv,
            ((xb, Y0, WALL_TOP), (xb, Y1, WALL_TOP), (xb, RIDGE_Y, peak_z)),
            MAT_STONE,
            (1.0, 0.0, 0.0),
            stone_uv,
        )
        # Sloped top caps (tucked inside roof slab) and base closure.
        add_face(
            bm,
            uv,
            ((xa, Y0, WALL_TOP), (xb, Y0, WALL_TOP), (xb, RIDGE_Y, peak_z), (xa, RIDGE_Y, peak_z)),
            MAT_STONE,
            (0.0, -1.0, 1.0),
            stone_uv,
        )
        add_face(
            bm,
            uv,
            ((xa, Y1, WALL_TOP), (xb, Y1, WALL_TOP), (xb, RIDGE_Y, peak_z), (xa, RIDGE_Y, peak_z)),
            MAT_STONE,
            (0.0, 1.0, 1.0),
            stone_uv,
        )
        add_face(
            bm,
            uv,
            ((xa, Y0, WALL_TOP), (xb, Y0, WALL_TOP), (xb, Y1, WALL_TOP), (xa, Y1, WALL_TOP)),
            MAT_STONE,
            (0.0, 0.0, -1.0),
            stone_uv,
        )


def add_door(bm, uv) -> None:
    """Recessed alpine plank door with timber frame, heavy lintel, and Z-brace."""
    frame_w = 0.07
    frame_d = 0.22
    y_in = Y1 - 0.19

    # Left and right jambs.
    add_box(bm, uv, (DOOR_X0, y_in, STEP_H), (frame_w, frame_d, DOOR_TOP - STEP_H), MAT_TIMBER, "z")
    add_box(
        bm,
        uv,
        (DOOR_X1 - frame_w, y_in, STEP_H),
        (frame_w, frame_d, DOOR_TOP - STEP_H),
        MAT_TIMBER,
        "z",
    )
    # Sturdy timber lintel sitting flush at DOOR_TOP and embedded into masonry.
    add_box(
        bm,
        uv,
        (DOOR_X0 - 0.16, y_in, DOOR_TOP),
        (DOOR_W + 0.32, frame_d + 0.03, 0.16),
        MAT_TIMBER,
        "x",
    )

    # Recessed door leaf (vertical planks).
    leaf_x0 = DOOR_X0 + frame_w
    leaf_w = DOOR_W - 2.0 * frame_w
    leaf_y0 = Y1 - 0.16
    leaf_t = 0.055
    leaf_h = DOOR_TOP - STEP_H - 0.02
    add_box(bm, uv, (leaf_x0, leaf_y0, STEP_H), (leaf_w, leaf_t, leaf_h), MAT_TIMBER, "z")

    # Top and bottom horizontal battens + wooden handle/latch bar (embedded 5 mm into leaf).
    batten_y = leaf_y0 + leaf_t - 0.005
    batten_t = 0.037
    for bz in (STEP_H + 0.18, STEP_H + leaf_h - 0.30):
        add_box(
            bm,
            uv,
            (leaf_x0 + 0.04, batten_y, bz),
            (leaf_w - 0.08, batten_t, 0.11),
            MAT_TIMBER,
            "x",
        )
    # Pull handle on the latch side (embedded 5 mm into leaf).
    add_box(
        bm,
        uv,
        (leaf_x0 + leaf_w - 0.15, batten_y, STEP_H + 0.84),
        (0.055, 0.060, 0.24),
        MAT_TIMBER,
        "z",
    )


def add_window(
    bm,
    uv,
    axis: str,
    outer_coord: float,
    sign: float,
    u0: float,
    u1: float,
    z0: float,
    z1: float,
    shutters: bool = True,
) -> None:
    """Recessed 2x2 mullioned alpine window with frame, sill, lintel, and optional shutters.

    axis='y' places the window on a front/back wall (u = X, outer_coord = Y0 or Y1).
    axis='x' places the window on a left/right wall (u = Y, outer_coord = X0 or X1).
    sign is +1.0 for +Y/+X outward walls, -1.0 for -Y/-X outward walls.
    """
    w = u1 - u0
    h = z1 - z0
    frame_w = 0.055
    muntin = 0.036

    def box_wall(ua: float, ub: float, d_in: float, d_out: float, za: float, zb: float, mat: int, gaxis: str):
        """d_in is distance inward from outer_coord; d_out is protrusion outward."""
        if sign > 0:
            da, db = outer_coord - d_in, outer_coord + d_out
        else:
            da, db = outer_coord - d_out, outer_coord + d_in
        if axis == "y":
            origin = (ua, da, za)
            size = (ub - ua, db - da, zb - za)
            ga = gaxis
        else:
            origin = (da, ua, za)
            size = (db - da, ub - ua, zb - za)
            ga = {"x": "y", "y": "x", "z": "z", "auto": "auto"}[gaxis]
        add_box(bm, uv, origin, size, mat, ga)

    # Recessed glass pane.
    box_wall(u0 + frame_w * 0.5, u1 - frame_w * 0.5, 0.18, -0.14, z0 + frame_w * 0.5, z1 - frame_w * 0.5, MAT_WINDOW, "auto")

    # Side jambs & top/bottom frame inside opening.
    box_wall(u0, u0 + frame_w, 0.19, 0.025, z0, z1, MAT_TIMBER, "z")
    box_wall(u1 - frame_w, u1, 0.19, 0.025, z0, z1, MAT_TIMBER, "z")
    box_wall(u0 + frame_w, u1 - frame_w, 0.19, 0.025, z1 - frame_w, z1, MAT_TIMBER, "x")
    box_wall(u0 + frame_w, u1 - frame_w, 0.19, 0.025, z0, z0 + frame_w, MAT_TIMBER, "x")

    # Projecting timber sill and sturdy header lintel.
    box_wall(u0 - 0.06, u1 + 0.06, 0.14, 0.085, z0 - 0.065, z0 + 0.01, MAT_TIMBER, "x")
    box_wall(u0 - 0.10, u1 + 0.10, 0.14, 0.055, z1, z1 + 0.11, MAT_TIMBER, "x")

    # 2x2 cross muntins right in front of the glass pane.
    umid = 0.5 * (u0 + u1)
    zmid = 0.5 * (z0 + z1)
    box_wall(umid - muntin * 0.5, umid + muntin * 0.5, 0.145, -0.105, z0 + frame_w, z1 - frame_w, MAT_TIMBER, "z")
    box_wall(u0 + frame_w, u1 - frame_w, 0.145, -0.105, zmid - muntin * 0.5, zmid + muntin * 0.5, MAT_TIMBER, "x")

    if shutters:
        sh_w = w * 0.44
        gap = 0.03
        # Left and right open shutters lying against the outer masonry wall.
        for su0, su1 in ((u0 - gap - sh_w, u0 - gap), (u1 + gap, u1 + gap + sh_w)):
            box_wall(su0, su1, -0.005, 0.04, z0 + 0.01, z1 - 0.01, MAT_TIMBER, "z")
            # Horizontal shutter battens embedded 4 mm into shutter (no coplanar back face).
            for bz in (z0 + 0.11, z1 - 0.18):
                box_wall(su0 + 0.02, su1 - 0.02, -0.036, 0.062, bz, bz + 0.07, MAT_TIMBER, "x")


def add_loft_window(bm, uv, outer_x: float, sign: float) -> None:
    """Small framed gable loft window mounted cleanly on the stone gable triangle."""
    w = 0.46
    h = 0.48
    u0, u1 = RIDGE_Y - w * 0.5, RIDGE_Y + w * 0.5
    z0, z1 = WALL_TOP + 0.24, WALL_TOP + 0.24 + h
    frame = 0.05
    muntin = 0.032

    def box_x(ya: float, yb: float, d_out0: float, d_out1: float, za: float, zb: float, mat: int, ga: str):
        if sign > 0:
            xa, xb = outer_x + d_out0, outer_x + d_out1
        else:
            xa, xb = outer_x - d_out1, outer_x - d_out0
        add_box(bm, uv, (xa, ya, za), (xb - xa, yb - ya, zb - za), mat, ga)

    # Glass backing sitting slightly proud of the stone gable (zero z-fighting).
    box_x(u0 + frame * 0.5, u1 - frame * 0.5, 0.006, 0.028, z0 + frame * 0.5, z1 - frame * 0.5, MAT_WINDOW, "auto")
    # Outer timber casing.
    box_x(u0, u0 + frame, -0.02, 0.055, z0, z1, MAT_TIMBER, "z")
    box_x(u1 - frame, u1, -0.02, 0.055, z0, z1, MAT_TIMBER, "z")
    box_x(u0, u1, -0.02, 0.055, z1 - frame, z1, MAT_TIMBER, "y")
    box_x(u0 - 0.04, u1 + 0.04, -0.02, 0.075, z0 - 0.045, z0 + 0.02, MAT_TIMBER, "y")
    # 2x2 cross muntins.
    ymid = 0.5 * (u0 + u1)
    zmid = 0.5 * (z0 + z1)
    box_x(ymid - muntin * 0.5, ymid + muntin * 0.5, 0.025, 0.052, z0 + frame, z1 - frame, MAT_TIMBER, "z")
    box_x(u0 + frame, u1 - frame, 0.025, 0.052, zmid - muntin * 0.5, zmid + muntin * 0.5, MAT_TIMBER, "y")


def add_roof(bm, uv) -> None:
    """Open overhanging pitched shingle roof with timber soffits, bargeboards,
    eave fascia, ridge cap, and exposed alpine purlins."""
    zt_r = roof_top_z(RIDGE_Y)
    zb_r = roof_bot_z(RIDGE_Y)
    zt_f = roof_top_z(EY1)
    zb_f = roof_bot_z(EY1)
    zt_b = roof_top_z(EY0)
    zb_b = roof_bot_z(EY0)

    def roof_uv_wrap(_n, p):
        return roof_uv(p)

    def soffit_uv(n, p):
        return timber_box_uv(n, p, (EX0, EY0, zb_f), (EX1 - EX0, EY1 - EY0, zt_r - zb_f), "x")

    # Outer shingle roof slopes (+Y front and -Y back).
    add_face(
        bm,
        uv,
        ((EX0, EY1, zt_f), (EX1, EY1, zt_f), (EX1, RIDGE_Y, zt_r), (EX0, RIDGE_Y, zt_r)),
        MAT_ROOF,
        (0.0, ROOF_SLOPE, 1.0),
        roof_uv_wrap,
    )
    add_face(
        bm,
        uv,
        ((EX1, EY0, zt_b), (EX0, EY0, zt_b), (EX0, RIDGE_Y, zt_r), (EX1, RIDGE_Y, zt_r)),
        MAT_ROOF,
        (0.0, -ROOF_SLOPE, 1.0),
        roof_uv_wrap,
    )

    # Timber underside soffits (open under the overhang so gable walls show).
    add_face(
        bm,
        uv,
        ((EX0, RIDGE_Y, zb_r), (EX1, RIDGE_Y, zb_r), (EX1, EY1, zb_f), (EX0, EY1, zb_f)),
        MAT_TIMBER,
        (0.0, -ROOF_SLOPE, -1.0),
        soffit_uv,
    )
    add_face(
        bm,
        uv,
        ((EX1, RIDGE_Y, zb_r), (EX0, RIDGE_Y, zb_r), (EX0, EY0, zb_b), (EX1, EY0, zb_b)),
        MAT_TIMBER,
        (0.0, ROOF_SLOPE, -1.0),
        soffit_uv,
    )

    # Front and back eave fascia boards closing the slab thickness cleanly.
    add_box(bm, uv, (EX0, EY1 - 0.02, zb_f - 0.02), (EX1 - EX0, 0.05, ROOF_DZ + 0.02), MAT_TIMBER, "x")
    add_box(bm, uv, (EX0, EY0 - 0.03, zb_b - 0.02), (EX1 - EX0, 0.05, ROOF_DZ + 0.02), MAT_TIMBER, "x")

    # Left and right gable bargeboards (rake trim closing ONLY the slab thickness,
    # leaving the space beneath open to reveal the stone gable walls).
    barge_t = 0.06
    barge_drop = 0.04
    for bx0, bx1 in ((EX0 - 0.02, EX0 - 0.02 + barge_t), (EX1 + 0.02 - barge_t, EX1 + 0.02)):
        for y_eave, zt_e, zb_e, n_slope in (
            (EY1, zt_f, zb_f - barge_drop, (0.0, ROOF_SLOPE, 1.0)),
            (EY0, zt_b, zb_b - barge_drop, (0.0, -ROOF_SLOPE, 1.0)),
        ):
            zb_rp = zb_r - barge_drop
            # Outer & inner vertical rake faces.
            add_face(
                bm,
                uv,
                ((bx0, y_eave, zb_e), (bx0, y_eave, zt_e), (bx0, RIDGE_Y, zt_r), (bx0, RIDGE_Y, zb_rp)),
                MAT_TIMBER,
                (-1.0, 0.0, 0.0),
                soffit_uv,
            )
            add_face(
                bm,
                uv,
                ((bx1, y_eave, zb_e), (bx1, y_eave, zt_e), (bx1, RIDGE_Y, zt_r), (bx1, RIDGE_Y, zb_rp)),
                MAT_TIMBER,
                (1.0, 0.0, 0.0),
                soffit_uv,
            )
            # Top & bottom edges of the bargeboard.
            add_face(
                bm,
                uv,
                ((bx0, y_eave, zt_e), (bx1, y_eave, zt_e), (bx1, RIDGE_Y, zt_r), (bx0, RIDGE_Y, zt_r)),
                MAT_TIMBER,
                n_slope,
                soffit_uv,
            )
            add_face(
                bm,
                uv,
                ((bx0, y_eave, zb_e), (bx1, y_eave, zb_e), (bx1, RIDGE_Y, zb_rp), (bx0, RIDGE_Y, zb_rp)),
                MAT_TIMBER,
                (-n_slope[0], -n_slope[1], -n_slope[2]),
                soffit_uv,
            )
            # Eave end cap of the bargeboard.
            ny_end = 1.0 if y_eave > RIDGE_Y else -1.0
            add_face(
                bm,
                uv,
                ((bx0, y_eave, zb_e), (bx1, y_eave, zb_e), (bx1, y_eave, zt_e), (bx0, y_eave, zt_e)),
                MAT_TIMBER,
                (0.0, ny_end, 0.0),
                soffit_uv,
            )

    # Peaked timber ridge cap running cleanly along the apex.
    cap_x0, cap_x1 = EX0 - 0.03, EX1 + 0.03
    cap_hw = 0.13
    cap_top = zt_r + 0.08
    cap_side_z = roof_top_z(cap_hw) - 0.01
    add_face(
        bm,
        uv,
        ((cap_x0, cap_hw, cap_side_z), (cap_x1, cap_hw, cap_side_z), (cap_x1, RIDGE_Y, cap_top), (cap_x0, RIDGE_Y, cap_top)),
        MAT_TIMBER,
        (0.0, 1.0, 1.0),
        soffit_uv,
    )
    add_face(
        bm,
        uv,
        ((cap_x1, -cap_hw, cap_side_z), (cap_x0, -cap_hw, cap_side_z), (cap_x0, RIDGE_Y, cap_top), (cap_x1, RIDGE_Y, cap_top)),
        MAT_TIMBER,
        (0.0, -1.0, 1.0),
        soffit_uv,
    )
    for cx_end, nx_end in ((cap_x0, -1.0), (cap_x1, 1.0)):
        add_face(
            bm,
            uv,
            ((cx_end, -cap_hw, cap_side_z), (cx_end, cap_hw, cap_side_z), (cx_end, RIDGE_Y, cap_top)),
            MAT_TIMBER,
            (nx_end, 0.0, 0.0),
            soffit_uv,
        )

    # Exposed alpine timber purlins & ridge beam projecting slightly past the bargeboards.
    # Ridge beam under the apex.
    add_box(bm, uv, (EX0 - 0.08, RIDGE_Y - 0.08, zb_r - 0.17), (EX1 - EX0 + 0.16, 0.16, 0.19), MAT_TIMBER, "x")
    # Mid-slope purlins on front and back slopes.
    for py in (-0.90, 0.90):
        pz = roof_bot_z(py) - 0.13
        add_box(bm, uv, (EX0 - 0.06, py - 0.065, pz), (EX1 - EX0 + 0.12, 0.13, 0.15), MAT_TIMBER, "x")
    # Wall-plate eave beams resting atop front/back walls and projecting past gables.
    for py in (Y0 + 0.02, Y1 - 0.15):
        add_box(bm, uv, (EX0 - 0.04, py, WALL_TOP - 0.11), (EX1 - EX0 + 0.08, 0.13, 0.13), MAT_TIMBER, "x")


def add_chimney(bm, uv) -> None:
    """Corbelled stone chimney on the back slope with a recessed flue throat."""
    cx = -1.22
    cy = -0.88
    shaft = 0.62
    collar = 0.72
    cap1 = 0.72
    cap2 = 0.78
    z_base = 2.55
    z_shaft_top = RIDGE_Z + 0.26
    z_cap1_h = 0.10
    z_cap2_h = 0.11
    rim = 0.16

    # Wider flashing collar where the chimney pierces the roof slope.
    add_box(
        bm,
        uv,
        (cx - collar * 0.5, cy - collar * 0.5, 2.85),
        (collar, collar, 0.75),
        MAT_STONE,
    )
    # Main chimney shaft.
    add_box(
        bm,
        uv,
        (cx - shaft * 0.5, cy - shaft * 0.5, z_base),
        (shaft, shaft, z_shaft_top - z_base),
        MAT_STONE,
    )
    # Lower corbelled cap course.
    add_box(
        bm,
        uv,
        (cx - cap1 * 0.5, cy - cap1 * 0.5, z_shaft_top),
        (cap1, cap1, z_cap1_h),
        MAT_STONE,
    )
    # Upper cap built as 4 rim walls around a recessed flue throat.
    z_rim0 = z_shaft_top + z_cap1_h
    x_a, x_b = cx - cap2 * 0.5, cx + cap2 * 0.5
    y_a, y_b = cy - cap2 * 0.5, cy + cap2 * 0.5
    add_box(bm, uv, (x_a, y_a, z_rim0), (cap2, rim, z_cap2_h), MAT_STONE)
    add_box(bm, uv, (x_a, y_b - rim, z_rim0), (cap2, rim, z_cap2_h), MAT_STONE)
    add_box(bm, uv, (x_a, y_a + rim, z_rim0), (rim, cap2 - 2.0 * rim, z_cap2_h), MAT_STONE)
    add_box(bm, uv, (x_b - rim, y_a + rim, z_rim0), (rim, cap2 - 2.0 * rim, z_cap2_h), MAT_STONE)


def build() -> bpy.types.Object:
    clear_scene()
    mesh = bpy.data.meshes.new("pp_hut")
    obj = bpy.data.objects.new("pp_hut", mesh)
    bpy.context.collection.objects.link(obj)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    add_plinth_and_walls(bm, uv)
    add_gable_walls(bm, uv)
    add_door(bm, uv)
    # Front (+Y) window beside the door, with open alpine shutters.
    add_window(bm, uv, "y", Y1, 1.0, FWIN_X0, FWIN_X1, FWIN_Z0, FWIN_Z1, shutters=True)
    # Back (-Y) window, framed without shutters.
    add_window(bm, uv, "y", Y0, -1.0, BWIN_X0, BWIN_X1, BWIN_Z0, BWIN_Z1, shutters=False)
    # Approaching gable (+X) main window with shutters (faces oncoming rider).
    add_window(bm, uv, "x", X1, 1.0, SWIN_Y0, SWIN_Y1, SWIN_Z0, SWIN_Z1, shutters=True)
    # Gable attic loft windows on both stone gable triangles.
    add_loft_window(bm, uv, X1, 1.0)
    add_loft_window(bm, uv, X0, -1.0)
    add_roof(bm, uv)
    add_chimney(bm, uv)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    for attr_name in [attr.name for attr in mesh.color_attributes]:
        mesh.color_attributes.remove(mesh.color_attributes[attr_name])
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    print(f"triangles={tris}")
    return obj


def make_material(name: str, image_path: str, roughness: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
    tex.image.reload()
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, "pp_hut.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_all_vertex_colors=False,
        export_vertex_color="NONE",
    )
    try:
        ret = bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_vertex_color", None)
        ret = bpy.ops.export_scene.gltf(**kw)
    if ret != {"FINISHED"}:
        print(f"export warning {ret}", file=sys.stderr)
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name") or old or "bridge_stone.png").lower()
        if "roof" in raw:
            name = "hut_roof.png"
        elif "window" in raw:
            name = "hut_window.png"
        elif "door" in raw or "timber" in raw:
            name = "hut_door.png"
        else:
            name = "bridge_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    rough = {"Stone": 0.88, "Roof": 0.82, "Timber": 0.78, "Window": 0.45}
    for mat in doc.get("materials", []):
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["roughnessFactor"] = rough.get(mat.get("name"), 0.82)
    for prim in doc["meshes"][0]["primitives"]:
        prim["attributes"].pop("COLOR_0", None)
        prim["attributes"].pop("COLOR_1", None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def _read_accessor(doc: dict, blob: bytes, index: int):
    accessors = doc["accessors"]
    views = doc["bufferViews"]
    acc = accessors[index]
    bv = views[acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride") or (12 if acc["type"] == "VEC3" else 4)
    out = []
    for i in range(acc["count"]):
        if acc["type"] == "VEC3" and acc["componentType"] == 5126:
            out.append(struct.unpack_from("<3f", blob, start + i * stride))
        elif acc["type"] == "SCALAR" and acc["componentType"] == 5123:
            out.append(struct.unpack_from("<H", blob, start + i * 2)[0])
        elif acc["type"] == "SCALAR" and acc["componentType"] == 5125:
            out.append(struct.unpack_from("<I", blob, start + i * 4)[0])
    return out


def gltf_bounds(path: str) -> tuple[list[float], list[float], int, dict[str, int]]:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    tris = 0
    per_mat: dict[str, int] = {}
    for prim in doc["meshes"][0]["primitives"]:
        acc = accessors[prim["attributes"]["POSITION"]]
        bv = views[acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = bv.get("byteStride", 12)
        for i in range(acc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, start + i * stride)
            for axis, value in enumerate((x, y, z)):
                mins[axis] = min(mins[axis], value)
                maxs[axis] = max(maxs[axis], value)
        count = accessors[prim["indices"]]["count"] // 3
        tris += count
        mname = doc["materials"][prim["material"]]["name"]
        per_mat[mname] = count
    size = [maxs[i] - mins[i] for i in range(3)]
    return [round(v, 3) for v in mins], [round(v, 3) for v in size], tris, per_mat


def check_normals(path: str) -> tuple[bool, str]:
    """Verify outward normals in glTF Y-up space:
    Blender +Y (door wall) -> glTF -Z; Blender -Y (back wall) -> glTF +Z;
    Blender +X (approaching gable) -> glTF +X; Blender +Z (up) -> glTF +Y.
    """
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    def tri_centroid(i0, i1, i2, positions):
        p0, p1, p2 = positions[i0], positions[i1], positions[i2]
        return (
            (p0[0] + p1[0] + p2[0]) / 3,
            (p0[1] + p1[1] + p2[1]) / 3,
            (p0[2] + p1[2] + p2[2]) / 3,
        )

    def face_normal(i0: int, i1: int, i2: int, positions) -> Vector:
        a = Vector(positions[i1]) - Vector(positions[i0])
        b = Vector(positions[i2]) - Vector(positions[i0])
        n = a.cross(b)
        return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 0.0))

    def check_group(name: str, mat_filter: str | None, pred, axis: int, sign: float) -> tuple[bool, str]:
        acc = Vector((0.0, 0.0, 0.0))
        hits = 0
        wrong = 0
        for prim in doc["meshes"][0]["primitives"]:
            mname = doc["materials"][prim["material"]]["name"]
            if mat_filter is not None and mname != mat_filter:
                continue
            positions = _read_accessor(doc, blob, prim["attributes"]["POSITION"])
            indices = _read_accessor(doc, blob, prim["indices"])
            for t in range(len(indices) // 3):
                i0, i1, i2 = indices[t * 3], indices[t * 3 + 1], indices[t * 3 + 2]
                c = tri_centroid(i0, i1, i2, positions)
                if not pred(c):
                    continue
                fn = face_normal(i0, i1, i2, positions)
                if abs(fn[axis]) < 0.5:
                    continue
                if fn[axis] * sign > 0.5:
                    acc += fn
                    hits += 1
                else:
                    wrong += 1
        if hits == 0 or wrong > 0:
            return False, f"{name} FAIL (hits={hits}, wrong={wrong})"
        avg = acc / hits
        return True, f"{name} ok ({hits} tris, avg={tuple(round(x, 2) for x in avg)})"

    checks = [
        # Front door wall at Blender Y = +1.65 -> glTF Z = -1.65, outward -Z.
        check_group("door_wall", "Stone", lambda c: abs(c[2] - (-Y1)) < 0.02 and 0.4 < c[1] < 2.2, axis=2, sign=-1.0),
        # Back wall at Blender Y = -1.65 -> glTF Z = +1.65, outward +Z.
        check_group("back_wall", "Stone", lambda c: abs(c[2] - (-Y0)) < 0.02 and 0.4 < c[1] < 2.2, axis=2, sign=1.0),
        # Approaching gable (+X) at glTF X = +2.10, outward +X.
        check_group("right_gable", "Stone", lambda c: abs(c[0] - X1) < 0.02 and 0.4 < c[1] < 3.6, axis=0, sign=1.0),
        # Far gable (-X) at glTF X = -2.10, outward -X.
        check_group("left_gable", "Stone", lambda c: abs(c[0] - X0) < 0.02 and 0.4 < c[1] < 3.6, axis=0, sign=-1.0),
        # Roof outer slopes point UP (+Y in glTF).
        check_group("roof_top", "Roof", lambda c: c[1] > 2.1, axis=1, sign=1.0),
        # Door leaf outer face (Blender y = Y1 - 0.105 -> glTF z = -1.545) faces outward (-Z).
        check_group(
            "door_leaf",
            "Timber",
            lambda c: DOOR_X0 + 0.08 < c[0] < DOOR_X1 - 0.08
            and abs(c[2] - (-(Y1 - 0.105))) < 0.002
            and 0.3 < c[1] < 1.9,
            axis=2,
            sign=-1.0,
        ),
    ]
    ok = all(item[0] for item in checks)
    return ok, "; ".join(item[1] for item in checks)


def render_view(obj, out_path: str) -> None:
    """Four 3/4 turns in one frame, left to right:
    1) Front-right 3/4 (approaching rider's view: +X gable + +Y door)
    2) Front-left 3/4 (+Y door + -X gable + chimney)
    3) Back-left 3/4 (-Y back + chimney + -X gable)
    4) Back-right 3/4 (-Y back + +X gable)
    """
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    pitch = 7.4
    # Camera sits on -Y looking toward +Y, so rotation=180 shows +Y (door) directly.
    # +142 deg shows front (+Y) + approaching gable (+X) in front-right 3/4.
    turns = (142.0, 222.0, 312.0, 42.0)
    copies: list[bpy.types.Object] = []
    for index, degrees in enumerate(turns):
        dup = obj.copy()
        dup.name = f"pp_hut_view_{index}"
        bpy.context.collection.objects.link(dup)
        dup.location.x = (index - 1.5) * pitch
        dup.rotation_euler.z = math.radians(degrees)
        copies.append(dup)
    obj.hide_render = True
    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in copies:
        for vert in dup.data.vertices:
            world = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, world.x), min(mn.y, world.y), min(mn.z, world.z)
            mx.x, mx.y, mx.z = max(mx.x, world.x), max(mx.y, world.y), max(mx.z, world.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 620
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    world = scene.world or bpy.data.worlds.new("Preview")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.58, 0.66, 0.75, 1.0)
        bg.inputs[1].default_value = 0.90

    # Key morning sun from front-left-above so camera-facing walls are clearly lit.
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.6
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(52), 0.0, math.radians(-32))

    # Soft front fill light on the camera side (-Y) so overhangs and recesses read.
    bpy.ops.object.light_add(type="AREA", location=(0.0, -12.0, 5.5))
    fill = bpy.context.active_object
    fill.data.energy = 420.0
    fill.data.size = 16.0
    fill.rotation_euler = (math.radians(72), 0.0, 0.0)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.08
    height = span.z * 1.38
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    # Camera on -Y looking toward +Y at a gentle ~16 deg elevation so eaves,
    # purlins, stone gable walls, door recess, and windows all read clearly.
    cam.location = centre + Vector((0.0, -(span.y * 0.5 + 18.0), span.z * 0.55))
    forward = (centre - cam.location).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    cam.data.clip_start = 0.05
    cam.data.clip_end = 80.0
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def main() -> int:
    if not os.path.isfile(STONE_TEX):
        print(f"missing {STONE_TEX}", file=sys.stderr)
        return 1
    roof = paint_roof()
    timber = paint_timber()
    window = paint_window()
    stone = STONE_TEX
    obj = build()
    obj.data.materials.append(make_material("Stone", stone, 0.88))
    obj.data.materials.append(make_material("Roof", roof, 0.82))
    obj.data.materials.append(make_material("Timber", timber, 0.78))
    obj.data.materials.append(make_material("Window", window, 0.45))
    path = export_gltf(obj)
    ok, norm_msg = check_normals(path)
    if not ok:
        print(f"NORMAL CHECK FAILED: {norm_msg}", file=sys.stderr)
        return 2
    print(f"NORMAL CHECK: {norm_msg}")
    mins, size, tris, per_mat = gltf_bounds(path)
    height = size[1]
    footprint = round(max(abs(mins[0]), abs(mins[0] + size[0]), abs(mins[2]), abs(mins[2] + size[2])), 3)
    print(
        f"pp_hut tris={tris} per_mat={per_mat} aabb_min={mins} aabb_size={size} "
        f"height_m={height} footprint_radius={footprint}"
    )
    render_view(obj, os.path.join(PREVIEW_DIR, "pp_hut.png"))
    print("PP_HUT_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
