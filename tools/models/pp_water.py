# SPDX-License-Identifier: CC0-1.0
"""Procedural modular alpine water kit: pp_pond, pp_creek, pp_waterfall, pp_creek_tunnel.

Modular snappable water components sharing an exact creek port cross-section so
they chain seamlessly in any order (`O = L = O`, e.g.
`pond -> creek -> waterfall -> creek -> creek -> pond`) and pass cleanly under
`pp_bridge`'s arch opening (±4.35 m width, 1.62 m crown height, 7.68 m depth).

Shared creek port contract (Blender Z-up, flow from -Y to +Y, X = 0 center):
  - Lowest base / bank skirt sits at Z = 0.000 m (glTF Y = 0.000 m).
  - Water level at base elevation: WATER_Z = 0.36 m.
  - PORT_BED (9 symmetric points, ±3.45 m total width, 0.62 m bank crest).
  - PORT_WATER_XS (7 points across ±2.04 m at Z = WATER_Z).

Pieces:
  - pp_pond      : Alpine mountain tarn with 1 creek port at Y = +5.00 m, Z = 0.
                   Place at yaw 0° to start a creek, or 180° to end a creek.
  - pp_creek     : Straight 8.00 m creek connector (Y = -4.00 .. +4.00 m, Z = 0).
                   Fits directly under `pp_bridge` and chains seamlessly.
  - pp_waterfall : 10.00 m alpine cascade dropping exact DROP_Z = 4.00 m from
                   upper creek port (Y = -5.00 m, Z = +4.00 m) to lower creek
                   port (Y = +5.00 m, Z =  0.00 m).
  - pp_creek_tunnel : Alpine stone-arch culvert: creek port at Y = +4.00 m;
                      flow continues into a dressed barrel vault toward -Y.

Exports glTF + bin files under godot/assets/penguin-pass/models/, writes
water_creek.png and water_fall.png under godot/assets/penguin-pass/textures/
(reusing existing rock_granite.png for Rock), verifies geometry/bounds/URIs,
and renders previews under tools/models/previews/.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_water.py"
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

TEX_SIZE = 512

# ---------------------------------------------------------------------------
# Exact shared modular snap contract
# ---------------------------------------------------------------------------
WATER_Z = 0.36
DROP_Z = 4.00

CREEK_HALF_LEN = 4.00   # pp_creek: Y = -4.00 .. +4.00 (8.00 m)
POND_PORT_Y = 5.00      # pp_pond: single creek port at Y = +5.00
FALL_HALF_LEN = 5.00    # pp_waterfall: upper Y = -5.00 (Z=+4), lower Y = +5.00 (Z=0)
TUNNEL_PORT_Y = 4.00    # pp_creek_tunnel: single creek port at Y = +4.00

# Stone-arch culvert (pp_creek_tunnel) — matches bridge_stone.png block scale.
# Sized so the coping sits ~0.48 m proud of a 1.72 m roadbank while the barrel
# vault tucks naturally under undisturbed meadow earth.
TUNNEL_ARCH_HALF = 2.18
TUNNEL_Z_SPRING = 0.56
TUNNEL_Z_CROWN = 1.72
TUNNEL_PORTAL_Y_F = 0.55
TUNNEL_PORTAL_Y_B = 0.10
TUNNEL_HEAD_X = 3.24
STONE_BLOCK_W = 0.55
STONE_BLOCK_H = 0.32
TUNNEL_Y_BACK = -3.30
TUNNEL_Y_VAULT_END = -3.25

# Exact symmetric creek cross-section at every port face (low natural berm,
# clears pp_bridge's parabolic arch with > 50 cm room everywhere!)
PORT_BED: tuple[tuple[float, float], ...] = (
    (-3.45, 0.00),  # 0: outer left skirt flush on ground
    (-2.90, 0.36),  # 1: gentle outer left berm slope
    (-2.36, 0.46),  # 2: low natural left rocky bank crest
    (-1.76, 0.16),  # 3: left submerged cobble slope
    (0.00, 0.05),   # 4: center pebble bed
    (1.76, 0.16),   # 5: right submerged cobble slope
    (2.36, 0.46),   # 6: low natural right rocky bank crest
    (2.90, 0.36),   # 7: gentle outer right berm slope
    (3.45, 0.00),   # 8: outer right skirt flush on ground
)

# Water strip X coordinates across every creek port (tucks neatly into banks)
PORT_WATER_XS: tuple[float, ...] = (-2.12, -1.42, -0.71, 0.00, 0.71, 1.42, 2.12)

# Flow-aligned UV density (1.0 UV per 4.0 m downstream)
WATER_UV_U_SCALE = 0.25
WATER_UV_V_SCALE = 0.25

MAT_ROCK = 0
MAT_WATER = 1
MAT_FALL = 2
MAT_STONE = 2  # pp_creek_tunnel slot 2 (pp_waterfall uses MAT_FALL at the same index)


# ---------------------------------------------------------------------------
# Deterministic noise & math utilities
# ---------------------------------------------------------------------------

def _fract(x: float) -> float:
    return x - math.floor(x)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp01((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    )


def hash1(seed: float) -> float:
    return _fract(math.sin(seed * 127.1 + 311.7) * 43758.5453123)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def value_noise_2d(x: float, y: float, px: int, py: int, seed: float) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    a = hash2(x0, y0, seed)
    b = hash2(x1, y0, seed)
    c = hash2(x0, y1, seed)
    d = hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm_periodic(
    u: float,
    v: float,
    freq_x: int,
    freq_y: int,
    octaves: int,
    seed: float,
) -> float:
    total = 0.0
    amp = 0.5
    norm = 0.0
    fx, fy = freq_x, freq_y
    for o in range(octaves):
        total += amp * value_noise_2d(u * fx, v * fy, fx, fy, seed + o * 17.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return total / norm


def worley_periodic(u: float, v: float, freq_x: int, freq_y: int, seed: float) -> float:
    """Seamless 2D cellular distance (0 at cell center, ~1 at bright caustic ridges)."""
    gx = u * freq_x
    gy = v * freq_y
    ix = math.floor(gx)
    iy = math.floor(gy)
    best = 9.0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            cx = (ix + dx) % freq_x
            cy = (iy + dy) % freq_y
            px = ix + dx + 0.15 + 0.70 * hash2(cx, cy, seed + 1.0)
            py = iy + dy + 0.15 + 0.70 * hash2(cx, cy, seed + 2.0)
            d = math.hypot(gx - px, gy - py)
            if d < best:
                best = d
    return clamp01(best)


# ---------------------------------------------------------------------------
# Procedural RGBA water textures (painterly glacial alpine turquoise)
# ---------------------------------------------------------------------------

def save_rgba_png(filename: str, size: int, buf: list[float]) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    path = os.path.join(TEX_DIR, filename)
    img = bpy.data.images.new(filename, width=size, height=size, alpha=True)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(buf)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {path}")
    return path


def paint_water_creek() -> str:
    """Seamless 512x512 RGBA stylized glacial alpine stream water.

    U runs across the stream; V runs downstream (+Y). Designed to read cleanly
    even under Godot's matte prop tuning (rich luminous turquoise + bright
    voronoi caustic ripples + directional flow streaks + soft translucency).
    """
    n = TEX_SIZE
    buf = [0.0] * (n * n * 4)

    deep_teal = (0.16, 0.54, 0.68)
    bright_aqua = (0.34, 0.76, 0.85)
    caustic_hi = (0.78, 0.95, 0.99)
    foam_white = (0.94, 0.98, 1.00)

    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            # Gentle wavy coordinate warp along flow
            warp_u = (fbm_periodic(u, v, 4, 4, 2, 11.0) - 0.5) * 0.08
            warp_v = (fbm_periodic(u, v, 4, 4, 2, 23.0) - 0.5) * 0.05
            wu = (u + warp_u) % 1.0
            wv = (v + warp_v) % 1.0

            # Longitudinal current ribbons along V (higher frequency in U than V)
            current = fbm_periodic(wu, wv, 10, 4, 3, 31.0)
            fine_streak = fbm_periodic(wu, wv, 18, 6, 2, 47.0)
            # Organic cellular caustics (bright ridges along cell boundaries)
            c1 = worley_periodic(wu, wv, 6, 6, 71.0)
            c2 = worley_periodic((wu + 0.37) % 1.0, (wv + 0.53) % 1.0, 9, 9, 89.0)
            caustic = smoothstep(0.46, 0.84, c1) * 0.65 + smoothstep(0.50, 0.86, c2) * 0.45
            caustic = clamp01(caustic)

            # Base glacial turquoise blend
            col = lerp3(deep_teal, bright_aqua, clamp01(0.28 + 0.62 * current))
            # Sunlit caustic network
            col = lerp3(col, caustic_hi, caustic * 0.44)
            # Delicate elongated whitewater shimmer filaments
            foam = smoothstep(0.68, 0.88, current * 0.55 + fine_streak * 0.45)
            col = lerp3(col, foam_white, foam * 0.52)

            # Translucent enough (~0.76-0.90) to reveal cobblestone bed softly
            alpha = clamp01(0.76 + 0.10 * caustic + 0.12 * foam)

            i = (row + px) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = col[0], col[1], col[2], alpha

    return save_rgba_png("water_creek.png", n, buf)


def paint_water_fall() -> str:
    """Seamless 512x512 RGBA cascading alpine whitewater & waterfall foam.

    V runs vertically down the cascade; bright aerated foam ribbons break up
    the glacial cyan core into believable rushing water sheets.
    """
    n = TEX_SIZE
    buf = [0.0] * (n * n * 4)

    core_aqua = (0.28, 0.72, 0.84)
    rush_cyan = (0.58, 0.88, 0.95)
    foam_pure = (0.96, 0.99, 1.00)

    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            warp_u = (fbm_periodic(u, v, 6, 3, 2, 101.0) - 0.5) * 0.05
            wu = (u + warp_u) % 1.0

            # Strong vertical ribbons (high freq in U, long stretch in V)
            ribbon_broad = fbm_periodic(wu, v, 14, 3, 3, 113.0)
            ribbon_fine = fbm_periodic(wu, v, 28, 5, 2, 131.0)
            spray = fbm_periodic(u, v, 16, 16, 3, 149.0)

            foam_mask = clamp01(
                smoothstep(0.38, 0.72, ribbon_broad) * 0.65
                + smoothstep(0.48, 0.78, ribbon_fine) * 0.45
                + smoothstep(0.56, 0.82, spray) * 0.30
            )

            col = lerp3(core_aqua, rush_cyan, smoothstep(0.25, 0.75, ribbon_broad))
            col = lerp3(col, foam_pure, foam_mask)

            alpha = clamp01(0.84 + 0.14 * foam_mask)

            i = (row + px) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = col[0], col[1], col[2], alpha

    return save_rgba_png("water_fall.png", n, buf)


# ---------------------------------------------------------------------------
# BMesh helpers (guaranteed outward normals + linear COLOR_0 + faceted rocks)
# ---------------------------------------------------------------------------

def _tri_planar_rock_uv(p: Vector, n: Vector, scale: float = 0.34) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def _rock_color(z: float, base_z: float, normal_z: float, wet_z: float, seed_var: float = 0.0) -> tuple[float, float, float, float]:
    """Natural linear vertex tint for granite riverbeds, damp banks, and crags."""
    h = z - base_z
    # Wet riverbed cobbles (cool slate-tan, bright enough to glow under clear water!)
    wet_bed = (0.56, 0.60, 0.62)
    damp_stone = (0.64, 0.67, 0.66)
    mossy_bank = (0.72, 0.78, 0.69)
    dry_granite = (0.88, 0.90, 0.91)

    if z < wet_z - 0.04:
        col = wet_bed
    elif z < wet_z + 0.14:
        t = smoothstep(wet_z - 0.04, wet_z + 0.14, z)
        col = lerp3(wet_bed, damp_stone, t)
    elif h < 0.78:
        t = smoothstep(wet_z + 0.12, base_z + 0.74, z)
        col = lerp3(damp_stone, mossy_bank, t * 0.75)
    else:
        t = smoothstep(0.60, 2.20, h)
        col = lerp3(mossy_bank, dry_granite, t)

    # Directional face shading: brighter top facets, cooler undersides
    up_shade = 0.76 + 0.24 * clamp01(normal_z * 0.5 + 0.5)
    jitter = 1.0 + (seed_var - 0.5) * 0.08
    return (
        clamp01(col[0] * up_shade * jitter),
        clamp01(col[1] * up_shade * jitter),
        clamp01(col[2] * up_shade * jitter),
        1.0,
    )


def add_quad_outward(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: tuple[bmesh.types.BMVert, bmesh.types.BMVert, bmesh.types.BMVert, bmesh.types.BMVert],
    expected_n: Vector,
    mat_idx: int,
    uvs: list[tuple[float, float]],
    cols: list[tuple[float, float, float, float]],
) -> None:
    p0, p1, p2, p3 = (v.co for v in verts)
    n_calc = (p1 - p0).cross(p2 - p0)
    if n_calc.length < 1e-8:
        n_calc = (p2 - p0).cross(p3 - p0)
    if n_calc.length < 1e-8:
        return
    vs = list(verts)
    us = list(uvs)
    cs = list(cols)
    if n_calc.dot(expected_n) < 0.0:
        vs.reverse()
        us.reverse()
        cs.reverse()
    try:
        face = bm.faces.new(vs)
    except ValueError:
        return
    face.material_index = mat_idx
    face.smooth = mat_idx != MAT_ROCK
    for loop, uv, col in zip(face.loops, us, cs):
        loop[uv_layer].uv = uv
        loop[col_layer] = col


def add_tri_outward(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: tuple[bmesh.types.BMVert, bmesh.types.BMVert, bmesh.types.BMVert],
    expected_n: Vector,
    mat_idx: int,
    uvs: list[tuple[float, float]],
    cols: list[tuple[float, float, float, float]],
) -> None:
    p0, p1, p2 = (v.co for v in verts)
    n_calc = (p1 - p0).cross(p2 - p0)
    if n_calc.length < 1e-8:
        return
    vs = list(verts)
    us = list(uvs)
    cs = list(cols)
    if n_calc.dot(expected_n) < 0.0:
        vs.reverse()
        us.reverse()
        cs.reverse()
    try:
        face = bm.faces.new(vs)
    except ValueError:
        return
    face.material_index = mat_idx
    face.smooth = mat_idx != MAT_ROCK
    for loop, uv, col in zip(face.loops, us, cs):
        loop[uv_layer].uv = uv
        loop[col_layer] = col


def add_faceted_boulder(
    target_bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    seed: float,
    yaw: float = 0.0,
    wet_z: float = WATER_Z,
    min_z: float = 0.0,
    max_z: float | None = None,
    tint_scale: float = 1.0,
    cuts: int = 8,
) -> None:
    """Carve a crisp faceted angular granite boulder via half-space bisect planes.

    Matches the angular low-poly cleavage aesthetic of `pp_rocks.py` — never
    boxes, never smooth icospheres!
    """
    rbm = bmesh.new()
    bmesh.ops.create_icosphere(rbm, subdivisions=2, radius=1.0)
    rx, ry, rz = radii
    for v in rbm.verts:
        v.co.x *= rx
        v.co.y *= ry
        v.co.z *= rz

    # Carve deterministic cleavage facets
    for ci in range(cuts):
        theta = hash1(seed + ci * 13.7) * math.tau
        phi = lerp(0.18, 1.38, hash1(seed + ci * 29.3 + 5.0))
        normal = Vector((
            math.sin(phi) * math.cos(theta),
            math.sin(phi) * math.sin(theta),
            math.cos(phi),
        )).normalized()
        # Measure projected support radius along this cut normal
        max_proj = max(v.co.dot(normal) for v in rbm.verts)
        keep_frac = lerp(0.64, 0.86, hash1(seed + ci * 41.1 + 9.0))
        plane_co = normal * (max_proj * keep_frac)
        geom = list(rbm.verts) + list(rbm.edges) + list(rbm.faces)
        res = bmesh.ops.bisect_plane(
            rbm,
            geom=geom,
            plane_co=plane_co,
            plane_no=normal,
            clear_outer=True,
            clear_inner=False,
        )
        cut_edges = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if cut_edges:
            bmesh.ops.contextual_create(rbm, geom=cut_edges)

    # Rotate and place into world space
    rot = Matrix.Rotation(yaw, 3, "Z")
    for v in rbm.verts:
        p = rot @ v.co + center
        if p.z < min_z:
            p.z = min_z
        if max_z is not None and p.z > max_z:
            p.z = max_z
        v.co = p

    bmesh.ops.recalc_face_normals(rbm, faces=rbm.faces)
    rbm.faces.ensure_lookup_table()
    bmesh.ops.triangulate(rbm, faces=rbm.faces)

    # Copy rock geometry into target_bm with crisp flat faces & tri-planar granite UVs
    vert_map: dict[int, bmesh.types.BMVert] = {}
    for f in rbm.faces:
        # Skip hidden bottom faces flush on z = min_z (saves triangles!)
        if f.normal.z < -0.92 and all(v.co.z <= min_z + 0.005 for v in f.verts):
            continue
        f_verts = []
        for rv in f.verts:
            nv = target_bm.verts.new(rv.co)
            f_verts.append(nv)
        try:
            nf = target_bm.faces.new(f_verts)
        except ValueError:
            continue
        nf.material_index = MAT_ROCK
        nf.smooth = False
        fn = f.normal
        # Per-boulder subtle granite tone shift
        b_var = hash1(seed * 3.1 + 19.0)
        for loop in nf.loops:
            co = loop.vert.co
            loop[uv_layer].uv = _tri_planar_rock_uv(co, fn, scale=0.38)
            base_col = _rock_color(co.z, min_z, fn.z, wet_z, seed_var=b_var)
            # Subtle mossy cap only on gentler upward facets above waterline
            moss_boost = 0.06 if (fn.z > 0.68 and co.z > wet_z + 0.25 and co.z < min_z + 1.4) else 0.0
            loop[col_layer] = (
                clamp01((base_col[0] - moss_boost * 0.4) * tint_scale),
                clamp01((base_col[1] + moss_boost * 0.5) * tint_scale),
                clamp01((base_col[2] - moss_boost * 0.5) * tint_scale),
                1.0,
            )
    rbm.free()


def build_lofted_grid(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    rows: list[list[Vector]],
    mat_idx: int,
    uv_fn,
    col_fn,
    expected_n_fn=None,
) -> None:
    """Loft a regular grid of rows[row_i][col_j] into outward-wound quads."""
    bm_rows = [[bm.verts.new(p) for p in row] for row in rows]
    for r in range(len(rows) - 1):
        for c in range(len(rows[r]) - 1):
            v00 = bm_rows[r][c]
            v10 = bm_rows[r][c + 1]
            v11 = bm_rows[r + 1][c + 1]
            v01 = bm_rows[r + 1][c]
            p00, p10, p11, p01 = v00.co, v10.co, v11.co, v01.co
            mid = (p00 + p10 + p11 + p01) * 0.25
            n_est = (p10 - p00).cross(p01 - p00)
            if expected_n_fn is not None:
                exp_n = expected_n_fn(r, c, mid)
            else:
                exp_n = Vector((0.0, 0.0, 1.0))
            if n_est.length > 1e-8 and n_est.dot(exp_n) < 0.0:
                n_est = -n_est
            n_use = n_est.normalized() if n_est.length > 1e-8 else exp_n
            corners = (
                (p00, r, c),
                (p10, r, c + 1),
                (p11, r + 1, c + 1),
                (p01, r + 1, c),
            )
            uvs = [uv_fn(p, n_use, ri, ci) for (p, ri, ci) in corners]
            cols = [col_fn(p, n_use, ri, ci) for (p, ri, ci) in corners]
            add_quad_outward(bm, uv_layer, col_layer, (v00, v10, v11, v01), exp_n, mat_idx, uvs, cols)


# ---------------------------------------------------------------------------
# Piece 1: pp_creek — 8.0 m modular straight creek connector (=)
# ---------------------------------------------------------------------------

def finalize_mesh(bm: bmesh.types.BMesh, name: str) -> bpy.types.Mesh:
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return mesh


def build_creek_mesh() -> bpy.types.Mesh:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Color")

    ny = 12
    bed_rows: list[list[Vector]] = []
    for iy in range(ny + 1):
        t = iy / ny
        y = lerp(-CREEK_HALF_LEN, CREEK_HALF_LEN, t)
        # Envelope = 0 at exact ends (t=0, t=1) so port profiles match to 0.000 mm!
        env = math.sin(t * math.pi)
        meander = env * 0.14 * math.sin(t * math.tau * 1.0 + 0.3)

        row: list[Vector] = []
        for ix, (bx, bz) in enumerate(PORT_BED):
            x = bx + meander
            z = bz
            # Subtle organic bank undulation strictly inside mid-span (stays < 0.78 m)
            if ix in (1, 2, 6, 7):
                bump = 0.07 * math.sin(y * 1.15 + ix * 1.7) * env
                x += 0.08 * math.cos(y * 0.9 + ix * 2.1) * env * (-1.0 if bx < 0 else 1.0)
                z = max(0.02, z + bump)
            elif ix in (3, 4, 5):
                # Subtle riverbed pebble ripples
                z = max(0.02, z + 0.03 * math.sin(y * 1.8 + ix * 1.3) * env)
            row.append(Vector((x, y, z)))
        bed_rows.append(row)

    def rock_uv(p: Vector, n: Vector, r: int, c: int) -> tuple[float, float]:
        return _tri_planar_rock_uv(p, n, scale=0.32)

    def rock_col(p: Vector, n: Vector, r: int, c: int) -> tuple[float, float, float, float]:
        return _rock_color(p.z, 0.0, n.z, WATER_Z, seed_var=hash2(r, c, 3.0))

    build_lofted_grid(bm, uv_layer, col_layer, bed_rows, MAT_ROCK, rock_uv, rock_col)

    # Sculpted water surface lofted identically across Y = -4.00 .. +4.00
    water_rows: list[list[Vector]] = []
    for iy in range(ny + 1):
        t = iy / ny
        y = lerp(-CREEK_HALF_LEN, CREEK_HALF_LEN, t)
        env = math.sin(t * math.pi)
        meander = env * 0.14 * math.sin(t * math.tau * 1.0 + 0.3)
        row = []
        for ix, wx in enumerate(PORT_WATER_XS):
            # Subtle 1 cm flow ripple strictly in mid-span, zero at ports
            ripple = 0.012 * math.sin(y * 2.1 + wx * 1.6) * env * (1.0 - abs(wx) / 2.2)
            row.append(Vector((wx + meander, y, WATER_Z + ripple)))
        water_rows.append(row)

    def water_uv(p: Vector, _n: Vector, _r: int, _c: int) -> tuple[float, float]:
        return (p.x * WATER_UV_U_SCALE + 0.5, (p.y + CREEK_HALF_LEN) * WATER_UV_V_SCALE)

    def water_col(p: Vector, _n: Vector, _r: int, _c: int) -> tuple[float, float, float, float]:
        edge = smoothstep(1.15, 2.04, abs(p.x))
        # Luminous turquoise center fading to crisp pale aqua-foam along banks
        c = lerp3((0.80, 0.94, 0.99), (0.96, 0.99, 1.00), edge)
        return (c[0], c[1], c[2], 1.0)

    build_lofted_grid(bm, uv_layer, col_layer, water_rows, MAT_WATER, water_uv, water_col)

    # Faceted angular alpine granite boulders nestled naturally into both banks
    # Strictly inside Y in [-3.25, +3.25] and max_z = 0.76 m (clears pp_bridge arch!)
    bank_stones = [
        # Left bank varied medium + cobble cluster
        (-2.62, -3.05, 0.28, (0.58, 0.56, 0.34), 11.0, 0.3),
        (-2.35, -2.20, 0.34, (0.44, 0.48, 0.28), 15.0, 1.8),
        (-2.72, -1.45, 0.36, (0.70, 0.66, 0.40), 19.0, 1.1),
        (-2.22, -0.70, 0.28, (0.42, 0.40, 0.24), 23.0, 2.7),
        (-2.66, 0.10, 0.38, (0.68, 0.72, 0.42), 27.0, 2.2),
        (-2.38, 1.05, 0.32, (0.50, 0.52, 0.32), 35.0, 0.7),
        (-2.78, 1.95, 0.36, (0.66, 0.62, 0.38), 39.0, 2.4),
        (-2.48, 2.95, 0.30, (0.52, 0.54, 0.30), 43.0, 1.9),
        # Right bank varied medium + cobble cluster
        (2.58, -2.85, 0.30, (0.56, 0.58, 0.34), 51.0, 2.6),
        (2.30, -1.95, 0.28, (0.42, 0.44, 0.26), 55.0, 0.9),
        (2.74, -1.10, 0.38, (0.72, 0.64, 0.40), 59.0, 0.5),
        (2.36, -0.15, 0.32, (0.48, 0.52, 0.30), 67.0, 1.4),
        (2.70, 0.75, 0.36, (0.64, 0.68, 0.38), 71.0, 2.1),
        (2.32, 1.65, 0.30, (0.46, 0.44, 0.28), 75.0, 2.8),
        (2.64, 2.55, 0.34, (0.58, 0.60, 0.34), 83.0, 0.9),
    ]
    for x, y, zc, rad, seed, yaw in bank_stones:
        add_faceted_boulder(
            bm, uv_layer, col_layer,
            Vector((x, y, zc)), rad, seed, yaw=yaw,
            wet_z=WATER_Z, min_z=0.0, max_z=0.76, cuts=7,
        )

    # Low partially-submerged river cobbles on the bed (visible through clear water!)
    bed_cobbles = [
        (-1.15, -1.85, 0.14, (0.34, 0.28, 0.16), 91.0, 0.4),
        (0.95, -0.55, 0.12, (0.30, 0.36, 0.15), 97.0, 1.7),
        (-0.82, 1.30, 0.14, (0.38, 0.30, 0.17), 103.0, 2.3),
        (1.25, 2.10, 0.15, (0.32, 0.28, 0.16), 109.0, 0.8),
    ]
    for x, y, zc, rad, seed, yaw in bed_cobbles:
        add_faceted_boulder(
            bm, uv_layer, col_layer,
            Vector((x, y, zc)), rad, seed, yaw=yaw,
            wet_z=WATER_Z, min_z=0.02, max_z=0.33, cuts=6,
        )

    return finalize_mesh(bm, "pp_creek")


# ---------------------------------------------------------------------------
# Piece 2: pp_pond — Organic boulder-ringed alpine tarn (O)
#   Single creek port at Y = +5.00 m, Z = 0.00 m.
#   Yaw 0° starts a creek; yaw 180° ends a creek.
# ---------------------------------------------------------------------------

def build_pond_mesh() -> bpy.types.Mesh:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Color")

    # Build the pond continuously in polar-to-port coordinates:
    # 1) Rounded alpine basin around center (0, -0.25) with water radius ~3.75 m,
    #    extending smoothly forward into an open neck at Y = +3.10..+5.00 m
    #    whose front edge matches PORT_BED and PORT_WATER_XS to 0.000 mm!
    #
    # Parameterize the entire pond + neck as a clean smooth loft of 16 transverse
    # rows from Y = -5.00 m (back outer skirt) to Y = +5.00 m (exact creek port)!
    # That guarantees ZERO seam, ZERO inverted triangles, and 100% manifold surface!

    # Transverse stations along Y from back skirt (-5.15) to creek port (+5.00)
    # Each tuple: (y, half_scale_x, berm_z, bed_z, is_back_skirt)
    stations = [
        (-5.15, 0.28, 0.00, 0.00, True),   # 0: back outer skirt flush on ground
        (-4.55, 0.68, 0.42, 0.46, False),  # 1: back bank crest (closes bowl!)
        (-3.95, 1.04, 0.44, 0.44, False),  # 2: back rocky rim
        (-3.20, 1.30, 0.44, 0.14, False),  # 3: back underwater slope
        (-2.20, 1.48, 0.44, 0.05, False),  # 4: deep pond back-mid
        (-1.00, 1.56, 0.42, 0.04, False),  # 5: widest pond basin
        (0.25, 1.54, 0.42, 0.04, False),   # 6: wide pond basin
        (1.45, 1.40, 0.40, 0.05, False),   # 7: front basin tapering
        (2.55, 1.20, 0.39, 0.05, False),   # 8: outlet bay
        (3.45, 1.07, 0.38, 0.05, False),   # 9: neck approach
        (4.25, 1.01, 0.37, 0.05, False),   # 10: neck transition
        (5.00, 1.00, 0.36, 0.05, False),   # 11: EXACT PORT_BED at Y = +5.00!
    ]

    bed_rows: list[list[Vector]] = []
    for si, (y, sx, crest_z, bed_center_z, is_skirt) in enumerate(stations):
        row: list[Vector] = []
        # Taper organic wobble smoothly to 0 at back skirt (si=0) and port (si=last)
        port_fade = smoothstep(5.00, 3.40, y) * smoothstep(-5.15, -4.10, y)
        for ix, (bx, bz) in enumerate(PORT_BED):
            x = bx * sx
            if is_skirt:
                # Back outer skirt sits completely flat at Z = 0.00 m
                z = 0.00
            elif si == 1:
                # Back bank crest wraps around the pond rim cleanly
                if ix in (0, 8):
                    z = 0.00
                else:
                    z = crest_z
            elif si == 2:
                # Back inner rim dips gently down toward water
                if ix in (0, 8):
                    z = 0.00
                elif ix in (1, 7):
                    z = crest_z
                else:
                    z = lerp(0.56, 0.44, 1.0 - abs(bx) / 2.22)
            else:
                # Scale bed depth & bank height smoothly
                if ix in (0, 8):
                    z = 0.00
                elif ix in (1, 7):
                    z = crest_z
                elif ix in (2, 6):
                    z = bz
                elif ix in (3, 5):
                    z = lerp(bed_center_z, bz, 0.65)
                else:
                    z = bed_center_z
            # Gentle natural organic shoreline irregularity (never touches port!)
            if port_fade > 0.01 and ix not in (0, 8):
                wob = 0.14 * math.sin(y * 0.85 + ix * 1.4) * port_fade
                x += wob * (1.0 if bx >= 0 else -1.0)
                if ix in (1, 2, 6, 7):
                    z = max(0.05, z + 0.06 * math.cos(y * 1.1 + ix * 2.1) * port_fade)
            row.append(Vector((x, y, z)))
        bed_rows.append(row)

    def rock_uv(p: Vector, n: Vector, _r: int, _c: int) -> tuple[float, float]:
        return _tri_planar_rock_uv(p, n, scale=0.30)

    def rock_col(p: Vector, n: Vector, r: int, c: int) -> tuple[float, float, float, float]:
        return _rock_color(p.z, 0.0, n.z, WATER_Z, seed_var=hash2(r, c, 17.0))

    build_lofted_grid(bm, uv_layer, col_layer, bed_rows, MAT_ROCK, rock_uv, rock_col)

    # Smooth pond water sheet from back waterline (Y = -3.75) to exact port (Y = +5.00)!
    water_stations = [
        (-3.65, 0.86),
        (-3.00, 1.24),
        (-2.05, 1.48),
        (-0.85, 1.58),
        (0.40, 1.56),
        (1.60, 1.42),
        (2.70, 1.21),
        (3.60, 1.07),
        (4.35, 1.01),
        (5.00, 1.00),  # EXACT PORT_WATER_XS at Y = +5.00!
    ]

    water_rows: list[list[Vector]] = []
    for wi, (y, sx) in enumerate(water_stations):
        row = []
        for wx in PORT_WATER_XS:
            x = wx * sx
            # Tiny calm surface shimmer strictly inside pond center
            env = smoothstep(5.00, 3.80, y) * smoothstep(-3.65, -2.50, y)
            rip = 0.008 * math.sin(x * 1.4 + y * 1.2) * env
            row.append(Vector((x, y, WATER_Z + rip)))
        water_rows.append(row)

    def pond_water_uv(p: Vector, _n: Vector, _r: int, _c: int) -> tuple[float, float]:
        return (p.x * WATER_UV_U_SCALE + 0.5, (p.y + POND_PORT_Y) * WATER_UV_V_SCALE)

    def pond_water_col(p: Vector, _n: Vector, r: int, c: int) -> tuple[float, float, float, float]:
        # Shore proximity: outer columns OR back shoreline row
        side_t = abs(c - 3) / 3.0
        back_t = 1.0 - smoothstep(0.0, 2.2, r)
        shore = clamp01(max(smoothstep(0.55, 1.0, side_t), back_t * 0.9))
        # Richer deep alpine turquoise in the middle of the tarn, pale foam rim at edge
        col = lerp3((0.74, 0.91, 0.98), (0.96, 0.99, 1.00), shore)
        return (col[0], col[1], col[2], 1.0)

    build_lofted_grid(bm, uv_layer, col_layer, water_rows, MAT_WATER, pond_water_uv, pond_water_col)

    # Ring the alpine pond rim with varied faceted angular granite boulders
    # (leaving Y > +3.6 m cleanly open for the modular creek port!)
    rim_boulders = [
        # Back rim hero rocks
        (-1.45, -4.35, 0.56, (0.92, 0.78, 0.62), 201.0, 0.4),
        (0.10, -4.55, 0.62, (1.10, 0.85, 0.72), 209.0, 1.2),
        (1.65, -4.25, 0.54, (0.88, 0.74, 0.58), 217.0, 2.5),
        # Left shoreline boulders
        (-2.95, -3.55, 0.50, (0.85, 0.76, 0.54), 225.0, 0.8),
        (-3.85, -2.15, 0.55, (0.94, 0.88, 0.60), 233.0, 1.7),
        (-4.15, -0.45, 0.52, (0.82, 0.92, 0.56), 241.0, 2.9),
        (-3.95, 1.15, 0.48, (0.76, 0.80, 0.48), 249.0, 0.3),
        (-3.35, 2.45, 0.44, (0.64, 0.68, 0.42), 257.0, 1.4),
        (-2.75, 3.45, 0.40, (0.50, 0.52, 0.32), 265.0, 2.1),
        # Right shoreline boulders
        (3.05, -3.45, 0.52, (0.88, 0.78, 0.56), 273.0, 2.2),
        (3.92, -1.95, 0.58, (0.96, 0.90, 0.66), 281.0, 0.6),
        (4.18, -0.25, 0.50, (0.84, 0.86, 0.52), 289.0, 1.9),
        (3.88, 1.35, 0.48, (0.78, 0.76, 0.50), 297.0, 2.7),
        (3.25, 2.55, 0.44, (0.62, 0.64, 0.40), 305.0, 0.5),
        (2.72, 3.48, 0.40, (0.48, 0.50, 0.32), 313.0, 1.6),
    ]
    for x, y, zc, rad, seed, yaw in rim_boulders:
        add_faceted_boulder(
            bm, uv_layer, col_layer,
            Vector((x, y, zc)), rad, seed, yaw=yaw,
            wet_z=WATER_Z, min_z=0.0, cuts=8,
        )

    # Submerged pond pebbles / rocks visible under the crystal-clear water
    pond_stones = [
        (-1.40, -1.35, 0.14, (0.48, 0.42, 0.20), 321.0, 0.7),
        (1.15, -0.60, 0.12, (0.44, 0.38, 0.18), 329.0, 2.0),
        (-0.35, 1.15, 0.13, (0.52, 0.44, 0.19), 337.0, 1.1),
        (1.65, 1.85, 0.16, (0.42, 0.36, 0.21), 345.0, 2.6),
    ]
    for x, y, zc, rad, seed, yaw in pond_stones:
        add_faceted_boulder(
            bm, uv_layer, col_layer,
            Vector((x, y, zc)), rad, seed, yaw=yaw,
            wet_z=WATER_Z, min_z=0.02, max_z=0.33, cuts=6,
        )

    return finalize_mesh(bm, "pp_pond")


# ---------------------------------------------------------------------------
# Piece 3: pp_waterfall — Alpine cliff cascade (L)
#   Upper creek inlet port : Y = -5.00 m, Z = +4.00 m (water at Z = 4.36 m)
#   Lower creek outlet port: Y = +5.00 m, Z =  0.00 m (water at Z = 0.36 m)
# ---------------------------------------------------------------------------

def build_waterfall_mesh() -> bpy.types.Mesh:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Color")

    # 1) CONTINUOUS SCULPTED ROCK CHUTE + UPPER CHANNEL + PLUNGE POOL BASIN
    # One continuous manifold loft from Y = -5.00 m (Z = +4.00 m upper port)
    # down the rocky spillway chute into the wide plunge pool and out to
    # Y = +5.00 m (Z = 0.00 m exact lower port)!
    # Outer skirt columns (ix = 0 and ix = 8) descend ALL the way to Z = 0.00 m
    # so the upper plateau is grounded on solid granite cliffs with ZERO floating!
    #
    # Stations: (y, base_z, width_scale, cliff_side_extra_x, rim_boost_z)
    chute_stations = [
        (-5.00, DROP_Z, 1.00, 0.00, 0.00),  # 0: EXACT upper creek port (Z = +4.00)
        (-3.80, DROP_Z, 1.00, 0.35, 0.14),  # 1: upper approach channel
        (-2.65, DROP_Z - 0.06, 0.96, 0.65, 0.24),  # 2: spillway crest
        (-1.85, DROP_Z - 0.55, 0.92, 0.90, 0.18),  # 3: rocky pour-over lip
        (-1.15, DROP_Z - 1.75, 0.98, 1.10, -0.15),  # 4: upper cliff chute
        (-0.55, DROP_Z - 2.35, 1.06, 1.18, -0.45),  # 5: mid-cliff stepped rock shelf!
        (0.05, DROP_Z - 3.55, 1.24, 1.05, -0.10),  # 6: lower cliff foot / plunge entry
        (0.85, 0.00, 1.44, 0.65, 0.10),     # 7: deep plunge pool front
        (1.90, 0.00, 1.42, 0.35, 0.08),     # 8: wide plunge pool mid
        (3.05, 0.00, 1.22, 0.15, 0.04),     # 9: plunge pool outlet taper
        (4.10, 0.00, 1.04, 0.02, 0.00),     # 10: lower creek neck
        (5.00, 0.00, 1.00, 0.00, 0.00),     # 11: EXACT lower creek port (Z = 0.00)
    ]

    chute_rows: list[list[Vector]] = []
    for si, (y, bz_off, wscale, side_ex, rim_boost) in enumerate(chute_stations):
        row: list[Vector] = []
        is_upper_port = si == 0
        is_lower_port = si == len(chute_stations) - 1
        for ix, (bx, bz) in enumerate(PORT_BED):
            sign = -1.0 if bx < 0 else (1.0 if bx > 0 else 0.0)
            if is_upper_port:
                # Match PORT_BED at Z + DROP_Z!
                # Outer ground skirts (ix=0,8) sit at Z = DROP_Z at the port seam so
                # an adjoining upper creek's outer skirts join flush (and solid side
                # cliff skirts below are built separately right behind!).
                x = bx
                z = bz + DROP_Z
            elif is_lower_port:
                x = bx
                z = bz
            else:
                x = bx * wscale
                if ix in (0, 8):
                    # Grounded cliff base skirt flares outward onto Z = 0.00 m
                    x = (abs(bx) * wscale + side_ex + (1.35 if bz_off > 0.5 else 0.0)) * sign
                    z = 0.00
                elif ix in (1, 7):
                    x = (abs(bx) * wscale + side_ex * 0.65) * sign
                    z = max(0.30, bz + bz_off + rim_boost)
                elif ix in (2, 6):
                    x = (abs(bx) * wscale + side_ex * 0.25) * sign
                    z = max(0.25, bz + bz_off + rim_boost * 0.6)
                else:
                    # Wet rock chute / plunge bowl center
                    z = max(0.02, bz + bz_off)
                    if si == 5 and ix == 4:
                        # Subtle protruding wet granite rock shelf mid-cascade
                        z += 0.16
            row.append(Vector((x, y, z)))
        chute_rows.append(row)

    def cliff_uv(p: Vector, n: Vector, _r: int, _c: int) -> tuple[float, float]:
        return _tri_planar_rock_uv(p, n, scale=0.28)

    def cliff_col(p: Vector, n: Vector, r: int, c: int) -> tuple[float, float, float, float]:
        wet_ref = (DROP_Z + WATER_Z) if p.y < -1.8 else WATER_Z
        # Darken wet chute behind the waterfall slightly for dramatic contrast against whitewater!
        in_chute = (-1.9 <= p.y <= 0.3) and (abs(p.x) < 2.2)
        col = _rock_color(p.z, 0.0, n.z, wet_ref, seed_var=hash2(r, c, 37.0))
        if in_chute:
            return (col[0] * 0.68, col[1] * 0.72, col[2] * 0.75, 1.0)
        return col

    def cliff_exp_n(_r: int, c: int, p: Vector) -> Vector:
        # Outer cliff faces face outward (±X) and slightly forward (+Y) & up (+Z)
        if c == 0:
            return Vector((-0.85, 0.25, 0.45)).normalized()
        if c == 7:
            return Vector((0.85, 0.25, 0.45)).normalized()
        if -2.0 <= p.y <= 0.3:
            return Vector((0.0, 0.85, 0.52)).normalized()
        return Vector((0.0, 0.0, 1.0))

    build_lofted_grid(
        bm, uv_layer, col_layer, chute_rows, MAT_ROCK,
        cliff_uv, cliff_col, expected_n_fn=cliff_exp_n,
    )

    # Grounded solid granite foundation skirts under the upper port edges (so
    # the cliff sides under Y = -5.00..-3.80 drop solidly to Z = 0.00 m without
    # creating a thin wall — we tuck faceted cliff buttresses solidly underneath!).
    # Back/side pedestal skirt from upper port outer bank down to Z = 0:
    p_left_top = chute_rows[0][0]
    p_left_next = chute_rows[1][0]
    p_right_top = chute_rows[0][8]
    p_right_next = chute_rows[1][8]
    for side, p_top, p_nxt in ((-1.0, p_left_top, p_left_next), (1.0, p_right_top, p_right_next)):
        v_top = bm.verts.new(p_top)
        v_bot_back = bm.verts.new(Vector((p_top.x + side * 1.15, p_top.y, 0.0)))
        v_bot_fwd = bm.verts.new(p_nxt)
        exp_n = Vector((side * 0.90, -0.20, 0.35)).normalized()
        add_tri_outward(
            bm, uv_layer, col_layer,
            (v_top, v_bot_back, v_bot_fwd),
            exp_n, MAT_ROCK,
            [_tri_planar_rock_uv(v.co, exp_n, 0.28) for v in (v_top, v_bot_back, v_bot_fwd)],
            [_rock_color(v.co.z, 0.0, exp_n.z, WATER_Z, 0.5) for v in (v_top, v_bot_back, v_bot_fwd)],
        )

    # Solid back rock bulkhead beneath the upper port channel (Y = -5.00, Z = 0..4.0)
    # so viewing the waterfall from behind shows solid granite rock, NEVER a hollow void!
    back_top_pts = chute_rows[0]
    back_bot_pts = [
        Vector((p.x + (-1.15 if i == 0 else (1.15 if i == 8 else 0.0)), -FALL_HALF_LEN, 0.0))
        for i, p in enumerate(back_top_pts)
    ]
    back_grid = [back_bot_pts, [Vector(p) for p in back_top_pts]]
    build_lofted_grid(
        bm, uv_layer, col_layer, back_grid, MAT_ROCK,
        cliff_uv, cliff_col,
        expected_n_fn=lambda _r, _c, _p: Vector((0.0, -1.0, 0.0)),
    )

    # 2) UPPER CREEK WATER SURFACE (Y = -5.00 .. -2.35 m at Z = 4.36 m)
    upper_w_stations = [
        (-5.00, 1.00, DROP_Z + WATER_Z),
        (-4.00, 1.00, DROP_Z + WATER_Z - 0.01),
        (-3.10, 0.98, DROP_Z + WATER_Z - 0.03),
        (-2.35, 0.94, DROP_Z + WATER_Z - 0.10),
    ]
    upper_w_rows = []
    for y, sx, wz in upper_w_stations:
        upper_w_rows.append([Vector((wx * sx, y, wz)) for wx in PORT_WATER_XS])

    def upper_w_uv(p: Vector, _n: Vector, _r: int, _c: int) -> tuple[float, float]:
        return (p.x * WATER_UV_U_SCALE + 0.5, (p.y + FALL_HALF_LEN) * WATER_UV_V_SCALE)

    def upper_w_col(p: Vector, _n: Vector, r: int, _c: int) -> tuple[float, float, float, float]:
        edge = smoothstep(1.15, 2.04, abs(p.x))
        lip = smoothstep(1.5, 3.0, r)  # foams up white approaching the spillway lip!
        c = lerp3((0.80, 0.94, 0.99), (0.98, 0.99, 1.00), clamp01(max(edge, lip)))
        return (c[0], c[1], c[2], 1.0)

    build_lofted_grid(bm, uv_layer, col_layer, upper_w_rows, MAT_WATER, upper_w_uv, upper_w_col)

    # 3) CASCADING WATERFALL SHEET (MAT_FALL, water_fall.png)
    # Smooth arched parabolic-to-stepped plunge from upper lip (Y = -2.35, Z = 4.26)
    # over the mid-cliff rock ledge (Y = -0.35, Z = 2.05) down into the plunge pool
    # (Y = +0.85, Z = 0.34), sculpted with vertical stream ribs so it looks volumetric!
    fall_profile = [
        # (y, z, width_scale, rib_amp, foam_amt)
        (-2.35, DROP_Z + WATER_Z - 0.10, 0.94, 0.00, 0.55),  # seamless join with upper water!
        (-1.82, DROP_Z + WATER_Z - 0.34, 0.92, 0.06, 0.78),  # curved crest over spillway
        (-1.35, DROP_Z + WATER_Z - 0.92, 0.91, 0.10, 0.86),  # upper freefall
        (-0.92, DROP_Z + WATER_Z - 1.65, 0.94, 0.12, 0.90),  # hitting mid rock shelf
        (-0.42, DROP_Z + WATER_Z - 2.15, 1.00, 0.14, 0.98),  # bouncy whitewater shelf kick!
        (-0.02, DROP_Z + WATER_Z - 2.88, 1.04, 0.12, 0.92),  # lower rushing curtain
        (0.34, DROP_Z + WATER_Z - 3.60, 1.08, 0.10, 0.95),   # plunging into foam
        (0.66, WATER_Z - 0.04, 1.14, 0.06, 1.00),            # tucked cleanly into plunge pool!
    ]
    fall_xs = (-1.92, -1.44, -0.96, -0.48, 0.00, 0.48, 0.96, 1.44, 1.92)
    fall_rows: list[list[Vector]] = []
    fall_arc_v: list[float] = [0.0]
    for fi in range(1, len(fall_profile)):
        dy = fall_profile[fi][0] - fall_profile[fi - 1][0]
        dz = fall_profile[fi][1] - fall_profile[fi - 1][1]
        fall_arc_v.append(fall_arc_v[-1] + math.hypot(dy, dz))

    for fi, (y, z, ws, rib_amp, _foam) in enumerate(fall_profile):
        row = []
        for xi, fx in enumerate(fall_xs):
            x = fx * ws
            # Natural multi-stream volume ribs (3 proud water streams with recessed troughs)
            rib = math.cos(fx * 2.35) * 0.5 + 0.5
            edge_taper = 1.0 - smoothstep(1.30, 1.95, abs(fx))
            y_push = rib_amp * (0.45 + 0.55 * rib) * edge_taper
            # Side edges tuck slightly back toward the cliff rock so waterfall feels nestled
            y_tuck = -0.14 * smoothstep(1.25, 1.95, abs(fx)) * (0.0 if fi == 0 else 1.0)
            row.append(Vector((x, y + y_push + y_tuck, z)))
        fall_rows.append(row)

    def fall_uv(p: Vector, _n: Vector, r: int, _c: int) -> tuple[float, float]:
        # Continuous arc-length V down the cascade so flow speed stays uniform!
        return (p.x * 0.28 + 0.5, fall_arc_v[min(r, len(fall_arc_v) - 1)] * 0.30)

    def fall_col(p: Vector, _n: Vector, r: int, _c: int) -> tuple[float, float, float, float]:
        foam = fall_profile[min(r, len(fall_profile) - 1)][4]
        col = lerp3((0.84, 0.95, 1.00), (1.00, 1.00, 1.00), foam)
        return (col[0], col[1], col[2], 1.0)

    build_lofted_grid(
        bm, uv_layer, col_layer, fall_rows, MAT_FALL,
        fall_uv, fall_col,
        expected_n_fn=lambda _r, _c, _p: Vector((0.0, 0.92, 0.38)).normalized(),
    )

    # Sculpted frothy whitewater splash pillows at the plunge base (Y = +0.25..+1.35)
    for si_s, (sx, sy, rx, ry, rz) in enumerate([
        (-1.15, 0.68, 0.95, 0.58, 0.24),
        (0.00, 0.82, 1.25, 0.68, 0.28),
        (1.18, 0.65, 0.92, 0.56, 0.23),
    ]):
        rings = 4
        segs = 10
        dome_rows = []
        for ri in range(rings + 1):
            phi = (ri / rings) * (math.pi * 0.52)
            r_xy = math.sin(phi)
            z = WATER_Z - 0.03 + math.cos(phi) * rz
            row = []
            for seg in range(segs + 1):
                ang = (seg / segs) * math.tau
                wob = 1.0 + 0.10 * math.sin(ang * 3.0 + si_s * 1.7)
                px = sx + math.cos(ang) * rx * r_xy * wob
                py = sy + math.sin(ang) * ry * r_xy * wob
                row.append(Vector((px, py, z)))
            dome_rows.append(row)
        build_lofted_grid(
            bm, uv_layer, col_layer, dome_rows, MAT_FALL,
            lambda p, _n, _r, _c: (p.x * 0.45, p.y * 0.45),
            lambda _p, _n, _r, _c: (0.98, 0.99, 1.00, 1.0),
            expected_n_fn=lambda _r, _c, p: (p - Vector((sx, sy, WATER_Z - 0.15))).normalized(),
        )

    # 4) LOWER PLUNGE POOL + OUTLET CREEK WATER SURFACE (Y = +0.10 .. +5.00 m)
    lower_w_stations = [
        (0.10, 1.22),
        (0.75, 1.44),
        (1.55, 1.48),
        (2.40, 1.38),
        (3.25, 1.20),
        (4.15, 1.04),
        (5.00, 1.00),  # EXACT PORT_WATER_XS at Y = +5.00!
    ]
    lower_w_rows = []
    for li, (y, sx) in enumerate(lower_w_stations):
        row = []
        for wx in PORT_WATER_XS:
            x = wx * sx
            # Gentle radial turbulence ripples radiating from plunge pool, zero at port
            fade = smoothstep(5.00, 3.60, y)
            d_plunge = math.hypot(x, y - 0.70)
            rip = 0.018 * math.sin(d_plunge * 4.2) * math.exp(-d_plunge * 0.45) * fade
            row.append(Vector((x, y, WATER_Z + rip)))
        lower_w_rows.append(row)

    def lower_w_uv(p: Vector, _n: Vector, _r: int, _c: int) -> tuple[float, float]:
        return (p.x * WATER_UV_U_SCALE + 0.5, (p.y + FALL_HALF_LEN) * WATER_UV_V_SCALE)

    def lower_w_col(p: Vector, _n: Vector, _r: int, c: int) -> tuple[float, float, float, float]:
        d_plunge = math.hypot(p.x * 0.85, p.y - 0.75)
        plunge_foam = 1.0 - smoothstep(0.6, 2.8, d_plunge)
        edge = smoothstep(0.58, 1.0, abs(c - 3) / 3.0)
        foam_t = clamp01(max(plunge_foam * 0.92, edge))
        col = lerp3((0.76, 0.92, 0.99), (0.99, 1.00, 1.00), foam_t)
        return (col[0], col[1], col[2], 1.0)

    build_lofted_grid(bm, uv_layer, col_layer, lower_w_rows, MAT_WATER, lower_w_uv, lower_w_col)

    # 5) DRAMATIC STEPPED ANGULAR ALPINE GRANITE CLIFF CRAGS & PLUNGE BOULDERS
    # Built from overlapping real faceted bisected boulders — NO boxy pillars!
    cliff_crags = [
        # Left upper cliff buttresses flanking spillway & upper channel
        (-3.25, -3.55, 3.35, (1.35, 1.45, 1.65), 401.0, 0.4),
        (-3.55, -2.05, 2.85, (1.55, 1.40, 2.15), 409.0, 1.3),
        (-2.85, -1.55, 3.80, (0.95, 0.95, 1.05), 417.0, 2.2),
        # Left stepped mid & lower cliff crags framing the cascade
        (-3.65, -0.55, 1.85, (1.50, 1.35, 1.95), 425.0, 0.8),
        (-2.70, -0.45, 2.10, (0.90, 0.88, 1.25), 433.0, 2.6),
        (-3.95, 0.75, 1.05, (1.35, 1.30, 1.20), 441.0, 1.5),
        (-3.55, 2.05, 0.62, (1.05, 0.95, 0.72), 449.0, 0.2),
        (-2.95, 3.35, 0.46, (0.68, 0.66, 0.42), 457.0, 1.9),
        # Right upper cliff buttresses flanking spillway & upper channel
        (3.25, -3.45, 3.40, (1.38, 1.48, 1.68), 465.0, 2.4),
        (3.58, -1.95, 2.80, (1.52, 1.38, 2.10), 473.0, 0.6),
        (2.82, -1.48, 3.78, (0.92, 0.92, 1.02), 481.0, 1.7),
        # Right stepped mid & lower cliff crags framing the cascade
        (3.70, -0.45, 1.82, (1.48, 1.35, 1.92), 489.0, 2.8),
        (2.68, -0.35, 2.05, (0.88, 0.86, 1.20), 497.0, 0.9),
        (3.92, 0.85, 1.02, (1.32, 1.28, 1.18), 505.0, 2.1),
        (3.52, 2.15, 0.60, (1.02, 0.92, 0.70), 513.0, 1.1),
        (2.92, 3.40, 0.45, (0.66, 0.64, 0.40), 521.0, 0.4),
        # Grounded outer lower flank buttresses covering the cliff base cleanly
        (-4.55, -2.55, 1.15, (1.45, 1.50, 1.35), 529.0, 1.2),
        (4.55, -2.50, 1.15, (1.45, 1.50, 1.35), 537.0, 2.5),
        (-4.35, -3.75, 1.05, (1.30, 1.20, 1.25), 541.0, 0.6),
        (4.35, -3.70, 1.05, (1.30, 1.20, 1.25), 543.0, 2.2),
        # Plunge pool wet boulders flanking the base of the cascade
        (-2.35, 0.95, 0.42, (0.72, 0.66, 0.46), 545.0, 0.7),
        (2.38, 1.05, 0.44, (0.74, 0.68, 0.48), 553.0, 1.8),
        (-2.55, 2.35, 0.34, (0.58, 0.54, 0.36), 561.0, 2.3),
        (2.52, 2.48, 0.34, (0.56, 0.52, 0.34), 569.0, 0.5),
    ]
    for x, y, zc, rad, seed, yaw in cliff_crags:
        # Ground all cliff crags cleanly down to Z = 0.00 m
        add_faceted_boulder(
            bm, uv_layer, col_layer,
            Vector((x, y, zc)), rad, seed, yaw=yaw,
            wet_z=WATER_Z, min_z=0.0, cuts=8,
        )

    return finalize_mesh(bm, "pp_waterfall")


# ---------------------------------------------------------------------------
# Piece 4: pp_creek_tunnel — Stone-arch culvert tunnel (creek port Y = +4.00 m)
#   Place at yaw = flow_yaw + pi so a creek flows INTO the tunnel and vanishes
#   cleanly underground; place at yaw = flow_yaw for a creek emerging from a hill.
# ---------------------------------------------------------------------------

def _culvert_arch_z(x: float) -> float:
    """Smooth elliptical arch springing at ±TUNNEL_ARCH_HALF, Z = TUNNEL_Z_SPRING."""
    t = clamp01(1.0 - (x / TUNNEL_ARCH_HALF) ** 2)
    return TUNNEL_Z_SPRING + (TUNNEL_Z_CROWN - TUNNEL_Z_SPRING) * math.sqrt(t)


def _stone_uv(p: Vector, n: Vector) -> tuple[float, float]:
    """Box-mapped stone masonry UVs matching pp_bridge's bridge_stone.png scale."""
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * 0.42, p.y * 0.42)
    if ax >= ay:
        return (p.y * 0.42, p.z * 0.48)
    return (p.x * 0.42, p.z * 0.48)


def _stone_vcol(
    p: Vector,
    n: Vector,
    seed_var: float = 0.5,
    tint: float = 1.0,
) -> tuple[float, float, float, float]:
    """Sunlit dressed alpine stone with subtle wet-base darkening and block variation."""
    v = 0.80 + 0.10 * (seed_var - 0.5)
    # Gentle directional shading: brighter tops, cooler shaded undersides
    v *= lerp(0.84, 1.06, clamp01(0.5 + 0.5 * n.z))
    # Subtle dark moisture line near creek water
    wet = smoothstep(WATER_Z + 0.30, WATER_Z - 0.05, p.z)
    v *= lerp(1.0, 0.62, wet)
    v *= tint
    return (clamp01(v * 0.99), clamp01(v * 0.99), clamp01(v * 0.97), 1.0)


def _interior_tunnel_col(y: float, z: float) -> tuple[float, float, float, float]:
    """Smooth falloff from shaded portal stone into deep dark tunnel shadow."""
    depth = smoothstep(0.50, -1.65, y)
    wet = smoothstep(WATER_Z + 0.25, WATER_Z - 0.05, z)
    entry = lerp(0.52, 0.36, wet)
    v = lerp(entry, 0.045, depth)
    return (v, v, clamp01(v * 1.06), 1.0)


def _add_stone_quad(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: tuple[Vector, Vector, Vector, Vector],
    exp_n: Vector,
    seed_var: float = 0.5,
    tint: float = 1.0,
    fixed_col: tuple[float, float, float, float] | None = None,
) -> None:
    verts = tuple(bm.verts.new(p) for p in pts)
    n_use = exp_n.normalized() if exp_n.length > 1e-6 else Vector((0.0, 0.0, 1.0))
    uvs = [_stone_uv(p, n_use) for p in pts]
    if fixed_col is not None:
        cols = [fixed_col] * 4
    else:
        cols = [_stone_vcol(p, n_use, seed_var=seed_var, tint=tint) for p in pts]
    add_quad_outward(bm, uv_layer, col_layer, verts, n_use, MAT_STONE, uvs, cols)


def _add_stone_hex(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    c000: Vector, c100: Vector, c110: Vector, c010: Vector,
    c001: Vector, c101: Vector, c111: Vector, c011: Vector,
    seed_var: float = 0.5,
    tint: float = 1.0,
) -> None:
    """Watertight 6-sided convex stone prism with guaranteed outward-wound faces.

    Corners: (ix, iy, iz) where 0/1 = min/max along local X, Y, Z.
    """
    center = (c000 + c100 + c110 + c010 + c001 + c101 + c111 + c011) * 0.125
    faces = (
        (c001, c101, c111, c011),  # +Z top
        (c000, c010, c110, c100),  # -Z bottom
        (c010, c110, c111, c011),  # +Y front
        (c000, c001, c101, c100),  # -Y back
        (c100, c101, c111, c110),  # +X right
        (c000, c010, c011, c001),  # -X left
    )
    for quad in faces:
        f_mid = (quad[0] + quad[1] + quad[2] + quad[3]) * 0.25
        # True geometric face normal oriented strictly away from prism center
        n_geo = (quad[1] - quad[0]).cross(quad[2] - quad[0])
        out_dir = f_mid - center
        if n_geo.length > 1e-8:
            if n_geo.dot(out_dir) < 0.0:
                n_geo = -n_geo
            exp_n = n_geo.normalized()
        else:
            exp_n = out_dir.normalized() if out_dir.length > 1e-8 else Vector((0.0, 0.0, 1.0))
        _add_stone_quad(bm, uv_layer, col_layer, quad, exp_n, seed_var=seed_var, tint=tint)


def build_creek_tunnel_mesh() -> bpy.types.Mesh:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Color")

    yf = TUNNEL_PORTAL_Y_F       # +0.55 m (stone headwall front face)
    yb = TUNNEL_PORTAL_Y_B - 0.05  # +0.05 m (headwall back face, 0.50 m thick)
    hx = 3.24                    # headwall half-width
    z_top = 2.04                 # headwall top below coping (coping = 2.20 m)
    ah = TUNNEL_ARCH_HALF        # 2.18 m clear arch half-span
    z_spr = TUNNEL_Z_SPRING      # 0.56 m springing height
    z_crn = TUNNEL_Z_CROWN       # 1.72 m arch crown height
    y_vault_end = TUNNEL_Y_VAULT_END  # -3.25 m deep tunnel back wall

    # 16 evenly-spaced angular stations around the elliptical arch (pi -> 0)
    arch_n = 16
    arch_thetas = [math.pi * (1.0 - i / arch_n) for i in range(arch_n + 1)]
    arch_pts = [
        (ah * math.cos(th), z_spr + (z_crn - z_spr) * math.sin(th))
        for th in arch_thetas
    ]

    def rock_uv(p: Vector, n: Vector, _r: int, _c: int) -> tuple[float, float]:
        return _tri_planar_rock_uv(p, n, scale=0.32)

    # ------------------------------------------------------------------
    # 1) Continuous creek bed & sunlit open banks (Rock)
    #    - Open apron Y = +4.00 .. +0.55 uses exact PORT_BED at Y = +4.00!
    #    - Inside tunnel Y = +0.55 .. -3.25 stays flat submerged below WATER_Z
    #      and tucked strictly inside X in [-2.16, +2.16].
    # ------------------------------------------------------------------
    open_ys = [4.00, 3.35, 2.65, 1.95, 1.25, 0.55]
    open_bed_rows: list[list[Vector]] = []
    for iy, y in enumerate(open_ys):
        t = iy / (len(open_ys) - 1)  # 0 at port (+4.00), 1 at portal (+0.55)
        env = math.sin(t * math.pi)
        row: list[Vector] = []
        for ix, (bx, bz) in enumerate(PORT_BED):
            x, z = bx, bz
            if ix in (1, 2, 6, 7):
                z = max(0.02, z + 0.04 * math.sin(y * 1.2 + ix) * env)
            elif ix in (3, 4, 5):
                z = max(0.03, z + 0.02 * math.sin(y * 1.7 + ix) * env)
            row.append(Vector((x, y, z)))
        open_bed_rows.append(row)

    def open_bed_col(p: Vector, n: Vector, r: int, c: int) -> tuple[float, float, float, float]:
        base = _rock_color(p.z, 0.0, n.z, WATER_Z, seed_var=hash2(r, c, 71.0))
        # Soft ambient occlusion right under the arch lip
        shade = lerp(1.0, 0.65, smoothstep(1.10, 0.55, p.y) * smoothstep(2.40, 1.60, abs(p.x)))
        return (base[0] * shade, base[1] * shade, base[2] * shade, 1.0)

    build_lofted_grid(bm, uv_layer, col_layer, open_bed_rows, MAT_ROCK, rock_uv, open_bed_col)

    # Submerged darkened culvert floor inside tunnel (Y = +0.55 .. -3.25)
    in_bed_xs = (-2.16, -1.65, -0.85, 0.0, 0.85, 1.65, 2.16)
    in_bed_zs = (0.14, 0.12, 0.07, 0.05, 0.07, 0.12, 0.14)
    in_bed_ys = [0.55, 0.10, -0.55, -1.35, -2.25, y_vault_end]
    in_bed_rows = [
        [Vector((x, y, z)) for x, z in zip(in_bed_xs, in_bed_zs)]
        for y in in_bed_ys
    ]

    def in_bed_col(p: Vector, _n: Vector, _r: int, _c: int) -> tuple[float, float, float, float]:
        d = smoothstep(0.55, -1.50, p.y)
        v = lerp(0.32, 0.04, d)
        return (v, v, clamp01(v * 1.05), 1.0)

    build_lofted_grid(bm, uv_layer, col_layer, in_bed_rows, MAT_ROCK, rock_uv, in_bed_col)

    # ------------------------------------------------------------------
    # 2) Continuous turquoise water surface (Water), Y = +4.00 .. -3.20
    #    Exact PORT_WATER_XS at Y = +4.00, darkening naturally into shadow.
    # ------------------------------------------------------------------
    water_ys = [4.00, 3.25, 2.45, 1.65, 0.95, 0.55, 0.05, -0.60, -1.40, -2.30, -3.20]
    water_rows: list[list[Vector]] = []
    for y in water_ys:
        env = smoothstep(4.00, 3.30, y) * smoothstep(-3.20, 0.40, y)
        row = []
        for wx in PORT_WATER_XS:
            ripple = 0.010 * math.sin(y * 1.9 + wx * 1.5) * env * (1.0 - abs(wx) / 2.2)
            row.append(Vector((wx, y, WATER_Z + ripple)))
        water_rows.append(row)

    def tun_water_uv(p: Vector, _n: Vector, _r: int, _c: int) -> tuple[float, float]:
        return (p.x * WATER_UV_U_SCALE + 0.5, (p.y + TUNNEL_PORT_Y) * WATER_UV_V_SCALE)

    def tun_water_col(p: Vector, _n: Vector, _r: int, _c: int) -> tuple[float, float, float, float]:
        edge = smoothstep(1.15, 2.04, abs(p.x))
        sunlit = lerp3((0.80, 0.94, 0.99), (0.96, 0.99, 1.00), edge)
        shadow = (0.04, 0.06, 0.09)
        fade = smoothstep(0.95, -1.35, p.y)
        col = lerp3(sunlit, shadow, fade)
        return (col[0], col[1], col[2], 1.0)

    build_lofted_grid(bm, uv_layer, col_layer, water_rows, MAT_WATER, tun_water_uv, tun_water_col)

    # ------------------------------------------------------------------
    # 3) Solid Dressed Alpine Stone Headwall, Coping, Voussoirs & Wings
    # ------------------------------------------------------------------
    # 3a) Solid left & right masonry piers (watertight 6-sided blocks)
    for side, seed_p in ((-1.0, 0.42), (1.0, 0.58)):
        x0, x1 = (side * hx, side * ah) if side < 0 else (side * ah, side * hx)
        _add_stone_hex(
            bm, uv_layer, col_layer,
            Vector((x0, yb, 0.0)), Vector((x1, yb, 0.0)),
            Vector((x1, yf, 0.0)), Vector((x0, yf, 0.0)),
            Vector((x0, yb, z_top)), Vector((x1, yb, z_top)),
            Vector((x1, yf, z_top)), Vector((x0, yf, z_top)),
            seed_var=seed_p,
        )

    # 3b) Solid arched spandrel lintel above the arch (16 watertight wedges!)
    #     Fills EVERY millimeter between arch_pts[i..i+1] and Z = z_top!
    for i in range(arch_n):
        xa, za = arch_pts[i]
        xb, zb = arch_pts[i + 1]
        sv = 0.45 + 0.14 * hash1(i * 7.3 + 11.0)
        # Front face (+Y)
        _add_stone_quad(
            bm, uv_layer, col_layer,
            (
                Vector((xa, yf, za)), Vector((xb, yf, zb)),
                Vector((xb, yf, z_top)), Vector((xa, yf, z_top)),
            ),
            Vector((0.0, 1.0, 0.0)), seed_var=sv,
        )
        # Back face (-Y)
        _add_stone_quad(
            bm, uv_layer, col_layer,
            (
                Vector((xb, yb, zb)), Vector((xa, yb, za)),
                Vector((xa, yb, z_top)), Vector((xb, yb, z_top)),
            ),
            Vector((0.0, -1.0, 0.0)), seed_var=sv,
        )
        # Top face (+Z)
        _add_stone_quad(
            bm, uv_layer, col_layer,
            (
                Vector((xa, yb, z_top)), Vector((xb, yb, z_top)),
                Vector((xb, yf, z_top)), Vector((xa, yf, z_top)),
            ),
            Vector((0.0, 0.0, 1.0)), seed_var=sv,
        )
        # Arch intrados soffit face (inward toward arch center (0, y, z_spr))
        mid_x, mid_z = 0.5 * (xa + xb), 0.5 * (za + zb)
        in_n = Vector((-mid_x, 0.0, z_spr - mid_z)).normalized()
        _add_stone_quad(
            bm, uv_layer, col_layer,
            (
                Vector((xa, yb, za)), Vector((xb, yb, zb)),
                Vector((xb, yf, zb)), Vector((xa, yf, za)),
            ),
            in_n, fixed_col=_interior_tunnel_col(0.35, mid_z),
        )

    # 3c) Solid overhanging stone coping cap slab across top of headwall
    _add_stone_hex(
        bm, uv_layer, col_layer,
        Vector((-3.38, yb - 0.06, z_top)), Vector((3.38, yb - 0.06, z_top)),
        Vector((3.38, yf + 0.10, z_top)), Vector((-3.38, yf + 0.10, z_top)),
        Vector((-3.38, yb - 0.06, z_top + 0.16)), Vector((3.38, yb - 0.06, z_top + 0.16)),
        Vector((3.38, yf + 0.10, z_top + 0.16)), Vector((-3.38, yf + 0.10, z_top + 0.16)),
        seed_var=0.65, tint=1.04,
    )

    # 3d) 13 chunky radial dressed voussoir arch stones + proud central keystone
    n_vouss = 13
    for vi in range(n_vouss):
        th0 = math.pi * (1.0 - vi / n_vouss)
        th1 = math.pi * (1.0 - (vi + 1) / n_vouss)
        # Tiny 1% mortar bevel gap between stones so each block reads crisply
        dth = (th0 - th1) * 0.03
        ta, tb = th0 - dth, th1 + dth
        is_key = vi == n_vouss // 2

        ring_h = 0.34 if is_key else 0.27
        y_front = yf + (0.11 if is_key else 0.07)
        y_back = yf - 0.08

        # Inner arch edge points (slightly recessed -0.02 m into opening for clean lap)
        ax_in = (ah - 0.02) * math.cos(ta)
        az_in = z_spr + (z_crn - z_spr - 0.02) * math.sin(ta)
        bx_in = (ah - 0.02) * math.cos(tb)
        bz_in = z_spr + (z_crn - z_spr - 0.02) * math.sin(tb)

        # Radial outward normals on the ellipse
        na = Vector((math.cos(ta), 0.0, math.sin(ta))).normalized()
        nb = Vector((math.cos(tb), 0.0, math.sin(tb))).normalized()

        ax_out = ax_in + na.x * ring_h
        az_out = min(z_top + (0.04 if is_key else -0.01), az_in + na.z * ring_h)
        bx_out = bx_in + nb.x * ring_h
        bz_out = min(z_top + (0.04 if is_key else -0.01), bz_in + nb.z * ring_h)

        # Watertight 6-sided radial stone wedge
        sv = 0.85 if is_key else (0.35 + 0.35 * hash1(vi * 13.7 + 5.0))
        _add_stone_hex(
            bm, uv_layer, col_layer,
            Vector((ax_in, y_back, az_in)), Vector((bx_in, y_back, bz_in)),
            Vector((bx_in, y_front, bz_in)), Vector((ax_in, y_front, az_in)),
            Vector((ax_out, y_back, az_out)), Vector((bx_out, y_back, bz_out)),
            Vector((bx_out, y_front, bz_out)), Vector((ax_out, y_front, az_out)),
            seed_var=sv, tint=1.06 if is_key else 0.98,
        )

    # 3e) Solid flared dry-stone wing walls + solid sloped capstones (left & right)
    for side, seed_w in ((-1.0, 0.46), (1.0, 0.56)):
        y0w, y1w = yf - 0.06, 2.40
        z0w, z1w = 1.62, 0.56
        # Inner (creek-facing) and outer (bank-facing) edges flaring gently outward
        xin0, xout0 = side * 2.22, side * 2.92
        xin1, xout1 = side * 2.66, side * 3.30
        if side < 0:
            xl0, xr0 = xout0, xin0
            xl1, xr1 = xout1, xin1
        else:
            xl0, xr0 = xin0, xout0
            xl1, xr1 = xin1, xout1

        # Solid tapered stone wing-wall body
        _add_stone_hex(
            bm, uv_layer, col_layer,
            Vector((xl0, y0w, 0.0)), Vector((xr0, y0w, 0.0)),
            Vector((xr1, y1w, 0.0)), Vector((xl1, y1w, 0.0)),
            Vector((xl0, y0w, z0w)), Vector((xr0, y0w, z0w)),
            Vector((xr1, y1w, z1w)), Vector((xl1, y1w, z1w)),
            seed_var=seed_w,
        )
        # Solid overhanging sloped stone capstone on top of wing wall
        ov = 0.05
        ch = 0.13
        _add_stone_hex(
            bm, uv_layer, col_layer,
            Vector((xl0 - ov, y0w, z0w)), Vector((xr0 + ov, y0w, z0w)),
            Vector((xr1 + ov, y1w + ov, z1w)), Vector((xl1 - ov, y1w + ov, z1w)),
            Vector((xl0 - ov, y0w, z0w + ch)), Vector((xr0 + ov, y0w, z0w + ch)),
            Vector((xr1 + ov, y1w + ov, z1w + ch)), Vector((xl1 - ov, y1w + ov, z1w + ch)),
            seed_var=seed_w + 0.15, tint=1.04,
        )

    # ------------------------------------------------------------------
    # 4) Recessed Dark Stone Barrel Vault Interior (Y = +0.50 .. -3.25)
    #    Inward-facing normals + solid dark end-wall at Y = -3.25 (+Y normal)
    # ------------------------------------------------------------------
    # Full U-shaped cross-section: left sidewall -> arch -> right sidewall
    vault_profile: list[tuple[float, float]] = [
        (-ah, 0.0),
        (-ah, z_spr * 0.5),
        *arch_pts,
        (ah, z_spr * 0.5),
        (ah, 0.0),
    ]
    vault_ys = [0.50, 0.05, -0.50, -1.15, -1.85, -2.55, y_vault_end]
    vault_rows = [
        [Vector((px, yv, pz)) for (px, pz) in vault_profile]
        for yv in vault_ys
    ]

    def vault_uv(p: Vector, n: Vector, _r: int, _c: int) -> tuple[float, float]:
        return _stone_uv(p, n)

    def vault_col(p: Vector, _n: Vector, _r: int, _c: int) -> tuple[float, float, float, float]:
        return _interior_tunnel_col(p.y, p.z)

    def vault_inward_n(_r: int, _c: int, p: Vector) -> Vector:
        d = Vector((0.0, p.y, 0.52)) - p
        return d.normalized() if d.length > 1e-6 else Vector((0.0, 0.0, -1.0))

    build_lofted_grid(
        bm, uv_layer, col_layer, vault_rows, MAT_STONE,
        vault_uv, vault_col, expected_n_fn=vault_inward_n,
    )

    # Solid dark rear back-wall closing the tunnel at Y = y_vault_end (+Y normal!)
    dark_col = (0.04, 0.04, 0.055, 1.0)
    for i in range(arch_n):
        xa, za = arch_pts[i]
        xb, zb = arch_pts[i + 1]
        _add_stone_quad(
            bm, uv_layer, col_layer,
            (
                Vector((xa, y_vault_end, 0.0)), Vector((xb, y_vault_end, 0.0)),
                Vector((xb, y_vault_end, zb)), Vector((xa, y_vault_end, za)),
            ),
            Vector((0.0, 1.0, 0.0)), fixed_col=dark_col,
        )

    # ------------------------------------------------------------------
    # 5) Sunlit Alpine Granite Embankment Hood & Flanking Boulders (Rock)
    #    Wraps solidly behind & over the barrel vault (Y = +0.20 .. -4.25),
    #    keeping > 32 cm rock cover over the vault and sloping naturally to Z=0.
    # ------------------------------------------------------------------
    # Transverse stations: (y, half_width_x, crown_z, shoulder_z_frac)
    # Kept snug over the 1.72 m barrel vault so natural meadow grass hugs the culvert!
    emb_stations = [
        (0.22,  3.85, 1.94, 0.88),  # tucked cleanly behind stone headwall & under coping
        (-0.45, 3.95, 1.92, 0.88),
        (-1.25, 3.95, 1.88, 0.87),
        (-2.15, 3.85, 1.84, 0.86),
        (-3.05, 3.60, 1.78, 0.84),  # still clears vault end (-3.25) cleanly
        (-3.60, 3.20, 1.25, 0.72),
        (-4.05, 2.65, 0.48, 0.55),
        (-4.35, 2.00, 0.00, 0.00),  # rear outer skirt flush on Z = 0.00 m
    ]
    # 9 symmetric cross-section points from -X skirt over crown to +X skirt
    emb_xfracs = (-1.00, -0.82, -0.62, -0.34, 0.00, 0.34, 0.62, 0.82, 1.00)
    emb_zfracs = (0.00, 0.42, 0.82, 0.96, 1.00, 0.96, 0.82, 0.42, 0.00)

    emb_rows: list[list[Vector]] = []
    for si, (y, hw, cz, sh_scale) in enumerate(emb_stations):
        is_rear = si == len(emb_stations) - 1
        row: list[Vector] = []
        for ci, (xf, zf) in enumerate(zip(emb_xfracs, emb_zfracs)):
            x = xf * hw
            if is_rear or ci in (0, len(emb_xfracs) - 1):
                z = 0.0
            else:
                z = cz * zf * (sh_scale if abs(xf) > 0.5 else 1.0)
                # Subtle faceted alpine rock irregularity (never drops below vault + 0.14)
                jit = 0.09 * math.sin(y * 1.9 + ci * 2.1) * math.cos(x * 0.9)
                min_clear = (_culvert_arch_z(x) + 0.14) if (abs(x) < ah and y > y_vault_end - 0.15) else 0.05
                z = max(min_clear, z + jit)
            row.append(Vector((x, y, z)))
        emb_rows.append(row)

    def emb_col(p: Vector, n: Vector, r: int, c: int) -> tuple[float, float, float, float]:
        # Bright sunlit alpine granite on the exterior embankment!
        return _rock_color(p.z, 0.0, n.z, WATER_Z, seed_var=hash2(r, c, 79.0))

    def emb_exp_n(_r: int, c: int, p: Vector) -> Vector:
        # Outward radial normal away from tunnel axis (0, -1.6, 0.2)
        d = Vector((p.x * 0.75, min(0.0, p.y + 0.2) * 0.35, max(0.35, p.z + 0.4)))
        return d.normalized()

    build_lofted_grid(
        bm, uv_layer, col_layer, emb_rows, MAT_ROCK,
        rock_uv, emb_col, expected_n_fn=emb_exp_n,
    )

    # Close the front face of the granite embankment ONLY on the outer flanks
    # outside the stone piers (ci in 0, 1, 6, 7) — NEVER across the arch opening!
    front_row = emb_rows[0]
    n_front = Vector((0.0, 1.0, 0.15)).normalized()
    for ci in (0, 1, len(front_row) - 3, len(front_row) - 2):
        p0, p1 = front_row[ci], front_row[ci + 1]
        if p0.z <= 0.01 and p1.z <= 0.01:
            continue
        q0 = Vector((p0.x, p0.y, 0.0))
        q1 = Vector((p1.x, p1.y, 0.0))
        verts = (bm.verts.new(q0), bm.verts.new(q1), bm.verts.new(p1), bm.verts.new(p0))
        pts = (q0, q1, p1, p0)
        add_quad_outward(
            bm, uv_layer, col_layer, verts, n_front, MAT_ROCK,
            [rock_uv(p, n_front, 0, ci) for p in pts],
            [emb_col(p, n_front, 0, ci) for p in pts],
        )

    # Chunky sunlit faceted alpine granite boulders framing the banks, wings, & shoulders
    # (ALL kept strictly outside |X| > 2.35 for Y < 0.8 so zero rock pokes into tunnel!)
    bank_stones = [
        # Open creek bank boulders (matching pp_creek scale, low & natural)
        (-2.68, 3.30, 0.32, (0.56, 0.52, 0.34), 601.0, 0.5),
        (-2.82, 2.55, 0.36, (0.62, 0.58, 0.38), 605.0, 1.7),
        (2.65, 3.25, 0.34, (0.58, 0.54, 0.34), 615.0, 0.9),
        (2.84, 2.50, 0.36, (0.64, 0.58, 0.38), 619.0, 2.1),
        # Wing-wall outer toe boulders blending masonry into the meadow bank
        (-3.55, 1.75, 0.44, (0.82, 0.76, 0.48), 627.0, 0.3),
        (-3.75, 0.75, 0.62, (0.92, 0.88, 0.64), 629.0, 1.4),
        (3.52, 1.70, 0.44, (0.80, 0.74, 0.48), 631.0, 2.6),
        (3.72, 0.72, 0.60, (0.90, 0.86, 0.62), 633.0, 0.8),
        # Rocky embankment shoulder & flank outcrops (sunlit granite!)
        (-3.85, -0.45, 0.95, (1.05, 0.96, 0.82), 635.0, 1.1),
        (3.82, -0.50, 0.92, (1.02, 0.94, 0.80), 637.0, 2.3),
        (-3.95, -1.75, 0.78, (1.00, 0.95, 0.72), 639.0, 0.5),
        (3.92, -1.80, 0.76, (0.98, 0.92, 0.70), 641.0, 1.9),
        (-3.25, -3.15, 0.58, (0.90, 0.88, 0.58), 643.0, 2.7),
        (3.22, -3.10, 0.56, (0.88, 0.86, 0.56), 645.0, 0.4),
    ]
    for x, y, zc, rad, seed, yaw in bank_stones:
        add_faceted_boulder(
            bm, uv_layer, col_layer,
            Vector((x, y, zc)), rad, seed, yaw=yaw,
            wet_z=WATER_Z, min_z=0.0, max_z=0.80 if y > 2.2 else 2.25, cuts=7,
        )

    # Low submerged river cobbles in the sunlit open creek apron
    bed_cobbles = [
        (-1.05, 3.15, 0.14, (0.34, 0.28, 0.16), 651.0, 0.6),
        (0.92, 2.30, 0.13, (0.30, 0.34, 0.15), 655.0, 1.8),
        (-0.58, 1.45, 0.14, (0.34, 0.30, 0.17), 659.0, 2.2),
    ]
    for x, y, zc, rad, seed, yaw in bed_cobbles:
        add_faceted_boulder(
            bm, uv_layer, col_layer,
            Vector((x, y, zc)), rad, seed, yaw=yaw,
            wet_z=WATER_Z, min_z=0.02, max_z=0.33, cuts=6,
        )

    return finalize_mesh(bm, "pp_creek_tunnel")


# ---------------------------------------------------------------------------
# Materials & glTF export (external textures, clean alphaMode: BLEND on water)
# ---------------------------------------------------------------------------

def make_material(
    name: str,
    tex_path: str,
    roughness: float,
    alpha_blend: bool = False,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.25 if alpha_blend else 0.08

    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"
    tex.image = img

    vcol = nt.nodes.new("ShaderNodeVertexColor")
    vcol.layer_name = "Color"

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    nt.links.new(tex.outputs["Color"], mix.inputs["A"])
    nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

    if alpha_blend:
        nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def attach_materials(
    mesh: bpy.types.Mesh,
    rock_mat: bpy.types.Material,
    water_mat: bpy.types.Material,
    fall_mat: bpy.types.Material | None = None,
    stone_mat: bpy.types.Material | None = None,
) -> None:
    mesh.materials.append(rock_mat)
    mesh.materials.append(water_mat)
    if fall_mat is not None:
        mesh.materials.append(fall_mat)
    elif stone_mat is not None:
        mesh.materials.append(stone_mat)


def export_model(obj: bpy.types.Object, name: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{name}.gltf")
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
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        bpy.ops.export_scene.gltf(**kw)

    # Normalize image URIs to clean relative "../textures/<file>.png" & remove any stray copy
    with open(path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        base = os.path.basename(old)
        if base:
            img["uri"] = f"../textures/{base}"
    # Rock & Stone opaque; Water & Waterfall BLEND; single-sided everywhere
    for mat in doc.get("materials", []):
        mname = mat.get("name", "")
        mat["doubleSided"] = False
        if mname in ("Rock", "Stone"):
            mat.pop("alphaMode", None)
        elif mname in ("Water", "Waterfall"):
            mat["alphaMode"] = "BLEND"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    return path


# ---------------------------------------------------------------------------
# glTF geometry, bounds, normals, and URI verification
# ---------------------------------------------------------------------------

def verify_gltf(path: str, name: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    bin_path = os.path.join(os.path.dirname(path), doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        blob = f.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]

    mins = [1e9, 1e9, 1e9]
    maxs = [-1e9, -1e9, -1e9]
    max_r = 0.0
    c0_min = 1.0
    has_c1 = False
    total_tris = 0
    surfaces = []

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        pacc = accessors[attrs["POSITION"]]
        pbv = views[pacc["bufferView"]]
        pstart = pbv.get("byteOffset", 0) + pacc.get("byteOffset", 0)
        pstride = pbv.get("byteStride", 12)
        for i in range(pacc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, pstart + i * pstride)
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

        assert "COLOR_0" in attrs, f"{name}: missing COLOR_0!"
        cacc = accessors[attrs["COLOR_0"]]
        cbv = views[cacc["bufferView"]]
        cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
        ctype = cacc["componentType"]
        comps = 4 if cacc["type"] == "VEC4" else 3
        if ctype == 5123:
            cstride = cbv.get("byteStride", comps * 2)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{comps}H", blob, cstart + i * cstride)
                c0_min = min(c0_min, min(vals[:3]) / 65535.0)
        elif ctype == 5126:
            cstride = cbv.get("byteStride", comps * 4)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{comps}f", blob, cstart + i * cstride)
                c0_min = min(c0_min, min(vals[:3]))

        mat = doc["materials"][prim["material"]]
        mat_name = mat["name"]
        alpha_mode = mat.get("alphaMode", "OPAQUE")
        if mat_name in ("Rock", "Stone"):
            assert alpha_mode == "OPAQUE", f"{name}: {mat_name} must be opaque!"
        elif mat_name in ("Water", "Waterfall"):
            assert alpha_mode == "BLEND", f"{name}: {mat_name} must be BLEND!"

        tris = accessors[prim["indices"]]["count"] // 3
        total_tris += tris
        surfaces.append(
            dict(
                material=mat_name,
                triangles=tris,
                transparency="alpha" if alpha_mode == "BLEND" else "disabled",
                alpha_scissor_threshold=None,
                cull_disabled=False,
                vertex_color=True,
            )
        )

    assert not has_c1, f"{name}: unexpected COLOR_1!"
    assert c0_min < 0.90, f"{name}: COLOR_0 too bright/flat ({c0_min})"
    assert abs(mins[1]) < 0.003, f"{name}: lowest vertex must sit on glTF Y=0, got {mins[1]}"

    uris = [img["uri"] for img in doc.get("images", [])]
    for uri in uris:
        assert uri.startswith("../textures/"), f"{name}: bad URI {uri}"
        disk = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(disk), f"{name}: missing texture {disk}"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = dict(
        id=name,
        triangles=total_tris,
        height_m=round(size[1], 3),
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size,
        c0_min=round(c0_min, 3),
        surfaces=surfaces,
        images=uris,
    )
    print(
        f"verified {name}.gltf: tris={total_tris} aabb_min={stats['aabb_min_m']} "
        f"aabb_size={size} r={stats['footprint_radius_m']} c0_min={stats['c0_min']} "
        f"uris={uris}"
    )
    return stats


# ---------------------------------------------------------------------------
# Clean studio previews (individual pieces + full O=L=O chain with pp_bridge!)
# ---------------------------------------------------------------------------

def setup_render_scene(scene: bpy.types.Scene) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 40
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 6
    scene.cycles.transparent_max_bounces = 8
    scene.render.resolution_x = 1024
    scene.render.resolution_y = 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.0

    world = bpy.data.worlds.new("WaterPreviewWorld")
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.64, 0.78, 0.94, 1.0)
    bg.inputs["Strength"].default_value = 0.85
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_data = bpy.data.lights.new("Sun", type="SUN")
    sun_data.energy = 3.2
    sun_data.angle = math.radians(3.0)
    sun = bpy.data.objects.new("Sun", sun_data)
    sun.rotation_euler = (math.radians(46), math.radians(-14), math.radians(38))
    scene.collection.objects.link(sun)

    fill_data = bpy.data.lights.new("Fill", type="SUN")
    fill_data.energy = 0.85
    fill_data.color = (0.85, 0.92, 1.0)
    fill = bpy.data.objects.new("Fill", fill_data)
    fill.rotation_euler = (math.radians(55), math.radians(20), math.radians(-135))
    scene.collection.objects.link(fill)


def add_meadow_ground(scene: bpy.types.Scene, z: float = -0.008, size: float = 160.0) -> bpy.types.Object:
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0.0, 0.0, z))
    ground = bpy.context.active_object
    ground.name = "MeadowGround"
    mat = bpy.data.materials.new("Meadow")
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.32, 0.44, 0.27, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.95
    ground.data.materials.append(mat)
    return ground


def render_shot(
    scene: bpy.types.Scene,
    cam_pos: tuple[float, float, float],
    target: tuple[float, float, float],
    out_name: str,
    lens: float = 36.0,
) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, out_name)
    cam_data = bpy.data.cameras.new("PreviewCam")
    cam_data.lens = lens
    cam_data.clip_end = 400.0
    cam = bpy.data.objects.new("PreviewCam", cam_data)
    scene.collection.objects.link(cam)
    cam.location = Vector(cam_pos)
    direction = Vector(target) - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)
    bpy.data.cameras.remove(cam_data)
    print(f"wrote {out_path}")
    return out_path


def render_previews(
    pond_mesh: bpy.types.Mesh,
    creek_mesh: bpy.types.Mesh,
    fall_mesh: bpy.types.Mesh,
    tunnel_mesh: bpy.types.Mesh | None = None,
) -> None:
    scene = bpy.context.scene
    setup_render_scene(scene)
    ground = add_meadow_ground(scene)

    def spawn(mesh: bpy.types.Mesh, name: str, loc=(0.0, 0.0, 0.0), rot_z: float = 0.0) -> bpy.types.Object:
        o = bpy.data.objects.new(name, mesh)
        o.location = Vector(loc)
        o.rotation_euler = (0.0, 0.0, rot_z)
        scene.collection.objects.link(o)
        return o

    # 1) pp_pond preview (3/4 view showing boulder rim, luminous turquoise tarn, and +Y port)
    pond_obj = spawn(pond_mesh, "PreviewPond")
    render_shot(scene, (9.8, 10.6, 6.2), (0.0, 0.2, 0.45), "pp_pond.png", lens=36.0)
    bpy.data.objects.remove(pond_obj, do_unlink=True)

    # 2) pp_creek preview (3/4 view showing faceted bank boulders, clear cobble bed, open ports)
    creek_obj = spawn(creek_mesh, "PreviewCreek")
    render_shot(scene, (7.8, 7.6, 4.6), (0.0, 0.0, 0.35), "pp_creek.png", lens=38.0)
    bpy.data.objects.remove(creek_obj, do_unlink=True)

    # 3) pp_waterfall preview (3/4 front-right view looking right at the cascade & plunge pool!)
    fall_obj = spawn(fall_mesh, "PreviewWaterfall")
    render_shot(scene, (10.5, 13.8, 6.4), (0.0, -0.3, 1.85), "pp_waterfall.png", lens=36.0)
    bpy.data.objects.remove(fall_obj, do_unlink=True)

    if tunnel_mesh is not None:
        tunnel_obj = spawn(tunnel_mesh, "PreviewCreekTunnel")
        render_shot(
            scene, (8.5, 9.8, 5.2), (0.0, 0.65, 0.45),
            "pp_creek_tunnel.png", lens=34.0,
        )
        bpy.data.objects.remove(tunnel_obj, do_unlink=True)

    # 4) Full assembled O = L = O chain + pp_bridge spanning cleanly over lower creek #2!
    #    pond(0°, Z=+4) -> creek(Z=+4) -> waterfall -> creek #1 -> creek #2 (+bridge!) -> pond(180°)
    chain_objs: list[bpy.types.Object] = []
    chain_objs.append(spawn(pond_mesh, "UpperPond", (0.0, -23.0, DROP_Z), 0.0))
    chain_objs.append(spawn(creek_mesh, "UpperCreek", (0.0, -14.0, DROP_Z), 0.0))
    chain_objs.append(spawn(fall_mesh, "Cascade", (0.0, -5.0, 0.0), 0.0))
    chain_objs.append(spawn(creek_mesh, "LowerCreek1", (0.0, 4.0, 0.0), 0.0))
    chain_objs.append(spawn(creek_mesh, "LowerCreek2", (0.0, 12.0, 0.0), 0.0))
    chain_objs.append(spawn(pond_mesh, "LowerPond", (0.0, 21.0, 0.0), math.pi))

    # Add upper meadow plateau grass & natural sloped hillside bank behind waterfall
    hill_bm = bmesh.new()
    hs_x = (-32.0, 32.0)
    hill_pts = [
        # (y, z) profile from far back upper plateau sloping down behind waterfall cliff
        (-40.0, DROP_Z - 0.01),
        (-9.4, DROP_Z - 0.01),
        (-6.2, -0.01),
    ]
    h_rows = [[hill_bm.verts.new(Vector((hx, hy, hz))) for hx in hs_x] for hy, hz in hill_pts]
    for r in range(len(h_rows) - 1):
        hill_bm.faces.new((h_rows[r][0], h_rows[r][1], h_rows[r + 1][1], h_rows[r + 1][0]))
    hill_mesh = bpy.data.meshes.new("HillPlateau")
    hill_bm.to_mesh(hill_mesh)
    hill_bm.free()
    hill_obj = bpy.data.objects.new("HillPlateau", hill_mesh)
    hill_obj.data.materials.append(ground.data.materials[0])
    scene.collection.objects.link(hill_obj)
    chain_objs.append(hill_obj)

    # Import pp_bridge.gltf and place perpendicular across LowerCreek2 at (0, +12.0, 0.0)!
    bridge_path = os.path.join(MODELS_DIR, "pp_bridge.gltf")
    if os.path.isfile(bridge_path):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=bridge_path)
        imported = [o for o in bpy.data.objects if o not in before]
        for o in imported:
            if o.parent is None:
                o.rotation_mode = "XYZ"
                o.location = Vector((0.0, 12.0, 0.0))
                o.rotation_euler = (0.0, 0.0, math.pi * 0.5)
            chain_objs.append(o)

    render_shot(scene, (31.0, 34.0, 21.5), (0.0, 1.0, 1.4), "pp_water_chain.png", lens=28.0)

    for o in chain_objs:
        if o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)

    granite_tex = os.path.join(TEX_DIR, "rock_granite.png")
    assert os.path.isfile(granite_tex), f"Missing existing granite texture: {granite_tex}"
    bridge_stone_tex = os.path.join(TEX_DIR, "bridge_stone.png")
    assert os.path.isfile(bridge_stone_tex), f"Missing bridge stone texture: {bridge_stone_tex}"

    creek_tex = paint_water_creek()
    fall_tex = paint_water_fall()

    rock_mat = make_material("Rock", granite_tex, roughness=0.92, alpha_blend=False)
    water_mat = make_material("Water", creek_tex, roughness=0.18, alpha_blend=True)
    fall_mat = make_material("Waterfall", fall_tex, roughness=0.22, alpha_blend=True)

    pond_mesh = build_pond_mesh()
    attach_materials(pond_mesh, rock_mat, water_mat)

    creek_mesh = build_creek_mesh()
    attach_materials(creek_mesh, rock_mat, water_mat)

    fall_mesh = build_waterfall_mesh()
    attach_materials(fall_mesh, rock_mat, water_mat, fall_mat)

    stone_mat = make_material("Stone", bridge_stone_tex, roughness=0.88, alpha_blend=False)
    tunnel_mesh = build_creek_tunnel_mesh()
    attach_materials(tunnel_mesh, rock_mat, water_mat, stone_mat=stone_mat)

    scene = bpy.context.scene
    all_stats = {}
    for name, mesh in (
        ("pp_pond", pond_mesh),
        ("pp_creek", creek_mesh),
        ("pp_waterfall", fall_mesh),
        ("pp_creek_tunnel", tunnel_mesh),
    ):
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        gltf_path = export_model(obj, name)
        all_stats[name] = verify_gltf(gltf_path, name)
        bpy.data.objects.remove(obj, do_unlink=True)

    if "--no-preview" not in sys.argv:
        render_previews(pond_mesh, creek_mesh, fall_mesh, tunnel_mesh)

    stats_path = os.path.join(ROOT, "target", "pp_water_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(all_stats, f, indent=2)
        f.write("\n")

    print("PP_WATER_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
