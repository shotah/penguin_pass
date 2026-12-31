# SPDX-License-Identifier: CC0-1.0
"""Hero Polish for `pp_lighthouse` — Tidewater Headland showcase landmark.

Travel-poster coastal headland hero for Acts 1 / climb / crest:
- Sweeping wave-battered coastal ashlar masonry plinth with chamfered granite
  water-table cornice, solid buried foundation, and unified entrance pavilion.
- Grounded recessed oak doorway with panelled framing, forged-iron spear-tip
  strap hinges, upper port light, bulkhead wall sconce, pedimented stone hood,
  solid two-step stoop, and buried sub-stairs flanked by sloped granite cheek
  walls down to Z = -1.80 m.
- Welded smooth-shaded entasis limewash shaft (`#E8EEF2`) with continuous
  seam-free UVs, bold coastal red daymark band (`#C44536`) framed by chamfered
  astragal belt courses, four staggered recessed staircase windows with stone
  sills/hoods/mullions, and a concave cavetto bell-flare into the gallery.
- 8.60 m diameter stone-and-timber gallery supported by 16 sculpted curved
  stone console corbels, ringed by a heavy forged-iron marine railing with
  ball-finial stanchions and intermediate balusters.
- Octagonal cast-iron watchroom murette with recessed service hatch, glazed
  lantern drum with per-pane Fresnel-glow UVs and face-seated iron mullions
  (zero floating bars), molded gutter cornice with corner scuppers, graceful
  double-curved ogee cupola dome with 8 raised standing-seam ribs, and a
  weathered-brass ventilator ball and finial spire to Z = 28.00 m.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front door faces Blender `+Y` (exports to glTF `-Z`).
- Height 28.00 m to finial tip; gallery diameter 8.60 m.
- Buried battered plinth & door sub-stairs extend cleanly to Z = -1.80 m
  with closed bottoms (`origin_at_base: false`, `lift_m: 0.0`).
  Sub-stairs use 0.20 m risers and 0.31 m treads.
- Authors only `plaster_coast_lime.png` and `glass_coast_lantern.png`.
  Reuses `mat_forged_iron.png`, `wood_coast_weathered.png`, and coastal
  stone (`stone_coast_seawall.png` / `rock_coast_headland.png` /
  `stone_harbour_quay.png` / `mat_alpine_stone.png`) strictly read-only.
- Smooth shading by default on welded shells, selective 44 deg EDGE_SPLIT +
  explicit sharp seams, linear COLOR_0 >= 0.27, albedo luminance 0.18..0.90,
  outward-wound closed manifold shells, 2,000-8,000 triangles.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_lighthouse.py"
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

ASSET_ID = "pp_lighthouse"
TEX_SIZE = 512

# Contract dimensions (metres, Blender Z-up).
FOOT_Z0 = -1.80
HEIGHT_M = 28.00
GALLERY_R = 4.30  # exact 8.60 m outer gallery diameter

# Vertical stack.
PLINTH_Z1 = 3.16
WATER_TABLE_Z1 = 3.38
SHAFT_Z0 = 3.28
BAND_Z0 = 10.60
BAND_Z1 = 14.90
FLARE_Z0 = 19.50
GALLERY_Z0 = 20.88
GALLERY_Z1 = 21.32
LANTERN_Z0 = 21.30
MURETTE_Z1 = 22.62
GLASS_Z1 = 25.18
CORNICE_Z1 = 25.54
DOME_Z1 = 26.86
VENT_Z1 = HEIGHT_M

# Radii.
FOUND_R0 = 4.10
FOUND_R1 = 3.66
PLINTH_R1 = 2.94
SHAFT_R0 = 2.74
SHAFT_R1 = 2.02
BAND_PROUD = 0.055
LANTERN_R = 2.20

# Front doorway (+Y) and stairs.
DOOR_W = 1.24
DOOR_H = 2.40
DOOR_SILL = 0.42
RISER = 0.20
TREAD = 0.31
N_SUB = 9
STAIR_W = 1.66

# Tessellation (tuned to sit richly inside 2,000-8,000 tris).
SEGS = 28
PLINTH_SEGS = 24
LANTERN_SIDES = 8
LANTERN_ROT = math.pi * 0.5 - math.pi / LANTERN_SIDES  # flat face centred on +Y
N_CORBEL = 16
N_POST = 16

MAT_PLASTER = 0
MAT_DAYMARK = 1
MAT_STONE = 2
MAT_WOOD = 3
MAT_IRON = 4
MAT_GLASS = 5
MAT_CAP = 6
MAT_BRASS = 7

# Stylized PBR roughness & metallic bands from art-direction.md.
MAT_PBR = {
    "Coast_LimePlaster": (0.88, 0.0),
    "Coast_Daymark": (0.82, 0.0),
    "Coast_PlinthStone": (0.82, 0.0),
    "Coast_WeatheredWood": (0.78, 0.0),
    "Coast_ForgedIron": (0.48, 0.72),
    "Coast_LanternGlass": (0.24, 0.0),
    "Coast_LanternCap": (0.42, 0.68),
    "Coast_BrassTrim": (0.36, 0.80),
}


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
    """Smooth sRGB vertex colour kept >= 0.62 (linear >= 0.34, safely > 0.27)."""
    v = max(0.62, min(1.0, v))
    return (
        clamp01(v - cool * 0.035 + warm * 0.028),
        clamp01(v - cool * 0.012 + warm * 0.012),
        clamp01(v + cool * 0.032 - warm * 0.022),
        1.0,
    )


def height_ao(z: float, z0: float, z1: float, dark: float = 0.72, lit: float = 0.99) -> float:
    t = 0.0 if z1 <= z0 else clamp01((z - z0) / (z1 - z0))
    return dark + (lit - dark) * t


# ---------------------------------------------------------------------------
# Owned textures (plaster_coast_lime.png & glass_coast_lantern.png ONLY)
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
        if max_l > max_allowed:
            rgb = rgb * (max_allowed / max(max_l, 1e-6))
            lum = _luma(rgb)
            min_l = float(lum.min())
        if min_l < 0.18:
            rgb = rgb + (0.18 - min_l)
            rgb = np.clip(rgb, 0.0, max_allowed)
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
    """Atomically write one of the two lighthouse-owned textures."""
    path = os.path.join(TEX_DIR, filename)
    tmp_name = filename + ".tmp.png"
    _save_png(tmp_name, rgb)
    tmp = os.path.join(TEX_DIR, tmp_name)
    os.replace(tmp, path)
    if os.path.isfile(tmp):
        os.remove(tmp)
    return path


def generate_owned_textures() -> dict[str, str]:
    """Author crisp sun-washed coastal limewash and luminous coastal lantern glass."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)

    # 1. plaster_coast_lime.png — clean luminous sunlit coastal limewash (#E8EEF2),
    # handcrafted subtle trowel sweeps, faint render lift courses, gentle salt mist.
    # Avoids murky low-frequency grey blotches so the tower reads crisp at 300 m.
    trowel_a = _fbm_grid(u, v, 4, 4, 3, 5.1)
    trowel_b = _fbm_grid(u, v, 8, 6, 3, 14.3)
    fine_lime = _fbm_grid(u, v, 16, 16, 2, 23.7)
    # Subtle horizontal lime-render lift bands (4 courses per tile).
    lift_wave = 0.5 + 0.5 * np.cos((v * 4.0 + 0.04 * trowel_a) * math.tau)
    lift_seam = np.exp(-(((v * 4.0) % 1.0 - 0.5) / 0.055) ** 2) * 0.030
    # Gentle curved trowel arcs.
    arc = 0.5 + 0.5 * np.sin((u * 3.0 + 0.18 * trowel_a) * math.tau) * np.cos(
        (v * 2.0 + 0.14 * trowel_b) * math.tau
    )

    lime_base = np.array(hex_srgb(0xE6EDF1))
    lime_hi = np.array(hex_srgb(0xF0F3F4))
    lime_cool = np.array(hex_srgb(0xD3DFE7))

    mix = np.clip(0.54 + 0.22 * (trowel_a - 0.5) + 0.16 * (arc - 0.5) + 0.10 * (trowel_b - 0.5), 0.0, 1.0)
    plaster = lime_cool * (1.0 - mix)[:, :, None] + lime_hi * mix[:, :, None]
    plaster = plaster * 0.62 + lime_base * 0.38
    plaster = plaster * (0.978 + 0.036 * fine_lime + 0.012 * lift_wave)[:, :, None]
    plaster = plaster * (1.0 - lift_seam)[:, :, None]
    # Normalize mean softly toward #E6EDF1 (~0.865 luma) without clipping above 0.90.
    mean_rgb = plaster.mean(axis=(0, 1))
    target_rgb = np.array(hex_srgb(0xE5ECF0))
    plaster = plaster * (target_rgb / np.maximum(mean_rgb, 1e-6))
    p_plaster = _write_owned("plaster_coast_lime.png", plaster)

    # 2. glass_coast_lantern.png — crisp per-pane coastal glass with sea-sky reflection,
    # warm golden Fresnel optic / interior glow, subtle concentric lens prism bands,
    # and clean diagonal specular glass sheen (also reused by beach hut windows).
    sky_zen = np.array(hex_srgb(0x346C92))
    sky_mid = np.array(hex_srgb(0x6BA1BA))
    sky_hor = np.array(hex_srgb(0xCBE2EC))
    sea_ref = np.array(hex_srgb(0x3F728A))
    amber_halo = np.array(hex_srgb(0xE5BC6E))
    amber_core = np.array(hex_srgb(0xF3DBA0))
    sheen_col = np.array(hex_srgb(0xE4F1F6))
    edge_tint = np.array(hex_srgb(0x3B5668))

    # Vertical sky-to-horizon-to-sea reflection band.
    t_sky = np.clip((v - 0.18) / 0.82, 0.0, 1.0)
    glass = sky_hor * (1.0 - t_sky)[:, :, None] + sky_zen * (t_sky ** 0.85)[:, :, None]
    mid_bell = np.exp(-((v - 0.52) / 0.28) ** 2)
    glass = glass * (1.0 - 0.30 * mid_bell)[:, :, None] + sky_mid * (0.30 * mid_bell)[:, :, None]
    # Sea reflection band across the bottom 20% of the pane.
    sea_w = np.clip((0.22 - v) / 0.22, 0.0, 1.0) ** 1.2
    glass = glass * (1.0 - 0.68 * sea_w)[:, :, None] + sea_ref * (0.68 * sea_w)[:, :, None]

    # Warm golden Fresnel lamp / interior hearth glow centred cleanly in the pane.
    du = u - 0.50
    dv = v - 0.47
    r2 = (du / 0.36) ** 2 + (dv / 0.30) ** 2
    halo = np.exp(-r2 * 1.45)
    core = np.exp(-((du / 0.16) ** 2 + (dv / 0.13) ** 2) * 1.6)
    # Subtle horizontal Fresnel catadioptric prism bands inside the warm optic zone.
    prism = 0.88 + 0.12 * np.cos((v - 0.47) * 9.0 * math.tau)
    glass = glass * (1.0 - 0.72 * halo)[:, :, None] + (amber_halo * prism[:, :, None]) * (0.72 * halo)[:, :, None]
    glass = glass * (1.0 - 0.58 * core)[:, :, None] + amber_core * (0.58 * core)[:, :, None]

    # Crisp diagonal glass reflection streaks (stays graphic & clear at 800p).
    d1 = u * 0.76 + v * 0.52
    streak1 = np.exp(-((d1 - 0.56) / 0.048) ** 2) * 0.52
    streak2 = np.exp(-((d1 - 0.71) / 0.022) ** 2) * 0.34
    streak3 = np.exp(-((d1 - 0.34) / 0.026) ** 2) * 0.18
    sheen = np.clip(streak1 + streak2 + streak3, 0.0, 0.65)
    glass = glass * (1.0 - sheen)[:, :, None] + sheen_col * sheen[:, :, None]

    # Subtle hand-blown glass ripple + dark putty/frame perimeter bevel.
    ripple = _fbm_grid(u, v, 5, 5, 2, 9.2)
    glass = glass * (0.96 + 0.06 * ripple)[:, :, None]
    edge = np.minimum(np.minimum(u, 1.0 - u), np.minimum(v, 1.0 - v))
    frame_w = np.clip(1.0 - edge / 0.085, 0.0, 1.0) ** 1.6
    glass = glass * (1.0 - 0.46 * frame_w)[:, :, None] + edge_tint * (0.46 * frame_w)[:, :, None]
    p_glass = _write_owned("glass_coast_lantern.png", glass)

    return {"plaster": p_plaster, "glass": p_glass}


def _first_existing(*names: str) -> str:
    for name in names:
        path = os.path.join(TEX_DIR, name)
        if os.path.isfile(path):
            return path
    raise FileNotFoundError(f"none of {names} exist under {TEX_DIR}")


def resolve_textures(owned: dict[str, str]) -> dict[str, str]:
    iron = _first_existing("mat_forged_iron.png")
    wood = _first_existing("wood_coast_weathered.png", "mat_alpine_wood.png")
    stone = _first_existing(
        "stone_coast_seawall.png",
        "rock_coast_headland.png",
        "stone_harbour_quay.png",
        "mat_alpine_stone.png",
    )
    print(f"stone texture: {os.path.basename(stone)}")
    print(f"wood texture:  {os.path.basename(wood)}")
    print(f"iron texture:  {os.path.basename(iron)}")
    return {
        "plaster": owned["plaster"],
        "glass": owned["glass"],
        "iron": iron,
        "wood": wood,
        "stone": stone,
    }


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------


def build_material_defs(tex_paths: dict[str, str]) -> list[tuple[str, str, int | None]]:
    # Only apply gentle warm headland tint if falling back to cool mat_alpine_stone.
    stone_name = os.path.basename(tex_paths["stone"])
    stone_tint = 0xE6D8C2 if stone_name == "mat_alpine_stone.png" else None
    return [
        ("Coast_LimePlaster", "plaster", None),
        # Compensated against ~0.87 limewash albedo so rendered daymark hits vibrant #C44536.
        ("Coast_Daymark", "plaster", 0xE64B3A),
        ("Coast_PlinthStone", "stone", stone_tint),
        ("Coast_WeatheredWood", "wood", None),
        ("Coast_ForgedIron", "iron", None),
        ("Coast_LanternGlass", "glass", None),
        # Untinted forged iron + bright COLOR_0 gives deep coastal slate dome without black crush.
        ("Coast_LanternCap", "iron", None),
        # Warm weathered coastal brass for ventilator ball, finial spire, and door hardware.
        ("Coast_BrassTrim", "plaster", 0xCFA24A),
    ]


def make_materials(
    tex_paths: dict[str, str],
    mat_defs: list[tuple[str, str, int | None]],
) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    for name, tex_key, tint_hex in mat_defs:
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
# Welded manifold geometry helpers (real smooth shading + selective sharp creases)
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


def _world_uv(p: Vector, n: Vector, mat_idx: int) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_STONE:
        su, sv = 0.44, 0.48
    elif mat_idx == MAT_WOOD:
        su, sv = 0.65, 0.65
    elif mat_idx in (MAT_IRON, MAT_CAP, MAT_BRASS):
        su, sv = 0.65, 0.65
    elif mat_idx == MAT_GLASS:
        su, sv = 0.80, 0.80
    else:
        su, sv = 0.34, 0.28
    if az >= ax and az >= ay:
        return (p.x * su, p.y * sv)
    if ax >= ay:
        return (p.y * su, p.z * sv)
    return (p.x * su, p.z * sv)


def _new_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    mat_idx: int,
    cols: list[tuple[float, float, float, float]],
    uvs: list[tuple[float, float]] | None = None,
    expected_out: Vector | None = None,
    smooth: bool = True,
) -> bmesh.types.BMFace | None:
    pts = [v.co.copy() for v in verts]
    vlist = list(verts)
    clist = list(cols)
    ulist = list(uvs) if uvs is not None else None
    n = _face_normal(pts)
    if expected_out is not None and n.dot(expected_out) < 0.0:
        vlist.reverse()
        clist.reverse()
        pts.reverse()
        if ulist is not None:
            ulist.reverse()
        n = -n
    try:
        face = bm.faces.new(vlist)
    except ValueError:
        return None
    face.normal_update()
    if expected_out is not None and face.normal.dot(expected_out) < 0.0:
        face.normal_flip()
        face.normal_update()
        n = face.normal.copy()
    face.material_index = mat_idx
    face.smooth = smooth
    for i, loop in enumerate(face.loops):
        loop[uv_layer].uv = ulist[i] if ulist is not None else _world_uv(loop.vert.co, n, mat_idx)
        loop[col_layer] = clist[i]
    return face


def _mark_ring_sharp(bm: bmesh.types.BMesh, ring: list[bmesh.types.BMVert]) -> None:
    n = len(ring)
    for i in range(n):
        e = bm.edges.get((ring[i], ring[(i + 1) % n]))
        if e is not None:
            e.smooth = False


def add_lathe(
    bm: bmesh.types.BMesh,
    uv,
    col,
    profile: list[tuple[float, float, tuple[float, float, float, float], bool]],
    segs: int,
    mat_idx: int,
    cx: float = 0.0,
    cy: float = 0.0,
    rot: float = 0.0,
    u_tiles: float = 4.0,
    v_scale: float = 0.30,
    cap_bot: bool = True,
    cap_top: bool = True,
    sharp_verticals: bool = False,
    per_face_uv: bool = False,
) -> None:
    """Closed welded revolved solid.

    profile entries: (radius, z, rgba_col, sharp_ring_crease).
    All curved surfaces share vertices so smooth shading has zero vertical faceting
    and continuous explicit UVs eliminate the atan2 wrap seam.
    """
    assert len(profile) >= 2 and segs >= 3
    rings: list[list[bmesh.types.BMVert]] = []
    v_coords: list[float] = []
    acc_v = 0.0
    for k, (r, z, _c, _sh) in enumerate(profile):
        if k > 0:
            pr, pz = profile[k - 1][0], profile[k - 1][1]
            acc_v += math.hypot(r - pr, z - pz) * v_scale
        v_coords.append(acc_v)
        ring = [
            bm.verts.new(
                Vector(
                    (
                        cx + r * math.cos(rot + i * math.tau / segs),
                        cy + r * math.sin(rot + i * math.tau / segs),
                        z,
                    )
                )
            )
            for i in range(segs)
        ]
        rings.append(ring)

    for k in range(len(profile) - 1):
        r0, z0, c0, _ = profile[k]
        r1, z1, c1, _ = profile[k + 1]
        v0, v1 = v_coords[k], v_coords[k + 1]
        dz = z1 - z0
        dr = r1 - r0
        for i in range(segs):
            j = (i + 1) % segs
            ang = rot + (i + 0.5) * math.tau / segs
            ca, sa = math.cos(ang), math.sin(ang)
            # Outward normal for a CCW-around-+Z profile step (dr, dz): (dz*rad, -dr*Z).
            exp = Vector((ca * dz, sa * dz, -dr))
            if exp.length < 1e-8:
                exp = Vector((ca, sa, 0.0))
            if per_face_uv:
                uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
            else:
                u0 = (i / segs) * u_tiles
                u1 = ((i + 1) / segs) * u_tiles
                uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            _new_face(
                bm,
                uv,
                col,
                [rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i]],
                mat_idx,
                [c0, c0, c1, c1],
                uvs=uvs,
                expected_out=exp,
                smooth=True,
            )

    if cap_top:
        c_top = profile[-1][2]
        cap_uvs = [(0.5 + 0.35 * math.cos(rot + i * math.tau / segs), 0.5 + 0.35 * math.sin(rot + i * math.tau / segs)) for i in range(segs)]
        _new_face(bm, uv, col, rings[-1], mat_idx, [c_top] * segs, uvs=cap_uvs, expected_out=Vector((0, 0, 1)), smooth=True)
    if cap_bot:
        c_bot = profile[0][2]
        bot_rev = list(reversed(rings[0]))
        cap_uvs = [(0.5 + 0.35 * math.cos(rot + i * math.tau / segs), 0.5 + 0.35 * math.sin(rot + i * math.tau / segs)) for i in reversed(range(segs))]
        _new_face(bm, uv, col, bot_rev, mat_idx, [c_bot] * segs, uvs=cap_uvs, expected_out=Vector((0, 0, -1)), smooth=True)

    # Selective sharp creases on intentional horizontal shoulders & cap rims.
    for k, (_r, _z, _c, sharp) in enumerate(profile):
        if sharp or (k == 0 and cap_bot) or (k == len(profile) - 1 and cap_top):
            _mark_ring_sharp(bm, rings[k])
    if sharp_verticals:
        for k in range(len(profile) - 1):
            for i in range(segs):
                e = bm.edges.get((rings[k][i], rings[k + 1][i]))
                if e is not None:
                    e.smooth = False


def add_revolved_ring(
    bm: bmesh.types.BMesh,
    uv,
    col,
    loop_pts: list[tuple[float, float, tuple[float, float, float, float], bool]],
    segs: int,
    mat_idx: int,
    rot: float = 0.0,
    u_tiles: float = 8.0,
    v_scale: float = 0.50,
    sharp_verticals: bool = False,
) -> None:
    """Closed welded torus-like revolved architectural ring (gallery deck, kerbs, rails).

    loop_pts: ordered closed 2D cross-section [(r, z, rgba, sharp_seam), ...]
    wound CCW in the (r, z) plane so outward normals point cleanly outside the ring.
    """
    m = len(loop_pts)
    assert m >= 3 and segs >= 3
    # Ensure CCW winding in (r, z) plane so outward cross-section normal points out.
    area2 = 0.0
    for k in range(m):
        r0, z0 = loop_pts[k][0], loop_pts[k][1]
        r1, z1 = loop_pts[(k + 1) % m][0], loop_pts[(k + 1) % m][1]
        area2 += r0 * z1 - r1 * z0
    pts_sec = list(loop_pts) if area2 > 0.0 else list(reversed(loop_pts))

    rings: list[list[bmesh.types.BMVert]] = []
    v_coords: list[float] = [0.0]
    for k in range(m):
        r, z, _c, _sh = pts_sec[k]
        if k > 0:
            pr, pz = pts_sec[k - 1][0], pts_sec[k - 1][1]
            v_coords.append(v_coords[-1] + math.hypot(r - pr, z - pz) * v_scale)
        rings.append(
            [
                bm.verts.new(
                    Vector(
                        (
                            r * math.cos(rot + i * math.tau / segs),
                            r * math.sin(rot + i * math.tau / segs),
                            z,
                        )
                    )
                )
                for i in range(segs)
            ]
        )
    v_total = v_coords[-1] + math.hypot(pts_sec[0][0] - pts_sec[-1][0], pts_sec[0][1] - pts_sec[-1][1]) * v_scale

    for k in range(m):
        kn = (k + 1) % m
        r0, z0, c0, _ = pts_sec[k]
        r1, z1, c1, _ = pts_sec[kn]
        v0 = v_coords[k]
        v1 = v_coords[kn] if kn != 0 else v_total
        dr = r1 - r0
        dz = z1 - z0
        is_horiz = abs(dz) < 1e-4
        for i in range(segs):
            j = (i + 1) % segs
            ang = rot + (i + 0.5) * math.tau / segs
            ca, sa = math.cos(ang), math.sin(ang)
            exp = Vector((ca * dz, sa * dz, -dr))
            if is_horiz and mat_idx == MAT_WOOD:
                # Planar timber deck UVs so boards read cleanly across the circular gallery.
                quad_v = [rings[k][i], rings[k][j], rings[kn][j], rings[kn][i]]
                uvs = [(v.co.x * 0.62, v.co.y * 0.62) for v in quad_v]
            else:
                u0 = (i / segs) * u_tiles
                u1 = ((i + 1) / segs) * u_tiles
                uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            _new_face(
                bm,
                uv,
                col,
                [rings[k][i], rings[k][j], rings[kn][j], rings[kn][i]],
                mat_idx,
                [c0, c0, c1, c1],
                uvs=uvs,
                expected_out=exp,
                smooth=True,
            )

    for k, (_r, _z, _c, sharp) in enumerate(pts_sec):
        if sharp:
            _mark_ring_sharp(bm, rings[k])
    if sharp_verticals:
        for k in range(m):
            kn = (k + 1) % m
            for i in range(segs):
                e = bm.edges.get((rings[k][i], rings[kn][i]))
                if e is not None:
                    e.smooth = False


def add_solid_box(
    bm: bmesh.types.BMesh,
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
    per_face_uv: bool = False,
) -> None:
    """Closed welded 8-vertex axis-aligned box with outward normals."""
    assert x0 < x1 and y0 < y1 and z0 < z1, f"invalid box {(x0, x1, y0, y1, z0, z1)}"
    if c_bot is None:
        c_bot = ao_col(0.76, 0.05)
    if c_top is None:
        c_top = ao_col(0.96)
    v000 = bm.verts.new(Vector((x0, y0, z0)))
    v100 = bm.verts.new(Vector((x1, y0, z0)))
    v110 = bm.verts.new(Vector((x1, y1, z0)))
    v010 = bm.verts.new(Vector((x0, y1, z0)))
    v001 = bm.verts.new(Vector((x0, y0, z1)))
    v101 = bm.verts.new(Vector((x1, y0, z1)))
    v111 = bm.verts.new(Vector((x1, y1, z1)))
    v011 = bm.verts.new(Vector((x0, y1, z1)))

    quads = [
        ([v000, v100, v101, v001], Vector((0, -1, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v110, v010, v011, v111], Vector((0, 1, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v010, v000, v001, v011], Vector((-1, 0, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v100, v110, v111, v101], Vector((1, 0, 0)), [c_bot, c_bot, c_top, c_top]),
        ([v001, v101, v111, v011], Vector((0, 0, 1)), [c_top] * 4),
        ([v010, v110, v100, v000], Vector((0, 0, -1)), [c_bot] * 4),
    ]
    unit_uv = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for vlist, exp, clist in quads:
        _new_face(
            bm,
            uv,
            col,
            vlist,
            mat_idx,
            clist,
            uvs=unit_uv if per_face_uv else None,
            expected_out=exp,
            smooth=True,
        )


def add_oriented_beam(
    bm: bmesh.types.BMesh,
    uv,
    col,
    a: Vector,
    b: Vector,
    half_w: float,
    half_h: float,
    mat_idx: int,
    c_bot,
    c_top,
    ref_hint: Vector | None = None,
) -> None:
    """Closed welded 8-vertex rectangular beam from a to b with lengthwise UVs."""
    axis = b - a
    length = axis.length
    if length < 1e-6:
        return
    fwd = axis / length
    if ref_hint is not None and abs(fwd.dot(ref_hint.normalized())) < 0.96:
        ref = ref_hint.normalized()
    else:
        ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = fwd.cross(ref).normalized()
    up = right.cross(fwd).normalized()

    def ring(p: Vector) -> list[bmesh.types.BMVert]:
        return [
            bm.verts.new(p - right * half_w - up * half_h),
            bm.verts.new(p + right * half_w - up * half_h),
            bm.verts.new(p + right * half_w + up * half_h),
            bm.verts.new(p - right * half_w + up * half_h),
        ]

    r0 = ring(a)
    r1 = ring(b)
    center = (a + b) * 0.5
    u_len = length * 0.65
    v_w = max(half_w * 2.0, half_h * 2.0) * 0.65
    sides = [
        ([r0[0], r0[1], r1[1], r1[0]], -up),
        ([r0[1], r0[2], r1[2], r1[1]], right),
        ([r0[2], r0[3], r1[3], r1[2]], up),
        ([r0[3], r0[0], r1[0], r1[3]], -right),
    ]
    for vlist, exp in sides:
        _new_face(
            bm,
            uv,
            col,
            vlist,
            mat_idx,
            [c_bot, c_bot, c_top, c_top],
            uvs=[(0.0, 0.0), (0.0, v_w), (u_len, v_w), (u_len, 0.0)],
            expected_out=exp,
            smooth=True,
        )
    _new_face(bm, uv, col, [r0[3], r0[2], r0[1], r0[0]], mat_idx, [c_bot] * 4, expected_out=a - center, smooth=True)
    _new_face(bm, uv, col, [r1[0], r1[1], r1[2], r1[3]], mat_idx, [c_top] * 4, expected_out=b - center, smooth=True)


def add_extruded_poly(
    bm: bmesh.types.BMesh,
    uv,
    col,
    poly_2d: list[tuple[float, float]],
    origin: Vector,
    axis_u: Vector,
    axis_v: Vector,
    axis_w: Vector,
    w0: float,
    w1: float,
    mat_idx: int,
    z_col_fn,
) -> None:
    """Closed welded extruded 2D convex/simple polygon from w0 to w1 along axis_w."""
    assert len(poly_2d) >= 3 and w1 > w0
    # Ensure CCW in (u, v) so axis_w points along right-hand normal.
    area2 = 0.0
    n = len(poly_2d)
    for i in range(n):
        u0, v0 = poly_2d[i]
        u1, v1 = poly_2d[(i + 1) % n]
        area2 += u0 * v1 - u1 * v0
    pts2 = list(poly_2d) if area2 > 0.0 else list(reversed(poly_2d))
    # Verify right-handed frame: (axis_u x axis_v) . axis_w > 0.
    handed = axis_u.cross(axis_v).dot(axis_w)
    if handed < 0.0:
        pts2 = list(reversed(pts2))

    va = [bm.verts.new(origin + axis_u * pu + axis_v * pv + axis_w * w0) for pu, pv in pts2]
    vb = [bm.verts.new(origin + axis_u * pu + axis_v * pv + axis_w * w1) for pu, pv in pts2]
    ca = [z_col_fn(v.co.z) for v in va]
    cb = [z_col_fn(v.co.z) for v in vb]

    # Cap at w0 (normal -axis_w) and w1 (normal +axis_w).
    _new_face(bm, uv, col, list(reversed(va)), mat_idx, list(reversed(ca)), expected_out=-axis_w, smooth=True)
    _new_face(bm, uv, col, vb, mat_idx, cb, expected_out=axis_w, smooth=True)

    # Side quads around perimeter.
    for i in range(n):
        j = (i + 1) % n
        edge_dir = (va[j].co - va[i].co).normalized()
        exp = edge_dir.cross(axis_w).normalized()
        _new_face(
            bm,
            uv,
            col,
            [va[i], va[j], vb[j], vb[i]],
            mat_idx,
            [ca[i], ca[j], cb[j], cb[i]],
            expected_out=exp,
            smooth=True,
        )


def add_local_box(
    bm: bmesh.types.BMesh,
    uv,
    col,
    center: Vector,
    ax_x: Vector,
    ax_y: Vector,
    ax_z: Vector,
    hx: float,
    hy: float,
    hz: float,
    mat_idx: int,
    c_bot,
    c_top,
    per_face_uv: bool = False,
) -> None:
    """Closed welded oriented box in an arbitrary right-handed local frame."""
    if ax_x.cross(ax_y).dot(ax_z) < 0.0:
        ax_x = -ax_x
    verts = {}
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                p = center + ax_x * (sx * hx) + ax_y * (sy * hy) + ax_z * (sz * hz)
                verts[(sx, sy, sz)] = bm.verts.new(p)
    quads = [
        ([verts[(-1, -1, -1)], verts[(1, -1, -1)], verts[(1, -1, 1)], verts[(-1, -1, 1)]], -ax_y, [c_bot, c_bot, c_top, c_top]),
        ([verts[(1, 1, -1)], verts[(-1, 1, -1)], verts[(-1, 1, 1)], verts[(1, 1, 1)]], ax_y, [c_bot, c_bot, c_top, c_top]),
        ([verts[(-1, 1, -1)], verts[(-1, -1, -1)], verts[(-1, -1, 1)], verts[(-1, 1, 1)]], -ax_x, [c_bot, c_bot, c_top, c_top]),
        ([verts[(1, -1, -1)], verts[(1, 1, -1)], verts[(1, 1, 1)], verts[(1, -1, 1)]], ax_x, [c_bot, c_bot, c_top, c_top]),
        ([verts[(-1, -1, 1)], verts[(1, -1, 1)], verts[(1, 1, 1)], verts[(-1, 1, 1)]], ax_z, [c_top] * 4),
        ([verts[(-1, 1, -1)], verts[(1, 1, -1)], verts[(1, -1, -1)], verts[(-1, -1, -1)]], -ax_z, [c_bot] * 4),
    ]
    unit_uv = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for vlist, exp, clist in quads:
        _new_face(
            bm,
            uv,
            col,
            vlist,
            mat_idx,
            clist,
            uvs=unit_uv if per_face_uv else None,
            expected_out=exp,
            smooth=True,
        )


# ---------------------------------------------------------------------------
# Parametric tower profiles
# ---------------------------------------------------------------------------


def _plinth_r(z: float) -> float:
    """Wave-battered hyperbolic coastal plinth curve (Eddystone-inspired flare)."""
    if z <= 0.0:
        t = clamp01((z - FOOT_Z0) / (0.0 - FOOT_Z0))
        return FOUND_R0 + (FOUND_R1 - FOUND_R0) * t
    t = clamp01(z / PLINTH_Z1)
    # Gentle concave flare toward the ground line.
    return PLINTH_R1 + (FOUND_R1 - PLINTH_R1) * ((1.0 - t) ** 1.28)


def _shaft_r(z: float) -> float:
    """Classical tapered shaft with subtle entasis and upper cavetto bell-flare."""
    if z <= FLARE_Z0:
        t = clamp01((z - SHAFT_Z0) / (FLARE_Z0 - SHAFT_Z0))
        linear = SHAFT_R0 + (SHAFT_R1 - SHAFT_R0) * t
        entasis = 0.065 * math.sin(t * math.pi) * (1.0 - 0.30 * t)
        return linear + entasis
    # Graceful concave cavetto bell-flare into the gallery underside.
    tf = clamp01((z - FLARE_Z0) / (GALLERY_Z0 - FLARE_Z0))
    return SHAFT_R1 + 0.78 * (tf ** 2.15)


# ---------------------------------------------------------------------------
# Tower components
# ---------------------------------------------------------------------------


def add_foundation_and_plinth(bm, uv, col) -> None:
    """Buried battered coastal masonry plinth + bold chamfered water-table cornice."""
    # Single continuous welded battered plinth from FOOT_Z0 (-1.80 m) to PLINTH_Z1 (3.16 m).
    z_samples = [FOOT_Z0, -0.90, 0.00, 0.85, 1.85, 2.65, PLINTH_Z1]
    prof = []
    for z in z_samples:
        r = _plinth_r(z)
        if z < 0.0:
            c = ao_col(height_ao(z, FOOT_Z0, 0.0, 0.65, 0.80), cool=0.14)
        else:
            c = ao_col(height_ao(z, 0.0, PLINTH_Z1, 0.80, 0.97), cool=0.06, warm=0.06)
        prof.append((r, z, c, False))
    add_lathe(
        bm, uv, col, prof, PLINTH_SEGS, MAT_STONE,
        u_tiles=5.0, v_scale=0.52, cap_bot=True, cap_top=True,
    )

    # Ground-line heavy granite base toe collar (clean stepped footing band at Z = -0.26..0.36).
    toe_prof = [
        (_plinth_r(-0.26) + 0.09, -0.26, ao_col(0.68, cool=0.12), True),
        (_plinth_r(0.24) + 0.11, 0.24, ao_col(0.84, cool=0.06, warm=0.04), True),
        (_plinth_r(0.36) + 0.01, 0.36, ao_col(0.94, warm=0.08), True),
    ]
    add_lathe(
        bm, uv, col, toe_prof, PLINTH_SEGS, MAT_STONE,
        u_tiles=5.0, v_scale=0.52, cap_bot=True, cap_top=True,
    )

    # Bold chamfered granite water-table cornice crowning the plinth (Z = 3.04..3.38).
    wt_prof = [
        (PLINTH_R1 - 0.04, 3.04, ao_col(0.76, cool=0.08), True),
        (PLINTH_R1 + 0.18, 3.16, ao_col(0.88, cool=0.04, warm=0.06), True),
        (PLINTH_R1 + 0.18, 3.28, ao_col(0.96, warm=0.08), True),
        (SHAFT_R0 - 0.02, WATER_TABLE_Z1, ao_col(0.99, warm=0.08), True),
    ]
    add_lathe(
        bm, uv, col, wt_prof, PLINTH_SEGS, MAT_STONE,
        u_tiles=5.0, v_scale=0.55, cap_bot=True, cap_top=True,
    )


def add_shaft_and_daymark(bm, uv, col) -> None:
    """Welded smooth-shaded limewash tower shaft, vibrant red daymark, bell flare, and windows."""
    # Lower white shaft (SHAFT_Z0 to BAND_Z0).
    z_lo = np.linspace(SHAFT_Z0, BAND_Z0 + 0.04, 5)
    prof_lo = [
        (
            _shaft_r(float(z)),
            float(z),
            ao_col(height_ao(float(z), SHAFT_Z0, GALLERY_Z0, 0.87, 0.99), cool=0.04 * (1.0 - (float(z) - SHAFT_Z0) / 18.0), warm=0.04),
            False,
        )
        for z in z_lo
    ]
    add_lathe(bm, uv, col, prof_lo, SEGS, MAT_PLASTER, u_tiles=4.0, v_scale=0.22, cap_bot=True, cap_top=True)

    # Vibrant red coastal daymark band (BAND_Z0 to BAND_Z1), proudly stepped with clean bevels.
    r_b0 = _shaft_r(BAND_Z0)
    r_b1 = _shaft_r(BAND_Z1)
    band_zs = np.linspace(BAND_Z0 + 0.06, BAND_Z1 - 0.06, 3)
    prof_band = [(r_b0 - 0.03, BAND_Z0, ao_col(0.88, warm=0.04), True)]
    for z in band_zs:
        fz = float(z)
        c = ao_col(height_ao(fz, BAND_Z0, BAND_Z1, 0.92, 1.00), warm=0.06)
        prof_band.append((_shaft_r(fz) + BAND_PROUD, fz, c, fz in (float(band_zs[0]), float(band_zs[-1]))))
    prof_band.append((r_b1 - 0.03, BAND_Z1, ao_col(0.94, warm=0.04), True))
    add_lathe(bm, uv, col, prof_band, SEGS, MAT_DAYMARK, u_tiles=4.0, v_scale=0.22, cap_bot=True, cap_top=True)

    # Upper white shaft (BAND_Z1 to FLARE_Z0) + smooth concave cavetto bell-flare to GALLERY_Z0.
    z_hi = list(np.linspace(BAND_Z1 - 0.04, FLARE_Z0, 4)) + list(np.linspace(FLARE_Z0 + 0.34, GALLERY_Z0 + 0.04, 4))
    prof_hi = []
    for z in z_hi:
        fz = float(z)
        under_gallery = clamp01((fz - (GALLERY_Z0 - 0.65)) / 0.65)
        v_ao = 0.98 - 0.14 * under_gallery
        cool_amt = 0.02 + 0.10 * under_gallery
        warm_amt = 0.06 * (1.0 - under_gallery)
        prof_hi.append((_shaft_r(fz), fz, ao_col(v_ao, cool=cool_amt, warm=warm_amt), False))
    add_lathe(bm, uv, col, prof_hi, SEGS, MAT_PLASTER, u_tiles=4.0, v_scale=0.22, cap_bot=True, cap_top=True)

    # Crisp chamfered stone astragal belt mouldings framing the daymark band
    # plus a sculpted necking ring at the base of the upper cavetto flare.
    for z_m, mat_ring, extra in (
        (BAND_Z0, MAT_STONE, 0.095),
        (BAND_Z1, MAT_STONE, 0.095),
        (FLARE_Z0 - 0.12, MAT_STONE, 0.105),
    ):
        rm = _shaft_r(z_m)
        ring_prof = [
            (rm - 0.03, z_m - 0.11, ao_col(0.80, cool=0.06), True),
            (rm + extra, z_m - 0.055, ao_col(0.88, warm=0.04), True),
            (rm + extra, z_m + 0.055, ao_col(0.97, warm=0.06), True),
            (rm - 0.03, z_m + 0.11, ao_col(0.99, warm=0.06), True),
        ]
        add_lathe(bm, uv, col, ring_prof, SEGS, mat_ring, u_tiles=5.0, v_scale=0.55, cap_bot=True, cap_top=True)

    # Four staggered recessed staircase windows climbing the white shaft.
    # Gives heroic human scale and coastal architecture detail from every angle.
    windows = [
        (6.35, math.radians(90.0)),   # Front +Y above doorway
        (8.60, math.radians(210.0)),  # Rear-left flank
        (16.95, math.radians(90.0)),  # Upper front +Y above red band
        (17.45, math.radians(325.0)), # Upper rear-right flank
    ]
    for wz, wang in windows:
        add_shaft_window(bm, uv, col, wz, wang)


def add_shaft_window(bm, uv, col, z_mid: float, ang: float) -> None:
    """Recessed coastal lighthouse staircase window with stone sill, hood, and iron cross mullions."""
    r = _shaft_r(z_mid)
    out = Vector((math.cos(ang), math.sin(ang), 0.0))
    right = Vector((-math.sin(ang), math.cos(ang), 0.0))
    up = Vector((0.0, 0.0, 1.0))

    win_w = 0.68
    win_h = 1.24
    jamb_t = 0.13
    sill_h = 0.14
    hood_h = 0.15

    stone_lo = ao_col(0.78, cool=0.06)
    stone_hi = ao_col(0.97, warm=0.06)
    iron_lo = ao_col(0.74, cool=0.10)
    iron_hi = ao_col(0.92, cool=0.04)

    # Stone surround embedded cleanly into curved shaft so side gaps never appear.
    # Left & right stone jambs.
    for side in (-1.0, 1.0):
        c_jamb = out * (r - 0.04) + right * (side * (win_w * 0.5 + jamb_t * 0.5)) + up * z_mid
        add_local_box(bm, uv, col, c_jamb, right, out, up, jamb_t * 0.52, 0.22, win_h * 0.5 + 0.02, MAT_STONE, stone_lo, stone_hi)

    # Projecting stone sill.
    c_sill = out * (r + 0.02) + up * (z_mid - win_h * 0.5 - sill_h * 0.45)
    add_local_box(bm, uv, col, c_sill, right, out, up, win_w * 0.5 + jamb_t + 0.07, 0.28, sill_h * 0.5, MAT_STONE, stone_lo, stone_hi)

    # Projecting stone lintel hood.
    c_hood = out * (r + 0.02) + up * (z_mid + win_h * 0.5 + hood_h * 0.45)
    add_local_box(bm, uv, col, c_hood, right, out, up, win_w * 0.5 + jamb_t + 0.08, 0.28, hood_h * 0.5, MAT_STONE, stone_lo, stone_hi)

    # Recessed glass pane mapped [0..1, 0..1] cleanly to glass_coast_lantern.png.
    c_glass = out * (r + 0.04) + up * z_mid
    add_local_box(
        bm, uv, col, c_glass, right, out, up,
        win_w * 0.50, 0.05, win_h * 0.50,
        MAT_GLASS, ao_col(0.88, cool=0.04), ao_col(1.00), per_face_uv=True,
    )

    # Forged-iron cross mullions seated flush on the glass face.
    m_base = out * (r + 0.105) + up * z_mid
    add_local_box(bm, uv, col, m_base, right, out, up, 0.032, 0.028, win_h * 0.50, MAT_IRON, iron_lo, iron_hi)
    add_local_box(bm, uv, col, m_base, right, out, up, win_w * 0.50, 0.028, 0.032, MAT_IRON, iron_lo, iron_hi)


def add_sculpted_corbel(
    bm, uv, col, ang: float, r_in: float, r_out: float, z_bot: float, z_top: float
) -> None:
    """Sculpted curved stone console bracket sweeping from shaft to gallery slab."""
    rad = Vector((math.cos(ang), math.sin(ang), 0.0))
    tan = Vector((-math.sin(ang), math.cos(ang), 0.0))
    up = Vector((0.0, 0.0, 1.0))

    # Crisp curved granite console profile in (r, z) plane.
    dr = r_out - r_in
    dz = z_top - z_bot
    poly = [
        (r_in - 0.12, z_bot),
        (r_in + dr * 0.16, z_bot),
        (r_in + dr * 0.48, z_bot + dz * 0.48),
        (r_out, z_top - 0.16),
        (r_out, z_top + 0.04),
        (r_in - 0.12, z_top + 0.04),
    ]
    half_t = 0.155

    def z_col(z: float):
        t = clamp01((z - z_bot) / max(dz, 1e-4))
        return ao_col(0.72 + 0.22 * t, cool=0.10 * (1.0 - t), warm=0.05 * t)

    add_extruded_poly(
        bm, uv, col, poly,
        origin=Vector((0.0, 0.0, 0.0)),
        axis_u=rad, axis_v=up, axis_w=tan,
        w0=-half_t, w1=half_t,
        mat_idx=MAT_STONE, z_col_fn=z_col,
    )


def add_gallery(bm, uv, col) -> None:
    """8.60 m stone-and-timber gallery deck, 16 sculpted corbels, and forged-iron marine rail."""
    inner_r = SHAFT_R1 + 0.30

    # Heavy molded stone gallery cantilever slab with beveled drip lip and raised outer kerb.
    # Outer max radius = GALLERY_R (4.30 m) -> exact 8.60 m footprint.
    slab_loop = [
        (inner_r, GALLERY_Z0, ao_col(0.72, cool=0.10), True),
        (GALLERY_R - 0.14, GALLERY_Z0, ao_col(0.75, cool=0.08), True),
        (GALLERY_R, GALLERY_Z0 + 0.12, ao_col(0.90, warm=0.04), True),
        (GALLERY_R, GALLERY_Z1 + 0.12, ao_col(0.97, warm=0.06), True),
        (GALLERY_R - 0.32, GALLERY_Z1 + 0.14, ao_col(0.99, warm=0.08), True),
        (GALLERY_R - 0.34, GALLERY_Z1, ao_col(0.92, warm=0.04), True),
        (inner_r, GALLERY_Z1, ao_col(0.90, warm=0.02), True),
    ]
    add_revolved_ring(bm, uv, col, slab_loop, SEGS, MAT_STONE, u_tiles=9.0, v_scale=0.55)

    # Forged-iron drip band tucked cleanly beneath the stone fascia (inside 4.30 m).
    drip_loop = [
        (GALLERY_R - 0.24, GALLERY_Z0 - 0.09, ao_col(0.72, cool=0.10), True),
        (GALLERY_R - 0.12, GALLERY_Z0 - 0.09, ao_col(0.76, cool=0.08), True),
        (GALLERY_R - 0.12, GALLERY_Z0 + 0.02, ao_col(0.88, cool=0.04), True),
        (GALLERY_R - 0.24, GALLERY_Z0 + 0.02, ao_col(0.82, cool=0.06), True),
    ]
    add_revolved_ring(bm, uv, col, drip_loop, SEGS, MAT_IRON, u_tiles=8.0, v_scale=0.70)

    # Recessed weathered coastal timber plank duckboard deck inside the stone kerb.
    deck_loop = [
        (LANTERN_R - 0.12, GALLERY_Z1 - 0.04, ao_col(0.80, cool=0.04), True),
        (GALLERY_R - 0.30, GALLERY_Z1 - 0.04, ao_col(0.84, cool=0.02), True),
        (GALLERY_R - 0.30, GALLERY_Z1 + 0.05, ao_col(0.97, warm=0.06), True),
        (LANTERN_R - 0.12, GALLERY_Z1 + 0.05, ao_col(0.92, warm=0.02), True),
    ]
    add_revolved_ring(bm, uv, col, deck_loop, SEGS, MAT_WOOD, u_tiles=8.0, v_scale=0.60)

    # 16 sculpted curved granite console corbels supporting the 8.6 m overhang.
    for i in range(N_CORBEL):
        ang = (i + 0.5) * math.tau / N_CORBEL
        add_sculpted_corbel(bm, uv, col, ang, SHAFT_R1 + 0.02, GALLERY_R - 0.18, FLARE_Z0 - 0.08, GALLERY_Z0 + 0.02)

    # Heroic forged-iron marine railing with 16 primary ball-finial stanchions,
    # 16 intermediate forged balusters, and 3 seamless horizontal rail rings.
    rail_r = GALLERY_R - 0.19  # 4.11 m, seated cleanly on top of the stone kerb
    z_kerb = GALLERY_Z1 + 0.12
    post_h = 1.16
    for i in range(N_POST):
        ang = i * math.tau / N_POST
        px = rail_r * math.cos(ang)
        py = rail_r * math.sin(ang)

        # Tapered cast-iron stanchion with flared plinth collar.
        post_prof = [
            (0.088, z_kerb - 0.03, ao_col(0.76, cool=0.10), True),
            (0.064, z_kerb + 0.14, ao_col(0.86, cool=0.08), True),
            (0.054, z_kerb + post_h + 0.03, ao_col(0.96, cool=0.04), True),
        ]
        add_lathe(bm, uv, col, post_prof, 6, MAT_IRON, cx=px, cy=py, u_tiles=1.0, v_scale=0.8)

        # Warm brass ball finial crowning each primary stanchion.
        zb = z_kerb + post_h + 0.085
        ball_prof = [
            (0.034, zb - 0.062, ao_col(0.84, warm=0.06), False),
            (0.076, zb, ao_col(0.95, warm=0.09), False),
            (0.030, zb + 0.062, ao_col(1.00, warm=0.10), False),
        ]
        add_lathe(bm, uv, col, ball_prof, 6, MAT_BRASS, cx=px, cy=py, u_tiles=1.0, v_scale=1.0)

        # Intermediate forged-iron vertical baluster mid-bay for crisp nautical density.
        ang_mid = (i + 0.5) * math.tau / N_POST
        bx = rail_r * math.cos(ang_mid)
        by = rail_r * math.sin(ang_mid)
        bal_prof = [
            (0.036, z_kerb - 0.02, ao_col(0.76, cool=0.10), True),
            (0.032, z_kerb + post_h - 0.04, ao_col(0.92, cool=0.04), True),
        ]
        add_lathe(bm, uv, col, bal_prof, 4, MAT_IRON, cx=bx, cy=by, rot=ang_mid, u_tiles=1.0, v_scale=0.8)

    # Three seamless forged-iron horizontal rail rings (kick, mid, heavy top handrail).
    c_r_lo = ao_col(0.78, cool=0.10)
    c_r_hi = ao_col(0.96, cool=0.04)
    rail_specs = (
        (z_kerb + 0.20, 0.028, 0.028),
        (z_kerb + 0.62, 0.032, 0.032),
        (z_kerb + post_h - 0.04, 0.048, 0.038),
    )
    for z_rail, hw, hh in rail_specs:
        r_loop = [
            (rail_r - hw, z_rail - hh, c_r_lo, True),
            (rail_r + hw, z_rail - hh, c_r_lo, True),
            (rail_r + hw, z_rail + hh, c_r_hi, True),
            (rail_r - hw, z_rail + hh, c_r_hi, True),
        ]
        add_revolved_ring(bm, uv, col, r_loop, N_POST, MAT_IRON, u_tiles=8.0, v_scale=0.8)


def _ngon_pts(z: float, r: float, n: int, rot: float) -> list[Vector]:
    return [
        Vector((r * math.cos(rot + i * math.tau / n), r * math.sin(rot + i * math.tau / n), z))
        for i in range(n)
    ]


def add_lantern(bm, uv, col) -> None:
    """Octagonal cast-iron watchroom, face-seated glazing cage, ribbed ogee cupola, and brass finial."""
    n = LANTERN_SIDES
    rot = LANTERN_ROT

    # 1. Cast-iron octagonal watchroom murette (lower drum with molded base plinth & sill cornice).
    murette_prof = [
        (LANTERN_R + 0.24, LANTERN_Z0, ao_col(0.78, cool=0.10), True),
        (LANTERN_R + 0.24, LANTERN_Z0 + 0.18, ao_col(0.86, cool=0.08), True),
        (LANTERN_R + 0.10, LANTERN_Z0 + 0.26, ao_col(0.84, cool=0.08), True),
        (LANTERN_R + 0.08, MURETTE_Z1 - 0.16, ao_col(0.92, cool=0.06), True),
        (LANTERN_R + 0.20, MURETTE_Z1 - 0.08, ao_col(0.95, cool=0.04), True),
        (LANTERN_R + 0.20, MURETTE_Z1 + 0.04, ao_col(0.99, cool=0.02), True),
        (LANTERN_R + 0.04, MURETTE_Z1 + 0.08, ao_col(0.96, cool=0.02), True),
    ]
    add_lathe(
        bm, uv, col, murette_prof, n, MAT_CAP, rot=rot,
        u_tiles=4.0, v_scale=0.55, cap_bot=True, cap_top=True, sharp_verticals=True,
    )

    # Small recessed gallery access hatch door on the +X watchroom face (visible on hero & lantern views).
    hatch_ang = 0.0  # flat face facing +X
    h_out = Vector((math.cos(hatch_ang), math.sin(hatch_ang), 0.0))
    h_right = Vector((-math.sin(hatch_ang), math.cos(hatch_ang), 0.0))
    h_up = Vector((0.0, 0.0, 1.0))
    ap_murette = (LANTERN_R + 0.09) * math.cos(math.pi / n)
    h_z0 = GALLERY_Z1 + 0.06
    h_h = 1.06
    add_local_box(
        bm, uv, col,
        h_out * (ap_murette + 0.02) + h_up * (h_z0 + h_h * 0.5),
        h_right, h_out, h_up,
        0.40, 0.09, h_h * 0.5 + 0.04,
        MAT_IRON, ao_col(0.76, cool=0.10), ao_col(0.94, cool=0.04),
    )
    add_local_box(
        bm, uv, col,
        h_out * (ap_murette + 0.085) + h_up * (h_z0 + h_h * 0.5),
        h_right, h_out, h_up,
        0.31, 0.04, h_h * 0.45,
        MAT_WOOD, ao_col(0.76, warm=0.04), ao_col(0.94, warm=0.06),
    )
    add_local_box(
        bm, uv, col,
        h_out * (ap_murette + 0.13) + h_right * 0.21 + h_up * (h_z0 + h_h * 0.5),
        h_right, h_out, h_up,
        0.04, 0.035, 0.06,
        MAT_BRASS, ao_col(0.88, warm=0.08), ao_col(1.00, warm=0.10),
    )

    # 2. Glazed octagonal lantern drum with clean PER-PANE [0..1, 0..1] UVs (zero vertical seams!).
    glass_r = LANTERN_R - 0.02
    glass_prof = [
        (glass_r, MURETTE_Z1 - 0.02, ao_col(0.92, cool=0.02), True),
        (glass_r, GLASS_Z1 + 0.02, ao_col(1.00, warm=0.02), True),
    ]
    add_lathe(
        bm, uv, col, glass_prof, n, MAT_GLASS, rot=rot,
        cap_bot=True, cap_top=True, sharp_verticals=True, per_face_uv=True,
    )

    # 3. True face-seated forged-iron glazing cage (ZERO floating mullions!).
    corners_bot = _ngon_pts(MURETTE_Z1 - 0.02, glass_r, n, rot)
    corners_top = _ngon_pts(GLASS_Z1 + 0.02, glass_r, n, rot)
    c_iron_lo = ao_col(0.78, cool=0.10)
    c_iron_hi = ao_col(0.96, cool=0.04)

    for i in range(n):
        j = (i + 1) % n
        # Sturdy corner iron pilaster seated cleanly over the octagonal glass vertex.
        ang_c = rot + i * math.tau / n
        cx = (glass_r + 0.03) * math.cos(ang_c)
        cy = (glass_r + 0.03) * math.sin(ang_c)
        pier_prof = [
            (0.072, MURETTE_Z1 - 0.04, c_iron_lo, True),
            (0.066, GLASS_Z1 + 0.04, c_iron_hi, True),
        ]
        add_lathe(bm, uv, col, pier_prof, 6, MAT_IRON, cx=cx, cy=cy, u_tiles=1.0, v_scale=0.8)

        # EXACT face-midpoint vertical mullion — sits flush on the flat octagonal glass face!
        mid_bot = (corners_bot[i] + corners_bot[j]) * 0.5
        mid_top = (corners_top[i] + corners_top[j]) * 0.5
        ang_m = rot + (i + 0.5) * math.tau / n
        face_n = Vector((math.cos(ang_m), math.sin(ang_m), 0.0))
        add_oriented_beam(
            bm, uv, col,
            mid_bot + face_n * 0.025,
            mid_top + face_n * 0.025,
            0.038, 0.038, MAT_IRON, c_iron_lo, c_iron_hi, ref_hint=face_n,
        )

    # Four seamless octagonal horizontal iron glazing rings (sill, lower/upper transoms, head)
    # seated flush along the glass plane with clean mitered corners.
    gl_h = GLASS_Z1 - MURETTE_Z1
    ring_specs = (
        (MURETTE_Z1 + 0.03, 0.042),
        (MURETTE_Z1 + gl_h * 0.34, 0.030),
        (MURETTE_Z1 + gl_h * 0.67, 0.030),
        (GLASS_Z1 - 0.03, 0.042),
    )
    for z_ring, half in ring_specs:
        r_mid = glass_r + 0.035
        r_loop = [
            (r_mid - half, z_ring - half, c_iron_lo, True),
            (r_mid + half, z_ring - half, c_iron_lo, True),
            (r_mid + half, z_ring + half, c_iron_hi, True),
            (r_mid - half, z_ring + half, c_iron_hi, True),
        ]
        add_revolved_ring(
            bm, uv, col, r_loop, n, MAT_IRON, rot=rot,
            u_tiles=4.0, v_scale=0.8, sharp_verticals=True,
        )

    # 4. Ornate cast-iron lantern cornice & gutter rim with 8 corner scupper brackets.
    cornice_prof = [
        (LANTERN_R + 0.04, GLASS_Z1 - 0.04, ao_col(0.80, cool=0.10), True),
        (LANTERN_R + 0.24, GLASS_Z1 + 0.08, ao_col(0.86, cool=0.08), True),
        (LANTERN_R + 0.36, GLASS_Z1 + 0.16, ao_col(0.94, cool=0.04), True),
        (LANTERN_R + 0.36, CORNICE_Z1 - 0.04, ao_col(0.98, cool=0.02), True),
        (LANTERN_R + 0.22, CORNICE_Z1 + 0.04, ao_col(0.96, cool=0.04), True),
    ]
    add_lathe(
        bm, uv, col, cornice_prof, n, MAT_CAP, rot=rot,
        u_tiles=4.0, v_scale=0.65, cap_bot=True, cap_top=True, sharp_verticals=True,
    )
    # 8 corner rainwater scupper spouts projecting cleanly from the lantern eaves.
    for i in range(n):
        ang_c = rot + i * math.tau / n
        rad = Vector((math.cos(ang_c), math.sin(ang_c), 0.0))
        p0 = rad * (LANTERN_R + 0.22) + Vector((0.0, 0.0, CORNICE_Z1 - 0.12))
        p1 = rad * (LANTERN_R + 0.50) + Vector((0.0, 0.0, CORNICE_Z1 - 0.17))
        add_oriented_beam(bm, uv, col, p0, p1, 0.052, 0.044, MAT_IRON, c_iron_lo, c_iron_hi)

    # 5. Graceful double-curved ogee/bell coastal cupola dome (16-sided smooth lathe)
    # + 8 raised standing-seam ribs sweeping from eaves to lantern collar.
    dome_z0 = CORNICE_Z1 - 0.02
    dome_h = DOME_Z1 - dome_z0
    dome_r0 = LANTERN_R + 0.16
    dome_r1 = 0.44

    def _dome_r(t: float) -> float:
        # Classic maritime bell-ogee profile: full domed shoulder tapering smoothly into neck.
        return dome_r1 + (dome_r0 - dome_r1) * (math.cos(t * math.pi * 0.5) ** 1.15)

    dome_ts = [0.0, 0.18, 0.38, 0.58, 0.78, 1.0]
    dome_prof = []
    for t in dome_ts:
        z = dome_z0 + dome_h * t
        r = _dome_r(t)
        c = ao_col(0.82 + 0.18 * (t ** 0.75), cool=0.10 * (1.0 - t), warm=0.04 * t)
        dome_prof.append((r, z, c, t in (0.0, 1.0)))
    add_lathe(
        bm, uv, col, dome_prof, 16, MAT_CAP, rot=rot,
        u_tiles=4.0, v_scale=0.50, cap_bot=True, cap_top=True,
    )

    # 8 raised standing-seam dome ribs following the exact dome curve.
    rib_ts = [0.0, 0.34, 0.66, 0.96]
    for i in range(n):
        ang_c = rot + i * math.tau / n
        rad = Vector((math.cos(ang_c), math.sin(ang_c), 0.0))
        for k in range(len(rib_ts) - 1):
            t0, t1 = rib_ts[k], rib_ts[k + 1]
            pa = rad * (_dome_r(t0) + 0.03) + Vector((0.0, 0.0, dome_z0 + dome_h * t0))
            pb = rad * (_dome_r(t1) + 0.03) + Vector((0.0, 0.0, dome_z0 + dome_h * t1))
            add_oriented_beam(
                bm, uv, col, pa, pb, 0.038, 0.038, MAT_IRON,
                ao_col(0.80 + 0.14 * t0, cool=0.08),
                ao_col(0.80 + 0.14 * t1, cool=0.06),
            )

    # 6. Weathered-brass cupola collar, iconic spherical ventilator ball, and lightning-rod finial
    # reaching exact Z = 28.00 m.
    finial_prof = [
        (0.50, DOME_Z1 - 0.06, ao_col(0.82, warm=0.04), True),
        (0.46, DOME_Z1 + 0.10, ao_col(0.90, warm=0.06), True),
        (0.24, DOME_Z1 + 0.16, ao_col(0.84, warm=0.06), False),
        # Spherical ventilator ball (center Z = 27.25 m, radius 0.35 m)
        (0.32, 27.10, ao_col(0.92, warm=0.08), False),
        (0.35, 27.24, ao_col(0.97, warm=0.10), False),
        (0.31, 27.38, ao_col(1.00, warm=0.10), False),
        (0.16, 27.51, ao_col(0.96, warm=0.10), False),
        # Tapered finial neck & lightning spire to exact 28.00 m
        (0.10, 27.59, ao_col(0.92, warm=0.08), True),
        (0.032, VENT_Z1, ao_col(1.00, warm=0.10), True),
    ]
    add_lathe(bm, uv, col, finial_prof, 10, MAT_BRASS, u_tiles=2.0, v_scale=0.80, cap_bot=True, cap_top=True)

    # Classic coastal weathervane cross-bar on the finial spire (Z = 27.72 m).
    add_oriented_beam(
        bm, uv, col,
        Vector((-0.44, 0.0, 27.72)),
        Vector((0.44, 0.0, 27.72)),
        0.026, 0.026, MAT_BRASS,
        ao_col(0.90, warm=0.08), ao_col(1.00, warm=0.10),
    )


def add_door_and_stairs(bm, uv, col) -> None:
    """Monumental pedimented stone doorway (+Y), solid 2-step stoop, and sloped-cheek buried sub-stairs."""
    y_back = 2.45
    y_outer = 4.00
    y_leaf_front = 3.68
    x0 = -DOOR_W * 0.5
    x1 = DOOR_W * 0.5
    z0 = DOOR_SILL
    z1 = DOOR_SILL + DOOR_H  # 2.82 m

    stone_dk = ao_col(0.68, cool=0.10)
    stone_mid = ao_col(0.84, cool=0.04, warm=0.04)
    stone_lt = ao_col(0.97, warm=0.08)
    reveal_c = ao_col(0.72, cool=0.08)
    wood_lo = ao_col(0.76, warm=0.04)
    wood_hi = ao_col(0.95, warm=0.06)
    iron_lo = ao_col(0.74, cool=0.10)
    iron_hi = ao_col(0.94, cool=0.04)

    # 1. Solid masonry foundation under the doorway pavilion down to FOOT_Z0 (-1.80 m).
    # Prevents any hollow gap beneath the threshold on 35 deg slopes.
    add_solid_box(
        bm, uv, col,
        -1.12, 1.12,
        y_back, y_outer + 0.04,
        FOOT_Z0, z0 + 0.02,
        MAT_STONE, stone_dk, stone_mid,
    )

    # 2. Heavy dressed stone entrance pavilion jambs & lintel embedded cleanly into the battered plinth.
    # Left & right stone pilasters (with subtle stepped outer shoulder).
    for xa, xb in ((-1.02, x0), (x1, 1.02)):
        add_solid_box(bm, uv, col, xa, xb, y_back, y_outer, z0 - 0.04, z1 + 0.14, MAT_STONE, stone_mid, stone_lt)
    # Recessed dark inner reveal lining (creates crisp architectural shadow depth).
    add_solid_box(bm, uv, col, x0 - 0.02, x0 + 0.06, y_leaf_front - 0.04, y_outer - 0.03, z0, z1, MAT_STONE, reveal_c, stone_mid)
    add_solid_box(bm, uv, col, x1 - 0.06, x1 + 0.02, y_leaf_front - 0.04, y_outer - 0.03, z0, z1, MAT_STONE, reveal_c, stone_mid)
    add_solid_box(bm, uv, col, x0, x1, y_leaf_front - 0.04, y_outer - 0.03, z1 - 0.06, z1 + 0.02, MAT_STONE, reveal_c, stone_mid)

    # Dressed granite threshold slab projecting slightly under the door.
    add_solid_box(bm, uv, col, -1.06, 1.06, y_leaf_front - 0.06, y_outer + 0.08, z0 - 0.10, z0 + 0.03, MAT_STONE, stone_mid, stone_lt)

    # Heavy granite lintel course & sculpted pitched pediment hood crowning the doorway
    # (ties smoothly into the plinth water-table cornice at Z = 3.16..3.38 m).
    add_solid_box(bm, uv, col, -1.08, 1.08, y_back, y_outer + 0.06, z1, z1 + 0.28, MAT_STONE, stone_mid, stone_lt)
    # Extruded triangular stone pediment cap with overhang.
    ped_poly = [
        (-1.18, z1 + 0.26),
        (1.18, z1 + 0.26),
        (1.18, z1 + 0.38),
        (0.0, z1 + 0.84),
        (-1.18, z1 + 0.38),
    ]
    add_extruded_poly(
        bm, uv, col, ped_poly,
        origin=Vector((0.0, 0.0, 0.0)),
        axis_u=Vector((1.0, 0.0, 0.0)),
        axis_v=Vector((0.0, 0.0, 1.0)),
        axis_w=Vector((0.0, 1.0, 0.0)),
        w0=y_back, w1=y_outer + 0.18,
        mat_idx=MAT_STONE,
        z_col_fn=lambda z: ao_col(height_ao(z, z1 + 0.24, z1 + 0.86, 0.86, 0.99), warm=0.06),
    )

    # 3. Recessed panelled weathered oak door with framing stiles, cross-rails, upper glazed port light,
    # forged-iron spear-tip strap hinges, and brass ring handle.
    y_leaf0 = y_leaf_front - 0.12
    add_solid_box(bm, uv, col, x0 + 0.05, x1 - 0.05, y_leaf0, y_leaf_front, z0 + 0.02, z1 - 0.04, MAT_WOOD, wood_lo, wood_hi)
    # Raised outer door frame stiles & cross-rails (real carpentry relief!).
    for sx0, sx1 in ((x0 + 0.05, x0 + 0.20), (x1 - 0.20, x1 - 0.05)):
        add_solid_box(bm, uv, col, sx0, sx1, y_leaf_front - 0.02, y_leaf_front + 0.045, z0 + 0.03, z1 - 0.05, MAT_WOOD, wood_lo, wood_hi)
    for bz0, bz1 in ((z0 + 0.03, z0 + 0.22), (z0 + 1.04, z0 + 1.22), (z1 - 0.22, z1 - 0.05)):
        add_solid_box(bm, uv, col, x0 + 0.18, x1 - 0.18, y_leaf_front - 0.02, y_leaf_front + 0.045, bz0, bz1, MAT_WOOD, wood_lo, wood_hi)
    # Upper recessed 2-pane coastal glass port light in the door (Z = 1.88..2.44 m).
    add_solid_box(
        bm, uv, col,
        -0.30, 0.30,
        y_leaf_front - 0.01, y_leaf_front + 0.035,
        z0 + 1.46, z0 + 2.02,
        MAT_GLASS, ao_col(0.88, cool=0.04), ao_col(1.00), per_face_uv=True,
    )
    add_solid_box(bm, uv, col, -0.34, 0.34, y_leaf_front + 0.01, y_leaf_front + 0.055, z0 + 1.42, z0 + 1.48, MAT_IRON, iron_lo, iron_hi)
    add_solid_box(bm, uv, col, -0.34, 0.34, y_leaf_front + 0.01, y_leaf_front + 0.055, z0 + 2.00, z0 + 2.06, MAT_IRON, iron_lo, iron_hi)
    add_solid_box(bm, uv, col, -0.025, 0.025, y_leaf_front + 0.01, y_leaf_front + 0.055, z0 + 1.46, z0 + 2.02, MAT_IRON, iron_lo, iron_hi)

    # Heavy forged-iron strap hinges (left jamb side as seen facing the door from +Y -> +X side).
    for hz in (z0 + 0.42, z0 + 1.13, z1 - 0.36):
        add_solid_box(bm, uv, col, x1 - 0.62, x1 - 0.06, y_leaf_front + 0.02, y_leaf_front + 0.065, hz - 0.045, hz + 0.045, MAT_IRON, iron_lo, iron_hi)
    # Brass escutcheon plate & door handle on the opening side (-X side).
    add_solid_box(bm, uv, col, x0 + 0.14, x0 + 0.25, y_leaf_front + 0.02, y_leaf_front + 0.070, z0 + 0.96, z0 + 1.24, MAT_BRASS, ao_col(0.86, warm=0.06), ao_col(1.00, warm=0.10))
    add_solid_box(bm, uv, col, x0 + 0.17, x0 + 0.22, y_leaf_front + 0.05, y_leaf_front + 0.125, z0 + 1.07, z0 + 1.13, MAT_BRASS, ao_col(0.88, warm=0.08), ao_col(1.00, warm=0.10))

    # Coastal brass-and-iron bulkhead wall lantern beside the doorway (on the -X stone pilaster).
    sx_lamp = -0.82
    sy_lamp = y_outer + 0.09
    sz_lamp = z0 + 1.88
    add_solid_box(bm, uv, col, sx_lamp - 0.08, sx_lamp + 0.08, y_outer - 0.03, sy_lamp, sz_lamp - 0.14, sz_lamp + 0.14, MAT_IRON, iron_lo, iron_hi)
    add_solid_box(bm, uv, col, sx_lamp - 0.09, sx_lamp + 0.09, sy_lamp - 0.02, sy_lamp + 0.16, sz_lamp - 0.12, sz_lamp + 0.10, MAT_GLASS, ao_col(0.92, warm=0.06), ao_col(1.00, warm=0.08), per_face_uv=True)
    add_solid_box(bm, uv, col, sx_lamp - 0.13, sx_lamp + 0.13, sy_lamp - 0.04, sy_lamp + 0.20, sz_lamp + 0.09, sz_lamp + 0.17, MAT_BRASS, ao_col(0.88, warm=0.08), ao_col(1.00, warm=0.10))

    # 4. Solid grounded two-step stone stoop above Z = 0 (extending down to FOOT_Z0 so zero floating gaps!).
    y_step2_end = y_outer + 0.42
    y_step1_end = y_step2_end + 0.34
    add_solid_box(bm, uv, col, -STAIR_W * 0.5, STAIR_W * 0.5, y_outer - 0.04, y_step2_end, FOOT_Z0, DOOR_SILL, MAT_STONE, stone_dk, stone_lt)
    add_solid_box(bm, uv, col, -STAIR_W * 0.5, STAIR_W * 0.5, y_step2_end - 0.02, y_step1_end, FOOT_Z0, 0.21, MAT_STONE, stone_dk, stone_lt)
    # Crisp protruding nosing lips on the two above-ground stoop treads.
    add_solid_box(bm, uv, col, -STAIR_W * 0.5 - 0.02, STAIR_W * 0.5 + 0.02, y_outer - 0.02, y_step2_end + 0.03, DOOR_SILL - 0.06, DOOR_SILL + 0.01, MAT_STONE, stone_mid, stone_lt)
    add_solid_box(bm, uv, col, -STAIR_W * 0.5 - 0.02, STAIR_W * 0.5 + 0.02, y_step2_end - 0.01, y_step1_end + 0.03, 0.15, 0.22, MAT_STONE, stone_mid, stone_lt)

    # 5. Buried descending sub-stairs (9 steps, 0.20 m risers, 0.31 m treads, solid down to FOOT_Z0 = -1.80 m).
    y_sub0 = y_step1_end - 0.02
    c_sub_bot = ao_col(0.66, cool=0.10)
    c_sub_top = ao_col(0.86, cool=0.04, warm=0.02)
    for i in range(N_SUB):
        # Step 0 sits right below Z = 0 (-0.008 m) so it never z-fights on flat terrain,
        # while stepping cleanly at exact 0.20 m risers down to -1.608 m (and bottom riser to -1.80 m).
        z_top = -0.008 - i * RISER
        ya = y_sub0 + i * TREAD
        yb = ya + TREAD + 0.025
        add_solid_box(
            bm, uv, col,
            -STAIR_W * 0.5, STAIR_W * 0.5,
            ya, yb,
            FOOT_Z0, max(z_top, FOOT_Z0 + 0.04),
            MAT_STONE, c_sub_bot, c_sub_top,
        )

    # 6. Sweeping solid sloped granite parapet cheek walls flanking both the stoop AND sub-stairs
    # all the way down to FOOT_Z0 = -1.80 m (reads heroically on flat ground AND 35 deg slopes!).
    y_sub_end = y_sub0 + N_SUB * TREAD + 0.08
    cheek_poly = [
        (y_outer - 0.10, FOOT_Z0),
        (y_sub_end, FOOT_Z0),
        (y_sub_end, FOOT_Z0 + 0.28),
        (y_step1_end + 0.04, 0.44),
        (y_outer - 0.10, 0.70),
    ]
    cheek_w = 0.24
    for side in (-1.0, 1.0):
        x_in = side * (STAIR_W * 0.5 - 0.02)
        x_out = side * (STAIR_W * 0.5 + cheek_w)
        xa, xb = (x_out, x_in) if side < 0.0 else (x_in, x_out)
        add_extruded_poly(
            bm, uv, col, cheek_poly,
            origin=Vector((0.0, 0.0, 0.0)),
            axis_u=Vector((0.0, 1.0, 0.0)),
            axis_v=Vector((0.0, 0.0, 1.0)),
            axis_w=Vector((1.0, 0.0, 0.0)),
            w0=xa, w1=xb,
            mat_idx=MAT_STONE,
            z_col_fn=lambda z: ao_col(height_ao(z, FOOT_Z0, 0.72, 0.66, 0.94), cool=0.08 if z < 0.0 else 0.02, warm=0.05 if z >= 0.0 else 0.0),
        )
        # Proud granite pier cap atop each stoop cheek head above Z = 0.
        add_solid_box(
            bm, uv, col,
            xa - 0.03, xb + 0.03,
            y_outer - 0.12, y_step2_end + 0.02,
            0.66, 0.76,
            MAT_STONE, stone_mid, stone_lt,
        )


def build(mats: list[bpy.types.Material]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    add_foundation_and_plinth(bm, uv, col)
    add_shaft_and_daymark(bm, uv, col)
    add_gallery(bm, uv, col)
    add_lantern(bm, uv, col)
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
    mod.split_angle = math.radians(44.0)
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


def export_gltf(
    obj: bpy.types.Object,
    tex_paths: dict[str, str],
    mat_defs: list[tuple[str, str, int | None]],
) -> str:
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

    wanted = sorted({os.path.basename(p) for p in tex_paths.values()})
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = ((img.get("name") or "") + " " + old).lower()
        chosen = wanted[0]
        for fname in wanted:
            stem = fname.replace(".png", "").lower()
            if stem in raw or fname.lower() in raw:
                chosen = fname
                break
        if "plaster" in raw or "lime" in raw:
            chosen = os.path.basename(tex_paths["plaster"])
        elif "glass" in raw or "lantern" in raw:
            chosen = os.path.basename(tex_paths["glass"])
        elif "iron" in raw or "forged" in raw:
            chosen = os.path.basename(tex_paths["iron"])
        elif "wood" in raw or "alpine_wood" in raw or "weathered" in raw:
            chosen = os.path.basename(tex_paths["wood"])
        elif "stone" in raw or "rock" in raw or "granite" in raw or "seawall" in raw or "quay" in raw:
            chosen = os.path.basename(tex_paths["stone"])
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    tint_by_name = {name: tint for name, _k, tint in mat_defs}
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
    smooth_shaft_verts = 0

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
            mat_name = doc["materials"][prim["material"]]["name"]
            if mat_name == "Coast_LimePlaster":
                # Verify real smooth shading on the cylindrical shaft: shared vertices
                # appear in multiple triangles (index reuse > 2x vertex count).
                smooth_shaft_verts = len(pos)
                assert len(idx) > len(pos) * 2.5, (
                    f"shaft appears unwelded / flat-faceted (indices={len(idx)}, verts={len(pos)})"
                )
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
                # Door leaf sits on Blender +Y (~3.68) -> glTF -Z (~-3.68); outward is -Z.
                c = ((p0[0] + p1[0] + p2[0]) / 3, (p0[1] + p1[1] + p2[1]) / 3, (p0[2] + p1[2] + p2[2]) / 3)
                if abs(c[0]) < 0.55 and 0.50 < c[1] < 2.80 and -3.85 < c[2] < -3.45:
                    if fn[2] < -0.45:
                        door_hits += 1
                    elif fn[2] > 0.45:
                        door_wrong += 1
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert door_hits >= 1, f"no outward door-leaf samples (wrong={door_wrong})"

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
        "smooth_shaft_verts": smooth_shaft_verts,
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
        bg.inputs[1].default_value = 0.90
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.9
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(28))

    bpy.ops.object.light_add(type="AREA", location=(8.0, 18.0, 12.0))
    fill = bpy.context.active_object
    fill.data.energy = 750.0
    fill.data.size = 18.0
    fill.data.color = (0.82, 0.91, 1.0)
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


def _clear_preview_helpers(keep: bpy.types.Object) -> None:
    for o in list(bpy.data.objects):
        if o != keep and o.type in ("CAMERA", "LIGHT", "MESH"):
            bpy.data.objects.remove(o, do_unlink=True)


def render_turntable(obj: bpy.types.Object) -> str:
    """Four 3/4 turns, floor at Z = 0, door (+Y) readable on the first frame."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final.png")

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)

    pitch = 13.6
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
    ground.scale = (80.0, 40.0, 1.0)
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
    need_w = span.x * 1.12
    need_h = (span.z + 2.4) * 1.16
    cam.data.ortho_scale = max(need_w, need_h * aspect)
    look = Vector((centre.x, centre.y, (mn.z + mx.z) * 0.5))
    cam.location = look + Vector((0.0, span.y * 0.5 + 36.0, span.z * 0.18))
    _aim_camera(cam, cam.location, look)
    cam.data.clip_start = 0.05
    cam.data.clip_end = 160.0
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
    _clear_preview_helpers(obj)

    obj.hide_render = False
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)

    ang = math.radians(35.0)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.name = "_preview_slope_35"
    slab = 10.0
    half = slab * 0.5
    slope.scale = (36.0, 36.0, slab)
    slope.rotation_euler = (-ang, 0.0, 0.0)
    slope.location = (
        0.0,
        -math.sin(ang) * half,
        -math.cos(ang) * half,
    )
    slope.data.materials.append(_make_simple_mat("HeadlandSlope", hex_lin_rgba(0x8A8176), alpha=1.0))

    scene = bpy.context.scene
    scene.render.resolution_x = 960
    scene.render.resolution_y = 1080
    _setup_world_and_lights(scene)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 28.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 200.0
    _aim_camera(cam, Vector((26.0, 40.0, 12.5)), Vector((0.0, 1.0, 11.0)))
    scene.camera = cam
    _render(scene, out_path)
    bpy.data.objects.remove(slope, do_unlink=True)
    return out_path


def render_hero(obj: bpy.types.Object) -> str:
    """Single 3/4 of the door face so plinth, stairs, gallery, and lantern read."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_hero.png")
    _clear_preview_helpers(obj)

    obj.hide_render = False
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.scale = (22.0, 22.0, 1.0)
    ground.data.materials.append(_make_simple_mat("CoastDatumHero", hex_lin_rgba(0xC2A57A), alpha=1.0))

    scene = bpy.context.scene
    scene.render.resolution_x = 960
    scene.render.resolution_y = 1280
    _setup_world_and_lights(scene)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 32.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 200.0
    _aim_camera(cam, Vector((15.2, 26.4, 7.6)), Vector((0.0, 1.0, 12.0)))
    scene.camera = cam
    _render(scene, out_path)
    bpy.data.objects.remove(ground, do_unlink=True)
    return out_path


def render_lantern_close(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_lantern.png")
    _clear_preview_helpers(obj)
    obj.hide_render = False
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)

    scene = bpy.context.scene
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 960
    _setup_world_and_lights(scene)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 40.0
    cam.data.clip_start = 0.05
    cam.data.clip_end = 80.0
    _aim_camera(cam, Vector((9.2, 12.0, 24.4)), Vector((0.0, 0.15, 24.6)))
    scene.camera = cam
    _render(scene, out_path)
    return out_path


def render_door_close(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_door.png")
    _clear_preview_helpers(obj)
    obj.hide_render = False
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.scale = (16.0, 16.0, 1.0)
    ground.data.materials.append(_make_simple_mat("CoastDatumDoor", hex_lin_rgba(0xC2A57A), alpha=1.0))

    scene = bpy.context.scene
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 960
    _setup_world_and_lights(scene)
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 38.0
    cam.data.clip_start = 0.05
    cam.data.clip_end = 80.0
    _aim_camera(cam, Vector((4.8, 10.8, 2.3)), Vector((0.0, 3.8, 1.65)))
    scene.camera = cam
    _render(scene, out_path)
    bpy.data.objects.remove(ground, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    owned = generate_owned_textures()
    tex_paths = resolve_textures(owned)
    mat_defs = build_material_defs(tex_paths)
    mats = make_materials(tex_paths, mat_defs)
    obj = build(mats)
    gltf_path = export_gltf(obj, tex_paths, mat_defs)
    stats = verify_gltf(gltf_path)
    turntable = render_turntable(obj)
    slope = render_slope_check(obj)
    hero = render_hero(obj)
    lantern = render_lantern_close(obj)
    door = render_door_close(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_lighthouse Hero Polish Summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Turntable:       {turntable}")
    print(f"Slope check:     {slope}")
    print(f"Hero 3/4:        {hero}")
    print(f"Lantern close:   {lantern}")
    print(f"Door close:      {door}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print("Facing:          Blender +Y -> glTF -Z (front door)")
    print(f"AABB min:        X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f} (glTF Y-up)")
    print(f"AABB max:        X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(f"Size:            {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f} m")
    print(f"Height above 0:  {mx[1]:.3f} m (target {HEIGHT_M:.1f})")
    print(f"Buried depth:    {mn[1]:.3f} m (target {FOOT_Z0:.2f})")
    print(f"Gallery span X:  {sz[0]:.3f} m (target 8.6)")
    print(f"Triangles:       {stats['tris']} (budget 2000-8000)")
    print(f"Smooth shaft v:  {stats['smooth_shaft_verts']}")
    print(f"Closed shells:   {stats['closed_shells']} inverted={stats['inverted_shells']}")
    print(f"Min COLOR_0 lin: {stats['min_color0_lin']:.4f}")
    print(f"Door samples:    {stats['door_hits']}")
    if stats["tris"] < 2000 or stats["tris"] > 8000:
        print("TRIANGLE BUDGET WARNING", file=sys.stderr)
        return 3
    if abs(mx[1] - HEIGHT_M) > 0.20:
        print("HEIGHT WARNING", file=sys.stderr)
        return 4
    if mn[1] > FOOT_Z0 + 0.05:
        print("BURIAL WARNING", file=sys.stderr)
        return 5
    print("PP_LIGHTHOUSE_FINAL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
