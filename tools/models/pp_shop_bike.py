# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (Details, Seamless Textures & Final Polish) for `pp_shop_bike` —
Millbrook Old Town Cycle Shop & Cafe.

Blender 5.3 headless script (Z-up, 1 unit = 1 m).
Front facade faces Blender -Y (glTF +Z after export_yup=True), matching
`pp_house_1` and `pp_house_2` in `tools/models/pp_houses.py`.

Structural contract:
  - Width (X):  ~7.4 m (eaves & purlins -3.70..+3.70 m)
  - Depth (Y):  ~6.74 m (front hanging sign to rear eaves -3.72..+3.02 m)
  - Height (Z): ~8.35 m above Z = 0.0 m (ridge cap at Z = +8.35 m)
  - Buried granite plinth: Z = +0.72 m down to Z = -2.00 m (closed bottom cap)
  - Five 512x512 seamless procedural textures: `shop_bike_*.png`
  - Smooth shading by default + 46-deg EDGE_SPLIT for crisp architectural creases
  - Opaque matte PBR, linear COLOR_0 >= 0.27, no COLOR_1, zero node transforms

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_shop_bike.py"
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

ASSET_ID = "pp_shop_bike"
FOOT_Z0 = -2.00

# ---------------------------------------------------------------------------
# Palette & colour helpers (Travel-Poster Alpine Village, docs/alpine-village.md)
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(v: float, cool: float = 0.0) -> tuple[float, float, float, float]:
    """Smooth continuous AO vertex colour (sRGB >= 0.62 -> linear >= 0.34 >= 0.27)."""
    return (
        clamp01(max(0.62, v - cool * 0.04)),
        clamp01(max(0.62, v - cool * 0.015)),
        clamp01(max(0.62, v + cool * 0.03)),
        1.0,
    )


# Material slots: (name, texture_filename_or_None, linear_baseColorFactor)
MATERIALS_SPEC: list[tuple[str, str | None, tuple[float, float, float, float]]] = [
    ("Granite", "shop_bike_stone.png", (1.0, 1.0, 1.0, 1.0)),
    ("ShopGreen", "shop_bike_green.png", (1.0, 1.0, 1.0, 1.0)),
    ("Timber", "shop_bike_wood.png", (1.0, 1.0, 1.0, 1.0)),
    # Warm ochre tint multiplied cleanly over warm cream plaster texture
    ("PlasterOchre", "shop_bike_plaster.png", (0.96, 0.70, 0.38, 1.0)),
    ("PlasterCream", "shop_bike_plaster.png", (1.0, 1.0, 1.0, 1.0)),
    ("SlateRoof", "shop_bike_roof.png", (1.0, 1.0, 1.0, 1.0)),
    ("Iron", None, hex_lin_rgba(0x2B3950)),
    ("SunGlass", None, hex_lin_rgba(0xF4D484)),
    ("EmberAccent", None, hex_lin_rgba(0xE87E42)),
    ("Foliage", None, hex_lin_rgba(0x447A58)),
]

MAT_GRANITE = 0
MAT_SHOP_GREEN = 1
MAT_TIMBER = 2
MAT_PLASTER_OCHRE = 3
MAT_PLASTER_CREAM = 4
MAT_SLATE = 5
MAT_IRON = 6
MAT_SUN_GLASS = 7
MAT_EMBER = 8
MAT_FOLIAGE = 9


# ---------------------------------------------------------------------------
# Deterministic periodic noise & 512x512 seamless matte painterly textures
# ---------------------------------------------------------------------------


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
    fx = fx * fx * (3.0 - 2.0 * fx)
    fy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    n00 = _hash2(x0, y0, seed)
    n10 = _hash2(x1, y0, seed)
    n01 = _hash2(x0, y1, seed)
    n11 = _hash2(x1, y1, seed)
    nx0 = n00 * (1.0 - fx) + n10 * fx
    nx1 = n01 * (1.0 - fx) + n11 * fx
    return nx0 * (1.0 - fy) + nx1 * fy


def _fbm(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx * (1 << o), fy * (1 << o), seed + o * 13.7)
        norm += amp
        amp *= 0.5
    return val / norm


def _paint_png(filename: str, size: int, pixel_fn) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    img = bpy.data.images.new(filename, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)
    min_lum = 1.0
    max_lum = 0.0
    sum_lum = 0.0
    for y in range(size):
        v = y / size
        for x in range(size):
            u = x / size
            r, g, b = pixel_fn(u, v)
            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            lum = srgb_lum((r, g, b))
            min_lum = min(min_lum, lum)
            max_lum = max(max_lum, lum)
            sum_lum += lum
            i = (y * size + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)
    avg_lum = sum_lum / (size * size)
    assert 0.18 <= min_lum and max_lum <= 0.88, (
        f"{filename} luma [{min_lum:.3f}, {max_lum:.3f}] outside [0.18, 0.88]"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={min_lum:.3f} avg={avg_lum:.3f} max={max_lum:.3f})")
    return path


def generate_textures() -> dict[str, str]:
    """Generate five 512x512 seamless matte painterly textures (`shop_bike_*.png`)."""
    out: dict[str, str] = {}

    # 1) shop_bike_stone.png — Dressed alpine granite ashlar (#7A838E - #98A2AD)
    base_stone = hex_srgb(0x88919B)
    row_cuts = (
        (0.00, 0.26, 0.52, 0.77, 1.00),
        (0.00, 0.19, 0.47, 0.72, 1.00),
        (0.00, 0.31, 0.58, 0.84, 1.00),
        (0.00, 0.16, 0.42, 0.73, 1.00),
    )

    def stone_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 4
        wob_v = (_fbm(u, v, 4, 4, 2, 1.7) - 0.5) * 0.014
        wob_u = (_fbm(u, v, 4, 4, 2, 5.9) - 0.5) * 0.012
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

        h_blk = _hash2(col, row, 2.3)
        h_cool = _hash2(col + 11, row + 5, 4.1)
        tone = 0.90 + 0.18 * h_blk
        cool = (h_cool - 0.5) * 0.036

        # Mortar joints & crisp top-edge chisel highlight
        mortar_h = min(v_loc, 1.0 - v_loc)
        mortar_v = min(uu - u0, u1 - uu) * 3.5
        edge = min(mortar_h, mortar_v)
        grain = (_fbm(u, v, 10, 10, 3, 9.1) - 0.5) * 0.065

        if edge < 0.055:
            m = 0.68 + 0.18 * (edge / 0.055)
            return (
                base_stone[0] * m + grain * 0.4,
                base_stone[1] * m + grain * 0.4,
                base_stone[2] * (m + 0.02) + grain * 0.4,
            )

        bevel = 0.032 if v_loc > 0.84 else (-0.024 if v_loc < 0.14 else 0.0)
        return (
            base_stone[0] * tone - cool + grain + bevel,
            base_stone[1] * tone + grain + bevel,
            base_stone[2] * tone + cool + grain + bevel,
        )

    out["shop_bike_stone.png"] = _paint_png("shop_bike_stone.png", 512, stone_px)

    # 2) shop_bike_green.png — Painted alpine-green vertical timber storefront wainscoting (#35695D)
    base_green = hex_srgb(0x386D61)

    def green_px(u: float, v: float) -> tuple[float, float, float]:
        planks = 8
        pu = (u * planks) % 1.0
        p_idx = int(u * planks) % planks
        p_var = (_hash2(p_idx, 3, 7.1) - 0.5) * 0.065
        streak = (_fbm(u, v, 24, 4, 3, 12.3) - 0.5) * 0.055
        brush = (_fbm(u, v, 6, 6, 2, 18.7) - 0.5) * 0.035

        seam_d = min(pu, 1.0 - pu)
        if seam_d < 0.045:
            k = 0.68 + 0.24 * (seam_d / 0.045)
            return (base_green[0] * k, base_green[1] * k, base_green[2] * k)
        bevel = 0.022 if pu < 0.12 else (-0.018 if pu > 0.88 else 0.0)
        d = p_var + streak + brush + bevel
        return (base_green[0] + d * 0.7, base_green[1] + d, base_green[2] + d * 0.9)

    out["shop_bike_green.png"] = _paint_png("shop_bike_green.png", 512, green_px)

    # 3) shop_bike_plaster.png — Warm sunlit cream-ochre trowel plaster (#EAE0CC)
    base_plaster = hex_srgb(0xE8DEC9)

    def plaster_px(u: float, v: float) -> tuple[float, float, float]:
        broad = (_fbm(u, v, 4, 4, 3, 21.4) - 0.5) * 0.055
        trowel = (_fbm(u, v, 10, 8, 3, 33.1) - 0.5) * 0.040
        warm = (_fbm(u, v, 5, 5, 2, 41.8) - 0.5) * 0.024
        d = broad + trowel
        return (
            clamp01(min(0.90, base_plaster[0] + d + warm)),
            clamp01(min(0.88, base_plaster[1] + d)),
            clamp01(min(0.84, base_plaster[2] + d - warm)),
        )

    out["shop_bike_plaster.png"] = _paint_png("shop_bike_plaster.png", 512, plaster_px)

    # 4) shop_bike_wood.png — Warm alpine oak timber grain (#875B39)
    base_wood = hex_srgb(0x885C3A)

    def wood_px(u: float, v: float) -> tuple[float, float, float]:
        boards = 4
        bu = (u * boards) % 1.0
        b_idx = int(u * boards) % boards
        b_var = (_hash2(b_idx, 9, 51.2) - 0.5) * 0.075
        wavy = math.sin((u * 14.0 + _fbm(u, v, 4, 4, 2, 62.5) * 2.2) * math.pi) * 0.038
        fine = (_fbm(u, v, 20, 4, 3, 73.9) - 0.5) * 0.055
        seam_d = min(bu, 1.0 - bu)
        if seam_d < 0.032:
            k = 0.66 + 0.25 * (seam_d / 0.032)
            return (base_wood[0] * k, base_wood[1] * k, base_wood[2] * k)
        d = b_var + wavy + fine
        return (
            base_wood[0] + d * 1.05,
            base_wood[1] + d * 0.85,
            base_wood[2] + d * 0.65,
        )

    out["shop_bike_wood.png"] = _paint_png("shop_bike_wood.png", 512, wood_px)

    # 5) shop_bike_roof.png — Weathered blue-slate shingle courses (#3E4D62)
    base_slate = hex_srgb(0x415065)

    def roof_px(u: float, v: float) -> tuple[float, float, float]:
        rows = 8
        cols = 6
        row = int(v * rows) % rows
        v_loc = (v * rows) % 1.0
        u_shift = (u + (0.5 / cols if row % 2 == 1 else 0.0)) % 1.0
        col = int(u_shift * cols) % cols
        u_loc = (u_shift * cols) % 1.0

        h_tile = _hash2(col, row, 88.3)
        h_blue = _hash2(col + 17, row + 11, 94.1)
        tone = 0.88 + 0.24 * h_tile
        blue_shift = (h_blue - 0.5) * 0.035
        grain = (_fbm(u, v, 12, 12, 2, 102.7) - 0.5) * 0.042

        # Crisp bottom lap shadow + subtle vertical gap between shingles
        if v_loc < 0.09:
            k = 0.70 + 0.22 * (v_loc / 0.09)
            return (base_slate[0] * k, base_slate[1] * k, base_slate[2] * k)
        if min(u_loc, 1.0 - u_loc) < 0.035:
            k = 0.76
            return (base_slate[0] * k, base_slate[1] * k, base_slate[2] * k)

        lip = 0.025 if v_loc < 0.20 else 0.0
        return (
            base_slate[0] * tone - blue_shift + grain + lip,
            base_slate[1] * tone + grain + lip,
            base_slate[2] * tone + blue_shift + grain + lip,
        )

    out["shop_bike_roof.png"] = _paint_png("shop_bike_roof.png", 512, roof_px)
    return out


# ---------------------------------------------------------------------------
# BMesh geometry helpers (smooth shading by default, world-aligned UVs, AO)
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    if len(pts) < 3:
        return Vector((0.0, 0.0, 1.0))
    n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
    if n.length < 1e-8 and len(pts) >= 4:
        n = (pts[2] - pts[0]).cross(pts[3] - pts[0])
    return n.normalized() if n.length >= 1e-8 else Vector((0.0, 0.0, 1.0))


def _mat_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_GRANITE:
        sx, sy = 0.52, 0.88
    elif mat_idx == MAT_SHOP_GREEN:
        sx, sy = 0.55, 0.45
    elif mat_idx == MAT_SLATE:
        sx, sy = 0.52, 0.56
    elif mat_idx == MAT_TIMBER:
        sx, sy = 0.75, 0.45
    else:
        sx, sy = 0.40, 0.40

    if az >= ax and az >= ay:
        return (p.x * sx, p.y * sy)
    if ax >= ay:
        return (p.y * sx, p.z * sy)
    return (p.x * sx, p.z * sy)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]] | tuple[float, float, float, float],
    smooth: bool = True,
    outward: Vector | None = None,
) -> bmesh.types.BMFace:
    pts = list(pts)
    per_vert = isinstance(cols, list)
    cols_list = list(cols) if per_vert else None
    n = _face_normal(pts)
    if outward is not None and outward.length > 1e-8 and n.dot(outward) < 0.0:
        pts.reverse()
        if cols_list is not None:
            cols_list.reverse()
        n = _face_normal(pts)
    verts = [bm.verts.new(p) for p in pts]
    face = bm.faces.new(verts)
    face.material_index = mat_idx
    face.smooth = smooth
    face.normal_update()
    if outward is not None and outward.length > 1e-8:
        assert face.normal.dot(outward) > 0.0, (
            f"face normal {face.normal} disagrees with outward {outward}"
        )
    for idx, loop in enumerate(face.loops):
        loop[uv_layer].uv = _mat_uv(pts[idx], n, mat_idx)
        c = cols_list[idx] if cols_list is not None else cols
        loop[col_layer] = c
    return face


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
    mat_idx: int,
    col_bot: tuple[float, float, float, float] | None = None,
    col_top: tuple[float, float, float, float] | None = None,
    skip_bottom: bool = False,
    skip_top: bool = False,
) -> None:
    if col_bot is None:
        col_bot = ao_col(0.84, 0.08)
    if col_top is None:
        col_top = ao_col(0.98, 0.0)
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    if z0 > z1:
        z0, z1 = z1, z0
    v000 = Vector((x0, y0, z0))
    v100 = Vector((x1, y0, z0))
    v110 = Vector((x1, y1, z0))
    v010 = Vector((x0, y1, z0))
    v001 = Vector((x0, y0, z1))
    v101 = Vector((x1, y0, z1))
    v111 = Vector((x1, y1, z1))
    v011 = Vector((x0, y1, z1))

    add_face(bm, uv_layer, col_layer, [v000, v100, v101, v001], mat_idx, [col_bot, col_bot, col_top, col_top], outward=Vector((0.0, -1.0, 0.0)))
    add_face(bm, uv_layer, col_layer, [v110, v010, v011, v111], mat_idx, [col_bot, col_bot, col_top, col_top], outward=Vector((0.0, 1.0, 0.0)))
    add_face(bm, uv_layer, col_layer, [v010, v000, v001, v011], mat_idx, [col_bot, col_bot, col_top, col_top], outward=Vector((-1.0, 0.0, 0.0)))
    add_face(bm, uv_layer, col_layer, [v100, v110, v111, v101], mat_idx, [col_bot, col_bot, col_top, col_top], outward=Vector((1.0, 0.0, 0.0)))
    if not skip_top:
        add_face(bm, uv_layer, col_layer, [v001, v101, v111, v011], mat_idx, col_top, outward=Vector((0.0, 0.0, 1.0)))
    if not skip_bottom:
        add_face(bm, uv_layer, col_layer, [v010, v110, v100, v000], mat_idx, col_bot, outward=Vector((0.0, 0.0, -1.0)))


def add_frustum(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    bx0: float,
    bx1: float,
    by0: float,
    by1: float,
    z0: float,
    tx0: float,
    tx1: float,
    ty0: float,
    ty1: float,
    z1: float,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    cap_bottom: bool = True,
    cap_top: bool = True,
) -> None:
    if bx0 > bx1:
        bx0, bx1 = bx1, bx0
    if by0 > by1:
        by0, by1 = by1, by0
    if tx0 > tx1:
        tx0, tx1 = tx1, tx0
    if ty0 > ty1:
        ty0, ty1 = ty1, ty0
    b00 = Vector((bx0, by0, z0))
    b10 = Vector((bx1, by0, z0))
    b11 = Vector((bx1, by1, z0))
    b01 = Vector((bx0, by1, z0))
    t00 = Vector((tx0, ty0, z1))
    t10 = Vector((tx1, ty0, z1))
    t11 = Vector((tx1, ty1, z1))
    t01 = Vector((tx0, ty1, z1))
    center = (b00 + b10 + b11 + b01 + t00 + t10 + t11 + t01) * 0.125

    for quad, cols in (
        ([b00, b10, t10, t00], [col_bot, col_bot, col_top, col_top]),
        ([b11, b01, t01, t11], [col_bot, col_bot, col_top, col_top]),
        ([b01, b00, t00, t01], [col_bot, col_bot, col_top, col_top]),
        ([b10, b11, t11, t10], [col_bot, col_bot, col_top, col_top]),
    ):
        mid = (quad[0] + quad[1] + quad[2] + quad[3]) * 0.25
        add_face(bm, uv_layer, col_layer, quad, mat_idx, cols, outward=mid - center)
    if cap_top:
        add_face(bm, uv_layer, col_layer, [t00, t10, t11, t01], mat_idx, col_top, outward=Vector((0.0, 0.0, 1.0 if z1 >= z0 else -1.0)))
    if cap_bottom:
        add_face(bm, uv_layer, col_layer, [b01, b11, b10, b00], mat_idx, col_bot, outward=Vector((0.0, 0.0, -1.0 if z1 >= z0 else 1.0)))


def add_oriented_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    width: float,
    depth: float,
    mat_idx: int,
    col_a: tuple[float, float, float, float] | None = None,
    col_b: tuple[float, float, float, float] | None = None,
) -> None:
    if col_a is None:
        col_a = ao_col(0.86, 0.06)
    if col_b is None:
        col_b = ao_col(0.96, 0.0)
    axis = p1 - p0
    if axis.length < 1e-6:
        return
    d = axis.normalized()
    up_ref = Vector((0.0, 0.0, 1.0)) if abs(d.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = d.cross(up_ref).normalized() * (width * 0.5)
    v = d.cross(u).normalized() * (depth * 0.5)

    a0 = p0 - u - v
    a1 = p0 + u - v
    a2 = p0 + u + v
    a3 = p0 - u + v
    b0 = p1 - u - v
    b1 = p1 + u - v
    b2 = p1 + u + v
    b3 = p1 - u + v

    add_face(bm, uv_layer, col_layer, [a0, a1, b1, b0], mat_idx, [col_a, col_a, col_b, col_b], outward=-v)
    add_face(bm, uv_layer, col_layer, [a1, a2, b2, b1], mat_idx, [col_a, col_a, col_b, col_b], outward=u)
    add_face(bm, uv_layer, col_layer, [a2, a3, b3, b2], mat_idx, [col_a, col_a, col_b, col_b], outward=v)
    add_face(bm, uv_layer, col_layer, [a3, a0, b0, b3], mat_idx, [col_a, col_a, col_b, col_b], outward=-u)
    add_face(bm, uv_layer, col_layer, [a3, a2, a1, a0], mat_idx, col_a, outward=-d)
    add_face(bm, uv_layer, col_layer, [b0, b1, b2, b3], mat_idx, col_b, outward=d)


def add_torus_ring_yz(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    cz: float,
    major_r: float,
    minor_r: float,
    mat_idx: int,
    col: tuple[float, float, float, float],
    major_segs: int = 12,
    minor_segs: int = 6,
) -> None:
    """Closed manifold torus wheel lying in the Y-Z plane (for hanging bicycle sign)."""
    ring_pts: list[list[Vector]] = []
    ring_centers: list[Vector] = []
    for i in range(major_segs):
        ang = (2.0 * math.pi * i) / major_segs
        ca, sa = math.cos(ang), math.sin(ang)
        center = Vector((cx, cy + major_r * ca, cz + major_r * sa))
        ring_centers.append(center)
        radial = Vector((0.0, ca, sa))
        side = Vector((1.0, 0.0, 0.0))
        sec = []
        for j in range(minor_segs):
            bang = (2.0 * math.pi * j) / minor_segs
            p = center + radial * (minor_r * math.cos(bang)) + side * (minor_r * math.sin(bang))
            sec.append(p)
        ring_pts.append(sec)

    for i in range(major_segs):
        i_next = (i + 1) % major_segs
        c_mid = (ring_centers[i] + ring_centers[i_next]) * 0.5
        for j in range(minor_segs):
            j_next = (j + 1) % minor_segs
            p00 = ring_pts[i][j]
            p10 = ring_pts[i_next][j]
            p11 = ring_pts[i_next][j_next]
            p01 = ring_pts[i][j_next]
            quad = [p00, p01, p11, p10]
            mid = (p00 + p10 + p11 + p01) * 0.25
            add_face(bm, uv_layer, col_layer, quad, mat_idx, col, smooth=True, outward=mid - c_mid)


def add_cylinder_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    cy: float,
    cz: float,
    radius: float,
    mat_idx: int,
    col: tuple[float, float, float, float],
    segs: int = 8,
) -> None:
    if x0 > x1:
        x0, x1 = x1, x0
    ring0 = []
    ring1 = []
    for i in range(segs):
        ang = (2.0 * math.pi * i) / segs
        dy = radius * math.cos(ang)
        dz = radius * math.sin(ang)
        ring0.append(Vector((x0, cy + dy, cz + dz)))
        ring1.append(Vector((x1, cy + dy, cz + dz)))
    for i in range(segs):
        inext = (i + 1) % segs
        out_r = Vector((
            0.0,
            (ring0[i].y + ring0[inext].y) * 0.5 - cy,
            (ring0[i].z + ring0[inext].z) * 0.5 - cz,
        ))
        add_face(bm, uv_layer, col_layer, [ring0[i], ring0[inext], ring1[inext], ring1[i]], mat_idx, col, smooth=True, outward=out_r)
    add_face(bm, uv_layer, col_layer, list(reversed(ring0)), mat_idx, col, smooth=True, outward=Vector((-1.0, 0.0, 0.0)))
    add_face(bm, uv_layer, col_layer, ring1, mat_idx, col, smooth=True, outward=Vector((1.0, 0.0, 0.0)))


def add_sculpted_bloom(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    cz: float,
    rx: float,
    ry: float,
    rz: float,
    mat_idx: int,
    col_bot: tuple[float, float, float, float],
    col_top: tuple[float, float, float, float],
    segs: int = 6,
) -> None:
    """Low-poly sculpted floral cushion (octahedral/hexagonal gem dome) for flower boxes."""
    center = Vector((cx, cy, cz))
    top = Vector((cx, cy, cz + rz))
    bot = Vector((cx, cy, cz - rz * 0.45))
    ring = []
    for i in range(segs):
        ang = (2.0 * math.pi * i) / segs
        ring.append(Vector((cx + rx * math.cos(ang), cy + ry * math.sin(ang), cz)))
    for i in range(segs):
        inext = (i + 1) % segs
        t_top = [ring[i], ring[inext], top]
        t_bot = [ring[inext], ring[i], bot]
        add_face(bm, uv_layer, col_layer, t_top, mat_idx, [col_bot, col_bot, col_top], smooth=True, outward=(t_top[0] + t_top[1] + t_top[2]) / 3.0 - center)
        add_face(bm, uv_layer, col_layer, t_bot, mat_idx, [col_bot, col_bot, col_bot], smooth=True, outward=(t_bot[0] + t_bot[1] + t_bot[2]) / 3.0 - center)


# ---------------------------------------------------------------------------
# Architectural sub-assemblies
# ---------------------------------------------------------------------------


def add_framed_window(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    wall_face: str,
    pos_along: float,
    wall_coord: float,
    z0: float,
    width: float,
    height: float,
    shutters: bool = True,
    shutter_mat: int = MAT_SHOP_GREEN,
) -> None:
    hw = width * 0.5
    z1 = z0 + height
    frame_t = 0.08
    frame_d = 0.11

    def wbox(a0: float, a1: float, d_in: float, d_out: float, zb: float, zt: float, mat: int, cb, ct):
        if wall_face == "-Y":
            add_box(bm, uv_layer, col_layer, pos_along + a0, pos_along + a1, wall_coord - d_out, wall_coord + d_in, zb, zt, mat, cb, ct)
        elif wall_face == "+Y":
            add_box(bm, uv_layer, col_layer, pos_along - a1, pos_along - a0, wall_coord - d_in, wall_coord + d_out, zb, zt, mat, cb, ct)
        elif wall_face == "-X":
            add_box(bm, uv_layer, col_layer, wall_coord - d_out, wall_coord + d_in, pos_along - a1, pos_along - a0, zb, zt, mat, cb, ct)
        elif wall_face == "+X":
            add_box(bm, uv_layer, col_layer, wall_coord - d_in, wall_coord + d_out, pos_along + a0, pos_along + a1, zb, zt, mat, cb, ct)

    wbox(-hw + frame_t * 0.5, hw - frame_t * 0.5, 0.02, 0.04, z0 + frame_t * 0.5, z1 - frame_t * 0.5, MAT_SUN_GLASS, ao_col(0.88, 0.02), ao_col(1.0, 0.0))
    wbox(-hw, -hw + frame_t, 0.02, frame_d, z0, z1, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.95, 0.0))
    wbox(hw - frame_t, hw, 0.02, frame_d, z0, z1, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.95, 0.0))
    wbox(-hw - 0.03, hw + 0.03, 0.02, frame_d + 0.03, z1 - frame_t, z1 + 0.04, MAT_TIMBER, ao_col(0.84, 0.04), ao_col(0.98, 0.0))
    wbox(-hw - 0.06, hw + 0.06, 0.02, frame_d + 0.07, z0 - 0.06, z0 + frame_t * 0.9, MAT_TIMBER, ao_col(0.78, 0.08), ao_col(0.96, 0.0))
    wbox(-0.028, 0.028, 0.0, 0.065, z0 + frame_t * 0.5, z1 - frame_t * 0.5, MAT_TIMBER, ao_col(0.84, 0.04), ao_col(0.96, 0.0))
    mid_z = z0 + height * 0.52
    wbox(-hw + frame_t * 0.5, hw - frame_t * 0.5, 0.0, 0.065, mid_z - 0.026, mid_z + 0.026, MAT_TIMBER, ao_col(0.84, 0.04), ao_col(0.96, 0.0))

    if shutters:
        sw = min(0.38, width * 0.42)
        wbox(-hw - sw - 0.02, -hw - 0.02, 0.0, 0.07, z0 + 0.02, z1 - 0.02, shutter_mat, ao_col(0.82, 0.06), ao_col(0.98, 0.0))
        wbox(hw + 0.02, hw + sw + 0.02, 0.0, 0.07, z0 + 0.02, z1 - 0.02, shutter_mat, ao_col(0.82, 0.06), ao_col(0.98, 0.0))


def add_flower_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y_front: float,
    z0: float,
) -> None:
    """Chunky timber flower box with beveled foliage mound & sculpted travel-poster blooms."""
    y_back = y_front + 0.28
    # Tapered wooden trough + rim lip
    add_frustum(
        bm, uv_layer, col_layer,
        x0 + 0.04, x1 - 0.04, y_front + 0.04, y_back - 0.02, z0,
        x0, x1, y_front, y_back, z0 + 0.23,
        MAT_TIMBER, ao_col(0.74, 0.08), ao_col(0.94, 0.0),
    )
    add_box(
        bm, uv_layer, col_layer,
        x0 - 0.02, x1 + 0.02, y_front - 0.02, y_back + 0.01, z0 + 0.21, z0 + 0.26,
        MAT_TIMBER, ao_col(0.82, 0.04), ao_col(0.98, 0.0),
    )
    # Sculpted rounded foliage cushion
    add_frustum(
        bm, uv_layer, col_layer,
        x0 + 0.03, x1 - 0.03, y_front + 0.02, y_back - 0.02, z0 + 0.24,
        x0 + 0.10, x1 - 0.10, y_front - 0.02, y_back - 0.05, z0 + 0.37,
        MAT_FOLIAGE, ao_col(0.78, 0.06), ao_col(0.98, 0.0),
    )
    # Sculpted faceted blossom clusters (ember & sunlit gold)
    span = x1 - x0
    count = max(3, int(span / 0.26))
    for i in range(count):
        fx = x0 + 0.15 + (span - 0.30) * (i / max(1, count - 1))
        fy = y_front + 0.09 + (0.04 if i % 2 == 0 else -0.02)
        fz = z0 + 0.36 + (0.025 if i % 2 == 0 else 0.0)
        mat = MAT_EMBER if i % 2 == 0 else MAT_SUN_GLASS
        add_sculpted_bloom(
            bm, uv_layer, col_layer,
            fx, fy, fz, 0.085, 0.075, 0.085,
            mat, ao_col(0.86, 0.02), ao_col(1.0, 0.0), segs=6,
        )


def add_gable_roof_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y_eave_front: float,
    y_eave_back: float,
    y_ridge: float,
    z_eave: float,
    z_ridge: float,
    thick: float,
    mat_roof: int,
    mat_trim: int,
) -> None:
    """Steep pitched alpine roof with ridge running along X (eaves along front -Y & back +Y)."""
    for y_eave, is_front in ((y_eave_front, True), (y_eave_back, False)):
        t_r0 = Vector((x0, y_ridge, z_ridge))
        t_r1 = Vector((x1, y_ridge, z_ridge))
        t_e0 = Vector((x0, y_eave, z_eave))
        t_e1 = Vector((x1, y_eave, z_eave))

        b_r0 = Vector((x0, y_ridge, z_ridge - thick))
        b_r1 = Vector((x1, y_ridge, z_ridge - thick))
        b_e0 = Vector((x0, y_eave, z_eave - thick))
        b_e1 = Vector((x1, y_eave, z_eave - thick))

        c_eave = ao_col(0.80, 0.08)
        c_ridge = ao_col(0.98, 0.0)
        c_under = ao_col(0.68, 0.10)

        if is_front:
            add_face(bm, uv_layer, col_layer, [t_e0, t_e1, t_r1, t_r0], mat_roof, [c_eave, c_eave, c_ridge, c_ridge], outward=Vector((0.0, 0.0, 1.0)))
            add_face(bm, uv_layer, col_layer, [b_r0, b_r1, b_e1, b_e0], mat_trim, [c_under, c_under, c_under, c_under], outward=Vector((0.0, 0.0, -1.0)))
            add_face(bm, uv_layer, col_layer, [b_e0, b_e1, t_e1, t_e0], mat_trim, [c_eave, c_eave, c_ridge, c_ridge], outward=Vector((0.0, -1.0, 0.0)))
            add_face(bm, uv_layer, col_layer, [b_r0, b_e0, t_e0, t_r0], mat_trim, [c_under, c_eave, c_eave, c_ridge], outward=Vector((-1.0, 0.0, 0.0)))
            add_face(bm, uv_layer, col_layer, [b_e1, b_r1, t_r1, t_e1], mat_trim, [c_eave, c_under, c_ridge, c_eave], outward=Vector((1.0, 0.0, 0.0)))
        else:
            add_face(bm, uv_layer, col_layer, [t_r0, t_r1, t_e1, t_e0], mat_roof, [c_ridge, c_ridge, c_eave, c_eave], outward=Vector((0.0, 0.0, 1.0)))
            add_face(bm, uv_layer, col_layer, [b_e0, b_e1, b_r1, b_r0], mat_trim, [c_under, c_under, c_under, c_under], outward=Vector((0.0, 0.0, -1.0)))
            add_face(bm, uv_layer, col_layer, [b_e1, b_e0, t_e0, t_e1], mat_trim, [c_eave, c_eave, c_ridge, c_ridge], outward=Vector((0.0, 1.0, 0.0)))
            add_face(bm, uv_layer, col_layer, [b_e0, b_r0, t_r0, t_e0], mat_trim, [c_eave, c_under, c_ridge, c_eave], outward=Vector((-1.0, 0.0, 0.0)))
            add_face(bm, uv_layer, col_layer, [b_r1, b_e1, t_e1, t_r1], mat_trim, [c_under, c_eave, c_eave, c_ridge], outward=Vector((1.0, 0.0, 0.0)))

    # Chamfered slate ridge cap along X (top at z_ridge + 0.10 = 8.20 m)
    add_frustum(
        bm, uv_layer, col_layer,
        x0 - 0.04, x1 + 0.04, y_ridge - 0.14, y_ridge + 0.14, z_ridge - 0.04,
        x0 - 0.02, x1 + 0.02, y_ridge - 0.07, y_ridge + 0.07, z_ridge + 0.10,
        mat_roof, ao_col(0.88, 0.04), ao_col(1.0, 0.0),
    )


def add_front_dormer(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    width: float,
    y_front: float,
    y_back: float,
    z_base: float,
    z_eave: float,
    z_peak: float,
) -> None:
    """Pitched front gable dormer facing -Y with crisp bargeboards, ridge cap & apex finial."""
    x0 = cx - width * 0.5
    x1 = cx + width * 0.5
    add_box(
        bm, uv_layer, col_layer,
        x0, x1, y_front, y_back, z_base, z_eave,
        MAT_PLASTER_CREAM, ao_col(0.82, 0.06), ao_col(0.98, 0.0),
        skip_bottom=True,
    )
    add_face(
        bm, uv_layer, col_layer,
        [Vector((x0, y_front, z_eave)), Vector((x1, y_front, z_eave)), Vector((cx, y_front, z_peak))],
        MAT_PLASTER_CREAM, [ao_col(0.88, 0.04), ao_col(0.88, 0.04), ao_col(0.98, 0.0)],
        outward=Vector((0.0, -1.0, 0.0)),
    )
    add_face(
        bm, uv_layer, col_layer,
        [Vector((x1, y_back, z_eave)), Vector((x0, y_back, z_eave)), Vector((cx, y_back, z_peak))],
        MAT_PLASTER_CREAM, [ao_col(0.80, 0.06), ao_col(0.80, 0.06), ao_col(0.90, 0.04)],
        outward=Vector((0.0, 1.0, 0.0)),
    )
    post_w = 0.13
    add_box(bm, uv_layer, col_layer, x0 - 0.02, x0 + post_w, y_front - 0.05, y_front + 0.08, z_base, z_eave + 0.02, MAT_TIMBER, ao_col(0.78, 0.06), ao_col(0.95, 0.0))
    add_box(bm, uv_layer, col_layer, x1 - post_w, x1 + 0.02, y_front - 0.05, y_front + 0.08, z_base, z_eave + 0.02, MAT_TIMBER, ao_col(0.78, 0.06), ao_col(0.95, 0.0))
    add_box(bm, uv_layer, col_layer, x0 - 0.04, x1 + 0.04, y_front - 0.06, y_front + 0.06, z_eave - 0.07, z_eave + 0.06, MAT_TIMBER, ao_col(0.82, 0.06), ao_col(0.96, 0.0))

    add_framed_window(
        bm, uv_layer, col_layer,
        wall_face="-Y", pos_along=cx, wall_coord=y_front,
        z0=z_base + 0.25, width=0.92, height=1.08,
        shutters=True, shutter_mat=MAT_SHOP_GREEN,
    )

    ey_f = y_front - 0.36
    ey_b = y_back + 0.25
    ex_l = x0 - 0.32
    ex_r = x1 + 0.32
    thick = 0.16
    dz_eave = z_eave - 0.18
    for x_eave, is_left in ((ex_l, True), (ex_r, False)):
        t_rf = Vector((cx, ey_f, z_peak + 0.14))
        t_rb = Vector((cx, ey_b, z_peak + 0.14))
        t_ef = Vector((x_eave, ey_f, dz_eave))
        t_eb = Vector((x_eave, ey_b, dz_eave))
        b_rf = Vector((cx, ey_f, z_peak + 0.14 - thick))
        b_rb = Vector((cx, ey_b, z_peak + 0.14 - thick))
        b_ef = Vector((x_eave, ey_f, dz_eave - thick))
        b_eb = Vector((x_eave, ey_b, dz_eave - thick))

        ce = ao_col(0.82, 0.08)
        cr = ao_col(0.98, 0.0)
        cu = ao_col(0.70, 0.10)
        if is_left:
            add_face(bm, uv_layer, col_layer, [t_eb, t_ef, t_rf, t_rb], MAT_SLATE, [ce, ce, cr, cr], outward=Vector((0.0, 0.0, 1.0)))
            add_face(bm, uv_layer, col_layer, [b_rb, b_rf, b_ef, b_eb], MAT_TIMBER, [cu, cu, cu, cu], outward=Vector((0.0, 0.0, -1.0)))
            add_face(bm, uv_layer, col_layer, [b_ef, b_rf, t_rf, t_ef], MAT_TIMBER, [ce, cu, cr, ce], outward=Vector((0.0, -1.0, 0.0)))
            add_face(bm, uv_layer, col_layer, [b_eb, b_ef, t_ef, t_eb], MAT_TIMBER, [ce, ce, cr, cr], outward=Vector((-1.0, 0.0, 0.0)))
            add_face(bm, uv_layer, col_layer, [b_rb, b_eb, t_eb, t_rb], MAT_TIMBER, [cu, ce, ce, cr], outward=Vector((0.0, 1.0, 0.0)))
        else:
            add_face(bm, uv_layer, col_layer, [t_ef, t_eb, t_rb, t_rf], MAT_SLATE, [ce, ce, cr, cr], outward=Vector((0.0, 0.0, 1.0)))
            add_face(bm, uv_layer, col_layer, [b_rf, b_rb, b_eb, b_ef], MAT_TIMBER, [cu, cu, cu, cu], outward=Vector((0.0, 0.0, -1.0)))
            add_face(bm, uv_layer, col_layer, [b_rf, b_ef, t_ef, t_rf], MAT_TIMBER, [cu, ce, ce, cr], outward=Vector((0.0, -1.0, 0.0)))
            add_face(bm, uv_layer, col_layer, [b_ef, b_eb, t_eb, t_ef], MAT_TIMBER, [ce, ce, cr, cr], outward=Vector((1.0, 0.0, 0.0)))
            add_face(bm, uv_layer, col_layer, [b_eb, b_rb, t_rb, t_eb], MAT_TIMBER, [ce, cu, cr, ce], outward=Vector((0.0, 1.0, 0.0)))

    # Chamfered dormer ridge cap + crisp front timber apex finial
    add_frustum(
        bm, uv_layer, col_layer,
        cx - 0.09, cx + 0.09, ey_f - 0.04, ey_b, z_peak + 0.08,
        cx - 0.05, cx + 0.05, ey_f - 0.02, ey_b, z_peak + 0.20,
        MAT_SLATE, ao_col(0.88, 0.04), ao_col(1.0, 0.0),
    )
    add_box(
        bm, uv_layer, col_layer,
        cx - 0.045, cx + 0.045, ey_f - 0.12, ey_f + 0.04, z_peak - 0.06, z_peak + 0.09,
        MAT_TIMBER, ao_col(0.84, 0.04), ao_col(0.98, 0.0),
    )


def add_hanging_bicycle_sign(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x_mount: float,
    y_wall: float,
    z_arm: float,
) -> None:
    """Polished forged-iron hanging bracket with chunky golden-brass & dark-iron 3D bicycle
    silhouette lying in the Y-Z plane so it reads unmistakably at 1280x800.
    """
    y_tip = y_wall - 1.12

    # Wall mounting backplate with chamfered iron bosses
    add_box(
        bm, uv_layer, col_layer,
        x_mount - 0.10, x_mount + 0.10, y_wall - 0.06, y_wall + 0.04, z_arm - 0.68, z_arm + 0.18,
        MAT_IRON, ao_col(0.84, 0.04), ao_col(0.96, 0.0),
    )
    # Horizontal wrought-iron top arm
    add_box(
        bm, uv_layer, col_layer,
        x_mount - 0.045, x_mount + 0.045, y_tip - 0.04, y_wall, z_arm - 0.045, z_arm + 0.05,
        MAT_IRON, ao_col(0.86, 0.04), ao_col(0.98, 0.0),
    )
    # Sculpted golden finial at bracket tip
    add_sculpted_bloom(
        bm, uv_layer, col_layer,
        x_mount, y_tip - 0.05, z_arm, 0.075, 0.075, 0.085,
        MAT_SUN_GLASS, ao_col(0.90, 0.02), ao_col(1.0, 0.0), segs=6,
    )
    # Diagonal wrought-iron support strut + secondary forged scroll strut
    add_oriented_beam(
        bm, uv_layer, col_layer,
        Vector((x_mount, y_wall - 0.04, z_arm - 0.60)),
        Vector((x_mount, y_wall - 0.72, z_arm - 0.02)),
        0.052, 0.052, MAT_IRON, ao_col(0.84, 0.04), ao_col(0.96, 0.0),
    )
    add_oriented_beam(
        bm, uv_layer, col_layer,
        Vector((x_mount, y_wall - 0.04, z_arm - 0.30)),
        Vector((x_mount, y_wall - 0.38, z_arm - 0.02)),
        0.036, 0.036, MAT_IRON, ao_col(0.84, 0.04), ao_col(0.96, 0.0),
    )
    add_oriented_beam(
        bm, uv_layer, col_layer,
        Vector((x_mount, y_wall - 0.04, z_arm + 0.14)),
        Vector((x_mount, y_wall - 0.44, z_arm + 0.02)),
        0.040, 0.040, MAT_IRON, ao_col(0.86, 0.04), ao_col(0.96, 0.0),
    )

    # Two forged hanging rods with collar rings
    y_h1 = y_wall - 0.38
    y_h2 = y_wall - 0.90
    z_bike_top = z_arm - 0.24
    for yh in (y_h1, y_h2):
        add_box(
            bm, uv_layer, col_layer,
            x_mount - 0.024, x_mount + 0.024, yh - 0.024, yh + 0.024, z_bike_top - 0.06, z_arm - 0.03,
            MAT_IRON, ao_col(0.84, 0.04), ao_col(0.96, 0.0),
        )
        add_cylinder_x(
            bm, uv_layer, col_layer,
            x_mount - 0.04, x_mount + 0.04, yh, z_arm - 0.09, 0.038,
            MAT_SUN_GLASS, ao_col(0.94, 0.0), segs=8,
        )

    # Top iron hanging rail directly above saddle & handlebars
    add_box(
        bm, uv_layer, col_layer,
        x_mount - 0.032, x_mount + 0.032, y_tip + 0.05, y_wall - 0.24, z_bike_top - 0.032, z_bike_top + 0.032,
        MAT_IRON, ao_col(0.86, 0.04), ao_col(0.98, 0.0),
    )

    # Stylized chunky bicycle silhouette in the Y-Z plane (front wheel toward street -Y)
    wheel_r = 0.21
    tire_r = 0.042
    z_axle = z_bike_top - 0.64
    y_rear = y_wall - 0.34
    y_front = y_wall - 0.94

    for yw in (y_rear, y_front):
        add_torus_ring_yz(
            bm, uv_layer, col_layer,
            x_mount, yw, z_axle, wheel_r, tire_r,
            MAT_IRON, ao_col(0.92, 0.02), major_segs=14, minor_segs=6,
        )
        add_cylinder_x(
            bm, uv_layer, col_layer,
            x_mount - 0.064, x_mount + 0.064, yw, z_axle, 0.056,
            MAT_SUN_GLASS, ao_col(0.96, 0.0), segs=8,
        )
        # 4 chunky golden spokes per wheel
        add_oriented_beam(
            bm, uv_layer, col_layer,
            Vector((x_mount, yw - wheel_r + 0.02, z_axle)),
            Vector((x_mount, yw + wheel_r - 0.02, z_axle)),
            0.026, 0.026, MAT_SUN_GLASS, ao_col(0.92, 0.0), ao_col(0.98, 0.0),
        )
        add_oriented_beam(
            bm, uv_layer, col_layer,
            Vector((x_mount, yw, z_axle - wheel_r + 0.02)),
            Vector((x_mount, yw, z_axle + wheel_r - 0.02)),
            0.026, 0.026, MAT_SUN_GLASS, ao_col(0.92, 0.0), ao_col(0.98, 0.0),
        )

    p_rear = Vector((x_mount, y_rear, z_axle))
    p_front = Vector((x_mount, y_front, z_axle))
    p_bb = Vector((x_mount, (y_rear + y_front) * 0.5 + 0.05, z_axle - 0.02))
    p_seat = Vector((x_mount, y_rear - 0.13, z_axle + 0.35))
    p_head_top = Vector((x_mount, y_front + 0.12, z_axle + 0.38))
    p_head_bot = Vector((x_mount, y_front + 0.09, z_axle + 0.25))
    p_stem = Vector((x_mount, y_front + 0.09, z_axle + 0.46))

    tube = 0.050
    for a, b in (
        (p_rear, p_bb),
        (p_rear, p_seat),
        (p_bb, p_seat),
        (p_seat, p_head_top),
        (p_bb, p_head_bot),
        (p_head_bot, p_head_top),
        (p_head_bot, p_front),
        (p_head_top, p_stem),
    ):
        add_oriented_beam(bm, uv_layer, col_layer, a, b, tube, tube, MAT_SUN_GLASS, ao_col(0.92, 0.02), ao_col(1.0, 0.0))

    # Saddle & seatpost
    add_oriented_beam(
        bm, uv_layer, col_layer,
        p_seat, Vector((x_mount, y_rear - 0.13, z_bike_top)),
        0.036, 0.036, MAT_IRON, ao_col(0.88, 0.02), ao_col(0.96, 0.0),
    )
    add_box(
        bm, uv_layer, col_layer,
        x_mount - 0.058, x_mount + 0.058, y_rear - 0.22, y_rear - 0.02, z_axle + 0.42, z_axle + 0.49,
        MAT_EMBER, ao_col(0.88, 0.02), ao_col(1.0, 0.0),
    )

    # Drop handlebars
    add_oriented_beam(
        bm, uv_layer, col_layer,
        p_stem, Vector((x_mount, y_front + 0.09, z_bike_top)),
        0.034, 0.034, MAT_IRON, ao_col(0.88, 0.02), ao_col(0.96, 0.0),
    )
    add_cylinder_x(
        bm, uv_layer, col_layer,
        x_mount - 0.12, x_mount + 0.12, y_front + 0.06, z_axle + 0.48, 0.030,
        MAT_IRON, ao_col(0.90, 0.02), segs=8,
    )
    add_oriented_beam(
        bm, uv_layer, col_layer,
        Vector((x_mount, y_front + 0.06, z_axle + 0.48)),
        Vector((x_mount, y_front - 0.04, z_axle + 0.40)),
        0.040, 0.040, MAT_EMBER, ao_col(0.90, 0.02), ao_col(1.0, 0.0),
    )
    add_oriented_beam(
        bm, uv_layer, col_layer,
        Vector((x_mount, y_front - 0.04, z_axle + 0.40)),
        Vector((x_mount, y_front + 0.05, z_axle + 0.33)),
        0.038, 0.038, MAT_EMBER, ao_col(0.90, 0.02), ao_col(1.0, 0.0),
    )
    add_cylinder_x(
        bm, uv_layer, col_layer,
        x_mount - 0.052, x_mount + 0.052, p_bb.y, p_bb.z, 0.070,
        MAT_IRON, ao_col(0.88, 0.02), segs=8,
    )


def add_wooden_bike_rack(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y_front: float,
    y_back: float,
) -> None:
    """Decorative wooden 3-slot bike rack on a grounded granite pad extending to FOOT_Z0."""
    add_frustum(
        bm, uv_layer, col_layer,
        x0 - 0.08, x1 + 0.08, y_front - 0.06, y_back + 0.06, FOOT_Z0,
        x0 - 0.04, x1 + 0.04, y_front - 0.02, y_back + 0.04, 0.06,
        MAT_GRANITE, ao_col(0.72, 0.08), ao_col(0.92, 0.04),
    )
    z_pad = 0.06
    add_box(bm, uv_layer, col_layer, x0, x1, y_front + 0.02, y_front + 0.12, z_pad, z_pad + 0.09, MAT_TIMBER, ao_col(0.78, 0.08), ao_col(0.92, 0.02))
    add_box(bm, uv_layer, col_layer, x0, x1, y_back - 0.12, y_back - 0.02, z_pad, z_pad + 0.09, MAT_TIMBER, ao_col(0.78, 0.08), ao_col(0.92, 0.02))
    z_top = z_pad + 0.64
    y_mid = (y_front + y_back) * 0.5
    for xe in (x0 + 0.05, x1 - 0.05):
        add_oriented_beam(
            bm, uv_layer, col_layer,
            Vector((xe, y_front + 0.07, z_pad + 0.04)),
            Vector((xe, y_mid, z_top)),
            0.075, 0.075, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.96, 0.0),
        )
        add_oriented_beam(
            bm, uv_layer, col_layer,
            Vector((xe, y_back - 0.07, z_pad + 0.04)),
            Vector((xe, y_mid, z_top)),
            0.075, 0.075, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.96, 0.0),
        )
    add_box(bm, uv_layer, col_layer, x0 - 0.04, x1 + 0.04, y_mid - 0.045, y_mid + 0.045, z_top - 0.05, z_top + 0.04, MAT_TIMBER, ao_col(0.84, 0.04), ao_col(0.98, 0.0))

    span = x1 - x0 - 0.24
    for i in range(3):
        sx = x0 + 0.18 + span * (i / 2.0)
        for dx in (-0.045, 0.045):
            add_oriented_beam(
                bm, uv_layer, col_layer,
                Vector((sx + dx, y_front + 0.08, z_pad + 0.08)),
                Vector((sx + dx, y_back - 0.08, z_top - 0.16)),
                0.036, 0.036, MAT_TIMBER, ao_col(0.82, 0.06), ao_col(0.94, 0.0),
            )


# ---------------------------------------------------------------------------
# Main model builder: pp_shop_bike
# ---------------------------------------------------------------------------


def build_shop_bike(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    wx0, wx1 = -3.15, 3.15
    wy0, wy1 = -2.55, 2.55

    z_plinth = 0.72
    z_ground_top = 3.40
    z_upper_top = 5.80
    z_eave = 5.59
    z_ridge = 8.25

    # 1) Buried battered granite plinth (Z = -2.00 .. +0.72 m, closed bottom cap)
    add_frustum(
        bm, uv_layer, col_layer,
        wx0 - 0.24, wx1 + 0.24, wy0 - 0.22, wy1 + 0.22, FOOT_Z0,
        wx0 - 0.04, wx1 + 0.04, wy0 - 0.04, wy1 + 0.04, z_plinth - 0.05,
        MAT_GRANITE, ao_col(0.66, 0.10), ao_col(0.90, 0.04),
        cap_bottom=True, cap_top=True,
    )
    # Chamfered granite water-table plinth cap (Z = 0.65..0.75 m)
    add_frustum(
        bm, uv_layer, col_layer,
        wx0 - 0.10, wx1 + 0.10, wy0 - 0.10, wy1 + 0.10, z_plinth - 0.07,
        wx0 - 0.05, wx1 + 0.05, wy0 - 0.05, wy1 + 0.05, z_plinth + 0.03,
        MAT_GRANITE, ao_col(0.84, 0.06), ao_col(0.98, 0.02),
    )

    # 2) Ground-floor dark alpine-green timber storefront core (Z = 0.72..3.40 m)
    add_box(
        bm, uv_layer, col_layer,
        wx0, wx1, wy0, wy1, z_plinth, z_ground_top,
        MAT_SHOP_GREEN, ao_col(0.78, 0.08), ao_col(0.95, 0.02),
        skip_bottom=True,
    )

    # Chunky warm oak corner pilasters + stallriser wainscoting base trim
    pil = 0.20
    for px in (wx0, wx1):
        for py in (wy0, wy1):
            add_box(
                bm, uv_layer, col_layer,
                px - pil * 0.55, px + pil * 0.55, py - pil * 0.55, py + pil * 0.55,
                z_plinth, z_ground_top + 0.04,
                MAT_TIMBER, ao_col(0.76, 0.08), ao_col(0.96, 0.0),
            )
    add_box(
        bm, uv_layer, col_layer,
        wx0 - 0.04, wx1 + 0.04, wy0 - 0.07, wy0 + 0.04, z_plinth, z_plinth + 0.38,
        MAT_TIMBER, ao_col(0.78, 0.08), ao_col(0.94, 0.02),
    )

    # 3) Wide 3-bay workshop display window on front (-Y) left-center
    win_x0, win_x1 = -2.68, -0.18
    win_z0, win_z1 = z_plinth + 0.38, 2.82
    add_box(
        bm, uv_layer, col_layer,
        win_x0 + 0.06, win_x1 - 0.06, wy0 - 0.05, wy0 + 0.03, win_z0 + 0.06, win_z1 - 0.06,
        MAT_SUN_GLASS, ao_col(0.88, 0.02), ao_col(1.0, 0.0),
    )
    add_box(bm, uv_layer, col_layer, win_x0 - 0.05, win_x0 + 0.09, wy0 - 0.14, wy0 + 0.04, win_z0, win_z1, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.95, 0.0))
    add_box(bm, uv_layer, col_layer, win_x1 - 0.09, win_x1 + 0.05, wy0 - 0.14, wy0 + 0.04, win_z0, win_z1, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.95, 0.0))
    add_box(bm, uv_layer, col_layer, win_x0 - 0.08, win_x1 + 0.08, wy0 - 0.18, wy0 + 0.04, win_z0 - 0.08, win_z0 + 0.08, MAT_TIMBER, ao_col(0.82, 0.06), ao_col(0.98, 0.0))
    add_box(bm, uv_layer, col_layer, win_x0 - 0.08, win_x1 + 0.08, wy0 - 0.15, wy0 + 0.04, win_z1 - 0.08, win_z1 + 0.06, MAT_TIMBER, ao_col(0.82, 0.06), ao_col(0.96, 0.0))
    for mx in (win_x0 + (win_x1 - win_x0) / 3.0, win_x0 + 2.0 * (win_x1 - win_x0) / 3.0):
        add_box(bm, uv_layer, col_layer, mx - 0.038, mx + 0.038, wy0 - 0.10, wy0 + 0.02, win_z0 + 0.06, win_z1 - 0.06, MAT_TIMBER, ao_col(0.84, 0.04), ao_col(0.96, 0.0))
    add_box(bm, uv_layer, col_layer, win_x0 + 0.06, win_x1 - 0.06, wy0 - 0.10, wy0 + 0.02, win_z1 - 0.56, win_z1 - 0.48, MAT_TIMBER, ao_col(0.84, 0.04), ao_col(0.96, 0.0))

    # 4) Double plank shop door on front (-Y) right-center + neat 3-step grounded granite stoop
    dx0, dx1 = 0.20, 1.66
    d_mid = (dx0 + dx1) * 0.5
    dz0, dz1 = z_plinth, 2.82
    # Step 1 (lowest riser 0.00..0.24 m, battered granite base down to FOOT_Z0 = -2.00 m)
    add_frustum(
        bm, uv_layer, col_layer,
        dx0 - 0.20, dx1 + 0.20, wy0 - 0.94, wy0 + 0.05, FOOT_Z0,
        dx0 - 0.16, dx1 + 0.16, wy0 - 0.86, wy0 + 0.05, 0.24,
        MAT_GRANITE, ao_col(0.68, 0.10), ao_col(0.90, 0.04),
    )
    # Step 2 (middle riser 0.24..0.48 m)
    add_box(
        bm, uv_layer, col_layer,
        dx0 - 0.13, dx1 + 0.13, wy0 - 0.60, wy0 + 0.05, 0.24, 0.48,
        MAT_GRANITE, ao_col(0.78, 0.06), ao_col(0.94, 0.02),
    )
    # Step 3 (top landing 0.48..0.74 m flush with door threshold)
    add_box(
        bm, uv_layer, col_layer,
        dx0 - 0.09, dx1 + 0.09, wy0 - 0.34, wy0 + 0.05, 0.48, z_plinth + 0.02,
        MAT_GRANITE, ao_col(0.84, 0.04), ao_col(0.98, 0.02),
    )
    add_box(bm, uv_layer, col_layer, dx0 + 0.06, d_mid - 0.015, wy0 - 0.06, wy0 + 0.04, dz0 + 0.02, dz1 - 0.06, MAT_TIMBER, ao_col(0.78, 0.06), ao_col(0.94, 0.0))
    add_box(bm, uv_layer, col_layer, d_mid + 0.015, dx1 - 0.06, wy0 - 0.06, wy0 + 0.04, dz0 + 0.02, dz1 - 0.06, MAT_TIMBER, ao_col(0.78, 0.06), ao_col(0.94, 0.0))
    add_box(bm, uv_layer, col_layer, d_mid - 0.025, d_mid + 0.025, wy0 - 0.09, wy0 + 0.02, dz0 + 0.02, dz1 - 0.06, MAT_SHOP_GREEN, ao_col(0.78, 0.06), ao_col(0.92, 0.02))
    add_box(bm, uv_layer, col_layer, dx0 - 0.06, dx0 + 0.08, wy0 - 0.14, wy0 + 0.04, dz0, dz1 + 0.06, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.95, 0.0))
    add_box(bm, uv_layer, col_layer, dx1 - 0.08, dx1 + 0.06, wy0 - 0.14, wy0 + 0.04, dz0, dz1 + 0.06, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.95, 0.0))
    add_box(bm, uv_layer, col_layer, dx0 - 0.10, dx1 + 0.10, wy0 - 0.16, wy0 + 0.04, dz1 - 0.06, dz1 + 0.08, MAT_TIMBER, ao_col(0.82, 0.06), ao_col(0.96, 0.0))
    for lx0, lx1 in ((dx0 + 0.16, d_mid - 0.11), (d_mid + 0.11, dx1 - 0.16)):
        add_box(bm, uv_layer, col_layer, lx0, lx1, wy0 - 0.085, wy0 - 0.02, dz1 - 0.88, dz1 - 0.22, MAT_SUN_GLASS, ao_col(0.88, 0.02), ao_col(1.0, 0.0))
    for hx in (d_mid - 0.10, d_mid + 0.10):
        add_box(bm, uv_layer, col_layer, hx - 0.022, hx + 0.022, wy0 - 0.12, wy0 - 0.05, dz0 + 0.92, dz0 + 1.14, MAT_IRON, ao_col(0.84, 0.04), ao_col(0.96, 0.0))

    # 5) Polished wooden fascia signboard with plaque trim, corner bosses & cornice corbels
    add_box(
        bm, uv_layer, col_layer,
        wx0 - 0.08, wx1 + 0.08, wy0 - 0.22, wy0 + 0.02, 2.88, 3.42,
        MAT_TIMBER, ao_col(0.76, 0.08), ao_col(0.94, 0.02),
    )
    # Recessed cream signboard plaque inset with crisp oak border trim strips
    add_box(
        bm, uv_layer, col_layer,
        wx0 + 0.18, wx1 - 0.18, wy0 - 0.25, wy0 - 0.18, 2.97, 3.33,
        MAT_PLASTER_CREAM, ao_col(0.88, 0.04), ao_col(1.0, 0.0),
    )
    # Decorative alpine-green & ember accent stripe band + brass corner bosses on fascia plaque
    add_box(
        bm, uv_layer, col_layer,
        wx0 + 0.26, wx1 - 0.26, wy0 - 0.268, wy0 - 0.24, 3.00, 3.05,
        MAT_SHOP_GREEN, ao_col(0.86, 0.04), ao_col(0.98, 0.0),
    )
    add_box(
        bm, uv_layer, col_layer,
        wx0 + 0.26, wx1 - 0.26, wy0 - 0.268, wy0 - 0.24, 3.25, 3.30,
        MAT_SHOP_GREEN, ao_col(0.86, 0.04), ao_col(0.98, 0.0),
    )
    for bx_boss in (wx0 + 0.06, wx1 - 0.06):
        add_box(
            bm, uv_layer, col_layer,
            bx_boss - 0.06, bx_boss + 0.06, wy0 - 0.27, wy0 - 0.18, 2.98, 3.32,
            MAT_TIMBER, ao_col(0.82, 0.04), ao_col(0.98, 0.0),
        )
    # Projecting oak cornice hood molding + 4 chamfered brackets
    add_frustum(
        bm, uv_layer, col_layer,
        wx0 - 0.12, wx1 + 0.12, wy0 - 0.30, wy0 + 0.04, 3.38,
        wx0 - 0.15, wx1 + 0.15, wy0 - 0.36, wy0 + 0.04, 3.52,
        MAT_TIMBER, ao_col(0.76, 0.08), ao_col(0.98, 0.0),
    )

    # 6) Projecting wrought-iron hanging sign bracket mounted squarely on front (-Y) facade
    add_hanging_bicycle_sign(
        bm, uv_layer, col_layer,
        x_mount=-2.15, y_wall=wy0, z_arm=4.68,
    )

    # 7) Decorative wooden bike rack tucked flush beside the front-right wall
    add_wooden_bike_rack(
        bm, uv_layer, col_layer,
        x0=1.98, x1=3.06, y_front=wy0 - 0.56, y_back=wy0 - 0.04,
    )

    # 8) Upper story in warm sunlit ochre plaster (Z = 3.25..5.65 m) with under-eave AO
    add_box(
        bm, uv_layer, col_layer,
        wx0, wx1, wy0, wy1, z_ground_top, z_upper_top,
        MAT_PLASTER_OCHRE, ao_col(0.96, 0.0), ao_col(0.78, 0.08),
        skip_bottom=True,
    )
    # Side gable triangles on -X and +X (sunlit cream plaster)
    add_face(
        bm, uv_layer, col_layer,
        [Vector((wx0, wy1, z_upper_top)), Vector((wx0, wy0, z_upper_top)), Vector((wx0, 0.0, z_ridge - 0.10))],
        MAT_PLASTER_CREAM, [ao_col(0.86, 0.04), ao_col(0.86, 0.04), ao_col(0.98, 0.0)],
        outward=Vector((-1.0, 0.0, 0.0)),
    )
    add_face(
        bm, uv_layer, col_layer,
        [Vector((wx1, wy0, z_upper_top)), Vector((wx1, wy1, z_upper_top)), Vector((wx1, 0.0, z_ridge - 0.10))],
        MAT_PLASTER_CREAM, [ao_col(0.86, 0.04), ao_col(0.86, 0.04), ao_col(0.98, 0.0)],
        outward=Vector((1.0, 0.0, 0.0)),
    )

    # Chunky upper timber corner posts & wall-plate beams (tucked cleanly under roof soffit)
    for px in (wx0, wx1):
        for py in (wy0, wy1):
            add_box(
                bm, uv_layer, col_layer,
                px - 0.12, px + 0.12, py - 0.12, py + 0.12,
                z_ground_top, z_upper_top - 0.04,
                MAT_TIMBER, ao_col(0.82, 0.06), ao_col(0.94, 0.02),
            )
    add_box(bm, uv_layer, col_layer, wx0 - 0.13, wx1 + 0.13, wy0 - 0.13, wy0 + 0.06, z_upper_top - 0.22, z_upper_top - 0.05, MAT_TIMBER, ao_col(0.74, 0.08), ao_col(0.90, 0.02))
    add_box(bm, uv_layer, col_layer, wx0 - 0.13, wx1 + 0.13, wy1 - 0.06, wy1 + 0.13, z_upper_top - 0.22, z_upper_top - 0.05, MAT_TIMBER, ao_col(0.74, 0.08), ao_col(0.90, 0.02))
    add_box(bm, uv_layer, col_layer, wx0 - 0.13, wx0 + 0.06, wy0 - 0.12, wy1 + 0.12, z_upper_top - 0.22, z_upper_top - 0.05, MAT_TIMBER, ao_col(0.74, 0.08), ao_col(0.90, 0.02))
    add_box(bm, uv_layer, col_layer, wx1 - 0.06, wx1 + 0.13, wy0 - 0.12, wy1 + 0.12, z_upper_top - 0.22, z_upper_top - 0.05, MAT_TIMBER, ao_col(0.74, 0.08), ao_col(0.90, 0.02))

    # Gable-end half-timbering on -X and +X:
    # Split tie beams cleanly on left/right of king post (ZERO coplanar Z-fighting!)
    # and keep Y within +-1.20 at Z = 6.55..6.70 so it clears the slate roof slope cleanly!
    for gx, dx in ((wx0, -0.055), (wx1, 0.055)):
        tx0 = gx + min(0.0, dx) - 0.035
        tx1 = gx + max(0.0, dx) + 0.035
        # Continuous central king post (slightly prouder by 0.006 m for crisp joint read)
        kx0 = tx0 - (0.006 if dx < 0 else 0.0)
        kx1 = tx1 + (0.006 if dx > 0 else 0.0)
        add_box(bm, uv_layer, col_layer, kx0, kx1, -0.08, 0.08, z_upper_top - 0.06, z_ridge - 0.24, MAT_TIMBER, ao_col(0.82, 0.06), ao_col(0.96, 0.0))
        # Split horizontal collar tie beams abutting king post (never overlapping!)
        z_tie0, z_tie1 = z_upper_top + 0.88, z_upper_top + 1.03
        add_box(bm, uv_layer, col_layer, tx0, tx1, -1.22, -0.08, z_tie0, z_tie1, MAT_TIMBER, ao_col(0.82, 0.06), ao_col(0.96, 0.0))
        add_box(bm, uv_layer, col_layer, tx0, tx1, 0.08, 1.22, z_tie0, z_tie1, MAT_TIMBER, ao_col(0.82, 0.06), ao_col(0.96, 0.0))
        # Subtle diagonal alpine timber struts from king post base up to collar tie
        gx_mid = gx + dx * 0.5
        for sgn in (-1.0, 1.0):
            add_oriented_beam(
                bm, uv_layer, col_layer,
                Vector((gx_mid, sgn * 0.08, z_upper_top + 0.06)),
                Vector((gx_mid, sgn * 0.88, z_tie0 + 0.04)),
                0.08, 0.09, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.94, 0.02),
            )

    # 9) Upper front balcony & sculpted flower boxes (tucked under deep front eaves)
    bx0, bx1 = -1.65, 2.25
    by_front = wy0 - 0.56
    bz_deck = 3.52
    bz_rail = 4.40
    add_box(bm, uv_layer, col_layer, bx0 - 0.06, bx1 + 0.06, by_front, wy0 + 0.04, bz_deck - 0.14, bz_deck, MAT_TIMBER, ao_col(0.72, 0.10), ao_col(0.94, 0.0))
    for i in range(4):
        jx = bx0 + 0.18 + (bx1 - bx0 - 0.36) * (i / 3.0)
        add_box(bm, uv_layer, col_layer, jx - 0.07, jx + 0.07, by_front + 0.06, wy0 + 0.04, bz_deck - 0.28, bz_deck - 0.12, MAT_TIMBER, ao_col(0.72, 0.10), ao_col(0.90, 0.02))
    for i in range(4):
        px = bx0 + (bx1 - bx0) * (i / 3.0)
        add_box(bm, uv_layer, col_layer, px - 0.06, px + 0.06, by_front + 0.02, by_front + 0.14, bz_deck, bz_rail + 0.04, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.96, 0.0))
    add_box(bm, uv_layer, col_layer, bx0 - 0.08, bx1 + 0.08, by_front - 0.02, by_front + 0.16, bz_rail, bz_rail + 0.09, MAT_TIMBER, ao_col(0.84, 0.04), ao_col(0.98, 0.0))
    add_box(bm, uv_layer, col_layer, bx0, bx1, by_front + 0.04, by_front + 0.12, bz_deck + 0.08, bz_deck + 0.16, MAT_TIMBER, ao_col(0.78, 0.06), ao_col(0.92, 0.02))
    for sx in (bx0, bx1):
        add_box(bm, uv_layer, col_layer, sx - 0.05, sx + 0.05, by_front + 0.04, wy0 + 0.02, bz_rail, bz_rail + 0.08, MAT_TIMBER, ao_col(0.82, 0.04), ao_col(0.96, 0.0))
        add_box(bm, uv_layer, col_layer, sx - 0.04, sx + 0.04, by_front + 0.08, wy0 + 0.02, bz_deck + 0.12, bz_rail, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.94, 0.0))
    n_bal = 9
    for i in range(n_bal):
        ux = bx0 + 0.24 + (bx1 - bx0 - 0.48) * (i / (n_bal - 1))
        add_box(bm, uv_layer, col_layer, ux - 0.055, ux + 0.055, by_front + 0.04, by_front + 0.11, bz_deck + 0.14, bz_rail, MAT_TIMBER, ao_col(0.80, 0.06), ao_col(0.95, 0.0))

    add_flower_box(bm, uv_layer, col_layer, bx0 + 0.25, bx0 + 1.45, by_front - 0.14, bz_rail - 0.12)
    add_flower_box(bm, uv_layer, col_layer, bx1 - 1.45, bx1 - 0.25, by_front - 0.14, bz_rail - 0.12)

    add_framed_window(bm, uv_layer, col_layer, "-Y", -0.75, wy0, 3.96, 1.04, 1.24, shutters=True, shutter_mat=MAT_SHOP_GREEN)
    add_framed_window(bm, uv_layer, col_layer, "-Y", 1.25, wy0, 3.96, 1.04, 1.24, shutters=True, shutter_mat=MAT_SHOP_GREEN)

    # 10) Side (-X, +X) and rear (+Y) windows
    add_framed_window(bm, uv_layer, col_layer, "-X", -0.85, wx0, 1.50, 1.00, 1.18, shutters=True, shutter_mat=MAT_TIMBER)
    add_framed_window(bm, uv_layer, col_layer, "-X", 0.95, wx0, 1.50, 1.00, 1.18, shutters=True, shutter_mat=MAT_TIMBER)
    add_framed_window(bm, uv_layer, col_layer, "-X", 0.0, wx0, 4.03, 1.08, 1.22, shutters=True, shutter_mat=MAT_SHOP_GREEN)

    add_framed_window(bm, uv_layer, col_layer, "+X", -0.85, wx1, 1.50, 1.00, 1.18, shutters=True, shutter_mat=MAT_TIMBER)
    add_framed_window(bm, uv_layer, col_layer, "+X", 0.95, wx1, 1.50, 1.00, 1.18, shutters=True, shutter_mat=MAT_TIMBER)
    add_framed_window(bm, uv_layer, col_layer, "+X", 0.0, wx1, 4.03, 1.08, 1.22, shutters=True, shutter_mat=MAT_SHOP_GREEN)

    add_framed_window(bm, uv_layer, col_layer, "+Y", -1.45, wy1, 1.50, 1.04, 1.20, shutters=True, shutter_mat=MAT_TIMBER)
    add_framed_window(bm, uv_layer, col_layer, "+Y", 1.45, wy1, 1.50, 1.04, 1.20, shutters=True, shutter_mat=MAT_TIMBER)
    add_framed_window(bm, uv_layer, col_layer, "+Y", -1.45, wy1, 4.03, 1.04, 1.22, shutters=True, shutter_mat=MAT_SHOP_GREEN)
    add_framed_window(bm, uv_layer, col_layer, "+Y", 1.45, wy1, 4.03, 1.04, 1.22, shutters=True, shutter_mat=MAT_SHOP_GREEN)

    # 11) Steep weathered slate roof with deep eaves (X = -3.60..+3.60, Y = -3.12..+3.02, ridge cap Z = 8.35)
    ex0, ex1 = -3.60, 3.60
    ey0, ey1 = -3.12, 3.02
    add_gable_roof_x(
        bm, uv_layer, col_layer,
        x0=ex0, x1=ex1,
        y_eave_front=ey0, y_eave_back=ey1, y_ridge=0.0,
        z_eave=z_eave, z_ridge=z_ridge,
        thick=0.24,
        mat_roof=MAT_SLATE, mat_trim=MAT_TIMBER,
    )
    # Exposed chunky alpine purlin tails protruding past left/right gable bargeboards (total width 7.40 m)
    for py_p, pz_p in ((-1.65, 6.41), (0.0, 7.81), (1.65, 6.41)):
        add_box(bm, uv_layer, col_layer, ex0 - 0.10, ex0 + 0.12, py_p - 0.08, py_p + 0.08, pz_p - 0.09, pz_p + 0.09, MAT_TIMBER, ao_col(0.78, 0.06), ao_col(0.95, 0.0))
        add_box(bm, uv_layer, col_layer, ex1 - 0.12, ex1 + 0.10, py_p - 0.08, py_p + 0.08, pz_p - 0.09, pz_p + 0.09, MAT_TIMBER, ao_col(0.78, 0.06), ao_col(0.95, 0.0))

    # 12) Pitched front gable dormer centered over the storefront/balcony
    add_front_dormer(
        bm, uv_layer, col_layer,
        cx=0.20, width=2.10,
        y_front=-2.45, y_back=-0.35,
        z_base=5.70, z_eave=7.03, z_peak=7.87,
    )

    # 13) Stout corbelled granite chimney with chamfered crown & flue cap on rear-right slope
    ch_x, ch_y = 2.05, 1.30
    add_box(bm, uv_layer, col_layer, ch_x - 0.42, ch_x + 0.42, ch_y - 0.42, ch_y + 0.42, 6.15, 7.97, MAT_GRANITE, ao_col(0.80, 0.06), ao_col(0.96, 0.02))
    add_frustum(
        bm, uv_layer, col_layer,
        ch_x - 0.43, ch_x + 0.43, ch_y - 0.43, ch_y + 0.43, 7.95,
        ch_x - 0.52, ch_x + 0.52, ch_y - 0.52, ch_y + 0.52, 8.13,
        MAT_GRANITE, ao_col(0.84, 0.04), ao_col(0.98, 0.0),
    )
    add_frustum(
        bm, uv_layer, col_layer,
        ch_x - 0.52, ch_x + 0.52, ch_y - 0.52, ch_y + 0.52, 8.13,
        ch_x - 0.46, ch_x + 0.46, ch_y - 0.46, ch_y + 0.46, 8.23,
        MAT_GRANITE, ao_col(0.90, 0.02), ao_col(1.0, 0.0),
    )
    # Dark iron chimney cap
    add_box(bm, uv_layer, col_layer, ch_x - 0.24, ch_x + 0.24, ch_y - 0.24, ch_y + 0.24, 8.23, 8.31, MAT_IRON, ao_col(0.86, 0.04), ao_col(0.98, 0.0))

    # Finalize mesh with outward-verified winding + selective 46-deg EDGE_SPLIT for crisp creases.
    # Do NOT call bmesh.ops.recalc_face_normals across overlapping/unwelded multi-box shells:
    # each face is explicitly wound outward via `outward` in `add_face`.
    bm.normal_update()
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
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# Materials, glTF export & verification
# ---------------------------------------------------------------------------


def make_materials(textures: dict[str, str]) -> list[bpy.types.Material]:
    mats = []
    for name, tex_name, factor_rgba in MATERIALS_SPEC:
        mat = bpy.data.materials.new(name=name)
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()
        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

        vc = nodes.new(type="ShaderNodeVertexColor")
        vc.layer_name = "Col"

        if tex_name is not None:
            tex = nodes.new(type="ShaderNodeTexImage")
            tex.image = bpy.data.images.load(textures[tex_name], check_existing=True)
            tex.image.reload()
            if factor_rgba != (1.0, 1.0, 1.0, 1.0):
                tint_rgb = nodes.new(type="ShaderNodeRGB")
                tint_rgb.outputs[0].default_value = factor_rgba
                mix_tint = nodes.new(type="ShaderNodeMix")
                mix_tint.data_type = "RGBA"
                mix_tint.blend_type = "MULTIPLY"
                mix_tint.inputs["Factor"].default_value = 1.0
                links.new(tex.outputs["Color"], mix_tint.inputs["A"])
                links.new(tint_rgb.outputs[0], mix_tint.inputs["B"])
                base_out = mix_tint.outputs["Result"]
            else:
                base_out = tex.outputs["Color"]
        else:
            rgb = nodes.new(type="ShaderNodeRGB")
            rgb.outputs[0].default_value = factor_rgba
            base_out = rgb.outputs[0]

        mix_ao = nodes.new(type="ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        links.new(base_out, mix_ao.inputs["A"])
        links.new(vc.outputs["Color"], mix_ao.inputs["B"])
        links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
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
        raise RuntimeError(f"export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Fix image URIs to ../textures/shop_bike_*.png and delete any stray copies in models/
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "green" in raw:
            name = "shop_bike_green.png"
        elif "plaster" in raw:
            name = "shop_bike_plaster.png"
        elif "wood" in raw:
            name = "shop_bike_wood.png"
        elif "roof" in raw:
            name = "shop_bike_roof.png"
        else:
            name = "shop_bike_stone.png"
        img["uri"] = f"../textures/{name}"
        img["name"] = name
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    mat_factors = {name: list(fac) for name, _, fac in MATERIALS_SPEC}
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in mat_factors:
            pbr["baseColorFactor"] = [round(c, 5) for c in mat_factors[mname]]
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
    return []


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    bin_path = os.path.join(os.path.dirname(path), doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        blob = f.read()

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    tris = 0
    min_col = math.inf
    has_uv = True

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            if "TEXCOORD_0" not in attrs:
                has_uv = False
            if "COLOR_1" in attrs:
                raise RuntimeError("Unexpected COLOR_1 attribute exported")
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
            if "indices" in prim:
                tris += doc["accessors"][prim["indices"]]["count"] // 3
            else:
                tris += len(pos) // 3
            if "COLOR_0" in attrs:
                cols = _read_accessor(doc, blob, attrs["COLOR_0"])
                for c in cols:
                    min_col = min(min_col, c[0], c[1], c[2])

    img_uris = sorted({img["uri"] for img in doc.get("images", [])})
    assert has_uv, "Missing TEXCOORD_0 on primitive"
    assert min_col < math.inf, "Missing COLOR_0 attribute on exported glTF"
    assert min_col >= 0.27, f"Linear COLOR_0 floor violated: {min_col:.4f} < 0.27"
    for uri in img_uris:
        assert uri.startswith("../textures/shop_bike_"), f"Unexpected texture URI: {uri}"

    return {
        "gltf_path": path,
        "aabb_min": [round(v, 3) for v in mn],
        "aabb_max": [round(v, 3) for v in mx],
        "size_xyz": [round(mx[i] - mn[i], 3) for i in range(3)],
        "triangles": tris,
        "min_color_0_linear": round(min_col, 4),
        "textures": img_uris,
        "facing_blender": "-Y",
        "facing_gltf": "+Z",
        "buried_depth_m": round(mn[1], 3),
    }


# ---------------------------------------------------------------------------
# 3-Panel Final Preview Sheet: Front 3/4 + Rear/Side 3/4 + 35-deg Slope Test
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba_val: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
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
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_final_preview(src_obj: bpy.types.Object) -> str:
    """3-panel Cycles studio preview:
    1) Left:   Front 3/4 Hero (with translucent Z = 0 datum plane showing -2.00 m plinth)
    2) Center: Rear/Side 3/4 (clean slate roof, chimney, gable framing, rear windows)
    3) Right:  12-deg town street slope-grounding test (opaque grassy slope showing zero floating)
    """
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    placements = [
        (-11.6, -34.0, "hero_front34"),
        (0.0, 142.0, "hero_rear34"),
        (11.6, -22.0, "slope_test12"),
    ]
    dups = []
    for x_pos, yaw_deg, name in placements:
        dup = src_obj.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        dups.append(dup)

    # Translucent Z = 0 meadow datum plane under panels 1 & 2
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-5.8, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (22.0, 11.5, 1.0)
    gplane.data.materials.append(_make_simple_mat("MeadowDatum", (0.28, 0.42, 0.22, 1.0), alpha=0.42))

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-5.8, -5.70, 0.0))
    dline = bpy.context.active_object
    dline.scale = (22.0, 0.06, 0.06)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.94, 0.97, 1.0, 1.0), alpha=0.95))

    # Panel 3: Realistic 12-deg town street slope passing through Z = 0 at building center
    # Uphill corner (+0.67 m) sits cleanly below the +0.72 m granite plinth cap;
    # downhill corner (-0.67 m) stays deeply grounded above the -2.00 m plinth bottom.
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(11.6, 0.0, 0.0))
    slope_plane = bpy.context.active_object
    slope_plane.scale = (9.6, 10.5, 1.0)
    slope_plane.rotation_euler = (0.0, math.radians(12.0), 0.0)
    slope_plane.data.materials.append(_make_simple_mat("SlopeMeadow", (0.30, 0.46, 0.24, 1.0), alpha=0.88))

    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in dups:
        for vert in dup.data.vertices:
            w = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 800
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.48, 0.62, 0.74, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.7
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-30))

    bpy.ops.object.light_add(type="AREA", location=(12.0, -24.0, 10.0))
    fill = bpy.context.active_object
    fill.data.energy = 900.0
    fill.data.size = 22.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.14
    height = span.z * 1.32
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 160.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 36.0), span.z * 0.62)), centre + Vector((0.0, 0.0, 0.15)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 36
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    return out_path


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def main() -> int:
    clear_scene()
    textures = generate_textures()
    mats = make_materials(textures)
    obj = build_shop_bike(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)
    stats["preview_path"] = preview_path
    print("PP_SHOP_BIKE_PASS2_STATS:", json.dumps(stats, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
