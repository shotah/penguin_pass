# SPDX-License-Identifier: CC0-1.0
"""Modular alpine avalanche gallery & rock tunnel architecture kit.

Exports three seamless road-aligned overhead structures to
`godot/assets/penguin-pass/models/` (GLTF_SEPARATE, shared existing textures,
zero new PNGs) and renders a 4-panel contact sheet at
`tools/models/previews/pp_gallery.png`:

1. `pp_avalanche_gallery_bay` (8.0 m tile along Blender Y = -4..+4 m):
   Swiss/Italian *galerie paravalanches* snowshed anchored into a left-side
   (-X) mountain cliff with a heavy battered stone retaining wall, sloped
   overhanging stone-and-timber roof (weathered larch rafters underneath +
   sculpted granite scree & snow-dusted talus cap on top), and two chamfered
   open-air valley colonnade pillars (+X) framing 3.15 m sunlit windows above
   a low stone parapet curb. Rotating 180 deg around Y in Godot cleanly flips
   the open valley colonnade to the left side.

2. `pp_rock_tunnel_bay` (8.0 m tile along Blender Y = -4..+4 m):
   Smooth-vaulted alpine stone ashlar barrel tunnel (X = -4.25..+4.25 m,
   crown Z = +6.30 m) with projecting stone rib arches every 4 m, raised side
   drainage curbs, recessed wrought-iron & warm glowing amber wall lanterns,
   and a compact 0.85 m thick solid outer stone masonry casing tucked cleanly
   underneath the real alpine mountain terrain.

3. `pp_rock_tunnel_portal` (4.0 m carved entrance/exit collar along Y = -2..+2 m):
   Monumental cut-stone alpine tunnel portal with projecting radial voussoir
   ring, proud keystone crest plaque (Z = +8.80 m), heavy stone cornice and
   parapet headwall collar burying back to Y = -2.0 m into the real hillside,
   battered retaining cheeks, and +/-8.2 m stepped ashlar wing-walls framing
   and sealing the cut terrain portal hole cleanly on left, right, and top.

Dimensional contract (Blender Z-up -> glTF Y-up, road forward = +Y -> -Z):
- Road deck: Z = 0.0 m (`origin_at_base: false`, `lift_m: 0.0`).
- Deep buried foundation skirts: Z = -3.0 m on all walls, pillars, and wing
  footings so structures never float on steep mountain shelves or banked curves.
- Clear roadway & chase-camera envelope: X = -4.20..+4.20 m, Z >= +5.65 m.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_gallery.py" -- --export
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

# Shared dimensional contract
BAY_LEN = 8.0
BAY_HALF = BAY_LEN * 0.5  # 4.0 m
PORTAL_LEN = 4.0
PORTAL_HALF = PORTAL_LEN * 0.5  # 2.0 m
SKIRT_Z = -3.0

# Clear passage envelope (clears 6 m asphalt + shoulders + chase camera)
GAL_CLEAR_X = 4.25
TUN_CLEAR_X = 4.25
TUN_SPRING_Z = 2.65
TUN_CROWN_Z = 6.30

# Material indices
MAT_STONE = 0
MAT_TIMBER = 1
MAT_ROCK = 2
MAT_LANTERN = 3

# Calibrated Stylized Alpine Travel-Poster sRGB colours
COL_STONE_HI = (0.86, 0.85, 0.81)
COL_STONE_MID = (0.74, 0.74, 0.71)
COL_STONE_DK = (0.56, 0.57, 0.56)
COL_STONE_BASE = (0.44, 0.45, 0.45)
COL_CONCRETE = (0.79, 0.78, 0.74)
COL_CONCRETE_DK = (0.62, 0.62, 0.60)
COL_KEYSTONE = (0.91, 0.89, 0.83)

COL_TIMBER_HI = (0.86, 0.76, 0.62)
COL_TIMBER_DK = (0.64, 0.54, 0.42)

COL_ROCK_HI = (0.94, 0.93, 0.90)
COL_ROCK_MID = (0.79, 0.81, 0.83)
COL_ROCK_DK = (0.63, 0.66, 0.72)
COL_SNOW = (0.93, 0.95, 0.97)
COL_SNOW_CAP = (1.00, 1.00, 1.00)
COL_SNOW_SHADE = (0.86, 0.90, 0.95)

# Calibrated sRGB alpine cut-stone palette for tunnel masonry (all >= 0.56 sRGB -> >= 0.27 linear COLOR_0)
COL_TUN_KEYSTONE = (0.96, 0.94, 0.88)
COL_TUN_STONE_HI = (0.89, 0.88, 0.83)
COL_TUN_STONE_MID = (0.77, 0.76, 0.73)
COL_TUN_STONE_DK = (0.65, 0.65, 0.63)
COL_TUN_STONE_BASE = (0.58, 0.58, 0.57)
COL_TUN_IRON = (0.56, 0.57, 0.59)
COL_TUN_LANTERN = (1.00, 0.90, 0.62)

COL_IRON = (0.24, 0.25, 0.28)
COL_LANTERN_GLOW = (1.00, 0.76, 0.34)


def srgb_to_lin(c: float) -> float:
    c = max(0.0, min(1.0, c))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def col4(rgb: tuple[float, float, float]) -> tuple[float, float, float, float]:
    return (srgb_to_lin(rgb[0]), srgb_to_lin(rgb[1]), srgb_to_lin(rgb[2]), 1.0)


def col4_srgb(rgb: tuple[float, float, float]) -> tuple[float, float, float, float]:
    """Direct sRGB tuple for Blender BYTE_COLOR (glTF exporter converts sRGB -> linear COLOR_0 once)."""
    return (max(0.0, min(1.0, rgb[0])), max(0.0, min(1.0, rgb[1])), max(0.0, min(1.0, rgb[2])), 1.0)


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    t = max(0.0, min(1.0, t))
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def clamp_color_floor(rgb: tuple[float, float, float], floor_srgb: float = 0.56) -> tuple[float, float, float]:
    """Guarantee linear COLOR_0 >= 0.27 (sRGB >= 0.56) across all vertices."""
    return (
        max(floor_srgb, min(1.0, rgb[0])),
        max(floor_srgb, min(1.0, rgb[1])),
        max(floor_srgb, min(1.0, rgb[2])),
    )


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    v = math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123
    return v - math.floor(v)


def smooth_noise2(x: float, y: float, seed: float = 0.0) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = hash2(ix, iy, seed)
    b = hash2(ix + 1, iy, seed)
    c = hash2(ix, iy + 1, seed)
    d = hash2(ix + 1, iy + 1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


# ---------------------------------------------------------------------------
# BMesh geometry helpers
# ---------------------------------------------------------------------------


def add_box(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    col_bot: tuple[float, float, float],
    col_top: tuple[float, float, float] | None = None,
    uv_scale: float = 0.35,
    bevel: float = 0.0,
    cap_y0: bool = True,
    cap_y1: bool = True,
    x0_top: float | None = None,
    x1_top: float | None = None,
    y0_top: float | None = None,
    y1_top: float | None = None,
    srgb_color: bool = False,
) -> list[bmesh.types.BMFace]:
    """Axis-aligned or battered solid block with world-projected UVs and vertical COLOR_0."""
    if col_top is None:
        col_top = col_bot
    tx0 = x0 if x0_top is None else x0_top
    tx1 = x1 if x1_top is None else x1_top
    ty0 = y0 if y0_top is None else y0_top
    ty1 = y1 if y1_top is None else y1_top
    v000 = bm.verts.new((x0, y0, z0))
    v100 = bm.verts.new((x1, y0, z0))
    v110 = bm.verts.new((x1, y1, z0))
    v010 = bm.verts.new((x0, y1, z0))
    v001 = bm.verts.new((tx0, ty0, z1))
    v101 = bm.verts.new((tx1, ty0, z1))
    v111 = bm.verts.new((tx1, ty1, z1))
    v011 = bm.verts.new((tx0, ty1, z1))

    quads = [
        (v000, v010, v110, v100),  # -Z bottom
        (v001, v101, v111, v011),  # +Z top
        (v000, v001, v011, v010),  # -X left
        (v100, v110, v111, v101),  # +X right
    ]
    if cap_y0:
        quads.append((v000, v100, v101, v001))  # -Y front
    if cap_y1:
        quads.append((v110, v010, v011, v111))  # +Y back

    prev_faces = set(bm.faces)
    faces = []
    for vs in quads:
        f = bm.faces.new(vs)
        f.material_index = mat_idx
        f.smooth = False
        faces.append(f)

    if bevel > 0.0:
        edges = list({e for f in faces for e in f.edges})
        bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=bevel,
            offset_type="OFFSET",
            segments=1,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        faces = [f for f in bm.faces if f not in prev_faces]
        for f in faces:
            f.material_index = mat_idx
            f.smooth = False

    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.verify()
    dz = max(z1 - z0, 1e-4)
    faces = [f for f in faces if f.is_valid]
    for f in faces:
        f.normal_update()
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for lp in f.loops:
            co = lp.vert.co
            t = (co.z - z0) / dz
            rgb = lerp3(col_bot, col_top, t)
            lp[col_layer] = col4_srgb(clamp_color_floor(rgb)) if srgb_color else col4(rgb)
            if az >= ax and az >= ay:
                lp[uv_layer].uv = (co.x * uv_scale, co.y * uv_scale)
            elif ax >= ay:
                lp[uv_layer].uv = (co.y * uv_scale, co.z * uv_scale)
            else:
                lp[uv_layer].uv = (co.x * uv_scale, co.z * uv_scale)
    return faces


def add_extruded_profile_y(
    bm: bmesh.types.BMesh,
    profile_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    mat_idx: int,
    col_fn,
    uv_scale: float = 0.35,
    smooth_sides: bool = False,
    cap_ends: bool = True,
    steps_y: int = 1,
    srgb_color: bool = False,
) -> list[bmesh.types.BMFace]:
    """Extrude a closed 2D CCW (x, z) profile along Y from y0 to y1."""
    n = len(profile_xz)
    # Ensure CCW in XZ when looking from -Y toward +Y (area > 0 in X,Z gives outward normals)
    area = 0.0
    for i in range(n):
        x0, z0 = profile_xz[i]
        x1, z1 = profile_xz[(i + 1) % n]
        area += x0 * z1 - x1 * z0
    if area < 0.0:
        profile_xz = list(reversed(profile_xz))

    rings = []
    for sy in range(steps_y + 1):
        y = y0 + (y1 - y0) * (sy / steps_y)
        ring = [bm.verts.new((x, y, z)) for (x, z) in profile_xz]
        rings.append(ring)

    faces = []
    for sy in range(steps_y):
        r0 = rings[sy]
        r1 = rings[sy + 1]
        for i in range(n):
            j = (i + 1) % n
            # Outward normal for CCW XZ profile extruded along +Y: (r0[j], r0[i], r1[i], r1[j])
            f = bm.faces.new((r0[j], r0[i], r1[i], r1[j]))
            f.material_index = mat_idx
            f.smooth = smooth_sides
            faces.append(f)

    if cap_ends:
        # -Y cap: normal (0, -1, 0) -> CCW when viewed from -Y = (r0[0], r0[1], ...)
        f0 = bm.faces.new(rings[0])
        f0.material_index = mat_idx
        f0.smooth = False
        faces.append(f0)
        # +Y cap: normal (0, +1, 0) -> reversed
        f1 = bm.faces.new(list(reversed(rings[-1])))
        f1.material_index = mat_idx
        f1.smooth = False
        faces.append(f1)

    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.verify()
    # Compute cumulative perimeter for clean arch/profile UVs
    perim = [0.0] * (n + 1)
    for i in range(n):
        x0, z0 = profile_xz[i]
        x1, z1 = profile_xz[(i + 1) % n]
        perim[i + 1] = perim[i] + math.hypot(x1 - x0, z1 - z0)

    for f in faces:
        f.normal_update()
        nm = f.normal
        ax, ay, az = abs(nm.x), abs(nm.y), abs(nm.z)
        for lp in f.loops:
            co = lp.vert.co
            rgb = col_fn(co.x, co.y, co.z, nm)
            lp[col_layer] = col4_srgb(clamp_color_floor(rgb)) if srgb_color else col4(rgb)
            if ay >= ax and ay >= az:
                lp[uv_layer].uv = (co.x * uv_scale, co.z * uv_scale)
            elif az >= ax:
                lp[uv_layer].uv = (co.x * uv_scale, co.y * uv_scale)
            else:
                lp[uv_layer].uv = (co.y * uv_scale, co.z * uv_scale)
    return faces


def add_chamfered_pillar(
    bm: bmesh.types.BMesh,
    cx: float,
    cy: float,
    half_x: float,
    half_y: float,
    z0: float,
    z1: float,
    chamfer: float,
    mat_idx: int,
    col_bot: tuple[float, float, float],
    col_top: tuple[float, float, float],
) -> None:
    """Octagonal chamfered alpine concrete/stone column."""
    c = min(chamfer, half_x * 0.4, half_y * 0.4)
    ring_xy = [
        (cx - half_x + c, cy - half_y),
        (cx + half_x - c, cy - half_y),
        (cx + half_x, cy - half_y + c),
        (cx + half_x, cy + half_y - c),
        (cx + half_x - c, cy + half_y),
        (cx - half_x + c, cy + half_y),
        (cx - half_x, cy + half_y - c),
        (cx - half_x, cy - half_y + c),
    ]
    v_bot = [bm.verts.new((x, y, z0)) for x, y in ring_xy]
    v_top = [bm.verts.new((x, y, z1)) for x, y in ring_xy]
    faces = []
    m = len(ring_xy)
    for i in range(m):
        j = (i + 1) % m
        f = bm.faces.new((v_bot[i], v_bot[j], v_top[j], v_top[i]))
        f.material_index = mat_idx
        f.smooth = False
        faces.append(f)
    fb = bm.faces.new(list(reversed(v_bot)))
    fb.material_index = mat_idx
    faces.append(fb)
    ft = bm.faces.new(v_top)
    ft.material_index = mat_idx
    faces.append(ft)

    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.verify()
    dz = max(z1 - z0, 1e-4)
    faces = [f for f in faces if f.is_valid]
    for f in faces:
        f.normal_update()
        nm = f.normal
        for lp in f.loops:
            co = lp.vert.co
            t = (co.z - z0) / dz
            lp[col_layer] = col4(lerp3(col_bot, col_top, t))
            if abs(nm.z) > 0.7:
                lp[uv_layer].uv = (co.x * 0.35, co.y * 0.35)
            else:
                lp[uv_layer].uv = ((co.x + co.y) * 0.35, co.z * 0.35)


# ---------------------------------------------------------------------------
# Model 1: pp_avalanche_gallery_bay (8.0 m repeatable Swiss snowshed bay)
# ---------------------------------------------------------------------------


def build_avalanche_gallery_bay(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    y0, y1 = -BAY_HALF - 0.03, BAY_HALF + 0.03  # 3 cm overlap lip seals curved joints

    # 1. Cliffside heavy battered stone retaining wall (-X side)
    # Inner face at X = -4.25 m (vertical), outer cliff-buried face at X = -5.75..-5.35 m
    wall_profile = [
        (-5.85, SKIRT_Z),
        (-4.25, SKIRT_Z),
        (-4.25, 6.55),
        (-5.45, 6.95),
    ]
    add_extruded_profile_y(
        bm,
        wall_profile,
        y0,
        y1,
        MAT_STONE,
        col_fn=lambda x, y, z, n: lerp3(COL_STONE_BASE, COL_STONE_HI, (z - SKIRT_Z) / 9.8),
        uv_scale=0.34,
        cap_ends=True,
    )

    # Cliffside base curb & upper haunch corbel
    add_box(bm, -4.26, -3.96, y0, y1, SKIRT_Z, 0.42, MAT_STONE, COL_STONE_DK, COL_STONE_HI, bevel=0.04)
    add_box(bm, -4.26, -3.72, y0, y1, 5.75, 6.55, MAT_STONE, COL_CONCRETE_DK, COL_CONCRETE, bevel=0.05)

    # Interior stone buttress pilasters along cliff wall (rhythm every 4 m matching pillars)
    for py in (-2.0, 2.0):
        add_box(
            bm,
            -4.26,
            -3.92,
            py - 0.42,
            py + 0.42,
            0.38,
            5.80,
            MAT_STONE,
            COL_STONE_MID,
            COL_STONE_HI,
            bevel=0.04,
        )

    # 2. Open valley colonnade (+X side, X = +4.25..+5.10 m)
    # Low continuous stone safety parapet wall (Z = -3.0 .. +0.96 m) + coping cap
    add_box(bm, 4.25, 4.92, y0, y1, SKIRT_Z, 0.88, MAT_STONE, COL_STONE_BASE, COL_STONE_MID)
    add_box(bm, 4.16, 5.02, y0, y1, 0.86, 1.00, MAT_STONE, COL_STONE_MID, COL_KEYSTONE, bevel=0.03)

    # Two sturdy chamfered colonnade pillars at Y = -2.0 m and Y = +2.0 m (leaving 3.15 m sunlit windows!)
    for py in (-2.0, 2.0):
        # Buried & base stone plinth
        add_box(
            bm,
            4.16,
            5.16,
            py - 0.54,
            py + 0.54,
            SKIRT_Z,
            1.15,
            MAT_STONE,
            COL_STONE_BASE,
            COL_STONE_MID,
            bevel=0.04,
        )
        # Chamfered shaft
        add_chamfered_pillar(
            bm,
            cx=4.66,
            cy=py,
            half_x=0.43,
            half_y=0.43,
            z0=1.12,
            z1=5.28,
            chamfer=0.11,
            mat_idx=MAT_STONE,
            col_bot=COL_CONCRETE_DK,
            col_top=COL_KEYSTONE,
        )
        # Flared pillar capital
        add_box(
            bm,
            4.12,
            5.20,
            py - 0.56,
            py + 0.56,
            5.24,
            5.62,
            MAT_STONE,
            COL_STONE_MID,
            COL_KEYSTONE,
            bevel=0.04,
        )

    # Continuous longitudinal valley lintel beam linking pillar capitals
    add_box(
        bm,
        4.14,
        5.16,
        y0,
        y1,
        5.58,
        6.10,
        MAT_STONE,
        COL_CONCRETE_DK,
        COL_CONCRETE,
        bevel=0.04,
    )

    # 3. Sloped overhanging snowshed roof slab (Z = +6.75 at cliff -> +5.80 at valley overhang)
    roof_profile = [
        (-5.65, 6.72),
        (5.65, 5.76),
        (5.72, 6.22),
        (-5.65, 7.30),
    ]
    add_extruded_profile_y(
        bm,
        roof_profile,
        y0,
        y1,
        MAT_STONE,
        col_fn=lambda x, y, z, n: COL_KEYSTONE if n.z > 0.5 else (COL_CONCRETE_DK if n.z < -0.5 else COL_STONE_MID),
        uv_scale=0.30,
        cap_ends=True,
    )

    # Heavy weathered alpine larch rafters underneath roof (every 1.6 m -> 5 rafters per bay!)
    for i in range(5):
        ry = -3.2 + i * 1.6
        # Follow roof slope Z(x) = 6.24 - 0.085 * x
        rx0, rx1 = -4.22, 4.95
        z_l = 6.24 - 0.085 * rx0
        z_r = 6.24 - 0.085 * rx1
        beam_h = 0.34
        beam_w = 0.14
        rafter_prof = [
            (rx0, z_l - beam_h),
            (rx1, z_r - beam_h),
            (rx1, z_r + 0.04),
            (rx0, z_l + 0.04),
        ]
        add_extruded_profile_y(
            bm,
            rafter_prof,
            ry - beam_w,
            ry + beam_w,
            MAT_TIMBER,
            col_fn=lambda x, y, z, n: COL_TIMBER_DK if n.z < -0.3 else COL_TIMBER_HI,
            uv_scale=0.45,
            cap_ends=True,
        )

    # Longitudinal timber purlins above rafters for warm overhead detail
    for px in (-2.4, 0.0, 2.4):
        pz = 6.24 - 0.085 * px
        add_box(bm, px - 0.12, px + 0.12, y0, y1, pz - 0.12, pz + 0.14, MAT_TIMBER, COL_TIMBER_DK, COL_TIMBER_HI)

    # 4. Sculpted snow-dusted granite talus cap atop roof + interlocking uphill apron
    # Extends uphill from X = -5.70 m out to X = -9.20 m (Z = +8.60 -> +10.40 m,
    # closing solidly down to Z = +4.80 m behind the retaining wall) so the roof
    # cap physically interlocks across 3.5 m with the raised alpine terrain slope.
    xs = [-9.20, -7.80, -6.60, -5.85, -5.70, -4.40, -2.80, -1.00, 1.00, 3.00, 4.70, 5.55]
    ys = [y0 + (y1 - y0) * (j / 6.0) for j in range(7)]
    top_grid = []
    bot_grid = []
    for y in ys:
        t_row = []
        b_row = []
        # Periodic envelope so adjacent 8 m bays join seamlessly at y0 and y1
        seam_env = math.sin(math.pi * max(0.0, min(1.0, (y - y0) / (y1 - y0))))
        for x in xs:
            ridge_bump = 0.22 * smooth_noise2(x * 0.45, y * 0.35, 11.0) * seam_env
            if x < -5.70:
                up_t = (-5.70 - x) / (9.20 - 5.70)  # 0 at -5.70 -> 1 at -9.20
                z_top = 8.60 + (10.40 - 8.60) * up_t + ridge_bump
                z_bot = 4.80
            else:
                u = (x + 5.70) / (5.55 + 5.70)  # 0 at cliff (-5.70), 1 at valley eaves (+5.55)
                roof_top = 7.26 * (1.0 - u) + 6.18 * u
                thickness = 1.20 * (1.0 - u) ** 1.35 + 0.14
                z_top = roof_top + thickness + ridge_bump
                z_bot = roof_top - 0.06
            t_row.append(bm.verts.new((x, y, z_top)))
            b_row.append(bm.verts.new((x, y, z_bot)))
        top_grid.append(t_row)
        bot_grid.append(b_row)

    talus_faces = []
    ny, nx = len(ys), len(xs)
    for j in range(ny - 1):
        for i in range(nx - 1):
            # Top surface (outward +Z)
            f = bm.faces.new((top_grid[j][i], top_grid[j][i + 1], top_grid[j + 1][i + 1], top_grid[j + 1][i]))
            f.material_index = MAT_ROCK
            f.smooth = True
            talus_faces.append(f)
            # Bottom surface (outward -Z) so the talus cap + apron is a closed manifold shell
            fb = bm.faces.new((bot_grid[j][i], bot_grid[j + 1][i], bot_grid[j + 1][i + 1], bot_grid[j][i + 1]))
            fb.material_index = MAT_ROCK
            fb.smooth = False
            talus_faces.append(fb)
    # Close front (-Y), back (+Y), cliff (-X), valley (+X) skirts of talus cap
    for i in range(nx - 1):
        f = bm.faces.new((bot_grid[0][i], bot_grid[0][i + 1], top_grid[0][i + 1], top_grid[0][i]))
        f.material_index = MAT_ROCK
        f.smooth = False
        talus_faces.append(f)
        f = bm.faces.new((bot_grid[-1][i + 1], bot_grid[-1][i], top_grid[-1][i], top_grid[-1][i + 1]))
        f.material_index = MAT_ROCK
        f.smooth = False
        talus_faces.append(f)
    for j in range(ny - 1):
        f = bm.faces.new((bot_grid[j + 1][0], bot_grid[j][0], top_grid[j][0], top_grid[j + 1][0]))
        f.material_index = MAT_ROCK
        f.smooth = False
        talus_faces.append(f)
        f = bm.faces.new((bot_grid[j][-1], bot_grid[j + 1][-1], top_grid[j + 1][-1], top_grid[j][-1]))
        f.material_index = MAT_ROCK
        f.smooth = False
        talus_faces.append(f)

    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.verify()
    for f in talus_faces:
        f.normal_update()
        nm = f.normal
        ax, ay, az = abs(nm.x), abs(nm.y), abs(nm.z)
        for lp in f.loops:
            co = lp.vert.co
            u_roof = max(0.0, min(1.0, (co.x + 5.70) / (5.55 + 5.70)))
            # Crisp matte alpine snow across the uphill apron & upper roof slope,
            # transitioning naturally into granite slate scree along the valley eaves
            flat_w = smoothstep(0.50, 0.80, nm.z)
            eave_snow = 1.0 - 0.72 * smoothstep(0.55, 1.0, u_roof)
            snow_w = flat_w * eave_snow
            rock_c = lerp3(COL_ROCK_DK, COL_ROCK_HI, 0.35 + 0.55 * smooth_noise2(co.x * 0.3, co.y * 0.3, 5.0))
            c = lerp3(rock_c, COL_SNOW, snow_w)
            lp[col_layer] = col4_srgb(clamp_color_floor(c))
            if ay >= ax and ay >= az:
                lp[uv_layer].uv = (co.x * 0.22, co.z * 0.22)
            elif ax >= az:
                lp[uv_layer].uv = (co.y * 0.22, co.z * 0.22)
            else:
                lp[uv_layer].uv = (co.x * 0.22, co.y * 0.22)

    return finalize_mesh(bm, "pp_avalanche_gallery_bay", mats, edge_split_deg=52.0)


# ---------------------------------------------------------------------------
# Tunnel barrel vault helper shared by bay & portal
# ---------------------------------------------------------------------------


def tunnel_arch_points(
    rx: float,
    spring_z: float,
    crown_z: float,
    segments: int = 18,
) -> list[tuple[float, float]]:
    """Points along semicircular/elliptical arch from left (-rx) over crown to right (+rx)."""
    rz = crown_z - spring_z
    pts = []
    for i in range(segments + 1):
        ang = math.pi * (1.0 - i / segments)  # pi (left) -> 0 (right)
        pts.append((rx * math.cos(ang), spring_z + rz * math.sin(ang)))
    return pts


def add_tunnel_vault_shell(
    bm: bmesh.types.BMesh,
    y0: float,
    y1: float,
    rx_in: float,
    rx_out: float,
    spring_z: float,
    crown_in: float,
    crown_out: float,
    segments: int,
    mat_idx: int,
    col_in_fn,
    col_out_fn,
    steps_y: int = 2,
    cap_y0: bool = True,
    cap_y1: bool = True,
) -> None:
    """Closed thick-walled barrel vault from SKIRT_Z up over the arch and back down."""
    in_arch = tunnel_arch_points(rx_in, spring_z, crown_in, segments)
    out_arch = tunnel_arch_points(rx_out, spring_z, crown_out, segments)

    # Cross-section rings: inner runs left-base -> left-arch -> right-arch -> right-base
    in_pts = [(-rx_in, SKIRT_Z), (-rx_in, 0.0)] + in_arch + [(rx_in, 0.0), (rx_in, SKIRT_Z)]
    out_pts = [(-rx_out, SKIRT_Z), (-rx_out, 0.0)] + out_arch + [(rx_out, 0.0), (rx_out, SKIRT_Z)]
    m = len(in_pts)

    in_rings = []
    out_rings = []
    for sy in range(steps_y + 1):
        y = y0 + (y1 - y0) * (sy / steps_y)
        in_rings.append([bm.verts.new((x, y, z)) for x, z in in_pts])
        out_rings.append([bm.verts.new((x, y, z)) for x, z in out_pts])

    faces_in = []
    faces_out = []
    faces_cap = []

    for sy in range(steps_y):
        ir0, ir1 = in_rings[sy], in_rings[sy + 1]
        or0, or1 = out_rings[sy], out_rings[sy + 1]
        for i in range(m - 1):
            # Inner surface faces INWARD toward tunnel centre (0, y, 2)
            # Walking from left(-X) -> crown -> right(+X) along +Y:
            # tangent_i = (+x, 0, +z), tangent_y = (0, +1, 0); cross(ti, ty) points OUTWARD!
            # So inward face is (ir0[i], ir1[i], ir1[i+1], ir0[i+1])
            fi = bm.faces.new((ir0[i], ir1[i], ir1[i + 1], ir0[i + 1]))
            fi.material_index = mat_idx
            fi.smooth = 2 <= i < m - 3
            faces_in.append(fi)

            # Outer surface faces OUTWARD
            fo = bm.faces.new((or0[i], or0[i + 1], or1[i + 1], or1[i]))
            fo.material_index = mat_idx
            fo.smooth = 2 <= i < m - 3
            faces_out.append(fo)

        # Bottom feet caps at SKIRT_Z (normal -Z)
        fl = bm.faces.new((or0[0], or1[0], ir1[0], ir0[0]))
        fl.material_index = mat_idx
        faces_cap.append(fl)
        fr = bm.faces.new((ir0[-1], ir1[-1], or1[-1], or0[-1]))
        fr.material_index = mat_idx
        faces_cap.append(fr)

    # End wall rings at y0 (normal -Y) and y1 (normal +Y)
    if cap_y0:
        for i in range(m - 1):
            f = bm.faces.new((out_rings[0][i], in_rings[0][i], in_rings[0][i + 1], out_rings[0][i + 1]))
            f.material_index = mat_idx
            f.smooth = False
            faces_cap.append(f)
    if cap_y1:
        for i in range(m - 1):
            f = bm.faces.new((out_rings[-1][i + 1], in_rings[-1][i + 1], in_rings[-1][i], out_rings[-1][i]))
            f.material_index = mat_idx
            f.smooth = False
            faces_cap.append(f)

    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.verify()

    # Cumulative arc-length along inner and outer perimeters so ashlar courses stay
    # completely continuous and unstretched on both interior vault and outer casing!
    arc_s = [0.0]
    out_arc_s = [0.0]
    for i in range(1, m):
        arc_s.append(arc_s[-1] + math.hypot(in_pts[i][0] - in_pts[i - 1][0], in_pts[i][1] - in_pts[i - 1][1]))
        out_arc_s.append(
            out_arc_s[-1] + math.hypot(out_pts[i][0] - out_pts[i - 1][0], out_pts[i][1] - out_pts[i - 1][1])
        )

    vert_arc: dict[bmesh.types.BMVert, float] = {}
    for ring in in_rings:
        for i, v in enumerate(ring):
            vert_arc[v] = arc_s[i]
    for ring in out_rings:
        for i, v in enumerate(ring):
            vert_arc[v] = out_arc_s[i]

    for f in faces_in:
        f.normal_update()
        nm = f.normal
        for lp in f.loops:
            co = lp.vert.co
            lp[uv_layer].uv = (co.y * 0.34, vert_arc[lp.vert] * 0.34)
            lp[col_layer] = col4_srgb(clamp_color_floor(col_in_fn(co.x, co.y, co.z, nm)))

    for f in faces_out:
        f.normal_update()
        nm = f.normal
        for lp in f.loops:
            co = lp.vert.co
            lp[uv_layer].uv = (co.y * 0.32, vert_arc[lp.vert] * 0.32)
            lp[col_layer] = col4_srgb(clamp_color_floor(col_out_fn(co.x, co.y, co.z, nm)))

    for f in faces_cap:
        f.normal_update()
        nm = f.normal
        for lp in f.loops:
            co = lp.vert.co
            lp[uv_layer].uv = (co.x * 0.34, co.z * 0.34)
            lp[col_layer] = col4_srgb(clamp_color_floor(col_out_fn(co.x, co.y, co.z, nm)))


def add_tunnel_floor_deck(
    bm: bmesh.types.BMesh,
    y0: float,
    y1: float,
    mat_idx: int,
    front_apron_len: float = 0.0,
) -> None:
    """Closed weathered-stone tunnel floor & side gutter apron beneath the road ribbon.

    Sits at Z = -0.27 m under the flat asphalt and fading gravel shoulder (|X| <= 3.45 m,
    below the road's -0.24 m outer visible alpha cutoff) and rises smoothly to Z = -0.10 m
    at |X| = 3.92..4.35 m to meet the stone side curbs. Eliminates any transparent void
    between the road ribbon and tunnel walls.
    """
    floor_prof = [
        (-TUN_CLEAR_X - 0.10, -1.20),
        (TUN_CLEAR_X + 0.10, -1.20),
        (TUN_CLEAR_X + 0.10, -0.10),
        (3.92, -0.10),
        (3.45, -0.27),
        (-3.45, -0.27),
        (-3.92, -0.10),
        (-TUN_CLEAR_X - 0.10, -0.10),
    ]
    add_extruded_profile_y(
        bm,
        floor_prof,
        y0,
        y1,
        mat_idx,
        col_fn=lambda x, y, z, n: lerp3(
            COL_TUN_STONE_BASE, COL_TUN_STONE_DK, min(1.0, abs(x) / TUN_CLEAR_X) * 0.65
        ),
        uv_scale=0.38,
        cap_ends=True,
        srgb_color=True,
    )
    if front_apron_len > 0.01:
        # Tapered front threshold apron burying smoothly below the -0.22 m approach roadbed
        # so the 1 m portal terrain-hole border never exposes skybox void at the doorway.
        add_box(
            bm,
            -TUN_CLEAR_X - 0.10,
            TUN_CLEAR_X + 0.10,
            y1 - 0.08,
            y1 + front_apron_len,
            -1.20,
            -0.27,
            mat_idx,
            COL_TUN_STONE_BASE,
            COL_TUN_STONE_BASE,
            bevel=0.0,
            x0_top=-TUN_CLEAR_X - 0.10,
            x1_top=TUN_CLEAR_X + 0.10,
            y0_top=y1 - 0.08,
            y1_top=y1 + front_apron_len,
            srgb_color=True,
        )


# ---------------------------------------------------------------------------
# Model 2: pp_rock_tunnel_bay (8.0 m barrel-vaulted alpine tunnel + lanterns)
# ---------------------------------------------------------------------------


def build_rock_tunnel_bay(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    y0, y1 = -BAY_HALF - 0.03, BAY_HALF + 0.03

    # 1. Main ashlar stone barrel vault with compact 0.85 m solid outer masonry casing
    # (hidden cleanly underneath the real alpine mountain terrain — zero fake turf dome)
    add_tunnel_vault_shell(
        bm,
        y0=y0,
        y1=y1,
        rx_in=TUN_CLEAR_X,
        rx_out=TUN_CLEAR_X + 0.85,
        spring_z=TUN_SPRING_Z,
        crown_in=TUN_CROWN_Z,
        crown_out=TUN_CROWN_Z + 0.85,
        segments=18,
        mat_idx=MAT_STONE,
        col_in_fn=lambda x, y, z, n: lerp3(
            COL_TUN_STONE_DK, COL_TUN_STONE_HI, 0.35 + 0.55 * max(0.0, min(1.0, z / 6.3))
        ),
        col_out_fn=lambda x, y, z, n: COL_TUN_STONE_MID,
        steps_y=2,
        cap_y0=True,
        cap_y1=True,
    )

    # 2. Projecting interior stone rib arches at Y = -2.0 m and Y = +2.0 m
    for ry in (-2.0, 2.0):
        add_tunnel_vault_shell(
            bm,
            y0=ry - 0.26,
            y1=ry + 0.26,
            rx_in=TUN_CLEAR_X - 0.16,
            rx_out=TUN_CLEAR_X + 0.08,
            spring_z=TUN_SPRING_Z,
            crown_in=TUN_CROWN_Z - 0.16,
            crown_out=TUN_CROWN_Z + 0.08,
            segments=18,
            mat_idx=MAT_STONE,
            col_in_fn=lambda x, y, z, n: lerp3(
                COL_TUN_STONE_MID, COL_TUN_KEYSTONE, max(0.0, min(1.0, z / 6.3))
            ),
            col_out_fn=lambda x, y, z, n: COL_TUN_STONE_HI,
            steps_y=1,
            cap_y0=True,
            cap_y1=True,
        )

    # 3. Solid weathered stone floor deck & side drainage gutters (seals the +/-2.97..3.95 m
    # alpha-faded road shoulder gap so the tunnel floor never opens to the skybox void)
    add_tunnel_floor_deck(bm, y0=y0, y1=y1, mat_idx=MAT_STONE)

    # 4. Raised side stone drainage curbs (left & right, buried to SKIRT_Z = -3.0 m)
    add_box(
        bm,
        -TUN_CLEAR_X - 0.05,
        -3.95,
        y0,
        y1,
        SKIRT_Z,
        0.38,
        MAT_STONE,
        COL_TUN_STONE_BASE,
        COL_TUN_STONE_HI,
        bevel=0.04,
        srgb_color=True,
    )
    add_box(
        bm,
        3.95,
        TUN_CLEAR_X + 0.05,
        y0,
        y1,
        SKIRT_Z,
        0.38,
        MAT_STONE,
        COL_TUN_STONE_BASE,
        COL_TUN_STONE_HI,
        bevel=0.04,
        srgb_color=True,
    )

    # 4. Warm glowing amber tunnel wall lantern sconces on both walls at Y = 0.0 m, Z = 3.2 m
    for side in (-1.0, 1.0):
        wx = side * (TUN_CLEAR_X - 0.02)
        in_x = side * (TUN_CLEAR_X - 0.36)
        x_lo, x_hi = min(wx, in_x), max(wx, in_x)
        # Wrought-iron backing plate & hood cap
        add_box(
            bm,
            x_lo,
            x_hi,
            -0.26,
            0.26,
            2.86,
            2.98,
            MAT_STONE,
            COL_TUN_IRON,
            COL_TUN_IRON,
            bevel=0.02,
            srgb_color=True,
        )
        add_box(
            bm,
            x_lo,
            x_hi,
            -0.28,
            0.28,
            3.44,
            3.58,
            MAT_STONE,
            COL_TUN_IRON,
            COL_TUN_IRON,
            bevel=0.02,
            srgb_color=True,
        )
        # Glowing frosted amber lantern housing
        gx_lo = min(side * (TUN_CLEAR_X - 0.08), side * (TUN_CLEAR_X - 0.33))
        gx_hi = max(side * (TUN_CLEAR_X - 0.08), side * (TUN_CLEAR_X - 0.33))
        add_box(
            bm,
            gx_lo,
            gx_hi,
            -0.20,
            0.20,
            2.98,
            3.44,
            MAT_LANTERN,
            COL_TUN_LANTERN,
            COL_TUN_LANTERN,
            bevel=0.03,
            srgb_color=True,
        )

    return finalize_mesh(bm, "pp_rock_tunnel_bay", mats, edge_split_deg=44.0)


# ---------------------------------------------------------------------------
# Model 3: pp_rock_tunnel_portal (4.0 m carved cut-stone portal collar)
# ---------------------------------------------------------------------------


def build_rock_tunnel_portal(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    # Rear mates at Y = -2.0 m with tunnel bay & buries into real hillside;
    # carved front facade sits at Y = +2.0 m.
    y_back = -PORTAL_HALF - 0.04
    y_front = PORTAL_HALF

    # 1. Inner stone barrel vault sleeve matching pp_rock_tunnel_bay 1:1 (0.85 m casing)
    add_tunnel_vault_shell(
        bm,
        y0=y_back,
        y1=y_front,
        rx_in=TUN_CLEAR_X,
        rx_out=TUN_CLEAR_X + 0.85,
        spring_z=TUN_SPRING_Z,
        crown_in=TUN_CROWN_Z,
        crown_out=TUN_CROWN_Z + 0.85,
        segments=18,
        mat_idx=MAT_STONE,
        col_in_fn=lambda x, y, z, n: lerp3(
            COL_TUN_STONE_DK, COL_TUN_STONE_HI, 0.35 + 0.55 * max(0.0, min(1.0, z / 6.3))
        ),
        col_out_fn=lambda x, y, z, n: COL_TUN_STONE_MID,
        steps_y=1,
        cap_y0=True,
        cap_y1=True,
    )

    # 1b. Solid stone tunnel floor deck + tapered front threshold apron burying under
    # the approach roadbed so the doorway hole never exposes skybox void beside the road
    add_tunnel_floor_deck(bm, y0=y_back, y1=y_front, mat_idx=MAT_STONE, front_apron_len=1.10)

    # 2. Monumental projecting radial voussoir arch ring on front face (Y = +1.78..+2.36 m)
    v_count = 15
    rz_in = TUN_CROWN_Z - TUN_SPRING_Z
    for k in range(v_count):
        a0 = math.pi * (1.0 - k / v_count)
        a1 = math.pi * (1.0 - (k + 1) / v_count)
        is_key = k == v_count // 2
        thick = 0.86 if is_key else 0.62
        proud = 0.36 if is_key else 0.24
        r0x, r0z = TUN_CLEAR_X - 0.04, rz_in - 0.04
        r1x, r1z = TUN_CLEAR_X + thick, rz_in + thick
        prof = [
            (r0x * math.cos(a0), TUN_SPRING_Z + r0z * math.sin(a0)),
            (r1x * math.cos(a0), TUN_SPRING_Z + r1z * math.sin(a0)),
            (r1x * math.cos(a1), TUN_SPRING_Z + r1z * math.sin(a1)),
            (r0x * math.cos(a1), TUN_SPRING_Z + r0z * math.sin(a1)),
        ]
        c_v = COL_TUN_KEYSTONE if is_key else (COL_TUN_STONE_HI if k % 2 == 0 else COL_TUN_STONE_MID)
        add_extruded_profile_y(
            bm,
            prof,
            y_front - 0.22,
            y_front + proud,
            MAT_STONE,
            col_fn=lambda x, y, z, n, col=c_v: col,
            uv_scale=0.35,
            cap_ends=True,
            srgb_color=True,
        )

    # 3. Deep carved cut-stone headwall collar, battered retaining cheeks & +/-8.2 m stepped wing-walls
    # All walls bury back to y_back (-2.04 m) into the real mountain hillside and down to SKIRT_Z (-3.0 m),
    # completely sealing the +/-4.65 m cut terrain portal doorway on left, right, and top with zero gaps.
    def lr(side: float, a: float, b: float) -> tuple[float, float]:
        va, vb = side * a, side * b
        return (min(va, vb), max(va, vb))

    for side in (-1.0, 1.0):
        # 3a. Battered main headwall pier (|X| = 4.30..6.50 at base -> 4.30..6.20 at Z=7.98)
        px0_b, px1_b = lr(side, 4.30, 6.50)
        px0_t, px1_t = lr(side, 4.30, 6.20)
        add_box(
            bm,
            px0_b,
            px1_b,
            y_back,
            y_front + 0.10,
            SKIRT_Z,
            7.98,
            MAT_STONE,
            COL_TUN_STONE_BASE,
            COL_TUN_STONE_HI,
            bevel=0.05,
            x0_top=px0_t,
            x1_top=px1_t,
            y0_top=y_back,
            y1_top=y_front + 0.02,
            srgb_color=True,
        )

        # Proud battered stone base plinth along the front of the headwall pier
        bx0_b, bx1_b = lr(side, 4.32, 6.58)
        bx0_t, bx1_t = lr(side, 4.32, 6.50)
        add_box(
            bm,
            bx0_b,
            bx1_b,
            y_front - 0.20,
            y_front + 0.22,
            SKIRT_Z,
            0.72,
            MAT_STONE,
            COL_TUN_STONE_BASE,
            COL_TUN_STONE_MID,
            bevel=0.04,
            x0_top=bx0_t,
            x1_top=bx1_t,
            y0_top=y_front - 0.20,
            y1_top=y_front + 0.14,
            srgb_color=True,
        )

        # 3b. Inner battered stone retaining cheek (|X| = 6.10..7.35 -> 6.10..7.12, Z = -3.0..6.10)
        cx0_b, cx1_b = lr(side, 6.10, 7.35)
        cx0_t, cx1_t = lr(side, 6.10, 7.12)
        add_box(
            bm,
            cx0_b,
            cx1_b,
            y_back,
            y_front + 0.44,
            SKIRT_Z,
            6.10,
            MAT_STONE,
            COL_TUN_STONE_BASE,
            COL_TUN_STONE_MID,
            bevel=0.05,
            x0_top=cx0_t,
            x1_top=cx1_t,
            y0_top=y_back,
            y1_top=y_front + 0.18,
            srgb_color=True,
        )
        # Inner cheek chamfered stone coping slab
        cc0, cc1 = lr(side, 6.08, 7.26)
        add_box(
            bm,
            cc0,
            cc1,
            y_back,
            y_front + 0.28,
            6.06,
            6.36,
            MAT_STONE,
            COL_TUN_STONE_MID,
            COL_TUN_KEYSTONE,
            bevel=0.04,
            srgb_color=True,
        )

        # 3c. Outer stepped ashlar wing-wall reaching +/-8.20 m (Z = -3.0..4.10)
        wx0_b, wx1_b = lr(side, 7.05, 8.22)
        wx0_t, wx1_t = lr(side, 7.05, 8.04)
        add_box(
            bm,
            wx0_b,
            wx1_b,
            y_back,
            y_front + 0.74,
            SKIRT_Z,
            4.10,
            MAT_STONE,
            COL_TUN_STONE_BASE,
            COL_TUN_STONE_MID,
            bevel=0.05,
            x0_top=wx0_t,
            x1_top=wx1_t,
            y0_top=y_back,
            y1_top=y_front + 0.46,
            srgb_color=True,
        )
        # Outer wing-wall chamfered stone coping slab
        wc0, wc1 = lr(side, 7.02, 8.20)
        add_box(
            bm,
            wc0,
            wc1,
            y_back,
            y_front + 0.56,
            4.06,
            4.36,
            MAT_STONE,
            COL_TUN_STONE_MID,
            COL_TUN_KEYSTONE,
            bevel=0.04,
            srgb_color=True,
        )

        # 3d. Raised inner stone drainage curb matching tunnel bay
        kx0, kx1 = lr(side, 3.95, TUN_CLEAR_X + 0.08)
        add_box(
            bm,
            kx0,
            kx1,
            y_back,
            y_front + 0.20,
            SKIRT_Z,
            0.38,
            MAT_STONE,
            COL_TUN_STONE_BASE,
            COL_TUN_STONE_HI,
            bevel=0.03,
            srgb_color=True,
        )

    # 4. Deep spandrel headwall above the arch (arch extrados -> Z = 7.98 m, Y = -2.04..+1.98 m)
    sp_steps = 12
    for k in range(sp_steps):
        a0 = math.pi * (1.0 - k / sp_steps)
        a1 = math.pi * (1.0 - (k + 1) / sp_steps)
        x0 = (TUN_CLEAR_X + 0.50) * math.cos(a0)
        z0 = TUN_SPRING_Z + (rz_in + 0.50) * math.sin(a0)
        x1 = (TUN_CLEAR_X + 0.50) * math.cos(a1)
        z1 = TUN_SPRING_Z + (rz_in + 0.50) * math.sin(a1)
        prof = [
            (x0, z0),
            (x0, 7.98),
            (x1, 7.98),
            (x1, z1),
        ]
        add_extruded_profile_y(
            bm,
            prof,
            y_back,
            y_front - 0.02,
            MAT_STONE,
            col_fn=lambda x, y, z, n: lerp3(
                COL_TUN_STONE_MID, COL_TUN_STONE_HI, max(0.0, min(1.0, (z - 5.0) / 3.0))
            ),
            uv_scale=0.34,
            cap_ends=True,
            srgb_color=True,
        )

    # 5. Monumental cornice stringcourse, upper parapet collar (burying back to Y = -2.04 m),
    # flanking corner capstones, and central carved keystone crest plaque up to Z = +8.80 m.
    add_box(
        bm,
        -6.55,
        6.55,
        y_back,
        y_front + 0.28,
        7.94,
        8.26,
        MAT_STONE,
        COL_TUN_STONE_MID,
        COL_TUN_KEYSTONE,
        bevel=0.05,
        srgb_color=True,
    )
    # Upper stone parapet collar sealing the terrain cut cleanly across +/-6.30 m up to Z = 8.66 m
    # Extends 0.76 m past y_back above the +7.15 m barrel crown to bury diagonal 1 m hole edges.
    add_box(
        bm,
        -6.30,
        6.30,
        y_back - 0.76,
        y_front + 0.04,
        8.24,
        8.66,
        MAT_STONE,
        COL_TUN_STONE_MID,
        COL_TUN_STONE_HI,
        bevel=0.04,
        srgb_color=True,
    )
    add_box(
        bm,
        -6.25,
        6.25,
        y_back - 0.76,
        y_back + 0.04,
        7.16,
        8.26,
        MAT_STONE,
        COL_TUN_STONE_BASE,
        COL_TUN_STONE_MID,
        bevel=0.04,
        srgb_color=True,
    )
    # Flanking corner pier capstones framing the headwall skyline
    for side in (-1.0, 1.0):
        px0, px1 = lr(side, 5.25, 6.42)
        add_box(
            bm,
            px0,
            px1,
            y_back,
            y_front + 0.16,
            8.24,
            8.76,
            MAT_STONE,
            COL_TUN_STONE_HI,
            COL_TUN_KEYSTONE,
            bevel=0.04,
            srgb_color=True,
        )
    # Central carved alpine keystone crest plaque rising to Z = +8.80 m
    add_box(
        bm,
        -1.85,
        1.85,
        y_back,
        y_front + 0.34,
        7.52,
        8.80,
        MAT_STONE,
        COL_TUN_STONE_HI,
        COL_TUN_KEYSTONE,
        bevel=0.05,
        srgb_color=True,
    )

    # 6. Warm entrance lantern sconces just inside the portal opening
    for side in (-1.0, 1.0):
        wx = side * (TUN_CLEAR_X - 0.02)
        in_x = side * (TUN_CLEAR_X - 0.34)
        add_box(
            bm,
            min(wx, in_x),
            max(wx, in_x),
            0.72,
            1.24,
            2.86,
            2.98,
            MAT_STONE,
            COL_TUN_IRON,
            COL_TUN_IRON,
            bevel=0.02,
            srgb_color=True,
        )
        add_box(
            bm,
            min(wx, in_x),
            max(wx, in_x),
            0.70,
            1.26,
            3.44,
            3.58,
            MAT_STONE,
            COL_TUN_IRON,
            COL_TUN_IRON,
            bevel=0.02,
            srgb_color=True,
        )
        gx_lo = min(side * (TUN_CLEAR_X - 0.08), side * (TUN_CLEAR_X - 0.31))
        gx_hi = max(side * (TUN_CLEAR_X - 0.08), side * (TUN_CLEAR_X - 0.31))
        add_box(
            bm,
            gx_lo,
            gx_hi,
            0.78,
            1.18,
            2.98,
            3.44,
            MAT_LANTERN,
            COL_TUN_LANTERN,
            COL_TUN_LANTERN,
            bevel=0.03,
            srgb_color=True,
        )

    return finalize_mesh(bm, "pp_rock_tunnel_portal", mats, edge_split_deg=44.0)


# ---------------------------------------------------------------------------
# Finalize, materials, export, verify & 4-panel preview render
# ---------------------------------------------------------------------------


def finalize_mesh(
    bm: bmesh.types.BMesh,
    name: str,
    mats: list[bpy.types.Material],
    edge_split_deg: float = 50.0,
) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    # Ensure active color attribute is named "Col" for glTF COLOR_0 export
    if mesh.color_attributes:
        mesh.color_attributes[0].name = "Col"
        mesh.color_attributes.active_color_index = 0
        mesh.color_attributes.render_color_index = 0

    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Selective EdgeSplit for crisp masonry bevels & smooth vaults/rocks
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.split_angle = math.radians(edge_split_deg)
    mod.use_edge_angle = True
    bpy.ops.object.modifier_apply(modifier=mod.name)

    # Strip unused material slots cleanly so each exported glTF has minimal materials
    used = {p.material_index for p in obj.data.polygons}
    for slot_idx in reversed(range(len(obj.data.materials))):
        if slot_idx not in used:
            obj.active_material_index = slot_idx
            bpy.ops.object.material_slot_remove()

    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    print(f"built {name}: tris={tris}, mats={[m.name for m in obj.data.materials]}")
    return obj


def make_textured_material(name: str, tex_file: str, roughness: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(os.path.join(TEX_DIR, tex_file), check_existing=True)
    vc = nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_lantern_material() -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Tunnel_Lantern")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (1.0, 0.78, 0.38, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.85
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (1.0, 0.68, 0.24, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 1.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


TEX_MAP = {
    "Gallery_Stone": "bridge_stone.png",
    "Gallery_Timber": "bridge_plank.png",
    "Gallery_Rock": "rock_granite.png",
}


def export_gltf(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{obj.name}.gltf")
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
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
    )
    try:
        ret = bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        ret = bpy.ops.export_scene.gltf(**kw)
    if ret != {"FINISHED"}:
        raise RuntimeError(f"export failed for {obj.name}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Clean up any stray copied PNGs and point image URIs cleanly to ../textures/
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "plank" in raw:
            tname = "bridge_plank.png"
        elif "granite" in raw or "rock" in raw:
            tname = "rock_granite.png"
        else:
            tname = "bridge_stone.png"
        img["uri"] = f"../textures/{tname}"
        img["name"] = tname
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        mat["doubleSided"] = False
        mat["alphaMode"] = "OPAQUE"
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        if mat.get("name") == "Tunnel_Lantern":
            pbr["baseColorFactor"] = [1.0, 0.78, 0.38, 1.0]
            pbr["roughnessFactor"] = 0.85
            mat["emissiveFactor"] = [0.95, 0.64, 0.24]
        else:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
            pbr["roughnessFactor"] = 0.96
            mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    if any("KHR_materials_specular" in m.get("extensions", {}) for m in doc.get("materials", [])):
        used_ext = doc.setdefault("extensionsUsed", [])
        if "KHR_materials_specular" not in used_ext:
            used_ext.append("KHR_materials_specular")

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    return inspect_gltf(path, obj.name)


def inspect_gltf(path: str, asset_id: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mats = doc.get("materials", [])
    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    total_tris = 0
    surfaces = []
    has_c1 = False

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        pacc = accessors[attrs["POSITION"]]
        pbv = views[pacc["bufferView"]]
        pstart = pbv.get("byteOffset", 0) + pacc.get("byteOffset", 0)
        pstride = pbv.get("byteStride", 12)
        for i in range(pacc["count"]):
            x, y, z = struct.unpack_from("<fff", blob, pstart + i * pstride)
            mins[0], maxs[0] = min(mins[0], x), max(maxs[0], x)
            mins[1], maxs[1] = min(mins[1], y), max(maxs[1], y)
            mins[2], maxs[2] = min(mins[2], z), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        tris = accessors[prim["indices"]]["count"] // 3
        total_tris += tris
        mname = mats[prim["material"]]["name"] if "material" in prim else "default"
        min_col_lin = None
        if "COLOR_0" in attrs:
            cacc = accessors[attrs["COLOR_0"]]
            cbv = views[cacc["bufferView"]]
            cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            ctype = cacc["componentType"]
            cnum = 4 if cacc["type"] == "VEC4" else 3
            if ctype == 5123:  # UNSIGNED_SHORT
                cstride = cbv.get("byteStride", 2 * cnum)
                cmin = 1.0
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{cnum}H", blob, cstart + i * cstride)
                    cmin = min(cmin, vals[0] / 65535.0, vals[1] / 65535.0, vals[2] / 65535.0)
                min_col_lin = round(cmin, 3)
            elif ctype == 5126:  # FLOAT
                cstride = cbv.get("byteStride", 4 * cnum)
                cmin = 1.0
                for i in range(cacc["count"]):
                    vals = struct.unpack_from(f"<{cnum}f", blob, cstart + i * cstride)
                    cmin = min(cmin, vals[0], vals[1], vals[2])
                min_col_lin = round(cmin, 3)
            if (asset_id in ("pp_rock_tunnel_bay", "pp_rock_tunnel_portal") or mname == "Gallery_Rock") and min_col_lin is not None:
                assert min_col_lin >= 0.27, f"{asset_id} {mname} COLOR_0 linear min {min_col_lin} < 0.27"
        surfaces.append({
            "material": mname,
            "triangles": tris,
            "transparency": "disabled",
            "alpha_scissor_threshold": 0.0,
            "cull_disabled": False,
            "vertex_color": "COLOR_0" in attrs,
            "min_color0_linear": min_col_lin,
        })

    assert not has_c1, f"{asset_id} unexpectedly exported COLOR_1"
    for node in doc.get("nodes", []):
        for xform_key in ("translation", "rotation", "scale", "matrix"):
            assert xform_key not in node, f"{asset_id} node has non-identity transform key {xform_key}"
    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return {
        "id": asset_id,
        "triangles": total_tris,
        "height_m": size[1],
        "footprint_radius_m": round(max_r, 3),
        "material_count": len(mats),
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_size_m": size,
        "surfaces": surfaces,
        "images": [img["uri"] for img in doc.get("images", [])],
    }


def render_preview(
    gal_obj: bpy.types.Object,
    bay_obj: bpy.types.Object,
    portal_obj: bpy.types.Object,
) -> str:
    """Render 4-panel verification contact sheet to tools/models/previews/pp_gallery.png."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.data.scenes.new("GalleryPreview")
    bpy.context.window.scene = scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 640
    scene.render.resolution_y = 360
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    # Bright alpine daylight world
    world = bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.48, 0.65, 0.80, 1.0)
        bg.inputs["Strength"].default_value = 0.95

    # Warm morning alpine sun shining from +X/+Y (through gallery colonnade!)
    sun_data = bpy.data.lights.new("Sun", type="SUN")
    sun_data.energy = 3.2
    sun_data.color = (1.0, 0.96, 0.88)
    sun = bpy.data.objects.new("Sun", sun_data)
    bpy.context.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(52.0), math.radians(-18.0), math.radians(-58.0))

    # Build two side-by-side showcase setups separated in X:
    # Setup A (X = 0): 3 tiled avalanche gallery bays + road strip + cliff bank
    # Setup B (X = 45): entrance portal + 2 rock tunnel bays + exit portal + road strip
    gal_obj.hide_render = True
    bay_obj.hide_render = True
    portal_obj.hide_render = True

    def spawn_copy(src: bpy.types.Object, loc: tuple[float, float, float], rot_z: float = 0.0):
        cp = bpy.data.objects.new(src.name + "_prev", src.data)
        cp.location = loc
        cp.rotation_euler = (0.0, 0.0, rot_z)
        bpy.context.collection.objects.link(cp)
        return cp

    # Road & meadow ground helper
    def add_plane(name: str, loc, sx, sy, col_rgb):
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=loc)
        p = bpy.context.active_object
        p.name = name
        p.scale = (sx, sy, 1.0)
        mat = bpy.data.materials.new(name + "_m")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (*col_rgb, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.95
        p.data.materials.append(mat)

    add_plane("GroundA", (0.0, 0.0, -0.05), 40.0, 46.0, (0.28, 0.38, 0.21))
    add_plane("RoadA", (0.0, 0.0, 0.01), 6.2, 46.0, (0.14, 0.14, 0.15))
    for k in (-1, 0, 1):
        spawn_copy(gal_obj, (0.0, k * BAY_LEN, 0.0))

    add_plane("GroundB", (50.0, 0.0, -0.05), 42.0, 46.0, (0.28, 0.38, 0.21))
    add_plane("RoadB", (50.0, 0.0, 0.01), 6.2, 46.0, (0.14, 0.14, 0.15))
    spawn_copy(portal_obj, (50.0, 10.0, 0.0), 0.0)       # Front portal facing +Y
    spawn_copy(bay_obj, (50.0, 4.0, 0.0), 0.0)
    spawn_copy(bay_obj, (50.0, -4.0, 0.0), 0.0)
    spawn_copy(portal_obj, (50.0, -10.0, 0.0), math.pi)  # Rear portal facing -Y

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 30.0
    cam = bpy.data.objects.new("Cam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    def aim_cam(loc, target, lens=30.0):
        cam_data.lens = lens
        cam.location = Vector(loc)
        direction = Vector(target) - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    panels = [
        ("p0.png", (19.0, 16.0, 8.2), (-0.5, 0.0, 3.2), 32.0),       # TL: Avalanche gallery 3-bay exterior
        ("p1.png", (0.6, 15.2, 2.7), (0.0, -8.0, 2.3), 26.0),        # TR: Rider's-eye through gallery
        ("p2.png", (68.0, 24.5, 9.0), (50.0, 3.0, 3.6), 34.0),       # BL: Tunnel portal + bays exterior
        ("p3.png", (50.4, 19.0, 2.6), (50.0, -6.0, 2.6), 26.0),      # BR: Rider's-eye into tunnel & lanterns
    ]
    tmp_paths = []
    for fname, loc, tgt, lens in panels:
        aim_cam(loc, tgt, lens)
        out_p = os.path.join(PREVIEW_DIR, "_gal_" + fname)
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        tmp_paths.append(out_p)

    # Stitch 2x2 contact sheet using Blender's image buffer
    imgs = [bpy.data.images.load(p) for p in tmp_paths]
    w, h = imgs[0].size
    sheet = bpy.data.images.new("sheet", width=w * 2, height=h * 2, alpha=False)
    import numpy as np

    buf = np.zeros((h * 2, w * 2, 4), dtype=np.float32)
    coords = [(h, 0), (h, w), (0, 0), (0, w)]  # TL, TR, BL, BR (Blender Y=0 is bottom)
    for img, (y0_px, x0_px) in zip(imgs, coords):
        arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
        buf[y0_px : y0_px + h, x0_px : x0_px + w, :] = arr
    # Crisp 2px dark divider lines
    buf[h - 1 : h + 1, :, :3] = 0.08
    buf[:, w - 1 : w + 1, :3] = 0.08
    sheet.pixels.foreach_set(buf.ravel())
    out_sheet = os.path.join(PREVIEW_DIR, "pp_gallery.png")
    sheet.filepath_raw = out_sheet
    sheet.file_format = "PNG"
    sheet.save()

    for p in tmp_paths:
        if os.path.isfile(p):
            os.remove(p)
    return out_sheet


def render_overburden_preview(
    bay_obj: bpy.types.Object,
    portal_obj: bpy.types.Object,
) -> str:
    """Render 4-panel verification sheet at tools/models/previews/pp_rock_tunnel_overburden.png.

    Setup A (X = 0): Portal + 2 Tiled Bays + Exit Portal framed inside a real arching
    alpine mountain terrain with crisp +/-4.65 m cut doorway holes behind the portals.
    Setup B (X = 70): Bare standalone cut-stone portal + vault bays on flat road datum
    so the clean stripped masonry collar (zero fake green turf dome) is clearly visible.
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.data.scenes.new("OverburdenPreview")
    bpy.context.window.scene = scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 640
    scene.render.resolution_y = 360
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    world = bpy.data.worlds.new("OverburdenWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.48, 0.65, 0.80, 1.0)
        bg.inputs["Strength"].default_value = 0.95

    sun_data = bpy.data.lights.new("OverburdenSun", type="SUN")
    sun_data.energy = 3.2
    sun_data.color = (1.0, 0.96, 0.88)
    sun = bpy.data.objects.new("OverburdenSun", sun_data)
    scene.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(52.0), math.radians(-18.0), math.radians(-58.0))

    def spawn_copy(src: bpy.types.Object, loc: tuple[float, float, float], rot_z: float = 0.0):
        cp = bpy.data.objects.new(src.name + "_ov", src.data)
        cp.location = loc
        cp.rotation_euler = (0.0, 0.0, rot_z)
        scene.collection.objects.link(cp)
        return cp

    def add_road(name: str, cx: float):
        bm_road = bmesh.new()
        v0 = bm_road.verts.new((cx - 3.2, -36.0, 0.01))
        v1 = bm_road.verts.new((cx + 3.2, -36.0, 0.01))
        v2 = bm_road.verts.new((cx + 3.2, 36.0, 0.01))
        v3 = bm_road.verts.new((cx - 3.2, 36.0, 0.01))
        bm_road.faces.new((v0, v1, v2, v3))
        road_mesh = bpy.data.meshes.new(name)
        bm_road.to_mesh(road_mesh)
        bm_road.free()
        road_mat = bpy.data.materials.new(name + "_m")
        r_bsdf = road_mat.node_tree.nodes.get("Principled BSDF")
        r_bsdf.inputs["Base Color"].default_value = (0.045, 0.052, 0.062, 1.0)
        r_bsdf.inputs["Roughness"].default_value = 0.96
        road_mesh.materials.append(road_mat)
        road_obj = bpy.data.objects.new(name, road_mesh)
        scene.collection.objects.link(road_obj)

    # Setup A (X = 0): Tunnel nested inside real arching alpine mountain with cut +/-4.65 m portal holes
    spawn_copy(portal_obj, (0.0, 10.0, 0.0), 0.0)
    spawn_copy(bay_obj, (0.0, 4.0, 0.0), 0.0)
    spawn_copy(bay_obj, (0.0, -4.0, 0.0), 0.0)
    spawn_copy(portal_obj, (0.0, -10.0, 0.0), math.pi)
    add_road("OvRoadA", 0.0)

    # Real alpine mountain arching smoothly over the tunnel bays (|Y| <= 9.0 m -> Z = 8.4..13.6 m)
    # and sloping down right onto the carved stone portal headwall (Z = 8.66..8.80 m) and
    # +/-8.2 m stepped wing-walls, with crisp +/-4.65 m doorway holes cut right behind the portals.
    bm_t = bmesh.new()
    xs = [-40.0 + i * 0.75 for i in range(107)]
    ys = [-32.0 + j * 0.75 for j in range(86)]
    t_grid = []
    for y in ys:
        abs_y = abs(y)
        # Mountain arch over the tunnel drops smoothly into the stone headwall collar (Y = 8..11.5 m)
        over_along = 1.0 - smoothstep(6.0, 12.2, abs_y)
        flank_along = 1.0 if abs_y <= 10.5 else (1.0 - smoothstep(10.5, 29.0, abs_y))
        row = []
        for x in xs:
            d = abs(x)
            dome_across = 1.0 - smoothstep(12.0, 36.0, d)
            # Crown rises to ~13.2 m over mid-tunnel and meets ~8.1 m right at the stone parapet collar
            z_over = 13.2 * (over_along ** 0.65) * dome_across
            # Flanking mountain slopes rise cleanly behind the +/-8.2 m stepped wing-walls
            flank_rise = smoothstep(5.2, 13.5, d) * (1.0 - smoothstep(18.0, 40.0, d))
            undul = 0.90 + 0.10 * math.sin(y * 0.13 + d * 0.10)
            z_flank = 14.0 * flank_along * flank_rise * undul
            z = -0.04 + max(z_over, z_flank)
            row.append(bm_t.verts.new((x, y, z)))
        t_grid.append(row)

    t_faces = []
    for j in range(len(ys) - 1):
        yc = 0.5 * (ys[j] + ys[j + 1])
        for i in range(len(xs) - 1):
            xc = 0.5 * (xs[i] + xs[i + 1])
            # Cut crisp +/-4.65 m terrain doorway hole where the sloping hillside drops across
            # the portal mouth (|Y| = 9.5..12.5 m), sealed 100% by the +/-8.2 m & Z=8.8 m stone collar!
            if abs(xc) < 4.65 and 9.6 < abs(yc) < 12.6:
                continue
            f = bm_t.faces.new((t_grid[j][i], t_grid[j][i + 1], t_grid[j + 1][i + 1], t_grid[j + 1][i]))
            f.smooth = True
            t_faces.append(f)

    col_layer = bm_t.loops.layers.color.verify()
    meadow_srgb = (0.31, 0.43, 0.21)
    meadow_hi = (0.39, 0.50, 0.25)
    rock_srgb = (0.47, 0.51, 0.55)
    for f in t_faces:
        f.normal_update()
        slope = 1.0 - max(0.0, min(1.0, f.normal.z))
        rock_w = smoothstep(0.24, 0.48, slope)
        for lp in f.loops:
            co = lp.vert.co
            g_col = lerp3(meadow_srgb, meadow_hi, max(0.0, min(1.0, co.z / 14.0)))
            lp[col_layer] = col4_srgb(lerp3(g_col, rock_srgb, rock_w))

    t_mesh = bpy.data.meshes.new("OvHillside")
    bm_t.to_mesh(t_mesh)
    bm_t.free()
    if t_mesh.color_attributes:
        t_mesh.color_attributes[0].name = "Col"
    t_mat = bpy.data.materials.new("OvHillside_m")
    nodes = t_mat.node_tree.nodes
    links = t_mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    vc = nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.96
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    t_mesh.materials.append(t_mat)
    t_obj = bpy.data.objects.new("OvHillside", t_mesh)
    scene.collection.objects.link(t_obj)

    # Setup B (X = 160): Bare standalone cut-stone portal + 2 bays (zero hillside) to inspect pure masonry
    bx = 160.0
    spawn_copy(portal_obj, (bx, 10.0, 0.0), 0.0)
    spawn_copy(bay_obj, (bx, 4.0, 0.0), 0.0)
    spawn_copy(bay_obj, (bx, -4.0, 0.0), 0.0)
    spawn_copy(portal_obj, (bx, -10.0, 0.0), math.pi)
    add_road("OvRoadB", bx)

    bm_g = bmesh.new()
    gv0 = bm_g.verts.new((bx - 24.0, -32.0, -0.04))
    gv1 = bm_g.verts.new((bx + 24.0, -32.0, -0.04))
    gv2 = bm_g.verts.new((bx + 24.0, 32.0, -0.04))
    gv3 = bm_g.verts.new((bx - 24.0, 32.0, -0.04))
    bm_g.faces.new((gv0, gv1, gv2, gv3))
    g_mesh = bpy.data.meshes.new("OvDatumB")
    bm_g.to_mesh(g_mesh)
    bm_g.free()
    g_mat = bpy.data.materials.new("OvDatumB_m")
    g_bsdf = g_mat.node_tree.nodes.get("Principled BSDF")
    g_bsdf.inputs["Base Color"].default_value = (0.18, 0.24, 0.14, 1.0)
    g_bsdf.inputs["Roughness"].default_value = 0.96
    g_mesh.materials.append(g_mat)
    scene.collection.objects.link(bpy.data.objects.new("OvDatumB", g_mesh))

    cam_data = bpy.data.cameras.new("OvCam")
    cam = bpy.data.objects.new("OvCam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam

    def aim_cam(loc, target, lens=30.0):
        cam_data.lens = lens
        cam.location = Vector(loc)
        direction = Vector(target) - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    panels = [
        # TL: Elevated 3/4 view of cut-stone portal sealed cleanly into real arching alpine mountain
        ("ov0.png", (19.0, 29.0, 14.5), (0.0, 4.0, 5.2), 30.0),
        # TR: Approaching cyclist 3/4 view of carved stone portal, voussoirs, crest & +/-8.2 m stepped wings
        ("ov1.png", (7.8, 27.5, 4.8), (0.0, 9.5, 4.6), 30.0),
        # BL: Bare standalone portal + 2 vault bays (proving zero fake green dome & clean 0.85 m stone casing)
        ("ov2.png", (bx + 19.5, 25.0, 12.0), (bx, 2.5, 4.2), 30.0),
        # BR: Rider's-eye interior vault check (open clearance, stone ribs, curbs, warm amber lanterns)
        ("ov3.png", (0.4, 17.5, 2.6), (0.0, -8.0, 2.6), 26.0),
    ]
    tmp_paths = []
    for fname, loc, tgt, lens in panels:
        aim_cam(loc, tgt, lens)
        out_p = os.path.join(PREVIEW_DIR, "_ov_" + fname)
        scene.render.filepath = out_p
        bpy.ops.render.render(write_still=True)
        tmp_paths.append(out_p)

    imgs = [bpy.data.images.load(p) for p in tmp_paths]
    w, h = imgs[0].size
    sheet = bpy.data.images.new("ov_sheet", width=w * 2, height=h * 2, alpha=False)
    import numpy as np

    buf = np.zeros((h * 2, w * 2, 4), dtype=np.float32)
    coords = [(h, 0), (h, w), (0, 0), (0, w)]
    for img, (y0_px, x0_px) in zip(imgs, coords):
        arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
        buf[y0_px : y0_px + h, x0_px : x0_px + w, :] = arr
    buf[h - 1 : h + 1, :, :3] = 0.08
    buf[:, w - 1 : w + 1, :3] = 0.08
    sheet.pixels.foreach_set(buf.ravel())
    out_sheet = os.path.join(PREVIEW_DIR, "pp_rock_tunnel_overburden.png")
    sheet.filepath_raw = out_sheet
    sheet.file_format = "PNG"
    sheet.save()

    for p in tmp_paths:
        if os.path.isfile(p):
            os.remove(p)
    return out_sheet


def main() -> None:
    do_export = "--export" in sys.argv
    tunnel_only = "--tunnel-only" in sys.argv
    bpy.ops.wm.read_factory_settings(use_empty=True)

    mats = [
        make_textured_material("Gallery_Stone", "bridge_stone.png", 0.96),
        make_textured_material("Gallery_Timber", "bridge_plank.png", 0.93),
        make_textured_material("Gallery_Rock", "rock_granite.png", 0.96),
        make_lantern_material(),
    ]

    gal = build_avalanche_gallery_bay(mats)
    bay = build_rock_tunnel_bay(mats)
    portal = build_rock_tunnel_portal(mats)

    stats = []
    if do_export:
        targets = (bay, portal) if tunnel_only else (gal, bay, portal)
        for obj in targets:
            stats.append(export_gltf(obj))
        stats_path = os.path.join(ROOT, "target", "pp_gallery_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(stats, f, indent=2)
            f.write("\n")
        print("Wrote stats:", stats_path)
        for s in stats:
            print(json.dumps(s))

    ov_sheet = render_overburden_preview(bay, portal)
    print("Rendered overburden preview:", ov_sheet)
    if not tunnel_only:
        sheet = render_preview(gal, bay, portal)
        print("Rendered preview:", sheet)


if __name__ == "__main__":
    main()
