# SPDX-License-Identifier: CC0-1.0
"""Final pass for `pp_harbour_warehouse` — working quay brick warehouse.

Harbour kit (`docs/courses/harbour-kit.md`) owns this mesh. Tidewater
`harbour_front` reuses the same export. The draft blocked silhouette,
buried foundation, required parts, and the four shared harbour material
PNGs. This final pass adds quoins, lintels, sills, iron ties, door
straps/rollers/jambs, rafters, bargeboards, gutter, ridge cap, dock
fenders, stair cheeks, and a chamfered plinth. Windows read as real
openings. The four authored maps are finished in place.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Quay loading dock and sliding cargo doors face Blender `+Y` (glTF `-Z`).
- Street personnel door faces Blender `-Y`.
- Plan about 16.4 m along the quay (X) by 11.2 m deep (Y).
- Ridge 13.40 m above Z = 0. Buried plinth, dock cheeks, and doorway
  sub-stairs close at Z = -1.80 m (`origin_at_base: false`, `lift_m: 0.0`).
  The skirt seats a 35° slope without a deep basement.
- Authors `stone_harbour_brick.png`, `stone_harbour_quay.png`,
  `wood_harbour_timber.png`, `roof_harbour_corrugated.png`. Reuses
  `mat_forged_iron.png` and `street_lamp_glass.png` read-only.
- Smooth shading, COLOR_0 floors, CC0.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_harbour_warehouse.py"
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

ASSET_ID = "pp_harbour_warehouse"
TEX_SIZE = 512
# Short buried skirt. Sub-stairs continue only to this plane.
FOOT_Z0 = -1.80

# Plan: 16.4 m along the quay, 11.2 m deep.
X0, X1 = -8.20, 8.20
Y0, Y1 = -5.60, 5.60
WALL = 0.42
XI0, XI1 = X0 + WALL, X1 - WALL
YI0, YI1 = Y0 + WALL, Y1 - WALL

PLINTH_TOP = 0.52
PLINTH_OUT = 0.14
DOCK_Z = 1.18
DOCK_Y1 = 7.62
DOCK_X0, DOCK_X1 = -7.35, 7.35
DOCK_THICK = 0.12

RIDGE_Z = 13.36  # corrugation peaks land the silhouette on 13.40
OVERHANG_X = 0.78
OVERHANG_Y = 0.92
ROOF_THICK = 0.20
EAVE_Y = Y1 + OVERHANG_Y
EAVE_Z = 10.58
ROOF_X0, ROOF_X1 = X0 - OVERHANG_X, X1 + OVERHANG_X
ROOF_SLOPE = (RIDGE_Z - EAVE_Z) / EAVE_Y

# Quay cargo openings sit on the dock.
CARGO_Z0 = DOCK_Z
CARGO_Z1 = 4.78
CARGO_L = (-6.55, -2.85)
CARGO_R = (2.85, 6.55)
QUAY_WIN = (-1.28, 1.28, 6.05, 8.28)

# Street door on -Y.
STREET_X0, STREET_X1 = -0.62, 0.62
STREET_Z0, STREET_Z1 = PLINTH_TOP, 2.92
STREET_WIN_L = (-5.90, -3.10, 5.48, 7.78)
STREET_WIN_R = (3.10, 5.90, 5.48, 7.78)

GABLE_WIN = (-1.18, 1.18, 5.82, 8.12)

RISER = 0.20
TREAD = 0.30

SHARED_TEXTURES = {
    "plaster": "plaster_coast_hut.png",
    "quay": "stone_harbour_quay.png",
    "timber": "wood_harbour_timber.png",
    "roof": "roof_harbour_corrugated.png",
    "iron": "mat_forged_iron.png",
    "glass": "street_lamp_glass.png",
}

AUTHORED_TEXTURES = ("quay", "timber", "roof")
REUSED_TEXTURES = ("plaster", "iron", "glass")

MATERIAL_DEFS = [
    ("Harbour_Plaster", "plaster", None, 0.88, 0.0),
    ("Harbour_Quay", "quay", None, 0.80, 0.0),
    ("Harbour_Timber", "timber", None, 0.78, 0.0),
    ("Harbour_Roof", "roof", None, 0.52, 0.35),
    ("Harbour_Iron", "iron", None, 0.48, 0.78),
    ("Harbour_Glass", "glass", None, 0.28, 0.0),
]

MAT_BRICK = 0
MAT_QUAY = 1
MAT_TIMBER = 2
MAT_ROOF = 3
MAT_IRON = 4
MAT_GLASS = 5


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, cool: float = 0.0, warm: float = 0.0
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour kept >= 0.62 (linear well above 0.27)."""
    v = max(0.62, min(1.0, v))
    return (
        clamp01(v - cool * 0.040 + warm * 0.028),
        clamp01(v - cool * 0.012 + warm * 0.014),
        clamp01(v + cool * 0.034 - warm * 0.022),
        1.0,
    )


def roof_top_z(y: float) -> float:
    return RIDGE_Z - ROOF_SLOPE * abs(y)


def roof_bot_z(y: float) -> float:
    return roof_top_z(y) - ROOF_THICK


WALL_TOP = roof_bot_z(Y1) - 0.04


def n_steps_to_foot(z_top: float) -> int:
    return max(1, int(round((z_top - FOOT_Z0) / RISER)))


def _fbm_grid(n: int, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    acc = np.zeros((n, n), dtype=np.float32)
    amp, norm = 0.5, 0.0
    cx, cy = fx, fy
    for _ in range(octaves):
        grid = rng.random((cy, cx), dtype=np.float32)
        gx, gy = uu * cx, vv * cy
        x0 = np.floor(gx).astype(np.int32) % cx
        y0 = np.floor(gy).astype(np.int32) % cy
        x1, y1 = (x0 + 1) % cx, (y0 + 1) % cy
        tx, ty = gx - np.floor(gx), gy - np.floor(gy)
        sx = tx * tx * (3.0 - 2.0 * tx)
        sy = ty * ty * (3.0 - 2.0 * ty)
        a, b = grid[y0, x0], grid[y0, x1]
        c, d = grid[y1, x0], grid[y1, x1]
        val = (a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy
        acc += amp * val
        norm += amp
        amp *= 0.5
        cx *= 2
        cy *= 2
    return acc / max(norm, 1e-6)


def _save_png_atomic(path: str, rgb_srgb: np.ndarray) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb_srgb.shape
    rgb = np.clip(rgb_srgb, 0.0, 1.0).astype(np.float32)
    luma = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb
    tmp = path + f".tmp.{os.getpid()}.png"
    img = bpy.data.images.new(os.path.basename(path) + "_gen", w, h, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.file_format = "PNG"
    img.filepath_raw = tmp
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp, path)
    print(
        f"wrote {path} (luma sRGB [{float(luma.min()):.3f}, {float(luma.max()):.3f}])"
    )


def _paint_brick() -> np.ndarray:
    """Bold, calm stylized travel-poster harbour brick (zero high-frequency speckle/aliasing)."""
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    # Larger, clean readable brick courses (4x8 per tile -> stays crisp at 1280x800!)
    cols, rows = 4, 8
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0
    u_shift = (uu + np.where(row % 2 == 1, 0.5 / cols, 0.0)) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    # Gentle, warm kiln variation — restrained so walls read as cohesive terracotta masonry, not noise
    rng = np.random.default_rng(5109)
    tone = rng.uniform(-0.042, 0.046, size=(rows, cols)).astype(np.float32)
    warm = rng.uniform(-0.018, 0.020, size=(rows, cols)).astype(np.float32)
    tmap = tone[row, col]
    wmap = warm[row, col]

    # Clean, narrow, softly-blended mortar joints (no harsh white checkerboard grid)
    mortar_u = np.minimum(u_loc, 1.0 - u_loc)
    mortar_v = np.minimum(v_loc, 1.0 - v_loc)
    mortar = np.minimum(mortar_u / 0.045, mortar_v / 0.068)
    mortar = np.clip(mortar, 0.0, 1.0)
    mortar = mortar * mortar * (3.0 - 2.0 * mortar)

    macro = _fbm_grid(n, 3, 3, 3, 5103)
    clay = _fbm_grid(n, 6, 8, 3, 5105)
    salt = _fbm_grid(n, 4, 4, 2, 5107)

    # Warm sunlit coastal harbour terracotta brick & soft warm sand-lime mortar
    brick = np.array(hex_srgb(0xA45842), dtype=np.float32)
    grout = np.array(hex_srgb(0xBDA88E), dtype=np.float32)
    shade = 0.90 + 0.12 * (clay - 0.5) + 0.12 * (macro - 0.5) + tmap
    body = brick[None, None, :] * shade[:, :, None]
    body[:, :, 0] += wmap
    body[:, :, 1] += 0.35 * wmap
    body[:, :, 2] -= 0.25 * wmap
    # Subtle soft bevel darkening near brick edge
    edge = np.clip(1.0 - mortar, 0.0, 1.0)
    body *= (1.0 - 0.07 * edge)[:, :, None]

    # Soft salt-misted coastal patina in broad patches
    salt_w = np.clip((salt - 0.58) / 0.42, 0.0, 1.0) * 0.12
    salt_col = np.array(hex_srgb(0xC9B49B), dtype=np.float32)
    body = body * (1.0 - salt_w)[:, :, None] + salt_col[None, None, :] * salt_w[:, :, None]

    mix = (0.30 + 0.70 * mortar)[:, :, None]
    rgb = grout[None, None, :] * (0.95 + 0.08 * macro)[:, :, None] * (1.0 - mix) + body * mix
    damp = np.clip((0.18 - vv) / 0.18, 0.0, 1.0) * 0.08
    rgb *= (1.0 - damp)[:, :, None]
    return np.clip(rgb, 0.22, 0.84)


def _paint_quay() -> np.ndarray:
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    cols, rows = 4, 6
    row = np.floor(vv * rows).astype(np.int32) % rows
    v_loc = (vv * rows) % 1.0
    u_shift = (uu + np.where(row % 2 == 1, 0.5 / cols, 0.0)) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0
    rng = np.random.default_rng(5201)
    tone = rng.uniform(-0.080, 0.090, size=(rows, cols)).astype(np.float32)
    warm = rng.uniform(-0.040, 0.045, size=(rows, cols)).astype(np.float32)
    tmap = tone[row, col]
    wmap = warm[row, col]
    joint_u = np.minimum(u_loc, 1.0 - u_loc)
    joint_v = np.minimum(v_loc, 1.0 - v_loc)
    joint = np.minimum(joint_u / 0.058, joint_v / 0.070)
    joint = np.clip(joint, 0.0, 1.0)
    joint = joint * joint * (3.0 - 2.0 * joint)
    grain = _fbm_grid(n, 8, 10, 4, 5202)
    pit = _fbm_grid(n, 18, 18, 3, 5203)
    wear = _fbm_grid(n, 4, 5, 3, 5204)
    stone = np.array(hex_srgb(0x8A8478), dtype=np.float32)
    grout = np.array((0.52, 0.48, 0.42), dtype=np.float32)
    shade = 0.76 + 0.30 * grain + 0.12 * (pit - 0.5) + 0.10 * (wear - 0.5) + tmap
    body = stone[None, None, :] * shade[:, :, None]
    body[:, :, 0] += wmap
    body[:, :, 2] -= 0.40 * wmap
    mix = joint[:, :, None]
    rgb = grout[None, None, :] * (0.92 + 0.10 * wear)[:, :, None] * (1.0 - mix) + body * mix
    damp = 0.10 * np.clip((0.28 - vv) / 0.28, 0.0, 1.0)
    rgb *= (1.0 - damp)[:, :, None]
    rgb[:, :, 2] += 0.022 * damp
    return np.clip(rgb, 0.20, 0.86)


def _paint_timber() -> np.ndarray:
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    planks = 6
    plank = np.floor(uu * planks).astype(np.int32) % planks
    u_loc = (uu * planks) % 1.0
    rng = np.random.default_rng(5301)
    tone = rng.uniform(-0.070, 0.075, size=planks).astype(np.float32)
    silver = rng.uniform(0.0, 0.12, size=planks).astype(np.float32)
    shift = rng.uniform(0.0, 1.0, size=planks).astype(np.float32)
    tmap = tone[plank]
    smap = silver[plank]
    v_s = (vv + shift[plank]) % 1.0
    seam = np.minimum(u_loc, 1.0 - u_loc)
    seam_t = np.clip(seam / 0.062, 0.0, 1.0)
    seam_shade = 0.62 + 0.38 * (seam_t * seam_t * (3.0 - 2.0 * seam_t))
    crown = 0.92 + 0.12 * np.sin(u_loc * math.pi)
    grain = _fbm_grid(n, 22, 4, 4, 5302)
    fine = _fbm_grid(n, 48, 7, 2, 5303)
    fibre = 0.90 + 0.20 * grain + 0.08 * (fine - 0.5)
    knot_u = u_loc - (0.34 + 0.22 * shift[plank])
    knot_v = ((v_s * 1.7 + 0.18 * plank) % 1.0) - 0.50
    knot = np.exp(-(knot_u * knot_u) / 0.012 - (knot_v * knot_v) / 0.005)
    knot2_u = u_loc - 0.62
    knot2_v = ((v_s * 2.3 + 0.41) % 1.0) - 0.48
    knot2 = np.exp(-(knot2_u * knot2_u) / 0.008 - (knot2_v * knot2_v) / 0.003)
    base = np.array(hex_srgb(0x8A6238), dtype=np.float32)
    shade = seam_shade * crown * fibre + tmap
    rgb = base[None, None, :] * shade[:, :, None] * 1.06
    rgb *= (1.0 - 0.22 * knot - 0.14 * knot2)[:, :, None]
    rgb[:, :, 0] += 0.04 * smap
    rgb[:, :, 1] += 0.03 * smap
    rgb[:, :, 2] += 0.05 * smap
    weather = _fbm_grid(n, 5, 8, 3, 5304)
    rgb *= (0.94 + 0.10 * weather)[:, :, None]
    return np.clip(rgb, 0.20, 0.84)


def _paint_roof() -> np.ndarray:
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    ridges = 10
    phase = (uu * ridges) % 1.0
    wave = 0.5 + 0.5 * np.cos((phase - 0.5) * 2.0 * math.pi)
    corr = 0.72 + 0.36 * wave
    seam = np.exp(-((np.minimum(phase, 1.0 - phase) / 0.050) ** 2))
    weather = _fbm_grid(n, 5, 7, 3, 5401)
    streak = _fbm_grid(n, 3, 16, 3, 5402)
    rust = _fbm_grid(n, 8, 6, 2, 5403)
    base = np.array(hex_srgb(0x6E767C), dtype=np.float32)
    shade = corr * (0.90 + 0.12 * weather + 0.08 * (streak - 0.5))
    rgb = base[None, None, :] * shade[:, :, None]
    rgb *= (1.0 - 0.12 * seam)[:, :, None]
    rgb[:, :, 2] += 0.016
    rust_m = np.clip((rust - 0.62) / 0.38, 0.0, 1.0) * 0.10
    rgb[:, :, 0] += 0.045 * rust_m
    rgb[:, :, 1] += 0.012 * rust_m
    rgb[:, :, 2] -= 0.020 * rust_m
    drip = 0.06 * np.clip((vv - 0.78) / 0.22, 0.0, 1.0) * streak
    rgb *= (1.0 - drip)[:, :, None]
    return np.clip(rgb, 0.20, 0.82)


def generate_textures() -> None:
    painters = {
        "quay": _paint_quay,
        "timber": _paint_timber,
        "roof": _paint_roof,
    }
    # Reuse finished quay/timber/roof maps if present, and load plaster/iron/glass read-only.
    for key in AUTHORED_TEXTURES:
        path = os.path.join(TEX_DIR, SHARED_TEXTURES[key])
        if os.path.isfile(path) and "--regen-tex" not in sys.argv:
            print(f"reuse {path}")
            continue
        _save_png_atomic(path, painters[key]())
    for key in REUSED_TEXTURES:
        path = os.path.join(TEX_DIR, SHARED_TEXTURES[key])
        if not os.path.isfile(path):
            raise FileNotFoundError(f"missing reused texture {path}")
        print(f"reuse read-only {path}")


def make_materials() -> list[bpy.types.Material]:
    images: dict[str, bpy.types.Image] = {}
    for key, fname in SHARED_TEXTURES.items():
        path = os.path.join(TEX_DIR, fname)
        img = bpy.data.images.load(path, check_existing=True)
        img.name = fname
        images[key] = img

    mats: list[bpy.types.Material] = []
    for mname, tkey, _tint, rough, metal in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = images[tkey]
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"
        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    vol6 = 0.0
    for f in faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        p0 = verts[0].co
        for k in range(1, len(verts) - 1):
            vol6 += p0.dot(verts[k].co.cross(verts[k + 1].co))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()
    for f in faces:
        f.normal_update()


def _world_uv(p: Vector, n: Vector, mat_idx: int, wood_grain: str = "z") -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_BRICK:
        if az >= ax and az >= ay:
            return (p.x / 3.40, p.y / 3.40)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 3.40, p.z / 3.40)
    if mat_idx == MAT_QUAY:
        if az >= ax and az >= ay:
            return (p.x / 2.20, p.y / 2.20)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 2.20, p.z / 1.92)
    if mat_idx in (MAT_TIMBER, MAT_IRON):
        scale_u, scale_v = (0.95, 1.55) if mat_idx == MAT_TIMBER else (1.10, 1.10)
        if wood_grain == "x":
            if az >= ay:
                return (p.y / scale_u, p.x / scale_v)
            return (p.z / scale_u, p.x / scale_v)
        if wood_grain == "y":
            if az >= ax:
                return (p.x / scale_u, p.y / scale_v)
            return (p.z / scale_u, p.y / scale_v)
        if az >= ax and az >= ay:
            return (p.x / scale_u, p.y / scale_v)
        horiz = p.x if ay >= ax else p.y
        return (horiz / scale_u, p.z / scale_v)
    if mat_idx == MAT_ROOF:
        slope_s = abs(p.y) / max(0.20, math.cos(math.atan(ROOF_SLOPE)))
        return (p.x / 2.20, slope_s / 2.20)
    if abs(n.y) >= abs(n.x):
        return (p.x * 0.35 + 0.5, p.z * 0.35)
    return (p.y * 0.35 + 0.5, p.z * 0.35)


def _shade_col(
    p: Vector,
    n: Vector,
    z_lo: float,
    z_hi: float,
    ao_min: float,
    ao_max: float,
    cool: float = 0.0,
    warm: float = 0.0,
) -> tuple[float, float, float, float]:
    span = max(0.05, z_hi - z_lo)
    t = clamp01((p.z - z_lo) / span)
    v = ao_min + (ao_max - ao_min) * (0.30 + 0.70 * t)
    if p.z < 0.15:
        v = max(0.64, v - 0.10)
        cool += 0.32
    if n.z < -0.35:
        v = max(0.66, v - 0.08)
        cool += 0.40
    elif n.z > 0.45:
        v = min(1.0, v + 0.03)
    if p.z > 9.6:
        cool += 0.12
        v = max(0.70, v - 0.03)
    return ao_col(v, cool=cool, warm=warm)


def _build_closed_shell(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts_co: list[Vector],
    face_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]],
    ao_min: float = 0.76,
    ao_max: float = 0.99,
    z_lo: float = 0.0,
    z_hi: float = 13.4,
    cool: float = 0.0,
    warm: float = 0.0,
    wood_grain: str = "z",
) -> list[bmesh.types.BMFace]:
    bverts = [bm.verts.new(co) for co in verts_co]
    faces: list[bmesh.types.BMFace] = []
    face_meta = []
    for idxs, mat_idx, exp_uvs in face_specs:
        f = bm.faces.new([bverts[i] for i in idxs])
        f.material_index = mat_idx
        f.smooth = True
        faces.append(f)
        face_meta.append((mat_idx, exp_uvs, idxs))
    _ensure_shell_outward(faces)
    for f, (mat_idx, exp_uvs, orig_idxs) in zip(faces, face_meta):
        n = f.normal
        uv_by_v = None
        if exp_uvs is not None:
            uv_by_v = {bverts[vi]: uv_pt for vi, uv_pt in zip(orig_idxs, exp_uvs)}
        for loop in f.loops:
            p = loop.vert.co
            if uv_by_v is not None:
                loop[uv_layer].uv = uv_by_v[loop.vert]
            else:
                loop[uv_layer].uv = _world_uv(p, n, mat_idx, wood_grain=wood_grain)
            loop[col_layer] = _shade_col(
                p, n, z_lo, z_hi, ao_min, ao_max, cool=cool, warm=warm
            )
    return faces


def _guess_grain(dx: float, dy: float, dz: float) -> str:
    if dx >= dy and dx >= dz:
        return "x"
    if dy >= dx and dy >= dz:
        return "y"
    return "z"


def add_box(
    bm,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 0.99,
    cool: float = 0.0,
    warm: float = 0.0,
    wood_grain: str | None = None,
) -> None:
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if z1 < z0:
        z0, z1 = z1, z0
    if (x1 - x0) < 1e-4 or (y1 - y0) < 1e-4 or (z1 - z0) < 1e-4:
        return
    grain = wood_grain or _guess_grain(x1 - x0, y1 - y0, z1 - z0)
    co = [
        Vector((x0, y0, z0)),
        Vector((x1, y0, z0)),
        Vector((x1, y1, z0)),
        Vector((x0, y1, z0)),
        Vector((x0, y0, z1)),
        Vector((x1, y0, z1)),
        Vector((x1, y1, z1)),
        Vector((x0, y1, z1)),
    ]
    specs = [
        ([0, 3, 2, 1], mat_idx, None),
        ([4, 5, 6, 7], mat_idx, None),
        ([0, 1, 5, 4], mat_idx, None),
        ([2, 3, 7, 6], mat_idx, None),
        ([3, 0, 4, 7], mat_idx, None),
        ([1, 2, 6, 5], mat_idx, None),
    ]
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        co,
        specs,
        ao_min=ao_min,
        ao_max=ao_max,
        z_lo=z0,
        z_hi=z1,
        cool=cool,
        warm=warm,
        wood_grain=grain,
    )


def add_frustum_z(
    bm,
    uv_layer,
    col_layer,
    x0_top: float,
    x1_top: float,
    y0_top: float,
    y1_top: float,
    x0_bot: float,
    x1_bot: float,
    y0_bot: float,
    y1_bot: float,
    z_bot: float,
    z_top: float,
    mat_idx: int,
    ao_min: float = 0.70,
    ao_max: float = 0.92,
    cool: float = 0.35,
) -> None:
    co = [
        Vector((x0_bot, y0_bot, z_bot)),
        Vector((x1_bot, y0_bot, z_bot)),
        Vector((x1_bot, y1_bot, z_bot)),
        Vector((x0_bot, y1_bot, z_bot)),
        Vector((x0_top, y0_top, z_top)),
        Vector((x1_top, y0_top, z_top)),
        Vector((x1_top, y1_top, z_top)),
        Vector((x0_top, y1_top, z_top)),
    ]
    specs = [
        ([0, 3, 2, 1], mat_idx, None),
        ([4, 5, 6, 7], mat_idx, None),
        ([0, 1, 5, 4], mat_idx, None),
        ([2, 3, 7, 6], mat_idx, None),
        ([3, 0, 4, 7], mat_idx, None),
        ([1, 2, 6, 5], mat_idx, None),
    ]
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        co,
        specs,
        ao_min=ao_min,
        ao_max=ao_max,
        z_lo=z_bot,
        z_hi=z_top,
        cool=cool,
    )


def add_cylinder(
    bm,
    uv,
    col,
    axis: str,
    a0: float,
    a1: float,
    c0: float,
    c1: float,
    radius: float,
    mat_idx: int,
    segs: int = 8,
) -> None:
    co: list[Vector] = []
    for a in (a0, a1):
        for i in range(segs):
            th = i * math.tau / segs
            p, q = radius * math.cos(th), radius * math.sin(th)
            if axis == "x":
                co.append(Vector((a, c0 + p, c1 + q)))
            elif axis == "y":
                co.append(Vector((c0 + p, a, c1 + q)))
            else:
                co.append(Vector((c0 + p, c1 + q, a)))
    specs: list[tuple[list[int], int, list[tuple[float, float]] | None]] = [
        (list(range(segs - 1, -1, -1)), mat_idx, None),
        (list(range(segs, 2 * segs)), mat_idx, None),
    ]
    for i in range(segs):
        j = (i + 1) % segs
        specs.append(([i, j, segs + j, segs + i], mat_idx, None))
    grain = axis if axis in ("x", "y") else "z"
    _build_closed_shell(
        bm, uv, col, co, specs, ao_min=0.74, ao_max=0.96, wood_grain=grain, cool=0.10
    )


def add_wall_box(
    bm,
    uv,
    col,
    axis: str,
    outer: float,
    sign: float,
    ua: float,
    ub: float,
    d_in: float,
    d_out: float,
    za: float,
    zb: float,
    mat: int,
    grain: str,
    ao_min: float = 0.78,
    ao_max: float = 0.99,
    cool: float = 0.0,
    warm: float = 0.0,
) -> None:
    if sign > 0:
        da, db = outer - d_in, outer + d_out
    else:
        da, db = outer - d_out, outer + d_in
    if da > db:
        da, db = db, da
    if axis == "y":
        add_box(
            bm, uv, col, ua, ub, da, db, za, zb, mat,
            ao_min=ao_min, ao_max=ao_max, cool=cool, warm=warm, wood_grain=grain,
        )
    else:
        add_box(
            bm, uv, col, da, db, ua, ub, za, zb, mat,
            ao_min=ao_min, ao_max=ao_max, cool=cool, warm=warm, wood_grain=grain,
        )


def _cell_hits_hole(x0, x1, z0, z1, holes) -> bool:
    cx = 0.5 * (x0 + x1)
    cz = 0.5 * (z0 + z1)
    for hx0, hx1, hz0, hz1 in holes:
        if hx0 < cx < hx1 and hz0 < cz < hz1:
            return True
    return False


def add_wall_with_holes(
    bm,
    uv,
    col,
    axis: str,
    outer: float,
    inner: float,
    u0: float,
    u1: float,
    z0: float,
    z1: float,
    holes: list[tuple[float, float, float, float]],
    mat_idx: int,
) -> None:
    us = {u0, u1}
    zs = {z0, z1}
    for hx0, hx1, hz0, hz1 in holes:
        us.add(max(u0, min(u1, hx0)))
        us.add(max(u0, min(u1, hx1)))
        zs.add(max(z0, min(z1, hz0)))
        zs.add(max(z0, min(z1, hz1)))
    u_cuts = sorted(us)
    z_cuts = sorted(zs)
    y_a, y_b = (inner, outer) if outer > inner else (outer, inner)
    for i in range(len(u_cuts) - 1):
        for j in range(len(z_cuts) - 1):
            ua, ub = u_cuts[i], u_cuts[i + 1]
            za, zb = z_cuts[j], z_cuts[j + 1]
            if _cell_hits_hole(ua, ub, za, zb, holes):
                continue
            if axis == "y":
                add_box(bm, uv, col, ua, ub, y_a, y_b, za, zb, mat_idx, warm=0.12)
            else:
                add_box(bm, uv, col, y_a, y_b, ua, ub, za, zb, mat_idx, warm=0.10)


def add_window(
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
) -> None:
    frame = 0.09
    recess = 0.22
    glass_in = 0.14
    grain_h = "x" if axis == "y" else "y"

    def box_wall(ua, ub, d_in, d_out, za, zb, mat, grain, **kw):
        add_wall_box(
            bm, uv, col, axis, outer, sign, ua, ub, d_in, d_out, za, zb, mat, grain, **kw
        )

    box_wall(
        u0 + frame * 0.35, u1 - frame * 0.35, recess, -glass_in,
        z0 + frame * 0.35, z1 - frame * 0.35, MAT_GLASS, "z",
        ao_min=0.86, ao_max=1.0, warm=0.22,
    )
    box_wall(u0, u0 + frame, recess + 0.03, 0.035, z0, z1, MAT_TIMBER, "z", warm=0.16)
    box_wall(u1 - frame, u1, recess + 0.03, 0.035, z0, z1, MAT_TIMBER, "z", warm=0.16)
    box_wall(u0 + frame, u1 - frame, recess + 0.03, 0.035, z1 - frame, z1, MAT_TIMBER, grain_h, warm=0.16)
    box_wall(u0 + frame, u1 - frame, recess + 0.03, 0.035, z0, z0 + frame, MAT_TIMBER, grain_h, warm=0.16)
    umid = 0.5 * (u0 + u1)
    zmid = 0.5 * (z0 + z1)
    muntin = 0.042
    box_wall(umid - muntin, umid + muntin, recess - 0.01, -0.08, z0 + frame, z1 - frame, MAT_TIMBER, "z")
    box_wall(u0 + frame, u1 - frame, recess - 0.01, -0.08, zmid - muntin, zmid + muntin, MAT_TIMBER, grain_h)
    # Third light: extra vertical muntins so the pane reads as a warehouse window.
    u_a = u0 + (u1 - u0) * 0.28
    u_b = u0 + (u1 - u0) * 0.72
    box_wall(u_a - muntin * 0.7, u_a + muntin * 0.7, recess - 0.01, -0.08, z0 + frame, z1 - frame, MAT_TIMBER, "z")
    box_wall(u_b - muntin * 0.7, u_b + muntin * 0.7, recess - 0.01, -0.08, z0 + frame, z1 - frame, MAT_TIMBER, "z")

    # Stone lintel and projecting sill.
    box_wall(u0 - 0.14, u1 + 0.14, 0.02, 0.10, z1, z1 + 0.16, MAT_QUAY, grain_h, cool=0.08)
    box_wall(u0 - 0.12, u1 + 0.12, -0.02, 0.14, z0 - 0.10, z0 + 0.02, MAT_QUAY, grain_h, cool=0.10)

    # Paired shutters, proud of the brick, with battens.
    sh_w = (u1 - u0) * 0.46
    gap = 0.04
    for su0, su1 in ((u0 - gap - sh_w, u0 - gap), (u1 + gap, u1 + gap + sh_w)):
        box_wall(su0, su1, -0.012, 0.055, z0 + 0.02, z1 - 0.02, MAT_TIMBER, "z", warm=0.18)
        for bz in (z0 + 0.16, z1 - 0.28):
            box_wall(su0 + 0.03, su1 - 0.03, -0.048, 0.078, bz, bz + 0.08, MAT_TIMBER, grain_h, warm=0.14)
        box_wall(
            su0 + 0.04, su1 - 0.04, -0.050, 0.072,
            0.5 * (z0 + z1) - 0.035, 0.5 * (z0 + z1) + 0.035,
            MAT_IRON, grain_h,
        )


def add_plank_door(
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
    leaves: int = 1,
) -> None:
    recess = 0.18
    thick = 0.062
    gap = 0.020
    span = u1 - u0
    leaf_w = (span - gap * (leaves + 1)) / leaves
    grain_h = "x" if axis == "y" else "y"

    def box_wall(ua, ub, d_in, d_out, za, zb, mat, grain, **kw):
        add_wall_box(
            bm, uv, col, axis, outer, sign, ua, ub, d_in, d_out, za, zb, mat, grain, **kw
        )

    # Recessed jambs and head so the door sits in a real opening.
    jamb = 0.10
    box_wall(u0 - jamb, u0, 0.02, 0.04, z0, z1 + 0.04, MAT_TIMBER, "z", warm=0.14)
    box_wall(u1, u1 + jamb, 0.02, 0.04, z0, z1 + 0.04, MAT_TIMBER, "z", warm=0.14)
    box_wall(u0 - jamb, u1 + jamb, 0.02, 0.05, z1, z1 + 0.12, MAT_TIMBER, grain_h, warm=0.12)
    box_wall(u0 - 0.06, u1 + 0.06, -0.02, 0.10, z0 - 0.06, z0 + 0.02, MAT_QUAY, grain_h, cool=0.12)
    box_wall(u0 - 0.16, u1 + 0.16, 0.00, 0.11, z1 + 0.12, z1 + 0.28, MAT_QUAY, grain_h, cool=0.08)

    for li in range(leaves):
        la = u0 + gap + li * (leaf_w + gap)
        lb = la + leaf_w
        n_planks = max(4, int(round(leaf_w / 0.38)))
        pw = leaf_w / n_planks
        for pi in range(n_planks):
            pa = la + pi * pw + 0.004
            pb = la + (pi + 1) * pw - 0.004
            box_wall(
                pa, pb, recess + thick, -recess, z0 + 0.03, z1 - 0.03,
                MAT_TIMBER, "z", warm=0.18,
            )
        # Iron straps across each leaf.
        for sz, sh in ((z0 + 0.28, 0.07), (0.5 * (z0 + z1) - 0.035, 0.07), (z1 - 0.38, 0.07)):
            box_wall(la + 0.04, lb - 0.04, recess - 0.01, -recess + thick + 0.03, sz, sz + sh, MAT_IRON, grain_h)
        # Strap bolts.
        for bu in (la + 0.10, lb - 0.10):
            box_wall(bu - 0.025, bu + 0.025, recess - 0.02, -recess + thick + 0.05, z0 + 0.30, z0 + 0.36, MAT_IRON, "z")

        if leaves > 1:
            rail_z = z1 - 0.08
            box_wall(la, lb, recess - 0.02, -recess + thick + 0.04, rail_z, rail_z + 0.05, MAT_IRON, grain_h)
            # Roller over the leaf.
            ru = 0.5 * (la + lb)
            if axis == "y":
                cy = outer + sign * 0.02
                add_cylinder(bm, uv, col, "y", cy - 0.06, cy + 0.06, ru, z1 + 0.04, 0.10, MAT_IRON, segs=6)
            else:
                cx = outer + sign * 0.02
                add_cylinder(bm, uv, col, "x", cx - 0.06, cx + 0.06, ru, z1 + 0.04, 0.10, MAT_IRON, segs=6)
        else:
            # Street door hinge straps and pull.
            hinge_u = la + 0.08
            for hz in (z0 + 0.32, z1 - 0.42):
                box_wall(la + 0.02, la + 0.28, recess - 0.01, -recess + thick + 0.03, hz, hz + 0.06, MAT_IRON, grain_h)
            box_wall(lb - 0.16, lb - 0.08, recess - 0.02, -recess + thick + 0.05, 0.5 * (z0 + z1) - 0.12, 0.5 * (z0 + z1) + 0.12, MAT_IRON, "z")
            _ = hinge_u


def add_stair_flight(
    bm,
    uv,
    col,
    a0: float,
    a1: float,
    b_start: float,
    direction: float,
    z_top: float,
    mat_tread: int,
    n_steps: int,
    along: str = "y",
) -> None:
    """Solid stair treads continuing to FOOT_Z0.

    along='y': a is X span, flight runs in Y.
    along='x': a is Y span, flight runs in X.
    direction is +1 or -1 along the run axis.
    """
    for i in range(n_steps):
        za = z_top - (i + 1) * RISER
        zb = z_top - i * RISER
        b0 = b_start + direction * i * TREAD
        b1 = b_start + direction * (i + 1) * TREAD
        lo, hi = (b0, b1) if b0 < b1 else (b1, b0)
        if along == "y":
            x0, x1, y0, y1 = a0, a1, lo, hi
            grain = "x"
        else:
            x0, x1, y0, y1 = lo, hi, a0, a1
            grain = "y"
        add_box(
            bm, uv, col, x0, x1, y0, y1, FOOT_Z0, zb,
            mat_tread, ao_min=0.70, ao_max=0.96, cool=0.16 if za < 0.0 else 0.0,
            wood_grain=grain,
        )


def add_stair_cheek(
    bm,
    uv,
    col,
    a0: float,
    a1: float,
    b0: float,
    b1: float,
    z_top: float,
    along: str,
) -> None:
    """Solid cheek beside a stair flight, top following the run, base at FOOT_Z0."""
    lo, hi = (b0, b1) if b0 < b1 else (b1, b0)
    z_lo_top = FOOT_Z0 + 0.22
    if along == "y":
        # a is X of the cheek slab; b is Y run. Top falls toward decreasing Y if b1 < b0.
        y_hi, y_lo = (b0, b1) if b0 > b1 else (b1, b0)
        z_at_hi = z_top if b0 > b1 else z_lo_top
        z_at_lo = z_lo_top if b0 > b1 else z_top
        co = [
            Vector((a0, y_lo, FOOT_Z0)),
            Vector((a1, y_lo, FOOT_Z0)),
            Vector((a1, y_hi, FOOT_Z0)),
            Vector((a0, y_hi, FOOT_Z0)),
            Vector((a0, y_lo, z_at_lo)),
            Vector((a1, y_lo, z_at_lo)),
            Vector((a1, y_hi, z_at_hi)),
            Vector((a0, y_hi, z_at_hi)),
        ]
    else:
        x_lo, x_hi = lo, hi
        z_at_lo = z_top if b0 < b1 else z_lo_top
        z_at_hi = z_lo_top if b0 < b1 else z_top
        co = [
            Vector((x_lo, a0, FOOT_Z0)),
            Vector((x_hi, a0, FOOT_Z0)),
            Vector((x_hi, a1, FOOT_Z0)),
            Vector((x_lo, a1, FOOT_Z0)),
            Vector((x_lo, a0, z_at_lo)),
            Vector((x_hi, a0, z_at_hi)),
            Vector((x_hi, a1, z_at_hi)),
            Vector((x_lo, a1, z_at_lo)),
        ]
    specs = [
        ([0, 3, 2, 1], MAT_QUAY, None),
        ([4, 5, 6, 7], MAT_QUAY, None),
        ([0, 1, 5, 4], MAT_QUAY, None),
        ([2, 3, 7, 6], MAT_QUAY, None),
        ([3, 0, 4, 7], MAT_QUAY, None),
        ([1, 2, 6, 5], MAT_QUAY, None),
    ]
    _build_closed_shell(
        bm, uv, col, co, specs, ao_min=0.68, ao_max=0.92, z_lo=FOOT_Z0, z_hi=z_top, cool=0.28
    )


def add_gable(bm, uv, col, x_outer: float, x_inner: float) -> None:
    peak = roof_bot_z(0.0) - 0.03
    xa, xb = (x_outer, x_inner) if x_outer < x_inner else (x_inner, x_outer)
    co = [
        Vector((xa, Y0, WALL_TOP)),
        Vector((xa, Y1, WALL_TOP)),
        Vector((xa, 0.0, peak)),
        Vector((xb, Y0, WALL_TOP)),
        Vector((xb, Y1, WALL_TOP)),
        Vector((xb, 0.0, peak)),
    ]
    specs = [
        ([0, 1, 2], MAT_TIMBER, None),
        ([3, 5, 4], MAT_TIMBER, None),
        ([0, 3, 4, 1], MAT_TIMBER, None),
        ([1, 4, 5, 2], MAT_TIMBER, None),
        ([2, 5, 3, 0], MAT_TIMBER, None),
    ]
    _build_closed_shell(
        bm, uv, col, co, specs, ao_min=0.80, ao_max=0.98, z_lo=WALL_TOP, z_hi=peak, warm=0.12, wood_grain="z"
    )


def add_roof_slope(bm, uv, col, y_sign: float) -> None:
    y_eave = y_sign * EAVE_Y
    z_rt = RIDGE_Z
    z_rb = RIDGE_Z - ROOF_THICK
    z_et = EAVE_Z
    z_eb = EAVE_Z - ROOF_THICK
    co = [
        Vector((ROOF_X0, 0.0, z_rb)),
        Vector((ROOF_X1, 0.0, z_rb)),
        Vector((ROOF_X1, y_eave, z_eb)),
        Vector((ROOF_X0, y_eave, z_eb)),
        Vector((ROOF_X0, 0.0, z_rt)),
        Vector((ROOF_X1, 0.0, z_rt)),
        Vector((ROOF_X1, y_eave, z_et)),
        Vector((ROOF_X0, y_eave, z_et)),
    ]
    specs = [
        ([0, 3, 2, 1], MAT_TIMBER, None),
        ([4, 5, 6, 7], MAT_ROOF, None),
        ([0, 1, 5, 4], MAT_ROOF, None),
        ([2, 3, 7, 6], MAT_ROOF, None),
        ([3, 0, 4, 7], MAT_ROOF, None),
        ([1, 2, 6, 5], MAT_ROOF, None),
    ]
    _build_closed_shell(
        bm, uv, col, co, specs, ao_min=0.82, ao_max=1.0, z_lo=z_eb, z_hi=z_rt, cool=0.22
    )


def add_corrugation(bm, uv, col) -> None:
    pitch = 0.28
    amp = 0.038
    x = ROOF_X0 + 0.04
    segs = 1
    while x + pitch <= ROOF_X1 - 0.02:
        xm = x + 0.5 * pitch
        x1 = x + pitch
        for y_sign in (-1.0, 1.0):
            for s in range(segs):
                t0 = s / segs
                t1 = (s + 1) / segs
                y0 = y_sign * EAVE_Y * t0
                y1 = y_sign * EAVE_Y * t1
                z0 = roof_top_z(y0)
                z1 = roof_top_z(y1)
                co = [
                    Vector((x, y0, z0 + 0.004)),
                    Vector((x1, y0, z0 + 0.004)),
                    Vector((x1, y1, z1 + 0.004)),
                    Vector((x, y1, z1 + 0.004)),
                    Vector((xm, y0, z0 + amp)),
                    Vector((xm, y1, z1 + amp)),
                ]
                specs = [
                    ([0, 1, 4], MAT_ROOF, None),
                    ([3, 5, 2], MAT_ROOF, None),
                    ([0, 4, 5, 3], MAT_ROOF, None),
                    ([4, 1, 2, 5], MAT_ROOF, None),
                    ([0, 3, 2, 1], MAT_ROOF, None),
                ]
                _build_closed_shell(
                    bm, uv, col, co, specs,
                    ao_min=0.84, ao_max=1.0, z_lo=min(z0, z1), z_hi=max(z0, z1) + amp,
                    cool=0.18,
                )
        x += pitch


def add_quoins(bm, uv, col) -> None:
    quoin_h = 0.74
    z = PLINTH_TOP + 0.04
    qi = 0
    while z + 0.30 < WALL_TOP - 0.06:
        long = qi % 2 == 0
        lx = 0.62 if long else 0.40
        ly = 0.40 if long else 0.62
        z1 = min(z + quoin_h - 0.03, WALL_TOP - 0.04)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                qx0 = X0 - 0.07 if sx < 0 else X1 - lx + 0.07
                qx1 = qx0 + lx
                qy0 = Y0 - 0.07 if sy < 0 else Y1 - ly + 0.07
                qy1 = qy0 + ly
                add_box(
                    bm, uv, col, qx0, qx1, qy0, qy1, z, z1, MAT_QUAY,
                    ao_min=0.74 if long else 0.70, ao_max=0.96, cool=0.10,
                )
        z += quoin_h
        qi += 1


def add_iron_ties(bm, uv, col) -> None:
    plates = [
        ("y", Y1, 1.0, -7.35, 3.55),
        ("y", Y1, 1.0, 7.35, 3.55),
        ("y", Y1, 1.0, -1.85, 9.15),
        ("y", Y1, 1.0, 1.85, 9.15),
        ("y", Y0, -1.0, -7.35, 3.55),
        ("y", Y0, -1.0, 7.35, 3.55),
        ("y", Y0, -1.0, -7.35, 8.55),
        ("y", Y0, -1.0, 7.35, 8.55),
        ("x", X0, -1.0, -3.55, 3.55),
        ("x", X0, -1.0, 3.55, 3.55),
        ("x", X0, -1.0, -3.55, 8.55),
        ("x", X0, -1.0, 3.55, 8.55),
        ("x", X1, 1.0, -3.55, 3.55),
        ("x", X1, 1.0, 3.55, 3.55),
        ("x", X1, 1.0, -3.55, 8.55),
        ("x", X1, 1.0, 3.55, 8.55),
    ]
    for axis, outer, sign, u, z in plates:
        add_wall_box(
            bm, uv, col, axis, outer, sign,
            u - 0.12, u + 0.12, -0.01, 0.055, z - 0.12, z + 0.12, MAT_IRON, "z",
        )


def add_bargeboards(bm, uv, col) -> None:
    thick = 0.09
    drop = 0.05
    for x_outer, sign in ((ROOF_X0, -1.0), (ROOF_X1, 1.0)):
        xa = x_outer if sign < 0 else x_outer - thick
        xb = x_outer + thick if sign < 0 else x_outer
        for y_sign in (-1.0, 1.0):
            y_eave = y_sign * EAVE_Y
            z_rt = RIDGE_Z - drop
            z_rb = RIDGE_Z - ROOF_THICK - drop
            z_et = EAVE_Z - drop
            z_eb = EAVE_Z - ROOF_THICK - drop
            co = [
                Vector((xa, 0.0, z_rb)),
                Vector((xb, 0.0, z_rb)),
                Vector((xb, y_eave, z_eb)),
                Vector((xa, y_eave, z_eb)),
                Vector((xa, 0.0, z_rt)),
                Vector((xb, 0.0, z_rt)),
                Vector((xb, y_eave, z_et)),
                Vector((xa, y_eave, z_et)),
            ]
            specs = [
                ([0, 3, 2, 1], MAT_TIMBER, None),
                ([4, 5, 6, 7], MAT_TIMBER, None),
                ([0, 1, 5, 4], MAT_TIMBER, None),
                ([2, 3, 7, 6], MAT_TIMBER, None),
                ([3, 0, 4, 7], MAT_TIMBER, None),
                ([1, 2, 6, 5], MAT_TIMBER, None),
            ]
            _build_closed_shell(
                bm, uv, col, co, specs, ao_min=0.78, ao_max=0.98, warm=0.12, wood_grain="y"
            )


def add_rafters(bm, uv, col) -> None:
    xs = []
    x = X0 + 0.55
    while x <= X1 - 0.45:
        xs.append(x)
        x += 1.35
    for x in xs:
        for y_sign in (-1.0, 1.0):
            y_wall = y_sign * (Y1 - 0.04)
            y_eave = y_sign * (EAVE_Y - 0.04)
            z_wall = roof_bot_z(y_wall) - 0.04
            z_eave = roof_bot_z(y_eave) - 0.04
            hw = 0.070
            ht = 0.18
            ya, yb = (y_wall, y_eave) if y_wall < y_eave else (y_eave, y_wall)
            z_a = z_wall if ya == y_wall else z_eave
            z_b = z_eave if yb == y_eave else z_wall
            co = [
                Vector((x - hw, ya, z_a - ht)),
                Vector((x + hw, ya, z_a - ht)),
                Vector((x + hw, yb, z_b - ht)),
                Vector((x - hw, yb, z_b - ht)),
                Vector((x - hw, ya, z_a)),
                Vector((x + hw, ya, z_a)),
                Vector((x + hw, yb, z_b)),
                Vector((x - hw, yb, z_b)),
            ]
            specs = [
                ([0, 3, 2, 1], MAT_TIMBER, None),
                ([4, 5, 6, 7], MAT_TIMBER, None),
                ([0, 1, 5, 4], MAT_TIMBER, None),
                ([2, 3, 7, 6], MAT_TIMBER, None),
                ([3, 0, 4, 7], MAT_TIMBER, None),
                ([1, 2, 6, 5], MAT_TIMBER, None),
            ]
            _build_closed_shell(
                bm, uv, col, co, specs, ao_min=0.74, ao_max=0.96, warm=0.14, wood_grain="y"
            )


def add_gutters_and_ridge(bm, uv, col) -> None:
    # Iron gutters along both eaves.
    for y_sign in (-1.0, 1.0):
        y_eave = y_sign * EAVE_Y
        y0 = y_eave + y_sign * 0.01
        y1 = y_eave + y_sign * 0.20
        add_box(
            bm, uv, col, ROOF_X0 + 0.04, ROOF_X1 - 0.04, y0, y1,
            EAVE_Z - ROOF_THICK - 0.22, EAVE_Z - ROOF_THICK - 0.04,
            MAT_IRON, wood_grain="x", cool=0.12,
        )
    # Ridge cap, kept on the 13.40 m silhouette.
    add_box(
        bm, uv, col, ROOF_X0 - 0.02, ROOF_X1 + 0.02, -0.18, 0.18,
        RIDGE_Z - 0.02, RIDGE_Z + 0.028, MAT_IRON, wood_grain="x", cool=0.08,
    )
    add_box(
        bm, uv, col, ROOF_X0 - 0.02, ROOF_X1 + 0.02, -0.09, 0.09,
        RIDGE_Z + 0.020, RIDGE_Z + 0.040, MAT_ROOF, cool=0.06,
    )


def add_dock_fenders(bm, uv, col) -> None:
    # Worn timber fenders along the dock lip.
    n = 8
    span = DOCK_X1 - DOCK_X0 - 0.40
    for i in range(n):
        xa = DOCK_X0 + 0.20 + i * span / n
        xb = xa + span / n - 0.10
        add_box(
            bm, uv, col, xa, xb, DOCK_Y1 - 0.02, DOCK_Y1 + 0.10,
            DOCK_Z - 0.42, DOCK_Z - 0.04, MAT_TIMBER, warm=0.10, wood_grain="x",
            ao_min=0.70, ao_max=0.92,
        )
        add_box(
            bm, uv, col, xa + 0.04, xb - 0.04, DOCK_Y1 + 0.08, DOCK_Y1 + 0.14,
            DOCK_Z - 0.36, DOCK_Z - 0.10, MAT_IRON, wood_grain="x",
        )
    # Bollard stubs on the dock lip.
    for bx in (-5.40, -1.80, 1.80, 5.40):
        add_cylinder(bm, uv, col, "z", DOCK_Z - 0.02, DOCK_Z + 0.38, bx, DOCK_Y1 - 0.22, 0.12, MAT_IRON, segs=6)
        add_cylinder(bm, uv, col, "z", DOCK_Z + 0.34, DOCK_Z + 0.46, bx, DOCK_Y1 - 0.22, 0.15, MAT_IRON, segs=6)


def add_plinth_chamfer(bm, uv, col) -> None:
    px0, px1 = X0 - PLINTH_OUT, X1 + PLINTH_OUT
    py0, py1 = Y0 - PLINTH_OUT, Y1 + PLINTH_OUT
    cap0, cap1 = PLINTH_TOP - 0.10, PLINTH_TOP + 0.02
    # Chamfered water-table cap, street door kept open.
    add_frustum_z(
        bm, uv, col,
        px0 + 0.04, STREET_X0 - 0.04, py0 + 0.04, YI0,
        px0 - 0.02, STREET_X0, py0 - 0.02, YI0,
        cap0, cap1, MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.16,
    )
    add_frustum_z(
        bm, uv, col,
        STREET_X1 + 0.04, px1 - 0.04, py0 + 0.04, YI0,
        STREET_X1, px1 + 0.02, py0 - 0.02, YI0,
        cap0, cap1, MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.16,
    )
    add_frustum_z(
        bm, uv, col,
        px0 + 0.04, XI0, YI0, YI1,
        px0 - 0.02, XI0, YI0, YI1,
        cap0, cap1, MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.16,
    )
    add_frustum_z(
        bm, uv, col,
        XI1, px1 - 0.04, YI0, YI1,
        XI1, px1 + 0.02, YI0, YI1,
        cap0, cap1, MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.16,
    )
    add_frustum_z(
        bm, uv, col,
        px0 + 0.04, px1 - 0.04, YI1, py1 - 0.04,
        px0 - 0.02, px1 + 0.02, YI1, py1 + 0.02,
        cap0, cap1, MAT_QUAY, ao_min=0.74, ao_max=0.96, cool=0.16,
    )


def build_warehouse(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    px0, px1 = X0 - PLINTH_OUT, X1 + PLINTH_OUT
    py0, py1 = Y0 - PLINTH_OUT, Y1 + PLINTH_OUT

    # Buried battered quay-stone plinth, closed at FOOT_Z0.
    add_frustum_z(
        bm, uv, col,
        px0, px1, py0, py1,
        px0 - 0.16, px1 + 0.16, py0 - 0.16, py1 + 0.16,
        FOOT_Z0, 0.0, MAT_QUAY,
    )
    # Visible water table. Street door cuts the -Y plinth; quay face stays continuous.
    add_box(bm, uv, col, px0, STREET_X0, py0, YI0, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20)
    add_box(bm, uv, col, STREET_X1, px1, py0, YI0, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20)
    add_box(bm, uv, col, px0, XI0, YI0, YI1, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20)
    add_box(bm, uv, col, XI1, px1, YI0, YI1, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20)
    add_box(bm, uv, col, px0, px1, YI1, py1, 0.0, PLINTH_TOP, MAT_QUAY, cool=0.20)
    add_plinth_chamfer(bm, uv, col)

    # Four brick walls with recessed openings.
    add_wall_with_holes(
        bm, uv, col, "y", Y1, YI1, X0, X1, PLINTH_TOP, WALL_TOP,
        [
            (CARGO_L[0], CARGO_L[1], CARGO_Z0, CARGO_Z1),
            (CARGO_R[0], CARGO_R[1], CARGO_Z0, CARGO_Z1),
            (QUAY_WIN[0], QUAY_WIN[1], QUAY_WIN[2], QUAY_WIN[3]),
        ],
        MAT_BRICK,
    )
    add_wall_with_holes(
        bm, uv, col, "y", Y0, YI0, X0, X1, PLINTH_TOP, WALL_TOP,
        [
            (STREET_X0, STREET_X1, STREET_Z0, STREET_Z1),
            STREET_WIN_L,
            STREET_WIN_R,
        ],
        MAT_BRICK,
    )
    add_wall_with_holes(
        bm, uv, col, "x", X0, XI0, YI0, YI1, PLINTH_TOP, WALL_TOP,
        [GABLE_WIN],
        MAT_BRICK,
    )
    add_wall_with_holes(
        bm, uv, col, "x", X1, XI1, YI0, YI1, PLINTH_TOP, WALL_TOP,
        [GABLE_WIN],
        MAT_BRICK,
    )
    add_gable(bm, uv, col, X0, XI0)
    add_gable(bm, uv, col, X1, XI1)
    add_quoins(bm, uv, col)
    add_iron_ties(bm, uv, col)

    # Dressed granite string-course belt separating ground floor & upper loft story
    belt_z0, belt_z1 = 5.04, 5.26
    add_box(bm, uv, col, X0 - 0.09, X1 + 0.09, Y1 - 0.04, Y1 + 0.09, belt_z0, belt_z1, MAT_QUAY, cool=0.10)
    add_box(bm, uv, col, X0 - 0.09, X1 + 0.09, Y0 - 0.09, Y0 + 0.04, belt_z0, belt_z1, MAT_QUAY, cool=0.10)
    add_box(bm, uv, col, X0 - 0.09, X0 + 0.04, Y0 - 0.09, Y1 + 0.09, belt_z0, belt_z1, MAT_QUAY, cool=0.10)
    add_box(bm, uv, col, X1 - 0.04, X1 + 0.09, Y0 - 0.09, Y1 + 0.09, belt_z0, belt_z1, MAT_QUAY, cool=0.10)
    # Timber gable-base fascia beam framing the timber-boarded upper gables
    add_box(bm, uv, col, X0 - 0.10, X0 + 0.04, Y0 - 0.06, Y1 + 0.06, WALL_TOP - 0.18, WALL_TOP + 0.06, MAT_TIMBER, warm=0.14, wood_grain="y")
    add_box(bm, uv, col, X1 - 0.04, X1 + 0.10, Y0 - 0.06, Y1 + 0.06, WALL_TOP - 0.18, WALL_TOP + 0.06, MAT_TIMBER, warm=0.14, wood_grain="y")

    add_window(bm, uv, col, "y", Y1, 1.0, QUAY_WIN[0], QUAY_WIN[1], QUAY_WIN[2], QUAY_WIN[3])
    for hole in (STREET_WIN_L, STREET_WIN_R):
        add_window(bm, uv, col, "y", Y0, -1.0, hole[0], hole[1], hole[2], hole[3])
    add_window(bm, uv, col, "x", X0, -1.0, GABLE_WIN[0], GABLE_WIN[1], GABLE_WIN[2], GABLE_WIN[3])
    add_window(bm, uv, col, "x", X1, 1.0, GABLE_WIN[0], GABLE_WIN[1], GABLE_WIN[2], GABLE_WIN[3])

    add_plank_door(bm, uv, col, "y", Y1, 1.0, CARGO_L[0], CARGO_L[1], CARGO_Z0, CARGO_Z1, leaves=2)
    add_plank_door(bm, uv, col, "y", Y1, 1.0, CARGO_R[0], CARGO_R[1], CARGO_Z0, CARGO_Z1, leaves=2)
    add_plank_door(bm, uv, col, "y", Y0, -1.0, STREET_X0, STREET_X1, STREET_Z0, STREET_Z1, leaves=1)

    # Iron sliding tracks above cargo doors.
    add_box(bm, uv, col, CARGO_L[0] - 0.42, CARGO_L[1] + 0.42, Y1 - 0.05, Y1 + 0.07, CARGO_Z1 + 0.04, CARGO_Z1 + 0.12, MAT_IRON, wood_grain="x")
    add_box(bm, uv, col, CARGO_R[0] - 0.42, CARGO_R[1] + 0.42, Y1 - 0.05, Y1 + 0.07, CARGO_Z1 + 0.04, CARGO_Z1 + 0.12, MAT_IRON, wood_grain="x")

    # Loading dock: timber boards on stone cheeks.
    n_boards = 10
    board_span = DOCK_Y1 - Y1
    for i in range(n_boards):
        ya = Y1 + 0.02 + i * (board_span - 0.04) / n_boards
        yb = Y1 + 0.02 + (i + 1) * (board_span - 0.04) / n_boards - 0.012
        add_box(
            bm, uv, col, DOCK_X0, DOCK_X1, ya, yb, DOCK_Z - DOCK_THICK, DOCK_Z,
            MAT_TIMBER, warm=0.16, wood_grain="x",
            ao_min=0.74 if i in (0, n_boards - 1) else 0.78,
        )
    # Dock substructure down to buried plane.
    add_box(bm, uv, col, DOCK_X0 + 0.08, DOCK_X1 - 0.08, Y1, DOCK_Y1 - 0.06, FOOT_Z0, DOCK_Z - DOCK_THICK, MAT_QUAY, cool=0.30)
    add_frustum_z(
        bm, uv, col,
        DOCK_X0 - 0.18, DOCK_X0 + 0.22, Y1 - 0.04, DOCK_Y1 + 0.08,
        DOCK_X0 - 0.28, DOCK_X0 + 0.28, Y1 - 0.10, DOCK_Y1 + 0.16,
        FOOT_Z0, DOCK_Z - 0.02, MAT_QUAY,
    )
    add_frustum_z(
        bm, uv, col,
        DOCK_X1 - 0.22, DOCK_X1 + 0.18, Y1 - 0.04, DOCK_Y1 + 0.08,
        DOCK_X1 - 0.28, DOCK_X1 + 0.28, Y1 - 0.10, DOCK_Y1 + 0.16,
        FOOT_Z0, DOCK_Z - 0.02, MAT_QUAY,
    )
    add_dock_fenders(bm, uv, col)

    # Quay loading dock stairs with a proper top landing deck (x = -3.80 .. -2.35)
    # flush at DOCK_Z before descending along +X to FOOT_Z0.
    dock_land_x0, dock_land_x1 = -3.80, -2.35
    dock_y_out = DOCK_Y1 + 1.24
    # Solid quay-stone substructure under dock stair landing deck
    add_box(
        bm, uv, col,
        dock_land_x0, dock_land_x1, DOCK_Y1 - 0.04, dock_y_out,
        FOOT_Z0, DOCK_Z - DOCK_THICK, MAT_QUAY, cool=0.28,
    )
    # Weathered timber landing deck boards flush with main loading dock
    for bi in range(4):
        ya = DOCK_Y1 + 0.02 + bi * (1.20 / 4.0)
        yb = ya + (1.20 / 4.0) - 0.014
        add_box(
            bm, uv, col,
            dock_land_x0 + 0.02, dock_land_x1 - 0.02, ya, yb,
            DOCK_Z - DOCK_THICK, DOCK_Z, MAT_TIMBER, warm=0.16, wood_grain="x",
        )
    # Dressed stone landing coping curbs & corner fender cheek
    add_box(bm, uv, col, dock_land_x0 - 0.14, dock_land_x0 + 0.04, DOCK_Y1 - 0.04, dock_y_out + 0.06, FOOT_Z0, DOCK_Z + 0.06, MAT_QUAY, cool=0.18)
    add_box(bm, uv, col, dock_land_x0 - 0.14, dock_land_x1 + 0.02, dock_y_out - 0.12, dock_y_out + 0.06, FOOT_Z0, DOCK_Z + 0.06, MAT_QUAY, cool=0.18)

    n_dock = n_steps_to_foot(DOCK_Z)
    dock_run = n_dock * TREAD
    dock_b0 = dock_land_x1
    add_stair_flight(
        bm, uv, col, DOCK_Y1, dock_y_out, dock_b0, 1.0, DOCK_Z, MAT_QUAY, n_dock,
        along="x",
    )
    add_stair_cheek(
        bm, uv, col, DOCK_Y1 - 0.02, DOCK_Y1 + 0.12, dock_b0, dock_b0 + dock_run, DOCK_Z, "x"
    )
    add_stair_cheek(
        bm, uv, col, dock_y_out - 0.12, dock_y_out + 0.06, dock_b0, dock_b0 + dock_run, DOCK_Z, "x"
    )

    # Street door (-Y) proper top landing porch/deck (2.00 m wide x 1.16 m deep, flush at PLINTH_TOP)
    # with weathered timber boards, stone cheek curbs, and timber rain canopy, then descending sub-stairs.
    st_x0, st_x1 = STREET_X0 - 0.42, STREET_X1 + 0.42
    st_y_wall = Y0 - PLINTH_OUT
    st_y_edge = st_y_wall - 1.16
    add_box(bm, uv, col, st_x0, st_x1, st_y_edge, st_y_wall + 0.06, FOOT_Z0, PLINTH_TOP - 0.08, MAT_QUAY, cool=0.22)
    # Timber porch landing planks flush at PLINTH_TOP
    for pi in range(4):
        ya = st_y_edge + 0.04 + pi * (1.10 / 4.0)
        yb = ya + (1.10 / 4.0) - 0.014
        add_box(bm, uv, col, st_x0 + 0.04, st_x1 - 0.04, ya, yb, PLINTH_TOP - 0.08, PLINTH_TOP, MAT_TIMBER, warm=0.16, wood_grain="x")
    # Flanking dressed stone landing curbs
    add_box(bm, uv, col, st_x0 - 0.16, st_x0 + 0.04, st_y_edge - 0.02, st_y_wall + 0.06, FOOT_Z0, PLINTH_TOP + 0.08, MAT_QUAY, cool=0.16)
    add_box(bm, uv, col, st_x1 - 0.04, st_x1 + 0.16, st_y_edge - 0.02, st_y_wall + 0.06, FOOT_Z0, PLINTH_TOP + 0.08, MAT_QUAY, cool=0.16)
    # Timber rain hood over the street entrance landing
    add_box(bm, uv, col, st_x0 - 0.12, st_x1 + 0.12, st_y_edge + 0.04, Y0 + 0.02, STREET_Z1 + 0.28, STREET_Z1 + 0.44, MAT_TIMBER, warm=0.14, wood_grain="x")
    add_box(bm, uv, col, st_x0 - 0.14, st_x1 + 0.14, st_y_edge, Y0 + 0.02, STREET_Z1 + 0.44, STREET_Z1 + 0.56, MAT_ROOF, cool=0.14)
    for bx in (st_x0 + 0.06, st_x1 - 0.06):
        add_box(bm, uv, col, bx - 0.07, bx + 0.07, st_y_edge + 0.18, Y0 + 0.02, STREET_Z1 - 0.10, STREET_Z1 + 0.30, MAT_TIMBER, warm=0.12, wood_grain="y")

    n_street = n_steps_to_foot(PLINTH_TOP)
    street_run = n_street * TREAD
    street_b0 = st_y_edge
    add_stair_flight(
        bm, uv, col, STREET_X0 - 0.22, STREET_X1 + 0.22, street_b0, -1.0, PLINTH_TOP, MAT_QUAY, n_street,
    )
    add_stair_cheek(
        bm, uv, col, STREET_X0 - 0.38, STREET_X0 - 0.22, street_b0, street_b0 - street_run, PLINTH_TOP, "y"
    )
    add_stair_cheek(
        bm, uv, col, STREET_X1 + 0.22, STREET_X1 + 0.38, street_b0, street_b0 - street_run, PLINTH_TOP, "y"
    )

    add_roof_slope(bm, uv, col, 1.0)
    add_roof_slope(bm, uv, col, -1.0)
    add_corrugation(bm, uv, col)
    add_rafters(bm, uv, col)
    add_bargeboards(bm, uv, col)
    add_gutters_and_ridge(bm, uv, col)
    # Eave fascia boards.
    add_box(bm, uv, col, ROOF_X0, ROOF_X1, EAVE_Y - 0.05, EAVE_Y + 0.04, EAVE_Z - ROOF_THICK - 0.04, EAVE_Z + 0.02, MAT_TIMBER, wood_grain="x")
    add_box(bm, uv, col, ROOF_X0, ROOF_X1, -EAVE_Y - 0.04, -EAVE_Y + 0.05, EAVE_Z - ROOF_THICK - 0.04, EAVE_Z + 0.02, MAT_TIMBER, wood_grain="x")

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for mat in mats:
        mesh.materials.append(mat)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for poly in mesh.polygons:
        poly.use_smooth = True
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
        export_normals=True,
        export_texcoords=True,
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

    allowed = list(SHARED_TEXTURES.values())
    old_images = doc.get("images", [])
    dedup: list[dict] = []
    uri_to_idx: dict[str, int] = {}
    old_to_new: dict[int, int] = {}
    for old_i, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in allowed:
            if os.path.splitext(fname)[0].lower() in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(f"Unexpected exported image: {img}")
        target = f"../textures/{chosen}"
        if target not in uri_to_idx:
            uri_to_idx[target] = len(dedup)
            dedup.append({"name": chosen, "uri": target})
        old_to_new[old_i] = uri_to_idx[target]
    doc["images"] = dedup
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    by_name = {name: (rough, metal) for name, _t, _tint, rough, metal in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        rough, metal = by_name.get(mat.get("name", ""), (0.84, 0.0))
        pbr["metallicFactor"] = metal
        pbr["roughnessFactor"] = rough
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {
            "specularFactor": 0.0 if metal < 0.1 else 0.45
        }
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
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
        return [struct.unpack_from("<H", blob, start + i * 2)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        return [struct.unpack_from("<I", blob, start + i * 4)[0] for i in range(acc["count"])]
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
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    for u in uris:
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"
    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "TEXCOORD_0" in attrs
        assert "COLOR_0" in attrs
        assert "COLOR_1" not in attrs
        pos = _read_accessor(doc, blob, attrs["POSITION"])
        idx = _read_accessor(doc, blob, prim["indices"])
        tris += len(idx) // 3
        for p in pos:
            for k in range(3):
                mn[k] = min(mn[k], p[k])
                mx[k] = max(mx[k], p[k])
            max_r = max(max_r, math.hypot(p[0], p[2]))
        for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
            min_c0 = min(min_c0, c[0], c[1], c[2])
            max_c0 = max(max_c0, c[0], c[1], c[2])
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"
    assert mn[1] <= FOOT_Z0 + 0.01, f"buried depth miss: glTF Y min {mn[1]:.3f}"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r,
        "tris": tris,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "textures": sorted(uris),
    }


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam, loc, target, lens) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 280.0


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08
    out_img = bpy.data.images.new("_warehouse_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def _setup_preview_world(scene) -> None:
    world = scene.world or bpy.data.worlds.new("HarbourFinalWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs[0].default_value = (0.55, 0.64, 0.72, 1.0)
    bg.inputs[1].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"


def render_previews(obj: bpy.types.Object) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    _setup_preview_world(scene)

    engines = ("BLENDER_EEVEE", "CYCLES")
    chosen = None
    for eng in engines:
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 16
            chosen = eng
            break
        except Exception:
            continue
    if chosen is None:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 16

    sun_d = bpy.data.lights.new("HarbourSun", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.96, 0.88)
    sun_o = bpy.data.objects.new("HarbourSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    fill_d = bpy.data.lights.new("HarbourFill", type="SUN")
    fill_d.energy = 1.05
    fill_d.color = (0.70, 0.80, 0.90)
    fill_o = bpy.data.objects.new("HarbourFill", fill_d)
    bpy.context.collection.objects.link(fill_o)

    ground_mat = _make_flat_mat("_HarbourGround", hex_lin_rgba(0x6A6E62))
    bpy.ops.mesh.primitive_plane_add(size=90.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(ground_mat)

    bpy.ops.mesh.primitive_plane_add(size=90.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.rotation_euler = (math.radians(-35.0), 0.0, 0.0)
    slope35.data.materials.append(ground_mat)
    slope35.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    views = [
        ((+18.6, +22.4, 9.6), (0.0, 0.6, 6.2), 32.0, False),
        ((-18.6, +22.4, 9.6), (0.0, 0.6, 6.2), 32.0, False),
        ((-18.8, -22.0, 9.4), (0.0, -0.5, 6.0), 32.0, False),
        ((-18.8, +24.6, 6.8), (0.2, 2.2, 0.8), 28.0, True),
    ]
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]
    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render = is_slope
        slope35.hide_render = not is_slope
        if idx == 2:
            sun_o.rotation_euler = Vector((+0.48, +0.62, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.56, +0.54, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((+0.46, -0.60, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.62, -0.46, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        print(f"rendered {tmps[idx]} with {scene.render.engine}")

    sheet = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final.png")
    _stitch_2x2(tmps, sheet)

    # Orthographic turntable contact: four 3/4 yaws, camera on -Y looking +Y.
    obj.hide_render = True
    copies = []
    pitch = 22.4
    for index, degrees in enumerate((142.0, 222.0, 312.0, 42.0)):
        dup = obj.copy()
        dup.data = obj.data
        dup.name = f"{ASSET_ID}_turn_{index}"
        bpy.context.collection.objects.link(dup)
        dup.location.x = (index - 1.5) * pitch
        dup.rotation_euler.z = math.radians(degrees)
        dup.hide_render = False
        copies.append(dup)
    ground.hide_render = False
    slope35.hide_render = True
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
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 640
    cam_o.data.type = "ORTHO"
    cam_o.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.04
    height = span.z * 1.28
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam_o.data.ortho_scale = width
    cam_o.location = centre + Vector((0.0, -(span.y * 0.5 + 22.0), span.z * 0.38))
    forward = (centre - cam_o.location).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam_o.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    turn_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_turntable.png")
    scene.render.filepath = turn_path
    bpy.ops.render.render(write_still=True)
    print(f"rendered {turn_path} with {scene.render.engine}")

    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for dup in copies:
        bpy.data.objects.remove(dup, do_unlink=True)
    obj.hide_render = False
    for o in (ground, slope35, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return [sheet, turn_path]


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    generate_textures()
    mats = make_materials()
    obj = build_warehouse(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    previews = render_previews(obj)
    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} FINAL summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Previews:        {', '.join(previews)}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"AABB min (glTF): X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f}")
    print(f"AABB max (glTF): X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(f"Size:            {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f}  height_above={mx[1]:.3f}")
    print(f"Buried depth:    {mn[1]:.3f} m")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Triangles:       {stats['tris']} (final target 5800-7200)")
    print(f"COLOR_0 lin:     [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    print("PP_HARBOUR_WAREHOUSE_FINAL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
