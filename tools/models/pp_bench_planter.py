# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Final Polish for `pp_bench_planter`.

Compact Timber-and-Iron Town Bench paired with a Carved Granite Flower Planter,
sized to sit snugly beside cobbled town storefronts and Market Square.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Facing direction: Bench seat faces Blender `-Y` (glTF `+Z`).
- Footprint & height: 3.20 m wide (X: -1.60..+1.60 m) x 1.10 m deep
  (Y: -0.55..+0.55 m), ~1.05 m tall above Z = 0.0.
- Buried footing: Solid granite curb pad & stepped planter plinth extending
  cleanly down to Z = -0.60 m with closed bottom caps
  (`origin_at_base: false`, `lift_m: 0.0`).
- Seamless 512x512 procedural textures (`bench_planter_wood.png`,
  `bench_planter_stone.png`, `bench_planter_iron.png`, sRGB luminance 0.18..0.88).
- Opaque matte PBR (`roughness = 0.96`, `metallic = 0.0`, `specularFactor = 0.0`,
  `OPAQUE`, `doubleSided = false`), default smooth shading with 45 deg
  `EDGE_SPLIT`, smooth continuous linear `COLOR_0 >= 0.27`, zero `COLOR_1`,
  zero node transforms.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bench_planter.py"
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

ASSET_ID = "pp_bench_planter"
BURIED_Z0 = -0.60
TEX_SIZE = 512

TEX_WOOD = "bench_planter_wood.png"
TEX_STONE = "bench_planter_stone.png"
TEX_IRON = "bench_planter_iron.png"


# ---------------------------------------------------------------------------
# Colour & vectorized seamless noise helpers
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
    """Smooth sRGB AO vertex colour kept >= 0.62 sRGB (linear >= 0.34 >= 0.27)."""
    v = max(0.62, min(1.0, v))
    return (
        clamp01(v - cool * 0.030 + warm * 0.025),
        clamp01(v - cool * 0.010 + warm * 0.010),
        clamp01(v + cool * 0.025 - warm * 0.020),
        1.0,
    )


def _periodic_vnoise_grid(u: np.ndarray, v: np.ndarray, px: int, py: int, seed: int) -> np.ndarray:
    """Fast vectorized seamless periodic 2D value noise on [0, 1)^2."""
    rng = np.random.default_rng(seed)
    grid = rng.random((py, px), dtype=np.float32)

    x = (u * px) % px
    y = (v * py) % py
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = (x0 + 1) % px
    y1 = (y0 + 1) % py
    fx = x - x0
    fy = y - y0
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)

    a = grid[y0, x0]
    b = grid[y0, x1]
    c = grid[y1, x0]
    d = grid[y1, x1]
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _periodic_fbm(u: np.ndarray, v: np.ndarray, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
    out = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        out += amp * _periodic_vnoise_grid(u, v, fx * (1 << o), fy * (1 << o), seed + o * 97)
        norm += amp
        amp *= 0.5
    return out / norm


def _save_seamless_png(filename: str, rgb: np.ndarray) -> str:
    """Clamp, verify sRGB luminance in [0.18, 0.88], and write 512x512 PNG."""
    os.makedirs(TEX_DIR, exist_ok=True)
    rgb = np.clip(rgb.astype(np.float32), 0.0, 1.0)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    l_min = float(lum.min())
    l_max = float(lum.max())
    l_avg = float(lum.mean())
    assert 0.18 <= l_min and l_max <= 0.88, (
        f"{filename}: sRGB luma [{l_min:.4f}, {l_max:.4f}] outside [0.18, 0.88]"
    )

    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb

    img = bpy.data.images.new(filename, width=w, height=h, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={l_min:.3f} avg={l_avg:.3f} max={l_max:.3f})")
    return path


def generate_textures() -> dict[str, str]:
    """Generate 3 seamless 512x512 matte travel-poster procedural textures."""
    ys = (np.arange(TEX_SIZE, dtype=np.float32) + 0.5) / TEX_SIZE
    xs = (np.arange(TEX_SIZE, dtype=np.float32) + 0.5) / TEX_SIZE
    u, v = np.meshgrid(xs, ys)

    # ------------------------------------------------------------------
    # 1. bench_planter_wood.png — Warm alpine oak slat grain (horizontal U)
    # ------------------------------------------------------------------
    warp = _periodic_fbm(u, v, 3, 6, 3, seed=101)
    # Lengthwise grain fibres (high frequency in V, stretched smoothly along U)
    fibres = _periodic_fbm(u, v + 0.06 * (warp - 0.5), 4, 24, 3, seed=202)
    rings = 0.5 + 0.5 * np.sin((v * 10.0 + warp * 1.8) * math.tau)
    # 4 subtle plank-band value steps along V so broad timber faces read hand-milled
    plank_idx = np.floor(v * 4.0).astype(np.int32)
    plank_tint = np.array([0.96, 1.03, 0.98, 1.02], dtype=np.float32)[plank_idx]
    plank_seam = np.abs((v * 4.0) % 1.0 - 0.5) * 2.0
    seam_shade = np.where(plank_seam > 0.965, 0.87, 1.0).astype(np.float32)

    # Subtle soft cathedral knot accents (periodic in U, V)
    knot = np.zeros_like(u, dtype=np.float32)
    for ku, kv, kr in ((0.24, 0.14, 0.045), (0.72, 0.62, 0.040)):
        du = np.minimum(np.abs(u - ku), 1.0 - np.abs(u - ku)) * 0.45
        dv = np.minimum(np.abs(v - kv), 1.0 - np.abs(v - kv))
        dist = np.sqrt(du * du + dv * dv)
        knot = np.maximum(knot, np.clip(1.0 - dist / kr, 0.0, 1.0))

    base_oak = np.array(hex_srgb(0x8E5F3A), dtype=np.float32)
    warm_oak = np.array(hex_srgb(0xA8764A), dtype=np.float32)
    deep_oak = np.array(hex_srgb(0x6D4528), dtype=np.float32)

    t_grain = np.clip(0.55 * fibres + 0.45 * rings, 0.0, 1.0)
    wood_rgb = (
        base_oak[None, None, :] * (1.0 - 0.35 * t_grain[:, :, None])
        + warm_oak[None, None, :] * (0.35 * t_grain[:, :, None])
    )
    wood_rgb = wood_rgb * (1.0 - 0.30 * knot[:, :, None]) + deep_oak[None, None, :] * (0.30 * knot[:, :, None])
    wood_rgb *= (plank_tint * seam_shade)[:, :, None]
    wood_path = _save_seamless_png(TEX_WOOD, wood_rgb)

    # ------------------------------------------------------------------
    # 2. bench_planter_stone.png — Dressed granite ashlar masonry
    # ------------------------------------------------------------------
    rows, cols = 4, 4
    v_row = v * rows
    row_i = np.floor(v_row).astype(np.int32) % rows
    row_f = v_row - np.floor(v_row)
    # Half-brick running-bond stagger on odd rows
    u_col = (u * cols + 0.5 * (row_i % 2)) % cols
    col_i = np.floor(u_col).astype(np.int32) % cols
    col_f = u_col - np.floor(u_col)

    # Clean graphic mortar joints (subtle bevel + recessed mortar seam)
    joint_v = np.minimum(row_f, 1.0 - row_f)
    joint_u = np.minimum(col_f, 1.0 - col_f)
    edge_dist = np.minimum(joint_u * 1.1, joint_v)
    mortar_mask = np.clip((0.048 - edge_dist) / 0.022, 0.0, 1.0)
    bevel_hi = np.clip((row_f - 0.84) / 0.12, 0.0, 1.0) * (1.0 - mortar_mask)
    bevel_lo = np.clip((0.14 - row_f) / 0.12, 0.0, 1.0) * (1.0 - mortar_mask)

    # Per-block warm/cool mineral variation + broad dressed chisel tooth
    rng_b = np.random.default_rng(303)
    block_val = rng_b.uniform(0.92, 1.07, size=(rows, cols)).astype(np.float32)[row_i, col_i]
    block_warm = rng_b.uniform(-0.020, 0.022, size=(rows, cols)).astype(np.float32)[row_i, col_i]
    broad = _periodic_fbm(u, v, 6, 6, 3, seed=404)
    speck = _periodic_vnoise_grid(u, v, 32, 32, seed=505)

    granite_mid = np.array(hex_srgb(0x858F9A), dtype=np.float32)
    granite_mortar = np.array(hex_srgb(0x5E6772), dtype=np.float32)

    tone = block_val * (0.91 + 0.14 * broad + 0.05 * (speck - 0.5))
    tone = tone + 0.055 * bevel_hi - 0.055 * bevel_lo
    stone_rgb = granite_mid[None, None, :] * tone[:, :, None]
    stone_rgb[:, :, 0] += block_warm
    stone_rgb[:, :, 2] -= block_warm * 0.8
    stone_rgb = (
        stone_rgb * (1.0 - mortar_mask[:, :, None])
        + granite_mortar[None, None, :] * mortar_mask[:, :, None]
    )
    stone_path = _save_seamless_png(TEX_STONE, stone_rgb)

    # ------------------------------------------------------------------
    # 3. bench_planter_iron.png — Matte forged dark slate-iron (luma >= 0.18)
    # ------------------------------------------------------------------
    peen = _periodic_fbm(u, v, 8, 8, 3, seed=606)
    brush = _periodic_fbm(u, v, 4, 16, 2, seed=707)
    iron_base = np.array(hex_srgb(0x2B3B50), dtype=np.float32)
    iron_hi = np.array(hex_srgb(0x3D526D), dtype=np.float32)
    t_iron = np.clip(0.60 * peen + 0.40 * brush, 0.0, 1.0)
    iron_rgb = (
        iron_base[None, None, :] * (1.0 - 0.55 * t_iron[:, :, None])
        + iron_hi[None, None, :] * (0.55 * t_iron[:, :, None])
    )
    iron_path = _save_seamless_png(TEX_IRON, iron_rgb)

    return {
        "wood": wood_path,
        "stone": stone_path,
        "iron": iron_path,
    }


# ---------------------------------------------------------------------------
# Pass 2 Opaque Matte PBR Materials (3 textured + 5 solid organic)
# ---------------------------------------------------------------------------

# (name, tex_key_or_None, solid_hex_or_None)
MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("GraniteStone", "stone", None),       # 0: Dressed granite curb pad & carved planter
    ("ForgedIron", "iron", None),          # 1: Forged slate-iron bench frames, armrests, bolts
    ("OakWood", "wood", None),             # 2: Warm oak seat & backrest slats
    ("PlanterSoil", None, 0x594738),       # 3: Dark warm soil bed inside planter
    ("FoliageAlpine", None, 0x3E786B),     # 4: Sculpted alpine green foliage puffs
    ("FoliageBright", None, 0x589674),     # 5: Sunlit upper sage foliage puffs
    ("BloomEmber", None, 0xE87A45),        # 6: Cheerful travel-poster ember blooms
    ("BloomGold", None, 0xFFD166),         # 7: Cheerful travel-poster gold blooms
]

MAT_STONE = 0
MAT_IRON = 1
MAT_WOOD = 2
MAT_SOIL = 3
MAT_FOLIAGE = 4
MAT_FOLIAGE_BRIGHT = 5
MAT_BLOOM_EMBER = 6
MAT_BLOOM_GOLD = 7


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    for name, tex_key, hx in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()

        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
        vcol = nodes.new(type="ShaderNodeVertexColor")
        vcol.layer_name = "Col"
        mix = nodes.new(type="ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        if tex_key is not None:
            tex = nodes.new(type="ShaderNodeTexImage")
            img = bpy.data.images.load(tex_paths[tex_key], check_existing=True)
            img.colorspace_settings.name = "sRGB"
            tex.image = img
            links.new(tex.outputs["Color"], mix.inputs["A"])
        else:
            assert hx is not None
            mix.inputs["A"].default_value = hex_lin_rgba(hx)

        links.new(vcol.outputs["Color"], mix.inputs["B"])
        links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# BMesh geometry helpers (clean outward winding, low-overhead polish)
# ---------------------------------------------------------------------------


def _tag_faces(faces: list[bmesh.types.BMFace], mat_idx: int, smooth: bool = True) -> None:
    for f in faces:
        if f.is_valid:
            f.material_index = mat_idx
            f.smooth = smooth


def add_face_outward(
    bm: bmesh.types.BMesh,
    verts: list[bmesh.types.BMVert],
    expected_normal: Vector,
    mat_idx: int,
    smooth: bool = True,
) -> bmesh.types.BMFace | None:
    if len(verts) < 3:
        return None
    try:
        f = bm.faces.new(verts)
    except ValueError:
        return None
    f.normal_update()
    if expected_normal.length > 1e-6 and f.normal.dot(expected_normal) < 0.0:
        f.normal_flip()
        f.normal_update()
    f.material_index = mat_idx
    f.smooth = smooth
    return f


def add_box(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    mat_idx: int,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel: float = 0.0,
    smooth: bool = True,
) -> list[bmesh.types.BMFace]:
    """Create a closed outward-wound box with optional 1-segment chamfer bevel."""
    sx, sy, sz = size
    xform = (
        Matrix.Translation(Vector(center))
        @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
        @ Matrix.Diagonal((sx, sy, sz, 1.0))
    )
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=xform)
    verts = ret["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    _tag_faces(faces, mat_idx, smooth=smooth)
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
        new_faces = [f for f in (set(faces) | set(bev.get("faces", []))) if f.is_valid]
        _tag_faces(new_faces, mat_idx, smooth=smooth)
        return new_faces
    return faces


def add_swept_strap_yz(
    bm: bmesh.types.BMesh,
    x_center: float,
    pts_yz: list[tuple[float, float]],
    width_x: float,
    thickness_yz: float,
    mat_idx: int,
    cap_ends: bool = True,
) -> list[bmesh.types.BMFace]:
    """Sweep a solid rectangular forged-iron strap along a YZ-plane curve at X = x_center."""
    created: list[bmesh.types.BMFace] = []
    if len(pts_yz) < 2:
        return created
    half_w = width_x * 0.5
    half_t = thickness_yz * 0.5
    rings: list[list[bmesh.types.BMVert]] = []
    tangents: list[Vector] = []

    pts3 = [Vector((x_center, y, z)) for (y, z) in pts_yz]
    for k, p in enumerate(pts3):
        if k == 0:
            t = (pts3[1] - pts3[0]).normalized()
        elif k == len(pts3) - 1:
            t = (pts3[-1] - pts3[-2]).normalized()
        else:
            t = (pts3[k + 1] - pts3[k - 1]).normalized()
        tangents.append(t)
        n_yz = Vector((0.0, -t.z, t.y))
        if n_yz.length < 1e-6:
            n_yz = Vector((0.0, 0.0, 1.0))
        else:
            n_yz.normalize()
        x_vec = Vector((1.0, 0.0, 0.0))

        v0 = bm.verts.new(p - x_vec * half_w - n_yz * half_t)
        v1 = bm.verts.new(p + x_vec * half_w - n_yz * half_t)
        v2 = bm.verts.new(p + x_vec * half_w + n_yz * half_t)
        v3 = bm.verts.new(p - x_vec * half_w + n_yz * half_t)
        rings.append([v0, v1, v2, v3])

    for k in range(len(rings) - 1):
        r0 = rings[k]
        r1 = rings[k + 1]
        c_mid = (pts3[k] + pts3[k + 1]) * 0.5
        for i in range(4):
            j = (i + 1) % 4
            f_mid = (r0[i].co + r0[j].co + r1[j].co + r1[i].co) * 0.25
            out_n = (f_mid - c_mid).normalized()
            f = add_face_outward(bm, [r0[i], r0[j], r1[j], r1[i]], out_n, mat_idx, smooth=True)
            if f:
                created.append(f)

    if cap_ends:
        f0 = add_face_outward(bm, list(reversed(rings[0])), -tangents[0], mat_idx, smooth=True)
        f1 = add_face_outward(bm, rings[-1], tangents[-1], mat_idx, smooth=True)
        if f0:
            created.append(f0)
        if f1:
            created.append(f1)
    return created


def add_sculpted_puff(
    bm: bmesh.types.BMesh,
    center: Vector,
    radius: float,
    scale: tuple[float, float, float],
    rot_euler: tuple[float, float, float],
    mat_idx: int,
    seed: float = 0.0,
    subdivisions: int = 2,
) -> None:
    """Create a smooth sculpted organic foliage cushion puff (zero alpha cards)."""
    ret = bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=radius)
    verts = ret["verts"]
    rot = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    for v in verts:
        co = v.co
        dir_n = co.normalized()
        lobe = (
            1.0
            + 0.11 * math.sin(dir_n.x * 3.1 + seed) * math.cos(dir_n.y * 2.7 - seed * 0.6)
            + 0.07 * math.cos(dir_n.z * 3.4 + seed * 1.3)
        )
        co.x *= scale[0] * lobe
        co.y *= scale[1] * lobe
        co.z *= scale[2] * lobe
        v.co = center + (rot @ co)
    faces = list({f for v in verts for f in v.link_faces})
    # Ensure isolated convex/star-shaped puff is wound strictly outward
    for f in faces:
        f.normal_update()
    signed_vol = 0.0
    for f in faces:
        if len(f.verts) >= 3:
            v0 = f.verts[0].co - center
            for i in range(1, len(f.verts) - 1):
                v1 = f.verts[i].co - center
                v2 = f.verts[i + 1].co - center
                signed_vol += v0.dot(v1.cross(v2))
    if signed_vol < 0.0:
        for f in faces:
            f.normal_flip()
            f.normal_update()
    _tag_faces(faces, mat_idx, smooth=True)


def _add_cushion_petal(
    bm: bmesh.types.BMesh,
    basis: Matrix,
    origin: Vector,
    p_rot: Matrix,
    rx: float,
    ry: float,
    rz: float,
    mat_idx: int,
    sides: int = 4,
) -> None:
    """Sculpted plump cupped petal cushion (smooth-shaded, crisp silhouette)."""
    eq: list[bmesh.types.BMVert] = []
    for i in range(sides):
        ang = (math.tau * i) / sides
        local = Vector((math.cos(ang) * rx, math.sin(ang) * ry, 0.0))
        eq.append(bm.verts.new(origin + (basis @ (p_rot @ local))))
    v_top = bm.verts.new(origin + (basis @ (p_rot @ Vector((0.0, 0.0, rz)))))
    v_bot = bm.verts.new(origin + (basis @ (p_rot @ Vector((0.0, 0.0, -rz * 0.65)))))

    for i in range(sides):
        j = (i + 1) % sides
        c_top = (eq[i].co + eq[j].co + v_top.co) / 3.0
        add_face_outward(bm, [eq[i], eq[j], v_top], (c_top - origin).normalized(), mat_idx, smooth=True)
        c_bot = (eq[j].co + eq[i].co + v_bot.co) / 3.0
        add_face_outward(bm, [eq[j], eq[i], v_bot], (c_bot - origin).normalized(), mat_idx, smooth=True)


def add_bloom(
    bm: bmesh.types.BMesh,
    center: Vector,
    up_dir: Vector,
    bloom_radius: float,
    petal_mat: int,
    center_mat: int,
    n_petals: int = 5,
    yaw_offset: float = 0.0,
) -> None:
    """Create a cheerful chunky multi-petal sculpted travel-poster flower head (50 tris)."""
    z_axis = up_dir.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(z_axis.z) < 0.90 else Vector((1.0, 0.0, 0.0))
    x_axis = ref.cross(z_axis).normalized()
    y_axis = z_axis.cross(x_axis).normalized()
    basis = Matrix((x_axis, y_axis, z_axis)).transposed().to_4x4()

    # Raised contrasting center dome (10 tris)
    c_origin = center + (basis @ Vector((0.0, 0.0, bloom_radius * 0.14)))
    _add_cushion_petal(
        bm,
        basis,
        c_origin,
        Matrix.Identity(4),
        rx=bloom_radius * 0.40,
        ry=bloom_radius * 0.40,
        rz=bloom_radius * 0.28,
        mat_idx=center_mat,
        sides=5,
    )

    # Ring of 5 plump sculpted petals cupping gently upward (40 tris)
    for i in range(n_petals):
        ang = yaw_offset + (math.tau * i) / n_petals
        ca, sa = math.cos(ang), math.sin(ang)
        p_rot = Euler((0.0, -0.22, ang), "XYZ").to_matrix().to_4x4()
        p_origin = center + (basis @ Vector((ca * bloom_radius * 0.58, sa * bloom_radius * 0.58, bloom_radius * 0.06)))
        _add_cushion_petal(
            bm,
            basis,
            p_origin,
            p_rot,
            rx=bloom_radius * 0.54,
            ry=bloom_radius * 0.44,
            rz=bloom_radius * 0.22,
            mat_idx=petal_mat,
            sides=4,
        )


# ---------------------------------------------------------------------------
# Main builder: `pp_bench_planter` (Pass 2 optimized ~2,100-2,500 tris)
# ---------------------------------------------------------------------------


def build_bench_planter(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    # Optional per-face tone multiplier tag stored in a custom float layer so
    # dressed granite caps, recessed panels, and alternating oak slats keep
    # crisp graphic travel-poster value separation with only 8 clean materials.
    tone_layer = bm.faces.layers.float.new("Tone")

    def set_tone(faces: list[bmesh.types.BMFace], val: float) -> None:
        for f in faces:
            if f.is_valid:
                f[tone_layer] = val

    # =======================================================================
    # 1. LEFT / CENTER: CLASSIC EUROPEAN PARK BENCH (X: -1.60 .. +0.50 m)
    #    Seat faces Blender -Y (glTF +Z).
    # =======================================================================

    # Solid buried granite curb pad under the bench (Z = -0.60 .. +0.045 m)
    bench_pad_z_top = 0.045
    set_tone(
        add_box(
            bm,
            center=(-0.55, 0.0, 0.5 * (BURIED_Z0 + bench_pad_z_top)),
            size=(2.10, 1.00, bench_pad_z_top - BURIED_Z0),
            mat_idx=MAT_STONE,
            bevel=0.016,
        ),
        0.96,
    )
    # Dressed lighter granite top bevel cap on bench pad (Z = 0.030 .. 0.052 m)
    set_tone(
        add_box(
            bm,
            center=(-0.55, 0.0, 0.042),
            size=(2.04, 0.94, 0.024),
            mat_idx=MAT_STONE,
            bevel=0.008,
        ),
        1.06,
    )

    # 3 curved forged-iron leg frames (left, center, right)
    frame_xs = (-1.36, -0.53, 0.30)
    z_foot = 0.052

    front_leg_yz = [
        (-0.42, z_foot + 0.01),
        (-0.38, 0.17),
        (-0.34, 0.33),
        (-0.33, 0.435),
        (-0.36, 0.46),
    ]
    rear_leg_yz = [
        (0.36, z_foot + 0.01),
        (0.28, 0.18),
        (0.17, 0.41),
    ]
    cradle_back_yz = [
        (-0.36, 0.455),
        (-0.22, 0.430),
        (-0.04, 0.414),
        (0.16, 0.418),
        (0.23, 0.555),
        (0.30, 0.720),
        (0.38, 0.875),
        (0.41, 0.895),
    ]
    brace_yz = [
        (-0.36, 0.21),
        (-0.14, 0.28),
        (0.08, 0.275),
        (0.25, 0.20),
    ]
    armrest_yz = [
        (0.25, 0.63),
        (0.06, 0.645),
        (-0.18, 0.645),
        (-0.29, 0.630),
        (-0.345, 0.570),
        (-0.345, 0.485),
        (-0.33, 0.435),
    ]

    for idx_f, fx in enumerate(frame_xs):
        # Crisp iron foot mounting shoes bolted onto granite pad
        set_tone(add_box(bm, (fx, -0.41, z_foot + 0.016), (0.09, 0.11, 0.032), MAT_IRON), 0.94)
        set_tone(add_box(bm, (fx, 0.35, z_foot + 0.016), (0.09, 0.11, 0.032), MAT_IRON), 0.94)

        set_tone(add_swept_strap_yz(bm, fx, front_leg_yz, 0.046, 0.038, MAT_IRON), 0.96)
        set_tone(add_swept_strap_yz(bm, fx, rear_leg_yz, 0.046, 0.038, MAT_IRON), 0.96)
        set_tone(add_swept_strap_yz(bm, fx, cradle_back_yz, 0.044, 0.036, MAT_IRON), 0.98)
        set_tone(add_swept_strap_yz(bm, fx, brace_yz, 0.032, 0.026, MAT_IRON), 1.05)

        if idx_f in (0, 2):
            set_tone(add_swept_strap_yz(bm, fx, armrest_yz, 0.052, 0.030, MAT_IRON), 1.02)
            curl_yz = [
                (-0.26, 0.63),
                (-0.22, 0.56),
                (-0.26, 0.50),
                (-0.33, 0.52),
            ]
            set_tone(add_swept_strap_yz(bm, fx, curl_yz, 0.028, 0.022, MAT_IRON), 1.06)

    # Longitudinal iron under-seat tie-bars tying all 3 leg frames solidly together
    set_tone(add_box(bm, (-0.53, -0.04, 0.285), (1.68, 0.034, 0.034), MAT_IRON), 1.04)
    set_tone(add_box(bm, (-0.53, 0.16, 0.375), (1.68, 0.030, 0.030), MAT_IRON), 1.04)

    # 6 warm oak seat & backrest timber slats (X: -1.52 .. +0.46 m -> 1.98 m span)
    slat_x_center = -0.53
    slat_len_x = 1.98
    slat_thick = 0.036

    seat_slats = [
        (-0.315, 0.466, 0.118, 12.0, 1.06),   # 1: front seat slat (sunlit rolled lip)
        (-0.155, 0.448, 0.122, 2.0, 0.96),    # 2: middle seat slat
        (0.010, 0.440, 0.122, -7.0, 1.03),    # 3: rear seat slat
    ]
    back_slats = [
        (0.195, 0.555, 0.116, 72.0, 0.96),    # 4: lower backrest slat
        (0.252, 0.695, 0.118, 69.0, 1.04),    # 5: middle backrest slat
        (0.314, 0.835, 0.124, 66.0, 1.00),    # 6: top backrest slat
    ]

    for sy, sz, sw, tilt_deg, s_tone in seat_slats + back_slats:
        rot_x = math.radians(tilt_deg)
        set_tone(
            add_box(
                bm,
                center=(slat_x_center, sy, sz),
                size=(slat_len_x, sw, slat_thick),
                mat_idx=MAT_WOOD,
                rot_euler=(rot_x, 0.0, 0.0),
                bevel=0.008,
            ),
            s_tone,
        )
        # Forged-iron carriage bolt heads where each slat crosses the 3 leg frames
        n_face = Vector((0.0, -math.sin(rot_x), math.cos(rot_x)))
        for fx in frame_xs:
            b_pos = Vector((fx, sy, sz)) + n_face * (slat_thick * 0.5 + 0.004)
            set_tone(
                add_box(
                    bm,
                    center=(b_pos.x, b_pos.y, b_pos.z),
                    size=(0.022, 0.022, 0.012),
                    mat_idx=MAT_IRON,
                    rot_euler=(rot_x, 0.0, 0.0),
                ),
                1.08,
            )

    # =======================================================================
    # 2. RIGHT: STEPPED CARVED GRANITE SQUARE FLOWER PLANTER (X: +0.56..+1.60 m)
    # =======================================================================
    px = 1.08
    py = 0.0

    # Buried solid granite footing & stepped base plinth (Z = -0.60 .. +0.14 m)
    plinth_z_top = 0.14
    set_tone(
        add_box(
            bm,
            center=(px, py, 0.5 * (BURIED_Z0 + plinth_z_top)),
            size=(1.04, 1.10, plinth_z_top - BURIED_Z0),
            mat_idx=MAT_STONE,
            bevel=0.018,
        ),
        0.95,
    )
    # Stepped chamfered water-table molding (Z = 0.14 .. 0.21 m)
    set_tone(
        add_box(
            bm,
            center=(px, py, 0.175),
            size=(0.98, 1.04, 0.075),
            mat_idx=MAT_STONE,
            bevel=0.016,
        ),
        1.07,
    )

    # Main carved granite planter body (Z = 0.20 .. 0.57 m)
    body_z0, body_z1 = 0.20, 0.57
    body_zc = 0.5 * (body_z0 + body_z1)
    body_h = body_z1 - body_z0
    # Inner recessed core so all 4 sides show carved architectural panels
    set_tone(
        add_box(bm, (px, py, body_zc), (0.86, 0.90, body_h), MAT_STONE),
        0.84,
    )
    # 4 proud carved corner pilasters framing the recessed panels
    pil_w = 0.15
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            set_tone(
                add_box(
                    bm,
                    center=(px + sx * 0.39, py + sy * 0.41, body_zc),
                    size=(pil_w, pil_w, body_h + 0.01),
                    mat_idx=MAT_STONE,
                ),
                0.98,
            )
    # Top & bottom horizontal stone frieze rails connecting pilasters
    for rz in (body_z0 + 0.045, body_z1 - 0.045):
        set_tone(add_box(bm, (px, py, rz), (0.92, 0.96, 0.075), MAT_STONE), 0.98)

    # Carved decorative granite medallion boss centered on each of the 4 recessed panels
    for sy in (-1.0, 1.0):
        set_tone(
            add_box(bm, (px, py + sy * 0.455, body_zc), (0.34, 0.036, 0.14), MAT_STONE),
            1.06,
        )
    for sx in (-1.0, 1.0):
        set_tone(
            add_box(bm, (px + sx * 0.435, py, body_zc), (0.036, 0.36, 0.14), MAT_STONE),
            1.06,
        )

    # Projecting stepped granite coping rim (beveled coping slab + raised soil basin)
    rim_z = 0.615
    rim_h = 0.11
    set_tone(
        add_box(
            bm,
            center=(px, py, rim_z),
            size=(1.04, 1.08, rim_h),
            mat_idx=MAT_STONE,
            bevel=0.016,
        ),
        1.08,
    )

    # Recessed warm dark soil bed sitting cleanly inside the coping top
    set_tone(add_box(bm, (px, py, 0.652), (0.80, 0.84, 0.042), MAT_SOIL), 0.95)

    # =======================================================================
    # 3. SCULPTED OPAQUE ALPINE GREEN FOLIAGE PUFFS & EMBER/GOLD BLOOMS
    #    8 lush subdivisions=2 puffs + 10 sculpted 5-petal blooms (~1,140 tris)
    # =======================================================================
    foliage_specs = [
        # Core & 4 lush corner cushions spilling gently over the carved rim
        ((px, py, 0.72), 0.27, (1.28, 1.32, 0.82), (0.0, 0.0, 0.2), MAT_FOLIAGE, 1.1),
        ((px - 0.26, py - 0.24, 0.68), 0.21, (1.16, 1.12, 0.78), (0.14, -0.12, 0.5), MAT_FOLIAGE, 2.3),
        ((px + 0.26, py - 0.24, 0.68), 0.21, (1.14, 1.14, 0.78), (0.12, 0.14, 1.1), MAT_FOLIAGE, 3.7),
        ((px - 0.25, py + 0.25, 0.69), 0.21, (1.16, 1.12, 0.82), (-0.12, -0.10, 1.9), MAT_FOLIAGE, 4.5),
        ((px + 0.25, py + 0.24, 0.69), 0.21, (1.14, 1.14, 0.80), (-0.10, 0.12, 2.4), MAT_FOLIAGE, 5.2),
        # 3 sunlit upper sage crown cushions
        ((px - 0.14, py - 0.10, 0.80), 0.19, (1.18, 1.14, 0.84), (0.08, -0.08, 0.7), MAT_FOLIAGE_BRIGHT, 9.1),
        ((px + 0.15, py - 0.08, 0.80), 0.19, (1.16, 1.16, 0.84), (0.06, 0.09, 1.6), MAT_FOLIAGE_BRIGHT, 10.3),
        ((px + 0.01, py + 0.13, 0.82), 0.20, (1.22, 1.14, 0.86), (-0.08, 0.04, 2.5), MAT_FOLIAGE_BRIGHT, 11.4),
    ]
    for pos, rad, sc, rot_e, m_idx, seed in foliage_specs:
        add_sculpted_puff(bm, Vector(pos), rad, sc, rot_e, m_idx, seed=seed, subdivisions=2)

    bloom_specs = [
        # Crown hero blooms reaching ~1.05 m above Z = 0.0
        (Vector((px - 0.04, py - 0.02, 1.012)), Vector((-0.08, -0.10, 1.0)), 0.102, MAT_BLOOM_EMBER, MAT_BLOOM_GOLD, 0.2),
        (Vector((px + 0.14, py + 0.06, 0.988)), Vector((0.22, 0.12, 1.0)), 0.094, MAT_BLOOM_GOLD, MAT_BLOOM_EMBER, 0.8),
        (Vector((px - 0.18, py + 0.13, 0.968)), Vector((-0.24, 0.18, 1.0)), 0.092, MAT_BLOOM_GOLD, MAT_BLOOM_EMBER, 1.4),
        # Front (-Y) hero blooms cleanly perched atop the foliage puffs
        (Vector((px - 0.24, py - 0.27, 0.865)), Vector((-0.38, -0.46, 0.82)), 0.096, MAT_BLOOM_GOLD, MAT_BLOOM_EMBER, 0.5),
        (Vector((px + 0.05, py - 0.36, 0.848)), Vector((0.10, -0.58, 0.78)), 0.094, MAT_BLOOM_EMBER, MAT_BLOOM_GOLD, 1.1),
        (Vector((px + 0.28, py - 0.23, 0.868)), Vector((0.42, -0.38, 0.82)), 0.092, MAT_BLOOM_EMBER, MAT_BLOOM_GOLD, 1.8),
        # Side & rear blooms
        (Vector((px + 0.36, py + 0.08, 0.832)), Vector((0.62, 0.14, 0.76)), 0.090, MAT_BLOOM_GOLD, MAT_BLOOM_EMBER, 2.3),
        (Vector((px - 0.35, py - 0.02, 0.840)), Vector((-0.58, -0.06, 0.78)), 0.090, MAT_BLOOM_EMBER, MAT_BLOOM_GOLD, 2.9),
        (Vector((px + 0.23, py + 0.30, 0.862)), Vector((0.32, 0.48, 0.80)), 0.094, MAT_BLOOM_EMBER, MAT_BLOOM_GOLD, 3.4),
        (Vector((px - 0.10, py + 0.36, 0.850)), Vector((-0.16, 0.55, 0.78)), 0.092, MAT_BLOOM_GOLD, MAT_BLOOM_EMBER, 4.0),
    ]
    for b_pos, b_up, b_rad, p_mat, c_mat, yaw in bloom_specs:
        add_bloom(bm, b_pos, b_up, b_rad, p_mat, c_mat, n_petals=5, yaw_offset=yaw)

    # =======================================================================
    # 4. Material-Aware UVs + Smooth Linear-Safe Vertex Colour AO (COLOR_0)
    # =======================================================================
    # Never run global recalc_face_normals across overlapping shells — each
    # builder already guarantees outward winding on its own closed shell.
    bm.normal_update()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        m_idx = f.material_index
        f_tone = f[tone_layer] if f[tone_layer] > 0.01 else 1.0

        for loop in f.loops:
            co = loop.vert.co
            if m_idx == MAT_WOOD:
                # Orient oak grain strictly lengthwise along X on every bench slat!
                if ax >= ay and ax >= az:
                    u, v = co.y * 1.4, co.z * 1.4
                elif az >= ay:
                    u, v = co.x * 0.55, co.y * 1.6
                else:
                    u, v = co.x * 0.55, co.z * 1.6
            elif m_idx == MAT_STONE:
                # World-aligned granite masonry courses (~0.95 m per 4-course sheet)
                if az >= ax and az >= ay:
                    u, v = co.x * 0.85, co.y * 0.85
                elif ax >= ay:
                    u, v = co.y * 0.85, co.z * 0.95
                else:
                    u, v = co.x * 0.85, co.z * 0.95
            else:
                if az >= ax and az >= ay:
                    u, v = co.x * 1.2, co.y * 1.2
                elif ax >= ay:
                    u, v = co.y * 1.2, co.z * 1.2
                else:
                    u, v = co.x * 1.2, co.z * 1.2
            loop[uv_layer].uv = (u, v)

            # Smooth continuous AO (sRGB >= 0.62 -> linear >= 0.34 >= 0.27)
            ao = 0.90 * f_tone
            cool = 0.0
            warm = 0.0

            if co.z < 0.14:
                t_g = clamp01((co.z - BURIED_Z0) / (0.14 - BURIED_Z0))
                ao *= 0.74 + 0.26 * t_g

            if n.z > 0.35:
                ao = min(1.0, ao + 0.06)
                warm = 0.45
            elif n.z < -0.25:
                ao *= 0.86
                cool = 0.55

            if m_idx in (MAT_BLOOM_EMBER, MAT_BLOOM_GOLD):
                ao = max(ao, 0.94)
                warm = max(warm, 0.65)
            elif m_idx in (MAT_FOLIAGE, MAT_FOLIAGE_BRIGHT):
                t_f = clamp01((co.z - 0.60) / 0.35)
                ao = 0.80 + 0.19 * t_f

            loop[col_layer] = ao_col(ao, cool=cool, warm=warm)

    # Remove temporary tone layer before mesh conversion
    bm.faces.layers.float.remove(tone_layer)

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

    # Default smooth shading + 45 deg EDGE_SPLIT creases
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(45.0)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)

    if obj.data.color_attributes:
        obj.data.color_attributes.active_color = obj.data.color_attributes[0]
        obj.data.color_attributes.render_color_index = 0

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

    # Point external URIs strictly to ../textures/bench_planter_*.png and clean stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        if "wood" in raw:
            fname = TEX_WOOD
        elif "iron" in raw:
            fname = TEX_IRON
        else:
            fname = TEX_STONE
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    solid_hex = {name: hx for name, tkey, hx in MATERIAL_DEFS if tkey is None and hx is not None}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in solid_hex:
            pbr["baseColorFactor"] = list(hex_lin_rgba(solid_hex[mname]))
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

    images = doc.get("images", [])
    assert len(images) == 3, f"expected 3 external textures, got {len(images)}"
    for img in images:
        uri = img.get("uri", "")
        assert uri.startswith("../textures/bench_planter_"), f"bad texture URI: {uri}"
        disk = os.path.normpath(os.path.join(os.path.dirname(path), uri))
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
    surfaces = []

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            idx = _read_accessor(doc, blob, prim["indices"])
            tri_count = len(idx) // 3
            total_tris += tri_count
            mat_name = doc["materials"][prim["material"]]["name"]
            surfaces.append((mat_name, tri_count))
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])

    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"expected buried footing {BURIED_Z0:.3f} m, got {mn[1]:.4f}"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "surfaces": surfaces,
        "images": [img["uri"] for img in images],
    }


# ---------------------------------------------------------------------------
# 3-Panel Final Preview Sheet:
#   Left:   Front 3/4 on flat Z = 0 plaza
#   Center: Rear 3/4 on flat Z = 0 plaza
#   Right:  35-degree slope-grounding test (verifying -0.60 m buried footing)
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


def _setup_lighting(scene: bpy.types.Scene) -> None:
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
    sun.rotation_euler = (math.radians(46), 0.0, math.radians(-26))

    bpy.ops.object.light_add(type="AREA", location=(4.5, -10.0, 4.5))
    fill = bpy.context.active_object
    fill.data.energy = 300.0
    fill.data.size = 9.0
    fill.data.color = (0.85, 0.93, 1.0)
    fill.rotation_euler = (math.radians(68), 0.0, math.radians(22))


def _render_single_panel(
    obj: bpy.types.Object,
    yaw_deg: float,
    out_path: str,
    res_x: int,
    res_y: int,
    slope_deg: float = 0.0,
) -> None:
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    created = []
    dup = obj.copy()
    dup.name = "PreviewCopy"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)
    created.append(dup)

    if slope_deg > 0.1:
        # 35-degree alpine cobble/meadow test slope pitched across X (downhill toward -Y / -X)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -0.50))
        slope = bpy.context.active_object
        slope.scale = (5.4, 3.8, 1.0)
        # Pitch 35 deg around X so front edge (-Y) drops downhill, exposing buried footing seating!
        slope.rotation_euler = (math.radians(slope_deg), 0.0, 0.0)
        slope.location = (0.0, 0.0, -0.50 / math.cos(math.radians(slope_deg)))
        # Wait: exact surface through (0,0,0) with thickness 1.0 along local -Z:
        n_slope = Euler((math.radians(slope_deg), 0.0, 0.0), "XYZ").to_matrix() @ Vector((0.0, 0.0, 1.0))
        slope.location = -n_slope * 0.50
        slope.data.materials.append(_make_simple_mat("SlopeGround", (0.34, 0.48, 0.30, 1.0), alpha=0.88))
        created.append(slope)
    else:
        # Flat translucent Z = 0.0 cobblestone datum plane so buried -0.60 m footing is visible
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
        gplane = bpy.context.active_object
        gplane.scale = (5.2, 3.6, 1.0)
        gplane.data.materials.append(_make_simple_mat("CobbleDatum", (0.44, 0.42, 0.40, 1.0), alpha=0.45))
        created.append(gplane)

        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -1.78, 0.0))
        dline = bpy.context.active_object
        dline.scale = (5.2, 0.03, 0.03)
        dline.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))
        created.append(dline)

    bpy.context.view_layer.update()

    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for vert in dup.data.vertices:
        w = dup.matrix_world @ vert.co
        mn.x, mn.y, mn.z = min(mn.x, w.x), min(mn.y, w.y), min(mn.z, w.z)
        mx.x, mx.y, mx.z = max(mx.x, w.x), max(mx.y, w.y), max(mx.z, w.z)
    centre = (mn + mx) * 0.5
    span = mx - mn

    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    _setup_lighting(scene)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    width = max(span.x * 1.18, 3.95)
    height = max(span.z * 1.48, 2.35)
    vis_h = width * res_y / res_x
    if vis_h < height:
        width = height * res_x / res_y
    cam.data.ortho_scale = width
    cam.data.clip_start = 0.1
    cam.data.clip_end = 80.0
    if slope_deg > 0.1:
        # Side-quarter view clearly showing the 35-degree slope and solid buried footing
        _aim_camera(cam, centre + Vector((-6.5, -7.2, 2.1)), centre + Vector((0.0, 0.0, 0.05)))
    else:
        _aim_camera(cam, centre + Vector((0.0, -9.5, 2.05)), centre + Vector((0.0, 0.0, 0.05)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 28
            bpy.ops.render.render(write_still=True)
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)


def render_final_preview(obj: bpy.types.Object) -> str:
    """Render clean 3-panel final preview sheet to `pp_bench_planter.png`."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    p1 = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p1.png")
    p2 = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p2.png")
    p3 = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p3.png")

    pw, ph = 600, 560
    _render_single_panel(obj, yaw_deg=-26.0, out_path=p1, res_x=pw, res_y=ph, slope_deg=0.0)
    _render_single_panel(obj, yaw_deg=142.0, out_path=p2, res_x=pw, res_y=ph, slope_deg=0.0)
    _render_single_panel(obj, yaw_deg=-18.0, out_path=p3, res_x=pw, res_y=ph, slope_deg=35.0)

    imgs = [bpy.data.images.load(p) for p in (p1, p2, p3)]
    arrs = [np.array(im.pixels[:], dtype=np.float32).reshape((ph, pw, 4)) for im in imgs]
    gap = 6
    out_w = pw * 3 + gap * 2
    canvas = np.ones((ph, out_w, 4), dtype=np.float32)
    canvas[:, :, :3] = 0.86
    canvas[:, 0:pw, :] = arrs[0]
    canvas[:, pw + gap : pw * 2 + gap, :] = arrs[1]
    canvas[:, pw * 2 + gap * 2 :, :] = arrs[2]

    comp = bpy.data.images.new("FinalSheet", width=out_w, height=ph, alpha=True)
    comp.pixels.foreach_set(canvas.ravel())
    comp.filepath_raw = out_path
    comp.file_format = "PNG"
    comp.save()

    for im in imgs:
        bpy.data.images.remove(im)
    bpy.data.images.remove(comp)
    for tmp in (p1, p2, p3):
        if os.path.exists(tmp):
            os.remove(tmp)

    print(f"rendered {out_path}")
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_bench_planter(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_bench_planter Pass 2 Final Summary ===")
    print(f"glTF:       {gltf_path}")
    print(f"Textures:   {', '.join(stats['images'])}")
    print(f"Preview:    {preview_path}")
    print("Facing:     Blender -Y -> glTF +Z (bench seat front)")
    print(f"AABB min:   X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:   X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:       W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried:     glTF Y = {mn[1]:.3f} m (target {BURIED_Z0:.3f} m)")
    print(f"Triangles:  {stats['tris']}")
    print(f"Materials:  {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Surfaces:   {stats['surfaces']}")
    print(f"Min COLOR_0 linear: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
