# SPDX-License-Identifier: CC0-1.0
"""Pass 2 riveted iron Camelback/Pratt through-truss river bridge.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Span along Blender Y (glTF Z): -16.00 m to +16.00 m (32.00 m total deck length).
- Clear roadway width along X: -3.30 m to +3.30 m (6.60 m clear carriageway;
  ~8.2 m deck/truss width, battered stone piers with upstream/downstream cutwaters).
- Rideable deck datum: top of road deck flush at exact Z = 4.00 m
  (matching future crossing `drop_m: 4.0`), with solid under-deck slab,
  longitudinal stringers, and transverse cross-girders (zero daylight leaks).
- Buried granite abutments: battered stone piers at both ends
  (Y = -16.0..-13.8 m and +13.8..+16.0 m) extending solidly down to Z = -4.50 m
  with closed bottom caps and pointed cutwater noses so they seat cleanly into
  deep 35° riverbanks.
- Chase-camera overhead headroom: clear vertical opening from Z = 4.00 m up to
  Z >= 9.80 m (>= 5.80 m clear height) across the full -3.30..+3.30 m roadway.

Pass 2 features:
- Four 512x512 seamless matte travel-poster textures (`bridge_truss_*.png`).
- Smooth shading (`face.smooth = True`) with selective 44° hard-edge splits.
- Octagonal riveted gusset plates at all panel nodes, arched entrance portal
  knee brackets, chamfered stone coping caps, beveled abutment corner pilasters,
  and pointed upstream/downstream granite cutwater noses.
- Continuous linear COLOR_0 AO (>= 0.30) for under-deck shadow, abutment base
  grounding, truss-joint shading, and sunlit upper camelback chords.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bridge_truss.py"
"""

from __future__ import annotations

import json
import math
import os
import struct

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

# ---------------------------------------------------------------------------
# Structural contract constants — 100% locked from Pass 1
# ---------------------------------------------------------------------------

SPAN_HALF = 16.00          # 32.0 m total deck span along Blender Y (glTF Z)
ROAD_HALF = 3.30           # 6.6 m clear carriageway between curbs/trusses
DECK_Z = 4.00              # Exact rideable deck top datum
DECK_SLAB_BOT = 3.66       # Solid deck slab bottom
GIRDER_BOT = 3.05          # Bottom of under-deck cross-girders / bridge seat
ABUTMENT_BOT = -4.50       # Deep buried granite abutment bottom cap

CURB_OUTER_X = 3.66        # Raised walkway/curb outer edge
CURB_TOP_Z = 4.18          # 18 cm curb step above road deck

TRUSS_X = 3.84             # Truss centerline X (±3.84 m -> ~8.12 m outer truss width)
CHORD_W = 0.44             # Main chord width along X (inner face at |X| = 3.62)
CHORD_H = 0.42             # Main chord depth along Z
LOWER_CHORD_Z = 3.68       # Lower chord centerline Z

MIN_CLEAR_HEIGHT = 5.80    # Required >= 5.80 m headroom above DECK_Z
PORTAL_CLEAR_Z = 9.95      # Actual lowest portal steel across -3.30..+3.30 m

# 6 truss bays across Y = -14.70 .. +14.70 m (4.90 m per bay)
NUM_BAYS = 6
TRUSS_SPAN_HALF = 14.70
BAY_LEN = (2.0 * TRUSS_SPAN_HALF) / NUM_BAYS  # 4.90 m
PANEL_YS = [-TRUSS_SPAN_HALF + i * BAY_LEN for i in range(NUM_BAYS + 1)]

# Camelback upper chord node heights (centerline Z) at panels 1..5
UPPER_Z_BY_PANEL = {
    1: 10.65,
    2: 11.15,
    3: 11.30,
    4: 11.15,
    5: 10.65,
}

# Material slot indices
MAT_IRON = 0
MAT_STEEL_TRIM = 1
MAT_GRANITE = 2
MAT_DECK = 3
MAT_CURB = 4

# Material definitions: (name, texture_filename, linear baseColorFactor RGB)
# Iron_Slate & Steel_Trim share `bridge_truss_iron.png`, separated cleanly by
# a mild matte linear tint so forged plates and lighter riveted trim read at 800p.
MATERIAL_SPECS = [
    ("Iron_Slate", "bridge_truss_iron.png", (0.62, 0.66, 0.72)),
    ("Steel_Trim", "bridge_truss_iron.png", (1.00, 1.00, 1.00)),
    ("Granite_Abutment", "bridge_truss_stone.png", (1.00, 1.00, 1.00)),
    ("Road_Deck", "bridge_truss_deck.png", (1.00, 1.00, 1.00)),
    ("Warm_Curb", "bridge_truss_curb.png", (1.00, 1.00, 1.00)),
]

SHARP_EDGE_ANGLE_RAD = math.radians(44.0)


# ---------------------------------------------------------------------------
# Fast vectorized 512x512 seamless procedural textures (Travel-Poster matte)
# ---------------------------------------------------------------------------


def _periodic_noise_2d(res: int, freq_x: int, freq_y: int, seed: int) -> np.ndarray:
    """Tileable 2D value noise in [0, 1] of shape (res, res)."""
    rng = np.random.default_rng(seed)
    grid = rng.random((freq_y, freq_x), dtype=np.float32)

    u = np.linspace(0.0, freq_x, res, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, freq_y, res, endpoint=False, dtype=np.float32)
    ix = np.floor(u).astype(np.int32)
    iy = np.floor(v).astype(np.int32)
    fx = u - ix
    fy = v - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    x0 = ix % freq_x
    x1 = (ix + 1) % freq_x
    y0 = iy % freq_y
    y1 = (iy + 1) % freq_y

    a = grid[np.ix_(y0, x0)]
    b = grid[np.ix_(y0, x1)]
    c = grid[np.ix_(y1, x0)]
    d = grid[np.ix_(y1, x1)]
    return (a * (1.0 - ux)[None, :] + b * ux[None, :]) * (1.0 - uy)[:, None] + (
        c * (1.0 - ux)[None, :] + d * ux[None, :]
    ) * uy[:, None]


def _fbm_2d(res: int, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
    val = np.zeros((res, res), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _periodic_noise_2d(res, fx, fy, seed + o * 101)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def _save_srgb_png(rgb_srgb: np.ndarray, out_path: str) -> str:
    """Write an (H, W, 3) float32 sRGB [0, 1] array as an 8-bit PNG via Blender."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    h, w, _ = rgb_srgb.shape
    rgb = np.clip(rgb_srgb, 0.0, 1.0)
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb

    img = bpy.data.images.new(os.path.basename(out_path), width=w, height=h, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = out_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return out_path


def generate_textures() -> dict[str, str]:
    """Generate all four 512x512 seamless travel-poster textures."""
    res = 512
    u = np.linspace(0.0, 1.0, res, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, res, endpoint=False, dtype=np.float32)[:, None]
    paths: dict[str, str] = {}

    # ------------------------------------------------------------------
    # 1) bridge_truss_iron.png — forged slate-blue steel plates + rivets
    # ------------------------------------------------------------------
    n_broad = _fbm_2d(res, 4, 4, 3, seed=11)
    n_fine = _fbm_2d(res, 16, 16, 2, seed=29)
    # Base painted forged steel (#556B82 center, sRGB ~(0.33, 0.42, 0.51))
    base = np.zeros((res, res, 3), dtype=np.float32)
    base[:, :, 0] = 0.31 + 0.07 * n_broad + 0.025 * n_fine
    base[:, :, 1] = 0.40 + 0.08 * n_broad + 0.025 * n_fine
    base[:, :, 2] = 0.49 + 0.09 * n_broad + 0.025 * n_fine

    # 2x2 riveted plate grid with crisp recessed seams + subtle top-edge highlight
    pu = (u * 2.0) % 1.0
    pv = (v * 2.0) % 1.0
    seam_u = np.minimum(pu, 1.0 - pu)
    seam_v = np.minimum(pv, 1.0 - pv)
    seam_d = np.minimum(seam_u, seam_v)

    # Subtle per-plate tonal shift
    plate_id = (np.floor(u * 2.0).astype(np.int32) + np.floor(v * 2.0).astype(np.int32)) % 2
    base += np.where(plate_id[:, :, None] == 0, 0.018, -0.014)

    # Dark recessed plate seam + crisp highlight bevel just inside the seam
    seam_mask = np.clip(1.0 - seam_d / 0.016, 0.0, 1.0)
    bevel_mask = np.clip(1.0 - np.abs(seam_d - 0.024) / 0.012, 0.0, 1.0)
    base = base * (1.0 - 0.38 * seam_mask[:, :, None]) + 0.045 * bevel_mask[:, :, None]

    # Bold rivet rows running parallel to all 4 plate edges (8 rivets per plate edge)
    rivet_hi = np.zeros((res, res), dtype=np.float32)
    rivet_sh = np.zeros((res, res), dtype=np.float32)
    inset = 0.072
    r_rad = 0.022
    steps = np.linspace(0.10, 0.90, 8, dtype=np.float32)
    for s in steps:
        for (ru, rv) in ((s, inset), (s, 1.0 - inset), (inset, s), (1.0 - inset, s)):
            du = pu - ru
            dv = pv - rv
            d2 = du * du + dv * dv
            cap = np.clip(1.0 - np.sqrt(d2) / r_rad, 0.0, 1.0)
            # Top-lit rivet dome highlight + lower-rim shadow ring
            hi = cap * np.clip(0.55 + 0.45 * ((dv - du * 0.4) / r_rad), 0.0, 1.0)
            sh = np.clip(1.0 - np.sqrt((du + 0.006) ** 2 + (dv + 0.008) ** 2) / (r_rad * 1.15), 0.0, 1.0)
            rivet_hi = np.maximum(rivet_hi, hi)
            rivet_sh = np.maximum(rivet_sh, sh * (1.0 - cap * 0.85))

    base = base * (1.0 - 0.34 * rivet_sh[:, :, None]) + 0.14 * rivet_hi[:, :, None]
    paths["bridge_truss_iron.png"] = _save_srgb_png(
        np.clip(base, 0.19, 0.84), os.path.join(TEX_DIR, "bridge_truss_iron.png")
    )

    # ------------------------------------------------------------------
    # 2) bridge_truss_stone.png — 4x4 running-bond dressed granite ashlar
    # ------------------------------------------------------------------
    courses = 4
    cols = 4
    row_idx = np.floor(v * courses).astype(np.int32)
    u_shifted = (u * cols + 0.5 * (row_idx % 2)) % cols
    col_idx = np.floor(u_shifted).astype(np.int32)
    bu = u_shifted - col_idx
    bv = (v * courses) - row_idx

    # Deterministic per-block warm/cool granite tonal step
    rng = np.random.default_rng(77)
    block_tones = rng.uniform(-0.065, 0.065, size=(courses, cols)).astype(np.float32)
    block_warm = rng.uniform(-0.025, 0.030, size=(courses, cols)).astype(np.float32)
    tone = block_tones[row_idx, col_idx]
    warm = block_warm[row_idx, col_idx]

    n_stone = _fbm_2d(res, 6, 6, 3, seed=41)
    n_grain = _fbm_2d(res, 24, 24, 2, seed=53)
    stone = np.zeros((res, res, 3), dtype=np.float32)
    stone[:, :, 0] = 0.49 + tone + warm + 0.08 * (n_stone - 0.5) + 0.03 * (n_grain - 0.5)
    stone[:, :, 1] = 0.52 + tone + 0.07 * (n_stone - 0.5) + 0.03 * (n_grain - 0.5)
    stone[:, :, 2] = 0.56 + tone - warm * 0.8 + 0.08 * (n_stone - 0.5) + 0.03 * (n_grain - 0.5)

    # Crisp dressed mortar joints + top-edge sunlit stone bevel
    edge_u = np.minimum(bu, 1.0 - bu)
    edge_v = np.minimum(bv, 1.0 - bv)
    mortar_u = np.clip(1.0 - edge_u / 0.034, 0.0, 1.0)
    mortar_v = np.clip(1.0 - edge_v / 0.052, 0.0, 1.0)
    mortar = np.maximum(mortar_u, mortar_v)

    top_bevel = np.clip(1.0 - np.abs(bv - 0.91) / 0.045, 0.0, 1.0) * (1.0 - mortar)
    bot_shade = np.clip(1.0 - np.abs(bv - 0.08) / 0.050, 0.0, 1.0) * (1.0 - mortar)

    mortar_col = np.array([0.33, 0.36, 0.39], dtype=np.float32)[None, None, :]
    stone = stone * (1.0 - mortar[:, :, None]) + mortar_col * mortar[:, :, None]
    stone += 0.055 * top_bevel[:, :, None] - 0.045 * bot_shade[:, :, None]

    paths["bridge_truss_stone.png"] = _save_srgb_png(
        np.clip(stone, 0.22, 0.85), os.path.join(TEX_DIR, "bridge_truss_stone.png")
    )

    # ------------------------------------------------------------------
    # 3) bridge_truss_deck.png — calm matte charcoal deck + expansion joints
    # ------------------------------------------------------------------
    n_deck = _fbm_2d(res, 4, 4, 3, seed=83)
    n_agg = _fbm_2d(res, 20, 20, 2, seed=97)
    deck = np.zeros((res, res, 3), dtype=np.float32)
    deck[:, :, 0] = 0.23 + 0.04 * n_deck + 0.025 * (n_agg - 0.5)
    deck[:, :, 1] = 0.25 + 0.04 * n_deck + 0.025 * (n_agg - 0.5)
    deck[:, :, 2] = 0.29 + 0.045 * n_deck + 0.025 * (n_agg - 0.5)

    # Subtle transverse expansion joints (2 per tile along V) + faint steel strip highlight
    jv = (v * 2.0) % 1.0
    jd = np.minimum(jv, 1.0 - jv)
    joint_dark = np.clip(1.0 - jd / 0.012, 0.0, 1.0)
    joint_lip = np.clip(1.0 - np.abs(jd - 0.020) / 0.010, 0.0, 1.0)
    deck = deck * (1.0 - 0.26 * joint_dark[:, :, None]) + 0.03 * joint_lip[:, :, None]

    paths["bridge_truss_deck.png"] = _save_srgb_png(
        np.clip(deck, 0.19, 0.78), os.path.join(TEX_DIR, "bridge_truss_deck.png")
    )

    # ------------------------------------------------------------------
    # 4) bridge_truss_curb.png — warm dressed sandstone/timber curb blocks
    # ------------------------------------------------------------------
    n_curb = _fbm_2d(res, 4, 8, 3, seed=131)
    n_grain_c = _fbm_2d(res, 16, 4, 2, seed=149)
    curb = np.zeros((res, res, 3), dtype=np.float32)
    curb[:, :, 0] = 0.51 + 0.07 * (n_curb - 0.5) + 0.04 * (n_grain_c - 0.5)
    curb[:, :, 1] = 0.43 + 0.06 * (n_curb - 0.5) + 0.035 * (n_grain_c - 0.5)
    curb[:, :, 2] = 0.35 + 0.05 * (n_curb - 0.5) + 0.03 * (n_grain_c - 0.5)

    # Dressed curb block joints along V (4 blocks per tile) + beveled edge band along U
    cu = (u * 2.0) % 1.0
    cv = (v * 4.0) % 1.0
    c_joint_v = np.clip(1.0 - np.minimum(cv, 1.0 - cv) / 0.028, 0.0, 1.0)
    c_joint_u = np.clip(1.0 - np.minimum(cu, 1.0 - cu) / 0.022, 0.0, 1.0)
    c_seam = np.maximum(c_joint_v, c_joint_u * 0.7)
    c_hi = np.clip(1.0 - np.abs(cu - 0.08) / 0.045, 0.0, 1.0) * (1.0 - c_seam)

    curb = curb * (1.0 - 0.32 * c_seam[:, :, None]) + 0.055 * c_hi[:, :, None]

    paths["bridge_truss_curb.png"] = _save_srgb_png(
        np.clip(curb, 0.22, 0.85), os.path.join(TEX_DIR, "bridge_truss_curb.png")
    )

    return paths


# ---------------------------------------------------------------------------
# Continuous COLOR_0 AO (sRGB -> exports linear >= 0.30)
# ---------------------------------------------------------------------------


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def ao_color_for_point(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float, float, float]:
    """Smooth, continuous sRGB vertex AO (exports to linear COLOR_0 >= 0.32)."""
    up_factor = 0.5 + 0.5 * clamp(n.z, -1.0, 1.0)

    # Distance to nearest truss panel joint for subtle riveted joint contact shading
    nearest_panel_dy = min(abs(p.y - py) for py in PANEL_YS)
    joint_ao = 0.94 + 0.06 * clamp(nearest_panel_dy / 0.75, 0.0, 1.0)

    if mat_idx == MAT_GRANITE:
        # Deeper grounding toward buried base Z = -4.50, crisp highlight on upper caps
        h_t = clamp((p.z - ABUTMENT_BOT) / (4.80 - ABUTMENT_BOT), 0.0, 1.0)
        v = 0.62 + 0.23 * h_t + 0.11 * up_factor
        # Slight under-deck shadow right under bridge seat
        if p.z > 2.20 and abs(p.x) < 3.60 and abs(p.y) < 14.90:
            v -= 0.06
    elif mat_idx == MAT_DECK:
        # Calm deck with gentle curb-gutter contact shading
        edge_t = clamp(abs(p.x) / ROAD_HALF, 0.0, 1.0)
        v = 0.90 - 0.11 * (edge_t ** 2.4) + 0.05 * up_factor
    elif mat_idx == MAT_CURB:
        v = 0.76 + 0.18 * up_factor
    else:
        # Forged iron & lighter trim: under-deck shaded, upper camelback chords sunlit
        h_t = clamp((p.z - GIRDER_BOT) / (11.5 - GIRDER_BOT), 0.0, 1.0)
        v = (0.64 + 0.19 * h_t + 0.14 * up_factor) * joint_ao
        if p.z < DECK_SLAB_BOT - 0.02:
            v *= 0.92

    # Keep sRGB >= 0.61 (linear >= 0.33, well above 0.27 floor) and <= 0.97
    v = clamp(v, 0.61, 0.97)
    return (v, v, v, 1.0)


# ---------------------------------------------------------------------------
# Outward-wound BMesh builders (default smooth shading + clean world UVs)
# ---------------------------------------------------------------------------


def _uv_scale_for_mat(mat_idx: int) -> tuple[float, float]:
    if mat_idx == MAT_GRANITE:
        # 4x4 ashlar sheet -> 1 tile = 2.4 m wide x 1.36 m tall
        return (1.0 / 2.40, 1.0 / 1.36)
    if mat_idx == MAT_DECK:
        return (1.0 / 3.30, 1.0 / 4.90)
    if mat_idx == MAT_CURB:
        return (1.0 / 0.80, 1.0 / 2.45)
    # Iron plates & trim
    return (1.0 / 1.60, 1.0 / 1.60)


def _assign_face_uv_col(
    face: bmesh.types.BMFace,
    uv_layer,
    col_layer,
    mat_idx: int,
) -> None:
    n = face.normal
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    su, sv = _uv_scale_for_mat(mat_idx)
    for loop in face.loops:
        p = loop.vert.co
        if az >= ax and az >= ay:
            u, v = p.x * su, p.y * sv
        elif ax >= ay:
            u, v = p.y * su, p.z * sv
        else:
            u, v = p.x * su, p.z * sv
        loop[uv_layer].uv = (u, v)
        loop[col_layer] = ao_color_for_point(p, n, mat_idx)


def add_poly(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    expected_normal: Vector,
    mat_idx: int,
) -> bmesh.types.BMFace:
    verts = [bm.verts.new(p) for p in pts]
    face = bm.faces.new(verts)
    face.normal_update()
    if face.normal.dot(expected_normal) < 0.0:
        face.normal_flip()
        face.normal_update()
    face.material_index = mat_idx
    face.smooth = True  # Default smooth shading; selective 44° edge-split handles hard corners
    _assign_face_uv_col(face, uv_layer, col_layer, mat_idx)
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
) -> None:
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    if z0 > z1:
        z0, z1 = z1, z0

    p000 = Vector((x0, y0, z0))
    p100 = Vector((x1, y0, z0))
    p110 = Vector((x1, y1, z0))
    p010 = Vector((x0, y1, z0))
    p001 = Vector((x0, y0, z1))
    p101 = Vector((x1, y0, z1))
    p111 = Vector((x1, y1, z1))
    p011 = Vector((x0, y1, z1))

    add_poly(bm, uv_layer, col_layer, [p001, p101, p111, p011], Vector((0, 0, 1)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [p000, p010, p110, p100], Vector((0, 0, -1)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [p000, p100, p101, p001], Vector((0, -1, 0)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [p110, p010, p011, p111], Vector((0, 1, 0)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [p010, p000, p001, p011], Vector((-1, 0, 0)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [p100, p110, p111, p101], Vector((1, 0, 0)), mat_idx)


def add_frustum(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    bot_rect: tuple[float, float, float, float],
    top_rect: tuple[float, float, float, float],
    z0: float,
    z1: float,
    mat_idx: int,
) -> None:
    bx0, bx1, by0, by1 = bot_rect
    tx0, tx1, ty0, ty1 = top_rect
    b00 = Vector((bx0, by0, z0))
    b10 = Vector((bx1, by0, z0))
    b11 = Vector((bx1, by1, z0))
    b01 = Vector((bx0, by1, z0))
    t00 = Vector((tx0, ty0, z1))
    t10 = Vector((tx1, ty0, z1))
    t11 = Vector((tx1, ty1, z1))
    t01 = Vector((tx0, ty1, z1))

    add_poly(bm, uv_layer, col_layer, [t00, t10, t11, t01], Vector((0, 0, 1)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [b00, b01, b11, b10], Vector((0, 0, -1)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [b00, b10, t10, t00], Vector((0, -1, 0)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [b11, b01, t01, t11], Vector((0, 1, 0)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [b01, b00, t00, t01], Vector((-1, 0, 0)), mat_idx)
    add_poly(bm, uv_layer, col_layer, [b10, b11, t11, t10], Vector((1, 0, 0)), mat_idx)


def add_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    p0: Vector,
    p1: Vector,
    width_u: float,
    height_v: float,
    mat_idx: int,
    up_hint: Vector = Vector((0.0, 0.0, 1.0)),
    extend: float = 0.0,
) -> None:
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    t = axis / length
    a = p0 - t * extend
    b = p1 + t * extend

    ref = Vector((1.0, 0.0, 0.0)) if abs(t.dot(up_hint)) > 0.96 else up_hint
    u = t.cross(ref).normalized()
    v = u.cross(t).normalized()

    hu, hv = width_u * 0.5, height_v * 0.5
    c00 = -u * hu - v * hv
    c10 = +u * hu - v * hv
    c11 = +u * hu + v * hv
    c01 = -u * hu + v * hv

    a00, a10, a11, a01 = a + c00, a + c10, a + c11, a + c01
    b00, b10, b11, b01 = b + c00, b + c10, b + c11, b + c01

    add_poly(bm, uv_layer, col_layer, [a00, a01, a11, a10], -t, mat_idx)
    add_poly(bm, uv_layer, col_layer, [b00, b10, b11, b01], t, mat_idx)
    add_poly(bm, uv_layer, col_layer, [a00, a10, b10, b00], -v, mat_idx)
    add_poly(bm, uv_layer, col_layer, [a11, a01, b01, b11], v, mat_idx)
    add_poly(bm, uv_layer, col_layer, [a10, a11, b11, b10], u, mat_idx)
    add_poly(bm, uv_layer, col_layer, [a01, a00, b00, b01], -u, mat_idx)


def add_octagonal_gusset(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    cz: float,
    thick_x: float,
    hy: float,
    hz_down: float,
    hz_up: float,
    chamfer: float,
    mat_idx: int,
) -> None:
    """Chamfered octagonal riveted steel gusset plate oriented in the YZ truss plane."""
    hx = thick_x * 0.5
    # 8-point CCW outline in (y, z)
    yz_pts = [
        (cy - hy + chamfer, cz - hz_down),
        (cy + hy - chamfer, cz - hz_down),
        (cy + hy, cz - hz_down + chamfer),
        (cy + hy, cz + hz_up - chamfer),
        (cy + hy - chamfer, cz + hz_up),
        (cy - hy + chamfer, cz + hz_up),
        (cy - hy, cz + hz_up - chamfer),
        (cy - hy, cz - hz_down + chamfer),
    ]
    left_pts = [Vector((cx - hx, y, z)) for (y, z) in yz_pts]
    right_pts = [Vector((cx + hx, y, z)) for (y, z) in yz_pts]

    add_poly(bm, uv_layer, col_layer, list(reversed(left_pts)), Vector((-1, 0, 0)), mat_idx)
    add_poly(bm, uv_layer, col_layer, right_pts, Vector((1, 0, 0)), mat_idx)

    n = len(yz_pts)
    for i in range(n):
        j = (i + 1) % n
        dy = yz_pts[j][0] - yz_pts[i][0]
        dz = yz_pts[j][1] - yz_pts[i][1]
        out_n = Vector((0.0, dz, -dy)).normalized()
        add_poly(
            bm,
            uv_layer,
            col_layer,
            [left_pts[i], left_pts[j], right_pts[j], right_pts[i]],
            out_n,
            mat_idx,
        )


def add_cutwater_nose(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    side_x: float,
    x_base_root: float,
    x_top_root: float,
    protrusion_bot: float,
    protrusion_top: float,
    y_center: float,
    half_y: float,
    z_bot: float,
    z_shoulder: float,
    z_apex: float,
    mat_idx: int,
) -> None:
    """Pointed upstream/downstream granite cutwater nose with sloped stone hood."""
    # Triangular prism shaft from z_bot to z_shoulder, topped by a triangular pyramid hood to z_apex
    b_back0 = Vector((side_x * x_base_root, y_center - half_y, z_bot))
    b_back1 = Vector((side_x * x_base_root, y_center + half_y, z_bot))
    b_tip = Vector((side_x * (x_base_root + protrusion_bot), y_center, z_bot))

    t_back0 = Vector((side_x * x_top_root, y_center - half_y * 0.90, z_shoulder))
    t_back1 = Vector((side_x * x_top_root, y_center + half_y * 0.90, z_shoulder))
    t_tip = Vector((side_x * (x_top_root + protrusion_top), y_center, z_shoulder))

    hood_apex = Vector((side_x * x_top_root, y_center, z_apex))

    # Closed bottom cap at z_bot = -4.50 m
    add_poly(bm, uv_layer, col_layer, [b_back0, b_back1, b_tip], Vector((0, 0, -1)), mat_idx)
    # Two battered pointed side faces
    add_poly(bm, uv_layer, col_layer, [b_back0, b_tip, t_tip, t_back0], Vector((side_x, -1.0, 0.0)).normalized(), mat_idx)
    add_poly(bm, uv_layer, col_layer, [b_tip, b_back1, t_back1, t_tip], Vector((side_x, 1.0, 0.0)).normalized(), mat_idx)
    # Sloped triangular stone hood faces (water-shedding cap)
    add_poly(bm, uv_layer, col_layer, [t_back0, t_tip, hood_apex], Vector((side_x, -0.7, 1.0)).normalized(), mat_idx)
    add_poly(bm, uv_layer, col_layer, [t_tip, t_back1, hood_apex], Vector((side_x, 0.7, 1.0)).normalized(), mat_idx)


# ---------------------------------------------------------------------------
# Bridge structural assemblies (Pass 2 polished)
# ---------------------------------------------------------------------------


def build_abutments(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Battered granite abutments to Z = -4.50 m with cutwater noses, pilasters & chamfered caps."""
    for sign in (-1.0, 1.0):
        y_outer = sign * SPAN_HALF
        y_inner_top = sign * 13.80
        y_inner_bot = sign * 13.30
        by0, by1 = sorted((y_inner_bot, y_outer))
        ty0, ty1 = sorted((y_inner_top, y_outer))

        # 1) Main battered granite pier shaft: Z = -4.50 .. 2.72 m
        add_frustum(
            bm,
            uv_layer,
            col_layer,
            bot_rect=(-4.36, 4.36, by0, by1),
            top_rect=(-4.10, 4.10, ty0, ty1),
            z0=ABUTMENT_BOT,
            z1=2.72,
            mat_idx=MAT_GRANITE,
        )

        # 2) Chamfered projecting bridge-seat coping belt course: Z = 2.72 .. 3.05 m
        cy0, cy1 = sorted((sign * 13.70, y_outer))
        add_frustum(
            bm,
            uv_layer,
            col_layer,
            bot_rect=(-4.12, 4.12, ty0, ty1),
            top_rect=(-4.22, 4.22, cy0, cy1),
            z0=2.72,
            z1=2.84,
            mat_idx=MAT_GRANITE,
        )
        add_box(bm, uv_layer, col_layer, -4.22, 4.22, cy0, cy1, 2.84, GIRDER_BOT, MAT_GRANITE)

        # 3) Approach backwall supporting road slab behind bearings: Z = 3.05 .. 3.66 m
        wy0, wy1 = sorted((sign * 15.05, y_outer))
        add_box(bm, uv_layer, col_layer, -4.12, 4.12, wy0, wy1, GIRDER_BOT, DECK_SLAB_BOT, MAT_GRANITE)

        # 4) Beveled corner pilasters on the river-facing corners of the abutment
        for side in (-1.0, 1.0):
            # Vertical battered corner pilaster flush on the river face
            px_in = side * 3.48
            px_out = side * 4.18
            px0, px1 = sorted((px_in, px_out))
            pby0, pby1 = sorted((sign * 13.18, sign * 13.95))
            pty0, pty1 = sorted((sign * 13.68, sign * 14.32))
            add_frustum(
                bm,
                uv_layer,
                col_layer,
                bot_rect=(px0 - 0.10, px1 + 0.10, pby0, pby1),
                top_rect=(px0, px1, pty0, pty1),
                z0=ABUTMENT_BOT,
                z1=2.72,
                mat_idx=MAT_GRANITE,
            )

        # 5) Pointed upstream (+X) and downstream (-X) granite cutwater noses
        #    Centered along the lower abutment body, staying strictly inside |Y| <= 16.00 m
        cut_y_center = sign * 14.65
        for side in (-1.0, 1.0):
            add_cutwater_nose(
                bm,
                uv_layer,
                col_layer,
                side_x=side,
                x_base_root=4.34,
                x_top_root=4.08,
                protrusion_bot=0.72,
                protrusion_top=0.58,
                y_center=cut_y_center,
                half_y=0.92,
                z_bot=ABUTMENT_BOT,
                z_shoulder=2.20,
                z_apex=2.72,
                mat_idx=MAT_GRANITE,
            )

        # 6) Flanking stone entrance corner pylons with stepped base & chamfered capstone
        #    Strictly outside |X| >= 3.40 m so the 6.6 m carriageway is 100% clear.
        py0, py1 = sorted((sign * 15.10, y_outer))
        for side in (-1.0, 1.0):
            x0, x1 = sorted((side * 3.42, side * 4.20))
            # Lower plinth
            add_box(bm, uv_layer, col_layer, x0, x1, py0, py1, GIRDER_BOT, 4.18, MAT_GRANITE)
            # Slightly inset upper shaft for crisp masonry reveal
            add_box(
                bm,
                uv_layer,
                col_layer,
                x0 + 0.04,
                x1 - 0.04,
                py0 + 0.04,
                py1 - 0.04,
                4.18,
                4.56,
                MAT_GRANITE,
            )
            # Overhanging chamfered stone coping cap (two-tier pyramidal finish, clamped to ±SPAN_HALF)
            cap_y0 = max(-SPAN_HALF, py0 - 0.03)
            cap_y1 = min(SPAN_HALF, py1 + 0.03)
            add_box(
                bm,
                uv_layer,
                col_layer,
                x0 - 0.03,
                x1 + 0.03,
                cap_y0,
                cap_y1,
                4.56,
                4.66,
                MAT_GRANITE,
            )
            add_frustum(
                bm,
                uv_layer,
                col_layer,
                bot_rect=(x0 - 0.03, x1 + 0.03, cap_y0, cap_y1),
                top_rect=(x0 + 0.14, x1 - 0.14, cap_y0 + 0.14, cap_y1 - 0.14),
                z0=4.66,
                z1=4.84,
                mat_idx=MAT_GRANITE,
            )


def build_deck_and_understructure(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Solid road deck at exact Z = 4.00 m, chamfered curbs, cross-girders, and bearings."""
    # 1) Main rideable carriageway slab: X = -3.30..+3.30, Y = -16..+16, top EXACTLY Z = 4.00
    add_box(
        bm,
        uv_layer,
        col_layer,
        -ROAD_HALF,
        ROAD_HALF,
        -SPAN_HALF,
        SPAN_HALF,
        DECK_SLAB_BOT,
        DECK_Z,
        MAT_DECK,
    )

    # 2) Raised warm dressed sandstone/timber curbs with beveled inner wheel-guard chamfer
    for side in (-1.0, 1.0):
        # Lower vertical curb face up to Z = 4.13 m
        x_in = side * ROAD_HALF
        x_out = side * CURB_OUTER_X
        x0, x1 = sorted((x_in, x_out))
        add_box(bm, uv_layer, col_layer, x0, x1, -SPAN_HALF, SPAN_HALF, DECK_SLAB_BOT, 4.13, MAT_CURB)
        # Beveled top curb coping: Z = 4.13 .. 4.18 m
        tx_in = side * (ROAD_HALF + 0.04)
        tx0, tx1 = sorted((tx_in, x_out))
        add_frustum(
            bm,
            uv_layer,
            col_layer,
            bot_rect=(x0, x1, -SPAN_HALF, SPAN_HALF),
            top_rect=(tx0, tx1, -SPAN_HALF, SPAN_HALF),
            z0=4.13,
            z1=CURB_TOP_Z,
            mat_idx=MAT_CURB,
        )

    # 3) Solid dark steel under-deck soffit plate (zero daylight leaks)
    add_box(
        bm,
        uv_layer,
        col_layer,
        -(TRUSS_X + CHORD_W * 0.5),
        TRUSS_X + CHORD_W * 0.5,
        -TRUSS_SPAN_HALF,
        TRUSS_SPAN_HALF,
        DECK_SLAB_BOT - 0.08,
        DECK_SLAB_BOT,
        MAT_IRON,
    )

    # 4) Heavy transverse floor-beams (cross-girders) at every panel point
    for y in PANEL_YS:
        add_box(
            bm,
            uv_layer,
            col_layer,
            -(TRUSS_X + CHORD_W * 0.5),
            TRUSS_X + CHORD_W * 0.5,
            y - 0.17,
            y + 0.17,
            GIRDER_BOT,
            DECK_SLAB_BOT,
            MAT_IRON,
        )
        add_box(
            bm,
            uv_layer,
            col_layer,
            -(TRUSS_X + CHORD_W * 0.5),
            TRUSS_X + CHORD_W * 0.5,
            y - 0.24,
            y + 0.24,
            GIRDER_BOT - 0.06,
            GIRDER_BOT,
            MAT_STEEL_TRIM,
        )

    # 5) Mid-bay secondary transverse cross-beams
    for i in range(NUM_BAYS):
        ym = 0.5 * (PANEL_YS[i] + PANEL_YS[i + 1])
        add_box(
            bm,
            uv_layer,
            col_layer,
            -TRUSS_X,
            TRUSS_X,
            ym - 0.10,
            ym + 0.10,
            GIRDER_BOT + 0.16,
            DECK_SLAB_BOT,
            MAT_IRON,
        )

    # 6) Longitudinal under-deck stringers (4 steel beams)
    for sx in (-2.40, -0.80, 0.80, 2.40):
        add_box(
            bm,
            uv_layer,
            col_layer,
            sx - 0.10,
            sx + 0.10,
            -TRUSS_SPAN_HALF,
            TRUSS_SPAN_HALF,
            GIRDER_BOT + 0.18,
            DECK_SLAB_BOT,
            MAT_IRON,
        )

    # 7) Cast-iron rocker bearing pedestals at the 4 truss ends on the granite seats
    for side in (-1.0, 1.0):
        cx = side * TRUSS_X
        for y_end in (-TRUSS_SPAN_HALF, TRUSS_SPAN_HALF):
            # Base plate
            add_box(
                bm,
                uv_layer,
                col_layer,
                cx - 0.36,
                cx + 0.36,
                y_end - 0.48,
                y_end + 0.48,
                GIRDER_BOT,
                GIRDER_BOT + 0.10,
                MAT_IRON,
            )
            # Tapered rocker saddle
            add_frustum(
                bm,
                uv_layer,
                col_layer,
                bot_rect=(cx - 0.30, cx + 0.30, y_end - 0.40, y_end + 0.40),
                top_rect=(cx - 0.24, cx + 0.24, y_end - 0.30, y_end + 0.30),
                z0=GIRDER_BOT + 0.10,
                z1=LOWER_CHORD_Z - CHORD_H * 0.5,
                mat_idx=MAT_STEEL_TRIM,
            )


def build_truss_sides(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Left & right riveted Camelback/Pratt trusses, octagonal gussets, and guard railings."""
    for side in (-1.0, 1.0):
        x = side * TRUSS_X

        # Lower main chord + steel trim top/bottom flange plates
        add_box(
            bm,
            uv_layer,
            col_layer,
            x - CHORD_W * 0.5,
            x + CHORD_W * 0.5,
            -TRUSS_SPAN_HALF - 0.35,
            TRUSS_SPAN_HALF + 0.35,
            LOWER_CHORD_Z - CHORD_H * 0.5,
            LOWER_CHORD_Z + CHORD_H * 0.5,
            MAT_IRON,
        )
        for z_off in (-CHORD_H * 0.5 - 0.045, CHORD_H * 0.5):
            add_box(
                bm,
                uv_layer,
                col_layer,
                x - CHORD_W * 0.58,
                x + CHORD_W * 0.58,
                -TRUSS_SPAN_HALF - 0.35,
                TRUSS_SPAN_HALF + 0.35,
                LOWER_CHORD_Z + z_off,
                LOWER_CHORD_Z + z_off + 0.045,
                MAT_STEEL_TRIM,
            )

        bot_nodes = [Vector((x, y, LOWER_CHORD_Z)) for y in PANEL_YS]
        top_nodes = {i: Vector((x, PANEL_YS[i], z)) for i, z in UPPER_Z_BY_PANEL.items()}

        # Inclined heavy end posts (0 -> 1 and 6 -> 5) + outer trim cover flange
        for (a, b) in ((bot_nodes[0], top_nodes[1]), (bot_nodes[6], top_nodes[5])):
            add_beam(bm, uv_layer, col_layer, a, b, CHORD_W, CHORD_H, MAT_IRON, extend=0.14)
            add_beam(
                bm,
                uv_layer,
                col_layer,
                a + Vector((0, 0, 0.22)),
                b + Vector((0, 0, 0.22)),
                CHORD_W + 0.08,
                0.06,
                MAT_STEEL_TRIM,
                extend=0.16,
            )

        # Camelback arched upper chord segments (1->2->3->4->5) + riveted top flange cap
        for i in (1, 2, 3, 4):
            p0, p1 = top_nodes[i], top_nodes[i + 1]
            add_beam(bm, uv_layer, col_layer, p0, p1, CHORD_W, CHORD_H, MAT_IRON, extend=0.12)
            add_beam(
                bm,
                uv_layer,
                col_layer,
                p0 + Vector((0, 0, CHORD_H * 0.5 + 0.03)),
                p1 + Vector((0, 0, CHORD_H * 0.5 + 0.03)),
                CHORD_W + 0.09,
                0.06,
                MAT_STEEL_TRIM,
                extend=0.14,
            )

        # Vertical posts at interior panels 1..5
        for i in (1, 2, 3, 4, 5):
            post_w = 0.34 if i in (1, 5) else 0.30
            add_beam(bm, uv_layer, col_layer, bot_nodes[i], top_nodes[i], post_w, post_w, MAT_IRON)

        # Main Pratt tension diagonals (sloping down toward center)
        for top_i, bot_i in ((1, 2), (2, 3), (4, 3), (5, 4)):
            add_beam(bm, uv_layer, col_layer, top_nodes[top_i], bot_nodes[bot_i], 0.26, 0.26, MAT_IRON)

        # Center-bay counter-diagonals
        for top_i, bot_i in ((3, 2), (3, 4)):
            add_beam(bm, uv_layer, col_layer, top_nodes[top_i], bot_nodes[bot_i], 0.18, 0.18, MAT_STEEL_TRIM)

        # Distinct octagonal riveted steel gusset plates at every lower and upper panel joint
        # Outer and inner gusset cheeks sandwich the chord (innermost face stays at |X| >= 3.55 m)
        for i, bn in enumerate(bot_nodes):
            hy = 0.62 if i in (0, 6) else 0.56
            hz_up = 0.66 if i in (0, 6) else 0.60
            for cheek in (-1.0, 1.0):
                gx = x + cheek * (CHORD_W * 0.5 + 0.035)
                add_octagonal_gusset(
                    bm,
                    uv_layer,
                    col_layer,
                    cx=gx,
                    cy=bn.y,
                    cz=bn.z,
                    thick_x=0.055,
                    hy=hy,
                    hz_down=0.22,
                    hz_up=hz_up,
                    chamfer=0.16,
                    mat_idx=MAT_STEEL_TRIM,
                )

        for i, tn in top_nodes.items():
            hy = 0.64 if i in (1, 5) else 0.56
            for cheek in (-1.0, 1.0):
                gx = x + cheek * (CHORD_W * 0.5 + 0.035)
                add_octagonal_gusset(
                    bm,
                    uv_layer,
                    col_layer,
                    cx=gx,
                    cy=tn.y,
                    cz=tn.z,
                    thick_x=0.055,
                    hy=hy,
                    hz_down=0.58,
                    hz_up=0.26,
                    chamfer=0.16,
                    mat_idx=MAT_STEEL_TRIM,
                )

        # Side guard railings along curb (|X| = 3.48 m, strictly outside ±3.30 m)
        rx = side * 3.48
        add_box(bm, uv_layer, col_layer, rx - 0.055, rx + 0.055, -15.12, 15.12, 5.02, 5.11, MAT_STEEL_TRIM)
        add_box(bm, uv_layer, col_layer, rx - 0.04, rx + 0.04, -15.12, 15.12, 4.58, 4.65, MAT_IRON)
        num_posts = 13
        for k in range(num_posts):
            py = -14.70 + k * (29.40 / (num_posts - 1))
            add_box(bm, uv_layer, col_layer, rx - 0.045, rx + 0.045, py - 0.045, py + 0.045, CURB_TOP_Z, 5.04, MAT_IRON)


def build_overhead_bracing(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Heavy portal frames with arched iron knee brackets + upper struts + X-bracing.

    CRITICAL HEADROOM RULE:
    Every piece of overhead geometry spanning inside |X| <= 3.30 m MUST stay
    at Z >= PORTAL_CLEAR_Z (9.95 m), guaranteeing >= 5.95 m (> 5.80 m) clear
    chase-camera headroom above DECK_Z = 4.00 m.
    """
    # 1) Heavy riveted entrance portal frames at panels 1 and 5 (Y = ±9.80 m)
    for idx in (1, 5):
        y = PANEL_YS[idx]
        z_top = UPPER_Z_BY_PANEL[idx]  # 10.65 m

        # Lower portal chord (bottom at exact PORTAL_CLEAR_Z = 9.95 m)
        add_box(
            bm,
            uv_layer,
            col_layer,
            -TRUSS_X,
            TRUSS_X,
            y - 0.16,
            y + 0.16,
            PORTAL_CLEAR_Z,
            PORTAL_CLEAR_Z + 0.22,
            MAT_IRON,
        )
        # Upper portal chord
        add_box(
            bm,
            uv_layer,
            col_layer,
            -TRUSS_X,
            TRUSS_X,
            y - 0.18,
            y + 0.18,
            z_top - 0.03,
            z_top + 0.23,
            MAT_IRON,
        )
        # Heroic chamfered portal crest bar on top
        add_frustum(
            bm,
            uv_layer,
            col_layer,
            bot_rect=(-TRUSS_X - 0.24, TRUSS_X + 0.24, y - 0.23, y + 0.23),
            top_rect=(-TRUSS_X - 0.16, TRUSS_X + 0.16, y - 0.18, y + 0.18),
            z0=z_top + 0.23,
            z1=z_top + 0.34,
            mat_idx=MAT_STEEL_TRIM,
        )
        # Center decorative riveted nameplate medallion on portal face (above PORTAL_CLEAR_Z)
        add_box(
            bm,
            uv_layer,
            col_layer,
            -0.88,
            0.88,
            y - 0.20,
            y + 0.20,
            PORTAL_CLEAR_Z + 0.12,
            z_top + 0.16,
            MAT_STEEL_TRIM,
        )

        # Portal lattice web (verticals + X-braces between Z = 10.17 and Z = 10.65)
        web_z0 = PORTAL_CLEAR_Z + 0.16
        web_z1 = z_top + 0.02
        xs = [-3.30, -2.20, -1.10, 0.0, 1.10, 2.20, 3.30]
        for wx in xs:
            add_box(bm, uv_layer, col_layer, wx - 0.06, wx + 0.06, y - 0.09, y + 0.09, web_z0, web_z1, MAT_STEEL_TRIM)
        for j in range(len(xs) - 1):
            p_bl = Vector((xs[j], y, web_z0))
            p_br = Vector((xs[j + 1], y, web_z0))
            p_tl = Vector((xs[j], y, web_z1))
            p_tr = Vector((xs[j + 1], y, web_z1))
            add_beam(bm, uv_layer, col_layer, p_bl, p_tr, 0.10, 0.10, MAT_IRON, up_hint=Vector((0, 1, 0)))
            add_beam(bm, uv_layer, col_layer, p_tl, p_br, 0.10, 0.10, MAT_IRON, up_hint=Vector((0, 1, 0)))

        # Subtle decorative iron ARCHED knee brackets at both entrance portals!
        # Concave 4-segment arch running from (|X| = 3.68, Z = 8.75) up to (|X| = 3.36, Z = 10.02),
        # staying strictly outside |X| >= 3.34 m everywhere below PORTAL_CLEAR_Z = 9.95 m!
        for side in (-1.0, 1.0):
            arch_pts = [
                Vector((side * 3.68, y, 8.75)),
                Vector((side * 3.63, y, 9.18)),
                Vector((side * 3.55, y, 9.54)),
                Vector((side * 3.45, y, 9.82)),
                Vector((side * 3.36, y, 10.02)),
            ]
            for k in range(len(arch_pts) - 1):
                add_beam(
                    bm,
                    uv_layer,
                    col_layer,
                    arch_pts[k],
                    arch_pts[k + 1],
                    0.16,
                    0.16,
                    MAT_STEEL_TRIM,
                    up_hint=Vector((0, 1, 0)),
                    extend=0.03,
                )
            # Spandrel brace tying mid-arch back into upper corner joint
            add_beam(
                bm,
                uv_layer,
                col_layer,
                arch_pts[2],
                Vector((side * 3.68, y, 9.95)),
                0.10,
                0.10,
                MAT_IRON,
                up_hint=Vector((0, 1, 0)),
            )

    # 2) Intermediate overhead transverse struts at panels 2, 3, 4
    for idx in (2, 3, 4):
        y = PANEL_YS[idx]
        z_top = UPPER_Z_BY_PANEL[idx]
        add_box(bm, uv_layer, col_layer, -TRUSS_X, TRUSS_X, y - 0.13, y + 0.13, z_top - 0.08, z_top + 0.16, MAT_IRON)
        add_box(bm, uv_layer, col_layer, -TRUSS_X, TRUSS_X, y - 0.11, y + 0.11, z_top - 0.56, z_top - 0.38, MAT_IRON)
        for j in range(-2, 2):
            x0, x1 = j * 1.65, (j + 1) * 1.65
            add_beam(
                bm,
                uv_layer,
                col_layer,
                Vector((x0, y, z_top - 0.44)),
                Vector((x1, y, z_top + 0.02)),
                0.09,
                0.09,
                MAT_STEEL_TRIM,
                up_hint=Vector((0, 1, 0)),
            )
            add_beam(
                bm,
                uv_layer,
                col_layer,
                Vector((x0, y, z_top + 0.02)),
                Vector((x1, y, z_top - 0.44)),
                0.09,
                0.09,
                MAT_STEEL_TRIM,
                up_hint=Vector((0, 1, 0)),
            )
        # Compact outer knee braces (strictly outside |X| >= 3.36 m)
        for side in (-1.0, 1.0):
            add_beam(
                bm,
                uv_layer,
                col_layer,
                Vector((side * (TRUSS_X - 0.10), y, z_top - 1.25)),
                Vector((side * 3.38, y, z_top - 0.45)),
                0.15,
                0.15,
                MAT_IRON,
                up_hint=Vector((0, 1, 0)),
            )

    # 3) Upper lateral X-bracing across the 4 roof bays (1->2, 2->3, 3->4, 4->5)
    for i in (1, 2, 3, 4):
        y0, y1 = PANEL_YS[i], PANEL_YS[i + 1]
        z0, z1 = UPPER_Z_BY_PANEL[i], UPPER_Z_BY_PANEL[i + 1]
        add_beam(bm, uv_layer, col_layer, Vector((-TRUSS_X, y0, z0)), Vector((TRUSS_X, y1, z1)), 0.16, 0.16, MAT_STEEL_TRIM)
        add_beam(bm, uv_layer, col_layer, Vector((TRUSS_X, y0, z0)), Vector((-TRUSS_X, y1, z1)), 0.16, 0.16, MAT_STEEL_TRIM)


# ---------------------------------------------------------------------------
# Mesh assembly, textured matte materials, glTF export & verification
# ---------------------------------------------------------------------------


def make_textured_material(
    name: str,
    image_path: str,
    tint_linear: tuple[float, float, float],
) -> bpy.types.Material:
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

    # Multiply Texture * VertexColor
    mix_vc = nodes.new(type="ShaderNodeMix")
    mix_vc.data_type = "RGBA"
    mix_vc.blend_type = "MULTIPLY"
    mix_vc.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix_vc.inputs["A"])
    links.new(vc.outputs["Color"], mix_vc.inputs["B"])

    if tint_linear != (1.0, 1.0, 1.0):
        # Apply linear baseColorFactor tint so Blender preview matches Godot 100%
        tint_node = nodes.new(type="ShaderNodeRGB")
        tint_node.outputs[0].default_value = (*tint_linear, 1.0)
        mix_tint = nodes.new(type="ShaderNodeMix")
        mix_tint.data_type = "RGBA"
        mix_tint.blend_type = "MULTIPLY"
        mix_tint.inputs["Factor"].default_value = 1.0
        links.new(mix_vc.outputs["Result"], mix_tint.inputs["A"])
        links.new(tint_node.outputs[0], mix_tint.inputs["B"])
        links.new(mix_tint.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        links.new(mix_vc.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def build(tex_paths: dict[str, str]) -> bpy.types.Object:
    clear_scene()
    mesh = bpy.data.meshes.new("pp_bridge_truss")
    obj = bpy.data.objects.new("pp_bridge_truss", mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    build_abutments(bm, uv_layer, col_layer)
    build_deck_and_understructure(bm, uv_layer, col_layer)
    build_truss_sides(bm, uv_layer, col_layer)
    build_overhead_bracing(bm, uv_layer, col_layer)

    # Selective sharp creases on hard corners (> 44°) while keeping smooth shading on
    # bevels, arched brackets, and gently chamfered surfaces.
    bm.normal_update()
    sharp_edges = [
        e for e in bm.edges
        if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > SHARP_EDGE_ANGLE_RAD
    ]
    for e in sharp_edges:
        e.smooth = False
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for name, tex_file, tint_lin in MATERIAL_SPECS:
        obj.data.materials.append(make_textured_material(name, tex_paths[tex_file], tint_lin))

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    print(f"built pp_bridge_truss (Pass 2): tris={tris} deck_z={DECK_Z:.2f}")
    return obj


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, "pp_bridge_truss.gltf")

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

    # Clean up any copied images next to the .gltf and point strictly to ../textures/bridge_truss_*.png
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)

    tex_files = [
        "bridge_truss_iron.png",
        "bridge_truss_stone.png",
        "bridge_truss_deck.png",
        "bridge_truss_curb.png",
    ]
    doc["images"] = [{"name": fn, "uri": f"../textures/{fn}"} for fn in tex_files]
    doc["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]
    doc["textures"] = [{"sampler": 0, "source": i} for i in range(len(tex_files))]
    tex_idx_by_file = {fn: i for i, fn in enumerate(tex_files)}

    spec_by_name = {name: (tf, tint) for name, tf, tint in MATERIAL_SPECS}
    used_exts = set(doc.get("extensionsUsed", []))
    used_exts.add("KHR_materials_specular")
    doc["extensionsUsed"] = sorted(used_exts)

    for mat in doc.get("materials", []):
        name = mat.get("name", "")
        tf, tint = spec_by_name[name]
        mat["doubleSided"] = False
        mat["alphaMode"] = "OPAQUE"
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorTexture"] = {"index": tex_idx_by_file[tf]}
        pbr["baseColorFactor"] = [round(tint[0], 4), round(tint[1], 4), round(tint[2], 4), 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    return path


def verify_gltf(path: str) -> dict:
    """Measure exported glTF Y-up AABB, tris, deck Z, exact headroom, COLOR_0, and textures."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    total_tris = 0
    c0_min = 1.0
    has_c1 = False

    deck_ys: list[float] = []
    min_overhead_y = math.inf
    roadway_intrusion_count = 0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        mat_name = doc["materials"][prim["material"]]["name"]

        pacc = accessors[attrs["POSITION"]]
        pbv = views[pacc["bufferView"]]
        pstart = pbv.get("byteOffset", 0) + pacc.get("byteOffset", 0)
        pstride = pbv.get("byteStride", 12)

        nacc = accessors[attrs["NORMAL"]]
        nbv = views[nacc["bufferView"]]
        nstart = nbv.get("byteOffset", 0) + nacc.get("byteOffset", 0)
        nstride = nbv.get("byteStride", 12)

        verts: list[tuple[float, float, float]] = []
        for i in range(pacc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, pstart + i * pstride)
            nx, ny, nz = struct.unpack_from("<3f", blob, nstart + i * nstride)
            verts.append((x, y, z))
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)

            if mat_name == "Road_Deck" and ny > 0.9 and abs(x) <= ROAD_HALF + 0.01:
                deck_ys.append(y)

        # Triangle-level headroom check across the entire -3.30..+3.30 m carriageway
        iacc = accessors[prim["indices"]]
        ibv = views[iacc["bufferView"]]
        istart = ibv.get("byteOffset", 0) + iacc.get("byteOffset", 0)
        ifmt = "<H" if iacc["componentType"] == 5123 else "<I"
        istep = 2 if iacc["componentType"] == 5123 else 4
        icount = iacc["count"]
        for k in range(0, icount, 3):
            i0 = struct.unpack_from(ifmt, blob, istart + k * istep)[0]
            i1 = struct.unpack_from(ifmt, blob, istart + (k + 1) * istep)[0]
            i2 = struct.unpack_from(ifmt, blob, istart + (k + 2) * istep)[0]
            v0, v1, v2 = verts[i0], verts[i1], verts[i2]
            tx_min = min(v0[0], v1[0], v2[0])
            tx_max = max(v0[0], v1[0], v2[0])
            ty_max = max(v0[1], v1[1], v2[1])
            if tx_min < ROAD_HALF - 0.01 and tx_max > -(ROAD_HALF - 0.01) and ty_max > DECK_Z + 0.05:
                for a, b in ((v0, v1), (v1, v2), (v2, v0)):
                    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
                        px = a[0] + (b[0] - a[0]) * t
                        py = a[1] + (b[1] - a[1]) * t
                        if abs(px) < ROAD_HALF - 0.01 and py > DECK_Z + 0.05:
                            min_overhead_y = min(min_overhead_y, py)
                            if py < DECK_Z + MIN_CLEAR_HEIGHT:
                                roadway_intrusion_count += 1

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

        total_tris += icount // 3

    verified_deck_z = round(sum(deck_ys) / len(deck_ys), 4) if deck_ys else -1.0
    verified_clearance_m = round(min_overhead_y - verified_deck_z, 4)

    assert abs(verified_deck_z - DECK_Z) < 0.002, f"Deck Z mismatch: {verified_deck_z}"
    assert abs(mins[2] - (-SPAN_HALF)) < 0.01 and abs(maxs[2] - SPAN_HALF) < 0.01, (
        f"Span Z mismatch: {mins[2]}..{maxs[2]}"
    )
    assert abs(mins[1] - ABUTMENT_BOT) < 0.01, f"Abutment base Y mismatch: {mins[1]}"
    assert roadway_intrusion_count == 0 and verified_clearance_m >= MIN_CLEAR_HEIGHT, (
        f"Overhead clearance failed: min_overhead_y={min_overhead_y:.3f} "
        f"clearance={verified_clearance_m:.3f} intrusions={roadway_intrusion_count}"
    )
    assert not has_c1 and 0.27 <= c0_min < 0.96, f"COLOR_0 check failed: c0_min={c0_min} has_c1={has_c1}"

    image_uris = [img["uri"] for img in doc.get("images", [])]
    for uri in image_uris:
        resolved = os.path.normpath(os.path.join(MODELS_DIR, uri))
        assert os.path.isfile(resolved), f"Missing external texture: {resolved}"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = dict(
        triangles=total_tris,
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        verified_deck_z_m=verified_deck_z,
        verified_min_overhead_z_m=round(min_overhead_y, 3),
        verified_clearance_m=verified_clearance_m,
        c0_min_linear=round(c0_min, 3),
        textures=image_uris,
    )
    print(
        f"VERIFIED pp_bridge_truss.gltf (Pass 2):\n"
        f"  triangles          = {stats['triangles']}\n"
        f"  aabb_min_m (glTF)  = {stats['aabb_min_m']}\n"
        f"  aabb_max_m (glTF)  = {stats['aabb_max_m']}\n"
        f"  aabb_size_m (glTF) = {stats['aabb_size_m']}\n"
        f"  verified_deck_z    = {stats['verified_deck_z_m']:.3f} m\n"
        f"  min_overhead_z     = {stats['verified_min_overhead_z_m']:.3f} m\n"
        f"  overhead_clearance = {stats['verified_clearance_m']:.3f} m (>= {MIN_CLEAR_HEIGHT:.2f} m)\n"
        f"  c0_min_linear      = {stats['c0_min_linear']:.3f}\n"
        f"  textures           = {stats['textures']}"
    )
    return stats


# ---------------------------------------------------------------------------
# Final 3-panel preview sheet: 3/4 Hero + Roadway Portal + 35° Slope Grounding
# ---------------------------------------------------------------------------


def _render_panel(scene: bpy.types.Scene, out_path: str) -> np.ndarray:
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(out_path, check_existing=False)
    w, h = img.size[0], img.size[1]
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(img)
    return arr


def _make_simple_env_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.96
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def render_final_preview() -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("TrussFinalWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.58, 0.74, 0.92, 1.0)
        bg.inputs[1].default_value = 0.85

    # River water plane at Z = -1.20 m
    bpy.ops.mesh.primitive_plane_add(size=150.0, location=(0.0, 0.0, -1.20))
    river = bpy.context.active_object
    river.data.materials.append(_make_simple_env_mat("_prev_river", (0.14, 0.34, 0.44, 1.0)))

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.95, 0.86)
    sun.rotation_euler = (math.radians(52.0), math.radians(12.0), math.radians(-38.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    scene.camera = cam
    cam.data.clip_start = 0.1
    cam.data.clip_end = 300.0

    panel_w, panel_h = 720, 520
    scene.render.resolution_x = panel_w
    scene.render.resolution_y = panel_h

    tmps = [
        os.path.join(PREVIEW_DIR, "_tmp_truss_p2_hero.png"),
        os.path.join(PREVIEW_DIR, "_tmp_truss_p2_portal.png"),
        os.path.join(PREVIEW_DIR, "_tmp_truss_p2_slope.png"),
    ]

    # Panel 1: 3/4 Hero exterior view
    cam.data.lens = 35.0
    cam.location = Vector((26.5, -24.5, 11.4))
    target_hero = Vector((0.0, 0.0, 4.8))
    cam.rotation_euler = (target_hero - cam.location).to_track_quat("-Z", "Y").to_euler()
    arr_hero = _render_panel(scene, tmps[0])

    # Panel 2: Roadway portal / chase-camera approach view
    cam.data.lens = 28.0
    cam.location = Vector((0.0, -22.2, DECK_Z + 2.35))
    target_portal = Vector((0.0, 2.0, DECK_Z + 2.15))
    cam.rotation_euler = (target_portal - cam.location).to_track_quat("-Z", "Y").to_euler()
    arr_portal = _render_panel(scene, tmps[1])

    # Panel 3: 35° slope-grounding test (steep riverbanks dropping 35° from abutment into river)
    river.location.z = -3.80
    bank_mat = _make_simple_env_mat("_prev_bank", (0.24, 0.36, 0.21, 1.0))
    slope_rad = math.radians(35.0)
    for sign in (-1.0, 1.0):
        bpy.ops.mesh.primitive_plane_add(size=22.0, location=(0.0, sign * 15.8, -0.4))
        b = bpy.context.active_object
        # Tilt 35° down toward river center (Y = 0) so buried granite pier & cutwater seat cleanly
        b.rotation_euler = (sign * slope_rad, 0.0, 0.0)
        b.data.materials.append(bank_mat)

    cam.data.lens = 36.0
    cam.location = Vector((16.5, -18.0, 4.4))
    target_slope = Vector((0.0, -14.0, 1.2))
    cam.rotation_euler = (target_slope - cam.location).to_track_quat("-Z", "Y").to_euler()
    arr_slope = _render_panel(scene, tmps[2])

    # Composite all 3 panels side-by-side with crisp dark dividers
    gap = np.full((panel_h, 8, 4), (0.12, 0.15, 0.19, 1.0), dtype=np.float32)
    combined = np.concatenate([arr_hero, gap, arr_portal, gap, arr_slope], axis=1)
    ch, cw = combined.shape[0], combined.shape[1]

    out_path = os.path.join(PREVIEW_DIR, "pp_bridge_truss.png")
    out_img = bpy.data.images.new("_truss_final_sheet", width=cw, height=ch, alpha=True)
    out_img.pixels.foreach_set(combined.ravel())
    out_img.filepath_raw = out_path
    out_img.file_format = "PNG"
    out_img.save()
    bpy.data.images.remove(out_img)

    for tmp in tmps:
        if os.path.isfile(tmp):
            os.remove(tmp)

    print(f"wrote {out_path}")
    return out_path


def main() -> int:
    tex_paths = generate_textures()
    obj = build(tex_paths)
    gltf_path = export_gltf(obj)
    verify_gltf(gltf_path)
    render_final_preview()
    print("PP_BRIDGE_TRUSS_PASS2_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
