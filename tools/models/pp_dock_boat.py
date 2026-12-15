# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (Details, Seamless Textures & Final Polish) for `pp_dock_boat` —
Weathered Timber River Dock & Moored Wooden Rowboat for the Millbrook gravel
towpath riverbank.

Coordinate contract (Blender Z-up, 1 unit = 1 m):
- Dock juts out riverward along +Y:
  - Dressed granite riverbank abutment & low stone landing step at Y = -0.78..+0.45 m
  - Planked timber dock deck (5.40 m x 2.20 m) from Y = 0.00..+5.40 m,
    X = -1.80..+0.40 m, deck surface at Z = +0.55 m
  - 8 chunky round timber pilings (4 tall corner mooring posts rising to
    Z = +1.35 m with coiled hemp rope rings, 4 inner support pilings capped
    at Z = +0.63 m), diagonal under-deck cross-bracing, and cast-iron cleats
  - Deep buried riverbank pilings & stone bank abutment extending cleanly down
    to Z = -2.50 m (closed bottom caps) so the dock seats solidly from a sloped
    riverbank out into the river water
- Stylized wooden clinker rowboat (~3.40 m long x 1.25 m wide, painted cream &
  alpine-blue gunwale trim, warm oak interior/thwarts/floorboards, oarlock pegs,
  and pair of resting wooden oars) moored alongside the dock on +X at Z ~ -0.15 m.

Textures (512x512 seamless matte travel-poster PNGs, sRGB luma 0.18..0.88):
- godot/assets/penguin-pass/textures/dock_boat_wood.png
- godot/assets/penguin-pass/textures/dock_boat_stone.png
- godot/assets/penguin-pass/textures/dock_boat_hull.png

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_dock_boat.py"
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

ASSET_ID = "pp_dock_boat"

# ---------------------------------------------------------------------------
# Key structural constants (Blender Z-up, metres)
# ---------------------------------------------------------------------------
ROOT_Z = -2.50          # Deep buried pilings & stone bank abutment bottom
DOCK_X_MIN = -1.80
DOCK_X_MAX = 0.40       # 2.20 m wide planked deck
DOCK_X_MID = 0.5 * (DOCK_X_MIN + DOCK_X_MAX)
DOCK_Y_START = 0.00
DOCK_Y_END = 5.40       # 5.40 m long timber deck
DECK_TOP_Z = 0.55       # Nominal dock deck surface
MOORING_TOP_Z = 1.35    # Tall corner mooring pilings top

# 3 clean external-texture materials
MAT_WOOD = 0
MAT_STONE = 1
MAT_HULL = 2

# ---------------------------------------------------------------------------
# Colour & deterministic periodic noise helpers
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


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
        val += amp * _vnoise(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def _paint_png(filename: str, size: int, pixel_fn) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(filename, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)
    lum_min = 1.0
    lum_max = 0.0
    lum_sum = 0.0
    for y in range(size):
        v = y / size
        for x in range(size):
            u = x / size
            r, g, b = pixel_fn(u, v)
            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            lum = srgb_lum((r, g, b))
            if lum < lum_min:
                lum_min = lum
            if lum > lum_max:
                lum_max = lum
            lum_sum += lum
            i = (y * size + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)
    avg = lum_sum / (size * size)
    assert 0.18 <= lum_min and lum_max <= 0.88, (
        f"{filename}: sRGB luma [{lum_min:.4f}, {lum_max:.4f}] outside [0.18, 0.88]"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={lum_min:.3f} avg={avg:.3f} max={lum_max:.3f})")
    return path


# ---------------------------------------------------------------------------
# 512x512 seamless procedural textures (dock_boat_*.png)
# ---------------------------------------------------------------------------


def generate_textures() -> dict[str, str]:
    """Generate 3 seamless 512x512 matte painterly textures strictly within
    sRGB luminance 0.18..0.88."""

    # 1) dock_boat_wood.png — sun-bleached weathered river-oak planks & piling grain
    #    Seamless in both U (along grain) and V (across boards).
    base_oak = hex_srgb(0xA68968)

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        boards = 6
        b_idx = int(v * boards) % boards
        bv = (v * boards) % 1.0
        bh = _hash2(b_idx, 3, 1.7)
        bwarm = _hash2(b_idx, 9, 4.3) - 0.5

        # Subtle longitudinal woodgrain streaks + gentle knot-wave
        warp = (_fbm(u, v, 3, 6, 2, 2.1) - 0.5) * 0.08
        grain_long = _fbm(u, (v + warp) % 1.0, 4, 24, 3, 7.3)
        grain_fine = _vnoise(u, v, 6, 48, 13.9)
        sun_bleach = _fbm(u, v, 3, 3, 2, 19.4)

        # Board-to-board weathered tonal step & soft bevel seam
        board_tone = 0.88 + 0.20 * bh
        seam = 1.0
        if bv < 0.045:
            seam = 0.72 + 0.28 * (bv / 0.045)
        elif bv > 0.955:
            seam = 0.76 + 0.24 * ((1.0 - bv) / 0.045)
        elif bv < 0.11:
            seam = 1.04  # Sunlit upper chamfer highlight

        # Occasional plank end-butt joint (staggered per board)
        butt_u = (u + 0.37 * b_idx + 0.13) % 1.0
        if butt_u < 0.012 or butt_u > 0.988:
            seam *= 0.80

        val = board_tone * (0.86 + 0.22 * grain_long + 0.06 * (grain_fine - 0.5)) * seam
        # Slight sun-bleached silvering on high spots
        silver = 0.07 * max(0.0, sun_bleach - 0.45)
        r = base_oak[0] * val + bwarm * 0.045 + silver * 0.95
        g = base_oak[1] * val + bwarm * 0.028 + silver * 0.98
        b = base_oak[2] * val - bwarm * 0.018 + silver * 1.05
        return (clamp(r, 0.20, 0.84), clamp(g, 0.20, 0.82), clamp(b, 0.18, 0.78))

    # 2) dock_boat_stone.png — dressed alpine granite masonry for riverbank abutment & steps
    base_stone = hex_srgb(0x8B939B)
    row_cuts = (
        (0.00, 0.33, 0.62, 0.86, 1.00),
        (0.00, 0.22, 0.52, 0.77, 1.00),
        (0.00, 0.36, 0.66, 0.89, 1.00),
        (0.00, 0.19, 0.48, 0.74, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        wob_v = (_fbm(u, v, 4, 4, 2, 3.1) - 0.5) * 0.018
        wob_u = (_fbm(u, v, 4, 4, 2, 8.7) - 0.5) * 0.016
        vv = (v + wob_v) % 1.0
        uu = (u + wob_u) % 1.0

        row = int(vv * rows) % rows
        v_loc = (vv * rows) % 1.0
        cuts = row_cuts[row]
        col = 0
        u0, u1 = 0.0, 1.0
        for ci in range(len(cuts) - 1):
            if cuts[ci] <= uu < cuts[ci + 1]:
                col = ci
                u0, u1 = cuts[ci], cuts[ci + 1]
                break

        h_blk = _hash2(col, row, 5.2)
        h_tint = _hash2(col + 17, row + 11, 9.4) - 0.5
        tone = 0.84 + 0.28 * h_blk

        # Broad painterly granite chisel planes
        n_broad = _fbm(u, v, 6, 6, 3, 11.3)
        n_chisel = _vnoise(u, v, 14, 14, 21.7)
        grain = 0.90 + 0.15 * n_broad + 0.05 * (n_chisel - 0.5)

        # Mortar / dressed joint grooves
        du = min(uu - u0, u1 - uu)
        dv = min(v_loc, 1.0 - v_loc)
        joint = 1.0
        if dv < 0.065:
            joint = min(joint, 0.58 + 0.42 * (dv / 0.065))
        if du < 0.018:
            joint = min(joint, 0.62 + 0.38 * (du / 0.018))

        # Sunlit top edge & cool underside edge per dressed block
        edge_hi = 1.05 if (0.85 < v_loc < 0.94) else (0.94 if (0.065 < v_loc < 0.14) else 1.0)
        val = tone * grain * joint * edge_hi

        r = base_stone[0] * val + h_tint * 0.036
        g = base_stone[1] * val + h_tint * 0.022
        b = base_stone[2] * val - h_tint * 0.028
        return (clamp(r, 0.24, 0.84), clamp(g, 0.25, 0.85), clamp(b, 0.27, 0.86))

    # 3) dock_boat_hull.png — horizontal U-seamless atlas bands for the rowboat & hardware:
    #    V in [0.00, 0.58): painted warm cream clinker lapstrake planking (5 courses)
    #    V in [0.58, 0.80): painted alpine-blue gunwale & sheer-strake trim (2 courses)
    #    V in [0.80, 0.91): braided sun-bleached hemp mooring rope
    #    V in [0.91, 1.00]: matte cast-iron cleat metal
    cream = hex_srgb(0xE3D9C5)
    blue = hex_srgb(0x3F739B)
    hemp = hex_srgb(0xCEB88B)
    iron = hex_srgb(0x3C4B5E)

    def hull_px(u: float, v: float) -> tuple[float, float, float]:
        brush = _fbm(u, v, 4, 16, 3, 5.1) - 0.5
        broad = _fbm(u, v, 3, 6, 2, 14.3) - 0.5

        if v < 0.58:
            # Cream painted clinker lapstrake courses (5 strakes)
            t = v / 0.58
            strakes = 5
            sv = (t * strakes) % 1.0
            s_idx = int(t * strakes) % strakes
            sh = 0.97 + 0.06 * _hash2(s_idx, 2, 3.7)
            # Crisp lapstrake overhang shadow at bottom of each strake, sunlit lip at top
            lap = 1.0
            if sv < 0.10:
                lap = 0.78 + 0.22 * (sv / 0.10)
            elif sv > 0.90:
                lap = 1.03
            val = sh * lap * (1.0 + 0.06 * brush + 0.04 * broad)
            return (
                clamp(cream[0] * val, 0.30, 0.87),
                clamp(cream[1] * val, 0.28, 0.85),
                clamp(cream[2] * val, 0.25, 0.81),
            )
        elif v < 0.80:
            # Alpine-blue painted gunwale & sheer-strake trim
            t = (v - 0.58) / 0.22
            sv = (t * 2.0) % 1.0
            lap = 0.84 + 0.16 * (sv / 0.10) if sv < 0.10 else (1.04 if sv > 0.88 else 1.0)
            val = lap * (1.0 + 0.09 * brush + 0.06 * broad)
            return (
                clamp(blue[0] * val, 0.20, 0.55),
                clamp(blue[1] * val, 0.32, 0.68),
                clamp(blue[2] * val, 0.44, 0.80),
            )
        elif v < 0.91:
            # Braided sun-bleached hemp rope diagonal strands (seamless in U)
            t = (v - 0.80) / 0.11
            phase = (u * 14.0 + t * 2.5) * 2.0 * math.pi
            strand = 0.86 + 0.18 * (0.5 + 0.5 * math.sin(phase))
            fib = 0.96 + 0.08 * _vnoise(u, v, 18, 12, 27.1)
            val = strand * fib
            return (
                clamp(hemp[0] * val, 0.45, 0.86),
                clamp(hemp[1] * val, 0.40, 0.82),
                clamp(hemp[2] * val, 0.30, 0.72),
            )
        else:
            # Matte cast-iron cleats (luma ~0.26..0.34, safely >= 0.18)
            forge = 0.94 + 0.14 * _fbm(u, v, 8, 8, 2, 31.4)
            return (
                clamp(iron[0] * forge, 0.20, 0.42),
                clamp(iron[1] * forge, 0.24, 0.48),
                clamp(iron[2] * forge, 0.30, 0.56),
            )

    return {
        "wood": _paint_png("dock_boat_wood.png", 512, wood_px),
        "stone": _paint_png("dock_boat_stone.png", 512, stone_px),
        "hull": _paint_png("dock_boat_hull.png", 512, hull_px),
    }


def make_textured_material(name: str, image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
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

    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# BMesh helpers (tag faces with uv_mode & tint_role for clean UVs + AO)
# ---------------------------------------------------------------------------


def _ensure_layers(bm: bmesh.types.BMesh):
    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.get("Col")
    if col_layer is None:
        col_layer = bm.loops.layers.color.new("Col")
    role_layer = bm.faces.layers.int.get("role")
    if role_layer is None:
        role_layer = bm.faces.layers.int.new("role")
    return uv_layer, col_layer, role_layer


# Face roles drive semantic UVs & vertex-colour tinting (all linear COLOR_0 >= 0.27)
ROLE_PLANK = 1      # Sun-bleached dock planks & stringers (MAT_WOOD)
ROLE_PILING = 2     # Deeper damp-weathered pilings & braces (MAT_WOOD)
ROLE_STONE = 3      # Dressed riverbank granite abutment & steps (MAT_STONE)
ROLE_BOAT_OAK = 4   # Warm honey-oak boat interior, thwarts, floorboards, keel, oars (MAT_WOOD)
ROLE_HULL_CREAM = 5 # Cream clinker hull exterior (MAT_HULL, V in 0.02..0.56)
ROLE_HULL_BLUE = 6  # Alpine-blue gunwale & sheer strake (MAT_HULL, V in 0.60..0.78)
ROLE_ROPE = 7       # Hemp mooring coils & bow line (MAT_HULL, V in 0.81..0.90)
ROLE_IRON = 8       # Cast-iron dock cleats & oarlocks (MAT_HULL, V in 0.92..0.99)


def add_face_oriented(
    bm: bmesh.types.BMesh,
    verts: list[bmesh.types.BMVert],
    expected_normal: Vector,
    mat_idx: int,
    role: int,
    role_layer,
    smooth: bool = True,
) -> bmesh.types.BMFace | None:
    try:
        f = bm.faces.new(verts)
    except ValueError:
        return None
    f.normal_update()
    if f.normal.dot(expected_normal) < 0.0:
        f.normal_flip()
        f.normal_update()
    f.material_index = mat_idx
    f.smooth = smooth
    f[role_layer] = role
    return f


def add_box(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    role: int,
    role_layer,
    bevel: float = 0.0,
    xform: Matrix | None = None,
    smooth: bool = True,
) -> list[bmesh.types.BMFace]:
    cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
    sx, sy, sz = x1 - x0, y1 - y0, z1 - z0
    m = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((sx, sy, sz, 1.0))
    if xform is not None:
        m = xform @ m
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    verts = res["verts"]
    vset = set(verts)
    faces = [f for f in bm.faces if all(v in vset for v in f.verts)]
    edges = [e for e in bm.edges if e.verts[0] in vset and e.verts[1] in vset]

    for f in faces:
        f.material_index = mat_idx
        f.smooth = smooth
        f[role_layer] = role

    if bevel > 0.0:
        bev = bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=bevel,
            offset_type="OFFSET",
            segments=1,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        faces = list(set(faces) | set(bev.get("faces", [])))

    for f in faces:
        if f.is_valid:
            f.material_index = mat_idx
            f.smooth = smooth
            f[role_layer] = role
    return [f for f in faces if f.is_valid]


def add_tapered_prism(
    bm: bmesh.types.BMesh,
    x0_bot: float,
    x1_bot: float,
    y0_bot: float,
    y1_bot: float,
    z0: float,
    x0_top: float,
    x1_top: float,
    y0_top: float,
    y1_top: float,
    z1: float,
    mat_idx: int,
    role: int,
    role_layer,
    bevel: float = 0.0,
) -> None:
    vb = [
        bm.verts.new((x0_bot, y0_bot, z0)),
        bm.verts.new((x1_bot, y0_bot, z0)),
        bm.verts.new((x1_bot, y1_bot, z0)),
        bm.verts.new((x0_bot, y1_bot, z0)),
    ]
    vt = [
        bm.verts.new((x0_top, y0_top, z1)),
        bm.verts.new((x1_top, y0_top, z1)),
        bm.verts.new((x1_top, y1_top, z1)),
        bm.verts.new((x0_top, y1_top, z1)),
    ]
    faces = []
    f_bot = add_face_oriented(bm, [vb[0], vb[3], vb[2], vb[1]], Vector((0, 0, -1)), mat_idx, role, role_layer, True)
    if f_bot:
        faces.append(f_bot)
    f_top = add_face_oriented(bm, [vt[0], vt[1], vt[2], vt[3]], Vector((0, 0, 1)), mat_idx, role, role_layer, True)
    if f_top:
        faces.append(f_top)
    side_norms = [Vector((0, -1, 0)), Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((-1, 0, 0))]
    for i in range(4):
        j = (i + 1) % 4
        fs = add_face_oriented(bm, [vb[i], vb[j], vt[j], vt[i]], side_norms[i], mat_idx, role, role_layer, True)
        if fs:
            faces.append(fs)

    if bevel > 0.0:
        edges = list({e for f in faces for e in f.edges})
        bev = bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=bevel,
            offset_type="OFFSET",
            segments=1,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        for f in bev.get("faces", []):
            if f.is_valid:
                f.material_index = mat_idx
                f.smooth = True
                f[role_layer] = role


def add_piling(
    bm: bmesh.types.BMesh,
    cx: float,
    cy: float,
    z_bot: float,
    z_top: float,
    r_bot: float,
    r_top: float,
    role_layer,
    segs: int = 10,
    cap_bevel_h: float = 0.04,
) -> None:
    """Smooth-shaded round timber piling with closed bottom cap at z_bot and chamfered crown."""
    rings = [
        (z_bot, r_bot),
        (0.0, 0.5 * (r_bot + r_top) * 1.02),
        (z_top - cap_bevel_h, r_top),
        (z_top, r_top * 0.78),
    ]
    ring_verts: list[list[bmesh.types.BMVert]] = []
    for rz, rr in rings:
        rv = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            rv.append(bm.verts.new((cx + rr * math.cos(a), cy + rr * math.sin(a), rz)))
        ring_verts.append(rv)

    for ri in range(len(rings) - 1):
        r0, r1 = ring_verts[ri], ring_verts[ri + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            a_mid = 2.0 * math.pi * (s + 0.5) / segs
            exp = Vector((math.cos(a_mid), math.sin(a_mid), 0.0))
            add_face_oriented(bm, [r0[s], r0[sn], r1[sn], r1[s]], exp, MAT_WOOD, ROLE_PILING, role_layer, smooth=True)

    # Closed bottom cap (-Z) and top cap (+Z)
    add_face_oriented(bm, list(reversed(ring_verts[0])), Vector((0, 0, -1)), MAT_WOOD, ROLE_PILING, role_layer, smooth=True)
    add_face_oriented(bm, ring_verts[-1], Vector((0, 0, 1)), MAT_WOOD, ROLE_PILING, role_layer, smooth=True)


def add_torus_coil(
    bm: bmesh.types.BMesh,
    cx: float,
    cy: float,
    cz: float,
    major_r: float,
    minor_r: float,
    role_layer,
    major_segs: int = 10,
    minor_segs: int = 5,
    tilt_x: float = 0.0,
) -> None:
    """Smooth-shaded hemp rope coil wrapped around a mooring piling."""
    rot = Matrix.Rotation(tilt_x, 4, "X")
    rings = []
    for i in range(major_segs):
        theta = 2.0 * math.pi * i / major_segs
        ct, st = math.cos(theta), math.sin(theta)
        ring = []
        for j in range(minor_segs):
            phi = 2.0 * math.pi * j / minor_segs
            cp, sp = math.cos(phi), math.sin(phi)
            r = major_r + minor_r * cp
            p = Vector((r * ct, r * st, minor_r * sp))
            p = rot @ p + Vector((cx, cy, cz))
            ring.append(bm.verts.new(p))
        rings.append(ring)

    for i in range(major_segs):
        inext = (i + 1) % major_segs
        theta = 2.0 * math.pi * (i + 0.5) / major_segs
        c_dir = Vector((math.cos(theta), math.sin(theta), 0.0))
        for j in range(minor_segs):
            jnext = (j + 1) % minor_segs
            phi = 2.0 * math.pi * (j + 0.5) / minor_segs
            out_n = rot.to_3x3() @ (c_dir * math.cos(phi) + Vector((0, 0, math.sin(phi))))
            add_face_oriented(
                bm,
                [rings[i][j], rings[inext][j], rings[inext][jnext], rings[i][jnext]],
                out_n,
                MAT_HULL,
                ROLE_ROPE,
                role_layer,
                smooth=True,
            )


def add_tube_along_points(
    bm: bmesh.types.BMesh,
    points: list[Vector],
    radius: float,
    mat_idx: int,
    role: int,
    role_layer,
    segs: int = 6,
    cap_ends: bool = True,
) -> None:
    rings = []
    n_pts = len(points)
    for idx, p in enumerate(points):
        if idx == 0:
            t = (points[1] - points[0]).normalized()
        elif idx == n_pts - 1:
            t = (points[-1] - points[-2]).normalized()
        else:
            t = (points[idx + 1] - points[idx - 1]).normalized()
        ref = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
        u = t.cross(ref).normalized()
        v = t.cross(u).normalized()
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            offset = (u * math.cos(a) + v * math.sin(a)) * radius
            ring.append(bm.verts.new(p + offset))
        rings.append(ring)

    for idx in range(n_pts - 1):
        r0, r1 = rings[idx], rings[idx + 1]
        cm = 0.5 * (points[idx] + points[idx + 1])
        for s in range(segs):
            sn = (s + 1) % segs
            mid = 0.25 * (r0[s].co + r0[sn].co + r1[sn].co + r1[s].co)
            exp = (mid - cm).normalized()
            add_face_oriented(bm, [r0[s], r0[sn], r1[sn], r1[s]], exp, mat_idx, role, role_layer, smooth=True)

    if cap_ends:
        add_face_oriented(bm, list(reversed(rings[0])), (points[0] - points[1]).normalized(), mat_idx, role, role_layer, True)
        add_face_oriented(bm, rings[-1], (points[-1] - points[-2]).normalized(), mat_idx, role, role_layer, True)


# ---------------------------------------------------------------------------
# Dock builder
# ---------------------------------------------------------------------------


def build_dock(bm: bmesh.types.BMesh, role_layer) -> None:
    # 1) Dressed granite riverbank abutment & low landing step (buried cleanly to ROOT_Z = -2.50 m)
    add_tapered_prism(
        bm,
        x0_bot=DOCK_X_MIN - 0.14,
        x1_bot=DOCK_X_MAX + 0.14,
        y0_bot=-0.52,
        y1_bot=0.45,
        z0=ROOT_Z,
        x0_top=DOCK_X_MIN - 0.04,
        x1_top=DOCK_X_MAX + 0.04,
        y0_top=-0.38,
        y1_top=0.22,
        z1=DECK_TOP_Z - 0.02,
        mat_idx=MAT_STONE,
        role=ROLE_STONE,
        role_layer=role_layer,
        bevel=0.028,
    )
    add_tapered_prism(
        bm,
        x0_bot=DOCK_X_MIN + 0.12,
        x1_bot=DOCK_X_MAX - 0.12,
        y0_bot=-0.78,
        y1_bot=-0.30,
        z0=ROOT_Z,
        x0_top=DOCK_X_MIN + 0.16,
        x1_top=DOCK_X_MAX - 0.16,
        y0_top=-0.68,
        y1_top=-0.34,
        z1=0.28,
        mat_idx=MAT_STONE,
        role=ROLE_STONE,
        role_layer=role_layer,
        bevel=0.024,
    )
    # Flanking dressed stone wing curbs at bank entrance
    for sx0, sx1 in [(DOCK_X_MIN - 0.10, DOCK_X_MIN + 0.16), (DOCK_X_MAX - 0.16, DOCK_X_MAX + 0.10)]:
        add_box(bm, sx0, sx1, -0.62, 0.12, 0.20, 0.64, MAT_STONE, ROLE_STONE, role_layer, bevel=0.02)

    # 2) Longitudinal timber stringers / joists under deck planks (crisp un-beveled under-structure)
    for sx in (DOCK_X_MIN + 0.10, DOCK_X_MID, DOCK_X_MAX - 0.10):
        add_box(
            bm,
            sx - 0.075,
            sx + 0.075,
            DOCK_Y_START + 0.04,
            DOCK_Y_END - 0.06,
            DECK_TOP_Z - 0.23,
            DECK_TOP_Z - 0.065,
            MAT_WOOD,
            ROLE_PLANK,
            role_layer,
            bevel=0.0,
        )

    # Outer fascia rub-rails along both sides of the dock
    for fx0, fx1 in [(DOCK_X_MIN - 0.03, DOCK_X_MIN + 0.04), (DOCK_X_MAX - 0.04, DOCK_X_MAX + 0.03)]:
        add_box(
            bm,
            fx0,
            fx1,
            DOCK_Y_START + 0.02,
            DOCK_Y_END + 0.01,
            DECK_TOP_Z - 0.18,
            DECK_TOP_Z - 0.02,
            MAT_WOOD,
            ROLE_PILING,
            role_layer,
            bevel=0.0,
        )

    # 3) 8 chunky round timber pilings (4 pairs along Y), all buried to ROOT_Z = -2.50 m
    piling_ys = [0.48, 2.02, 3.56, 5.10]
    piling_xs = [DOCK_X_MIN - 0.04, DOCK_X_MAX + 0.04]

    for yi, py in enumerate(piling_ys):
        # Transverse pile-cap cross-beam tying left & right pilings
        add_box(
            bm,
            DOCK_X_MIN - 0.18,
            DOCK_X_MAX + 0.18,
            py - 0.08,
            py + 0.08,
            DECK_TOP_Z - 0.34,
            DECK_TOP_Z - 0.18,
            MAT_WOOD,
            ROLE_PILING,
            role_layer,
            bevel=0.0,
        )
        # Diagonal timber X-bracing between pilings
        if yi >= 1:
            for sign in (-1.0, 1.0):
                p_a = Vector((piling_xs[0] + 0.08, py, DECK_TOP_Z - 0.30 if sign > 0 else -0.45))
                p_b = Vector((piling_xs[1] - 0.08, py, -0.45 if sign > 0 else DECK_TOP_Z - 0.30))
                mid = 0.5 * (p_a + p_b)
                vec = p_b - p_a
                ang = math.atan2(vec.z, vec.x)
                xf = Matrix.Translation(mid) @ Matrix.Rotation(-ang, 4, "Y")
                add_box(
                    bm,
                    -0.5 * vec.length,
                    0.5 * vec.length,
                    -0.045,
                    0.045,
                    -0.055,
                    0.055,
                    MAT_WOOD,
                    ROLE_PILING,
                    role_layer,
                    bevel=0.0,
                    xform=xf,
                )

        for px in piling_xs:
            is_corner = yi in (0, 3)
            z_top = MOORING_TOP_Z if is_corner else (DECK_TOP_Z + 0.08)
            r_top = 0.125 if is_corner else 0.115
            add_piling(bm, px, py, ROOT_Z, z_top, r_top * 1.18, r_top, role_layer, segs=10)

            # Coiled hemp rope rings on the 4 tall corner mooring posts
            if is_corner:
                for ring_i in range(3):
                    add_torus_coil(
                        bm,
                        px,
                        py,
                        0.96 + ring_i * 0.058,
                        major_r=r_top + 0.022,
                        minor_r=0.027,
                        role_layer=role_layer,
                        major_segs=10,
                        minor_segs=5,
                        tilt_x=math.radians(3.0 if ring_i % 2 == 0 else -2.5),
                    )

    # 4) Planked timber dock deck (18 chunky chamfered transverse planks from Y = 0.00..5.40 m)
    n_planks = 18
    pitch = (DOCK_Y_END - DOCK_Y_START) / n_planks
    plank_w = pitch - 0.024
    for i in range(n_planks):
        y0 = DOCK_Y_START + i * pitch + 0.012
        y1 = y0 + plank_w
        jitter_l = 0.024 * math.sin(i * 2.13)
        jitter_r = 0.024 * math.cos(i * 1.77)
        jitter_z = 0.004 * math.sin(i * 3.1)
        add_box(
            bm,
            DOCK_X_MIN - 0.02 + jitter_l,
            DOCK_X_MAX + 0.02 + jitter_r,
            y0,
            y1,
            DECK_TOP_Z - 0.068 + jitter_z,
            DECK_TOP_Z + jitter_z,
            MAT_WOOD,
            ROLE_PLANK,
            role_layer,
            bevel=0.009,
        )

    # 5) Cast-iron double-horned mooring cleats along the boat-facing (+X) dock edge
    for cy in (1.25, 4.30):
        # Base plate
        add_box(bm, DOCK_X_MAX - 0.17, DOCK_X_MAX - 0.03, cy - 0.09, cy + 0.09, DECK_TOP_Z, DECK_TOP_Z + 0.024, MAT_HULL, ROLE_IRON, role_layer, bevel=0.0)
        # Central waist
        add_box(bm, DOCK_X_MAX - 0.135, DOCK_X_MAX - 0.065, cy - 0.055, cy + 0.055, DECK_TOP_Z + 0.02, DECK_TOP_Z + 0.062, MAT_HULL, ROLE_IRON, role_layer, bevel=0.0)
        # Tapered double-horned cleat bar
        add_box(bm, DOCK_X_MAX - 0.135, DOCK_X_MAX - 0.065, cy - 0.185, cy + 0.185, DECK_TOP_Z + 0.056, DECK_TOP_Z + 0.100, MAT_HULL, ROLE_IRON, role_layer, bevel=0.01)


# ---------------------------------------------------------------------------
# Stylized wooden clinker rowboat + resting wooden oars
# ---------------------------------------------------------------------------


def build_rowboat(bm: bmesh.types.BMesh, role_layer) -> Vector:
    """Build a ~3.40 m x 1.25 m smooth-shaded wooden clinker rowboat moored
    alongside the +X dock edge, floating at Z ~ -0.15 m."""
    boat_cx = DOCK_X_MAX + 0.88   # +1.28 m
    boat_cy = 2.95
    boat_z0 = -0.15
    boat_yaw = math.radians(-4.5)
    boat_xf = Matrix.Translation((boat_cx, boat_cy, boat_z0)) @ Matrix.Rotation(boat_yaw, 4, "Z")

    stations = [
        (-1.65, 0.34, -0.14, 0.34),  # Transom stern
        (-1.25, 0.50, -0.19, 0.30),
        (-0.65, 0.60, -0.22, 0.27),
        ( 0.00, 0.625, -0.23, 0.26), # Midships max beam (1.25 m)
        ( 0.65, 0.56, -0.21, 0.29),
        ( 1.20, 0.37, -0.16, 0.35),
        ( 1.56, 0.14, -0.07, 0.41),
        ( 1.75, 0.025, 0.08, 0.46),  # Flared pointed stem / bow
    ]

    profile = [
        (0.00, 0.00, 0.000),  # Keel centerline
        (0.36, 0.08, 0.007),  # Garboard strake
        (0.64, 0.26, 0.013),  # Bilge turn strake
        (0.84, 0.52, 0.013),  # Lower topside strake
        (0.95, 0.78, 0.011),  # Upper topside strake
        (1.00, 1.00, 0.000),  # Gunwale edge
    ]
    n_prof = len(profile)
    hull_thick = 0.042

    def hull_pt(st_idx: int, p_idx: int, side: float, inner: bool) -> Vector:
        y, hb, kz, sz = stations[st_idx]
        wf, hf, bump = profile[p_idx]
        x = side * (hb * wf + (bump if not inner and hb > 0.08 else 0.0))
        z = kz + (sz - kz) * hf
        if inner:
            if p_idx == 0:
                z += hull_thick
            else:
                shrink = max(0.0, 1.0 - hull_thick / max(hb, 0.08))
                x = side * hb * wf * shrink
                z += hull_thick * (1.0 - 0.65 * hf)
                if p_idx == n_prof - 1:
                    z = sz - 0.005
            if st_idx == 0:
                y += hull_thick
            elif st_idx == len(stations) - 1:
                y -= hull_thick * 1.4
        return boat_xf @ Vector((x, y, z))

    def build_station_rings(inner: bool) -> list[list[bmesh.types.BMVert]]:
        rings = []
        for si in range(len(stations)):
            ring = []
            for pi in range(n_prof - 1, 0, -1):
                ring.append(bm.verts.new(hull_pt(si, pi, -1.0, inner)))
            ring.append(bm.verts.new(hull_pt(si, 0, 0.0, inner)))
            for pi in range(1, n_prof):
                ring.append(bm.verts.new(hull_pt(si, pi, 1.0, inner)))
            rings.append(ring)
        return rings

    outer_rings = build_station_rings(inner=False)
    inner_rings = build_station_rings(inner=True)
    ring_len = len(outer_rings[0])

    # Outer clinker hull skin (cream strakes + alpine-blue top sheer strake)
    for si in range(len(stations) - 1):
        r0, r1 = outer_rings[si], outer_rings[si + 1]
        for k in range(ring_len - 1):
            is_sheer = (k == 0) or (k == ring_len - 2)
            role = ROLE_HULL_BLUE if is_sheer else ROLE_HULL_CREAM
            mid_local = boat_xf.inverted() @ (0.25 * (r0[k].co + r0[k + 1].co + r1[k + 1].co + r1[k].co))
            exp_world = boat_xf.to_3x3() @ Vector((mid_local.x, 0.0, mid_local.z - 0.35)).normalized()
            add_face_oriented(bm, [r0[k], r1[k], r1[k + 1], r0[k + 1]], exp_world, MAT_HULL, role, role_layer, smooth=True)

    # Inner hull skin (warm honey-oak interior)
    for si in range(len(stations) - 1):
        r0, r1 = inner_rings[si], inner_rings[si + 1]
        for k in range(ring_len - 1):
            mid_local = boat_xf.inverted() @ (0.25 * (r0[k].co + r0[k + 1].co + r1[k + 1].co + r1[k].co))
            exp_world = boat_xf.to_3x3() @ Vector((-mid_local.x, 0.0, 0.35 - mid_local.z)).normalized()
            add_face_oriented(bm, [r0[k], r0[k + 1], r1[k + 1], r1[k]], exp_world, MAT_WOOD, ROLE_BOAT_OAK, role_layer, smooth=True)

    # Gunwale cap rim (alpine-blue painted rim)
    for si in range(len(stations) - 1):
        for edge_k in (0, ring_len - 1):
            add_face_oriented(
                bm,
                [outer_rings[si][edge_k], outer_rings[si + 1][edge_k], inner_rings[si + 1][edge_k], inner_rings[si][edge_k]],
                Vector((0, 0, 1)),
                MAT_HULL,
                ROLE_HULL_BLUE,
                role_layer,
                smooth=True,
            )

    # Close stern transom & bow stem
    stern_out_n = boat_xf.to_3x3() @ Vector((0, -1, 0))
    stern_in_n = boat_xf.to_3x3() @ Vector((0, 1, 0))
    add_face_oriented(bm, outer_rings[0], stern_out_n, MAT_HULL, ROLE_HULL_CREAM, role_layer, smooth=True)
    add_face_oriented(bm, list(reversed(inner_rings[0])), stern_in_n, MAT_WOOD, ROLE_BOAT_OAK, role_layer, smooth=True)
    add_face_oriented(bm, [outer_rings[0][0], inner_rings[0][0], inner_rings[0][-1], outer_rings[0][-1]], Vector((0, 0, 1)), MAT_HULL, ROLE_HULL_BLUE, role_layer, smooth=True)

    bow_out_n = boat_xf.to_3x3() @ Vector((0, 1, 0))
    bow_in_n = boat_xf.to_3x3() @ Vector((0, -1, 0))
    add_face_oriented(bm, list(reversed(outer_rings[-1])), bow_out_n, MAT_HULL, ROLE_HULL_CREAM, role_layer, smooth=True)
    add_face_oriented(bm, inner_rings[-1], bow_in_n, MAT_WOOD, ROLE_BOAT_OAK, role_layer, smooth=True)
    add_face_oriented(bm, [outer_rings[-1][0], outer_rings[-1][-1], inner_rings[-1][-1], inner_rings[-1][0]], Vector((0, 0, 1)), MAT_HULL, ROLE_HULL_BLUE, role_layer, smooth=True)

    # Exterior oak keel spine (tucked cleanly under bow rocker)
    add_box(bm, -0.030, 0.030, -1.50, 1.12, -0.255, -0.17, MAT_WOOD, ROLE_BOAT_OAK, role_layer, bevel=0.0, xform=boat_xf)

    # Interior oak floorboards (3 longitudinal slats)
    for fx in (-0.16, 0.0, 0.16):
        add_box(bm, fx - 0.06, fx + 0.06, -1.20, 0.95, -0.165, -0.135, MAT_WOOD, ROLE_BOAT_OAK, role_layer, bevel=0.0, xform=boat_xf)

    # 3 transverse oak thwarts (benches)
    for ty0, ty1, thb, tz0, tz1 in [
        (-1.52, -1.16, 0.42, 0.12, 0.165),
        (-0.22,  0.14, 0.56, 0.09, 0.135),
        ( 0.95,  1.45, 0.31, 0.16, 0.205),
    ]:
        add_box(bm, -thb, thb, ty0, ty1, tz0, tz1, MAT_WOOD, ROLE_BOAT_OAK, role_layer, bevel=0.008, xform=boat_xf)

    # Cast-iron oarlock sockets on port & starboard gunwales midships
    for side in (-1.0, 1.0):
        ox = side * 0.605
        add_box(bm, ox - 0.022, ox + 0.022, -0.34, -0.26, 0.255, 0.315, MAT_HULL, ROLE_IRON, role_layer, bevel=0.0, xform=boat_xf)

    # Pair of resting wooden oars angled naturally inside the rowboat
    for side_sign, x_shift, y_shift, yaw_deg in [(-1.0, -0.16, -0.05, 8.0), (1.0, 0.18, 0.12, -6.5)]:
        oar_xf = (
            boat_xf
            @ Matrix.Translation((x_shift, y_shift, 0.19))
            @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
            @ Matrix.Rotation(math.radians(3.5 * side_sign), 4, "X")
        )
        p_handle = oar_xf @ Vector((0.0, -0.98, 0.02))
        p_collar = oar_xf @ Vector((0.0, 0.52, 0.01))
        add_tube_along_points(bm, [p_handle, p_collar], radius=0.021, mat_idx=MAT_WOOD, role=ROLE_BOAT_OAK, role_layer=role_layer, segs=6)
        add_box(bm, -0.068, 0.068, 0.48, 1.08, -0.010, 0.018, MAT_WOOD, ROLE_BOAT_OAK, role_layer, bevel=0.005, xform=oar_xf)

    # Bow mooring ring
    bow_ring = boat_xf @ Vector((0.0, 1.66, 0.44))
    add_torus_coil(bm, bow_ring.x, bow_ring.y, bow_ring.z, major_r=0.045, minor_r=0.014, role_layer=role_layer, major_segs=8, minor_segs=5)
    return bow_ring


def build_mooring_line(bm: bmesh.types.BMesh, bow_ring: Vector, role_layer) -> None:
    post_anchor = Vector((DOCK_X_MAX + 0.04, 5.10, 1.02))
    pts = []
    n_seg = 9
    for i in range(n_seg + 1):
        t = i / n_seg
        p = post_anchor.lerp(bow_ring, t)
        p.z -= 0.24 * math.sin(math.pi * t)
        pts.append(p)
    add_tube_along_points(bm, pts, radius=0.018, mat_idx=MAT_HULL, role=ROLE_ROPE, role_layer=role_layer, segs=6)


# ---------------------------------------------------------------------------
# Semantic UVs & smooth continuous linear COLOR_0 >= 0.27 AO
# ---------------------------------------------------------------------------


def paint_uvs_and_vertex_colors(bm: bmesh.types.BMesh, uv_layer, col_layer, role_layer) -> None:
    for f in bm.faces:
        role = f[role_layer]
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)

        for loop in f.loops:
            co = loop.vert.co

            # 1) Semantic UVs aligned to each texture's layout
            if role == ROLE_STONE:
                # World-aligned granite courses (4 courses per ~1.6 m)
                if az >= ax and az >= ay:
                    u, v = co.x * 0.55, co.y * 0.55
                elif ax >= ay:
                    u, v = co.y * 0.55, co.z * 0.62
                else:
                    u, v = co.x * 0.55, co.z * 0.62
            elif role in (ROLE_PLANK, ROLE_PILING, ROLE_BOAT_OAK):
                # Wood grain runs along X on deck planks/thwarts, Z on pilings, Y on boat/stringers
                if role == ROLE_PILING and az < 0.7:
                    u, v = co.z * 0.45, (co.x + co.y) * 0.85
                elif az >= ax and az >= ay:
                    u, v = co.x * 0.45, co.y * 0.65
                elif ax >= ay:
                    u, v = co.y * 0.45, co.z * 0.65
                else:
                    u, v = co.x * 0.45, co.z * 0.65
            elif role == ROLE_HULL_CREAM:
                # Cream clinker lapstrake band: V strictly inside [0.03, 0.55]
                u = (co.y - 1.2) * 0.42
                v = clamp(0.04 + ((co.z - (-0.40)) / 0.62) * 0.50, 0.03, 0.55)
            elif role == ROLE_HULL_BLUE:
                # Alpine-blue gunwale band: V strictly inside [0.61, 0.77]
                u = (co.y - 1.2) * 0.45
                v = clamp(0.62 + ((co.z - 0.05) / 0.35) * 0.14, 0.61, 0.77)
            elif role == ROLE_ROPE:
                # Braided hemp rope band: V strictly inside [0.815, 0.895]
                u = (co.x + co.y + co.z) * 1.4
                v = 0.855 + 0.032 * math.sin((co.x - co.y) * 6.0)
            else:
                # Cast-iron cleats & oarlocks: V strictly inside [0.925, 0.985]
                u = (co.x + co.y) * 1.2
                v = 0.955

            loop[uv_layer].uv = (u, v)

            # 2) Smooth continuous AO & subtle surface tint (sRGB >= 0.58 => linear COLOR_0 >= 0.295 >= 0.27)
            z_fac = clamp((co.z - ROOT_Z) / (MOORING_TOP_Z - ROOT_Z), 0.0, 1.0)
            up_fac = 0.5 + 0.5 * n.z
            # Under-deck ambient shadow under the dock planks (Z < 0.46 m inside dock footprint)
            in_dock_xy = (DOCK_X_MIN - 0.15 <= co.x <= DOCK_X_MAX + 0.15) and (0.0 <= co.y <= DOCK_Y_END)
            under_deck = 0.88 if (in_dock_xy and co.z < DECK_TOP_Z - 0.08) else 1.0

            base_ao = clamp((0.68 + 0.20 * z_fac + 0.10 * up_fac) * under_deck, 0.59, 0.99)

            if role == ROLE_PILING:
                # Damp darker river-soaked lower pilings, weathered brown above waterline
                damp = 0.86 if co.z < 0.05 else 0.94
                r = clamp(base_ao * damp * 0.90, 0.58, 0.95)
                g = clamp(base_ao * damp * 0.84, 0.57, 0.92)
                b = clamp(base_ao * damp * 0.78, 0.56, 0.88)
            elif role == ROLE_BOAT_OAK:
                # Warm honey-oak interior, thwarts, floorboards & oars
                r = clamp(base_ao * 1.06, 0.64, 1.00)
                g = clamp(base_ao * 0.92, 0.60, 0.94)
                b = clamp(base_ao * 0.74, 0.56, 0.82)
            elif role == ROLE_PLANK:
                # Sun-bleached warm weathered dock planks
                r = clamp(base_ao * 1.00, 0.60, 0.99)
                g = clamp(base_ao * 0.98, 0.60, 0.98)
                b = clamp(base_ao * 0.95, 0.59, 0.96)
            elif role == ROLE_STONE:
                # Cool damp waterline base, bright alpine granite steps & curbs
                damp = 0.90 if co.z < 0.0 else 1.00
                r = clamp(base_ao * damp * 0.98, 0.59, 0.98)
                g = clamp(base_ao * damp * 0.99, 0.60, 0.99)
                b = clamp(base_ao * damp * 1.01, 0.61, 1.00)
            else:
                # Hull cream, alpine-blue trim, hemp rope, cast iron — keep crisp sunlit fidelity
                r = clamp(base_ao * 1.02, 0.62, 1.00)
                g = clamp(base_ao * 1.02, 0.62, 1.00)
                b = clamp(base_ao * 1.02, 0.62, 1.00)

            loop[col_layer] = (r, g, b, 1.0)


def build_dock_boat_object(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer, col_layer, role_layer = _ensure_layers(bm)

    build_dock(bm, role_layer)
    bow_ring = build_rowboat(bm, role_layer)
    build_mooring_line(bm, bow_ring, role_layer)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    paint_uvs_and_vertex_colors(bm, uv_layer, col_layer, role_layer)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)

    # Default smooth shading + selective 45-degree EdgeSplit for crisp structural corners
    es = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    es.split_angle = math.radians(45.0)
    es.use_edge_angle = True
    es.use_edge_sharp = True

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=es.name)
    return obj


# ---------------------------------------------------------------------------
# glTF export + strict verification
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")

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
        raise RuntimeError(f"glTF export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Point external image URIs strictly to ../textures/dock_boat_*.png and delete stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "stone" in raw:
            name = "dock_boat_stone.png"
        elif "hull" in raw:
            name = "dock_boat_hull.png"
        else:
            name = "dock_boat_wood.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    # Strict opaque matte PBR contract
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        node.pop("translation", None)
        node.pop("rotation", None)
        node.pop("scale", None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def _read_accessor(doc: dict, blob: bytes, index: int):
    acc = doc["accessors"][index]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    atype = acc["type"]
    ctype = acc["componentType"]
    if atype == "VEC3" and ctype == 5126:
        stride = bv.get("byteStride") or 12
        return [struct.unpack_from("<3f", blob, start + i * stride) for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5123:
        stride = bv.get("byteStride") or 2
        return [struct.unpack_from("<H", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        stride = bv.get("byteStride") or 4
        return [struct.unpack_from("<I", blob, start + i * stride)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype == 5123:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 2)
        return [
            tuple(v / 65535.0 for v in struct.unpack_from(f"<{comps}H", blob, start + i * stride))
            for i in range(acc["count"])
        ]
    if atype in ("VEC3", "VEC4") and ctype == 5126:
        comps = 4 if atype == "VEC4" else 3
        stride = bv.get("byteStride") or (comps * 4)
        return [
            struct.unpack_from(f"<{comps}f", blob, start + i * stride)
            for i in range(acc["count"])
        ]
    raise RuntimeError(f"Unsupported accessor type={atype} componentType={ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    for img in doc.get("images", []):
        uri = img.get("uri", "")
        assert uri.startswith("../textures/dock_boat_"), f"bad image URI: {uri}"
        disk_path = os.path.normpath(os.path.join(MODELS_DIR, uri))
        assert os.path.isfile(disk_path), f"missing external texture: {disk_path}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] >= 0.96
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        assert spec == 0.0

    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    total_tris = 0
    c0_min = 1.0
    c0_max = 0.0
    surfaces = []

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs, "missing COLOR_0"
        assert "COLOR_1" not in attrs, "unexpected COLOR_1"
        assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"

        mat_name = doc["materials"][prim["material"]]["name"]
        positions = _read_accessor(doc, blob, attrs["POSITION"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for c in colors:
            c0_min = min(c0_min, min(c[:3]))
            c0_max = max(c0_max, max(c[:3]))

        tri_count = len(indices) // 3
        total_tris += tri_count
        surfaces.append(dict(material=mat_name, triangles=tri_count))

    assert c0_min >= 0.27, f"COLOR_0 min {c0_min:.4f} < 0.27"
    assert abs(mins[1] - ROOT_Z) < 0.02, f"buried piling min Y={mins[1]:.3f} != {ROOT_Z}"
    assert 2400 <= total_tris <= 4200, f"triangles={total_tris} outside target 2400..4200"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        triangles=total_tris,
        height_m=size[1],
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        buried_depth_m=round(mins[1], 3),
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
        material_count=len(doc["materials"]),
        surfaces=surfaces,
    )


# ---------------------------------------------------------------------------
# 3-panel final preview sheet (Hero 3/4 + Opposite 3/4 + Riverbank Slope Test)
# ---------------------------------------------------------------------------


def _make_preview_mat(name: str, rgba_val: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_val
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def _build_riverbank_slope_mesh() -> bpy.types.Object:
    """Create a realistic ~28-deg sloped grassy towpath riverbank descending into
    a gravel riverbed (-2.0 m) so Panel 3 proves zero floating pilings/abutment."""
    bm = bmesh.new()
    # Profile along Y: flat towpath (-4.5..-0.55 at Z=0.05), sloped bank (-0.55..+2.8 down to -1.75), riverbed (+2.8..+8.5 at -1.95)
    ys = [-4.2, -1.2, -0.45, 0.4, 1.5, 2.8, 5.8, 8.5]
    zs = [0.06, 0.05, 0.02, -0.42, -1.10, -1.75, -1.95, -2.00]
    xs = [-5.5, 5.5]
    grid = []
    for y, z in zip(ys, zs):
        row = [bm.verts.new((x, y, z)) for x in xs]
        grid.append(row)
    for i in range(len(ys) - 1):
        bm.faces.new([grid[i][0], grid[i][1], grid[i + 1][1], grid[i + 1][0]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("RiverbankSlope")
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new("RiverbankSlope", mesh)
    obj.data.materials.append(_make_preview_mat("RiverbankGrass", (0.28, 0.43, 0.22, 1.0), alpha=1.0))
    bpy.context.collection.objects.link(obj)
    return obj


def render_3panel_preview(src: bpy.types.Object) -> str:
    """Render 3 centered views (720x720 each) and stitch into a crisp 2160x720
    final preview sheet:
      Panel 1: Front 3/4 Hero (river & moored rowboat side)
      Panel 2: Opposite 3/4 (bank granite abutment, steps & diagonal braces)
      Panel 3: Riverbank 28-deg Slope-Grounding Test (with translucent river water)
    """
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    src.hide_render = False
    src.location = (0.0, 0.0, 0.0)
    src.rotation_euler = (0.0, 0.0, 0.0)

    # Translucent river water plane at Z = -0.15 m
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 2.2, -0.15))
    water = bpy.context.active_object
    water.scale = (14.0, 12.0, 1.0)
    water.data.materials.append(_make_preview_mat("RiverWater", (0.20, 0.45, 0.58, 1.0), alpha=0.45))

    # Sloped riverbank (shown only in Panel 3)
    bank = _build_riverbank_slope_mesh()
    bank.hide_render = True

    # Setup lighting & world
    scene = bpy.context.scene
    panel_w, panel_h = 720, 720
    scene.render.resolution_x = panel_w
    scene.render.resolution_y = panel_h
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.50, 0.65, 0.78, 1.0)
        bg.inputs[1].default_value = 0.88

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.9
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(-30))

    bpy.ops.object.light_add(type="AREA", location=(8.0, -9.0, 7.0))
    fill = bpy.context.active_object
    fill.data.energy = 380.0
    fill.data.size = 12.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(60), 0.0, math.radians(30))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 42.0
    cam.data.clip_start = 0.05
    cam.data.clip_end = 150.0
    scene.camera = cam

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 28

    panels = [
        # (name, cam_loc, cam_target, show_bank, water_alpha_loc)
        ("hero",     Vector(( 6.4,  8.6, 3.1)), Vector(( 0.0, 2.5, -0.25)), False),
        ("opposite", Vector((-6.2, -4.6, 3.0)), Vector((-0.2, 2.2, -0.35)), False),
        ("slope",    Vector(( 7.2, -2.6, 2.4)), Vector(( 0.0, 2.2, -0.35)), True),
    ]

    tmp_files = []
    for pname, cloc, ctgt, show_bank in panels:
        bank.hide_render = not show_bank
        water.location = (0.0, 4.0 if show_bank else 2.2, -0.15)
        _aim_camera(cam, cloc, ctgt)
        bpy.context.view_layer.update()
        tpath = os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{pname}.png")
        scene.render.filepath = tpath
        bpy.ops.render.render(write_still=True)
        tmp_files.append(tpath)

    # Stitch 3 panels horizontally into 2160x720 with 4px clean white dividers
    div = 4
    total_w = panel_w * 3 + div * 2
    out_img = bpy.data.images.new(f"{ASSET_ID}_sheet", total_w, panel_h, alpha=False)
    out_buf = [0.95] * (total_w * panel_h * 4)

    for pi, tpath in enumerate(tmp_files):
        pimg = bpy.data.images.load(tpath, check_existing=False)
        pbuf = list(pimg.pixels)
        x_off = pi * (panel_w + div)
        for y in range(panel_h):
            src_row = y * panel_w * 4
            dst_row = (y * total_w + x_off) * 4
            out_buf[dst_row : dst_row + panel_w * 4] = pbuf[src_row : src_row + panel_w * 4]
        bpy.data.images.remove(pimg)
        if os.path.isfile(tpath):
            os.remove(tpath)

    out_img.pixels.foreach_set(out_buf)
    out_img.update()
    out_img.filepath_raw = out_path
    out_img.file_format = "PNG"
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"rendered 3-panel preview {out_path} ({total_w}x{panel_h})")

    bpy.data.objects.remove(water, do_unlink=True)
    bpy.data.objects.remove(bank, do_unlink=True)
    return out_path


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = [
        make_textured_material("Dock_Wood", tex_paths["wood"]),
        make_textured_material("Dock_Stone", tex_paths["stone"]),
        make_textured_material("Boat_Hull", tex_paths["hull"]),
    ]

    obj = build_dock_boat_object(mats)
    gltf_path = export_gltf(obj)
    info = verify_gltf(gltf_path)
    preview_path = render_3panel_preview(obj)

    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} mats={info['material_count']} "
        f"aabb_min={info['aabb_min_m']} aabb_max={info['aabb_max_m']} "
        f"aabb_size={info['aabb_size_m']} footprint_r={info['footprint_radius_m']} "
        f"buried_depth={info['buried_depth_m']} m c0=[{info['c0_min']}, {info['c0_max']}]"
    )
    print(f"SURFACES: {json.dumps(info['surfaces'])}")
    print(f"PREVIEW: {preview_path}")
    print("PP_DOCK_BOAT_PASS2_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
