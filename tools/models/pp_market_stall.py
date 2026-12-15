# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Final Polish for `pp_market_stall` (Millbrook Market Square Stall).

Cheerful canvas-canopy market stall for Millbrook's brick Market Square, authored in
Blender 5.3 matching the Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/alpine-village.md`) and Blender-to-Godot contract (`docs/blender-assets.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Facing direction: Open customer counter faces Blender `-Y` (glTF `+Z`).
- Footprint & height: 3.60 m wide (X) x 2.40 m deep (Y), 2.95 m tall above Z = 0.0.
- Buried footing: Four corner timber legs & solid counter base extend down to Z = -1.20 m
  with closed bottom caps so it never floats on crowned/sloped plazas
  (`origin_at_base: false`, `lift_m: 0.0`).
- Two 512x512 seamless procedural textures (`market_stall_wood.png`, `market_stall_canvas.png`)
  in `godot/assets/penguin-pass/textures/` with sRGB luminance strictly in 0.18..0.88.
- Smooth shading (`face.smooth = True`) with selective sharp creases (`EDGE_SPLIT` at 46 deg),
  clean UVs (`TEXCOORD_0`), linear `COLOR_0 >= 0.27`, opaque matte PBR (`roughness = 0.96`,
  `metallic = 0.0`, `specularFactor = 0.0`, `OPAQUE`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_market_stall.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_market_stall"
FOOT_Z0 = -1.20
TEX_SIZE = 512


# ---------------------------------------------------------------------------
# Colour helpers (sRGB <-> Linear)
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
    """Smooth sRGB AO vertex colour kept >= 0.64 sRGB (linear >= 0.36 >= 0.27)."""
    v = max(0.64, min(1.0, v))
    return (
        clamp01(v - cool * 0.035 + warm * 0.025),
        clamp01(v - cool * 0.012 + warm * 0.010),
        clamp01(v + cool * 0.030 - warm * 0.020),
        1.0,
    )


# ---------------------------------------------------------------------------
# Vectorized seamless 512x512 procedural textures (market_stall_*.png)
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
    return val / norm


def _save_png(filename: str, rgb: np.ndarray) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    rgb = np.clip(rgb, 0.0, 1.0)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    min_l = float(lum.min())
    max_l = float(lum.max())
    avg_l = float(lum.mean())
    assert 0.18 <= min_l and max_l <= 0.88, (
        f"{filename} sRGB luma [{min_l:.3f}, {max_l:.3f}] outside [0.18, 0.88]"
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
    print(f"wrote {path} (luma min={min_l:.3f} avg={avg_l:.3f} max={max_l:.3f})")
    return path


def generate_textures() -> dict[str, str]:
    """Generate two 512x512 seamless matte stylized travel-poster textures."""
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)  # shape (H, W)

    def h_idx(idx_arr: np.ndarray, seed: float) -> np.ndarray:
        val = np.sin(idx_arr * 127.1 + seed * 74.7) * 43758.5453123
        return val - np.floor(val)

    # 1) market_stall_wood.png — Warm alpine oak timber planks & grain (#7C5334..#A6774D)
    planks = 4
    p_idx = np.floor(u * planks).astype(np.int32) % planks
    pu = (u * planks) % 1.0
    p_tone = 0.91 + 0.15 * h_idx(p_idx, 4.3)
    p_warm = (h_idx(p_idx + 17, 8.1) - 0.5) * 0.032

    grain_warp = (_fbm_grid(u, v, 6, 3, 2, 19.4) - 0.5) * 0.14
    rings = np.sin((u * 24.0 + grain_warp * 11.0) * math.tau) * 0.5 + 0.5
    streaks = _fbm_grid(u, v, 16, 4, 3, 41.7)
    macro = _fbm_grid(u, v, 4, 4, 2, 7.2)

    w_var = (0.89 + 0.12 * streaks + 0.05 * (rings - 0.5) + 0.04 * (macro - 0.5)) * p_tone
    # Subtle plank seam groove + warm chamfer highlight along plank edges
    seam_d = np.minimum(pu, 1.0 - pu)
    seam = np.clip(seam_d / 0.035, 0.0, 1.0)
    seam_sm = 0.72 + 0.28 * (seam * seam * (3.0 - 2.0 * seam))
    chamfer = 1.0 + 0.04 * np.clip((0.10 - np.abs(pu - 0.08)) / 0.06, 0.0, 1.0)

    bo = hex_srgb(0x9C6C45)
    wood_rgb = np.stack([
        (bo[0] + p_warm) * w_var * seam_sm * chamfer,
        (bo[1] + p_warm * 0.45) * w_var * seam_sm * chamfer,
        (bo[2] - p_warm * 0.30) * w_var * seam_sm * chamfer,
    ], axis=-1)
    p_wood = _save_png("market_stall_wood.png", wood_rgb)

    # 2) market_stall_canvas.png — Crisp slate-blue (#4C7A9C) & warm-cream (#EFE6D4)
    #    woven canvas awning stripes (2 full Blue+Cream pairs = 4 stripes across U)
    stripes = 4
    s_pos = (u * stripes) % 1.0
    s_idx = np.floor(u * stripes).astype(np.int32) % stripes
    is_blue = (s_idx % 2 == 0).astype(np.float64)

    # Subtle woven canvas warp & weft texture + gentle sunlit cloth undulation
    warp = np.sin(u * 128.0 * math.tau) * 0.5 + 0.5
    weft = np.sin(v * 128.0 * math.tau) * 0.5 + 0.5
    weave = 0.975 + 0.028 * (warp * 0.55 + weft * 0.45 - 0.5)
    cloth_noise = 0.96 + 0.07 * (_fbm_grid(u, v, 8, 6, 3, 55.2) - 0.5)

    # Crisp stitched seam shading right on stripe borders
    edge_s = np.minimum(s_pos, 1.0 - s_pos)
    stitch = 0.86 + 0.14 * np.clip(edge_s / 0.025, 0.0, 1.0)

    # Slight soft blend at stripe boundary (1-2 px anti-aliasing)
    blue_c = hex_srgb(0x4C7A9C)
    # Clamp warm cream slightly so max luminance stays safely <= 0.875
    cream_c = (0.878, 0.848, 0.785)

    cr = (blue_c[0] * is_blue + cream_c[0] * (1.0 - is_blue)) * weave * cloth_noise * stitch
    cg = (blue_c[1] * is_blue + cream_c[1] * (1.0 - is_blue)) * weave * cloth_noise * stitch
    cb = (blue_c[2] * is_blue + cream_c[2] * (1.0 - is_blue)) * weave * cloth_noise * stitch
    canvas_rgb = np.stack([
        np.minimum(0.89, cr),
        np.minimum(0.87, cg),
        np.minimum(0.83, cb),
    ], axis=-1)
    p_canvas = _save_png("market_stall_canvas.png", canvas_rgb)

    return {"wood": p_wood, "canvas": p_canvas}


# ---------------------------------------------------------------------------
# Pass 2 Matte PBR Materials (textured wood & canvas + matte produce/chalk)
# ---------------------------------------------------------------------------

# (name, tex_key_or_None, baseColorFactor_hex_or_None)
MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("OakTimber", "wood", 0xE6D8CC),       # 0: Warm alpine oak posts, braces, rafters
    ("OakPlank", "wood", None),            # 1: Full-bright plank counter, apron, backsplash
    ("OakDark", "wood", 0xB8A698),         # 2: Dark oak base collars, trim, sign frame
    ("CrateWood", "wood", 0xF5EBDD),       # 3: Lighter pine slatted market crates
    ("AwningCanvas", "canvas", None),      # 4: Striped slate-blue & cream woven canvas
    ("AppleRed", None, 0xC84B3C),          # 5: Matte orchard apples
    ("BakeryGold", None, 0xE6B85C),        # 6: Golden loaves & alpine cheese wheels
    ("CrustWarm", None, 0xC98642),         # 7: Toasted bread crust & cheese rind
    ("LeafyGreen", None, 0x4B8242),        # 8: Leafy greens & cabbage heads
    ("LeafyBright", None, 0x689F54),       # 9: Inner lettuce highlights & apple leaves
    ("ChalkSlate", None, 0x28354A),        # 10: Chalkboard slate (safe luma >= 0.18)
    ("ChalkCream", None, 0xEFE6D4),        # 11: Chalkboard price script flourishes
]

MAT_OAK = 0
MAT_PLANK = 1
MAT_OAK_DARK = 2
MAT_CRATE = 3
MAT_CANVAS = 4
MAT_APPLE = 5
MAT_GOLD = 6
MAT_CRUST = 7
MAT_GREEN = 8
MAT_GREEN_BRIGHT = 9
MAT_SLATE = 10
MAT_CHALK = 11


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    loaded_imgs = {k: bpy.data.images.load(p, check_existing=True) for k, p in tex_paths.items()}
    mats: list[bpy.types.Material] = []
    for name, tkey, hx in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()

        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
        vcol = nodes.new(type="ShaderNodeVertexColor")
        vcol.layer_name = "Col"

        if tkey is not None:
            tex = nodes.new(type="ShaderNodeTexImage")
            tex.image = loaded_imgs[tkey]
            src_socket = tex.outputs["Color"]
            if hx is not None:
                tint = nodes.new(type="ShaderNodeMix")
                tint.data_type = "RGBA"
                tint.blend_type = "MULTIPLY"
                tint.inputs["Factor"].default_value = 1.0
                tint.inputs["B"].default_value = hex_lin_rgba(hx)
                links.new(src_socket, tint.inputs["A"])
                src_socket = tint.outputs["Result"]
            mix_ao = nodes.new(type="ShaderNodeMix")
            mix_ao.data_type = "RGBA"
            mix_ao.blend_type = "MULTIPLY"
            mix_ao.inputs["Factor"].default_value = 1.0
            links.new(src_socket, mix_ao.inputs["A"])
            links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
            links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            mix_ao = nodes.new(type="ShaderNodeMix")
            mix_ao.data_type = "RGBA"
            mix_ao.blend_type = "MULTIPLY"
            mix_ao.inputs["Factor"].default_value = 1.0
            mix_ao.inputs["A"].default_value = hex_lin_rgba(hx if hx is not None else 0xFFFFFF)
            links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
            links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# BMesh geometry helpers
# ---------------------------------------------------------------------------


def _tag_faces(faces: list[bmesh.types.BMFace], mat_idx: int, smooth: bool = True) -> None:
    for f in faces:
        if f.is_valid:
            f.material_index = mat_idx
            f.smooth = smooth


def add_box(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    mat_idx: int,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel: float = 0.0,
) -> list[bmesh.types.BMFace]:
    """Create a closed outward-wound box with optional chamfer bevel."""
    sx, sy, sz = size
    mat = (
        Matrix.Translation(Vector(center))
        @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
        @ Matrix.Diagonal((sx, sy, sz, 1.0))
    )
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    faces = list({f for v in verts for f in v.link_faces})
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
        faces = [f for f in (set(faces) | set(bev.get("faces", []))) if f.is_valid]
    _tag_faces(faces, mat_idx, smooth=True)
    return faces


def add_beam(
    bm: bmesh.types.BMesh,
    p0: Vector,
    p1: Vector,
    width: float,
    thickness: float,
    mat_idx: int,
    up_hint: Vector = Vector((0.0, 0.0, 1.0)),
) -> list[bmesh.types.BMFace]:
    """Create a closed rectangular timber beam spanning p0 -> p1."""
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return []
    fwd = axis / length
    side = fwd.cross(up_hint)
    if side.length < 1e-4:
        side = fwd.cross(Vector((1.0, 0.0, 0.0)))
    side.normalize()
    up = side.cross(fwd).normalized()

    mid = (p0 + p1) * 0.5
    rot = Matrix((side, fwd, up)).transposed().to_4x4()
    xform = Matrix.Translation(mid) @ rot @ Matrix.Diagonal((width, length, thickness, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=xform)
    faces = list({f for v in ret["verts"] for f in v.link_faces})
    _tag_faces(faces, mat_idx, smooth=True)
    return faces


def add_face_outward(
    bm: bmesh.types.BMesh,
    verts: list[bmesh.types.BMVert],
    expected_normal: Vector,
    mat_idx: int,
    smooth: bool = True,
) -> bmesh.types.BMFace:
    f = bm.faces.new(verts)
    f.normal_update()
    if f.normal.dot(expected_normal) < 0.0:
        f.normal_flip()
    f.material_index = mat_idx
    f.smooth = smooth
    return f


def add_scallop_tab(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y_front: float,
    y_back: float,
    z_top: float,
    drop: float,
    mat_idx: int,
    segs: int = 6,
) -> None:
    """Solid closed semicircular scalloped valance tab along X (facing -Y)."""
    xc = 0.5 * (x0 + x1)
    half_w = 0.5 * (x1 - x0)
    front_top_l = bm.verts.new((x0, y_front, z_top))
    front_top_r = bm.verts.new((x1, y_front, z_top))
    back_top_l = bm.verts.new((x0, y_back, z_top))
    back_top_r = bm.verts.new((x1, y_back, z_top))

    f_curve: list[bmesh.types.BMVert] = []
    b_curve: list[bmesh.types.BMVert] = []
    shoulder = 0.055
    arc_drop = max(0.04, drop - shoulder)
    for i in range(segs + 1):
        ang = math.pi * (i / segs)
        px = xc - half_w * math.cos(ang)
        pz = z_top - shoulder - arc_drop * math.sin(ang)
        f_curve.append(bm.verts.new((px, y_front, pz)))
        b_curve.append(bm.verts.new((px, y_back, pz)))

    add_face_outward(bm, [front_top_r, front_top_l] + f_curve, Vector((0.0, -1.0, 0.0)), mat_idx)
    add_face_outward(bm, [back_top_l, back_top_r] + list(reversed(b_curve)), Vector((0.0, 1.0, 0.0)), mat_idx)
    add_face_outward(bm, [front_top_l, front_top_r, back_top_r, back_top_l], Vector((0.0, 0.0, 1.0)), mat_idx)
    add_face_outward(bm, [back_top_l, front_top_l, f_curve[0], b_curve[0]], Vector((-1.0, 0.0, 0.0)), mat_idx)
    add_face_outward(bm, [front_top_r, back_top_r, b_curve[-1], f_curve[-1]], Vector((1.0, 0.0, 0.0)), mat_idx)

    for i in range(segs):
        p0, p1 = f_curve[i].co, f_curve[i + 1].co
        tang = (p1 - p0).normalized()
        out_n = Vector((tang.z, 0.0, -tang.x)).normalized()
        if out_n.z > 0.2:
            out_n = -out_n
        add_face_outward(bm, [f_curve[i], f_curve[i + 1], b_curve[i + 1], b_curve[i]], out_n, mat_idx)


def add_side_scallop_tab(
    bm: bmesh.types.BMesh,
    y0: float,
    y1: float,
    x_outer: float,
    x_inner: float,
    z0: float,
    z1: float,
    drop: float,
    out_sign: float,
    mat_idx: int,
    segs: int = 4,
) -> None:
    """Solid closed scalloped valance tab along a side eave (X = ±1.80 m)."""
    f_top_0 = bm.verts.new((x_outer, y0, z0))
    f_top_1 = bm.verts.new((x_outer, y1, z1))
    b_top_0 = bm.verts.new((x_inner, y0, z0))
    b_top_1 = bm.verts.new((x_inner, y1, z1))

    o_curve: list[bmesh.types.BMVert] = []
    i_curve: list[bmesh.types.BMVert] = []
    shoulder = 0.045
    arc_drop = max(0.03, drop - shoulder)
    for k in range(segs + 1):
        u = k / segs
        ang = math.pi * u
        py = y0 + (y1 - y0) * u
        pz_top = z0 + (z1 - z0) * u
        pz = pz_top - shoulder - arc_drop * math.sin(ang)
        o_curve.append(bm.verts.new((x_outer, py, pz)))
        i_curve.append(bm.verts.new((x_inner, py, pz)))

    n_out = Vector((out_sign, 0.0, 0.0))
    add_face_outward(bm, [f_top_1, f_top_0] + o_curve, n_out, mat_idx)
    add_face_outward(bm, [b_top_0, b_top_1] + list(reversed(i_curve)), -n_out, mat_idx)
    add_face_outward(bm, [f_top_0, f_top_1, b_top_1, b_top_0], Vector((0.0, 0.0, 1.0)), mat_idx)
    add_face_outward(bm, [b_top_0, f_top_0, o_curve[0], i_curve[0]], Vector((0.0, -1.0, 0.0)), mat_idx)
    add_face_outward(bm, [f_top_1, b_top_1, i_curve[-1], o_curve[-1]], Vector((0.0, 1.0, 0.0)), mat_idx)
    for k in range(segs):
        add_face_outward(bm, [o_curve[k], o_curve[k + 1], i_curve[k + 1], i_curve[k]], Vector((0.0, 0.0, -1.0)), mat_idx)


def add_crate(
    bm: bmesh.types.BMesh,
    center: Vector,
    tilt_rad: float,
    yaw_rad: float,
    w: float = 0.62,
    d: float = 0.44,
    h: float = 0.17,
) -> Matrix:
    """Build a tilted slatted wooden market crate with chamfered corner posts."""
    xform = (
        Matrix.Translation(center)
        @ Euler((tilt_rad, 0.0, yaw_rad), "XYZ").to_matrix().to_4x4()
    )

    def local_box(loc: tuple[float, float, float], sz: tuple[float, float, float], m_idx: int) -> None:
        m = xform @ Matrix.Translation(Vector(loc)) @ Matrix.Diagonal((sz[0], sz[1], sz[2], 1.0))
        ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        faces = list({f for v in ret["verts"] for f in v.link_faces})
        _tag_faces(faces, m_idx, smooth=True)

    # Solid bottom floor plank
    local_box((0.0, 0.0, 0.015), (w - 0.02, d - 0.02, 0.03), MAT_CRATE)

    # 4 sturdy corner trim posts inside the crate
    pw = 0.038
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            local_box((sx * (w * 0.5 - pw * 0.55), sy * (d * 0.5 - pw * 0.55), h * 0.5 + 0.004), (pw, pw, h + 0.008), MAT_OAK_DARK)

    # Two horizontal slat courses around front, back, left, right
    slat_t = 0.022
    slat_h = 0.062
    for z_slat in (0.055, 0.132):
        local_box((0.0, -d * 0.5 + slat_t * 0.5, z_slat), (w, slat_t, slat_h), MAT_CRATE)
        local_box((0.0, d * 0.5 - slat_t * 0.5, z_slat), (w, slat_t, slat_h), MAT_CRATE)
        local_box((-w * 0.5 + slat_t * 0.5, 0.0, z_slat), (slat_t, d - 0.02, slat_h), MAT_CRATE)
        local_box((w * 0.5 - slat_t * 0.5, 0.0, z_slat), (slat_t, d - 0.02, slat_h), MAT_CRATE)

    return xform


def add_sculpted_blob(
    bm: bmesh.types.BMesh,
    xform: Matrix,
    radius: float,
    scale: tuple[float, float, float],
    mat_idx: int,
    subdivisions: int = 1,
    squash_top: float = 0.0,
) -> None:
    """Smooth-shaded sculpted organic piece (apple, loaf, cabbage head).
    At subdivisions=1 (20 tris), dihedral angle ~41.8 deg < 46 deg EDGE_SPLIT,
    so it shades velvety smooth at 1/4 the triangle budget!"""
    ret = bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=radius)
    verts = ret["verts"]
    for v in verts:
        co = v.co
        if squash_top != 0.0 and co.z > 0.0:
            r_xy = math.hypot(co.x, co.y) / max(radius, 1e-4)
            co.z *= 1.0 - squash_top * max(0.0, 1.0 - r_xy * 1.4)
        co.x *= scale[0]
        co.y *= scale[1]
        co.z *= scale[2]
        v.co = xform @ co
    faces = list({f for v in verts for f in v.link_faces})
    _tag_faces(faces, mat_idx, smooth=True)


def add_smooth_loaf(
    bm: bmesh.types.BMesh,
    xform: Matrix,
    radius: float,
    scale: tuple[float, float, float],
    mat_idx: int,
    segments: int = 8,
    rings: int = 5,
) -> None:
    """Low-poly smooth UV sphere (64 tris at 8x5) for plump bakery loaves."""
    ret = bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings, radius=radius)
    verts = ret["verts"]
    for v in verts:
        v.co.x *= scale[0]
        v.co.y *= scale[1]
        v.co.z *= scale[2]
        v.co = xform @ v.co
    faces = list({f for v in verts for f in v.link_faces})
    _tag_faces(faces, mat_idx, smooth=True)


def add_cylinder_part(
    bm: bmesh.types.BMesh,
    xform: Matrix,
    radius: float,
    depth: float,
    mat_idx: int,
    segments: int = 10,
) -> None:
    ret = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=radius,
        radius2=radius,
        depth=depth,
        matrix=xform,
    )
    faces = list({f for v in ret["verts"] for f in v.link_faces})
    _tag_faces(faces, mat_idx, smooth=True)


# ---------------------------------------------------------------------------
# Main stall builder
# ---------------------------------------------------------------------------


def build_market_stall(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()

    # Exact structural contract:
    # 3.60 m wide (X: -1.80..+1.80), 2.40 m deep (Y: -1.20..+1.20),
    # 2.95 m tall above Z = 0.0, buried footings to Z = -1.20 m.
    post_x = 1.50
    y_front_post = -0.82
    y_rear_post = 0.86
    post_w = 0.14
    z_front_plate = 2.22
    z_rear_plate = 2.74

    # -----------------------------------------------------------------------
    # 1. Chunky Oak Timber Frame & Buried Footings (Z = -1.20 m)
    # -----------------------------------------------------------------------
    post_specs = [
        (-post_x, y_front_post, z_front_plate),
        (post_x, y_front_post, z_front_plate),
        (-post_x, y_rear_post, z_rear_plate),
        (post_x, y_rear_post, z_rear_plate),
    ]
    for px, py, z_top in post_specs:
        h_post = z_top - FOOT_Z0
        add_box(bm, (px, py, 0.5 * (FOOT_Z0 + z_top)), (post_w, post_w, h_post), MAT_OAK)
        # Ground-collar plinth shoe from Z = -1.20..+0.14 m
        add_box(bm, (px, py, 0.5 * (FOOT_Z0 + 0.14)), (post_w + 0.05, post_w + 0.05, 0.14 - FOOT_Z0), MAT_OAK_DARK)

    # Top header beams (front & rear) + eave trim bar
    beam_h = 0.12
    add_box(bm, (0.0, y_front_post, z_front_plate - 0.02), (post_x * 2.0 + 0.34, 0.13, beam_h), MAT_OAK)
    add_box(bm, (0.0, y_rear_post, z_rear_plate - 0.02), (post_x * 2.0 + 0.34, 0.13, beam_h), MAT_OAK)

    # Sloped rafters (5 across X)
    y_eave_f = -1.20
    y_eave_r = 1.20
    z_eave_f = 2.28
    z_eave_r = 2.95

    def roof_z(y: float) -> float:
        t = (y - y_eave_f) / (y_eave_r - y_eave_f)
        return z_eave_f + (z_eave_r - z_eave_f) * t

    for rx in (-1.50, -0.75, 0.0, 0.75, 1.50):
        p0 = Vector((rx, y_eave_f + 0.06, roof_z(y_eave_f + 0.06) - 0.065))
        p1 = Vector((rx, y_eave_r - 0.06, roof_z(y_eave_r - 0.06) - 0.065))
        add_beam(bm, p0, p1, 0.09, 0.11, MAT_OAK)

    # Diagonal knee braces at top of all 4 posts
    brace_len = 0.44
    for sx in (-1.0, 1.0):
        add_beam(
            bm,
            Vector((sx * post_x, y_front_post, z_front_plate - brace_len)),
            Vector((sx * (post_x - brace_len), y_front_post, z_front_plate - 0.03)),
            0.09,
            0.09,
            MAT_OAK_DARK,
        )
        add_beam(
            bm,
            Vector((sx * post_x, y_rear_post, z_rear_plate - brace_len)),
            Vector((sx * (post_x - brace_len), y_rear_post, z_rear_plate - 0.03)),
            0.09,
            0.09,
            MAT_OAK_DARK,
        )
        add_beam(
            bm,
            Vector((sx * post_x, y_front_post, z_front_plate - 0.40)),
            Vector((sx * post_x, y_front_post + 0.40, roof_z(y_front_post + 0.40) - 0.08)),
            0.08,
            0.09,
            MAT_OAK_DARK,
        )
        add_beam(
            bm,
            Vector((sx * post_x, y_rear_post, z_rear_plate - 0.40)),
            Vector((sx * post_x, y_rear_post - 0.40, roof_z(y_rear_post - 0.40) - 0.08)),
            0.08,
            0.09,
            MAT_OAK_DARK,
        )

    # -----------------------------------------------------------------------
    # 2. Plank Front Counter, Chamfered Lip, Lower Shelf & Buried Base (Z = -1.20 m)
    # -----------------------------------------------------------------------
    counter_z = 0.88
    counter_w = 3.24
    counter_y0 = -0.98
    counter_y1 = -0.18
    counter_yc = 0.5 * (counter_y0 + counter_y1)
    counter_d = counter_y1 - counter_y0

    # Thick plank counter top slab (3 longitudinal plank boards)
    n_top_planks = 3
    plank_d = (counter_d - 0.02) / n_top_planks
    for i in range(n_top_planks):
        py = counter_y0 + 0.01 + (i + 0.5) * plank_d
        add_box(bm, (0.0, py, counter_z - 0.035), (counter_w, plank_d - 0.010, 0.07), MAT_PLANK)

    # Neat chamfered front & side counter lip rail keeping tilted crates seated
    add_box(bm, (0.0, counter_y0 + 0.028, counter_z + 0.016), (counter_w - 0.02, 0.048, 0.042), MAT_OAK_DARK, bevel=0.007)
    for sx in (-1.0, 1.0):
        add_box(bm, (sx * (counter_w * 0.5 - 0.025), counter_yc, counter_z + 0.014), (0.045, counter_d - 0.04, 0.038), MAT_OAK_DARK)

    # Solid counter front carcass / buried apron skirt (extends cleanly into both front posts — zero vertical shadow seam!)
    apron_top = counter_z - 0.07
    apron_h = apron_top - FOOT_Z0
    apron_zc = 0.5 * (FOOT_Z0 + apron_top)
    add_box(bm, (0.0, -0.855, apron_zc), (post_x * 2.0, 0.14, apron_h), MAT_OAK_DARK)

    # Vertical front counter planks tucked cleanly into the inner faces of both front posts
    n_vplanks = 12
    vp_span = post_x * 2.0 - post_w + 0.02  # 2.88 m -> overlaps posts by 1 cm on each side (zero dark slit!)
    vp_w = vp_span / n_vplanks
    for i in range(n_vplanks):
        vx = -vp_span * 0.5 + (i + 0.5) * vp_w
        mat_p = MAT_PLANK if (i % 2 == 0) else MAT_OAK
        add_box(bm, (vx, -0.905, 0.5 * (0.06 + apron_top)), (vp_w - 0.012, 0.042, apron_top - 0.06), mat_p)

    # Horizontal front counter base kick-rail & upper trim moulding (spanning flush between posts)
    add_box(bm, (0.0, -0.915, 0.08), (post_x * 2.0 - 0.04, 0.07, 0.10), MAT_OAK_DARK)
    add_box(bm, (0.0, -0.915, apron_top - 0.035), (post_x * 2.0 - 0.04, 0.07, 0.07), MAT_OAK_DARK)

    # Side counter end panels (left & right, extending down to Z = -1.20 m)
    for sx in (-1.0, 1.0):
        add_box(bm, (sx * post_x, counter_yc + 0.02, apron_zc), (0.11, counter_d - 0.14, apron_h), MAT_PLANK)
        add_box(bm, (sx * post_x, 0.02, 0.34), (0.09, y_rear_post - y_front_post, 0.08), MAT_OAK)
        add_box(bm, (sx * post_x, 0.32, 0.84), (0.09, y_rear_post - counter_y1 + 0.08, 0.08), MAT_OAK)

    # Lower storage shelf under the counter (Z = 0.34 m)
    add_box(bm, (0.0, counter_yc + 0.06, 0.34), (post_x * 2.0 - 0.12, counter_d - 0.18, 0.055), MAT_PLANK)

    # -----------------------------------------------------------------------
    # 3. Rear Slatted Backsplash & Rear Display Shelf (+Y)
    # -----------------------------------------------------------------------
    for slat_z in (0.26, 0.50, 0.74, 0.98, 1.22, 1.46, 1.70, 1.94):
        add_box(bm, (0.0, y_rear_post, slat_z), (post_x * 2.0 - 0.10, 0.045, 0.15), MAT_PLANK)

    for sx in (-0.52, 0.52):
        add_box(bm, (sx, y_rear_post + 0.035, 1.10), (0.08, 0.06, 1.84), MAT_OAK_DARK)

    # Rear interior display shelf at Z = 1.28 m
    add_box(bm, (0.0, y_rear_post - 0.20, 1.28), (post_x * 2.0 - 0.16, 0.34, 0.05), MAT_PLANK)
    for bx in (-1.10, 0.0, 1.10):
        add_beam(
            bm,
            Vector((bx, y_rear_post - 0.02, 1.02)),
            Vector((bx, y_rear_post - 0.32, 1.26)),
            0.055,
            0.06,
            MAT_OAK_DARK,
        )

    # -----------------------------------------------------------------------
    # 4. Sloped Overhanging Striped Canvas Awning Canopy + Scalloped Valance
    # -----------------------------------------------------------------------
    # Single continuous arched canopy slab (saves internal stripe seam geometry!)
    # UV mapped to market_stall_canvas.png (4 stripes per U=1.0 -> 0.40 m per stripe -> 9 exact stripes!)
    awning_w = 3.60
    thick = 0.048
    n_slope_segs = 5
    x0_can, x1_can = -awning_w * 0.5, awning_w * 0.5

    top_l: list[bmesh.types.BMVert] = []
    top_r: list[bmesh.types.BMVert] = []
    bot_l: list[bmesh.types.BMVert] = []
    bot_r: list[bmesh.types.BMVert] = []
    for s in range(n_slope_segs + 1):
        u = s / n_slope_segs
        py = y_eave_f + (y_eave_r - y_eave_f) * u
        bow = 0.03 * math.sin(math.pi * u)
        pz_top = roof_z(py) + bow
        pz_bot = pz_top - thick
        top_l.append(bm.verts.new((x0_can, py, pz_top)))
        top_r.append(bm.verts.new((x1_can, py, pz_top)))
        bot_l.append(bm.verts.new((x0_can, py, pz_bot)))
        bot_r.append(bm.verts.new((x1_can, py, pz_bot)))

    for s in range(n_slope_segs):
        add_face_outward(bm, [top_l[s], top_r[s], top_r[s + 1], top_l[s + 1]], Vector((0.0, -0.25, 1.0)), MAT_CANVAS)
        add_face_outward(bm, [bot_r[s], bot_l[s], bot_l[s + 1], bot_r[s + 1]], Vector((0.0, 0.25, -1.0)), MAT_CANVAS)
        add_face_outward(bm, [bot_l[s], top_l[s], top_l[s + 1], bot_l[s + 1]], Vector((-1.0, 0.0, 0.0)), MAT_CANVAS)
        add_face_outward(bm, [top_r[s], bot_r[s], bot_r[s + 1], top_r[s + 1]], Vector((1.0, 0.0, 0.0)), MAT_CANVAS)

    add_face_outward(bm, [bot_l[0], bot_r[0], top_r[0], top_l[0]], Vector((0.0, -1.0, 0.0)), MAT_CANVAS)
    add_face_outward(bm, [top_l[-1], top_r[-1], bot_r[-1], bot_l[-1]], Vector((0.0, 1.0, 0.0)), MAT_CANVAS)

    # 9 scalloped front valance tabs aligned cleanly with the 9 canvas stripes (0.40 m each)
    n_stripes = 9
    stripe_w = awning_w / n_stripes
    for i in range(n_stripes):
        xa = x0_can + i * stripe_w
        xb = xa + stripe_w
        add_scallop_tab(
            bm,
            x0=xa,
            x1=xb,
            y_front=y_eave_f,
            y_back=y_eave_f + 0.035,
            z_top=z_eave_f - 0.02,
            drop=0.28,
            mat_idx=MAT_CANVAS,
            segs=5,
        )

    # 6 scalloped side valance tabs along left (X = -1.80) and right (X = +1.80) eaves
    n_side_tabs = 6
    side_step = (y_eave_r - y_eave_f) / n_side_tabs
    for sx in (-1.0, 1.0):
        x_out = sx * (awning_w * 0.5)
        x_in = x_out - sx * 0.035
        for k in range(n_side_tabs):
            ya = y_eave_f + k * side_step
            yb = ya + side_step
            add_side_scallop_tab(
                bm,
                y0=ya,
                y1=yb,
                x_outer=x_out,
                x_inner=x_in,
                z0=roof_z(ya) - 0.02,
                z1=roof_z(yb) - 0.02,
                drop=0.20,
                out_sign=sx,
                mat_idx=MAT_CANVAS,
                segs=3,
            )

    # -----------------------------------------------------------------------
    # 5. Four Tilted Wooden Market Crates + Smooth Low-Poly Produce & Bakery Goods
    # -----------------------------------------------------------------------
    crate_tilt = math.radians(22.0)
    crate_y = -0.58
    crate_z = counter_z + 0.095

    # Crate 1 (far left): Chunky sculpted smooth matte apples (#C84B3C)
    m_c1 = add_crate(bm, Vector((-1.10, crate_y, crate_z)), crate_tilt, math.radians(3.0))
    apple_pts = [
        (-0.20, -0.11, 0.08, 0.070),
        (-0.07, -0.11, 0.08, 0.068),
        (0.06, -0.11, 0.08, 0.070),
        (0.19, -0.10, 0.08, 0.066),
        (-0.18, 0.03, 0.088, 0.068),
        (-0.05, 0.03, 0.088, 0.072),
        (0.08, 0.03, 0.088, 0.068),
        (0.20, 0.03, 0.088, 0.066),
        (-0.14, 0.13, 0.092, 0.068),
        (0.0, 0.13, 0.092, 0.070),
        (0.14, 0.13, 0.092, 0.068),
        # Upper mound layer
        (-0.11, -0.04, 0.168, 0.070),
        (0.02, -0.03, 0.178, 0.072),
        (0.14, -0.04, 0.168, 0.068),
        (-0.05, 0.08, 0.175, 0.070),
        (0.09, 0.07, 0.170, 0.068),
    ]
    for idx, (ax, ay, az, ar) in enumerate(apple_pts):
        rot_a = Euler((0.15 * math.sin(idx), 0.18 * math.cos(idx), idx * 0.9), "XYZ").to_matrix().to_4x4()
        xf = m_c1 @ Matrix.Translation(Vector((ax, ay, az))) @ rot_a
        add_sculpted_blob(bm, xf, ar, (1.06, 1.02, 0.92), MAT_APPLE, subdivisions=1, squash_top=0.20)
        if idx >= 11:
            leaf_xf = xf @ Matrix.Translation(Vector((0.02, 0.0, ar * 0.85))) @ Euler((0.2, 0.5, idx), "XYZ").to_matrix().to_4x4()
            add_sculpted_blob(bm, leaf_xf, 0.026, (1.4, 0.7, 0.25), MAT_GREEN_BRIGHT, subdivisions=1)

    # Crate 2 (mid-left): Golden loaves & artisan cheese wheels (#E6B85C / #C98642)
    m_c2 = add_crate(bm, Vector((-0.38, crate_y, crate_z)), crate_tilt, math.radians(-2.0))
    for lx, ly, lz, sc in [
        (-0.15, -0.04, 0.11, (1.25, 1.05, 0.72)),
        (0.08, -0.07, 0.10, (1.15, 0.95, 0.68)),
    ]:
        xf = m_c2 @ Matrix.Translation(Vector((lx, ly, lz))) @ Euler((0.0, 0.0, 0.35), "XYZ").to_matrix().to_4x4()
        add_sculpted_blob(bm, xf, 0.115, sc, MAT_GOLD, subdivisions=1)
        add_sculpted_blob(bm, xf @ Matrix.Translation(Vector((0.0, 0.0, 0.030))), 0.092, (sc[0] * 0.85, sc[1] * 0.85, sc[2] * 0.52), MAT_CRUST, subdivisions=1)
    # Chunky baguette loaf nestled diagonally
    bag_xf = m_c2 @ Matrix.Translation(Vector((0.04, 0.10, 0.13))) @ Euler((0.05, -0.08, 0.22), "XYZ").to_matrix().to_4x4()
    add_sculpted_blob(bm, bag_xf, 0.085, (2.6, 0.82, 0.65), MAT_GOLD, subdivisions=1)
    # Alpine cheese wheel tucked in right rear
    cw_xf = m_c2 @ Matrix.Translation(Vector((0.18, 0.06, 0.14))) @ Euler((0.12, -0.25, 0.0), "XYZ").to_matrix().to_4x4()
    add_cylinder_part(bm, cw_xf, 0.11, 0.09, MAT_GOLD, segments=10)
    add_cylinder_part(bm, cw_xf, 0.114, 0.07, MAT_CRUST, segments=10)

    # Crate 3 (mid-right): Leafy greens & cabbages (#4B8242 / #689F54)
    m_c3 = add_crate(bm, Vector((0.34, crate_y, crate_z)), crate_tilt, math.radians(2.5))
    green_heads = [
        (-0.18, -0.08, 0.11, 0.102),
        (0.0, -0.09, 0.115, 0.106),
        (0.18, -0.07, 0.11, 0.098),
        (-0.14, 0.08, 0.125, 0.104),
        (0.05, 0.09, 0.130, 0.108),
        (0.19, 0.08, 0.120, 0.098),
        (-0.06, 0.0, 0.185, 0.102),
        (0.11, 0.01, 0.180, 0.098),
    ]
    for idx, (gx, gy, gz, gr) in enumerate(green_heads):
        xf = m_c3 @ Matrix.Translation(Vector((gx, gy, gz))) @ Euler((0.2 * math.sin(idx), 0.2 * math.cos(idx), idx), "XYZ").to_matrix().to_4x4()
        add_sculpted_blob(bm, xf, gr, (1.08, 1.02, 0.88), MAT_GREEN, subdivisions=1)
        ang = idx * 1.7 + 0.4
        lxf = xf @ Matrix.Translation(Vector((math.cos(ang) * gr * 0.32, math.sin(ang) * gr * 0.32, gr * 0.46))) @ Euler((0.25, 0.2, ang), "XYZ").to_matrix().to_4x4()
        add_sculpted_blob(bm, lxf, gr * 0.58, (1.1, 0.85, 0.55), MAT_GREEN_BRIGHT, subdivisions=1)

    # Crate 4 (far right): Stacked golden alpine cheeses & orchard apples
    m_c4 = add_crate(bm, Vector((1.00, crate_y, crate_z)), crate_tilt, math.radians(-3.5))
    c4_w1 = m_c4 @ Matrix.Translation(Vector((-0.11, 0.0, 0.09)))
    add_cylinder_part(bm, c4_w1, 0.145, 0.10, MAT_GOLD, segments=10)
    add_cylinder_part(bm, c4_w1, 0.150, 0.075, MAT_CRUST, segments=10)
    c4_w2 = m_c4 @ Matrix.Translation(Vector((-0.09, 0.02, 0.185))) @ Euler((0.08, -0.06, 0.3), "XYZ").to_matrix().to_4x4()
    add_cylinder_part(bm, c4_w2, 0.125, 0.085, MAT_GOLD, segments=10)
    add_cylinder_part(bm, c4_w2, 0.130, 0.065, MAT_CRUST, segments=10)
    for ax, ay, az in [
        (0.14, -0.09, 0.09),
        (0.21, 0.02, 0.09),
        (0.12, 0.09, 0.095),
        (0.15, -0.01, 0.165),
    ]:
        xf = m_c4 @ Matrix.Translation(Vector((ax, ay, az)))
        add_sculpted_blob(bm, xf, 0.072, (1.04, 1.02, 0.92), MAT_APPLE, subdivisions=1, squash_top=0.20)

    # Extra rustic loaves & cheese wheel on the rear display shelf (Z = 1.305 m)
    for lx in (-0.85, -0.45, 0.55):
        xf = Matrix.Translation(Vector((lx, y_rear_post - 0.20, 1.38))) @ Euler((0.0, 0.0, 0.15), "XYZ").to_matrix().to_4x4()
        add_sculpted_blob(bm, xf, 0.115, (1.35, 0.95, 0.72), MAT_GOLD, subdivisions=1)
    add_cylinder_part(bm, Matrix.Translation(Vector((0.05, y_rear_post - 0.20, 1.37))), 0.15, 0.12, MAT_GOLD, segments=10)
    add_cylinder_part(bm, Matrix.Translation(Vector((0.05, y_rear_post - 0.20, 1.37))), 0.154, 0.09, MAT_CRUST, segments=10)

    # -----------------------------------------------------------------------
    # 6. Small Wooden Chalkboard / Price Sign + Counter Mini-Easel
    # -----------------------------------------------------------------------
    sign_x = -1.16
    sign_y = y_front_post - 0.10
    sign_z = 1.72
    sign_w = 0.56
    sign_h = 0.36
    add_box(bm, (sign_x, sign_y, sign_z), (sign_w, 0.045, sign_h), MAT_OAK_DARK, bevel=0.006)
    add_box(bm, (sign_x, sign_y, sign_z), (sign_w - 0.07, 0.056, sign_h - 0.07), MAT_SLATE)
    add_box(bm, (sign_x, sign_y - 0.030, sign_z + 0.075), (0.34, 0.008, 0.032), MAT_CHALK)
    add_box(bm, (sign_x - 0.04, sign_y - 0.030, sign_z - 0.005), (0.26, 0.008, 0.022), MAT_CHALK)
    add_box(bm, (sign_x + 0.03, sign_y - 0.030, sign_z - 0.075), (0.22, 0.008, 0.022), MAT_CHALK)
    for hx in (sign_x - 0.18, sign_x + 0.18):
        add_box(bm, (hx, sign_y + 0.02, 0.5 * (sign_z + sign_h * 0.5 + z_front_plate - 0.04)), (0.03, 0.03, (z_front_plate - 0.04) - (sign_z + sign_h * 0.5)), MAT_OAK_DARK)

    # Small standing price chalkboard easel on front-right counter edge
    easel_x = 1.38
    easel_y = -0.90
    easel_z = counter_z + 0.14
    easel_rot = (math.radians(14.0), 0.0, math.radians(22.0))
    add_box(bm, (easel_x, easel_y, easel_z), (0.26, 0.028, 0.28), MAT_OAK_DARK, rot_euler=easel_rot)
    add_box(bm, (easel_x, easel_y, easel_z), (0.21, 0.036, 0.22), MAT_SLATE, rot_euler=easel_rot)
    m_easel = Matrix.Translation(Vector((easel_x, easel_y, easel_z))) @ Euler(easel_rot, "XYZ").to_matrix().to_4x4()
    for cz, cw in ((0.045, 0.14), (-0.015, 0.11), (-0.065, 0.09)):
        me = m_easel @ Matrix.Translation(Vector((0.0, -0.020, cz))) @ Matrix.Diagonal((cw, 0.006, 0.018, 1.0))
        ret = bmesh.ops.create_cube(bm, size=1.0, matrix=me)
        _tag_faces(list({f for v in ret["verts"] for f in v.link_faces}), MAT_CHALK, smooth=True)

    # -----------------------------------------------------------------------
    # 7. Purpose-Aligned UVs + Smooth Continuous Linear-Safe AO (COLOR_0)
    # -----------------------------------------------------------------------
    bm.normal_update()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        is_canvas = (f.material_index == MAT_CANVAS)
        for loop in f.loops:
            co = loop.vert.co
            if is_canvas:
                # Canvas stripe texture has 4 stripes per U = 1.0 (each 0.40 m -> 1.60 m per tile)
                # Side valance tabs sit near X = ±1.80 m with |n.x| > 0.65: stripe along Y!
                if ax > 0.65 and abs(co.x) > 1.74:
                    u = (co.y - y_eave_f) / 1.60
                    v = (co.z - 2.0) * 0.75
                else:
                    # Main canopy & front scalloped valance: 9 exact stripes across X = -1.80..+1.80
                    u = (co.x - x0_can) / 1.60
                    v = (co.y - y_eave_f) * 0.42 + (2.30 - co.z) * 0.45
            else:
                # World-aligned wood & produce UVs (grain runs cleanly along plank/post length)
                if az >= ax and az >= ay:
                    u, v = co.y * 0.85, co.x * 0.85
                elif ax >= ay:
                    u, v = co.y * 0.85, co.z * 0.85
                else:
                    u, v = co.x * 0.85, co.z * 0.85
            loop[uv_layer].uv = (u, v)

            # Smooth continuous AO (sRGB >= 0.64 -> linear >= 0.36 >= 0.27)
            ao = 0.92
            cool = 0.0
            warm = 0.0

            # Ground-contact darkening near & below Z = 0.0
            if co.z < 0.28:
                t_g = clamp01((co.z - FOOT_Z0) / (0.28 - FOOT_Z0))
                ao *= 0.74 + 0.26 * t_g
                cool = max(cool, 0.45 * (1.0 - t_g))

            # Sunlit canopy crest highlight
            if is_canvas and n.z > 0.35:
                t_crest = clamp01((co.z - 2.25) / 0.70)
                ao = min(1.0, 0.93 + 0.07 * t_crest)
                warm = max(warm, 0.45 * t_crest)

            # Deep shade directly under the overhanging awning canopy & counter underside
            if 1.80 < co.z < 2.65 and abs(co.x) < 1.68 and -1.10 < co.y < 1.10 and n.z < 0.25:
                ao *= 0.85
                cool = max(cool, 0.50)

            # Counter lower-shelf shadow pocket (underneath counter top Z = 0.20..0.82)
            if 0.15 < co.z < 0.84 and abs(co.x) < 1.52 and -0.84 < co.y < -0.15:
                ao *= 0.86
                cool = max(cool, 0.45)

            # General upward sunlit lift vs downward cool shade
            if n.z < -0.25:
                ao *= 0.86
                cool = max(cool, 0.55)
            elif n.z > 0.35:
                warm = max(warm, 0.35)

            loop[col_layer] = ao_col(ao, cool=cool, warm=warm)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for m in mats:
        obj.data.materials.append(m)

    # Selective sharp crease EDGE_SPLIT at 46 deg: apples/loaves/cheese stay velvety smooth, timber stays crisp
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)

    return obj


# ---------------------------------------------------------------------------
# glTF Export & Verification
# ---------------------------------------------------------------------------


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
        export_yup=True,
        export_apply=True,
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
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Rewrite image URIs to ../textures/market_stall_*.png & clean stray copies
    tex_map = {
        "wood": "market_stall_wood.png",
        "canvas": "market_stall_canvas.png",
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = "market_stall_wood.png"
        for k, fname in tex_map.items():
            if k in raw:
                chosen = fname
                break
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: (tkey, thex) for name, tkey, thex in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            tkey, thex = def_by_name[mname]
            if thex is not None:
                pbr["baseColorFactor"] = list(hex_lin_rgba(thex))
            else:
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

    uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(set(uris)) == 2, f"expected 2 external textures, got {uris}"
    for u in uris:
        assert u.startswith("../textures/market_stall_"), f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            idx = _read_accessor(doc, blob, prim["indices"])
            total_tris += len(idx) // 3
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(set(uris)),
    }


# ---------------------------------------------------------------------------
# 3-Panel Final Preview Sheet (Front 3/4 + Rear/Side 3/4 + 10 deg slope test)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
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


def render_final_preview(obj: bpy.types.Object) -> str:
    """3-panel Cycles preview:
    1) Left:   Front 3/4 Hero (striped canvas awning, tilted crates, oak counter, chalkboards)
    2) Centre: Rear/Side 3/4 (slatted backsplash, display shelf, rafters, buried footings)
    3) Right:  10-degree Town Square Slope-Grounding Test (counter & crates clear, -1.20 m legs anchored)
    """
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    placements = [
        (obj, -5.0, -30.0, "hero_front34"),
        (obj, 0.0, 138.0, "rear_side34"),
        (obj, 5.1, -24.0, "slope_grounding"),
    ]
    created = []
    for src, x_pos, yaw_deg, name in placements:
        dup = src.copy()
        dup.name = name
        dup.location = (x_pos, 0.0, 0.0)
        dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        created.append(dup)

    # Translucent Z = 0 plaza datum plane under panels 1 & 2
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-2.5, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (10.4, 5.6, 1.0)
    gplane.data.materials.append(_make_simple_mat("PlazaDatum", (0.48, 0.36, 0.30, 1.0), alpha=0.45))
    created.append(gplane)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-2.5, -2.78, 0.0))
    dline = bpy.context.active_object
    dline.scale = (10.4, 0.035, 0.035)
    dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
    created.append(dline)

    # 10-degree town square slope block under panel 3 (surface passes through Z = 0 at stall center;
    # counter & crates stay well above ground while all -1.20 m legs stay 100% anchored)
    slope_rad = math.radians(10.0)
    slope_h = 2.0
    slope_zc = -(0.5 * slope_h) / math.cos(slope_rad)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(5.10, 0.0, slope_zc))
    slope = bpy.context.active_object
    slope.scale = (4.8, 4.6, slope_h)
    slope.rotation_euler = (0.0, -slope_rad, 0.0)
    slope.data.materials.append(_make_simple_mat("SlopeTest10", (0.34, 0.45, 0.28, 1.0), alpha=1.0))
    created.append(slope)

    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in created[:3]:
        for vert in dup.data.vertices:
            w = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
            mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = 2160
    scene.render.resolution_y = 820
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
    sun.data.energy = 2.65
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48), 0.0, math.radians(-28))

    bpy.ops.object.light_add(type="AREA", location=(8.0, -18.0, 8.0))
    fill = bpy.context.active_object
    fill.data.energy = 680.0
    fill.data.size = 16.0
    fill.data.color = (0.84, 0.92, 1.0)
    fill.rotation_euler = (math.radians(70), 0.0, math.radians(24))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.12
    height = span.z * 1.32
    vis_h = width * scene.render.resolution_y / scene.render.resolution_x
    if vis_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 120.0
    _aim_camera(cam, centre + Vector((0.0, -(span.y * 0.5 + 22.0), span.z * 0.64)), centre + Vector((0.0, 0.0, 0.05)))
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

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_market_stall(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_market_stall Pass 2 Final Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Preview:    {preview_path}")
    print(f"Textures:   {', '.join(stats['textures'])}")
    print(f"Facing:     Blender -Y -> glTF +Z (open customer counter)")
    print(f"AABB min:   X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:   X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:       W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried:     glTF Y = {mn[1]:.3f} m (target -1.200 m)")
    print(f"Triangles:  {stats['tris']} (target ~2,200-3,600)")
    print(f"Materials:  {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 linear: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
