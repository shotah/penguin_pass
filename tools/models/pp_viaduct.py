# SPDX-License-Identifier: CC0-1.0
"""Soaring multi-arch alpine stone viaduct (Landwasser-inspired) for Penguin Pass.

Matches `docs/art-direction.md`, `docs/course.md` (Penguin Pass viaduct
crossings), and the
exact ridable crossing contract:
- Span along Blender Y (glTF Z): exactly -22.0 m to +22.0 m (44.0 m total).
- Clear roadway width along X: -3.2 m to +3.2 m (6.4 m between inner parapets).
- Flush riding deck surface: Blender Z = 26.0 m (`drop_m = 26.0`).
- Pier plinth feet sit cleanly on Blender Z = 0.0 m (`origin_at_base: true`,
  `lift_m: 0.0`).

Architectural features:
- 4 tall semicircular stone arches (9.20 m clear span, springing at Z = 17.0 m,
  crown at Z = 21.60 m) with full-width vaulted barrel soffits, projecting
  radial voussoir rings, and centered proud keystones.
- 5 tall tapered battered stone piers dropping to Z = 0.0 m with two-tier
  stepped chamfered stone plinths and projecting stone impost springing capitals.
- Continuous spandrel masonry with vertical pier buttress pilasters, projecting
  deck-level stringcourse cornice, low dressed-stone parapets (0.95 m tall,
  0.48 m thick) with beveled coping slabs and subtle pier pilaster posts.
- Calm matte charcoal roadway deck (`#383E47`) with crisp road-aligned markings
  (`viaduct_deck.png`) and beveled granite wheel-guard curbs (`viaduct_stone.png`).
- Direct outward CCW winding (zero post-hoc reverse_faces) + programmatic glTF
  normal, bounds, sRGB luminance, and COLOR_0 verification.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_viaduct.py"
"""

from __future__ import annotations

import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# ---------------------------------------------------------------------------
# Exact ridable viaduct contract
# ---------------------------------------------------------------------------
DECK_Z = 26.00            # Flush riding surface (matches crossing drop_m = 26.0)
SPAN_HALF = 22.00         # Exact 44.0 m span along Blender Y (glTF Z)
ROAD_HALF = 3.20          # Exact 6.4 m clear width between inner parapet faces
WALL_W = 0.48             # Dressed-stone parapet & spandrel wall thickness
X_OUT = ROAD_HALF + WALL_W  # 3.68 m outer spandrel/parapet plane

# Vertical profile
PLINTH_T1_Z = 0.75
PLINTH_T1_TOP = 0.90
PLINTH_T2_Z = 1.32
PLINTH_TOP = 1.45
IMPOST_BOT = 16.55
IMPOST_MID = 16.72
SPRING_Z = 17.00          # Arch springing line
ARCH_R = 4.60             # 9.20 m clear span -> crown at Z = 21.60 m
ARCH_STEPS = 15           # Odd count gives a single centered proud keystone

CORNICE_BOT = 25.55
CORNICE_MID = 25.72
CORNICE_TOP = 25.98

PARAPET_WALL_TOP = DECK_Z + 0.82   # 26.82 m
PARAPET_TOP = DECK_Z + 0.95        # 26.95 m (0.95 m above deck)
POST_INT_TOP = DECK_Z + 1.05       # Subtle +0.10 m interior pier pilaster cap
POST_END_TOP = DECK_Z + 1.12       # Subtle +0.17 m entrance pier cap

# Exact 4-bay / 5-pier layout summing to 44.00 m:
#   End piers: 2 x 1.20 m = 2.40 m
#   Interior piers: 3 x 1.60 m = 4.80 m
#   4 arches: 4 x 9.20 m = 36.80 m  -> total 44.00 m
ARCH_CENTERS = (-16.20, -5.40, 5.40, 16.20)
PIERS = (
    # (y0_top, y1_top, fixed_neg_end, fixed_pos_end)
    (-22.00, -20.80, True, False),
    (-11.60, -10.00, False, False),
    (-0.80, 0.80, False, False),
    (10.00, 11.60, False, False),
    (20.80, 22.00, False, True),
)

# Monumental ashlar block size for viaduct_stone.png (4x4 running bond)
BLOCK_W = 0.72
BLOCK_H = 0.40

MAT_STONE = 0
MAT_DECK = 1


# ---------------------------------------------------------------------------
# Deterministic noise & color helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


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


def fbm_periodic(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * value_noise_2d(u * fx, v * fy, fx, fy, seed + o * 17.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


# ---------------------------------------------------------------------------
# Self-contained 512x512 seamless textures: viaduct_stone.png & viaduct_deck.png
# ---------------------------------------------------------------------------


def save_image(name: str, width: int, height: int, buf: list[float]) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    path = os.path.join(TEX_DIR, name)
    img = bpy.data.images.new(name, width, height, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = path
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {path}")
    return path


def paint_viaduct_stone() -> str:
    """Seamless 512x512 matte alpine dressed-granite ashlar (4x4 running bond).

    Palette locked to `docs/art-direction.md`: cool granite #7E868C and alpine
    rock #7D8894 with subtle dressed-stone tonal steps and cool slate mortar
    (sRGB luminance strictly in 0.24..0.72, zero green blotches, zero grit noise).
    """
    n = 512
    buf = [0.0] * (n * n * 4)

    palette = (
        (0.494, 0.525, 0.549),  # #7E868C primary granite
        (0.455, 0.488, 0.518),  # deeper cool alpine granite
        (0.545, 0.572, 0.592),  # pale sunlit dressed stone
        (0.512, 0.530, 0.538),  # neutral granite
        (0.470, 0.502, 0.532),  # slate-tinted ashlar
        (0.562, 0.580, 0.588),  # warm-cool limestone highlight
        (0.438, 0.468, 0.498),  # cool quarry block
        (0.522, 0.546, 0.564),  # mid alpine granite
    )
    mortar_base = (0.282, 0.312, 0.348)  # cool slate mortar (sRGB lum ~0.31 >= 0.18)

    min_lum, max_lum, sum_lum = 1.0, 0.0, 0.0
    for py in range(n):
        v = py / n
        row = py * n
        cv = int(v * 4.0) % 4
        vv = (v * 4.0) % 1.0
        for px in range(n):
            u = px / n
            u_shifted = (u + (0.125 if cv % 2 == 1 else 0.0)) % 1.0
            cu = int(u_shifted * 4.0) % 4
            uu = (u_shifted * 4.0) % 1.0

            wobble = (fbm_periodic(u, v, 12, 12, 2, 13.0) - 0.5) * 0.014
            edge_u = min(uu, 1.0 - uu) + wobble
            edge_v = min(vv, 1.0 - vv) + wobble
            edge = min(edge_u, edge_v)

            broad = fbm_periodic(u, v, 6, 6, 3, 29.0)
            fine = fbm_periodic(u, v, 24, 24, 2, 53.0)

            if edge < 0.032:
                # Crisp recessed cool-slate mortar joint
                m_shade = 0.90 + 0.16 * broad + 0.06 * (fine - 0.5)
                col = tuple(max(0.22, min(0.44, c * m_shade)) for c in mortar_base)
            else:
                b_idx = int(hash2(cu, cv, 7.0) * len(palette)) % len(palette)
                base = palette[b_idx]
                b_var = 0.94 + 0.12 * hash2(cu, cv, 19.0)
                # Clean chiseled travel-poster block bevel + soft directional top lift
                bevel = smoothstep(0.032, 0.105, edge)
                top_hi = (vv - 0.5) * 0.075 + (0.5 - uu) * 0.030
                tex_mod = (broad - 0.5) * 0.09 + (fine - 0.5) * 0.045
                shade = b_var * (0.82 + 0.18 * bevel) + top_hi + tex_mod
                col = tuple(max(0.28, min(0.76, c * shade)) for c in base)

            lum = srgb_lum(col)
            min_lum = min(min_lum, lum)
            max_lum = max(max_lum, lum)
            sum_lum += lum
            i = (row + px) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = col[0], col[1], col[2], 1.0

    mean_lum = sum_lum / (n * n)
    if min_lum < 0.18 or max_lum > 0.88:
        raise RuntimeError(f"viaduct_stone.png luminance out of bounds: {min_lum:.3f}..{max_lum:.3f}")
    path = save_image("viaduct_stone.png", n, n, buf)
    print(f"  viaduct_stone.png sRGB lum min={min_lum:.3f} mean={mean_lum:.3f} max={max_lum:.3f}")
    return path


def paint_viaduct_deck() -> str:
    """Seamless 512x512 matte charcoal roadway deck (`#383E47`) with road-aligned stripes.

    U spans across the 6.4 m roadway (`X = -3.20..+3.20 m`); V tiles every 6.0 m
    along the viaduct length, matching `crates/pp-godot/src/road.rs`'s solid edge
    lines (`±2.70..±2.92 m`) and 6.0 m dashed centerline (`±0.072 m`).
    """
    n = 512
    buf = [0.0] * (n * n * 4)

    # Matte charcoal asphalt #383E47 -> (0.220, 0.243, 0.278), sRGB lum ~0.241
    asphalt_mid = (0.220, 0.243, 0.278)
    asphalt_light = (0.252, 0.276, 0.312)
    asphalt_gutter = (0.200, 0.220, 0.252)
    paint_col = (0.835, 0.858, 0.886)  # Calm matte off-white near #E8ECF2

    min_lum, max_lum, sum_lum = 1.0, 0.0, 0.0
    for py in range(n):
        v = py / n
        row = py * n
        # 6.0 m dash cycle (45% dash length, matching road.rs)
        dash_mask = smoothstep(0.08, 0.10, v) * (1.0 - smoothstep(0.53, 0.55, v))
        for px in range(n):
            u = px / n
            x_abs = abs(u - 0.5) * (2.0 * ROAD_HALF)  # 0.0..3.20 m from centerline

            # Soft low-frequency matte asphalt variation + gentle tyre-track sheen contrast
            broad = fbm_periodic(u, v, 4, 4, 2, 17.0)
            streak = fbm_periodic(u, v, 10, 3, 2, 31.0)
            fine = fbm_periodic(u, v, 32, 32, 2, 67.0)

            track = math.exp(-((x_abs - 1.35) / 0.72) ** 2)
            base = lerp3(asphalt_mid, asphalt_light, 0.32 * track + 0.35 * (broad - 0.5))
            # Subtle darker swept gutter margin next to stone curbs (|x| > 2.94 m)
            gutter = smoothstep(2.90, 3.12, x_abs)
            base = lerp3(base, asphalt_gutter, gutter * 0.65)
            shade = 0.96 + 0.06 * (streak - 0.5) + 0.04 * (fine - 0.5)
            col = tuple(max(0.185, min(0.36, c * shade)) for c in base)

            # Crisp solid edge lines at 2.70..2.88 m (aligned with road.rs)
            edge_l = smoothstep(2.69, 2.72, x_abs) * (1.0 - smoothstep(2.86, 2.89, x_abs))
            # Dashed centerline at |x| <= 0.072 m
            center_l = (1.0 - smoothstep(0.062, 0.082, x_abs)) * dash_mask
            mark = clamp01(max(edge_l, center_l))
            if mark > 0.001:
                p_shade = 0.96 + 0.04 * (fine - 0.5)
                p_col = tuple(c * p_shade for c in paint_col)
                col = lerp3(col, p_col, mark * 0.92)

            lum = srgb_lum(col)
            min_lum = min(min_lum, lum)
            max_lum = max(max_lum, lum)
            sum_lum += lum
            i = (row + px) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = col[0], col[1], col[2], 1.0

    mean_lum = sum_lum / (n * n)
    if min_lum < 0.18 or max_lum > 0.90:
        raise RuntimeError(f"viaduct_deck.png luminance out of bounds: {min_lum:.3f}..{max_lum:.3f}")
    path = save_image("viaduct_deck.png", n, n, buf)
    print(f"  viaduct_deck.png  sRGB lum min={min_lum:.3f} mean={mean_lum:.3f} max={max_lum:.3f}")
    return path


# ---------------------------------------------------------------------------
# Outward-wound BMesh helpers (zero post-hoc reverse_faces!)
# ---------------------------------------------------------------------------


def _ao_color(val: float) -> tuple[float, float, float, float]:
    # Keep linear vertex colors >= 0.58 so matte Godot shading never crushes to black.
    v = max(0.58, min(1.0, val))
    return (v, v, v, 1.0)


def _stone_uv(p: Vector, normal: Vector) -> tuple[float, float]:
    """World-aligned 4x4 ashlar masonry UVs (continuous courses, no stretched caps)."""
    ax, ay, az = abs(normal.x), abs(normal.y), abs(normal.z)
    if az >= ax and az >= ay:
        return (p.y / (BLOCK_W * 4.0), p.x / (BLOCK_W * 4.0))
    if ax >= ay:
        return (p.y / (BLOCK_W * 4.0), p.z / (BLOCK_H * 4.0))
    return (p.x / (BLOCK_W * 4.0), p.z / (BLOCK_H * 4.0))


def _deck_uv(p: Vector) -> tuple[float, float]:
    """Deck roadway UVs: U spans [-ROAD_HALF, +ROAD_HALF] -> [0, 1]; V tiles every 6 m."""
    u = (p.x + ROAD_HALF) / (2.0 * ROAD_HALF)
    v = (p.y + SPAN_HALF) / 6.0
    return (u, v)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    coords: list[Vector] | tuple[Vector, ...],
    expected_normal: Vector,
    material: int,
    uvs: list[tuple[float, float]] | None = None,
    cols: list[tuple[float, float, float, float]] | None = None,
) -> None:
    """Create a face guaranteed wound CCW around `expected_normal`."""
    pts = list(coords)
    if len(pts) < 3:
        return
    n_calc = (pts[1] - pts[0]).cross(pts[2] - pts[0])
    if n_calc.length < 1e-8:
        return
    en = expected_normal.normalized()
    if n_calc.dot(en) < 0.0:
        pts.reverse()
        if uvs is not None:
            uvs = list(reversed(uvs))
        if cols is not None:
            cols = list(reversed(cols))

    verts = [bm.verts.new(p) for p in pts]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.material_index = material
    face.smooth = False
    for idx, (loop, p) in enumerate(zip(face.loops, pts)):
        if uvs is not None:
            loop[uv_layer].uv = uvs[idx]
        elif material == MAT_STONE:
            loop[uv_layer].uv = _stone_uv(p, en)
        else:
            loop[uv_layer].uv = _deck_uv(p)
        loop[col_layer] = cols[idx] if cols is not None else _ao_color(1.0)


def add_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    material: int,
    ao_bot: float = 0.88,
    ao_top: float = 1.0,
    skip_bottom: bool = False,
    skip_top: bool = False,
) -> None:
    """Outward-wound axis-aligned box with vertical AO gradient."""
    c000 = Vector((x0, y0, z0))
    c100 = Vector((x1, y0, z0))
    c110 = Vector((x1, y1, z0))
    c010 = Vector((x0, y1, z0))
    c001 = Vector((x0, y0, z1))
    c101 = Vector((x1, y0, z1))
    c111 = Vector((x1, y1, z1))
    c011 = Vector((x0, y1, z1))

    cb = _ao_color(ao_bot)
    ct = _ao_color(ao_top)
    c_under = _ao_color(ao_bot * 0.88)

    faces = [
        ((c000, c100, c101, c001), Vector((0, -1, 0)), [cb, cb, ct, ct]),
        ((c100, c110, c111, c101), Vector((1, 0, 0)), [cb, cb, ct, ct]),
        ((c110, c010, c011, c111), Vector((0, 1, 0)), [cb, cb, ct, ct]),
        ((c010, c000, c001, c011), Vector((-1, 0, 0)), [cb, cb, ct, ct]),
    ]
    if not skip_top:
        faces.append(((c001, c101, c111, c011), Vector((0, 0, 1)), [ct, ct, ct, ct]))
    if not skip_bottom:
        faces.append(((c000, c010, c110, c100), Vector((0, 0, -1)), [c_under] * 4))

    for quad, norm, cols in faces:
        add_face(bm, uv_layer, col_layer, quad, norm, material, cols=cols)


def add_frustum(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    bx0: float,
    bx1: float,
    by0: float,
    by1: float,
    bz: float,
    tx0: float,
    tx1: float,
    ty0: float,
    ty1: float,
    tz: float,
    material: int = MAT_STONE,
    ao_bot: float = 0.84,
    ao_top: float = 0.96,
    cap_bottom: bool = False,
    cap_top: bool = False,
) -> None:
    """Outward-wound 4-sided tapered prism / frustum (used for battered piers, plinths, chamfers)."""
    b = [
        Vector((bx0, by0, bz)),
        Vector((bx1, by0, bz)),
        Vector((bx1, by1, bz)),
        Vector((bx0, by1, bz)),
    ]
    t = [
        Vector((tx0, ty0, tz)),
        Vector((tx1, ty0, tz)),
        Vector((tx1, ty1, tz)),
        Vector((tx0, ty1, tz)),
    ]
    cb = _ao_color(ao_bot)
    ct = _ao_color(ao_top)
    hints = (Vector((0, -1, 0)), Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((-1, 0, 0)))
    for i in range(4):
        j = (i + 1) % 4
        # Compute real face normal and orient outward using horizontal hint
        n_real = (b[j] - b[i]).cross(t[i] - b[i])
        if n_real.length < 1e-8:
            continue
        if n_real.dot(hints[i]) < 0.0:
            n_real = -n_real
        add_face(bm, uv_layer, col_layer, (b[i], b[j], t[j], t[i]), n_real, material, cols=[cb, cb, ct, ct])
    if cap_top:
        add_face(bm, uv_layer, col_layer, (t[0], t[1], t[2], t[3]), Vector((0, 0, 1)), material, cols=[ct] * 4)
    if cap_bottom:
        add_face(bm, uv_layer, col_layer, (b[0], b[3], b[2], b[1]), Vector((0, 0, -1)), material, cols=[cb] * 4)


def add_chamfered_cap(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z_mid: float,
    z_top: float,
    inset_x: float,
    inset_y0: float,
    inset_y1: float,
    ao_bot: float = 0.90,
    ao_top: float = 1.0,
) -> None:
    """Stone coping or pier cap with vertical fascia + beveled top slope."""
    add_box(bm, uv_layer, col_layer, x0, x1, y0, y1, z0, z_mid, MAT_STONE, ao_bot=ao_bot, ao_top=0.96, skip_top=True)
    add_frustum(
        bm,
        uv_layer,
        col_layer,
        x0,
        x1,
        y0,
        y1,
        z_mid,
        x0 + inset_x,
        x1 - inset_x,
        y0 + inset_y0,
        y1 - inset_y1,
        z_top,
        MAT_STONE,
        ao_bot=0.95,
        ao_top=ao_top,
        cap_top=True,
    )


# ---------------------------------------------------------------------------
# Viaduct architectural assemblies
# ---------------------------------------------------------------------------


def add_piers_and_plinths(bm, uv_layer, col_layer) -> None:
    """5 tall tapered battered stone piers with stepped plinths and springing impost capitals."""
    batter_x = 0.67   # X widens from ±3.68 m at Z=16.55 down to ±4.35 m at Z=1.45
    batter_y = 0.50   # Free Y faces widen 0.50 m down to Z=1.45

    for y0_top, y1_top, fixed_neg, fixed_pos in PIERS:
        x_top = X_OUT
        x_bot = X_OUT + batter_x
        y0_bot = y0_top if fixed_neg else (y0_top - batter_y)
        y1_bot = y1_top if fixed_pos else (y1_top + batter_y)

        # 1) Two-tier stepped stone plinth (Z = 0.00..1.45 m)
        t1_x = x_bot + 0.24
        t1_y0 = y0_bot if fixed_neg else (y0_bot - 0.22)
        t1_y1 = y1_bot if fixed_pos else (y1_bot + 0.22)
        t2_x = x_bot + 0.11
        t2_y0 = y0_bot if fixed_neg else (y0_bot - 0.11)
        t2_y1 = y1_bot if fixed_pos else (y1_bot + 0.11)

        # Tier 1 vertical footing (grounded cleanly on Z = 0.000 m)
        add_box(
            bm,
            uv_layer,
            col_layer,
            -t1_x,
            t1_x,
            t1_y0,
            t1_y1,
            0.0,
            PLINTH_T1_Z,
            MAT_STONE,
            ao_bot=0.68,
            ao_top=0.76,
            skip_bottom=True,
            skip_top=True,
        )
        # Tier 1 beveled shoulder into Tier 2
        add_frustum(
            bm,
            uv_layer,
            col_layer,
            -t1_x,
            t1_x,
            t1_y0,
            t1_y1,
            PLINTH_T1_Z,
            -t2_x,
            t2_x,
            t2_y0,
            t2_y1,
            PLINTH_T1_TOP,
            MAT_STONE,
            ao_bot=0.76,
            ao_top=0.82,
        )
        # Tier 2 upper plinth collar
        add_box(
            bm,
            uv_layer,
            col_layer,
            -t2_x,
            t2_x,
            t2_y0,
            t2_y1,
            PLINTH_T1_TOP,
            PLINTH_T2_Z,
            MAT_STONE,
            ao_bot=0.76,
            ao_top=0.82,
            skip_bottom=True,
            skip_top=True,
        )
        # Tier 2 beveled shoulder transitioning smoothly into the battered shaft
        add_frustum(
            bm,
            uv_layer,
            col_layer,
            -t2_x,
            t2_x,
            t2_y0,
            t2_y1,
            PLINTH_T2_Z,
            -x_bot,
            x_bot,
            y0_bot,
            y1_bot,
            PLINTH_TOP,
            MAT_STONE,
            ao_bot=0.80,
            ao_top=0.84,
        )

        # 2) Tall battered stone pier shaft (Z = 1.45..16.55 m) in 3 vertical bands for smooth AO
        tiers = 3
        for ti in range(tiers):
            fa = ti / tiers
            fb = (ti + 1) / tiers
            za = lerp(PLINTH_TOP, IMPOST_BOT, fa)
            zb = lerp(PLINTH_TOP, IMPOST_BOT, fb)
            xa = lerp(x_bot, x_top, fa)
            xb = lerp(x_bot, x_top, fb)
            ya0 = lerp(y0_bot, y0_top, fa)
            ya1 = lerp(y1_bot, y1_top, fa)
            yb0 = lerp(y0_bot, y0_top, fb)
            yb1 = lerp(y1_bot, y1_top, fb)
            ao_a = lerp(0.76, 0.92, fa)
            ao_b = lerp(0.76, 0.92, fb)
            add_frustum(
                bm,
                uv_layer,
                col_layer,
                -xa,
                xa,
                ya0,
                ya1,
                za,
                -xb,
                xb,
                yb0,
                yb1,
                zb,
                MAT_STONE,
                ao_bot=ao_a,
                ao_top=ao_b,
            )

        # 3) Projecting stone impost / springing capital (Z = 16.55..17.00 m)
        imp_x = x_top + 0.16
        imp_y0 = y0_top if fixed_neg else (y0_top - 0.12)
        imp_y1 = y1_top if fixed_pos else (y1_top + 0.12)
        # Beveled lower corbel flare
        add_frustum(
            bm,
            uv_layer,
            col_layer,
            -x_top,
            x_top,
            y0_top,
            y1_top,
            IMPOST_BOT,
            -imp_x,
            imp_x,
            imp_y0,
            imp_y1,
            IMPOST_MID,
            MAT_STONE,
            ao_bot=0.76,
            ao_top=0.88,
        )
        # Impost fascia + top ledge at exact SPRING_Z = 17.00 m
        add_box(
            bm,
            uv_layer,
            col_layer,
            -imp_x,
            imp_x,
            imp_y0,
            imp_y1,
            IMPOST_MID,
            SPRING_Z,
            MAT_STONE,
            ao_bot=0.88,
            ao_top=0.98,
            skip_bottom=True,
            skip_top=False,
        )


def add_arches_and_spandrels(bm, uv_layer, col_layer) -> None:
    """4 semicircular stone arches, vaulted barrel soffits, radial voussoirs, and spandrel walls."""
    ring_thick = 0.44
    ring_proj = 0.11
    key_idx = ARCH_STEPS // 2  # Exact centered keystone (index 7 of 15)

    for cy in ARCH_CENTERS:
        # Angles run from pi (y = cy - R) to 0 (y = cy + R) so Y increases monotonically
        thetas = [math.pi * (1.0 - i / ARCH_STEPS) for i in range(ARCH_STEPS + 1)]
        ys = [cy + ARCH_R * math.cos(th) for th in thetas]
        zs = [SPRING_Z + ARCH_R * math.sin(th) for th in thetas]

        # 1) Full-width vaulted barrel soffit (3 transverse strips for smooth shadow depth)
        xs = (-X_OUT, -ROAD_HALF + 0.65, ROAD_HALF - 0.65, X_OUT)
        cs = (_ao_color(0.78), _ao_color(0.64), _ao_color(0.64), _ao_color(0.78))
        for i in range(ARCH_STEPS):
            ya, yb = ys[i], ys[i + 1]
            za, zb = zs[i], zs[i + 1]
            th_mid = 0.5 * (thetas[i] + thetas[i + 1])
            # Inward radial normal pointing toward arch center (0, cy, SPRING_Z)
            soffit_n = Vector((0.0, -math.cos(th_mid), -math.sin(th_mid))).normalized()
            arc_u0 = (i * (math.pi * ARCH_R / ARCH_STEPS)) / (BLOCK_W * 4.0)
            arc_u1 = ((i + 1) * (math.pi * ARCH_R / ARCH_STEPS)) / (BLOCK_W * 4.0)
            for k in range(3):
                xa, xb = xs[k], xs[k + 1]
                ca, cb = cs[k], cs[k + 1]
                va = xa / (BLOCK_W * 4.0)
                vb = xb / (BLOCK_W * 4.0)
                add_face(
                    bm,
                    uv_layer,
                    col_layer,
                    (Vector((xa, yb, zb)), Vector((xb, yb, zb)), Vector((xb, ya, za)), Vector((xa, ya, za))),
                    soffit_n,
                    MAT_STONE,
                    uvs=[(arc_u1, va), (arc_u1, vb), (arc_u0, vb), (arc_u0, va)],
                    cols=[ca, cb, cb, ca],
                )

        # 2) Outer spandrel walls filling from the semicircular arch up to CORNICE_BOT
        for side in (-1.0, 1.0):
            x_face = side * X_OUT
            out_n = Vector((side, 0.0, 0.0))
            for i in range(ARCH_STEPS):
                ya, yb = ys[i], ys[i + 1]
                za, zb = zs[i], zs[i + 1]
                ca = _ao_color(lerp(0.86, 0.94, (za - SPRING_Z) / (CORNICE_BOT - SPRING_Z)))
                cb = _ao_color(lerp(0.86, 0.94, (zb - SPRING_Z) / (CORNICE_BOT - SPRING_Z)))
                c_hi = _ao_color(0.92)
                add_face(
                    bm,
                    uv_layer,
                    col_layer,
                    (
                        Vector((x_face, ya, za)),
                        Vector((x_face, yb, zb)),
                        Vector((x_face, yb, CORNICE_BOT)),
                        Vector((x_face, ya, CORNICE_BOT)),
                    ),
                    out_n,
                    MAT_STONE,
                    cols=[ca, cb, c_hi, c_hi],
                )

        # 3) Projecting radial arch voussoir ring + centered proud keystone
        for side in (-1.0, 1.0):
            x_base = side * (X_OUT - 0.02)  # Embed 2 cm into spandrel (zero hairline seam)
            out_n = Vector((side, 0.0, 0.0))
            for i in range(ARCH_STEPS):
                is_key = i == key_idx
                ya, yb = ys[i], ys[i + 1]
                za, zb = zs[i], zs[i + 1]
                ra = Vector((0.0, math.cos(thetas[i]), math.sin(thetas[i])))
                rb = Vector((0.0, math.cos(thetas[i + 1]), math.sin(thetas[i + 1])))
                th = ring_thick * (1.28 if is_key else 1.0)
                proj = ring_proj * (1.45 if is_key else 1.0)
                x_front = side * (X_OUT + proj)

                in_a = Vector((x_front, ya, za))
                in_b = Vector((x_front, yb, zb))
                out_a = Vector((x_front, ya + ra.y * th, za + ra.z * th))
                out_b = Vector((x_front, yb + rb.y * th, zb + rb.z * th))

                in_a_bk = Vector((x_base, ya, za))
                in_b_bk = Vector((x_base, yb, zb))
                out_a_bk = Vector((x_base, out_a.y, out_a.z))
                out_b_bk = Vector((x_base, out_b.y, out_b.z))

                # Individual stone cell UVs so mortar joints follow the radial ring
                cell_u = (i % 4) * 0.25
                cell_v = ((i // 4) % 4) * 0.25
                v_uvs = [
                    (cell_u + 0.02, cell_v + 0.02),
                    (cell_u + 0.23, cell_v + 0.02),
                    (cell_u + 0.23, cell_v + 0.23),
                    (cell_u + 0.02, cell_v + 0.23),
                ]
                c_v = _ao_color(1.0 if is_key else (0.94 if i % 2 == 0 else 0.99))
                c_sh = _ao_color(0.78)

                # Front face of voussoir
                add_face(bm, uv_layer, col_layer, (in_a, in_b, out_b, out_a), out_n, MAT_STONE, uvs=v_uvs, cols=[c_v] * 4)
                # Outer top rim
                rim_n = (ra + rb).normalized()
                add_face(
                    bm,
                    uv_layer,
                    col_layer,
                    (out_a, out_b, out_b_bk, out_a_bk),
                    rim_n,
                    MAT_STONE,
                    uvs=v_uvs,
                    cols=[c_v, c_v, c_sh, c_sh],
                )
                # Inner soffit lip
                add_face(
                    bm,
                    uv_layer,
                    col_layer,
                    (in_a_bk, in_b_bk, in_b, in_a),
                    -rim_n,
                    MAT_STONE,
                    uvs=v_uvs,
                    cols=[c_sh] * 4,
                )
                # Proud keystone side cheeks
                if is_key:
                    add_face(
                        bm,
                        uv_layer,
                        col_layer,
                        (in_a_bk, in_a, out_a, out_a_bk),
                        Vector((0.0, -1.0, 0.0)),
                        MAT_STONE,
                        uvs=v_uvs,
                        cols=[c_sh] * 4,
                    )
                    add_face(
                        bm,
                        uv_layer,
                        col_layer,
                        (in_b, in_b_bk, out_b_bk, out_b),
                        Vector((0.0, 1.0, 0.0)),
                        MAT_STONE,
                        uvs=v_uvs,
                        cols=[c_sh] * 4,
                    )

    # 4) Spandrel masonry piers (Z = SPRING_Z..CORNICE_BOT) between adjacent arches & at ends
    for y0_top, y1_top, fixed_neg, fixed_pos in PIERS:
        for side in (-1.0, 1.0):
            x_face = side * X_OUT
            out_n = Vector((side, 0.0, 0.0))
            add_face(
                bm,
                uv_layer,
                col_layer,
                (
                    Vector((x_face, y0_top, SPRING_Z)),
                    Vector((x_face, y1_top, SPRING_Z)),
                    Vector((x_face, y1_top, CORNICE_BOT)),
                    Vector((x_face, y0_top, CORNICE_BOT)),
                ),
                out_n,
                MAT_STONE,
                cols=[_ao_color(0.88), _ao_color(0.88), _ao_color(0.92), _ao_color(0.92)],
            )
        # Close outer abutment end walls cleanly at Y = ±22.00 m up to DECK_Z
        if fixed_neg:
            add_face(
                bm,
                uv_layer,
                col_layer,
                (
                    Vector((-X_OUT, -SPAN_HALF, SPRING_Z)),
                    Vector((X_OUT, -SPAN_HALF, SPRING_Z)),
                    Vector((X_OUT, -SPAN_HALF, DECK_Z)),
                    Vector((-X_OUT, -SPAN_HALF, DECK_Z)),
                ),
                Vector((0.0, -1.0, 0.0)),
                MAT_STONE,
                cols=[_ao_color(0.84), _ao_color(0.84), _ao_color(0.94), _ao_color(0.94)],
            )
        if fixed_pos:
            add_face(
                bm,
                uv_layer,
                col_layer,
                (
                    Vector((X_OUT, SPAN_HALF, SPRING_Z)),
                    Vector((-X_OUT, SPAN_HALF, SPRING_Z)),
                    Vector((-X_OUT, SPAN_HALF, DECK_Z)),
                    Vector((X_OUT, SPAN_HALF, DECK_Z)),
                ),
                Vector((0.0, 1.0, 0.0)),
                MAT_STONE,
                cols=[_ao_color(0.84), _ao_color(0.84), _ao_color(0.94), _ao_color(0.94)],
            )

    # 5) Subtle vertical spandrel buttress pilasters aligned over every pier
    pil_proj = 0.12
    pil_w = 0.68
    for y0_top, y1_top, fixed_neg, fixed_pos in PIERS:
        if fixed_neg:
            py0, py1 = -SPAN_HALF, -SPAN_HALF + pil_w
        elif fixed_pos:
            py0, py1 = SPAN_HALF - pil_w, SPAN_HALF
        else:
            ym = 0.5 * (y0_top + y1_top)
            py0, py1 = ym - pil_w * 0.5, ym + pil_w * 0.5
        for side in (-1.0, 1.0):
            xa = side * (X_OUT - 0.02)
            xb = side * (X_OUT + pil_proj)
            if xb < xa:
                xa, xb = xb, xa
            add_box(
                bm,
                uv_layer,
                col_layer,
                xa,
                xb,
                py0,
                py1,
                SPRING_Z,
                CORNICE_BOT,
                MAT_STONE,
                ao_bot=0.88,
                ao_top=0.95,
                skip_bottom=True,
                skip_top=True,
            )


def add_cornice_deck_and_curbs(bm, uv_layer, col_layer) -> None:
    """Continuous deck stringcourse cornice, flush Z=26.00 m charcoal deck, and granite curbs."""
    # 1) Continuous projecting beveled stone stringcourse cornice on both outer sides (±X)
    cornice_x = X_OUT + 0.16
    for side in (-1.0, 1.0):
        # Beveled lower corbel flaring out from X_OUT to cornice_x
        x_in = side * (X_OUT - 0.02)
        x_out = side * cornice_x
        bx0, bx1 = (min(x_in, side * X_OUT), max(x_in, side * X_OUT))
        tx0, tx1 = (min(x_in, x_out), max(x_in, x_out))
        add_frustum(
            bm,
            uv_layer,
            col_layer,
            bx0,
            bx1,
            -SPAN_HALF,
            SPAN_HALF,
            CORNICE_BOT,
            tx0,
            tx1,
            -SPAN_HALF,
            SPAN_HALF,
            CORNICE_MID,
            MAT_STONE,
            ao_bot=0.76,
            ao_top=0.90,
        )
        # Vertical cornice fascia + flat top shelf
        add_box(
            bm,
            uv_layer,
            col_layer,
            tx0,
            tx1,
            -SPAN_HALF,
            SPAN_HALF,
            CORNICE_MID,
            CORNICE_TOP,
            MAT_STONE,
            ao_bot=0.90,
            ao_top=0.98,
            skip_bottom=True,
        )

    # 2) Flush matte charcoal riding roadway deck at EXACT Z = 26.000 m
    # Split into 4 bays along Y and 3 strips across X for smooth subtle curb-edge AO
    deck_ys = (-SPAN_HALF, -11.0, 0.0, 11.0, SPAN_HALF)
    deck_xs = (-ROAD_HALF, -2.65, 2.65, ROAD_HALF)
    deck_cs = (_ao_color(0.86), _ao_color(0.98), _ao_color(0.98), _ao_color(0.86))
    for yi in range(len(deck_ys) - 1):
        ya, yb = deck_ys[yi], deck_ys[yi + 1]
        for xi in range(len(deck_xs) - 1):
            xa, xb = deck_xs[xi], deck_xs[xi + 1]
            ca, cb = deck_cs[xi], deck_cs[xi + 1]
            add_face(
                bm,
                uv_layer,
                col_layer,
                (
                    Vector((xa, ya, DECK_Z)),
                    Vector((xb, ya, DECK_Z)),
                    Vector((xb, yb, DECK_Z)),
                    Vector((xa, yb, DECK_Z)),
                ),
                Vector((0.0, 0.0, 1.0)),
                MAT_DECK,
                cols=[ca, cb, cb, ca],
            )

    # 3) Crisp beveled dressed-granite wheel-guard curbs along inner parapet bases
    # Sits in X = [-3.20..-3.05] and [+3.05..+3.20], preserving 6.10 m clear asphalt!
    curb_w = 0.15
    curb_chamfer = 0.05
    curb_z_mid = DECK_Z + 0.10
    curb_z_top = DECK_Z + 0.15
    for side in (-1.0, 1.0):
        x_wall = side * ROAD_HALF
        x_road = side * (ROAD_HALF - curb_w)
        x_ch = side * (ROAD_HALF - curb_w + curb_chamfer)
        # Road-facing vertical kick face
        in_n = Vector((-side, 0.0, 0.0))
        add_face(
            bm,
            uv_layer,
            col_layer,
            (
                Vector((x_road, -SPAN_HALF, DECK_Z)),
                Vector((x_road, SPAN_HALF, DECK_Z)),
                Vector((x_road, SPAN_HALF, curb_z_mid)),
                Vector((x_road, -SPAN_HALF, curb_z_mid)),
            ),
            in_n,
            MAT_STONE,
            cols=[_ao_color(0.82), _ao_color(0.82), _ao_color(0.92), _ao_color(0.92)],
        )
        # 45-degree beveled top shoulder
        ch_n = Vector((-side, 0.0, 1.0)).normalized()
        add_face(
            bm,
            uv_layer,
            col_layer,
            (
                Vector((x_road, -SPAN_HALF, curb_z_mid)),
                Vector((x_road, SPAN_HALF, curb_z_mid)),
                Vector((x_ch, SPAN_HALF, curb_z_top)),
                Vector((x_ch, -SPAN_HALF, curb_z_top)),
            ),
            ch_n,
            MAT_STONE,
            cols=[_ao_color(0.92), _ao_color(0.92), _ao_color(0.98), _ao_color(0.98)],
        )
        # Flat curb top ledge meeting the inner parapet wall cleanly at X = ±3.20 m
        add_face(
            bm,
            uv_layer,
            col_layer,
            (
                Vector((x_ch, -SPAN_HALF, curb_z_top)),
                Vector((x_ch, SPAN_HALF, curb_z_top)),
                Vector((x_wall, SPAN_HALF, curb_z_top)),
                Vector((x_wall, -SPAN_HALF, curb_z_top)),
            ),
            Vector((0.0, 0.0, 1.0)),
            MAT_STONE,
            cols=[_ao_color(0.98), _ao_color(0.98), _ao_color(0.88), _ao_color(0.88)],
        )
        # Close curb end caps at Y = ±22.00 m
        for end_sign in (-1.0, 1.0):
            ye = end_sign * SPAN_HALF
            add_face(
                bm,
                uv_layer,
                col_layer,
                (
                    Vector((x_road, ye, DECK_Z)),
                    Vector((x_wall, ye, DECK_Z)),
                    Vector((x_wall, ye, curb_z_top)),
                    Vector((x_ch, ye, curb_z_top)),
                    Vector((x_road, ye, curb_z_mid)),
                ),
                Vector((0.0, end_sign, 0.0)),
                MAT_STONE,
                cols=[_ao_color(0.84)] * 5,
            )


def add_parapets_and_posts(bm, uv_layer, col_layer) -> None:
    """Low dressed-stone viaduct parapets (0.95 m tall), beveled coping, and pier pilaster posts."""
    # 5 pilaster posts aligned directly over the 5 piers (zero overlap with parapet bays!)
    post_w = 0.76
    posts = (
        (-SPAN_HALF, -SPAN_HALF + post_w, POST_END_TOP, True, False),
        (-10.80 - post_w * 0.5, -10.80 + post_w * 0.5, POST_INT_TOP, False, False),
        (-post_w * 0.5, post_w * 0.5, POST_INT_TOP, False, False),
        (10.80 - post_w * 0.5, 10.80 + post_w * 0.5, POST_INT_TOP, False, False),
        (SPAN_HALF - post_w, SPAN_HALF, POST_END_TOP, False, True),
    )

    for side in (-1.0, 1.0):
        # 1) Parapet wall bays running strictly between consecutive pilaster posts
        wall_x0 = side * ROAD_HALF
        wall_x1 = side * X_OUT
        wx0, wx1 = (min(wall_x0, wall_x1), max(wall_x0, wall_x1))

        # Coping projects +0.025 m inward (clear above handlebars) and +0.045 m outward
        cx0 = wx0 - (0.025 if side > 0 else 0.045)
        cx1 = wx1 + (0.045 if side > 0 else 0.025)

        for bi in range(len(posts) - 1):
            by0 = posts[bi][1]
            by1 = posts[bi + 1][0]
            # Main parapet wall body (inner face strictly at X = ±3.20 m!)
            add_box(
                bm,
                uv_layer,
                col_layer,
                wx0,
                wx1,
                by0,
                by1,
                CORNICE_TOP,
                PARAPET_WALL_TOP,
                MAT_STONE,
                ao_bot=0.88,
                ao_top=0.96,
                skip_bottom=True,
                skip_top=True,
            )
            # Crisp beveled overhanging coping stone (top at exact PARAPET_TOP = 26.95 m)
            add_chamfered_cap(
                bm,
                uv_layer,
                col_layer,
                cx0,
                cx1,
                by0,
                by1,
                PARAPET_WALL_TOP,
                PARAPET_WALL_TOP + 0.075,
                PARAPET_TOP,
                inset_x=0.055,
                inset_y0=0.0,
                inset_y1=0.0,
                ao_bot=0.92,
                ao_top=1.0,
            )

        # 2) Subtle pier pilaster posts (flush at X = ±3.20 m on roadway side, +0.08 m outside)
        p_in = side * ROAD_HALF
        p_out = side * (X_OUT + 0.08)
        px0, px1 = (min(p_in, p_out), max(p_in, p_out))
        for py0, py1, cap_top, fixed_neg, fixed_pos in posts:
            body_top = cap_top - 0.14
            add_box(
                bm,
                uv_layer,
                col_layer,
                px0,
                px1,
                py0,
                py1,
                CORNICE_TOP,
                body_top,
                MAT_STONE,
                ao_bot=0.88,
                ao_top=0.97,
                skip_bottom=True,
                skip_top=True,
            )
            # Keep end pilaster caps strictly flush at Y = ±22.00 m (exact 44.0 m span!)
            cap_y0 = py0 if fixed_neg else (py0 - 0.035)
            cap_y1 = py1 if fixed_pos else (py1 + 0.035)
            add_chamfered_cap(
                bm,
                uv_layer,
                col_layer,
                px0 - (0.03 if side > 0 else 0.045),
                px1 + (0.045 if side > 0 else 0.03),
                cap_y0,
                cap_y1,
                body_top,
                body_top + 0.075,
                cap_top,
                inset_x=0.07,
                inset_y0=0.05 if fixed_neg else 0.07,
                inset_y1=0.05 if fixed_pos else 0.07,
                ao_bot=0.93,
                ao_top=1.0,
            )


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def build() -> bpy.types.Object:
    clear_scene()
    mesh = bpy.data.meshes.new("pp_viaduct")
    obj = bpy.data.objects.new("pp_viaduct", mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    add_piers_and_plinths(bm, uv_layer, col_layer)
    add_arches_and_spandrels(bm, uv_layer, col_layer)
    add_cornice_deck_and_curbs(bm, uv_layer, col_layer)
    add_parapets_and_posts(bm, uv_layer, col_layer)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    print(f"built pp_viaduct: tris={tris} span={SPAN_HALF * 2.0:.1f}m deck_z={DECK_Z:.2f}m")
    return obj


# ---------------------------------------------------------------------------
# Materials, glTF export, and strict geometry/normal/COLOR_0 verification
# ---------------------------------------------------------------------------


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
    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, "pp_viaduct.gltf")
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
        raise RuntimeError(f"export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        name = "viaduct_deck.png" if "deck" in raw else "viaduct_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["roughnessFactor"] = 0.96

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def verify_gltf(path: str) -> dict:
    """Verify exact glTF Y-up contract: 44 m span, Z=0 feet, 26 m deck, outward normals, COLOR_0."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    total_tris = 0
    surfaces = []
    c0_min = 1.0
    has_c1 = False

    # Normal checks in glTF Y-up space (X=width, Y=height, Z=-Blender_Y)
    deck_up = 0
    inner_left_inward = 0
    inner_right_inward = 0
    outer_spandrel_left = 0
    outer_spandrel_right = 0
    arch_soffit_down = 0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        pacc = accessors[attrs["POSITION"]]
        pbv = views[pacc["bufferView"]]
        pstart = pbv.get("byteOffset", 0) + pacc.get("byteOffset", 0)
        pstride = pbv.get("byteStride", 12)
        nacc = accessors[attrs["NORMAL"]]
        nbv = views[nacc["bufferView"]]
        nstart = nbv.get("byteOffset", 0) + nacc.get("byteOffset", 0)
        nstride = nbv.get("byteStride", 12)

        mat_name = doc["materials"][prim["material"]]["name"]
        for i in range(pacc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, pstart + i * pstride)
            nx, ny, nz = struct.unpack_from("<3f", blob, nstart + i * nstride)
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

            # 1) Roadway deck top points straight +Y at exact DECK_Z = 26.00 m
            if mat_name == "Deck" and abs(y - DECK_Z) < 0.005 and abs(x) <= ROAD_HALF + 0.05 and ny > 0.99:
                deck_up += 1
            # 2) Inner parapet walls at X = ±3.20 m face INWARD toward roadway
            if mat_name == "Stone" and DECK_Z <= y <= PARAPET_WALL_TOP + 0.02:
                if abs(x + ROAD_HALF) < 0.02 and nx > 0.95:
                    inner_left_inward += 1
                if abs(x - ROAD_HALF) < 0.02 and nx < -0.95:
                    inner_right_inward += 1
            # 3) Outer spandrel walls at X = ±3.68 m face OUTWARD
            if mat_name == "Stone" and SPRING_Z <= y <= CORNICE_BOT:
                if abs(x + X_OUT) < 0.02 and nx < -0.95:
                    outer_spandrel_left += 1
                if abs(x - X_OUT) < 0.02 and nx > 0.95:
                    outer_spandrel_right += 1
            # 4) Arch barrel soffit faces downward (-Y) inside arch crown region
            if mat_name == "Stone" and SPRING_Z + 1.0 <= y <= SPRING_Z + ARCH_R + 0.02 and abs(x) < X_OUT - 0.05:
                if ny < -0.35:
                    arch_soffit_down += 1

        if "COLOR_0" in attrs:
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

        tris = accessors[prim["indices"]]["count"] // 3
        total_tris += tris
        surfaces.append(
            dict(
                material=mat_name,
                triangles=tris,
                transparency="disabled",
                alpha_scissor_threshold=None,
                cull_disabled=False,
                vertex_color="COLOR_0" in attrs,
            )
        )

    assert deck_up > 0, "Deck top normals missing (+Y at Z=26.0 m)!"
    assert inner_left_inward > 0 and inner_right_inward > 0, "Inner parapet normals must face the roadway!"
    assert outer_spandrel_left > 0 and outer_spandrel_right > 0, "Outer spandrel normals must face outward!"
    assert arch_soffit_down > 0, "Arch soffit normals must point downward into the gorge!"
    # COLOR_0 is exported linear by Blender (sRGB 0.55..0.95 -> linear ~0.26..0.89).
    assert not has_c1 and 0.25 <= c0_min < 0.95, f"COLOR_0 check failed: c0_min={c0_min:.3f} has_c1={has_c1}"
    assert abs(mins[1]) < 0.002, f"Pier feet must sit on glTF Y = 0, got {mins[1]}"
    span_z = maxs[2] - mins[2]
    assert abs(span_z - 44.0) < 0.005, f"Viaduct span along glTF Z must be 44.0 m, got {span_z:.4f}"
    assert 2200 <= total_tris <= 4500, f"Triangle count {total_tris} outside 2200..4500 budget!"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = dict(
        triangles=total_tris,
        height_m=round(size[1], 3),
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_size_m=size,
        c0_min=round(c0_min, 3),
        surfaces=surfaces,
    )
    print(
        f"verified pp_viaduct.gltf: tris={total_tris} "
        f"(stone={surfaces[0]['triangles']}, deck={surfaces[1]['triangles']}) "
        f"aabb_min={stats['aabb_min_m']} aabb_size={size} c0_min={stats['c0_min']} "
        f"normals_ok=(deck={deck_up}, inL={inner_left_inward}, inR={inner_right_inward}, "
        f"spL={outer_spandrel_left}, spR={outer_spandrel_right}, soffit={arch_soffit_down})"
    )
    return stats


# ---------------------------------------------------------------------------
# Dual-angle preview renders (soaring 3/4 side + rider's-eye deck view)
# ---------------------------------------------------------------------------


def render_previews() -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("ViaductPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.55, 0.70, 0.84, 1.0)
        bg.inputs[1].default_value = 0.80

    # Deep gorge floor plane with subtle turquoise river strip at Z = 0
    bpy.ops.mesh.primitive_plane_add(size=240.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    gmat = bpy.data.materials.new("_prev_gorge")
    gbsdf = gmat.node_tree.nodes.get("Principled BSDF")
    if gbsdf:
        gbsdf.inputs["Base Color"].default_value = (0.28, 0.36, 0.34, 1.0)
        gbsdf.inputs["Roughness"].default_value = 0.96
    ground.data.materials.append(gmat)

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.04))
    river = bpy.context.active_object
    river.scale = (180.0, 14.0, 1.0)
    rmat = bpy.data.materials.new("_prev_river")
    rbsdf = rmat.node_tree.nodes.get("Principled BSDF")
    if rbsdf:
        rbsdf.inputs["Base Color"].default_value = (0.18, 0.66, 0.72, 1.0)
        rbsdf.inputs["Roughness"].default_value = 0.92
    river.data.materials.append(rmat)

    # Morning alpine directional sun + gentle sky fill
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.0
    sun.data.color = (1.0, 0.95, 0.87)
    sun.rotation_euler = (math.radians(50.0), math.radians(8.0), math.radians(-38.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    scene.camera = cam
    cam.data.clip_start = 0.05
    cam.data.clip_end = 400.0

    # 1) Dramatic 3/4 side view showing all 5 pier plinths on Z=0 and full 44 m soaring silhouette
    scene.render.resolution_x = 1440
    scene.render.resolution_y = 860
    cam.data.lens = 30.0
    target_side = Vector((0.0, 0.0, 13.0))
    cam.location = Vector((45.0, -38.0, 17.0))
    cam.rotation_euler = (target_side - cam.location).to_track_quat("-Z", "Y").to_euler()
    out_side = os.path.join(PREVIEW_DIR, "pp_viaduct_side.png")
    scene.render.filepath = out_side
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {out_side}")

    # 2) Rider's-eye deck view straight down the roadway (verifies inner parapet normals & clearances)
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 760
    cam.data.lens = 30.0
    target_deck = Vector((0.0, 12.0, DECK_Z + 0.65))
    cam.location = Vector((0.65, -24.5, DECK_Z + 1.55))
    cam.rotation_euler = (target_deck - cam.location).to_track_quat("-Z", "Y").to_euler()
    out_deck = os.path.join(PREVIEW_DIR, "pp_viaduct_deck.png")
    scene.render.filepath = out_deck
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {out_deck}")


def main() -> int:
    stone = paint_viaduct_stone()
    deck = paint_viaduct_deck()
    obj = build()
    obj.data.materials.append(make_material("Stone", stone, 0.96))
    obj.data.materials.append(make_material("Deck", deck, 0.96))
    path = export_gltf(obj)
    stats = verify_gltf(path)
    stats_path = os.path.join(ROOT, "target", "pp_viaduct_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    render_previews()
    print("PP_VIADUCT_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
