# SPDX-License-Identifier: CC0-1.0
"""Stepped Jungle Ruin Temple (`pp_jungle_ruin_temple`) — Pass 2 High-Detail Polish.

Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/courses/jungle-kit.md`, `docs/blender-assets.md`).

Authors the shared material texture:
- `godot/assets/penguin-pass/textures/stone_ruin_carved.png` (512x512 seamless
  matte weathered limestone ashlar centered on `#8C856F`, warm ochre-olive
  carved tropical stone — distinctly not cold alpine granite).

Reuses read-only (never overwrites):
- `godot/assets/penguin-pass/textures/jungle_foliage.png` (for sculpted matte
  rainforest moss cushions draped on terrace shelves and plinth ledges).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Grand central staircase and recessed shrine portal face Blender `+Y`
  (exports to glTF `-Z`).
- Buried battered limestone plinth and continuous single-pitch sub-stairs
  (riser 0.22 m, tread 0.27 m, ~39.2 deg) extend solidly to `Z = -2.00 m`
  with closed bottom caps (`origin_at_base: false`, `lift_m: 0.0`).
- Default smooth shading (`face.smooth = True`) with beveled masonry profiles
  and selective masonry creases via `EDGE_SPLIT` (42 deg).
- Verified for 0 inverted closed shells, 0 normal mismatches, linear
  `COLOR_0 >= 0.27`, zero `COLOR_1`, OPAQUE matte PBR (`roughnessFactor = 0.96`,
  `metallicFactor = 0.0`, `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_ruin_temple.py"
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

ASSET_ID = "pp_jungle_ruin_temple"
STONE_TEX_NAME = "stone_ruin_carved.png"
MOSS_TEX_NAME = "jungle_foliage.png"
TEX_SIZE = 512

PLINTH_Z0 = -2.00
SHARP_ANGLE_DEG = 42.0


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


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour >= 0.63 so exported linear COLOR_0 stays >= 0.35 (>= 0.27 floor)."""
    v = max(0.63, min(0.99, v))
    return (
        clamp01(v - cool * 0.036 + warm * 0.026),
        clamp01(v - cool * 0.008 + warm * 0.012),
        clamp01(v + cool * 0.028 - warm * 0.024),
        1.0,
    )


# ---------------------------------------------------------------------------
# Procedural Shared Texture: `stone_ruin_carved.png` (512x512 seamless matte)
# ---------------------------------------------------------------------------


def _fbm_periodic(n: int, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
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
        acc += amp * ((a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy)
        norm += amp
        amp *= 0.5
        cx *= 2
        cy *= 2
    return acc / norm


def generate_stone_ruin_carved(out_path: str) -> str:
    """Author seamless 512x512 matte weathered limestone ashlar centered on `#8C856F`.

    Features:
    - 5 varied running-bond limestone ashlar courses (non-uniform block widths per row
      so walls never read like sterile wallpaper).
    - Warm weathered tropical limestone palette (`#8C856F` center, `#7D7661`..`#A09880`),
      distinctly warm ochre-olive vs cold alpine granite (`#7E868C`).
    - Warm umber-olive recessed mortar joints (`#4A4639`) with selective, organic
      moss/lichen patches tucked only in damp pockets — NOT uniform green grout lines.
    - Subtle chiseled block chamfers (sunlit upper lip, soft lower shadow) and
      restrained low-relief carved Mesoamerican step-fret band on alternating blocks.
    - Seamlessly tileable in both U and V; sRGB luminance strictly in `[0.24, 0.82]`.
    """
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)[:, None]

    broad = _fbm_periodic(n, 4, 4, 3, seed=911)
    med = _fbm_periodic(n, 8, 8, 3, seed=929)
    fine = _fbm_periodic(n, 20, 20, 2, seed=947)
    vein = _fbm_periodic(n, 3, 6, 3, seed=967)
    moss_patch = _fbm_periodic(n, 3, 3, 3, seed=983)

    # 5 horizontal ashlar courses with slightly varied course heights summing to 1.0
    course_bounds = [0.0, 0.21, 0.40, 0.62, 0.81, 1.0]
    # Per-row vertical joint positions in [0, 1) — varied block lengths for hand-laid look
    row_splits = [
        [0.00, 0.29, 0.56, 0.78],
        [0.14, 0.42, 0.66, 0.89],
        [0.05, 0.36, 0.61, 0.84],
        [0.19, 0.47, 0.74, 0.94],
        [0.09, 0.33, 0.58, 0.82],
    ]

    # Periodic subtle hand-hewn wobble
    vw = (v + 0.0038 * (broad - 0.5) + 0.0018 * np.sin(u * math.tau * 2.0)) % 1.0
    uw = (u + 0.0038 * (med - 0.5) + 0.0015 * np.cos(v * math.tau * 2.0)) % 1.0

    row_idx = np.zeros((n, n), dtype=np.int32)
    rv = np.zeros((n, n), dtype=np.float32)
    for r in range(5):
        lo, hi = course_bounds[r], course_bounds[r + 1]
        m = (vw >= lo) & (vw < hi)
        row_idx = np.where(m, r, row_idx)
        rv = np.where(m, (vw - lo) / (hi - lo), rv)

    col_idx = np.zeros((n, n), dtype=np.int32)
    cu = np.zeros((n, n), dtype=np.float32)
    for r in range(5):
        splits = row_splits[r]
        k = len(splits)
        rm = row_idx == r
        for c in range(k):
            s0 = splits[c]
            s1 = splits[(c + 1) % k]
            if s1 > s0:
                cm = rm & (uw >= s0) & (uw < s1)
                span = s1 - s0
                loc = (uw - s0) / span
            else:
                cm = rm & ((uw >= s0) | (uw < s1))
                span = (1.0 - s0) + s1
                loc = np.where(uw >= s0, (uw - s0) / span, (1.0 - s0 + uw) / span)
            col_idx = np.where(cm, c, col_idx)
            cu = np.where(cm, loc, cu)

    # Deterministic per-block tonal & temperature variation (calm graphic steps)
    rng = np.random.default_rng(1013)
    block_val = rng.uniform(-0.068, 0.068, size=(5, 4)).astype(np.float32)
    block_warm = rng.uniform(-0.024, 0.032, size=(5, 4)).astype(np.float32)
    block_carve = rng.random(size=(5, 4)).astype(np.float32)

    bval = block_val[row_idx, col_idx]
    bwarm = block_warm[row_idx, col_idx]
    bcarve = block_carve[row_idx, col_idx]

    # Distance to nearest mortar joint
    du = np.minimum(cu, 1.0 - cu)
    dv = np.minimum(rv, 1.0 - rv)
    # Crisp, readable mortar width at 1280x800 without looking thick or cartoony
    mortar_h = 0.044 + 0.012 * (med - 0.5)
    mortar_v = 0.032 + 0.010 * (med - 0.5)
    edge_d = np.minimum(dv / mortar_h, du / mortar_v)

    stone_mask = np.clip((edge_d - 0.58) / 0.65, 0.0, 1.0)
    stone_mask = stone_mask * stone_mask * (3.0 - 2.0 * stone_mask)

    # Dressed chamfer edge catch-light on top & left, gentle shadow on bottom & right
    top_hi = np.clip(1.0 - np.abs(rv - 0.89) / 0.09, 0.0, 1.0) * stone_mask
    bot_sh = np.clip(1.0 - np.abs(rv - 0.11) / 0.11, 0.0, 1.0) * stone_mask
    left_hi = np.clip(1.0 - np.abs(cu - 0.09) / 0.08, 0.0, 1.0) * stone_mask * 0.55

    # Warm weathered limestone base centered on #8C856F -> (0.549, 0.522, 0.435)
    base_rgb = np.array([0.558, 0.528, 0.438], dtype=np.float32)
    rgb = np.broadcast_to(base_rgb, (n, n, 3)).copy()

    # Soft sedimentary limestone strata & per-block variation
    strata = 0.5 + 0.5 * np.sin((v * 7.0 + 0.35 * vein) * math.tau)
    rgb[..., 0] += bval + bwarm + 0.042 * (broad - 0.5) + 0.022 * (strata - 0.5)
    rgb[..., 1] += bval + 0.60 * bwarm + 0.036 * (broad - 0.5) + 0.018 * (strata - 0.5)
    rgb[..., 2] += bval - 0.65 * bwarm + 0.026 * (broad - 0.5) + 0.010 * (strata - 0.5)

    # Calm low-frequency weathered limestone pitting / grain + bevel shading
    rgb += (0.026 * (med - 0.5) + 0.014 * (fine - 0.5))[..., None]
    rgb += (0.048 * top_hi + 0.024 * left_hi - 0.042 * bot_sh)[..., None]

    # Subtle weathered carved relief notches on ~35% of blocks (clean horizontal/stepped band)
    has_carve = bcarve > 0.62
    band_v = (rv > 0.34) & (rv < 0.66) & (cu > 0.14) & (cu < 0.86)
    band_edge = np.minimum(
        np.minimum(np.abs(rv - 0.34), np.abs(rv - 0.66)) / 0.045,
        np.minimum(np.abs(cu - 0.14), np.abs(cu - 0.86)) / 0.035,
    )
    groove = np.where(has_carve & band_v, np.clip(1.0 - band_edge, 0.0, 1.0), 0.0) * stone_mask
    rgb -= (0.062 * groove)[..., None]

    # Warm umber-olive shadow mortar (NOT uniform green!)
    mortar_rgb = np.array([0.305, 0.292, 0.242], dtype=np.float32)
    # Organic humid moss pockets ONLY where moss_patch > 0.58 along joints & lower stone rims
    moss_rgb = np.array([0.315, 0.438, 0.270], dtype=np.float32)
    pocket = np.clip((moss_patch - 0.54) / 0.26, 0.0, 1.0)
    pocket = pocket * pocket * (3.0 - 2.0 * pocket)

    seam_moss = pocket * (0.45 + 0.55 * med) * 0.72
    seam_rgb = mortar_rgb * (1.0 - seam_moss[..., None]) + moss_rgb * seam_moss[..., None]

    rgb = seam_rgb * (1.0 - stone_mask[..., None]) + rgb * stone_mask[..., None]

    # Soft selective lichen/moss stain creeping slightly up from damp horizontal joints
    creep = np.clip((0.32 - rv) / 0.32, 0.0, 1.0) * pocket * 0.38
    rgb = rgb * (1.0 - creep[..., None]) + moss_rgb * creep[..., None]

    # Subtle warm weathered sun-bleach near stone centers
    rgb = np.clip(rgb, 0.24, 0.82)

    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = rgb

    img = bpy.data.images.new(STONE_TEX_NAME, width=n, height=n, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.file_format = "PNG"
    tmp_path = out_path + ".tmp.png"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, out_path)
    print(f"wrote {out_path} ({n}x{n})")
    return out_path


# ---------------------------------------------------------------------------
# Materials (OPAQUE matte PBR; reuses jungle_foliage.png read-only for moss)
# ---------------------------------------------------------------------------

MATERIAL_DEFS = [
    ("RuinStone", STONE_TEX_NAME, None),             # 0: main weathered limestone ashlar (#8C856F)
    ("RuinStoneSun", STONE_TEX_NAME, 0xF5EFE0),      # 1: sunlit dressed cornices, lintels, steps, caps
    ("RuinStoneDeep", STONE_TEX_NAME, 0xC8C0AA),     # 2: recessed talud-tablero panels & friezes
    ("RuinSanctum", STONE_TEX_NAME, 0x5E5B4F),       # 3: deep shadowed doorway & roofcomb niches
    ("RuinMoss", MOSS_TEX_NAME, 0xB8CC8A),           # 4: lush matte rainforest moss cushions
]
MAT_STONE = 0
MAT_SUN = 1
MAT_DEEP = 2
MAT_SANCTUM = 3
MAT_MOSS = 4


def make_materials(stone_path: str, moss_path: str) -> list[bpy.types.Material]:
    assert os.path.isfile(stone_path), f"Missing stone texture: {stone_path}"
    assert os.path.isfile(moss_path), f"Missing read-only shared texture: {moss_path}"

    imgs = {}
    for fname, fpath in ((STONE_TEX_NAME, stone_path), (MOSS_TEX_NAME, moss_path)):
        im = bpy.data.images.load(fpath, check_existing=True)
        im.name = fname
        im.colorspace_settings.name = "sRGB"
        imgs[fname] = im

    mats: list[bpy.types.Material] = []
    for mname, tname, tint_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0

        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = imgs[tname]

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"

        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0

        if tint_hex is not None:
            mix_t = nt.nodes.new("ShaderNodeMix")
            mix_t.data_type = "RGBA"
            mix_t.blend_type = "MULTIPLY"
            mix_t.inputs["Factor"].default_value = 1.0
            mix_t.inputs["B"].default_value = hex_lin_rgba(tint_hex)
            nt.links.new(tex.outputs["Color"], mix_t.inputs["A"])
            nt.links.new(mix_t.outputs["Result"], mix_ao.inputs["A"])
        else:
            nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])

        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Outward-wound closed-shell BMesh builders
# ---------------------------------------------------------------------------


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


def _tag_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    z_lo: float = PLINTH_Z0,
    z_hi: float = 10.9,
    ao_lo: float = 0.68,
    ao_hi: float = 0.99,
    uv_scale: float = 0.34,
    cool_bias: float = 0.0,
    warm_bias: float = 0.0,
) -> None:
    _ensure_shell_outward(faces)
    span = max(0.05, z_hi - z_lo)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            p = loop.vert.co
            if mat_idx == MAT_MOSS:
                u = 0.5 + 0.32 * math.sin(p.x * 1.3 + p.y * 0.9)
                v = 0.5 + 0.32 * math.cos(p.y * 1.1 - p.z * 1.4)
            elif az >= ax and az >= ay:
                u, v = p.x * uv_scale + 0.5, p.y * uv_scale + 0.5
            elif ax >= ay:
                u, v = p.y * uv_scale + 0.5, p.z * uv_scale + 0.5
            else:
                u, v = p.x * uv_scale + 0.5, p.z * uv_scale + 0.5
            loop[uv_layer].uv = (u, v)

            if mat_idx == MAT_MOSS:
                up = clamp01((n.z + 0.35) / 1.35)
                mv = ao_lo + (ao_hi - ao_lo) * (0.35 + 0.65 * up)
                loop[col_layer] = ao_col(mv, cool=0.55 * (1.0 - up), warm=0.65 * up)
            else:
                tz = clamp01((p.z - z_lo) / span)
                base_v = ao_lo + (ao_hi - ao_lo) * (0.28 + 0.72 * tz)
                up_boost = 0.05 * max(0.0, n.z)
                down_drop = 0.08 * max(0.0, -n.z)
                # Subtle sun-kissed front & top vs cool humid jungle base shadows
                cool = cool_bias + 0.52 * clamp01(1.0 - tz * 1.15) + 0.38 * max(0.0, -n.z)
                warm = warm_bias + 0.52 * max(0.0, n.z) * (0.35 + 0.65 * tz) + 0.18 * max(0.0, n.y)
                loop[col_layer] = ao_col(base_v + up_boost - down_drop, cool=cool, warm=warm)


def _make_oct_ring(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z: float,
    ch: float,
) -> list[bmesh.types.BMVert]:
    """8-vertex chamfered rectangle ring (CCW viewed from +Z)."""
    c = min(ch, (x1 - x0) * 0.25, (y1 - y0) * 0.25)
    return [
        bm.verts.new((x0 + c, y0, z)),
        bm.verts.new((x1 - c, y0, z)),
        bm.verts.new((x1, y0 + c, z)),
        bm.verts.new((x1, y1 - c, z)),
        bm.verts.new((x1 - c, y1, z)),
        bm.verts.new((x0 + c, y1, z)),
        bm.verts.new((x0, y1 - c, z)),
        bm.verts.new((x0, y0 + c, z)),
    ]


def add_chamfered_frustum(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    bx0: float,
    bx1: float,
    by0: float,
    by1: float,
    tx0: float,
    tx1: float,
    ty0: float,
    ty1: float,
    z0: float,
    z1: float,
    ch_xy: float = 0.10,
    ch_top: float = 0.04,
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = 0.34,
) -> list[bmesh.types.BMFace]:
    """Closed outward-wound chamfered stone block/tier with optional beveled top rim."""
    rings: list[list[bmesh.types.BMVert]] = []
    rings.append(_make_oct_ring(bm, bx0, bx1, by0, by1, z0, ch_xy))
    if ch_top > 1e-4 and (z1 - z0) > ch_top * 2.5:
        t_lip = 1.0 - ch_top / (z1 - z0)
        lx0 = bx0 + (tx0 - bx0) * t_lip
        lx1 = bx1 + (tx1 - bx1) * t_lip
        ly0 = by0 + (ty0 - by0) * t_lip
        ly1 = by1 + (ty1 - by1) * t_lip
        rings.append(_make_oct_ring(bm, lx0, lx1, ly0, ly1, z1 - ch_top, ch_xy))
        rings.append(
            _make_oct_ring(
                bm,
                tx0 + ch_top,
                tx1 - ch_top,
                ty0 + ch_top,
                ty1 - ch_top,
                z1,
                max(0.02, ch_xy - ch_top * 0.4),
            )
        )
    else:
        rings.append(_make_oct_ring(bm, tx0, tx1, ty0, ty1, z1, ch_xy))

    faces: list[bmesh.types.BMFace] = []
    # Bottom cap (CW from +Z -> normal -Z)
    faces.append(bm.faces.new(list(reversed(rings[0]))))
    # Side bands
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        k = len(r0)
        for i in range(k):
            j = (i + 1) % k
            faces.append(bm.faces.new([r0[i], r0[j], r1[j], r1[i]]))
    # Top cap (CCW from +Z -> normal +Z)
    faces.append(bm.faces.new(rings[-1]))

    _tag_shell(faces, uv_layer, col_layer, mat_idx, ao_lo=ao_lo, ao_hi=ao_hi, uv_scale=uv_scale)
    return faces


def add_chamfered_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    ch_xy: float = 0.05,
    ch_top: float = 0.03,
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = 0.34,
) -> list[bmesh.types.BMFace]:
    return add_chamfered_frustum(
        bm, uv_layer, col_layer,
        x0, x1, y0, y1,
        x0, x1, y0, y1,
        z0, z1,
        ch_xy=ch_xy, ch_top=ch_top,
        mat_idx=mat_idx, ao_lo=ao_lo, ao_hi=ao_hi, uv_scale=uv_scale,
    )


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
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = 0.34,
) -> list[bmesh.types.BMFace]:
    v = [
        bm.verts.new((x0, y0, z0)),
        bm.verts.new((x1, y0, z0)),
        bm.verts.new((x1, y1, z0)),
        bm.verts.new((x0, y1, z0)),
        bm.verts.new((x0, y0, z1)),
        bm.verts.new((x1, y0, z1)),
        bm.verts.new((x1, y1, z1)),
        bm.verts.new((x0, y1, z1)),
    ]
    fidx = [
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
        (1, 2, 6, 5),
    ]
    faces = [bm.faces.new([v[i] for i in fi]) for fi in fidx]
    _tag_shell(faces, uv_layer, col_layer, mat_idx, ao_lo=ao_lo, ao_hi=ao_hi, uv_scale=uv_scale)
    return faces


def add_sloped_alfarda(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y_back: float,
    y_front: float,
    z_bot: float,
    z_top_back: float,
    z_top_front: float,
    bevel: float = 0.045,
    mat_idx: int = MAT_SUN,
    ao_lo: float = 0.66,
    ao_hi: float = 0.97,
) -> list[bmesh.types.BMFace]:
    """Solid closed beveled balustrade / alfarda wall extending down to z_bot."""
    bv = min(bevel, (x1 - x0) * 0.25)
    # 6-point cross-section extruded along Y (back -> front): beveled top cap
    def _sec(y: float, zt: float) -> list[bmesh.types.BMVert]:
        return [
            bm.verts.new((x0, y, z_bot)),
            bm.verts.new((x1, y, z_bot)),
            bm.verts.new((x1, y, zt - bv)),
            bm.verts.new((x1 - bv, y, zt)),
            bm.verts.new((x0 + bv, y, zt)),
            bm.verts.new((x0, y, zt - bv)),
        ]

    rb = _sec(y_back, z_top_back)
    rf = _sec(y_front, z_top_front)
    faces: list[bmesh.types.BMFace] = []
    # Back cap (-Y) and front cap (+Y)
    faces.append(bm.faces.new(rb))
    faces.append(bm.faces.new(list(reversed(rf))))
    k = len(rb)
    for i in range(k):
        j = (i + 1) % k
        faces.append(bm.faces.new([rb[j], rb[i], rf[i], rf[j]]))
    _tag_shell(faces, uv_layer, col_layer, mat_idx, ao_lo=ao_lo, ao_hi=ao_hi)
    return faces


def add_moss_cushion(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: tuple[float, float, float],
    radii: tuple[float, float, float],
    seed: int = 1,
    yaw: float = 0.0,
) -> list[bmesh.types.BMFace]:
    """Smooth-shaded organic matte moss pillow draped over a stone ledge."""
    sub = bmesh.new()
    bmesh.ops.create_icosphere(sub, subdivisions=2, radius=1.0)
    cx, cy, cz = center
    rx, ry, rz = radii
    ca, sa = math.cos(yaw), math.sin(yaw)

    for v in sub.verts:
        p = v.co
        # Smooth organic cushion profile (flat-bottomed drape, softly lobed top)
        ang = math.atan2(p.y, p.x)
        lobe = (
            1.0
            + 0.14 * math.sin(ang * 3.0 + seed * 1.7)
            + 0.09 * math.cos(ang * 5.0 - seed * 2.3)
        )
        lx = p.x * rx * lobe
        ly = p.y * ry * lobe
        if p.z < 0.0:
            lz = p.z * rz * 0.35  # tuck cleanly into stone shelf without poking underneath
        else:
            bump = 1.0 + 0.12 * math.sin(p.x * 3.1 + seed) * math.cos(p.y * 2.9 - seed * 0.7)
            lz = (p.z ** 0.82) * rz * bump
        wx = cx + lx * ca - ly * sa
        wy = cy + lx * sa + ly * ca
        wz = cz + lz
        v.co = Vector((wx, wy, wz))

    # Copy into main bmesh
    vert_map = {}
    for v in sub.verts:
        vert_map[v.index] = bm.verts.new(v.co)
    faces = []
    for f in sub.faces:
        faces.append(bm.faces.new([vert_map[v.index] for v in f.verts]))
    sub.free()

    _tag_shell(faces, uv_layer, col_layer, MAT_MOSS, ao_lo=0.72, ao_hi=0.98)
    return faces


# ---------------------------------------------------------------------------
# Pass 2 High-Detail Temple Geometry
# ---------------------------------------------------------------------------


def build_temple(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    col = bm.loops.layers.color.new("COLOR_0")

    # Center main stepped pyramid at Y_C = -1.20 so front stair + sub-stairs balance footprint
    yc = -1.20

    # =========================================================================
    # 1. BURIED BATTERED LIMESTONE PLINTH (Z = -2.00 .. +0.52 m)
    # =========================================================================
    # Main heavy bedrock-anchoring foundation plinth (closed bottom cap at Z = -2.00 m)
    add_chamfered_frustum(
        bm, uv, col,
        -5.22, +5.22, yc - 5.22, yc + 5.22,
        -4.78, +4.78, yc - 4.78, yc + 4.78,
        PLINTH_Z0, 0.36,
        ch_xy=0.22, ch_top=0.05,
        mat_idx=MAT_STONE, ao_lo=0.64, ao_hi=0.88,
    )
    # Dressed bevelled plinth coping slab at ground line (Z = 0.36 .. 0.54 m)
    add_chamfered_frustum(
        bm, uv, col,
        -4.88, +4.88, yc - 4.88, yc + 4.88,
        -4.80, +4.80, yc - 4.80, yc + 4.80,
        0.36, 0.54,
        ch_xy=0.20, ch_top=0.045,
        mat_idx=MAT_SUN, ao_lo=0.74, ao_hi=0.96,
    )
    # Four battered corner anchor buttresses extending all the way down to Z = -2.00 m
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx = sx * 4.58
            cy = yc + sy * 4.58
            add_chamfered_frustum(
                bm, uv, col,
                cx - 0.82, cx + 0.82, cy - 0.82, cy + 0.82,
                cx - 0.62, cx + 0.62, cy - 0.62, cy + 0.62,
                PLINTH_Z0, 0.72,
                ch_xy=0.14, ch_top=0.05,
                mat_idx=MAT_STONE, ao_lo=0.65, ao_hi=0.92,
            )

    # =========================================================================
    # 2. THREE STEPPED TALUD-TABLERO PYRAMID TIERS (Z = 0.54 .. 4.40 m)
    # =========================================================================
    # Classic Mesoamerican rhythm: battered apron (talud) + recessed dark frieze
    # + projecting beveled cornice (tablero) + proud corner quoins & weathered stones
    tiers = [
        # (z0, z1, bot_hw, top_hw, talud_frac, cornice_h, cornice_pad)
        (0.54, 1.84, 4.48, 4.18, 0.56, 0.22, 0.13),
        (1.84, 3.12, 3.68, 3.42, 0.56, 0.21, 0.12),
        (3.12, 4.40, 2.90, 2.66, 0.56, 0.21, 0.12),
    ]
    for ti, (z0, z1, bhw, thw, tf, ch, cpad) in enumerate(tiers):
        h = z1 - z0
        z_talud = z0 + h * tf
        z_corn = z1 - ch
        mhw = bhw + (thw - bhw) * tf

        # Lower battered talud apron
        add_chamfered_frustum(
            bm, uv, col,
            -bhw, +bhw, yc - bhw, yc + bhw,
            -mhw, +mhw, yc - mhw, yc + mhw,
            z0, z_talud,
            ch_xy=0.16, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.69 + ti * 0.03, ao_hi=0.93 + ti * 0.02,
        )
        # Recessed tablero frieze band (catches crisp travel-poster horizontal shadow!)
        f_hw = thw - 0.07
        add_chamfered_frustum(
            bm, uv, col,
            -f_hw, +f_hw, yc - f_hw, yc + f_hw,
            -f_hw, +f_hw, yc - f_hw, yc + f_hw,
            z_talud - 0.02, z_corn + 0.02,
            ch_xy=0.12, ch_top=0.0,
            mat_idx=MAT_DEEP, ao_lo=0.68 + ti * 0.03, ao_hi=0.88 + ti * 0.02,
        )
        # Projecting beveled upper cornice slab
        add_chamfered_frustum(
            bm, uv, col,
            -(thw + cpad), +(thw + cpad), yc - (thw + cpad), yc + (thw + cpad),
            -(thw + cpad * 0.45), +(thw + cpad * 0.45), yc - (thw + cpad * 0.45), yc + (thw + cpad * 0.45),
            z_corn, z1,
            ch_xy=0.15, ch_top=0.045,
            mat_idx=MAT_SUN, ao_lo=0.77 + ti * 0.02, ao_hi=0.99,
        )

        # Dressed corner quoin pilasters framing the recessed tablero frieze on all 4 corners
        q_w = 0.42 - ti * 0.04
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                qx = sx * (thw - q_w * 0.45)
                qy = yc + sy * (thw - q_w * 0.45)
                add_chamfered_box(
                    bm, uv, col,
                    qx - q_w * 0.55, qx + q_w * 0.55,
                    qy - q_w * 0.55, qy + q_w * 0.55,
                    z_talud - 0.04, z_corn + 0.04,
                    ch_xy=0.06, ch_top=0.02,
                    mat_idx=MAT_STONE, ao_lo=0.74 + ti * 0.02, ao_hi=0.95,
                )

        # Carved vertical frieze dividers along side (-X, +X) and rear (-Y) tablero bands
        n_div = 3 - (1 if ti == 2 else 0)
        for di in range(n_div):
            t = (di + 1) / (n_div + 1)
            pos = -thw * 0.72 + t * (thw * 1.44)
            # Side dividers (-X, +X)
            for sx in (-1.0, 1.0):
                x_face = sx * (thw - 0.02)
                add_box(
                    bm, uv, col,
                    x_face - 0.09, x_face + 0.09,
                    yc + pos - 0.16, yc + pos + 0.16,
                    z_talud, z_corn + 0.02,
                    mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.93,
                )
            # Rear (-Y) dividers
            y_rear = yc - (thw - 0.02)
            add_box(
                bm, uv, col,
                pos - 0.16, pos + 0.16,
                y_rear - 0.09, y_rear + 0.09,
                z_talud, z_corn + 0.02,
                mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.93,
            )

    # Subtle weathered stepped coping stones resting along terrace edges (asymmetric craft!)
    terrace_stones = [
        (-3.95, yc + 1.30, 1.84, 0.72, 0.44, 0.24),
        (+3.85, yc - 1.90, 1.84, 0.66, 0.48, 0.22),
        (-3.15, yc - 2.35, 3.12, 0.62, 0.42, 0.22),
        (+3.18, yc + 1.65, 3.12, 0.56, 0.40, 0.20),
        (-4.65, yc + 2.85, 0.54, 0.82, 0.52, 0.28),
        (+4.55, yc + 3.10, 0.54, 0.76, 0.46, 0.24),
    ]
    for sx, sy, sz, bw, bd, bh in terrace_stones:
        add_chamfered_box(
            bm, uv, col,
            sx - bw * 0.5, sx + bw * 0.5,
            sy - bd * 0.5, sy + bd * 0.5,
            sz - 0.03, sz + bh,
            ch_xy=0.06, ch_top=0.04,
            mat_idx=MAT_SUN, ao_lo=0.76, ao_hi=0.97,
        )

    # =========================================================================
    # 3. HEROIC SHRINE SANCTUARY (Z = 4.40 .. 7.36 m) WITH CARVED PORTAL
    # =========================================================================
    sh_hw = 2.12
    sh_hd = 1.96
    sh_z0 = 4.40
    pod_z1 = 4.64
    wall_z1 = 6.96
    door_hw = 0.72
    door_z1 = 6.32
    recess_d = 0.68

    # Stepped shrine podium plinth (Z = 4.40 .. 4.64 m)
    add_chamfered_frustum(
        bm, uv, col,
        -(sh_hw + 0.16), +(sh_hw + 0.16), yc - (sh_hd + 0.16), yc + (sh_hd + 0.16),
        -(sh_hw + 0.08), +(sh_hw + 0.08), yc - (sh_hd + 0.08), yc + (sh_hd + 0.08),
        sh_z0, pod_z1,
        ch_xy=0.14, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
    )

    # Solid rear & central sanctuary core behind doorway recess
    add_chamfered_frustum(
        bm, uv, col,
        -sh_hw, +sh_hw, yc - sh_hd, yc + sh_hd - recess_d,
        -sh_hw * 0.94, +sh_hw * 0.94, yc - sh_hd * 0.94, yc + sh_hd - recess_d,
        pod_z1 - 0.02, wall_z1,
        ch_xy=0.14, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.97,
    )

    # Left & right front sanctuary piers framing the deeply recessed doorway
    for sx in (-1.0, 1.0):
        px0 = door_hw if sx > 0 else -sh_hw
        px1 = sh_hw if sx > 0 else -door_hw
        tx0 = door_hw if sx > 0 else -sh_hw * 0.94
        tx1 = sh_hw * 0.94 if sx > 0 else -door_hw
        add_chamfered_frustum(
            bm, uv, col,
            px0, px1, yc + sh_hd - recess_d - 0.06, yc + sh_hd,
            tx0, tx1, yc + sh_hd - recess_d - 0.06, yc + sh_hd * 0.94,
            pod_z1 - 0.02, door_z1 + 0.04,
            ch_xy=0.09, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.96,
        )
        # Stepped inner jamb pilaster framing the sanctum entrance
        jx = sx * (door_hw + 0.14)
        add_chamfered_box(
            bm, uv, col,
            jx - 0.18, jx + 0.18,
            yc + sh_hd - 0.14, yc + sh_hd + 0.12,
            pod_z1 - 0.02, door_z1 + 0.06,
            ch_xy=0.04, ch_top=0.02,
            mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
        )

    # Deep shadowed inner sanctum chamber back & inner threshold step
    add_box(
        bm, uv, col,
        -(door_hw + 0.08), +(door_hw + 0.08),
        yc + sh_hd - recess_d - 0.10, yc + sh_hd - recess_d + 0.06,
        pod_z1 - 0.02, door_z1 + 0.08,
        mat_idx=MAT_SANCTUM, ao_lo=0.66, ao_hi=0.76,
    )
    add_chamfered_box(
        bm, uv, col,
        -(door_hw + 0.24), +(door_hw + 0.24),
        yc + sh_hd - 0.20, yc + sh_hd + 0.34,
        sh_z0, pod_z1 + 0.04,
        ch_xy=0.04, ch_top=0.025,
        mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
    )

    # Triple-tiered monumental carved stone lintel spanning over the shrine portal
    # Lower monolithic lintel beam
    add_chamfered_box(
        bm, uv, col,
        -(door_hw + 0.64), +(door_hw + 0.64),
        yc + sh_hd - recess_d - 0.06, yc + sh_hd + 0.18,
        door_z1, door_z1 + 0.32,
        ch_xy=0.05, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
    )
    # Upper frieze block tying front piers cleanly to tapered shrine walls
    add_chamfered_frustum(
        bm, uv, col,
        -sh_hw * 0.955, +sh_hw * 0.955,
        yc + sh_hd - recess_d - 0.08, yc + sh_hd * 0.96,
        -sh_hw * 0.94, +sh_hw * 0.94,
        yc + sh_hd - recess_d - 0.08, yc + sh_hd * 0.94,
        door_z1 + 0.28, wall_z1,
        ch_xy=0.09, ch_top=0.0,
        mat_idx=MAT_DEEP, ao_lo=0.76, ao_hi=0.94,
    )
    # Sculpted Mesoamerican step-fret relief medallions across the portal lintel!
    for mi in (-2, -1, 0, 1, 2):
        mx = mi * 0.48
        mw = 0.28 if mi == 0 else 0.22
        mh = 0.22 if mi == 0 else 0.17
        add_chamfered_box(
            bm, uv, col,
            mx - mw * 0.5, mx + mw * 0.5,
            yc + sh_hd * 0.90, yc + sh_hd + 0.16,
            door_z1 + 0.34, door_z1 + 0.34 + mh,
            ch_xy=0.03, ch_top=0.02,
            mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.99,
        )

    # Recessed blind-niches on -X, +X, and -Y shrine walls (360-deg architectural interest!)
    for sx in (-1.0, 1.0):
        x_w = sx * (sh_hw * 0.96)
        # Shadowed niche recess panel
        add_box(
            bm, uv, col,
            x_w - 0.08, x_w + 0.08,
            yc - 0.46, yc + 0.32,
            pod_z1 + 0.42, door_z1 - 0.06,
            mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
        )
        # Projecting side niche sill & lintel hood
        add_chamfered_box(
            bm, uv, col,
            x_w - 0.14, x_w + 0.14,
            yc - 0.62, yc + 0.48,
            pod_z1 + 0.26, pod_z1 + 0.44,
            ch_xy=0.03, ch_top=0.02,
            mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.97,
        )
        add_chamfered_box(
            bm, uv, col,
            x_w - 0.16, x_w + 0.16,
            yc - 0.68, yc + 0.54,
            door_z1 - 0.08, door_z1 + 0.16,
            ch_xy=0.03, ch_top=0.025,
            mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
        )

    # Rear (-Y) blind shrine niche + sill + lintel
    y_rw = yc - sh_hd * 0.96
    add_box(
        bm, uv, col,
        -0.52, +0.52,
        y_rw - 0.08, y_rw + 0.08,
        pod_z1 + 0.42, door_z1 - 0.06,
        mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
    )
    add_chamfered_box(
        bm, uv, col,
        -0.70, +0.70,
        y_rw - 0.14, y_rw + 0.14,
        pod_z1 + 0.26, pod_z1 + 0.44,
        ch_xy=0.03, ch_top=0.02,
        mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.97,
    )
    add_chamfered_box(
        bm, uv, col,
        -0.76, +0.76,
        y_rw - 0.16, y_rw + 0.16,
        door_z1 - 0.08, door_z1 + 0.16,
        ch_xy=0.03, ch_top=0.025,
        mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.98,
    )

    # Deep multi-stepped shrine entablature cornice (Z = 6.96 .. 7.42 m)
    add_chamfered_frustum(
        bm, uv, col,
        -2.06, +2.06, yc - 1.92, yc + 2.02,
        -2.26, +2.26, yc - 2.10, yc + 2.22,
        wall_z1, wall_z1 + 0.22,
        ch_xy=0.14, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.96,
    )
    add_chamfered_frustum(
        bm, uv, col,
        -2.30, +2.30, yc - 2.14, yc + 2.26,
        -2.16, +2.16, yc - 2.00, yc + 2.10,
        wall_z1 + 0.22, wall_z1 + 0.46,
        ch_xy=0.14, ch_top=0.05,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )

    # Corbelled stone dentil blocks ringing the underside of the shrine cornice
    dentil_z0, dentil_z1 = wall_z1 - 0.14, wall_z1 + 0.06
    for i in range(7):
        dx = -1.68 + i * 0.56
        for sy in (-1.0, 1.0):
            dy = yc + sy * (sh_hd * 0.96 + (0.08 if sy > 0 else 0.0))
            add_box(
                bm, uv, col,
                dx - 0.11, dx + 0.11,
                dy - 0.14, dy + 0.14,
                dentil_z0, dentil_z1,
                mat_idx=MAT_SUN, ao_lo=0.76, ao_hi=0.95,
            )
    for i in range(6):
        dy = yc - 1.40 + i * 0.56
        for sx in (-1.0, 1.0):
            dx = sx * (sh_hw * 0.96)
            add_box(
                bm, uv, col,
                dx - 0.14, dx + 0.14,
                dy - 0.11, dy + 0.11,
                dentil_z0, dentil_z1,
                mat_idx=MAT_SUN, ao_lo=0.76, ao_hi=0.95,
            )

    # =========================================================================
    # 4. STEPPED CORBELLED ROOFCOMB / CROWN (Z = 7.42 .. 10.95 m)
    # =========================================================================
    # Iconic 4-tier stepped crown with vertical dark niches (front & rear) + beveled caps
    crown_tiers = [
        # (z0, z1, x_hw, y_hd, niche_hw, niche_h)
        (7.42, 8.38, 1.72, 1.54, 0.36, 0.44),
        (8.38, 9.28, 1.34, 1.20, 0.28, 0.40),
        (9.28, 10.12, 0.98, 0.88, 0.20, 0.34),
        (10.12, 10.82, 0.66, 0.60, 0.0, 0.0),
    ]
    for ci, (z0, z1, hw, hd, nhw, nh) in enumerate(crown_tiers):
        # Main battered stone tier body
        add_chamfered_frustum(
            bm, uv, col,
            -hw, +hw, yc - hd, yc + hd,
            -hw * 0.88, +hw * 0.88, yc - hd * 0.88, yc + hd * 0.88,
            z0, z1 - 0.14,
            ch_xy=0.10, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.81 + ci * 0.02, ao_hi=0.98,
        )
        # Projecting beveled capstone moulding on each roofcomb tier
        add_chamfered_frustum(
            bm, uv, col,
            -(hw * 0.92 + 0.06), +(hw * 0.92 + 0.06),
            yc - (hd * 0.92 + 0.06), yc + (hd * 0.92 + 0.06),
            -(hw * 0.88), +(hw * 0.88),
            yc - (hd * 0.88), yc + (hd * 0.88),
            z1 - 0.14, z1,
            ch_xy=0.09, ch_top=0.035,
            mat_idx=MAT_SUN, ao_lo=0.85, ao_hi=0.99,
        )

        # Recessed dark vertical niches on BOTH front (+Y) and rear (-Y) faces
        if nhw > 0.0:
            nz0 = z0 + 0.14
            nz1 = min(z1 - 0.20, nz0 + nh)
            for sy in (-1.0, 1.0):
                ny = yc + sy * (hd * 0.92)
                add_box(
                    bm, uv, col,
                    -nhw, +nhw,
                    ny - 0.09, ny + 0.09,
                    nz0, nz1,
                    mat_idx=MAT_SANCTUM, ao_lo=0.68, ao_hi=0.78,
                )
                # Tiny projecting stone lintel brow over each roofcomb niche
                add_chamfered_box(
                    bm, uv, col,
                    -(nhw + 0.14), +(nhw + 0.14),
                    ny - 0.12, ny + 0.12,
                    nz1 - 0.02, nz1 + 0.10,
                    ch_xy=0.02, ch_top=0.015,
                    mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
                )

    # Weathered stepped crest blocks crowning the apex (Z = 10.82 .. 11.08 m)
    add_chamfered_box(
        bm, uv, col,
        -0.46, +0.46, yc - 0.42, yc + 0.42,
        10.78, 11.02,
        ch_xy=0.06, ch_top=0.04,
        mat_idx=MAT_SUN, ao_lo=0.88, ao_hi=0.99,
    )
    # Slight asymmetric weathered capstone blocks on upper roofcomb shoulders
    add_chamfered_box(
        bm, uv, col,
        -1.56, -1.16, yc - 0.35, yc + 0.45,
        8.36, 8.64,
        ch_xy=0.05, ch_top=0.03,
        mat_idx=MAT_STONE, ao_lo=0.82, ao_hi=0.97,
    )
    add_chamfered_box(
        bm, uv, col,
        +0.88, +1.22, yc - 0.42, yc + 0.30,
        9.26, 9.52,
        ch_xy=0.05, ch_top=0.03,
        mat_idx=MAT_STONE, ao_lo=0.84, ao_hi=0.98,
    )

    # =========================================================================
    # 5. MONUMENTAL FRONT STAIRCASE & BURIED SUB-STAIRS (Z = 4.40 -> -2.00 m)
    # =========================================================================
    # ONE constant heroic stair pitch: riser = 0.22 m, tread = 0.27 m (~39.2 deg)
    # Continues cleanly below Z = 0.00 m down to Z = -2.00 m so downhill terrain
    # slices across real steps — never a sheer wall drop!
    riser = 0.22
    tread = 0.27
    stair_hw = 1.38
    bal_w = 0.42
    y_top_edge = yc + 2.74  # aligns cleanly with Tier 3 front cornice

    # Solid top landing threshold tying stair into Tier 3 & shrine podium (raised +0.025 m above
    # Tier 3 Z=4.40 top so zero coplanar z-fighting occurs across the landing!)
    add_chamfered_box(
        bm, uv, col,
        -(stair_hw + bal_w), +(stair_hw + bal_w),
        yc + 1.90, y_top_edge + 0.02,
        PLINTH_Z0, 4.425,
        ch_xy=0.04, ch_top=0.015,
        mat_idx=MAT_SUN, ao_lo=0.68, ao_hi=0.97,
    )

    n_steps = int(round((4.40 - PLINTH_Z0) / riser))  # 29 steps (20 above ground, 9 sub-stairs)
    y_cur = y_top_edge
    z_cur = 4.40
    for i in range(n_steps):
        z_step_top = z_cur - riser
        if i == n_steps - 1:
            z_step_top = max(PLINTH_Z0 + 0.14, z_step_top)
        y_next = y_cur + tread
        # Solid closed step riser-block anchored all the way to PLINTH_Z0
        add_box(
            bm, uv, col,
            -stair_hw, +stair_hw,
            y_cur - 0.04, y_next,
            PLINTH_Z0, z_step_top - 0.055,
            mat_idx=MAT_STONE, ao_lo=0.66, ao_hi=0.94,
        )
        # Beveled projecting step tread nosing slab (catches sunlit horizontal stripes!)
        add_chamfered_box(
            bm, uv, col,
            -(stair_hw + 0.01), +(stair_hw + 0.01),
            y_cur - 0.04, y_next + 0.025,
            z_step_top - 0.06, z_step_top,
            ch_xy=0.025, ch_top=0.018,
            mat_idx=MAT_SUN if (i % 2 == 0) else MAT_STONE,
            ao_lo=0.72, ao_hi=0.98,
        )
        y_cur = y_next
        z_cur = z_step_top

    y_stair_end = y_cur

    # Sculpted Mesoamerican alfarda balustrades / cheek walls flanking entire stair down to Z = -2.00 m
    for sx in (-1.0, 1.0):
        bx0 = stair_hw if sx > 0 else -(stair_hw + bal_w)
        bx1 = (stair_hw + bal_w) if sx > 0 else -stair_hw

        # Continuous sloped beveled cheek wall down to buried base plane
        add_sloped_alfarda(
            bm, uv, col,
            bx0, bx1,
            y_top_edge - 0.16, y_stair_end + 0.18,
            PLINTH_Z0,
            4.64,              # crisp height above top landing (clear of doorway!)
            PLINTH_Z0 + 0.30,  # solid buried toe
            bevel=0.05,
            mat_idx=MAT_SUN, ao_lo=0.68, ao_hi=0.98,
        )

        # Classic Mesoamerican vertical alfarda end-cap dice blocks at top, mid, & ground datum
        # Top cap block (flanking shrine terrace entrance)
        add_chamfered_box(
            bm, uv, col,
            bx0 - 0.05, bx1 + 0.05,
            y_top_edge - 0.56, y_top_edge + 0.04,
            4.38, 4.92,
            ch_xy=0.06, ch_top=0.04,
            mat_idx=MAT_SUN, ao_lo=0.80, ao_hi=0.99,
        )
        # Mid-stair stepped pedestal pier (at Tier 1/2 junction)
        y_mid = y_top_edge + 10.5 * tread
        z_mid = 4.40 - 10.5 * riser
        add_chamfered_box(
            bm, uv, col,
            bx0 - 0.05, bx1 + 0.05,
            y_mid - 0.34, y_mid + 0.34,
            PLINTH_Z0, z_mid + 0.68,
            ch_xy=0.06, ch_top=0.04,
            mat_idx=MAT_STONE, ao_lo=0.70, ao_hi=0.96,
        )
        # Ground-datum monumental flank pier (at Z = 0.00 m, grounded down to Z = -2.00 m)
        y_gnd = y_top_edge + 19.5 * tread
        add_chamfered_box(
            bm, uv, col,
            bx0 - 0.08, bx1 + 0.08,
            y_gnd - 0.38, y_gnd + 0.38,
            PLINTH_Z0, 0.96,
            ch_xy=0.07, ch_top=0.045,
            mat_idx=MAT_SUN, ao_lo=0.68, ao_hi=0.97,
        )
        # Carved capstone crown on the ground-datum pier
        add_chamfered_box(
            bm, uv, col,
            bx0 - 0.13, bx1 + 0.13,
            y_gnd - 0.44, y_gnd + 0.44,
            0.94, 1.16,
            ch_xy=0.06, ch_top=0.04,
            mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.99,
        )

    # =========================================================================
    # 6. SCULPTED MATTE RAINFOREST MOSS CUSHIONS ON TERRACE SHELVES & PLINTH
    # =========================================================================
    # Restrained organic moss pillows echoing `concept-jungle-day.jpg`
    moss_specs = [
        # (center_xyz, radii_xyz, seed, yaw)
        # Lower plinth & Tier 1 terrace shelves
        ((-4.30, yc + 3.45, 0.56), (0.86, 0.58, 0.24), 11, 0.35),
        ((-3.55, yc + 4.15, 0.56), (0.72, 0.48, 0.20), 17, -0.25),
        ((+4.20, yc + 3.60, 0.56), (0.82, 0.55, 0.22), 23, -0.40),
        ((-4.40, yc - 2.90, 0.56), (0.90, 0.62, 0.25), 29, 0.60),
        ((+4.35, yc - 3.30, 0.56), (0.84, 0.54, 0.23), 31, -0.50),
        # Tier 1 top terrace (Z = 1.84 m)
        ((-3.78, yc + 2.80, 1.86), (0.68, 0.46, 0.20), 37, 0.20),
        ((+3.72, yc + 2.55, 1.86), (0.74, 0.48, 0.21), 41, -0.30),
        ((-3.65, yc - 3.25, 1.86), (0.78, 0.50, 0.22), 43, 0.55),
        ((+3.40, yc - 3.45, 1.86), (0.70, 0.46, 0.19), 47, -0.20),
        # Tier 2 top terrace (Z = 3.12 m)
        ((-3.05, yc + 2.35, 3.14), (0.60, 0.40, 0.18), 53, 0.40),
        ((+3.02, yc - 2.40, 3.14), (0.64, 0.42, 0.18), 59, -0.45),
        ((-2.80, yc - 2.60, 3.14), (0.58, 0.38, 0.17), 61, 0.15),
        # Upper terrace & balustrade pockets (Z = 4.40 m & mid stair)
        ((-2.35, yc + 1.95, 4.42), (0.48, 0.34, 0.15), 67, 0.25),
        ((+2.32, yc - 1.85, 4.42), (0.52, 0.36, 0.16), 71, -0.35),
        ((-1.95, yc + 4.85, 2.38), (0.44, 0.48, 0.18), 73, 0.10),
        ((+1.98, yc + 5.95, 1.25), (0.46, 0.42, 0.18), 79, -0.15),
        # Subtle high moss tuft tucked snugly onto shrine cornice terrace shelf
        ((-1.72, yc + 1.56, 7.42), (0.40, 0.30, 0.14), 83, 0.30),
        ((+1.66, yc - 1.48, 7.42), (0.38, 0.28, 0.13), 89, -0.40),
    ]
    for ctr, rad, seed, yaw in moss_specs:
        add_moss_cushion(bm, uv, col, ctr, rad, seed=seed, yaw=yaw)

    # =========================================================================
    # Finalize mesh: default smooth shading + selective 42 deg EDGE_SPLIT
    # =========================================================================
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

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(SHARP_ANGLE_DEG)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


# ---------------------------------------------------------------------------
# glTF Export & Strict Verification
# ---------------------------------------------------------------------------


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

    allowed_files = [STONE_TEX_NAME, MOSS_TEX_NAME]
    old_images = doc.get("images", [])
    dedup_images: list[dict] = []
    uri_to_new: dict[str, int] = {}
    old_to_new: dict[int, int] = {}

    for old_i, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in allowed_files:
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(f"Unexpected exported image: {img}")
        target_uri = f"../textures/{chosen}"
        if target_uri not in uri_to_new:
            uri_to_new[target_uri] = len(dedup_images)
            dedup_images.append({"name": chosen, "uri": target_uri})
        old_to_new[old_i] = uri_to_new[target_uri]

    doc["images"] = dedup_images
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: thex for name, _, thex in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            thex = def_by_name[mname]
            pbr["baseColorFactor"] = (
                list(hex_lin_rgba(thex)) if thex is not None else [1.0, 1.0, 1.0, 1.0]
            )
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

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

    allowed_uris = {f"../textures/{STONE_TEX_NAME}", f"../textures/{MOSS_TEX_NAME}"}
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(uris) == len(set(uris)), f"duplicate image URIs: {uris}"
    for u in uris:
        assert u in allowed_uris, f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    for fname in os.listdir(MODELS_DIR):
        if fname.lower().endswith(".png"):
            raise AssertionError(f"stray texture file in models/: {fname}")

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r_xz = 0.0
    total_tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    normal_mismatches = 0
    all_tris = []

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs
            assert "COLOR_0" in attrs
            assert "COLOR_1" not in attrs
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            nrm = _read_accessor(doc, blob, attrs["NORMAL"])
            idx = _read_accessor(doc, blob, prim["indices"])
            total_tris += len(idx) // 3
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
                if fn[0] * navg[0] + fn[1] * navg[1] + fn[2] * navg[2] < 0.0:
                    normal_mismatches += 1
                all_tris.append((p0, p1, p2))
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
                max_r_xz = max(max_r_xz, math.hypot(p[0], p[2]))
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])
                max_c0 = max(max_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"
    assert 2000 <= total_tris <= 8000, f"triangle budget violated: {total_tris} not in [2000, 8000]"

    def _vkey(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2) in enumerate(all_tris):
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
            p0, p1, p2 = all_tris[cti]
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
    assert inverted_shells == 0, f"inverted shells: {inverted_shells}"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r_xz,
        "tris": total_tris,
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(uris),
    }


# ---------------------------------------------------------------------------
# Pass 2 4-Panel Verification Preview (1280x800: Front, Detail, Rear, Slope)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam: bpy.types.Object, loc: tuple[float, float, float], tgt: tuple[float, float, float], lens: float) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(tgt) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 250.0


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

    out_img = bpy.data.images.new("_temple_final_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def render_final_preview(obj: bpy.types.Object) -> str:
    """4-panel Cycles verification sheet (24 samples, 640x400 x 4 -> 1280x800):
    1) Top-Left:     Front-Left 3/4 (+Y grand stair, talud-tablero tiers, shrine portal)
    2) Top-Right:    Hero close-up (carved step-fret lintel, dentils, roofcomb niches, moss)
    3) Bottom-Left:  Rear-Right 3/4 (-Y rear blind niche, corner quoins, stepped tiers)
    4) Bottom-Right: Downhill slope grounding test (front stair facing downhill along +Y,
                     showing buried -2.0 m plinth and continuous sub-stairs meeting terrain!)
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.04

    world = scene.world or bpy.data.worlds.new("JungleTempleWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB4DCCB)  # Jungle sky horizon
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x2B748C)  # Jungle sky zenith
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.90
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_d = bpy.data.lights.new("JungleSun", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.96, 0.88)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("JungleSun", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("JungleFill", type="SUN")
    fill_d.energy = 0.95
    fill_d.color = (0.70, 0.88, 0.86)  # Cool humid teal shadow fill (#254A54 family)
    fill_o = bpy.data.objects.new("JungleFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.55, 0.50, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()

    # Flat forest floor loam plane at Z = 0.00 m
    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground"
    ground.data.materials.append(_make_flat_mat("_JungleLoam", hex_lin_rgba(0x2F5934)))

    # Downhill tropical laterite/loam slope pitched downhill toward +Y (front stair downhill!)
    # At 18 deg across the 9 m half-footprint, terrain drops to Z = -1.95 m cleanly at the stair toe!
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope_slab = bpy.context.active_object
    slope_slab.name = "_preview_downhill_slope"
    ang_s = math.radians(-16.0)  # rotated around X so +Y drops downhill!
    slab_thick = 12.0
    slope_slab.scale = (48.0, 48.0, slab_thick)
    slope_slab.rotation_euler = (ang_s, 0.0, 0.0)
    # Shift along local -Z normal so top surface passes through (0, +2.0, -0.35) showing buried plinth + sub-stairs
    ny = math.sin(ang_s)
    nz = math.cos(ang_s)
    slope_slab.location = (
        0.0,
        2.0 - ny * slab_thick * 0.5,
        -0.35 - nz * slab_thick * 0.5,
    )
    slope_slab.data.materials.append(_make_flat_mat("_JungleLaterite", hex_lin_rgba(0x8A6044)))
    slope_slab.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    scene.render.resolution_x = pw
    scene.render.resolution_y = ph
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_final_{i}.png") for i in range(4)]

    views = [
        # Panel 0 (Top-Left): Front-Left 3/4 (+Y staircase & shrine)
        ((-15.0, +20.0, 6.8), (0.0, 0.3, 4.8), 33.0, False),
        # Panel 1 (Top-Right): Close-up 3/4 on carved portal, lintel fret, dentils, full roofcomb & moss
        ((+9.4, +12.4, 8.2), (0.0, -0.4, 7.1), 40.0, False),
        # Panel 2 (Bottom-Left): Rear-Right 3/4 (-Y rear elevation)
        ((+15.0, -19.5, 7.2), (0.0, -1.2, 4.9), 33.0, False),
        # Panel 3 (Bottom-Right): Downhill slope grounding check (+Y stair plunging into slope!)
        ((+15.5, +19.5, 3.8), (0.0, 1.5, 3.4), 31.0, True),
    ]

    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render = is_slope
        slope_slab.hide_render = not is_slope
        if idx == 2:
            sun_o.rotation_euler = Vector((0.52, 0.62, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((-0.56, -0.52, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in (ground, slope_slab, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    stone_path = os.path.join(TEX_DIR, STONE_TEX_NAME)
    moss_path = os.path.join(TEX_DIR, MOSS_TEX_NAME)
    generate_stone_ruin_carved(stone_path)
    mats = make_materials(stone_path, moss_path)
    obj = build_temple(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print(f"=== {ASSET_ID} Pass 2 High-Detail Summary ===")
    print(f"Texture:         {stone_path}")
    print(f"glTF:            {gltf_path}")
    print(f"Preview:         {preview_path}")
    print(f"Textures ({len(stats['textures'])}):    {', '.join(stats['textures'])}")
    print(f"Facing:          Blender +Y -> glTF -Z (front stair & shrine doorway face +Y / glTF -Z)")
    print(f"AABB min (glTF): X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF): X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(f"Size (glTF):     W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried depth:    glTF Y = {mn[1]:.3f} m (plinth + sub-stairs to -2.00 m)")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Triangles:       {stats['tris']} (target 2,000-8,000)")
    print(f"Closed shells:   {stats['closed_shells']} (inverted={stats['inverted_shells']}, mismatches={stats['normal_mismatches']})")
    print(f"Materials:       {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"COLOR_0 lin:     [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}] (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
