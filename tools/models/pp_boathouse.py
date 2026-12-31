# SPDX-License-Identifier: CC0-1.0
"""Final pass: ferry-village boathouse on the quay (`pp_boathouse`).

Stylized Graphic Travel-Poster build from `docs/courses/fjord-kit.md`:
- Wide recessed waterside boat bay (Blender +Y / glTF -Z) with deep shadowed
  interior framing, parked tar-timber double doors, and dark forged-iron straps
- Central waterside hoist gablet (dormer) with shuttered loft hatch, projecting
  cathead hoist beam, and forged-iron pulley & cargo hook
- Descending wooden boat slipway ramp with keel skids, cross-sleepers, raised
  guide rails, and timber fender dolphins plunging into the fjord waterline
- Engineered waterside timber trestle: pile caps, tidal wales, X-bracing,
  mooring bollards, wall lantern, and octagonal pilings to Z = -4.40 m
- Crisp landward double door under a bracketed timber canopy, shuttered 2x2
  mullioned windows on landward & gable walls, and a dry-stone coastal ashlar
  plinth + compact landing stoop with parallel-to-facade sub-stairs buried
  cleanly to Z = -1.60 m (closed bottom)
- Steep two-segment bell-cast Nordic planked roof (8.60 m ridge), sculpted
  overhanging bargeboards with crossed Nordic peak finials, projecting purlins,
  and true sloped exposed rafters tucked cleanly under the eaves

Authors shared 512x512 `wood_tar_timber.png` (and polishes
`stone_fjord_ashlar.png` while `pp_turf_house_a.py` is absent). Loads
`mat_forged_iron.png` and `street_lamp_glass.png` strictly read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_boathouse.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Matrix, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
STATS_PATH = os.path.join(ROOT, "target", "pp_boathouse_stats.json")
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

ASSET_ID = "pp_boathouse"
TEX_SIZE = 512
TRI_MIN = 3200
TRI_MAX = 6400

FOOT_LAND = -1.60
FOOT_POST = -4.40
HEIGHT_M = 8.60
WATER_Y = -2.20

# Plan: 14.20 m along the quay (X) by 9.40 m roof eaves (Y).
X0, X1 = -6.34, 6.34
Y0, Y1 = -3.92, 3.92
WALL = 0.26
XI0, XI1 = X0 + WALL, X1 - WALL
YI0, YI1 = Y0 + WALL, Y1 - WALL

PLINTH_TOP = 0.56
PLINTH_OUT = 0.20
FLOOR_Z = 0.56

# Two-segment bell-cast Nordic roof (exact 14.20 x 9.40 m eaves).
OVERHANG_X = 0.76
OVERHANG_Y = 0.78
ROOF_X0, ROOF_X1 = X0 - OVERHANG_X, X1 + OVERHANG_X  # -7.10 .. +7.10
EAVE_Y = Y1 + OVERHANG_Y  # 4.70
KNEE_Y = 3.55
RIDGE_Z = 8.46
KNEE_Z = 4.92
EAVE_Z = 4.02
ROOF_THICK = 0.26
WALL_TOP = 4.30

# Waterside boat bay (+Y) & landward entrance (-Y).
BOAT_X0, BOAT_X1 = -3.08, 3.08
BOAT_Z0, BOAT_Z1 = FLOOR_Z, 3.98
BOAT_CAVITY_Y = 1.65

LAND_X0, LAND_X1 = -1.08, 1.08
LAND_Z0, LAND_Z1 = PLINTH_TOP, 2.82

# Parallel-to-facade landward sub-stairs (Riser 0.204 m, Tread 0.28 m).
STOOP_Z = 0.44
STOOP_X0, STOOP_X1 = -1.36, 1.36
STOOP_Y0 = Y0 - PLINTH_OUT - 1.02  # -5.14
RISER = 0.204
TREAD = 0.28

SHARED_TEXTURES = {
    "timber": "wood_tar_timber.png",
    "stone": "stone_fjord_ashlar.png",
    "iron": "mat_forged_iron.png",
    "glass": "street_lamp_glass.png",
}

MATERIAL_DEFS = [
    ("Fjord_TarTimber", "timber", 0.76, 0.0),
    ("Fjord_Ashlar", "stone", 0.82, 0.0),
    ("Fjord_ForgedIron", "iron", 0.56, 0.62),
    ("Fjord_WindowGlass", "glass", 0.24, 0.0),
]

MAT_TIMBER = 0
MAT_STONE = 1
MAT_IRON = 2
MAT_GLASS = 3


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


def srgb_luma(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def tint_col(
    r: float, g: float, b: float, scale: float = 1.0
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour kept >= 0.60 per channel (linear >= 0.319)."""
    return (
        clamp01(max(0.60, r * scale)),
        clamp01(max(0.60, g * scale)),
        clamp01(max(0.60, b * scale)),
        1.0,
    )


def roof_top_z(y: float) -> float:
    ay = abs(y)
    if ay <= KNEE_Y:
        t = ay / KNEE_Y
        return RIDGE_Z + (KNEE_Z - RIDGE_Z) * t
    t = (ay - KNEE_Y) / max(1e-5, EAVE_Y - KNEE_Y)
    return KNEE_Z + (EAVE_Z - KNEE_Z) * t


def roof_bot_z(y: float) -> float:
    return roof_top_z(y) - ROOF_THICK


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


def _clamp_luma(rgb: np.ndarray, lo: float = 0.21, hi: float = 0.85) -> np.ndarray:
    luma = srgb_luma(rgb)
    out = rgb.copy()
    dark = luma < lo
    bright = luma > hi
    if np.any(dark):
        scale = (lo / np.maximum(luma[dark], 1e-5))[:, None]
        out[dark] = np.clip(out[dark] * scale, 0.0, 1.0)
    if np.any(bright):
        scale = (hi / np.maximum(luma[bright], 1e-5))[:, None]
        out[bright] = np.clip(out[bright] * scale, 0.0, 1.0)
    return out


def _save_png_atomic(path: str, rgb_srgb: np.ndarray) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rgb = _clamp_luma(np.clip(rgb_srgb, 0.0, 1.0).astype(np.float32))
    luma = srgb_luma(rgb)
    h, w, _ = rgb.shape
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


def _paint_tar_timber() -> np.ndarray:
    """Stylized weathered Nordic pine-tar planks with bevel seams, grain & resin."""
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    planks = 6
    plank = np.floor(uu * planks).astype(np.int32) % planks
    u_loc = (uu * planks) % 1.0
    rng = np.random.default_rng(6109)
    tone = rng.uniform(-0.075, 0.080, size=planks).astype(np.float32)
    warmth = rng.uniform(-0.036, 0.042, size=planks).astype(np.float32)
    shift = rng.uniform(0.0, 1.0, size=planks).astype(np.float32)
    tmap = tone[plank]
    wmap = warmth[plank]
    v_s = (vv + shift[plank]) % 1.0

    # Deep chamfered vertical plank seam with sunlit highlight edge on one bevel.
    seam = np.minimum(u_loc, 1.0 - u_loc)
    seam_t = np.clip(seam / 0.055, 0.0, 1.0)
    seam_shade = 0.56 + 0.44 * (seam_t * seam_t * (3.0 - 2.0 * seam_t))
    bevel_hi = np.exp(-((u_loc - 0.075) ** 2) / 0.0014) * 0.095
    crown = 0.92 + 0.12 * np.sin(u_loc * math.pi)

    # Broad painterly cathedral grain + pine-tar streaks (calm at 800p).
    warp = (_fbm_grid(n, 6, 3, 3, 6111) - 0.5) * 0.16
    grain = _fbm_grid(n, 24, 3, 4, 6112)
    rings = 0.5 + 0.5 * np.sin((u_loc * 5.2 + warp * 9.0) * math.pi)
    streak = _fbm_grid(n, 14, 2, 3, 6114)
    weather = _fbm_grid(n, 4, 4, 3, 6115)
    drip = np.clip((_fbm_grid(n, 8, 2, 3, 6116) - 0.50) * 2.3, 0.0, 1.0)

    # Occasional weathered knots.
    knot_u = u_loc - 0.52
    knot_v = ((v_s * 2.0) % 1.0) - 0.50
    knot = np.exp(-(knot_u * knot_u) / 0.011 - (knot_v * knot_v) / 0.0045)

    # Warm-umber Nordic tarred timber mid-tone; COLOR_0 modulates walls vs trim vs roof.
    base = np.array([0.48, 0.37, 0.28], dtype=np.float32)
    shade = seam_shade * crown
    shade *= 0.85 + 0.16 * grain + 0.08 * (rings - 0.5) + 0.09 * (streak - 0.5)
    shade *= 0.92 + 0.14 * weather
    shade = shade + tmap + bevel_hi

    rgb = base[None, None, :] * shade[:, :, None]
    rgb[:, :, 0] += wmap * 0.65
    rgb[:, :, 1] += wmap * 0.28
    rgb[:, :, 2] -= wmap * 0.18
    rgb *= (1.0 - 0.24 * knot)[:, :, None]

    # Rich warm-charcoal pine tar wash patches (stay well above crush floor).
    tar = np.array([0.27, 0.23, 0.20], dtype=np.float32)
    rgb = rgb * (1.0 - 0.26 * drip[:, :, None]) + tar[None, None, :] * (
        0.26 * drip[:, :, None]
    )
    # Subtle salt-weathered silver edge along upper grain ridges.
    salt = np.clip(weather - 0.62, 0.0, 1.0) * 0.26
    silver = np.array([0.56, 0.55, 0.52], dtype=np.float32)
    rgb = rgb * (1.0 - salt[:, :, None]) + silver[None, None, :] * salt[:, :, None]
    return _clamp_luma(rgb, lo=0.22, hi=0.64)


def _paint_ashlar() -> np.ndarray:
    """Handcrafted Nordic coastal slate/granite dry-stone ashlar courses."""
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    rows = 6
    cols = 4
    wobble_v = (_fbm_grid(n, 6, 4, 2, 6210) - 0.5) * 0.018
    v_w = (vv + wobble_v) % 1.0
    row = np.floor(v_w * rows).astype(np.int32) % rows
    v_loc = (v_w * rows) % 1.0

    # Staggered stone widths per course for genuine dry-stone rhythm.
    row_offsets = np.array([0.00, 0.42, 0.18, 0.66, 0.31, 0.54], dtype=np.float32)
    u_shift = (uu + row_offsets[row] / cols) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    rng = np.random.default_rng(6211)
    tone = rng.uniform(-0.085, 0.090, size=(rows, cols)).astype(np.float32)
    hue_shift = rng.uniform(-0.035, 0.045, size=(rows, cols)).astype(np.float32)
    warm_block = rng.uniform(-0.025, 0.040, size=(rows, cols)).astype(np.float32)

    tmap = tone[row, col]
    cmap = hue_shift[row, col]
    wmap = warm_block[row, col]

    joint_u = np.minimum(u_loc, 1.0 - u_loc)
    joint_v = np.minimum(v_loc, 1.0 - v_loc)
    joint = np.minimum(joint_u / 0.062, joint_v / 0.075)
    joint = np.clip(joint, 0.0, 1.0)
    joint = joint * joint * (3.0 - 2.0 * joint)

    # Top sunlit bevel & lower undercut on each stone course.
    top_hi = np.exp(-((v_loc - 0.86) ** 2) / 0.008) * 0.085
    bot_sh = np.exp(-((v_loc - 0.10) ** 2) / 0.008) * 0.070

    grain = _fbm_grid(n, 8, 8, 4, 6212)
    cleave = _fbm_grid(n, 16, 12, 3, 6213)
    lichen = np.clip((_fbm_grid(n, 6, 6, 3, 6214) - 0.66) * 2.8, 0.0, 1.0)

    # Cool blue-slate fjord stone mixed with muted coastal granite & dark mortar.
    stone = np.array([0.48, 0.52, 0.55], dtype=np.float32)
    grout = np.array([0.25, 0.28, 0.30], dtype=np.float32)
    shade = 0.86 + 0.18 * grain + 0.08 * (cleave - 0.5) + tmap + top_hi - bot_sh
    body = stone[None, None, :] * shade[:, :, None]
    body[:, :, 0] += wmap * 0.70 - cmap * 0.25
    body[:, :, 1] += wmap * 0.35 + cmap * 0.20
    body[:, :, 2] += cmap * 0.80 - wmap * 0.30

    # Subtle coastal moss/lichen flecks in mortar shoulders.
    moss_col = np.array([0.42, 0.48, 0.35], dtype=np.float32)
    body = body * (1.0 - 0.24 * lichen[:, :, None]) + moss_col[None, None, :] * (
        0.24 * lichen[:, :, None]
    )

    mix = joint[:, :, None]
    rgb = grout[None, None, :] * (1.0 - mix) + body * mix
    return _clamp_luma(rgb, lo=0.22, hi=0.68)


def _owns_draft_ashlar() -> bool:
    turf_script = os.path.join(SCRIPT_DIR, "pp_turf_house_a.py")
    return not os.path.isfile(turf_script)


def generate_textures() -> None:
    timber_path = os.path.join(TEX_DIR, SHARED_TEXTURES["timber"])
    _save_png_atomic(timber_path, _paint_tar_timber())

    stone_path = os.path.join(TEX_DIR, SHARED_TEXTURES["stone"])
    if _owns_draft_ashlar():
        print("pp_turf_house_a.py absent; polishing stone_fjord_ashlar.png")
        _save_png_atomic(stone_path, _paint_ashlar())
    elif os.path.isfile(stone_path):
        print(f"reuse read-only {stone_path}")
    else:
        raise FileNotFoundError(f"missing {stone_path}")

    for key in ("iron", "glass"):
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
    for mname, tkey, rough, metal in MATERIAL_DEFS:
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


# Semantic colour palettes (multiplied onto textures via COLOR_0, all >= 0.60 sRGB).
PAL_WALL = (0.74, 0.70, 0.68)      # Deep Nordic pine-tar timber walls
PAL_BATTEN = (0.69, 0.65, 0.63)    # Slightly darker proud battens for graphic rhythm
PAL_TRIM = (0.98, 0.90, 0.76)      # Warm sunlit oiled-pine trim, frames, bargeboards
PAL_DOOR = (0.94, 0.85, 0.72)      # Warm honey-tarred doors & shutters
PAL_DECK = (0.88, 0.85, 0.80)      # Weathered coastal driftwood deck & slipway
PAL_ROOF = (0.68, 0.74, 0.80)      # Salt-bleached slate-tarred Nordic roof boards
PAL_ROOF_CAP = (0.94, 0.88, 0.78)  # Sunlit ridge beam & fascia accents
PAL_PILE = (0.74, 0.71, 0.68)      # Weathered pilings & trestle timbers
PAL_CAVITY = (0.63, 0.63, 0.65)    # Shaded boat-bay interior (never black)
PAL_STONE = (0.90, 0.93, 0.96)     # Cool coastal granite ashlar
PAL_IRON = (0.88, 0.78, 0.64)      # Warm-neutralizes blue mat_forged_iron -> gunmetal
PAL_GLASS_BOT = (0.98, 0.90, 0.74) # Warm hearth-amber lower window glow
PAL_GLASS_TOP = (0.76, 0.84, 0.94) # Cool sky reflection upper pane


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    pts: list[Vector] = []
    for f in faces:
        pts.extend(v.co.copy() for v in f.verts)
    if not pts:
        return
    centre = sum(pts, Vector((0.0, 0.0, 0.0))) / float(len(pts))
    vol6 = 0.0
    for f in faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        p0 = verts[0].co - centre
        for k in range(1, len(verts) - 1):
            p1 = verts[k].co - centre
            p2 = verts[k + 1].co - centre
            vol6 += p0.dot(p1.cross(p2))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()
    for f in faces:
        f.normal_update()


def _world_uv(
    p: Vector, n: Vector, mat_idx: int, wood_grain: str = "z"
) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        if az >= ax and az >= ay:
            return (p.x / 2.20, p.y / 2.20)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 2.20, p.z / 1.80)
    if mat_idx == MAT_GLASS:
        horiz = p.x if ay >= ax else p.y
        return (horiz * 0.55 + 0.5, p.z * 0.55)
    scale_u, scale_v = (0.95, 1.45) if mat_idx == MAT_TIMBER else (1.0, 1.0)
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


def _shade_col(
    p: Vector,
    n: Vector,
    z_lo: float,
    z_hi: float,
    pal: tuple[float, float, float],
    grad_lo: float = 0.86,
    grad_hi: float = 1.04,
    mat_idx: int = MAT_TIMBER,
) -> tuple[float, float, float, float]:
    span = max(0.08, z_hi - z_lo)
    t = clamp01((p.z - z_lo) / span)
    if mat_idx == MAT_GLASS:
        r = PAL_GLASS_BOT[0] * (1.0 - t) + PAL_GLASS_TOP[0] * t
        g = PAL_GLASS_BOT[1] * (1.0 - t) + PAL_GLASS_TOP[1] * t
        b = PAL_GLASS_BOT[2] * (1.0 - t) + PAL_GLASS_TOP[2] * t
        return tint_col(r, g, b, 1.0)

    r, g, b = pal
    scale = grad_lo + (grad_hi - grad_lo) * t
    if mat_idx != MAT_IRON:
        # Wet coastal base & waterline darkening (cool tint, stays safely >= 0.60).
        if p.z < 0.15:
            scale *= 0.90
            r *= 0.96
            b *= 1.04
        if p.z < WATER_Y + 0.45:
            scale *= 0.88
            r *= 0.95
            b *= 1.05
        # Soft directional top/underside form turn.
        if n.z < -0.35:
            scale *= 0.88
            r *= 0.95
            b *= 1.05
        elif n.z > 0.45:
            scale *= 1.04
    return tint_col(r, g, b, scale)


def _build_closed_shell(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts_co: list[Vector],
    face_specs: list[tuple[list[int], int, list[tuple[float, float]] | None]],
    pal: tuple[float, float, float] = PAL_WALL,
    grad_lo: float = 0.88,
    grad_hi: float = 1.04,
    z_lo: float | None = None,
    z_hi: float | None = None,
    wood_grain: str = "z",
) -> list[bmesh.types.BMFace]:
    if z_lo is None:
        z_lo = min(v.z for v in verts_co)
    if z_hi is None:
        z_hi = max(v.z for v in verts_co)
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
                p, n, z_lo, z_hi, pal, grad_lo=grad_lo, grad_hi=grad_hi, mat_idx=mat_idx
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
    pal: tuple[float, float, float] | None = None,
    grad_lo: float = 0.88,
    grad_hi: float = 1.04,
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
    if pal is None:
        pal = (
            PAL_STONE if mat_idx == MAT_STONE else
            PAL_IRON if mat_idx == MAT_IRON else
            PAL_GLASS_BOT if mat_idx == MAT_GLASS else
            PAL_WALL
        )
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
        bm, uv_layer, col_layer, co, specs,
        pal=pal, grad_lo=grad_lo, grad_hi=grad_hi,
        z_lo=z0, z_hi=z1, wood_grain=grain,
    )


def add_oriented_box(
    bm,
    uv_layer,
    col_layer,
    origin: Vector,
    axis_u: Vector,
    axis_v: Vector,
    u0: float,
    u1: float,
    v0: float,
    v1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    pal: tuple[float, float, float] | None = None,
    grad_lo: float = 0.88,
    grad_hi: float = 1.04,
    wood_grain: str = "z",
) -> None:
    if u1 < u0:
        u0, u1 = u1, u0
    if v1 < v0:
        v0, v1 = v1, v0
    if z1 < z0:
        z0, z1 = z1, z0
    if (u1 - u0) < 1e-4 or (v1 - v0) < 1e-4 or (z1 - z0) < 1e-4:
        return
    if pal is None:
        pal = PAL_IRON if mat_idx == MAT_IRON else PAL_DOOR
    au = Vector((axis_u.x, axis_u.y, 0.0)).normalized()
    av = Vector((axis_v.x, axis_v.y, 0.0)).normalized()

    def corner(u: float, v: float, z: float) -> Vector:
        p = origin + au * u + av * v
        return Vector((p.x, p.y, z))

    co = [
        corner(u0, v0, z0),
        corner(u1, v0, z0),
        corner(u1, v1, z0),
        corner(u0, v1, z0),
        corner(u0, v0, z1),
        corner(u1, v0, z1),
        corner(u1, v1, z1),
        corner(u0, v1, z1),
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
        bm, uv_layer, col_layer, co, specs,
        pal=pal, grad_lo=grad_lo, grad_hi=grad_hi,
        z_lo=z0, z_hi=z1, wood_grain=wood_grain,
    )


def add_beam_3d(
    bm,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    width: float,
    height: float,
    mat_idx: int,
    pal: tuple[float, float, float] | None = None,
    wood_grain: str = "y",
) -> None:
    """Closed 3D timber/iron strut or sloped beam from p0 to p1."""
    d = p1 - p0
    if d.length < 1e-4:
        return
    if pal is None:
        pal = PAL_IRON if mat_idx == MAT_IRON else PAL_PILE
    fwd = d.normalized()
    up_ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    side = fwd.cross(up_ref).normalized() * (width * 0.5)
    up = side.normalized().cross(fwd).normalized() * (height * 0.5)
    co = [
        p0 - side - up,
        p0 + side - up,
        p0 + side + up,
        p0 - side + up,
        p1 - side - up,
        p1 + side - up,
        p1 + side + up,
        p1 - side + up,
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
        bm, uv_layer, col_layer, co, specs, pal=pal, wood_grain=wood_grain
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
    pal: tuple[float, float, float] | None = None,
    grad_lo: float = 0.84,
    grad_hi: float = 1.02,
) -> None:
    if pal is None:
        pal = PAL_STONE if mat_idx == MAT_STONE else PAL_PILE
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
        bm, uv_layer, col_layer, co, specs,
        pal=pal, grad_lo=grad_lo, grad_hi=grad_hi, z_lo=z_bot, z_hi=z_top,
    )


def add_oct_post(
    bm,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    z_bot: float,
    z_top: float,
    r_bot: float,
    r_top: float,
    mat_idx: int,
    pal: tuple[float, float, float],
    sides: int = 8,
) -> None:
    """Closed octagonal/faceted piling or bollard cylinder."""
    co: list[Vector] = []
    for k in range(sides):
        ang = (k + 0.5) * 2.0 * math.pi / sides
        co.append(Vector((cx + math.cos(ang) * r_bot, cy + math.sin(ang) * r_bot, z_bot)))
    for k in range(sides):
        ang = (k + 0.5) * 2.0 * math.pi / sides
        co.append(Vector((cx + math.cos(ang) * r_top, cy + math.sin(ang) * r_top, z_top)))
    specs = [
        (list(range(sides - 1, -1, -1)), mat_idx, None),
        (list(range(sides, 2 * sides)), mat_idx, None),
    ]
    for k in range(sides):
        nk = (k + 1) % sides
        specs.append(([k, nk, sides + nk, sides + k], mat_idx, None))
    _build_closed_shell(
        bm, uv_layer, col_layer, co, specs,
        pal=pal, grad_lo=0.82, grad_hi=1.02, z_lo=z_bot, z_hi=z_top, wood_grain="z",
    )


def add_prism_extrude_x(
    bm,
    uv_layer,
    col_layer,
    yz_ring: list[tuple[float, float]],
    x0: float,
    x1: float,
    mat_idx: int,
    pal: tuple[float, float, float],
    wood_grain: str = "y",
    grad_lo: float = 0.88,
    grad_hi: float = 1.04,
) -> None:
    """Closed prism extruded along X from a 2D (y, z) polygon ring."""
    if x1 < x0:
        x0, x1 = x1, x0
    n = len(yz_ring)
    co = [Vector((x0, y, z)) for y, z in yz_ring] + [
        Vector((x1, y, z)) for y, z in yz_ring
    ]
    specs = [
        (list(range(n - 1, -1, -1)), mat_idx, None),
        (list(range(n, 2 * n)), mat_idx, None),
    ]
    for i in range(n):
        j = (i + 1) % n
        specs.append(([i, j, n + j, n + i], mat_idx, None))
    _build_closed_shell(
        bm, uv_layer, col_layer, co, specs,
        pal=pal, grad_lo=grad_lo, grad_hi=grad_hi, wood_grain=wood_grain,
    )


def add_prism_extrude_y(
    bm,
    uv_layer,
    col_layer,
    xz_ring: list[tuple[float, float]],
    y0: float,
    y1: float,
    mat_idx: int,
    pal: tuple[float, float, float],
    wood_grain: str = "x",
    grad_lo: float = 0.88,
    grad_hi: float = 1.04,
) -> None:
    """Closed prism extruded along Y from a 2D (x, z) polygon ring."""
    if y1 < y0:
        y0, y1 = y1, y0
    n = len(xz_ring)
    co = [Vector((x, y0, z)) for x, z in xz_ring] + [
        Vector((x, y1, z)) for x, z in xz_ring
    ]
    specs = [
        (list(range(n)), mat_idx, None),
        (list(range(2 * n - 1, n - 1, -1)), mat_idx, None),
    ]
    for i in range(n):
        j = (i + 1) % n
        specs.append(([i, n + i, n + j, j], mat_idx, None))
    _build_closed_shell(
        bm, uv_layer, col_layer, co, specs,
        pal=pal, grad_lo=grad_lo, grad_hi=grad_hi, wood_grain=wood_grain,
    )


def _subtract_holes_2d(
    u0: float,
    u1: float,
    z0: float,
    z1: float,
    holes: list[tuple[float, float, float, float]],
) -> list[tuple[float, float, float, float]]:
    """Decompose rectangle [u0,u1]x[z0,z1] minus rectangular openings, merging horizontal runs."""
    us = {u0, u1}
    zs = {z0, z1}
    for hu0, hu1, hz0, hz1 in holes:
        if hu1 <= u0 or hu0 >= u1 or hz1 <= z0 or hz0 >= z1:
            continue
        us.add(max(u0, min(u1, hu0)))
        us.add(max(u0, min(u1, hu1)))
        zs.add(max(z0, min(z1, hz0)))
        zs.add(max(z0, min(z1, hz1)))
    u_sorted = sorted(us)
    z_sorted = sorted(zs)
    rects: list[tuple[float, float, float, float]] = []
    for za, zb in zip(z_sorted, z_sorted[1:]):
        if zb - za < 1e-4:
            continue
        mz = 0.5 * (za + zb)
        run_a: float | None = None
        run_b: float | None = None
        for ua, ub in zip(u_sorted, u_sorted[1:]):
            if ub - ua < 1e-4:
                continue
            mu = 0.5 * (ua + ub)
            blocked = any(h[0] < mu < h[1] and h[2] < mz < h[3] for h in holes)
            if not blocked:
                if run_a is None:
                    run_a, run_b = ua, ub
                elif abs(ua - run_b) < 1e-4:
                    run_b = ub
                else:
                    rects.append((run_a, run_b, za, zb))
                    run_a, run_b = ua, ub
            else:
                if run_a is not None:
                    rects.append((run_a, run_b, za, zb))
                    run_a = run_b = None
        if run_a is not None:
            rects.append((run_a, run_b, za, zb))
    return rects


def add_solid_batten_wall(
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
    batten_pitch: float = 0.78,
) -> None:
    """Watertight core wall shell + proud Nordic vertical board-and-batten ribs."""
    d_lo, d_hi = (inner, outer) if outer > inner else (outer, inner)
    out_sign = 1.0 if outer > inner else -1.0

    # 1) Watertight solid backing panels around openings (zero daylight slits).
    for ua, ub, za, zb in _subtract_holes_2d(u0, u1, z0, z1, holes):
        if axis == "y":
            add_box(bm, uv, col, ua, ub, d_lo, d_hi, za, zb, MAT_TIMBER, pal=PAL_WALL, wood_grain="z")
        else:
            add_box(bm, uv, col, d_lo, d_hi, ua, ub, za, zb, MAT_TIMBER, pal=PAL_WALL, wood_grain="z")

    # 2) Proud vertical battens embedded 1 cm into outer wall face (skip those inside openings).
    bw = 0.082
    b_in = outer - out_sign * 0.012
    b_out = outer + out_sign * 0.042
    u = u0 + 0.45
    while u < u1 - 0.35:
        ua, ub = u - bw * 0.5, u + bw * 0.5
        if not any(h[0] - 0.20 < u < h[1] + 0.20 for h in holes):
            if axis == "y":
                add_box(bm, uv, col, ua, ub, b_in, b_out, z0 + 0.06, z1 - 0.06, MAT_TIMBER, pal=PAL_BATTEN, wood_grain="z")
            else:
                add_box(bm, uv, col, b_in, b_out, ua, ub, z0 + 0.06, z1 - 0.06, MAT_TIMBER, pal=PAL_BATTEN, wood_grain="z")
        u += batten_pitch


def add_shuttered_window(
    bm,
    uv,
    col,
    axis: str,
    wall_outer: float,
    wall_inner: float,
    u_center: float,
    w: float,
    z0: float,
    z1: float,
    with_shutters: bool = True,
) -> None:
    """Recessed 2x2 mullioned Nordic window with projecting sill, header & shutters."""
    out_sign = 1.0 if wall_outer > wall_inner else -1.0
    u0, u1 = u_center - w * 0.5, u_center + w * 0.5
    zm = 0.5 * (z0 + z1)
    recess = wall_outer - out_sign * 0.14

    def place_box(ua, ub, d0, d1, za, zb, mat, pal, grain="z"):
        if axis == "y":
            add_box(bm, uv, col, ua, ub, d0, d1, za, zb, mat, pal=pal, wood_grain=grain)
        else:
            add_box(bm, uv, col, d0, d1, ua, ub, za, zb, mat, pal=pal, wood_grain=grain)

    # Glass pane recessed inside the wall.
    place_box(
        u0 + 0.05, u1 - 0.05,
        recess - out_sign * 0.03, recess + out_sign * 0.02,
        z0 + 0.05, z1 - 0.05, MAT_GLASS, PAL_GLASS_BOT,
    )
    # Recessed inner jambs/frame lining.
    place_box(u0, u0 + 0.07, wall_inner, wall_outer + out_sign * 0.04, z0, z1, MAT_TIMBER, PAL_TRIM, "z")
    place_box(u1 - 0.07, u1, wall_inner, wall_outer + out_sign * 0.04, z0, z1, MAT_TIMBER, PAL_TRIM, "z")
    # 2x2 wooden mullions proud of glass.
    place_box(
        u_center - 0.032, u_center + 0.032,
        recess, recess + out_sign * 0.06,
        z0 + 0.05, z1 - 0.05, MAT_TIMBER, PAL_TRIM, "z",
    )
    place_box(
        u0 + 0.05, u1 - 0.05,
        recess, recess + out_sign * 0.06,
        zm - 0.032, zm + 0.032, MAT_TIMBER, PAL_TRIM, "x" if axis == "y" else "y",
    )
    # Proud outer casing, projecting chamfered sill, and moulded drip header.
    trim_g = "x" if axis == "y" else "y"
    place_box(u0 - 0.10, u0 + 0.02, wall_outer - out_sign * 0.02, wall_outer + out_sign * 0.08, z0, z1, MAT_TIMBER, PAL_TRIM, "z")
    place_box(u1 - 0.02, u1 + 0.10, wall_outer - out_sign * 0.02, wall_outer + out_sign * 0.08, z0, z1, MAT_TIMBER, PAL_TRIM, "z")
    place_box(u0 - 0.16, u1 + 0.16, wall_outer - out_sign * 0.02, wall_outer + out_sign * 0.14, z0 - 0.10, z0 + 0.03, MAT_TIMBER, PAL_TRIM, trim_g)
    place_box(u0 - 0.18, u1 + 0.18, wall_outer - out_sign * 0.02, wall_outer + out_sign * 0.15, z1 - 0.01, z1 + 0.13, MAT_TIMBER, PAL_TRIM, trim_g)

    if with_shutters:
        sw = w * 0.46
        for side_s in (-1.0, 1.0):
            su0 = (u0 - 0.11 - sw) if side_s < 0 else (u1 + 0.11)
            su1 = (u0 - 0.11) if side_s < 0 else (u1 + 0.11 + sw)
            place_box(
                su0, su1,
                wall_outer + out_sign * 0.01, wall_outer + out_sign * 0.065,
                z0 + 0.02, z1 - 0.02, MAT_TIMBER, PAL_DOOR, "z",
            )
            # Forged-iron shutter strap hinges.
            for hz in (z0 + 0.22, z1 - 0.26):
                place_box(
                    su0 + 0.03, su1 - 0.03,
                    wall_outer + out_sign * 0.055, wall_outer + out_sign * 0.085,
                    hz, hz + 0.050, MAT_IRON, PAL_IRON, trim_g,
                )


def add_boat_door_leaf(
    bm,
    uv,
    col,
    hinge: Vector,
    closed_dir: Vector,
    yaw: float,
    width: float,
    z0: float,
    z1: float,
    face_out_sign: float = 1.0,
) -> None:
    """Solid heavy Nordic double-door leaf with proud battens, Z-brace & forged iron straps."""
    rot = Matrix.Rotation(yaw, 3, "Z")
    along = (rot @ Vector((closed_dir.x, closed_dir.y, 0.0))).normalized()
    thick_dir = Vector((-along.y, along.x, 0.0)).normalized()
    if thick_dir.y * face_out_sign < 0.0:
        thick_dir = -thick_dir
    thick = 0.082
    origin = Vector((hinge.x, hinge.y, 0.0))

    # Solid core door slab (watertight, no daylight leaks).
    add_oriented_box(
        bm, uv, col, origin, along, thick_dir,
        0.0, width, 0.0, thick, z0 + 0.02, z1 - 0.02,
        MAT_TIMBER, pal=PAL_DOOR, wood_grain="z",
    )
    # Proud outer timber perimeter stiles & rails for real panel depth.
    add_oriented_box(
        bm, uv, col, origin, along, thick_dir,
        0.0, 0.14, thick - 0.01, thick + 0.026, z0 + 0.02, z1 - 0.02,
        MAT_TIMBER, pal=PAL_TRIM, wood_grain="z",
    )
    add_oriented_box(
        bm, uv, col, origin, along, thick_dir,
        width - 0.14, width, thick - 0.01, thick + 0.026, z0 + 0.02, z1 - 0.02,
        MAT_TIMBER, pal=PAL_TRIM, wood_grain="z",
    )
    # Proud vertical plank ribs.
    n_ribs = max(3, int(round(width / 0.42)))
    for i in range(1, n_ribs):
        u_pos = i * width / n_ribs
        add_oriented_box(
            bm, uv, col, origin, along, thick_dir,
            u_pos - 0.024, u_pos + 0.024, thick - 0.01, thick + 0.020,
            z0 + 0.08, z1 - 0.08, MAT_TIMBER, pal=PAL_BATTEN, wood_grain="z",
        )
    # Bold dark forged-iron tapered strap hinges + pintle knuckles + ring handle.
    strap_zs = (z0 + 0.34, 0.5 * (z0 + z1) - 0.04, z1 - 0.44) if width > 1.5 else (z0 + 0.28, z1 - 0.36)
    strap_len = width * 0.78
    for hz in strap_zs:
        add_oriented_box(
            bm, uv, col, origin, along, thick_dir,
            0.02, strap_len, thick + 0.012, thick + 0.046,
            hz, hz + 0.095, MAT_IRON, pal=PAL_IRON, wood_grain="x",
        )
        # Pintle knuckle at hinge edge.
        add_oriented_box(
            bm, uv, col, origin, along, thick_dir,
            -0.05, 0.10, -0.02, thick + 0.052,
            hz - 0.015, hz + 0.115, MAT_IRON, pal=PAL_IRON,
        )
    # Forged iron pull handle near outer edge.
    hm_z = z0 + 1.15 if (z1 - z0) > 2.6 else z0 + 1.02
    add_oriented_box(
        bm, uv, col, origin, along, thick_dir,
        width - 0.28, width - 0.16, thick + 0.018, thick + 0.095,
        hm_z - 0.11, hm_z + 0.11, MAT_IRON, pal=PAL_IRON,
    )


def add_parallel_landward_stairs(bm, uv, col) -> None:
    """Compact stone landing stoop + parallel-to-facade buried sub-stairs to FOOT_LAND."""
    y_wall = Y0 - PLINTH_OUT  # -4.12
    y_front = STOOP_Y0        # -5.14

    # 1) Solid stone landing stoop outside the landward double door.
    add_box(
        bm, uv, col, STOOP_X0, STOOP_X1, y_front, y_wall + 0.08,
        FOOT_LAND, STOOP_Z, MAT_STONE, pal=PAL_STONE,
    )
    # Chamfered stone coping curb on the outer (-Y) and right (+X) edges of stoop.
    add_box(
        bm, uv, col, STOOP_X0 - 0.04, STOOP_X1 + 0.06, y_front - 0.04, y_front + 0.22,
        STOOP_Z - 0.02, STOOP_Z + 0.18, MAT_STONE, pal=PAL_STONE,
    )
    add_box(
        bm, uv, col, STOOP_X1 - 0.18, STOOP_X1 + 0.06, y_front - 0.04, y_wall + 0.06,
        STOOP_Z - 0.02, STOOP_Z + 0.18, MAT_STONE, pal=PAL_STONE,
    )
    # Threshold step at door sill (Z = 0.44 .. 0.56).
    add_box(
        bm, uv, col, LAND_X0 - 0.14, LAND_X1 + 0.14, y_wall - 0.34, y_wall + 0.12,
        STOOP_Z - 0.02, PLINTH_TOP, MAT_STONE, pal=PAL_STONE,
    )

    # 2) Parallel flight of 10 solid closed steps descending toward -X from STOOP_Z to FOOT_LAND.
    n_steps = 10
    for i in range(n_steps):
        xa = STOOP_X0 - (i + 1) * TREAD
        xb = STOOP_X0 - i * TREAD + 0.02
        z_top = STOOP_Z - (i + 1) * RISER
        if z_top < FOOT_LAND + 0.06:
            z_top = FOOT_LAND + 0.06
        add_box(
            bm, uv, col, xa, xb, y_front + 0.18, y_wall + 0.08,
            FOOT_LAND, z_top, MAT_STONE, pal=PAL_STONE,
        )

    # 3) Sloped solid outer stone cheek wall following the stair pitch cleanly into the ground.
    x_end = STOOP_X0 - n_steps * TREAD
    cheek_ring = [
        (STOOP_X0 + 0.04, FOOT_LAND),
        (STOOP_X0 + 0.04, STOOP_Z + 0.18),
        (STOOP_X0 - 0.18, STOOP_Z + 0.14),
        (x_end, FOOT_LAND + 0.18),
        (x_end, FOOT_LAND),
    ]
    add_prism_extrude_y(
        bm, uv, col, cheek_ring, y_front - 0.04, y_front + 0.20,
        MAT_STONE, pal=PAL_STONE, grad_lo=0.84, grad_hi=1.02,
    )


def add_landward_canopy(bm, uv, col) -> None:
    """Bracketed pitched Nordic timber rain-hood over the landward double door."""
    cx0, cx1 = LAND_X0 - 0.42, LAND_X1 + 0.42
    y_back = Y0 + 0.04
    y_front = Y0 - 0.88
    z_back = LAND_Z1 + 0.62
    z_front = LAND_Z1 + 0.18
    roof_ring = [
        (y_back, z_back - 0.14),
        (y_front, z_front - 0.14),
        (y_front, z_front),
        (y_back, z_back),
    ]
    add_prism_extrude_x(
        bm, uv, col, roof_ring, cx0, cx1, MAT_TIMBER, pal=PAL_ROOF, wood_grain="y"
    )
    # Trim fascia along outer hood edge.
    add_box(
        bm, uv, col, cx0 - 0.04, cx1 + 0.04, y_front - 0.05, y_front + 0.04,
        z_front - 0.18, z_front + 0.03, MAT_TIMBER, pal=PAL_TRIM, wood_grain="x",
    )
    # Two carved diagonal knee brackets supporting the hood.
    for bx in (LAND_X0 - 0.22, LAND_X1 + 0.22):
        add_beam_3d(
            bm, uv, col,
            Vector((bx, Y0 - 0.02, LAND_Z1 - 0.46)),
            Vector((bx, y_front + 0.16, z_front - 0.10)),
            0.11, 0.13, MAT_TIMBER, pal=PAL_TRIM, wood_grain="y",
        )


def add_roof_and_framing(bm, uv, col) -> None:
    """Steep two-segment bell-cast Nordic roof, battens, bargeboards, purlins & sloped rafters."""
    for y_sign in (-1.0, 1.0):
        # Upper steep slab (0 -> KNEE_Y) and lower flared eave slab (KNEE_Y -> EAVE_Y).
        pts = [
            (0.0, RIDGE_Z),
            (y_sign * KNEE_Y, KNEE_Z),
            (y_sign * EAVE_Y, EAVE_Z),
            (y_sign * EAVE_Y, EAVE_Z - ROOF_THICK),
            (y_sign * KNEE_Y, KNEE_Z - ROOF_THICK),
            (0.0, RIDGE_Z - ROOF_THICK),
        ]
        if y_sign < 0:
            pts.reverse()
        add_prism_extrude_x(
            bm, uv, col, pts, ROOF_X0, ROOF_X1,
            MAT_TIMBER, pal=PAL_ROOF, wood_grain="y", grad_lo=0.84, grad_hi=1.06,
        )

        # Proud overlapping vertical roof board battens following the two-segment slope.
        pitch = 0.92
        x = ROOF_X0 + 0.48
        while x <= ROOF_X1 - 0.40:
            # Skip battens buried inside the central waterside hoist dormer.
            if not (y_sign > 0 and -1.68 < x < 1.68):
                b_pts = [
                    (0.0, RIDGE_Z + 0.05),
                    (y_sign * KNEE_Y, KNEE_Z + 0.05),
                    (y_sign * EAVE_Y, EAVE_Z + 0.05),
                    (y_sign * EAVE_Y, EAVE_Z - 0.02),
                    (y_sign * KNEE_Y, KNEE_Z - 0.02),
                    (0.0, RIDGE_Z - 0.02),
                ]
                if y_sign < 0:
                    b_pts.reverse()
                add_prism_extrude_x(
                    bm, uv, col, b_pts, x - 0.052, x + 0.052,
                    MAT_TIMBER, pal=PAL_ROOF, wood_grain="y", grad_lo=0.80, grad_hi=1.02,
                )
            x += pitch

        # Crisp overhanging eave fascia board.
        ye = y_sign * EAVE_Y
        add_box(
            bm, uv, col, ROOF_X0 - 0.02, ROOF_X1 + 0.02,
            ye - 0.055, ye + 0.055,
            EAVE_Z - ROOF_THICK - 0.08, EAVE_Z + 0.05,
            MAT_TIMBER, pal=PAL_TRIM, wood_grain="x",
        )

        # True sloped exposed rafters tucked cleanly UNDER roof_bot_z (never poking through!).
        for rx in (-5.60, -4.20, -2.80, -1.40, 0.0, 1.40, 2.80, 4.20, 5.60):
            y_in = y_sign * (Y1 - 0.12)
            y_out = y_sign * (EAVE_Y - 0.06)
            z_in = roof_bot_z(y_in) - 0.06
            z_out = roof_bot_z(y_out) - 0.06
            add_beam_3d(
                bm, uv, col,
                Vector((rx, y_in, z_in)),
                Vector((rx, y_out, z_out)),
                0.11, 0.15, MAT_TIMBER, pal=PAL_TRIM, wood_grain="y",
            )

    # Sculpted two-segment bargeboards + subtle crossed Nordic gable finials.
    for x_edge, x_dir in ((ROOF_X0, -1.0), (ROOF_X1, 1.0)):
        xa = x_edge - x_dir * 0.02
        xb = x_edge + x_dir * 0.085
        for y_sign in (-1.0, 1.0):
            b_pts = [
                (0.0, RIDGE_Z + 0.07),
                (y_sign * KNEE_Y, KNEE_Z + 0.07),
                (y_sign * (EAVE_Y + 0.08), EAVE_Z + 0.04),
                (y_sign * (EAVE_Y + 0.08), EAVE_Z - ROOF_THICK - 0.15),
                (y_sign * KNEE_Y, KNEE_Z - ROOF_THICK - 0.13),
                (0.0, RIDGE_Z - ROOF_THICK - 0.13),
            ]
            if y_sign < 0:
                b_pts.reverse()
            add_prism_extrude_x(
                bm, uv, col, b_pts, min(xa, xb), max(xa, xb),
                MAT_TIMBER, pal=PAL_TRIM, wood_grain="y",
            )
            # Subtle crossed Nordic peak finial horns (rising cleanly to Z = 8.64 m).
            add_beam_3d(
                bm, uv, col,
                Vector((0.5 * (xa + xb), y_sign * 0.24, RIDGE_Z - 0.12)),
                Vector((0.5 * (xa + xb), -y_sign * 0.26, RIDGE_Z + 0.17)),
                0.085, 0.11, MAT_TIMBER, pal=PAL_TRIM, wood_grain="y",
            )

    # Projecting gable purlins + carved diagonal overhang brackets under both gables.
    for py in (-2.70, -1.35, 0.0, 1.35, 2.70):
        pz = roof_bot_z(py) - 0.11
        for x_wall, x_out in ((X0 + 0.12, ROOF_X0 + 0.04), (X1 - 0.12, ROOF_X1 - 0.04)):
            add_box(
                bm, uv, col, min(x_wall, x_out), max(x_wall, x_out),
                py - 0.09, py + 0.09, pz - 0.10, pz + 0.10,
                MAT_TIMBER, pal=PAL_TRIM, wood_grain="x",
            )
    for x_wall, x_dir in ((X0, -1.0), (X1, 1.0)):
        for py in (-3.75, 3.75):
            add_beam_3d(
                bm, uv, col,
                Vector((x_wall, py, WALL_TOP - 0.78)),
                Vector((x_wall + x_dir * (OVERHANG_X - 0.12), py, roof_bot_z(py) - 0.08)),
                0.12, 0.14, MAT_TIMBER, pal=PAL_TRIM, wood_grain="x",
            )

    # Heavy capped ridge beam + forged-iron ridge saddle straps.
    add_box(
        bm, uv, col, ROOF_X0 - 0.08, ROOF_X1 + 0.08, -0.16, 0.16,
        RIDGE_Z - 0.04, RIDGE_Z + 0.14, MAT_TIMBER, pal=PAL_ROOF_CAP, wood_grain="x",
    )
    for ix in (-4.8, -1.6, 1.6, 4.8):
        add_box(
            bm, uv, col, ix - 0.07, ix + 0.07, -0.19, 0.19,
            RIDGE_Z - 0.06, RIDGE_Z + 0.16, MAT_IRON, pal=PAL_IRON,
        )


def add_waterside_hoist_dormer(bm, uv, col) -> None:
    """Central waterside hoist gablet (dormer), shuttered loft hatch & cathead pulley."""
    dx0, dx1 = -1.62, 1.62
    dy_back = 1.45   # Safely inside main upper roof slope (roof_top_z(1.45) = 7.01 > 6.95)
    dy_front = Y1 + 0.12  # 4.04
    dz_base = 4.22
    dz_eave = 5.42
    dz_peak = 6.96

    # Solid dormer body + gable triangle.
    body_ring = [
        (dx0, dz_base),
        (dx1, dz_base),
        (dx1, dz_eave),
        (0.0, dz_peak - 0.18),
        (dx0, dz_eave),
    ]
    add_prism_extrude_y(
        bm, uv, col, body_ring, dy_back, dy_front,
        MAT_TIMBER, pal=PAL_WALL, wood_grain="z",
    )
    # Dormer pitched roof slabs overhanging cleanly forward (+Y) and sideways (±X).
    ov_x = 0.36
    dy_roof_f = dy_front + 0.56
    for x_sign in (-1.0, 1.0):
        r_ring = [
            (0.0, dz_peak + 0.04),
            (x_sign * (dx1 + ov_x), dz_eave - 0.24),
            (x_sign * (dx1 + ov_x), dz_eave - 0.44),
            (0.0, dz_peak - 0.16),
        ]
        if x_sign < 0:
            r_ring.reverse()
        add_prism_extrude_y(
            bm, uv, col, r_ring, dy_back - 0.15, dy_roof_f,
            MAT_TIMBER, pal=PAL_ROOF, wood_grain="x",
        )
        # Dormer bargeboards on the front edge.
        add_prism_extrude_y(
            bm, uv, col, r_ring, dy_roof_f - 0.06, dy_roof_f + 0.04,
            MAT_TIMBER, pal=PAL_TRIM, wood_grain="x",
        )
    # Dormer ridge cap.
    add_box(
        bm, uv, col, -0.11, 0.11, dy_back - 0.15, dy_roof_f + 0.06,
        dz_peak - 0.04, dz_peak + 0.10, MAT_TIMBER, pal=PAL_ROOF_CAP, wood_grain="y",
    )

    # Recessed loft loading window + ajar twin loft shutters.
    add_shuttered_window(
        bm, uv, col, "y", dy_front, dy_front - 0.24, 0.0, 1.24, 4.55, 5.72, with_shutters=True
    )

    # Projecting timber hoist cathead beam + angled strut + forged-iron pulley & hook.
    beam_y1 = dy_roof_f + 0.72
    add_box(
        bm, uv, col, -0.12, 0.12, dy_front - 0.10, beam_y1,
        dz_peak - 0.62, dz_peak - 0.40, MAT_TIMBER, pal=PAL_TRIM, wood_grain="y",
    )
    add_beam_3d(
        bm, uv, col,
        Vector((0.0, dy_front, dz_peak - 1.15)),
        Vector((0.0, beam_y1 - 0.24, dz_peak - 0.56)),
        0.11, 0.13, MAT_TIMBER, pal=PAL_TRIM, wood_grain="y",
    )
    # Iron sheave housing + pulley wheel + hanging hoist hook.
    hy = beam_y1 - 0.18
    add_box(
        bm, uv, col, -0.15, 0.15, hy - 0.14, hy + 0.14,
        dz_peak - 0.66, dz_peak - 0.36, MAT_IRON, pal=PAL_IRON,
    )
    add_oct_post(
        bm, uv, col, 0.0, hy, dz_peak - 1.06, dz_peak - 0.64,
        0.04, 0.04, MAT_IRON, PAL_IRON, sides=6,
    )
    add_box(
        bm, uv, col, -0.04, 0.04, hy - 0.12, hy + 0.10,
        dz_peak - 1.26, dz_peak - 1.04, MAT_IRON, pal=PAL_IRON,
    )


def add_boat_bay_and_slipway(bm, uv, col) -> None:
    """Deep waterside boat bay, parked double doors, quay decks, bollards & descending slipway."""
    y_out = Y1
    y_in = BOAT_CAVITY_Y

    # 1) Shadowed 3D interior boat cavern (walls, back wall, floor apron, interior ceiling joists).
    add_box(
        bm, uv, col, BOAT_X0 - 0.06, BOAT_X1 + 0.06, y_in - 0.22, y_in,
        BOAT_Z0 - 0.10, BOAT_Z1 + 0.10, MAT_TIMBER, pal=PAL_CAVITY, wood_grain="x",
    )
    add_box(
        bm, uv, col, BOAT_X0 - 0.10, BOAT_X0 + 0.08, y_in, y_out,
        BOAT_Z0 - 0.06, BOAT_Z1 + 0.08, MAT_TIMBER, pal=PAL_CAVITY, wood_grain="z",
    )
    add_box(
        bm, uv, col, BOAT_X1 - 0.08, BOAT_X1 + 0.10, y_in, y_out,
        BOAT_Z0 - 0.06, BOAT_Z1 + 0.08, MAT_TIMBER, pal=PAL_CAVITY, wood_grain="z",
    )
    add_box(
        bm, uv, col, BOAT_X0 - 0.06, BOAT_X1 + 0.06, y_in, y_out,
        BOAT_Z1 - 0.08, BOAT_Z1 + 0.10, MAT_TIMBER, pal=PAL_CAVITY, wood_grain="x",
    )
    # Interior exposed overhead loft joists for realistic depth in the hero shot.
    for jy in (2.15, 2.85, 3.45):
        add_box(
            bm, uv, col, BOAT_X0 + 0.06, BOAT_X1 - 0.06, jy - 0.08, jy + 0.08,
            BOAT_Z1 - 0.26, BOAT_Z1 - 0.06, MAT_TIMBER, pal=PAL_CAVITY, wood_grain="x",
        )
    # Interior flanking catwalks beside the indoor slipway trough.
    for sx0, sx1 in ((BOAT_X0 + 0.06, -2.55), (2.55, BOAT_X1 - 0.06)):
        add_box(
            bm, uv, col, sx0, sx1, y_in, y_out + 0.04,
            FLOOR_Z - 0.14, FLOOR_Z, MAT_TIMBER, pal=PAL_CAVITY, wood_grain="y",
        )

    # 2) Proud heavy timber boat-bay portal surround + forged-iron corner brackets.
    add_box(
        bm, uv, col, BOAT_X0 - 0.28, BOAT_X0 + 0.04, y_out - 0.08, y_out + 0.18,
        BOAT_Z0 - 0.08, BOAT_Z1 + 0.30, MAT_TIMBER, pal=PAL_TRIM, wood_grain="z",
    )
    add_box(
        bm, uv, col, BOAT_X1 - 0.04, BOAT_X1 + 0.28, y_out - 0.08, y_out + 0.18,
        BOAT_Z0 - 0.08, BOAT_Z1 + 0.30, MAT_TIMBER, pal=PAL_TRIM, wood_grain="z",
    )
    add_box(
        bm, uv, col, BOAT_X0 - 0.32, BOAT_X1 + 0.32, y_out - 0.08, y_out + 0.22,
        BOAT_Z1, BOAT_Z1 + 0.34, MAT_TIMBER, pal=PAL_TRIM, wood_grain="x",
    )
    for ix in (BOAT_X0 - 0.26, BOAT_X1 + 0.10):
        add_box(
            bm, uv, col, ix, ix + 0.16, y_out + 0.18, y_out + 0.26,
            BOAT_Z1 - 0.16, BOAT_Z1 + 0.32, MAT_IRON, pal=PAL_IRON,
        )

    # 3) Parked wide boat-bay double doors (angled 7 deg off flanking walls so quay walkways & bollards stay clear).
    hinge_y = y_out + 0.10
    leaf_w = 2.66
    add_boat_door_leaf(
        bm, uv, col,
        Vector((BOAT_X0 - 0.08, hinge_y, 0.0)),
        Vector((-1.0, 0.0, 0.0)),
        math.radians(-7.0),
        leaf_w, BOAT_Z0, BOAT_Z1, face_out_sign=1.0,
    )
    add_boat_door_leaf(
        bm, uv, col,
        Vector((BOAT_X1 + 0.08, hinge_y, 0.0)),
        Vector((1.0, 0.0, 0.0)),
        math.radians(7.0),
        leaf_w, BOAT_Z0, BOAT_Z1, face_out_sign=1.0,
    )

    # 4) Flanking waterside timber quay aprons (+Y walkways) + 4 mooring bollards + twin iron quay lanterns.
    deck_y0, deck_y1 = y_out - 0.06, 5.26
    for dx0, dx1 in ((X0 - 0.22, BOAT_X0 - 0.06), (BOAT_X1 + 0.06, X1 + 0.22)):
        n_planks = 5
        for i in range(n_planks):
            ya = deck_y0 + i * (deck_y1 - deck_y0) / n_planks
            yb = deck_y0 + (i + 1) * (deck_y1 - deck_y0) / n_planks - 0.02
            add_box(
                bm, uv, col, dx0, dx1, ya, yb, FLOOR_Z - 0.12, FLOOR_Z,
                MAT_TIMBER, pal=PAL_DECK, wood_grain="x",
            )
        # Edge bumper timber curb.
        add_box(
            bm, uv, col, dx0, dx1, deck_y1 - 0.16, deck_y1 + 0.06,
            FLOOR_Z - 0.18, FLOOR_Z + 0.12, MAT_TIMBER, pal=PAL_TRIM, wood_grain="x",
        )
    # 4 forged-iron mooring bollards on heavy base pads (strictly clear of parked doors).
    for bx, by in ((-6.05, 4.94), (-3.45, 4.94), (3.45, 4.94), (6.05, 4.94)):
        add_box(
            bm, uv, col, bx - 0.20, bx + 0.20, by - 0.20, by + 0.20,
            FLOOR_Z - 0.02, FLOOR_Z + 0.07, MAT_IRON, pal=PAL_IRON,
        )
        add_oct_post(
            bm, uv, col, bx, by, FLOOR_Z + 0.05, FLOOR_Z + 0.44,
            0.13, 0.11, MAT_IRON, PAL_IRON, sides=6,
        )
        add_oct_post(
            bm, uv, col, bx, by, FLOOR_Z + 0.42, FLOOR_Z + 0.50,
            0.16, 0.15, MAT_IRON, PAL_IRON, sides=6,
        )

    # Twin forged-iron quay wall lanterns mounted outside the parked boat doors (X = ±6.12).
    for lx in (X0 + 0.22, X1 - 0.22):
        ly, lz = y_out + 0.30, 3.25
        add_box(bm, uv, col, lx - 0.08, lx + 0.08, y_out - 0.02, ly + 0.06, lz + 0.18, lz + 0.26, MAT_IRON, pal=PAL_IRON)
        add_box(bm, uv, col, lx - 0.14, lx + 0.14, ly - 0.14, ly + 0.14, lz - 0.18, lz + 0.14, MAT_GLASS, pal=PAL_GLASS_BOT)
        add_frustum_z(
            bm, uv, col, lx - 0.06, lx + 0.06, ly - 0.06, ly + 0.06,
            lx - 0.20, lx + 0.20, ly - 0.20, ly + 0.20,
            lz + 0.12, lz + 0.26, MAT_IRON, pal=PAL_IRON,
        )
        add_box(bm, uv, col, lx - 0.16, lx + 0.16, ly - 0.16, ly + 0.16, lz - 0.24, lz - 0.16, MAT_IRON, pal=PAL_IRON)

    # 5) Descending wooden boat slipway ramp (starts inside bay, plunges into WATER_Y = -2.20 m!).
    sy_top, sz_top = 1.85, FLOOR_Z - 0.06
    sy_bot, sz_bot = 6.10, -2.42  # 22 cm below waterline so it visibly enters the fjord!
    # Twin heavy longitudinal timber keel stringers + outer raised guide rails.
    for sx, w, h, z_off, pal_use in (
        (-2.72, 0.26, 0.34, 0.16, PAL_TRIM),
        (+2.72, 0.26, 0.34, 0.16, PAL_TRIM),
        (-1.45, 0.22, 0.26, -0.06, PAL_PILE),
        (+1.45, 0.22, 0.26, -0.06, PAL_PILE),
        (0.00, 0.24, 0.24, -0.08, PAL_PILE),
    ):
        add_beam_3d(
            bm, uv, col,
            Vector((sx, sy_top, sz_top + z_off)),
            Vector((sx, sy_bot, sz_bot + z_off)),
            w, h, MAT_TIMBER, pal=pal_use, wood_grain="y",
        )
    # Horizontal boat-skid cross-sleepers / rollers along the full descent.
    n_sleepers = 11
    for i in range(n_sleepers):
        t = i / float(n_sleepers - 1)
        yy = sy_top + 0.18 + t * (sy_bot - sy_top - 0.30)
        zz = sz_top + t * (sz_bot - sz_top)
        add_box(
            bm, uv, col, -2.62, 2.62, yy - 0.13, yy + 0.13, zz - 0.09, zz + 0.07,
            MAT_TIMBER, pal=PAL_DECK, wood_grain="x",
        )


def add_waterside_trestle_and_pilings(bm, uv, col) -> None:
    """Engineered Nordic wharf trestle: octagonal pilings to Z = -4.40 m, pile caps & X-braces."""
    # Main quay & boathouse support pilings (all closed toes at FOOT_POST = -4.40 m).
    pile_specs = [
        # Mid waterside bent supporting boathouse walls (Y = 2.45)
        (-6.05, 2.45, FLOOR_Z - 0.10, 0.23, 0.27),
        (-3.15, 2.45, FLOOR_Z - 0.10, 0.23, 0.27),
        (+3.15, 2.45, FLOOR_Z - 0.10, 0.23, 0.27),
        (+6.05, 2.45, FLOOR_Z - 0.10, 0.23, 0.27),
        # Outer quay edge bent (Y = 4.65)
        (-6.05, 4.65, FLOOR_Z - 0.10, 0.24, 0.28),
        (-3.25, 4.65, FLOOR_Z - 0.10, 0.24, 0.28),
        (+3.25, 4.65, FLOOR_Z - 0.10, 0.24, 0.28),
        (+6.05, 4.65, FLOOR_Z - 0.10, 0.24, 0.28),
        # Tall slipway fender dolphins flanking the submerged ramp (Y = 5.75, rising above quay!)
        (-3.22, 5.75, FLOOR_Z + 0.62, 0.26, 0.30),
        (+3.22, 5.75, FLOOR_Z + 0.62, 0.26, 0.30),
    ]
    for cx, cy, z_top, r_top, r_bot in pile_specs:
        add_oct_post(
            bm, uv, col, cx, cy, FOOT_POST, z_top, r_bot, r_top,
            MAT_TIMBER, PAL_PILE, sides=6,
        )
        # Forged-iron tidal band collar just above waterline.
        add_oct_post(
            bm, uv, col, cx, cy, WATER_Y + 0.04, WATER_Y + 0.22,
            r_top + 0.045, r_top + 0.045, MAT_IRON, PAL_IRON, sides=6,
        )
        # Iron cap ring on the two tall fender dolphins.
        if z_top > FLOOR_Z + 0.20:
            add_oct_post(
                bm, uv, col, cx, cy, z_top - 0.14, z_top + 0.04,
                r_top + 0.03, r_top + 0.01, MAT_IRON, PAL_IRON, sides=6,
            )

    # Heavy horizontal pile-cap girders directly carrying the boathouse sill & quay decks.
    for gx0, gx1 in ((-6.45, -2.95), (2.95, 6.45)):
        add_box(bm, uv, col, gx0, gx1, 2.26, 2.64, FLOOR_Z - 0.42, FLOOR_Z - 0.08, MAT_TIMBER, pal=PAL_PILE, wood_grain="x")
        add_box(bm, uv, col, gx0, gx1, 4.46, 4.84, FLOOR_Z - 0.42, FLOOR_Z - 0.08, MAT_TIMBER, pal=PAL_PILE, wood_grain="x")
    # Longitudinal side sill girders tying stone plinth (Y=1.20) to outer quay bent (Y=5.10).
    for sx in (-6.05, -3.20, 3.20, 6.05):
        add_box(
            bm, uv, col, sx - 0.18, sx + 0.18, 1.00, 5.05,
            FLOOR_Z - 0.44, FLOOR_Z - 0.06, MAT_TIMBER, pal=PAL_PILE, wood_grain="y",
        )
    # Lower horizontal tidal wales + diagonal X-bracing between pilings (above waterline).
    z_lo = WATER_Y + 0.55  # -1.65 m
    z_hi = FLOOR_Z - 0.38  # +0.18 m
    for x_a, x_b in ((-6.05, -3.25), (3.25, 6.05)):
        add_box(bm, uv, col, x_a, x_b, 4.52, 4.78, z_lo - 0.10, z_lo + 0.10, MAT_TIMBER, pal=PAL_PILE, wood_grain="x")
        add_beam_3d(bm, uv, col, Vector((x_a, 4.65, z_lo)), Vector((x_b, 4.65, z_hi)), 0.14, 0.18, MAT_TIMBER, pal=PAL_PILE, wood_grain="x")
        add_beam_3d(bm, uv, col, Vector((x_b, 4.65, z_lo)), Vector((x_a, 4.65, z_hi)), 0.14, 0.18, MAT_TIMBER, pal=PAL_PILE, wood_grain="x")
    for sx in (-6.05, 6.05):
        add_box(bm, uv, col, sx - 0.12, sx + 0.12, 2.45, 4.65, z_lo - 0.10, z_lo + 0.10, MAT_TIMBER, pal=PAL_PILE, wood_grain="y")
        add_beam_3d(bm, uv, col, Vector((sx, 2.45, z_lo)), Vector((sx, 4.65, z_hi)), 0.14, 0.18, MAT_TIMBER, pal=PAL_PILE, wood_grain="y")
        add_beam_3d(bm, uv, col, Vector((sx, 4.65, z_lo)), Vector((sx, 2.45, z_hi)), 0.14, 0.18, MAT_TIMBER, pal=PAL_PILE, wood_grain="y")
    # Underwater slipway support cross-beam beneath the ramp at Y = 4.65.
    add_box(
        bm, uv, col, -3.35, 3.35, 4.50, 4.80, -1.65, -1.35,
        MAT_TIMBER, pal=PAL_PILE, wood_grain="x",
    )


def build_boathouse(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    px0, px1 = X0 - PLINTH_OUT, X1 + PLINTH_OUT  # -6.54 .. +6.54
    py0 = Y0 - PLINTH_OUT                         # -4.12
    py_mid = 1.25

    # 1) Battered dry-stone coastal ashlar foundation (closed bottom at FOOT_LAND = -1.60 m).
    add_frustum_z(
        bm, uv, col,
        px0, px1, py0, py_mid,
        px0 - 0.14, px1 + 0.14, py0 - 0.14, py_mid + 0.12,
        FOOT_LAND, PLINTH_TOP, MAT_STONE, pal=PAL_STONE, grad_lo=0.82, grad_hi=1.02,
    )
    # Chamfered granite water-table ledge along plinth top (broken cleanly at landward door).
    add_box(bm, uv, col, px0 - 0.05, LAND_X0 - 0.12, py0 - 0.05, Y0 + 0.06, PLINTH_TOP - 0.10, PLINTH_TOP + 0.04, MAT_STONE, pal=PAL_STONE)
    add_box(bm, uv, col, LAND_X1 + 0.12, px1 + 0.05, py0 - 0.05, Y0 + 0.06, PLINTH_TOP - 0.10, PLINTH_TOP + 0.04, MAT_STONE, pal=PAL_STONE)
    add_box(bm, uv, col, px0 - 0.05, XI0, Y0, py_mid + 0.04, PLINTH_TOP - 0.10, PLINTH_TOP + 0.04, MAT_STONE, pal=PAL_STONE)
    add_box(bm, uv, col, XI1, px1 + 0.05, Y0, py_mid + 0.04, PLINTH_TOP - 0.10, PLINTH_TOP + 0.04, MAT_STONE, pal=PAL_STONE)

    # Heavy timber sill ring wrapping the entire perimeter above the stone plinth & trestle.
    add_box(bm, uv, col, X0 - 0.08, X1 + 0.08, Y0 - 0.06, Y0 + 0.18, FLOOR_Z - 0.04, FLOOR_Z + 0.16, MAT_TIMBER, pal=PAL_TRIM, wood_grain="x")
    add_box(bm, uv, col, X0 - 0.08, BOAT_X0, Y1 - 0.18, Y1 + 0.08, FLOOR_Z - 0.04, FLOOR_Z + 0.16, MAT_TIMBER, pal=PAL_TRIM, wood_grain="x")
    add_box(bm, uv, col, BOAT_X1, X1 + 0.08, Y1 - 0.18, Y1 + 0.08, FLOOR_Z - 0.04, FLOOR_Z + 0.16, MAT_TIMBER, pal=PAL_TRIM, wood_grain="x")
    add_box(bm, uv, col, X0 - 0.08, X0 + 0.18, Y0, Y1, FLOOR_Z - 0.04, FLOOR_Z + 0.16, MAT_TIMBER, pal=PAL_TRIM, wood_grain="y")
    add_box(bm, uv, col, X1 - 0.18, X1 + 0.08, Y0, Y1, FLOOR_Z - 0.04, FLOOR_Z + 0.16, MAT_TIMBER, pal=PAL_TRIM, wood_grain="y")
    # Solid closed timber sub-floor closing the underside of both waterside wings above the trestle.
    add_box(bm, uv, col, X0 + 0.02, BOAT_X0, py_mid - 0.06, Y1, FLOOR_Z - 0.14, FLOOR_Z, MAT_TIMBER, pal=PAL_PILE, wood_grain="x")
    add_box(bm, uv, col, BOAT_X1, X1 - 0.02, py_mid - 0.06, Y1, FLOOR_Z - 0.14, FLOOR_Z, MAT_TIMBER, pal=PAL_PILE, wood_grain="x")

    # 2) Watertight board-and-batten timber walls with window & door openings.
    land_wins = [(-4.15, 1.18, 1.62, 2.86), (+4.15, 1.18, 1.62, 2.86)]
    side_wins = [(-1.65, 1.12, 1.72, 2.88), (+1.65, 1.12, 1.72, 2.88)]

    land_holes = [(LAND_X0, LAND_X1, LAND_Z0, LAND_Z1)] + [
        (uc - w * 0.5, uc + w * 0.5, z0, z1) for uc, w, z0, z1 in land_wins
    ]
    side_holes = [(uc - w * 0.5, uc + w * 0.5, z0, z1) for uc, w, z0, z1 in side_wins]

    add_solid_batten_wall(
        bm, uv, col, "y", Y1, YI1, X0, X1, PLINTH_TOP, WALL_TOP,
        [(BOAT_X0, BOAT_X1, BOAT_Z0, BOAT_Z1)],
    )
    add_solid_batten_wall(
        bm, uv, col, "y", Y0, YI0, X0, X1, PLINTH_TOP, WALL_TOP,
        land_holes,
    )
    add_solid_batten_wall(
        bm, uv, col, "x", X0, XI0, YI0, YI1, PLINTH_TOP, WALL_TOP,
        side_holes,
    )
    add_solid_batten_wall(
        bm, uv, col, "x", X1, XI1, YI0, YI1, PLINTH_TOP, WALL_TOP,
        side_holes,
    )

    # 3) Two-segment bell-cast gable walls (pentagons tucked cleanly inside roof slab) + gable loft windows.
    gable_ring = [
        (Y0, WALL_TOP - 0.04),
        (Y1, WALL_TOP - 0.04),
        (KNEE_Y, roof_bot_z(KNEE_Y) - 0.02),
        (0.0, roof_bot_z(0.0) - 0.02),
        (-KNEE_Y, roof_bot_z(KNEE_Y) - 0.02),
    ]
    add_prism_extrude_x(bm, uv, col, gable_ring, X0, XI0, MAT_TIMBER, pal=PAL_WALL, wood_grain="z")
    add_prism_extrude_x(bm, uv, col, gable_ring, XI1, X1, MAT_TIMBER, pal=PAL_WALL, wood_grain="z")
    # Horizontal timber belt course across each gable base + vertical gable battens.
    for x_wall, x_in, x_dir in ((X0, XI0, -1.0), (X1, XI1, 1.0)):
        add_box(
            bm, uv, col, min(x_wall, x_wall + x_dir * 0.09), max(x_wall, x_wall + x_dir * 0.09),
            Y0 - 0.06, Y1 + 0.06, WALL_TOP - 0.16, WALL_TOP + 0.04,
            MAT_TIMBER, pal=PAL_TRIM, wood_grain="y",
        )
        # Shuttered gable loft window on each ±X end.
        add_shuttered_window(bm, uv, col, "x", x_wall, x_in, 0.0, 1.16, 4.72, 6.04, with_shutters=True)
        # Vertical battens on gable flanking the loft window.
        for by in (-3.15, -2.45, -1.75, 1.75, 2.45, 3.15):
            z_top = roof_bot_z(by) - 0.06
            if z_top > WALL_TOP + 0.15:
                add_box(
                    bm, uv, col,
                    min(x_wall - x_dir * 0.01, x_wall + x_dir * 0.04),
                    max(x_wall - x_dir * 0.01, x_wall + x_dir * 0.04),
                    by - 0.036, by + 0.036, WALL_TOP + 0.02, z_top,
                    MAT_TIMBER, pal=PAL_BATTEN, wood_grain="z",
                )

    # Shuttered 2x2 windows on landward (-Y) and side (±X) walls.
    for uc, w, z0, z1 in land_wins:
        add_shuttered_window(bm, uv, col, "y", Y0, YI0, uc, w, z0, z1, with_shutters=True)
    for uc, w, z0, z1 in side_wins:
        add_shuttered_window(bm, uv, col, "x", X0, XI0, uc, w, z0, z1, with_shutters=True)
        add_shuttered_window(bm, uv, col, "x", X1, XI1, uc, w, z0, z1, with_shutters=True)

    # Heavy chamfered-look corner posts + wall-plate beams framing the dark tar walls.
    for cx, cy in ((X0, Y0), (X1, Y0), (X0, Y1), (X1, Y1)):
        add_box(
            bm, uv, col, cx - 0.15, cx + 0.15, cy - 0.15, cy + 0.15,
            PLINTH_TOP - 0.04, WALL_TOP + 0.08, MAT_TIMBER, pal=PAL_TRIM, wood_grain="z",
        )
    # Wall plate beams under the ±Y eaves.
    for y_s in (-1.0, 1.0):
        add_box(
            bm, uv, col, X0 - 0.14, X1 + 0.14,
            y_s * Y1 - 0.12, y_s * Y1 + 0.12,
            WALL_TOP - 0.14, WALL_TOP + 0.08, MAT_TIMBER, pal=PAL_TRIM, wood_grain="x",
        )

    # 4) Landward double door + timber canopy + parallel stone stoop & buried sub-stairs.
    add_box(bm, uv, col, LAND_X0 - 0.14, LAND_X0 + 0.02, Y0 - 0.10, Y0 + 0.06, LAND_Z0, LAND_Z1 + 0.14, MAT_TIMBER, pal=PAL_TRIM, wood_grain="z")
    add_box(bm, uv, col, LAND_X1 - 0.02, LAND_X1 + 0.14, Y0 - 0.10, Y0 + 0.06, LAND_Z0, LAND_Z1 + 0.14, MAT_TIMBER, pal=PAL_TRIM, wood_grain="z")
    add_box(bm, uv, col, LAND_X0 - 0.18, LAND_X1 + 0.18, Y0 - 0.12, Y0 + 0.06, LAND_Z1, LAND_Z1 + 0.18, MAT_TIMBER, pal=PAL_TRIM, wood_grain="x")
    # Shadowed inner doorway backing so the ajar leaf reveals depth.
    add_box(
        bm, uv, col, LAND_X0 + 0.02, LAND_X1 - 0.02, YI0 + 0.04, YI0 + 0.14,
        LAND_Z0, LAND_Z1, MAT_TIMBER, pal=PAL_CAVITY, wood_grain="z",
    )
    land_hinge_y = Y0 - 0.12
    land_leaf_w = 1.02
    add_boat_door_leaf(
        bm, uv, col,
        Vector((LAND_X0 + 0.02, land_hinge_y, 0.0)),
        Vector((1.0, 0.0, 0.0)),
        math.radians(-14.0),
        land_leaf_w, LAND_Z0, LAND_Z1, face_out_sign=-1.0,
    )
    add_boat_door_leaf(
        bm, uv, col,
        Vector((LAND_X1 - 0.02, land_hinge_y, 0.0)),
        Vector((-1.0, 0.0, 0.0)),
        math.radians(3.0),
        land_leaf_w, LAND_Z0, LAND_Z1, face_out_sign=-1.0,
    )
    add_landward_canopy(bm, uv, col)
    add_parallel_landward_stairs(bm, uv, col)

    # 5) Waterside boat bay, slipway, trestle pilings, roof & central hoist dormer.
    add_boat_bay_and_slipway(bm, uv, col)
    add_waterside_trestle_and_pilings(bm, uv, col)
    add_roof_and_framing(bm, uv, col)
    add_waterside_hoist_dormer(bm, uv, col)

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
    mod.split_angle = math.radians(45.0)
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
    by_name = {name: (rough, metal) for name, _t, rough, metal in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        rough, metal = by_name.get(mat.get("name", ""), (0.80, 0.0))
        pbr["metallicFactor"] = metal
        pbr["roughnessFactor"] = rough
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        spec = 0.45 if metal > 0.1 else (0.55 if rough < 0.35 else 0.0)
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {
            "specularFactor": spec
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


def _audit_closed_shells(all_tris: list[tuple[tuple[float, float, float], ...]]) -> tuple[int, int]:
    """Audit welded connected shells in exported glTF space; return (closed_shells, inverted_shells)."""
    def qpt(p):
        return (round(p[0], 4), round(p[1], 4), round(p[2], 4))

    adj: dict[tuple, list[int]] = defaultdict(list)
    for ti, (p0, p1, p2) in enumerate(all_tris):
        for a, b in ((qpt(p0), qpt(p1)), (qpt(p1), qpt(p2)), (qpt(p2), qpt(p0))):
            edge = (a, b) if a < b else (b, a)
            adj[edge].append(ti)

    visited = [False] * len(all_tris)
    closed = 0
    inverted = 0
    for start in range(len(all_tris)):
        if visited[start]:
            continue
        stack = [start]
        visited[start] = True
        comp: list[int] = []
        edge_counts: dict[tuple, int] = defaultdict(int)
        while stack:
            ti = stack.pop()
            comp.append(ti)
            p0, p1, p2 = all_tris[ti]
            for a, b in ((qpt(p0), qpt(p1)), (qpt(p1), qpt(p2)), (qpt(p2), qpt(p0))):
                edge = (a, b) if a < b else (b, a)
                edge_counts[edge] += 1
                for nb in adj[edge]:
                    if not visited[nb]:
                        visited[nb] = True
                        stack.append(nb)
        if all(c == 2 for c in edge_counts.values()):
            closed += 1
            vol6 = 0.0
            for ti in comp:
                p0, p1, p2 = all_tris[ti]
                cx = p1[1] * p2[2] - p1[2] * p2[1]
                cy = p1[2] * p2[0] - p1[0] * p2[2]
                cz = p1[0] * p2[1] - p1[1] * p2[0]
                vol6 += p0[0] * cx + p0[1] * cy + p0[2] * cz
            if vol6 < -1e-6:
                inverted += 1
    return closed, inverted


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
    all_tris: list[tuple[tuple[float, float, float], ...]] = []
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "TEXCOORD_0" in attrs
        assert "COLOR_0" in attrs
        assert "COLOR_1" not in attrs
        pos = _read_accessor(doc, blob, attrs["POSITION"])
        idx = _read_accessor(doc, blob, prim["indices"])
        tris += len(idx) // 3
        for t in range(0, len(idx), 3):
            all_tris.append((pos[idx[t]], pos[idx[t + 1]], pos[idx[t + 2]]))
        for p in pos:
            for k in range(3):
                mn[k] = min(mn[k], p[k])
                mx[k] = max(mx[k], p[k])
            max_r = max(max_r, math.hypot(p[0], p[2]))
        for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
            min_c0 = min(min_c0, c[0], c[1], c[2])
            max_c0 = max(max_c0, c[0], c[1], c[2])
    closed_shells, inverted_shells = _audit_closed_shells(all_tris)
    assert inverted_shells == 0, f"inverted closed shells detected: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"
    assert mn[1] <= FOOT_POST + 0.02, f"post toe miss: glTF Y min {mn[1]:.3f}"
    assert mx[1] >= HEIGHT_M - 0.08, f"ridge height miss: glTF Y max {mx[1]:.3f}"
    assert TRI_MIN <= tris <= TRI_MAX, f"triangle count {tris} outside final band ({TRI_MIN}-{TRI_MAX})"
    stats = {
        "asset_id": ASSET_ID,
        "aabb_min": [round(v, 4) for v in mn],
        "aabb_max": [round(v, 4) for v in mx],
        "size": [round(mx[i] - mn[i], 4) for i in range(3)],
        "height_above_ground_m": round(mx[1], 4),
        "buried_landward_m": FOOT_LAND,
        "buried_posts_m": round(mn[1], 4),
        "footprint_radius": round(max_r, 4),
        "tris": tris,
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "min_color0_lin": round(min_c0, 4),
        "max_color0_lin": round(max_c0, 4),
        "textures": sorted(uris),
    }
    os.makedirs(os.path.dirname(STATS_PATH), exist_ok=True)
    with open(STATS_PATH, "w", encoding="utf-8") as sf:
        json.dump(stats, sf, indent=2)
        sf.write("\n")
    return stats


def _make_flat_mat(
    name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.88 if alpha > 0.9 else 0.22
    bsdf.inputs["Metallic"].default_value = 0.0
    if alpha < 0.999:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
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
    out_img = bpy.data.images.new("_boathouse_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def _setup_preview_world(scene) -> None:
    world = scene.world or bpy.data.worlds.new("FjordFinalWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs[0].default_value = (0.46, 0.62, 0.72, 1.0)
    bg.inputs[1].default_value = 0.90
    links.new(bg.outputs["Background"], out.inputs["Surface"])
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"


def _choose_engine(scene) -> str:
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 16
            return eng
        except Exception:
            continue
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    return "CYCLES"


def render_previews(obj: bpy.types.Object) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.resolution_x = 800
    scene.render.resolution_y = 500
    _setup_preview_world(scene)
    _choose_engine(scene)

    sun_d = bpy.data.lights.new("FjordSun", type="SUN")
    sun_d.energy = 3.25
    sun_d.color = (1.0, 0.97, 0.91)
    sun_o = bpy.data.objects.new("FjordSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    fill_d = bpy.data.lights.new("FjordFill", type="SUN")
    fill_d.energy = 1.25
    fill_d.color = (0.72, 0.82, 0.92)
    fill_o = bpy.data.objects.new("FjordFill", fill_d)
    bpy.context.collection.objects.link(fill_o)

    # Solid 6 m thick studio ground slab so buried -4.40 m pilings stay cleanly underground on flat shots.
    ground_mat = _make_flat_mat("_FjordGround", hex_lin_rgba(0x4A6238))
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -3.0))
    ground = bpy.context.active_object
    ground.scale = (110.0, 110.0, 6.0)
    ground.data.materials.append(ground_mat)

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    views = [
        ((+15.8, +20.2, 7.6), (0.0, 1.2, 3.4), 32.0),
        ((-15.8, +20.2, 7.6), (0.0, 1.2, 3.4), 32.0),
        ((-15.6, -18.8, 7.4), (0.0, -1.0, 3.0), 32.0),
        ((+14.8, -18.4, 7.2), (0.0, -0.8, 2.9), 32.0),
    ]
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]
    for idx, (loc, tgt, lens) in enumerate(views):
        if idx >= 2:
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

    # Close-up waterside hero showcasing boat bay, hoist dormer, bollards & slipway with full headroom.
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    sun_o.rotation_euler = Vector((+0.44, -0.58, -0.66)).normalized().to_track_quat("-Z", "Y").to_euler()
    fill_o.rotation_euler = Vector((-0.58, -0.44, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
    _aim_camera(cam_o, (12.4, 21.8, 6.4), (0.0, 2.0, 3.8), 32.0)
    hero_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_hero.png")
    scene.render.filepath = hero_path
    bpy.ops.render.render(write_still=True)
    print(f"rendered {hero_path} with {scene.render.engine}")

    # Orthographic 4-angle flat-ground turntable.
    obj.hide_render = True
    copies = []
    pitch = 19.6
    for index, degrees in enumerate((142.0, 222.0, 312.0, 42.0)):
        dup = obj.copy()
        dup.data = obj.data
        dup.name = f"{ASSET_ID}_turn_{index}"
        bpy.context.collection.objects.link(dup)
        dup.location.x = (index - 1.5) * pitch
        dup.rotation_euler.z = math.radians(degrees)
        dup.hide_render = False
        copies.append(dup)
    bpy.context.view_layer.update()
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in copies:
        for vert in dup.data.vertices:
            world = dup.matrix_world @ vert.co
            mn.x = min(mn.x, world.x)
            mn.y = min(mn.y, world.y)
            mn.z = min(mn.z, max(0.0, world.z))
            mx.x = max(mx.x, world.x)
            mx.y = max(mx.y, world.y)
            mx.z = max(mx.z, world.z)
    centre = (mn + mx) * 0.5
    span = mx - mn
    scene.render.resolution_x = 1800
    scene.render.resolution_y = 640
    cam_o.data.type = "ORTHO"
    cam_o.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.04
    height = span.z * 1.38
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam_o.data.ortho_scale = width
    cam_o.location = centre + Vector((0.0, -(span.y * 0.5 + 24.0), span.z * 0.48))
    forward = (centre - cam_o.location).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam_o.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    turn_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_turntable.png")
    scene.render.filepath = turn_path
    bpy.ops.render.render(write_still=True)
    print(f"rendered {turn_path} with {scene.render.engine}")

    for dup in copies:
        bpy.data.objects.remove(dup, do_unlink=True)
    obj.hide_render = False
    cam_o.data.type = "PERSP"

    # 35 deg coastal hillside slope testing buried landward plinth & parallel sub-stairs to Z = -1.60 m.
    ground.hide_render = True
    ang = math.radians(35.0)
    y_pivot = -3.05  # Z = 0 at Y = -3.05 => Z = -1.46 m at stoop outer edge (-5.14), fully seated above -1.60!
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.name = "_preview_slope_35"
    slab = 10.0
    half = slab * 0.5
    slope.scale = (34.0, 34.0, slab)
    slope.rotation_euler = (ang, 0.0, 0.0)
    slope.location = (0.0, y_pivot + math.sin(ang) * half, -math.cos(ang) * half)
    slope.data.materials.append(ground_mat)
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    sun_o.rotation_euler = Vector((+0.48, +0.58, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
    fill_o.rotation_euler = Vector((-0.54, +0.50, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
    _aim_camera(cam_o, (-15.8, -23.6, 3.4), (-0.8, -3.0, 2.5), 30.0)
    slope_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_slope.png")
    scene.render.filepath = slope_path
    bpy.ops.render.render(write_still=True)
    print(f"rendered {slope_path} with {scene.render.engine}")
    bpy.data.objects.remove(slope, do_unlink=True)

    # Waterline view at Z = -2.20 m showing descending slipway & pilings entering the fjord.
    ground.hide_render = True
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -7.8, -3.0))
    land = bpy.context.active_object
    land.scale = (26.0, 18.0, 6.0)  # Land edge stops cleanly at Y = +1.20 (stone quay face)
    land.data.materials.append(ground_mat)
    water_mat = _make_flat_mat("_FjordWater", hex_lin_rgba(0x225568), alpha=0.58)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 8.2, WATER_Y))
    water = bpy.context.active_object
    water.scale = (28.0, 16.0, 1.0)
    water.data.materials.append(water_mat)
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    sun_o.rotation_euler = Vector((+0.46, -0.60, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
    fill_o.rotation_euler = Vector((-0.62, -0.46, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
    _aim_camera(cam_o, (16.4, 23.2, 2.2), (0.0, 3.0, 1.4), 29.0)
    water_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_water.png")
    scene.render.filepath = water_path
    bpy.ops.render.render(write_still=True)
    print(f"rendered {water_path} with {scene.render.engine}")

    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in (ground, land, water, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return [sheet, hero_path, turn_path, slope_path, water_path]


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    generate_textures()
    mats = make_materials()
    obj = build_boathouse(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    previews = render_previews(obj)
    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} FINAL summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Stats JSON:      {STATS_PATH}")
    print(f"Previews:        {', '.join(previews)}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"AABB min (glTF): X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f}")
    print(f"AABB max (glTF): X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(f"Size:            {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f}  height_above={mx[1]:.3f}")
    print(f"Buried depths:   landward={FOOT_LAND:.2f} m, posts={mn[1]:.3f} m")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Triangles:       {stats['tris']} (final target {TRI_MIN}-{TRI_MAX})")
    print(f"Closed shells:   {stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"COLOR_0 lin:     [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    print("PP_BOATHOUSE_FINAL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
