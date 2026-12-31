# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (Final) for `pp_beach_hut_a` — Tidewater strand hut A.

Final pass finishes trim, bevels, COLOR_0, owned textures, and slope seating
on the draft blockout. Every window carries a left and a right shutter.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front door faces Blender `+Y` (exports to glTF `-Z`).
- Target height 4.35 m to the ridge; footprint 4.80 m including porch.
- Buried timber piles / masonry pads and door sub-stairs continue to
  Z = -1.40 m with closed bottoms (`origin_at_base: false`, `lift_m: 0.0`).
  Sub-stairs use 0.20 m risers and 0.31 m treads.
- Authors finished `wood_coast_weathered.png`, `plaster_coast_hut.png`, and
  `roof_coast_hut_felt.png`. Reuses `glass_coast_lantern.png` and
  `mat_forged_iron.png` read-only.
- Smooth shading by default, selective 46 deg EDGE_SPLIT, linear COLOR_0
  >= 0.27, outward-wound closed shells.

Parts: buried piles / pads; deck; wall box; pitched roof with real slab
thickness, bargeboards, and ridge cap; door + sub-stairs; window with paired
shutters; timber porch posts.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_beach_hut_a.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_beach_hut_a"
TEX_SIZE = 512

FOOT_Z0 = -1.40
RIDGE_Z = 4.35
CAP_Z = 4.35
TARGET_FOOTPRINT_M = 4.80

# Cabin wall box. Porch and deep eaves fill the 4.80 m plan.
WALL = 0.16
X0, X1 = -1.46, 1.46
Y0, Y1 = -1.38, 1.14
XI0, XI1 = X0 + WALL, X1 - WALL
YI0, YI1 = Y0 + WALL, Y1 - WALL

DECK_Z0 = 0.54
DECK_Z1 = 0.68
DECK_X0, DECK_X1 = -1.68, 1.68
DECK_Y0 = -1.58
PORCH_Y1 = 2.32

WALL_Z0 = DECK_Z1
WALL_Z1 = 2.78
EAVE_Z = 2.58
ROOF_THICK = 0.20
ROOF_X = 2.40
ROOF_Y0 = -2.22
ROOF_Y1 = 2.66
ROOF_RIDGE_Z = 4.22

DOOR_W = 0.92
DOOR_X0 = -0.46
DOOR_X1 = 0.46
DOOR_Z0 = WALL_Z0
DOOR_Z1 = WALL_Z0 + 1.90
JAMB = 0.09

WIN_Y0, WIN_Y1 = -0.46, 0.46
WIN_Z0, WIN_Z1 = 1.32, 2.22
SHUTTER_W = 0.40
SHUTTER_GAP = 0.035
SHUTTER_T = 0.07

RISER = 0.20
TREAD = 0.31
N_SUB = 7
STAIR_W = 1.10
N_STOOP = 4
STOOP_RISER = (DECK_Z1 - 0.00) / N_STOOP
STOOP_TREAD = 0.30

MAT_PLASTER = 0
MAT_WOOD = 1
MAT_ROOF = 2
MAT_GLASS = 3
MAT_IRON = 4
MAT_DOOR = 5
MAT_SHUTTER = 6
MAT_PAD = 7

MAT_PBR = {
    "Coast_HutPlaster": (0.88, 0.0),
    "Coast_WeatheredWood": (0.78, 0.0),
    "Coast_HutFelt": (0.84, 0.0),
    "Coast_LanternGlass": (0.26, 0.0),
    "Coast_ForgedIron": (0.50, 0.72),
    "Coast_HutDoor": (0.62, 0.0),
    "Coast_HutShutter": (0.64, 0.0),
    "Coast_HutPad": (0.82, 0.0),
}

MATERIAL_DEFS: list[tuple[str, str, int | None]] = [
    ("Coast_HutPlaster", "plaster", None),
    ("Coast_WeatheredWood", "wood", None),
    ("Coast_HutFelt", "roof", None),
    ("Coast_LanternGlass", "glass", None),
    ("Coast_ForgedIron", "iron", None),
    ("Coast_HutDoor", "wood", 0xE07058),
    ("Coast_HutShutter", "wood", 0x6BB8B4),
    ("Coast_HutPad", "wood", 0xC4B49A),
]


# ---------------------------------------------------------------------------
# Colour helpers
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    """Smooth sRGB AO kept >= 0.62 (linear well above 0.27)."""
    v = max(0.62, min(1.0, v))
    return (
        clamp01(v - cool * 0.030 + warm * 0.022),
        clamp01(v - cool * 0.010 + warm * 0.008),
        clamp01(v + cool * 0.028 - warm * 0.018),
        1.0,
    )


def height_ao(z: float, z0: float, z1: float, dark: float = 0.70, lit: float = 0.98) -> float:
    t = 0.0 if z1 <= z0 else clamp01((z - z0) / (z1 - z0))
    return dark + (lit - dark) * t


# ---------------------------------------------------------------------------
# Textures
# ---------------------------------------------------------------------------


def _vnoise_grid(u: np.ndarray, v: np.ndarray, px: int, py: int, seed: float) -> np.ndarray:
    x = u * px
    y = v * py
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0 = ix % px
    x1 = (ix + 1) % px
    y0 = iy % py
    y1 = (iy + 1) % py

    def h2(gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
        val = np.sin(gx * 127.1 + gy * 311.7 + seed * 74.7) * 43758.5453123
        return val - np.floor(val)

    a = h2(x0, y0)
    b = h2(x1, y0)
    c = h2(x0, y1)
    d = h2(x1, y1)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm_grid(u: np.ndarray, v: np.ndarray, fx: int, fy: int, octaves: int, seed: float) -> np.ndarray:
    val = np.zeros_like(u)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _vnoise_grid(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / max(norm, 1e-8)


def _luma(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]


def _save_png(filename: str, rgb: np.ndarray) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    rgb = np.clip(rgb, 0.0, 1.0)
    lum = _luma(rgb)
    max_allowed = 0.90 if "plaster" in filename else 0.88
    min_l = float(lum.min())
    max_l = float(lum.max())
    if min_l < 0.18 or max_l > max_allowed:
        scale_lo = 0.18 / max(min_l, 1e-6) if min_l < 0.18 else 1.0
        scale_hi = max_allowed / max(max_l, 1e-6) if max_l > max_allowed else 1.0
        rgb = np.clip(rgb * min(scale_lo, 1.0) * min(scale_hi, 1.0), 0.0, 1.0)
        lum = _luma(rgb)
        min_l = float(lum.min())
        max_l = float(lum.max())
        if min_l < 0.18:
            lift = 0.18 - min_l
            rgb = np.clip(rgb + lift, 0.0, 1.0)
            lum = _luma(rgb)
            min_l = float(lum.min())
            max_l = float(lum.max())
    assert 0.18 <= min_l + 1e-4 and max_l <= max_allowed + 1e-4, (
        f"{filename} sRGB luma [{min_l:.3f}, {max_l:.3f}] outside [0.18, {max_allowed}]"
    )

    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb.astype(np.float32)
    img = bpy.data.images.new(filename, w, h, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={min_l:.3f} avg={float(lum.mean()):.3f} max={max_l:.3f})")
    return path


def _write_owned(filename: str, rgb: np.ndarray) -> str:
    """Final pass always replaces the draft PNG, atomically."""
    path = os.path.join(TEX_DIR, filename)
    tmp_name = filename + ".tmp.png"
    tmp = os.path.join(TEX_DIR, tmp_name)
    _save_png(tmp_name, rgb)
    os.replace(tmp, path)
    leftover = os.path.join(TEX_DIR, filename + ".tmp.png")
    if os.path.isfile(leftover):
        os.remove(leftover)
    return path


def generate_owned_textures() -> dict[str, str]:
    """Finished hut wood, plaster, and felt. This id authors these three PNGs."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)

    # wood_coast_weathered.png — salt-silvered coastal boards, readable grain.
    n_boards = 5.0
    board_u = (u * n_boards) % 1.0
    grain = _fbm_grid(u * 0.18, v, 2, 22, 4, 2.4)
    fibre = _fbm_grid(board_u, v * 0.35, 3, 16, 4, 8.1)
    knot_n = _fbm_grid(u, v, 4, 6, 3, 19.6)
    salt = _fbm_grid(u, v, 2, 3, 3, 4.8)
    silver = np.array(hex_srgb(0xD4CBBA))
    warm = np.array(hex_srgb(0xA67C52))
    groove = np.array(hex_srgb(0x7E6E5A))
    heart = np.array(hex_srgb(0x8E6A48))
    seam = np.clip((0.07 - np.minimum(board_u, 1.0 - board_u)) / 0.07, 0.0, 1.0)
    mix = 0.22 + 0.38 * grain + 0.28 * fibre + 0.12 * salt
    wood = silver * (1.0 - mix)[:, :, None] + warm * mix[:, :, None]
    wood = wood * (0.92 + 0.14 * fibre)[:, :, None]
    knot = np.clip((knot_n - 0.70) / 0.16, 0.0, 1.0)
    wood = wood * (1.0 - 0.28 * knot)[:, :, None] + heart * (0.28 * knot)[:, :, None]
    wood = wood * (1.0 - 0.30 * seam)[:, :, None] + groove * (0.30 * seam)[:, :, None]
    p_wood = _write_owned("wood_coast_weathered.png", wood)

    # plaster_coast_hut.png — painted harbour cream, distinct from lime shaft.
    trowel = _fbm_grid(u, v, 4, 4, 4, 5.5)
    wash = _fbm_grid(u, v, 2, 3, 3, 12.2)
    fleck = _fbm_grid(u, v, 9, 9, 2, 21.0)
    hair = _fbm_grid(u * 1.4, v * 0.6, 7, 5, 2, 27.4)
    cream = np.array(hex_srgb(0xE6D3B0))
    cool = np.array(hex_srgb(0xCDBFA8))
    warm_p = np.array(hex_srgb(0xF2E4C8))
    mix_p = 0.32 + 0.68 * trowel
    plaster = cool * (1.0 - mix_p)[:, :, None] + warm_p * mix_p[:, :, None]
    plaster = plaster * (0.93 + 0.12 * wash)[:, :, None]
    plaster = plaster * (0.96 + 0.07 * fleck)[:, :, None]
    plaster = plaster * (0.97 + 0.05 * hair)[:, :, None]
    plaster = plaster * (cream / np.maximum(plaster.mean(axis=(0, 1)), 1e-6))
    p_plaster = _write_owned("plaster_coast_hut.png", plaster)

    # roof_coast_hut_felt.png — charcoal coastal felt with readable lap seams.
    grit = _fbm_grid(u, v, 6, 6, 4, 3.3)
    blot = _fbm_grid(u, v, 3, 3, 3, 14.8)
    fibre_r = _fbm_grid(u * 0.4, v, 4, 12, 3, 9.2)
    felt_dk = np.array(hex_srgb(0x45423E))
    felt_md = np.array(hex_srgb(0x6C665E))
    felt_lt = np.array(hex_srgb(0x8A8278))
    lap = (v * 5.0) % 1.0
    seam_r = np.clip(1.0 - np.minimum(lap, 1.0 - lap) / 0.09, 0.0, 1.0)
    mix_r = 0.32 + 0.30 * grit + 0.22 * blot + 0.16 * fibre_r
    roof = felt_dk * (1.0 - mix_r)[:, :, None] + felt_md * mix_r[:, :, None]
    roof = roof * (0.92 + 0.14 * blot)[:, :, None]
    roof = roof * (1.0 - 0.26 * seam_r)[:, :, None] + felt_lt * (0.14 * (1.0 - seam_r))[:, :, None]
    # Mineral flecks, still broad enough for 800p.
    fleck_r = np.clip((_fbm_grid(u, v, 9, 9, 2, 31.1) - 0.62) / 0.22, 0.0, 1.0)
    roof = roof * (1.0 - 0.08 * fleck_r)[:, :, None] + felt_lt * (0.08 * fleck_r)[:, :, None]
    p_roof = _write_owned("roof_coast_hut_felt.png", roof)

    stray = os.path.join(TEX_DIR, "roof_coast_hut_felt.png.tmp.png")
    if os.path.isfile(stray):
        os.remove(stray)

    return {"wood": p_wood, "plaster": p_plaster, "roof": p_roof}


def _first_existing(*names: str) -> str:
    for name in names:
        path = os.path.join(TEX_DIR, name)
        if os.path.isfile(path):
            return path
    raise FileNotFoundError(f"none of {names} exist under {TEX_DIR}")


def resolve_textures(owned: dict[str, str]) -> dict[str, str]:
    glass = _first_existing("glass_coast_lantern.png")
    iron = _first_existing("mat_forged_iron.png")
    print(f"glass texture: {os.path.basename(glass)}")
    print(f"iron texture:  {os.path.basename(iron)}")
    return {
        "plaster": owned["plaster"],
        "wood": owned["wood"],
        "roof": owned["roof"],
        "glass": glass,
        "iron": iron,
    }


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    for name, tex_key, tint_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()
        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
        vc = nodes.new(type="ShaderNodeVertexColor")
        vc.layer_name = "COLOR_0"

        tex = nodes.new(type="ShaderNodeTexImage")
        tex.image = bpy.data.images.load(tex_paths[tex_key], check_existing=True)
        tex.image.reload()
        src = tex.outputs["Color"]
        if tint_hex is not None:
            tint = nodes.new(type="ShaderNodeRGB")
            tint.outputs[0].default_value = hex_lin_rgba(tint_hex)
            mul = nodes.new(type="ShaderNodeMix")
            mul.data_type = "RGBA"
            mul.blend_type = "MULTIPLY"
            mul.inputs["Factor"].default_value = 1.0
            links.new(src, mul.inputs["A"])
            links.new(tint.outputs[0], mul.inputs["B"])
            src = mul.outputs["Result"]

        mix_ao = nodes.new(type="ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        links.new(src, mix_ao.inputs["A"])
        links.new(vc.outputs["Color"], mix_ao.inputs["B"])
        links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])

        rough, metal = MAT_PBR[name]
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def _face_normal(pts: list[Vector]) -> Vector:
    n = Vector((0.0, 0.0, 0.0))
    count = len(pts)
    for i in range(count):
        a = pts[i]
        b = pts[(i + 1) % count]
        n.x += (a.y - b.y) * (a.z + b.z)
        n.y += (a.z - b.z) * (a.x + b.x)
        n.z += (a.x - b.x) * (a.y + b.y)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _auto_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx in (MAT_WOOD, MAT_DOOR, MAT_SHUTTER, MAT_PAD):
        su, sv = 0.55, 0.55
    elif mat_idx == MAT_IRON:
        su, sv = 0.70, 0.70
    elif mat_idx == MAT_GLASS:
        su, sv = 0.35, 0.35
    elif mat_idx == MAT_ROOF:
        su, sv = 0.42, 0.42
    else:
        su, sv = 0.32, 0.28
    if az >= ax and az >= ay:
        return (p.x * su, p.y * sv)
    if mat_idx == MAT_ROOF:
        slope_s = math.hypot(p.x, max(0.0, p.z - EAVE_Z))
        return (p.y * 0.38, slope_s * 0.55)
    if ax >= ay:
        if mat_idx in (MAT_WOOD, MAT_DOOR, MAT_SHUTTER) and abs(n.x) > 0.7:
            return (p.z * 0.45, p.y * 0.55)
        return (p.y * su, p.z * sv)
    if mat_idx in (MAT_WOOD, MAT_DOOR, MAT_SHUTTER) and abs(n.y) > 0.7:
        return (p.x * 0.55, p.z * 0.45)
    return (p.x * su, p.z * sv)


def add_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    mat_idx: int,
    cols,
    expected_out: Vector | None = None,
    explicit_uvs: list[tuple[float, float]] | None = None,
) -> None:
    pts = [Vector(p) for p in pts]
    col_list = [cols] * len(pts) if isinstance(cols, tuple) else list(cols)
    uv_list = list(explicit_uvs) if explicit_uvs is not None else None
    n = _face_normal(pts)
    if expected_out is not None and n.dot(expected_out) < 0.0:
        pts = list(reversed(pts))
        col_list = list(reversed(col_list))
        if uv_list is not None:
            uv_list = list(reversed(uv_list))
        n = -n
    verts = [bm.verts.new(p) for p in pts]
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return
    face.normal_update()
    if expected_out is not None and face.normal.dot(expected_out) < 0.0:
        face.normal_flip()
        face.normal_update()
        n = face.normal.copy()
    face.material_index = mat_idx
    face.smooth = True
    for i, (loop, p, c) in enumerate(zip(face.loops, pts, col_list)):
        loop[uv_layer].uv = uv_list[i] if uv_list is not None else _auto_uv(p, n, mat_idx)
        loop[col_layer] = c


def add_box(
    bm,
    uv,
    col,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    c_bot=None,
    c_top=None,
    skip_faces: tuple[str, ...] = (),
) -> None:
    if x1 - x0 <= 1e-6 or y1 - y0 <= 1e-6 or z1 - z0 <= 1e-6:
        return
    if c_bot is None:
        c_bot = ao_col(0.78, 0.04)
    if c_top is None:
        c_top = ao_col(0.96)
    p000 = Vector((x0, y0, z0))
    p100 = Vector((x1, y0, z0))
    p110 = Vector((x1, y1, z0))
    p010 = Vector((x0, y1, z0))
    p001 = Vector((x0, y0, z1))
    p101 = Vector((x1, y0, z1))
    p111 = Vector((x1, y1, z1))
    p011 = Vector((x0, y1, z1))
    quads = [
        ("-y", [p000, p100, p101, p001], Vector((0, -1, 0))),
        ("+y", [p110, p010, p011, p111], Vector((0, 1, 0))),
        ("-x", [p010, p000, p001, p011], Vector((-1, 0, 0))),
        ("+x", [p100, p110, p111, p101], Vector((1, 0, 0))),
        ("+z", [p001, p101, p111, p011], Vector((0, 0, 1))),
        ("-z", [p010, p110, p100, p000], Vector((0, 0, -1))),
    ]
    for tag, pts, exp in quads:
        if tag in skip_faces:
            continue
        cols = [c_top] * 4 if exp.z > 0.5 else ([c_bot] * 4 if exp.z < -0.5 else [c_bot, c_bot, c_top, c_top])
        add_face(bm, uv, col, pts, mat_idx, cols, exp)


def add_oriented_beam(
    bm,
    uv,
    col,
    a: Vector,
    b: Vector,
    half_w: float,
    half_h: float,
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    axis = b - a
    if axis.length < 1e-6:
        return
    fwd = axis.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = fwd.cross(ref).normalized()
    up = right.cross(fwd).normalized()

    def ring(p: Vector) -> list[Vector]:
        return [
            p - right * half_w - up * half_h,
            p + right * half_w - up * half_h,
            p + right * half_w + up * half_h,
            p - right * half_w + up * half_h,
        ]

    r0 = ring(a)
    r1 = ring(b)
    center = (a + b) * 0.5
    sides = [
        ([r0[0], r0[1], r1[1], r1[0]], -up),
        ([r0[1], r0[2], r1[2], r1[1]], right),
        ([r0[2], r0[3], r1[3], r1[2]], up),
        ([r0[3], r0[0], r1[0], r1[3]], -right),
    ]
    for pts, exp in sides:
        add_face(bm, uv, col, pts, mat_idx, [c_bot, c_bot, c_top, c_top], exp)
    add_face(bm, uv, col, [r0[3], r0[2], r0[1], r0[0]], mat_idx, [c_bot] * 4, a - center)
    add_face(bm, uv, col, [r1[0], r1[1], r1[2], r1[3]], mat_idx, [c_top] * 4, b - center)


def add_chamfer_post(
    bm,
    uv,
    col,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    half0: float,
    half1: float,
    chamfer: float,
    mat_idx: int,
    c_bot,
    c_top,
    rings_z: int = 3,
) -> None:
    """Square timber post with chamfered corners so it reads as a beam, not a stick."""
    if z1 - z0 < 1e-5:
        return

    def ring(z: float, half: float) -> list[Vector]:
        c = min(chamfer, half * 0.45)
        h = half
        hc = h - c
        return [
            Vector((cx + h, cy - hc, z)),
            Vector((cx + h, cy + hc, z)),
            Vector((cx + hc, cy + h, z)),
            Vector((cx - hc, cy + h, z)),
            Vector((cx - h, cy + hc, z)),
            Vector((cx - h, cy - hc, z)),
            Vector((cx - hc, cy - h, z)),
            Vector((cx + hc, cy - h, z)),
        ]

    rings: list[list[Vector]] = []
    zs: list[float] = []
    n = 8
    for iz in range(rings_z + 1):
        t = iz / rings_z
        z = z0 + (z1 - z0) * t
        half = half0 + (half1 - half0) * t
        rings.append(ring(z, half))
        zs.append(z)
    for iz in range(rings_z):
        ca = ao_col(height_ao(zs[iz], FOOT_Z0, DECK_Z1 + 2.0, 0.68, 0.94), 0.04)
        cb = ao_col(height_ao(zs[iz + 1], FOOT_Z0, DECK_Z1 + 2.0, 0.68, 0.94), 0.02)
        for i in range(n):
            j = (i + 1) % n
            mid = (rings[iz][i] + rings[iz][j]) * 0.5
            exp = Vector((mid.x - cx, mid.y - cy, 0.0))
            if exp.length < 1e-8:
                exp = Vector((1.0, 0.0, 0.0))
            else:
                exp.normalize()
            add_face(
                bm,
                uv,
                col,
                [rings[iz][i], rings[iz][j], rings[iz + 1][j], rings[iz + 1][i]],
                mat_idx,
                [ca, ca, cb, cb],
                exp,
            )
    add_face(bm, uv, col, rings[-1], mat_idx, [c_top] * n, Vector((0, 0, 1)))
    add_face(bm, uv, col, list(reversed(rings[0])), mat_idx, [c_bot] * n, Vector((0, 0, -1)))


def add_wall_with_holes(
    bm,
    uv,
    col,
    axis: str,
    outer: float,
    sign: float,
    u0: float,
    u1: float,
    z0: float,
    z1: float,
    holes: list[tuple[float, float, float, float]],
    mat_idx: int,
    c_bot,
    c_top,
) -> None:
    us = sorted({u0, u1, *[h[0] for h in holes], *[h[1] for h in holes]})
    zs = sorted({z0, z1, *[h[2] for h in holes], *[h[3] for h in holes]})
    for i in range(len(us) - 1):
        for j in range(len(zs) - 1):
            ua, ub = us[i], us[i + 1]
            za, zb = zs[j], zs[j + 1]
            if ub - ua < 1e-4 or zb - za < 1e-4:
                continue
            uc, zc = 0.5 * (ua + ub), 0.5 * (za + zb)
            if any(h[0] - 1e-4 < uc < h[1] + 1e-4 and h[2] - 1e-4 < zc < h[3] + 1e-4 for h in holes):
                continue
            if axis == "y":
                y_a, y_b = (outer - WALL, outer) if sign > 0 else (outer, outer + WALL)
                add_box(bm, uv, col, ua, ub, y_a, y_b, za, zb, mat_idx, c_bot, c_top)
            else:
                x_a, x_b = (outer - WALL, outer) if sign > 0 else (outer, outer + WALL)
                add_box(bm, uv, col, x_a, x_b, ua, ub, za, zb, mat_idx, c_bot, c_top)


def _roof_z(x: float) -> float:
    t = clamp01(abs(x) / ROOF_X)
    return ROOF_RIDGE_Z + (EAVE_Z - ROOF_RIDGE_Z) * t


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def add_buried_plinth_and_piles(bm, uv, col) -> None:
    """Timber piles on masonry pads, closed to FOOT_Z0. No hollow underside."""
    c_bot = ao_col(0.66, 0.08)
    c_top = ao_col(0.84, 0.04)
    pile_xy = [
        (-1.42, -1.32),
        (1.42, -1.32),
        (-1.42, 0.10),
        (1.42, 0.10),
        (-1.42, 1.96),
        (1.42, 1.96),
        (0.00, -1.32),
        (0.00, 1.96),
        (-0.72, 0.92),
        (0.72, 0.92),
    ]
    for px, py in pile_xy:
        # Flared masonry pad, closed at the buried toe.
        add_box(
            bm, uv, col,
            px - 0.26, px + 0.26,
            py - 0.26, py + 0.26,
            FOOT_Z0, FOOT_Z0 + 0.18,
            MAT_PAD, c_bot, ao_col(0.76, 0.04),
        )
        add_box(
            bm, uv, col,
            px - 0.20, px + 0.20,
            py - 0.20, py + 0.20,
            FOOT_Z0 + 0.16, FOOT_Z0 + 0.34,
            MAT_PAD, ao_col(0.72, 0.04), ao_col(0.82),
        )
        add_chamfer_post(
            bm, uv, col, px, py, FOOT_Z0 + 0.30, DECK_Z0 + 0.03,
            0.125, 0.112, 0.022, MAT_WOOD, c_bot, ao_col(0.92), rings_z=5,
        )
    # Closed underside collar so a slope never sees a paper deck edge.
    add_box(
        bm, uv, col,
        DECK_X0 + 0.06, DECK_X1 - 0.06,
        DECK_Y0 + 0.06, PORCH_Y1 - 0.06,
        DECK_Z0 - 0.08, DECK_Z0 + 0.01,
        MAT_WOOD, ao_col(0.68, 0.08), ao_col(0.80, 0.04),
    )


def add_deck(bm, uv, col) -> None:
    c_bot = ao_col(0.74, 0.06)
    c_top = ao_col(0.96, 0.02, 0.04)
    add_box(
        bm, uv, col,
        DECK_X0, DECK_X1, DECK_Y0, PORCH_Y1,
        DECK_Z0, DECK_Z1,
        MAT_WOOD, c_bot, c_top,
    )
    fascia = 0.07
    add_box(bm, uv, col, DECK_X0 - 0.04, DECK_X1 + 0.04, DECK_Y0 - 0.04, DECK_Y0 + fascia, DECK_Z0 - 0.05, DECK_Z1 + 0.02, MAT_WOOD, c_bot, c_top)
    add_box(bm, uv, col, DECK_X0 - 0.04, DECK_X1 + 0.04, PORCH_Y1 - fascia, PORCH_Y1 + 0.04, DECK_Z0 - 0.05, DECK_Z1 + 0.02, MAT_WOOD, c_bot, c_top)
    add_box(bm, uv, col, DECK_X0 - 0.04, DECK_X0 + fascia, DECK_Y0, PORCH_Y1, DECK_Z0 - 0.05, DECK_Z1 + 0.02, MAT_WOOD, c_bot, c_top)
    add_box(bm, uv, col, DECK_X1 - fascia, DECK_X1 + 0.04, DECK_Y0, PORCH_Y1, DECK_Z0 - 0.05, DECK_Z1 + 0.02, MAT_WOOD, c_bot, c_top)
    n_plank = 11
    span = PORCH_Y1 - DECK_Y0
    for i in range(n_plank):
        ya = DECK_Y0 + 0.05 + i * (span - 0.10) / n_plank
        yb = ya + (span - 0.10) / n_plank - 0.016
        add_box(
            bm, uv, col,
            DECK_X0 + 0.06, DECK_X1 - 0.06, ya, yb,
            DECK_Z1 - 0.010, DECK_Z1 + 0.016,
            MAT_WOOD, ao_col(0.88), ao_col(0.99, 0.0, 0.03),
        )
    for py in (DECK_Y0 + 0.22, 0.10, PORCH_Y1 - 0.22):
        add_box(
            bm, uv, col,
            DECK_X0 + 0.08, DECK_X1 - 0.08, py - 0.08, py + 0.08,
            DECK_Z0 - 0.18, DECK_Z0 + 0.01,
            MAT_WOOD, ao_col(0.70, 0.06), ao_col(0.86),
        )


def add_walls(bm, uv, col) -> None:
    c_bot = ao_col(0.82, 0.04)
    c_top = ao_col(0.99, 0.0, 0.02)
    add_wall_with_holes(
        bm, uv, col, "y", Y1, 1.0, X0, X1, WALL_Z0, WALL_Z1,
        [(DOOR_X0, DOOR_X1, DOOR_Z0, DOOR_Z1)],
        MAT_PLASTER, c_bot, c_top,
    )
    add_wall_with_holes(
        bm, uv, col, "y", Y0, -1.0, X0, X1, WALL_Z0, WALL_Z1,
        [],
        MAT_PLASTER, c_bot, c_top,
    )
    add_wall_with_holes(
        bm, uv, col, "x", X1, 1.0, YI0, YI1, WALL_Z0, WALL_Z1,
        [(WIN_Y0, WIN_Y1, WIN_Z0, WIN_Z1)],
        MAT_PLASTER, c_bot, c_top,
    )
    add_wall_with_holes(
        bm, uv, col, "x", X0, -1.0, YI0, YI1, WALL_Z0, WALL_Z1,
        [],
        MAT_PLASTER, c_bot, c_top,
    )
    post = 0.12
    for px, py in ((X0, Y0), (X1 - post, Y0), (X0, Y1 - post), (X1 - post, Y1 - post)):
        add_box(
            bm, uv, col,
            px - 0.025, px + post + 0.025,
            py - 0.025, py + post + 0.025,
            WALL_Z0 - 0.02, WALL_Z1 + 0.05,
            MAT_WOOD, ao_col(0.76, 0.04), ao_col(0.94),
        )
    add_box(
        bm, uv, col,
        X0 - 0.05, X1 + 0.05, Y0 - 0.05, Y1 + 0.05,
        WALL_Z1 - 0.09, WALL_Z1 + 0.07,
        MAT_WOOD, ao_col(0.80), ao_col(0.96),
    )
    # Horizontal weatherboard belt so the plaster box reads as a beach hut.
    add_box(
        bm, uv, col,
        X0 - 0.02, X1 + 0.02, Y0 - 0.02, Y1 + 0.02,
        WALL_Z0 + 0.02, WALL_Z0 + 0.10,
        MAT_WOOD, ao_col(0.78, 0.04), ao_col(0.92),
    )


def add_gables(bm, uv, col) -> None:
    """Plaster gable triangles tucked inside the roof slab."""
    c_bot = ao_col(0.86, 0.03)
    c_top = ao_col(0.99)
    peak_z = ROOF_RIDGE_Z - ROOF_THICK - 0.04
    for y_outer, sign in ((Y1, 1.0), (Y0, -1.0)):
        y_in = y_outer - sign * WALL
        pts_out = [
            Vector((X0, y_outer, WALL_Z1 - 0.02)),
            Vector((X1, y_outer, WALL_Z1 - 0.02)),
            Vector((0.0, y_outer, peak_z)),
        ]
        pts_in = [
            Vector((XI0, y_in, WALL_Z1 - 0.02)),
            Vector((XI1, y_in, WALL_Z1 - 0.02)),
            Vector((0.0, y_in, peak_z - 0.02)),
        ]
        exp = Vector((0.0, sign, 0.0))
        add_face(bm, uv, col, pts_out, MAT_PLASTER, [c_bot, c_bot, c_top], exp)
        add_face(bm, uv, col, list(reversed(pts_in)), MAT_PLASTER, [c_bot, c_bot, c_top], -exp)
        add_face(
            bm, uv, col,
            [pts_out[0], pts_in[0], pts_in[2], pts_out[2]],
            MAT_PLASTER, [c_bot, c_bot, c_top, c_top],
            Vector((-0.7, 0.0, 0.4)),
        )
        add_face(
            bm, uv, col,
            [pts_out[2], pts_in[2], pts_in[1], pts_out[1]],
            MAT_PLASTER, [c_top, c_top, c_bot, c_bot],
            Vector((0.7, 0.0, 0.4)),
        )
        add_face(
            bm, uv, col,
            [pts_out[1], pts_in[1], pts_in[0], pts_out[0]],
            MAT_PLASTER, [c_bot] * 4,
            Vector((0.0, 0.0, -1.0)),
        )


def add_roof(bm, uv, col) -> None:
    c_eave = ao_col(0.78, 0.06)
    c_ridge = ao_col(0.98, 0.0, 0.02)
    c_soffit = ao_col(0.70, 0.08)
    thick = ROOF_THICK

    n_y = 7
    n_s = 6
    ys = [ROOF_Y0 + (ROOF_Y1 - ROOF_Y0) * i / n_y for i in range(n_y + 1)]

    def roof_uv(p: Vector) -> tuple[float, float]:
        slope_s = math.hypot(p.x, max(0.0, p.z - EAVE_Z))
        return (p.y * 0.38, slope_s * 0.55)

    for x_eave, sign in ((-ROOF_X, -1.0), (ROOF_X, 1.0)):
        n_out = Vector((sign * 0.70, 0.0, 0.72))
        for iy in range(n_y):
            y_a, y_b = ys[iy], ys[iy + 1]
            for iss in range(n_s):
                t0 = iss / n_s
                t1 = (iss + 1) / n_s
                x0 = x_eave * (1.0 - t0)
                x1 = x_eave * (1.0 - t1)
                z0 = _roof_z(x0)
                z1 = _roof_z(x1)
                c0 = ao_col(0.78 + 0.20 * t0, 0.04)
                c1 = ao_col(0.78 + 0.20 * t1, 0.02)
                outer = [
                    Vector((x0, y_a, z0)),
                    Vector((x1, y_a, z1)),
                    Vector((x1, y_b, z1)),
                    Vector((x0, y_b, z0)),
                ]
                inner = [
                    Vector((x0, y_a, z0 - thick)),
                    Vector((x1, y_a, z1 - thick)),
                    Vector((x1, y_b, z1 - thick)),
                    Vector((x0, y_b, z0 - thick)),
                ]
                add_face(
                    bm, uv, col, outer, MAT_ROOF, [c0, c1, c1, c0], n_out,
                    explicit_uvs=[roof_uv(p) for p in outer],
                )
                add_face(
                    bm, uv, col, list(reversed(inner)), MAT_WOOD, [c_soffit] * 4, -n_out,
                )
        # Thick eave fascia closing the slab.
        eave_z = _roof_z(x_eave)
        add_box(
            bm, uv, col,
            x_eave - (0.05 if sign < 0 else 0.02),
            x_eave + (0.02 if sign < 0 else 0.05),
            ROOF_Y0, ROOF_Y1,
            eave_z - thick - 0.03, eave_z + 0.02,
            MAT_WOOD, c_soffit, c_eave,
        )
        # Exposed rafter tails under the eave.
        n_raft = 7
        for i in range(n_raft):
            y = ROOF_Y0 + 0.28 + i * (ROOF_Y1 - ROOF_Y0 - 0.56) / (n_raft - 1)
            x_in = x_eave - sign * 0.42
            add_box(
                bm, uv, col,
                min(x_eave, x_in) - 0.02, max(x_eave, x_in) + 0.04 * sign,
                y - 0.035, y + 0.035,
                eave_z - thick - 0.10, eave_z - thick + 0.01,
                MAT_WOOD, ao_col(0.72, 0.06), ao_col(0.90),
            )

    # Real bargeboards: thick rake trim at both gable ends, both slopes.
    for y_end, y_sign in ((ROOF_Y0, -1.0), (ROOF_Y1, 1.0)):
        y_c = y_end + y_sign * 0.055
        for x_eave in (-ROOF_X - 0.02, ROOF_X + 0.02):
            a = Vector((x_eave, y_c, _roof_z(x_eave) - thick * 0.35))
            b = Vector((0.0, y_c, ROOF_RIDGE_Z + 0.03))
            add_oriented_beam(
                bm, uv, col, a, b, 0.048, 0.105, MAT_WOOD, c_eave, c_ridge,
            )

    # Peaked ridge cap landing the silhouette on 4.35 m.
    cap_hw = 0.17
    cap_y0 = ROOF_Y0 - 0.08
    cap_y1 = ROOF_Y1 + 0.08
    z_side = _roof_z(cap_hw) + 0.015
    add_face(
        bm, uv, col,
        [
            Vector((-cap_hw, cap_y0, z_side)),
            Vector((-cap_hw, cap_y1, z_side)),
            Vector((0.0, cap_y1, CAP_Z)),
            Vector((0.0, cap_y0, CAP_Z)),
        ],
        MAT_ROOF, [ao_col(0.88), ao_col(0.88), ao_col(1.00, 0.0, 0.03), ao_col(1.00, 0.0, 0.03)],
        Vector((-0.55, 0.0, 0.84)),
    )
    add_face(
        bm, uv, col,
        [
            Vector((cap_hw, cap_y1, z_side)),
            Vector((cap_hw, cap_y0, z_side)),
            Vector((0.0, cap_y0, CAP_Z)),
            Vector((0.0, cap_y1, CAP_Z)),
        ],
        MAT_ROOF, [ao_col(0.88), ao_col(0.88), ao_col(1.00, 0.0, 0.03), ao_col(1.00, 0.0, 0.03)],
        Vector((0.55, 0.0, 0.84)),
    )
    add_face(
        bm, uv, col,
        [
            Vector((-cap_hw, cap_y0, z_side)),
            Vector((0.0, cap_y0, CAP_Z)),
            Vector((cap_hw, cap_y0, z_side)),
        ],
        MAT_WOOD, [c_eave, c_ridge, c_eave],
        Vector((0.0, -1.0, 0.0)),
    )
    add_face(
        bm, uv, col,
        [
            Vector((cap_hw, cap_y1, z_side)),
            Vector((0.0, cap_y1, CAP_Z)),
            Vector((-cap_hw, cap_y1, z_side)),
        ],
        MAT_WOOD, [c_eave, c_ridge, c_eave],
        Vector((0.0, 1.0, 0.0)),
    )
    # Close the cap underside so the ridge is a solid shell.
    add_face(
        bm, uv, col,
        [
            Vector((-cap_hw, cap_y0, z_side)),
            Vector((cap_hw, cap_y0, z_side)),
            Vector((cap_hw, cap_y1, z_side)),
            Vector((-cap_hw, cap_y1, z_side)),
        ],
        MAT_WOOD, [c_soffit] * 4,
        Vector((0.0, 0.0, -1.0)),
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((0.0, ROOF_Y0 + 0.04, ROOF_RIDGE_Z - thick - 0.05)),
        Vector((0.0, ROOF_Y1 - 0.04, ROOF_RIDGE_Z - thick - 0.05)),
        0.07, 0.055, MAT_WOOD, ao_col(0.74), ao_col(0.92),
    )


def add_porch(bm, uv, col) -> None:
    c_bot = ao_col(0.74, 0.05)
    c_top = ao_col(0.95)
    post_z1 = EAVE_Z - 0.02
    post_xy = (
        (DECK_X0 + 0.18, PORCH_Y1 - 0.18),
        (DECK_X1 - 0.18, PORCH_Y1 - 0.18),
    )
    for px, py in post_xy:
        # Base block sitting on the deck.
        add_box(
            bm, uv, col,
            px - 0.18, px + 0.18, py - 0.18, py + 0.18,
            DECK_Z1 - 0.01, DECK_Z1 + 0.14,
            MAT_WOOD, ao_col(0.74, 0.05), ao_col(0.94),
        )
        add_chamfer_post(
            bm, uv, col, px, py, DECK_Z1 + 0.12, post_z1 - 0.12,
            0.138, 0.126, 0.024, MAT_WOOD, ao_col(0.76, 0.05), ao_col(0.96), rings_z=4,
        )
        # Capital under the header.
        add_box(
            bm, uv, col,
            px - 0.18, px + 0.18, py - 0.18, py + 0.18,
            post_z1 - 0.16, post_z1 + 0.06,
            MAT_WOOD, ao_col(0.74, 0.05), ao_col(0.94),
        )
        # Knee brace into the header so the post reads as framed timber.
        inward = -0.28 if px > 0.0 else 0.28
        add_oriented_beam(
            bm, uv, col,
            Vector((px, py, post_z1 - 0.48)),
            Vector((px + inward, py, post_z1 - 0.04)),
            0.038, 0.038, MAT_WOOD, c_bot, c_top,
        )
    # Porch header beam.
    add_box(
        bm, uv, col,
        DECK_X0 + 0.04, DECK_X1 - 0.04,
        PORCH_Y1 - 0.28, PORCH_Y1 - 0.08,
        post_z1 - 0.12, post_z1 + 0.05,
        MAT_WOOD, c_bot, c_top,
    )
    # Low porch rail and chunky balusters.
    rail_z = DECK_Z1 + 0.54
    add_box(
        bm, uv, col,
        DECK_X0 + 0.08, DOOR_X0 - 0.20,
        PORCH_Y1 - 0.12, PORCH_Y1 - 0.04,
        rail_z, rail_z + 0.07,
        MAT_WOOD, c_bot, c_top,
    )
    add_box(
        bm, uv, col,
        DOOR_X1 + 0.20, DECK_X1 - 0.08,
        PORCH_Y1 - 0.12, PORCH_Y1 - 0.04,
        rail_z, rail_z + 0.07,
        MAT_WOOD, c_bot, c_top,
    )
    add_box(
        bm, uv, col,
        DECK_X0 + 0.08, DOOR_X0 - 0.20,
        PORCH_Y1 - 0.12, PORCH_Y1 - 0.04,
        DECK_Z1 + 0.22, DECK_Z1 + 0.28,
        MAT_WOOD, c_bot, c_top,
    )
    add_box(
        bm, uv, col,
        DOOR_X1 + 0.20, DECK_X1 - 0.08,
        PORCH_Y1 - 0.12, PORCH_Y1 - 0.04,
        DECK_Z1 + 0.22, DECK_Z1 + 0.28,
        MAT_WOOD, c_bot, c_top,
    )
    for px in (-1.44, -1.12, -0.80, 0.80, 1.12, 1.44):
        add_box(
            bm, uv, col,
            px - 0.045, px + 0.045,
            PORCH_Y1 - 0.12, PORCH_Y1 - 0.04,
            DECK_Z1, rail_z + 0.03,
            MAT_WOOD, c_bot, c_top,
        )


def _add_shutter(
    bm,
    uv,
    col,
    x_outer: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
) -> None:
    """One painted shutter leaf with battens, sitting proud of the wall."""
    add_box(
        bm, uv, col,
        x_outer + 0.018, x_outer + 0.018 + SHUTTER_T,
        y0, y1, z0, z1,
        MAT_SHUTTER, ao_col(0.82), ao_col(0.98),
    )
    # Recessed panel so the leaf is not a flat card.
    add_box(
        bm, uv, col,
        x_outer + 0.018 + SHUTTER_T - 0.012, x_outer + 0.018 + SHUTTER_T + 0.012,
        y0 + 0.05, y1 - 0.05, z0 + 0.08, z1 - 0.08,
        MAT_SHUTTER, ao_col(0.78), ao_col(0.94),
    )
    for bz in (z0 + 0.12, 0.5 * (z0 + z1) - 0.03, z1 - 0.20):
        add_box(
            bm, uv, col,
            x_outer + 0.018 + SHUTTER_T - 0.004, x_outer + 0.018 + SHUTTER_T + 0.028,
            y0 + 0.03, y1 - 0.03, bz, bz + 0.055,
            MAT_SHUTTER, ao_col(0.80), ao_col(0.96),
        )


def add_window(bm, uv, col) -> None:
    """Recessed +X window with a left shutter and a right shutter."""
    fw = 0.075
    c_b = ao_col(0.80, 0.04)
    c_t = ao_col(0.97)
    x_outer = X1
    g_x = x_outer - 0.11
    add_face(
        bm, uv, col,
        [
            Vector((g_x, WIN_Y0 + fw * 0.4, WIN_Z0 + fw * 0.4)),
            Vector((g_x, WIN_Y1 - fw * 0.4, WIN_Z0 + fw * 0.4)),
            Vector((g_x, WIN_Y1 - fw * 0.4, WIN_Z1 - fw * 0.4)),
            Vector((g_x, WIN_Y0 + fw * 0.4, WIN_Z1 - fw * 0.4)),
        ],
        MAT_GLASS,
        [ao_col(0.90), ao_col(0.90), ao_col(1.0), ao_col(1.0)],
        Vector((1.0, 0.0, 0.0)),
        explicit_uvs=[(0.08, 0.08), (0.92, 0.08), (0.92, 0.92), (0.08, 0.92)],
    )
    # Inner reveal so the opening reads as a recess.
    add_box(bm, uv, col, x_outer - WALL + 0.01, x_outer - 0.02, WIN_Y0, WIN_Y0 + 0.03, WIN_Z0, WIN_Z1, MAT_WOOD, c_b, c_t)
    add_box(bm, uv, col, x_outer - WALL + 0.01, x_outer - 0.02, WIN_Y1 - 0.03, WIN_Y1, WIN_Z0, WIN_Z1, MAT_WOOD, c_b, c_t)
    add_box(bm, uv, col, x_outer - WALL + 0.01, x_outer - 0.02, WIN_Y0, WIN_Y1, WIN_Z1 - 0.03, WIN_Z1, MAT_WOOD, c_b, c_t)
    add_box(bm, uv, col, x_outer - WALL + 0.01, x_outer - 0.02, WIN_Y0, WIN_Y1, WIN_Z0, WIN_Z0 + 0.03, MAT_WOOD, c_b, c_t)
    # Outer frame, sill, and lintel.
    add_box(bm, uv, col, x_outer - 0.04, x_outer + 0.055, WIN_Y0 - 0.01, WIN_Y0 + fw, WIN_Z0, WIN_Z1, MAT_WOOD, c_b, c_t)
    add_box(bm, uv, col, x_outer - 0.04, x_outer + 0.055, WIN_Y1 - fw, WIN_Y1 + 0.01, WIN_Z0, WIN_Z1, MAT_WOOD, c_b, c_t)
    add_box(bm, uv, col, x_outer - 0.04, x_outer + 0.07, WIN_Y0 - 0.05, WIN_Y1 + 0.05, WIN_Z1 - 0.02, WIN_Z1 + 0.09, MAT_WOOD, c_b, c_t)
    add_box(bm, uv, col, x_outer - 0.03, x_outer + 0.10, WIN_Y0 - 0.06, WIN_Y1 + 0.06, WIN_Z0 - 0.08, WIN_Z0 + 0.035, MAT_WOOD, c_b, c_t)
    ym = 0.5 * (WIN_Y0 + WIN_Y1)
    zm = 0.5 * (WIN_Z0 + WIN_Z1)
    add_box(bm, uv, col, x_outer - 0.02, x_outer + 0.035, ym - 0.022, ym + 0.022, WIN_Z0 + 0.04, WIN_Z1 - 0.04, MAT_WOOD, c_b, c_t)
    add_box(bm, uv, col, x_outer - 0.02, x_outer + 0.035, WIN_Y0 + 0.04, WIN_Y1 - 0.04, zm - 0.022, zm + 0.022, MAT_WOOD, c_b, c_t)

    # Paired shutters: left (−Y) and right (+Y), open against the wall.
    left_y1 = WIN_Y0 - SHUTTER_GAP
    left_y0 = left_y1 - SHUTTER_W
    right_y0 = WIN_Y1 + SHUTTER_GAP
    right_y1 = right_y0 + SHUTTER_W
    sh_z0 = WIN_Z0 + 0.01
    sh_z1 = WIN_Z1 - 0.01
    _add_shutter(bm, uv, col, x_outer, left_y0, left_y1, sh_z0, sh_z1)
    _add_shutter(bm, uv, col, x_outer, right_y0, right_y1, sh_z0, sh_z1)

    # Iron pintles on both jambs.
    for hz in (WIN_Z0 + 0.16, WIN_Z1 - 0.22):
        add_box(
            bm, uv, col,
            x_outer + 0.00, x_outer + 0.07,
            WIN_Y0 - 0.08, WIN_Y0 + 0.03, hz, hz + 0.05,
            MAT_IRON, ao_col(0.78), ao_col(0.92),
        )
        add_box(
            bm, uv, col,
            x_outer + 0.00, x_outer + 0.07,
            WIN_Y1 - 0.03, WIN_Y1 + 0.08, hz, hz + 0.05,
            MAT_IRON, ao_col(0.78), ao_col(0.92),
        )


def add_door_and_stairs(bm, uv, col) -> None:
    """Recessed painted +Y door with hardware, stoop treads, buried sub-stairs."""
    c_b = ao_col(0.78, 0.04)
    c_t = ao_col(0.96)
    y_face = Y1
    # Deep jambs and a heavy lintel.
    add_box(bm, uv, col, DOOR_X0 - JAMB, DOOR_X0 + 0.025, y_face - WALL + 0.01, y_face + 0.07, DOOR_Z0, DOOR_Z1 + 0.12, MAT_WOOD, c_b, c_t)
    add_box(bm, uv, col, DOOR_X1 - 0.025, DOOR_X1 + JAMB, y_face - WALL + 0.01, y_face + 0.07, DOOR_Z0, DOOR_Z1 + 0.12, MAT_WOOD, c_b, c_t)
    add_box(bm, uv, col, DOOR_X0 - JAMB - 0.05, DOOR_X1 + JAMB + 0.05, y_face - 0.05, y_face + 0.08, DOOR_Z1, DOOR_Z1 + 0.14, MAT_WOOD, c_b, c_t)
    # Threshold.
    add_box(
        bm, uv, col,
        DOOR_X0 - 0.04, DOOR_X1 + 0.04,
        y_face - 0.04, y_face + 0.10,
        DOOR_Z0 - 0.02, DOOR_Z0 + 0.04,
        MAT_WOOD, c_b, c_t,
    )
    # Recessed painted leaf.
    y_leaf = y_face - 0.12
    leaf_x0 = DOOR_X0 + 0.045
    leaf_x1 = DOOR_X1 - 0.045
    leaf_z0 = DOOR_Z0 + 0.03
    leaf_z1 = DOOR_Z1 - 0.04
    add_box(
        bm, uv, col,
        leaf_x0, leaf_x1, y_leaf - 0.055, y_leaf,
        leaf_z0, leaf_z1,
        MAT_DOOR, ao_col(0.74), ao_col(0.90),
    )
    # Four raised panels.
    mx = 0.5 * (leaf_x0 + leaf_x1)
    mz = 0.5 * (leaf_z0 + leaf_z1)
    panels = (
        (leaf_x0 + 0.05, mx - 0.025, leaf_z0 + 0.08, mz - 0.04),
        (mx + 0.025, leaf_x1 - 0.05, leaf_z0 + 0.08, mz - 0.04),
        (leaf_x0 + 0.05, mx - 0.025, mz + 0.04, leaf_z1 - 0.08),
        (mx + 0.025, leaf_x1 - 0.05, mz + 0.04, leaf_z1 - 0.08),
    )
    for xa, xb, za, zb in panels:
        add_box(
            bm, uv, col,
            xa, xb, y_leaf - 0.008, y_leaf + 0.028,
            za, zb,
            MAT_DOOR, ao_col(0.84), ao_col(0.99),
        )
    # Iron strap hinges, knob, and letter plate.
    for hz in (DOOR_Z0 + 0.30, DOOR_Z1 - 0.44):
        add_box(
            bm, uv, col,
            leaf_x0 + 0.02, leaf_x0 + 0.34,
            y_leaf - 0.07, y_leaf + 0.02,
            hz, hz + 0.065,
            MAT_IRON, ao_col(0.78), ao_col(0.92),
        )
    add_box(
        bm, uv, col,
        leaf_x1 - 0.16, leaf_x1 - 0.08,
        y_leaf - 0.08, y_leaf + 0.03,
        DOOR_Z0 + 0.92, DOOR_Z0 + 1.04,
        MAT_IRON, ao_col(0.80), ao_col(0.94),
    )
    add_box(
        bm, uv, col,
        leaf_x1 - 0.20, leaf_x1 - 0.06,
        y_leaf - 0.075, y_leaf + 0.01,
        DOOR_Z0 + 1.18, DOOR_Z0 + 1.26,
        MAT_IRON, ao_col(0.78), ao_col(0.92),
    )

    y_start = PORCH_Y1 + 0.02
    # Visible stoop: separate treads with nosing, distinct risers, cheek stringers.
    for i in range(N_STOOP):
        z_top = DECK_Z1 - i * STOOP_RISER
        z_bot = z_top - STOOP_RISER
        ya = y_start + i * STOOP_TREAD
        yb = ya + STOOP_TREAD
        # Thin tread with a deep nosing so each step reads as a separate board.
        add_box(
            bm, uv, col,
            -STAIR_W * 0.5 - 0.02, STAIR_W * 0.5 + 0.02,
            ya - 0.03, yb + 0.07,
            z_top - 0.042, z_top,
            MAT_WOOD, ao_col(0.82, 0.02), ao_col(1.00, 0.0, 0.03),
        )
        # Darker riser, recessed behind the nosing so a shadow gap reads.
        add_box(
            bm, uv, col,
            -STAIR_W * 0.5 + 0.04, STAIR_W * 0.5 - 0.04,
            ya + 0.02, ya + 0.055,
            max(0.00, z_bot + 0.01), z_top - 0.055,
            MAT_WOOD, ao_col(0.64, 0.07), ao_col(0.74),
        )
        # Closed fill kept below the tread so the nosing overhang stays visible.
        add_box(
            bm, uv, col,
            -STAIR_W * 0.5 + 0.02, STAIR_W * 0.5 - 0.02,
            ya + 0.05, yb - 0.01,
            max(-0.02, z_bot - 0.02), z_top - 0.070,
            MAT_WOOD, ao_col(0.66, 0.07), ao_col(0.78),
        )
    y_grade = y_start + N_STOOP * STOOP_TREAD

    # Sub-stairs descending +Y from grade down to FOOT_Z0.
    c_sub_b = ao_col(0.66, 0.08)
    c_sub_t = ao_col(0.86, 0.04)
    for i in range(N_SUB):
        z_top = 0.00 - i * RISER
        z_bot = max(FOOT_Z0, z_top - RISER)
        ya = y_grade + i * TREAD
        yb = ya + TREAD
        add_box(
            bm, uv, col,
            -STAIR_W * 0.5 - 0.02, STAIR_W * 0.5 + 0.02,
            ya - 0.025, yb + 0.065,
            z_top - 0.042, z_top if z_top > FOOT_Z0 + 0.06 else FOOT_Z0 + 0.06,
            MAT_WOOD, ao_col(0.76, 0.04), ao_col(0.94),
        )
        add_box(
            bm, uv, col,
            -STAIR_W * 0.5 + 0.04, STAIR_W * 0.5 - 0.04,
            ya + 0.02, ya + 0.055,
            z_bot, max(z_bot + 0.04, z_top - 0.055),
            MAT_WOOD, ao_col(0.62, 0.08), ao_col(0.74),
        )
        add_box(
            bm, uv, col,
            -STAIR_W * 0.5 + 0.02, STAIR_W * 0.5 - 0.02,
            ya + 0.05, yb - 0.01,
            FOOT_Z0, max(FOOT_Z0 + 0.06, z_top - 0.070),
            MAT_WOOD, c_sub_b, ao_col(0.78),
        )
    y_end = y_grade + N_SUB * TREAD + 0.08

    # Cheeks: stepped timber stringers flanking every tread, buried to FOOT_Z0.
    cheek_t = 0.16
    for i in range(N_STOOP):
        z_top = DECK_Z1 - i * STOOP_RISER + 0.07
        ya = y_start + i * STOOP_TREAD
        yb = ya + STOOP_TREAD + 0.04
        z_cheek = max(-0.04, z_top - STOOP_RISER - 0.10)
        for xa, xb in (
            (-STAIR_W * 0.5 - cheek_t, -STAIR_W * 0.5),
            (STAIR_W * 0.5, STAIR_W * 0.5 + cheek_t),
        ):
            add_box(bm, uv, col, xa, xb, ya, yb, z_cheek, z_top, MAT_WOOD, c_sub_b, ao_col(0.92))
    for i in range(N_SUB):
        z_top = 0.00 - i * RISER + 0.04
        ya = y_grade + i * TREAD
        yb = ya + TREAD + 0.03
        for xa, xb in (
            (-STAIR_W * 0.5 - cheek_t - 0.02, -STAIR_W * 0.5),
            (STAIR_W * 0.5, STAIR_W * 0.5 + cheek_t + 0.02),
        ):
            add_box(
                bm, uv, col, xa, xb, ya, yb, FOOT_Z0, max(z_top, FOOT_Z0 + 0.10),
                MAT_WOOD, c_sub_b, ao_col(0.86),
            )
    # Sloped outer stringer caps so the cheek reads as one timber run.
    add_oriented_beam(
        bm, uv, col,
        Vector((-STAIR_W * 0.5 - 0.06, y_start, DECK_Z1 + 0.04)),
        Vector((-STAIR_W * 0.5 - 0.06, y_grade, 0.06)),
        0.055, 0.045, MAT_WOOD, c_sub_b, ao_col(0.92),
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((STAIR_W * 0.5 + 0.06, y_start, DECK_Z1 + 0.04)),
        Vector((STAIR_W * 0.5 + 0.06, y_grade, 0.06)),
        0.055, 0.045, MAT_WOOD, c_sub_b, ao_col(0.92),
    )
    add_box(
        bm, uv, col,
        -STAIR_W * 0.5 - cheek_t - 0.02, STAIR_W * 0.5 + cheek_t + 0.02,
        y_end - 0.12, y_end + 0.08,
        FOOT_Z0, FOOT_Z0 + 0.24,
        MAT_PAD, c_sub_b, c_sub_b,
    )


def build(mats: list[bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    add_buried_plinth_and_piles(bm, uv, col)
    add_deck(bm, uv, col)
    add_walls(bm, uv, col)
    add_gables(bm, uv, col)
    add_roof(bm, uv, col)
    add_porch(bm, uv, col)
    add_window(bm, uv, col)
    add_door_and_stairs(bm, uv, col)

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
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    print(f"triangles={tris}")
    return obj


# ---------------------------------------------------------------------------
# Export & verify
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, tex_paths: dict[str, str]) -> str:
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

    wanted = {
        "plaster": os.path.basename(tex_paths["plaster"]),
        "wood": os.path.basename(tex_paths["wood"]),
        "roof": os.path.basename(tex_paths["roof"]),
        "glass": os.path.basename(tex_paths["glass"]),
        "iron": os.path.basename(tex_paths["iron"]),
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = ((img.get("name") or "") + " " + old).lower()
        chosen = wanted["wood"]
        if "plaster" in raw or "hut.png" in raw:
            chosen = wanted["plaster"]
        elif "felt" in raw or "roof" in raw:
            chosen = wanted["roof"]
        elif "glass" in raw or "lantern" in raw:
            chosen = wanted["glass"]
        elif "iron" in raw or "forged" in raw:
            chosen = wanted["iron"]
        elif "wood" in raw or "weathered" in raw:
            chosen = wanted["wood"]
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    tint_by_name = {name: tint for name, _k, tint in MATERIAL_DEFS}
    mat_tex = {
        "Coast_HutPlaster": wanted["plaster"],
        "Coast_WeatheredWood": wanted["wood"],
        "Coast_HutFelt": wanted["roof"],
        "Coast_LanternGlass": wanted["glass"],
        "Coast_ForgedIron": wanted["iron"],
        "Coast_HutDoor": wanted["wood"],
        "Coast_HutShutter": wanted["wood"],
        "Coast_HutPad": wanted["wood"],
    }
    uri_to_index = {img.get("uri"): i for i, img in enumerate(doc.get("images", []))}
    tex_list = doc.setdefault("textures", [])
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        rough, metal = MAT_PBR.get(mat.get("name", ""), (0.86, 0.0))
        pbr["roughnessFactor"] = rough
        pbr["metallicFactor"] = metal
        tint = tint_by_name.get(mat.get("name", ""))
        if tint is not None:
            pbr["baseColorFactor"] = list(hex_lin_rgba(tint))
        else:
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        fname = mat_tex.get(mat.get("name", ""))
        if fname is not None:
            uri = f"../textures/{fname}"
            img_idx = uri_to_index.get(uri)
            if img_idx is not None:
                src = None
                for ti, tex in enumerate(tex_list):
                    if tex.get("source") == img_idx:
                        src = ti
                        break
                if src is None:
                    tex_list.append({"source": img_idx})
                    src = len(tex_list) - 1
                pbr["baseColorTexture"] = {"index": src}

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
        return [struct.unpack_from(f"<{comps}f", blob, start + i * stride) for i in range(acc["count"])]
    raise RuntimeError(f"Unsupported accessor type={atype} componentType={ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    uris = [img.get("uri", "") for img in doc.get("images", [])]
    for u in uris:
        assert u.startswith("../textures/"), f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    all_tris = []
    door_hits = 0
    door_wrong = 0
    shutter_left = 0
    shutter_right = 0

    shutter_mat = None
    for i, mat in enumerate(doc.get("materials", [])):
        if mat.get("name") == "Coast_HutShutter":
            shutter_mat = i
            break

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            nrm = _read_accessor(doc, blob, attrs["NORMAL"])
            idx = _read_accessor(doc, blob, prim["indices"])
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            total_tris += len(idx) // 3
            is_shutter = shutter_mat is not None and prim.get("material") == shutter_mat
            for i in range(0, len(idx), 3):
                p0, p1, p2 = pos[idx[i]], pos[idx[i + 1]], pos[idx[i + 2]]
                n0, n1, n2 = nrm[idx[i]], nrm[idx[i + 1]], nrm[idx[i + 2]]
                e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
                e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
                fn = (
                    e1[1] * e2[2] - e1[2] * e2[1],
                    e1[2] * e2[0] - e1[0] * e2[2],
                    e1[0] * e2[1] - e1[1] * e2[0],
                )
                navg = (n0[0] + n1[0] + n2[0], n0[1] + n1[1] + n2[1], n0[2] + n1[2] + n2[2])
                all_tris.append((p0, p1, p2, fn, navg))
                c = ((p0[0] + p1[0] + p2[0]) / 3, (p0[1] + p1[1] + p2[1]) / 3, (p0[2] + p1[2] + p2[2]) / 3)
                # Door leaf: Blender +Y -> glTF -Z. Height sits above the deck.
                if abs(c[0]) < 0.40 and 0.80 < c[1] < 2.40 and -1.20 < c[2] < -0.95:
                    if fn[2] < -0.55:
                        door_hits += 1
                    elif fn[2] > 0.55:
                        door_wrong += 1
                # Shutters sit on the +X wall. Blender Y -> glTF -Z, so left (−Y) is +Z.
                if is_shutter and c[0] > 1.40 and 1.20 < c[1] < 2.30:
                    if c[2] > 0.20:
                        shutter_left += 1
                    elif c[2] < -0.20:
                        shutter_right += 1
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert door_hits >= 1, f"no outward door-leaf samples (wrong={door_wrong})"
    assert shutter_left >= 4, f"left shutter missing or unreadably small (hits={shutter_left})"
    assert shutter_right >= 4, f"right shutter missing or unreadably small (hits={shutter_right})"

    def _vkey(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2, _fn, _n) in enumerate(all_tris):
        k0, k1, k2 = _vkey(p0), _vkey(p1), _vkey(p2)
        tri_keys.append((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            edge_to_tris[(a, b) if a < b else (b, a)].append(ti)

    visited = [False] * len(all_tris)
    closed_shells = 0
    inverted_shells = 0
    non_oriented_shells = 0
    for ti in range(len(all_tris)):
        if visited[ti]:
            continue
        stack = [ti]
        visited[ti] = True
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            k0, k1, k2 = tri_keys[cur]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                for nb in edge_to_tris[(a, b) if a < b else (b, a)]:
                    if not visited[nb]:
                        visited[nb] = True
                        stack.append(nb)
        undir: dict = defaultdict(int)
        direc: dict = defaultdict(int)
        vol6 = 0.0
        for cti in comp:
            p0, p1, p2, _fn, _n = all_tris[cti]
            k0, k1, k2 = tri_keys[cti]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                direc[(a, b)] += 1
                undir[(a, b) if a < b else (b, a)] += 1
            cx = p1[1] * p2[2] - p1[2] * p2[1]
            cy = p1[2] * p2[0] - p1[0] * p2[2]
            cz = p1[0] * p2[1] - p1[1] * p2[0]
            vol6 += p0[0] * cx + p0[1] * cy + p0[2] * cz
        if all(c == 2 for c in undir.values()):
            closed_shells += 1
            if not all(direc[(b, a)] == direc[(a, b)] for (a, b) in direc):
                non_oriented_shells += 1
            if vol6 < -1e-9:
                inverted_shells += 1

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"closed inverted shells: {inverted_shells}"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(set(uris)),
        "door_hits": door_hits,
        "shutter_left": shutter_left,
        "shutter_right": shutter_right,
    }


# ---------------------------------------------------------------------------
# Previews
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    if alpha < 0.999:
        mat.blend_method = "BLEND"
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: Vector, target: Vector) -> None:
    cam.location = loc
    forward = (target - loc).normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def _setup_world_and_lights(scene) -> tuple:
    world = scene.world or bpy.data.worlds.new("CoastPreview")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0xD7E6EE)
        bg.inputs[1].default_value = 0.88
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(50), 0.0, math.radians(28))

    bpy.ops.object.light_add(type="AREA", location=(6.0, 12.0, 8.0))
    fill = bpy.context.active_object
    fill.data.energy = 500.0
    fill.data.size = 12.0
    fill.data.color = (0.82, 0.90, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(200))
    return sun, fill


def _render(scene, path: str) -> None:
    scene.render.filepath = path
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
            bpy.ops.render.render(write_still=True)
            print(f"rendered {path} with {scene.render.engine}")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"failed to render {path}")


def render_turntable(obj: bpy.types.Object) -> str:
    """Four 3/4 turns, floor at Z = 0, door (+Y) readable on the first frame."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final.png")

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)

    pitch = 6.6
    turns = (32.0, 122.0, 212.0, 302.0)
    copies: list[bpy.types.Object] = []
    for index, degrees in enumerate(turns):
        dup = obj.copy()
        dup.data = obj.data
        dup.name = f"{ASSET_ID}_view_{index}"
        bpy.context.collection.objects.link(dup)
        dup.location.x = (index - 1.5) * pitch
        dup.rotation_euler.z = math.radians(degrees)
        dup.hide_render = False
        copies.append(dup)
    obj.hide_render = True
    bpy.context.view_layer.update()

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.scale = (120.0, 120.0, 1.0)
    ground.data.materials.append(_make_simple_mat("CoastDatum", hex_lin_rgba(0xC2A57A), alpha=1.0))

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
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    _setup_world_and_lights(scene)
    print(
        f"turntable bounds min=({mn.x:.2f},{mn.y:.2f},{mn.z:.2f}) "
        f"max=({mx.x:.2f},{mx.y:.2f},{mx.z:.2f}) span=({span.x:.2f},{span.y:.2f},{span.z:.2f})"
    )

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    aspect = scene.render.resolution_x / scene.render.resolution_y
    need_w = span.x * 1.06
    need_h = (mx.z + 0.55) * 1.28
    cam.data.ortho_scale = max(need_w, need_h * aspect)
    look = Vector((centre.x, centre.y, 1.70))
    cam.location = look + Vector((0.0, span.y * 0.5 + 14.0, 3.40))
    _aim_camera(cam, cam.location, look)
    cam.data.clip_start = 0.05
    cam.data.clip_end = 120.0
    scene.camera = cam
    _render(scene, out_path)

    for dup in copies:
        bpy.data.objects.remove(dup, do_unlink=True)
    obj.hide_render = False
    bpy.data.objects.remove(ground, do_unlink=True)
    return out_path


def render_slope_check(obj: bpy.types.Object) -> str:
    """35 deg slope with the +Y door facing downhill; floor datum omitted."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_slope.png")

    for o in list(bpy.data.objects):
        if o != obj and (o.type in ("CAMERA", "LIGHT") or o.name.startswith("Coast") or "slope" in o.name.lower() or o.name.startswith("Plane")):
            bpy.data.objects.remove(o, do_unlink=True)

    obj.hide_render = False
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)

    ang = math.radians(35.0)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.name = "_preview_slope_35"
    slab = 8.0
    half = slab * 0.5
    slope.scale = (22.0, 22.0, slab)
    slope.rotation_euler = (-ang, 0.0, 0.0)
    slope.location = (
        0.0,
        -math.sin(ang) * half,
        -math.cos(ang) * half,
    )
    slope.data.materials.append(_make_simple_mat("StrandSlope", hex_lin_rgba(0xC2A57A), alpha=1.0))

    scene = bpy.context.scene
    scene.render.resolution_x = 960
    scene.render.resolution_y = 1080
    _setup_world_and_lights(scene)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 32.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 80.0
    _aim_camera(cam, Vector((8.5, 12.5, 3.4)), Vector((0.0, 1.2, 1.4)))
    scene.camera = cam
    _render(scene, out_path)
    bpy.data.objects.remove(slope, do_unlink=True)
    return out_path


def render_hero(obj: bpy.types.Object) -> str:
    """Single 3/4 of the door and window so porch, piles, stairs, shutters, and roof read."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_hero.png")

    for o in list(bpy.data.objects):
        if o != obj and o.type in ("CAMERA", "LIGHT", "MESH"):
            bpy.data.objects.remove(o, do_unlink=True)

    obj.hide_render = False
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.scale = (16.0, 16.0, 1.0)
    ground.data.materials.append(_make_simple_mat("CoastDatumHero", hex_lin_rgba(0xC2A57A), alpha=1.0))

    scene = bpy.context.scene
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    _setup_world_and_lights(scene)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 35.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 80.0
    _aim_camera(cam, Vector((6.6, 8.4, 2.7)), Vector((0.15, 0.35, 1.75)))
    scene.camera = cam
    _render(scene, out_path)
    bpy.data.objects.remove(ground, do_unlink=True)
    return out_path


def render_window(obj: bpy.types.Object) -> str:
    """Close 3/4 of the +X window so both shutters are unmistakable."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_window.png")

    for o in list(bpy.data.objects):
        if o != obj and o.type in ("CAMERA", "LIGHT", "MESH"):
            bpy.data.objects.remove(o, do_unlink=True)

    obj.hide_render = False
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.scale = (16.0, 16.0, 1.0)
    ground.data.materials.append(_make_simple_mat("CoastDatumWin", hex_lin_rgba(0xC2A57A), alpha=1.0))

    scene = bpy.context.scene
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    _setup_world_and_lights(scene)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 40.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 80.0
    _aim_camera(cam, Vector((5.4, 0.15, 1.85)), Vector((1.46, 0.00, 1.76)))
    scene.camera = cam
    _render(scene, out_path)
    bpy.data.objects.remove(ground, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    owned = generate_owned_textures()
    tex_paths = resolve_textures(owned)
    mats = make_materials(tex_paths)
    obj = build(mats)
    gltf_path = export_gltf(obj, tex_paths)
    stats = verify_gltf(gltf_path)
    turntable = render_turntable(obj)
    slope = render_slope_check(obj)
    hero = render_hero(obj)
    window = render_window(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    footprint = max(sz[0], sz[2])
    print("=== pp_beach_hut_a Pass 2 (Final) Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Turntable:       {turntable}")
    print(f"Slope check:     {slope}")
    print(f"Hero 3/4:        {hero}")
    print(f"Window shutters: {window}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print("Facing:          Blender +Y -> glTF -Z (front door)")
    print(f"AABB min:        X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f} (glTF Y-up)")
    print(f"AABB max:        X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(f"Size:            {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f} m")
    print(f"Height above 0:  {mx[1]:.3f} m (target {RIDGE_Z:.2f})")
    print(f"Buried depth:    {mn[1]:.3f} m (target {FOOT_Z0:.2f})")
    print(f"Footprint:       {footprint:.3f} m (target {TARGET_FOOTPRINT_M:.2f} including porch)")
    print(f"Triangles:       {stats['tris']} (budget 2000-8000)")
    print(f"Closed shells:   {stats['closed_shells']} inverted={stats['inverted_shells']}")
    print(f"Min COLOR_0 lin: {stats['min_color0_lin']:.4f}")
    print(f"Door samples:    {stats['door_hits']}")
    print(f"Shutter hits:    left={stats['shutter_left']} right={stats['shutter_right']}")
    rc = 0
    if stats["tris"] < 2000 or stats["tris"] > 8000:
        print("TRIANGLE BUDGET WARNING", file=sys.stderr)
        rc = 3
    if abs(mx[1] - RIDGE_Z) > 0.20:
        print("HEIGHT WARNING", file=sys.stderr)
        rc = 4
    if mn[1] > FOOT_Z0 + 0.05:
        print("BURIAL WARNING", file=sys.stderr)
        rc = 5
    if rc == 0:
        print("PP_BEACH_HUT_A_FINAL_OK")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
