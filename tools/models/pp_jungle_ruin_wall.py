# SPDX-License-Identifier: CC0-1.0
"""Modular Carved Mossy-Limestone Jungle Ruin Wall (`pp_jungle_ruin_wall`).

Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/courses/jungle-kit.md`, `docs/blender-assets.md`).
Designed as the direct architectural companion to `pp_jungle_ruin_temple`,
`pp_jungle_ruin_pillar`, and `pp_jungle_ruin_arch` to line the Temple Road
and frame sprawling Mayan/Angkor courtyard plazas on Welcome to the Jungle.

Reuses read-only (never overwrites):
- `godot/assets/penguin-pass/textures/stone_ruin_carved.png` (weathered carved
  limestone ashlar centered on `#8C856F`, authored by `pp_jungle_ruin_temple`).
- `godot/assets/penguin-pass/textures/jungle_foliage.png` (matte rainforest
  moss cushions & compact opaque tropical foliage tufts).
- `godot/assets/penguin-pass/textures/jungle_bark.png` (gnarled strangler-fig
  roots clasping over the broken parapet and plunging into the slope).
- `godot/assets/penguin-pass/textures/undergrowth_matte.png` (restrained
  terracotta `#D96B43` tropical blossom/bromeliad accents tucked in crest moss).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Runs along Blender `X` (`[-4.00, +4.00]` m nominal modular span, `~8.0 m`
  long, `~1.35 m` main wall thickness).
- Both front (`+Y`, exports to glTF `-Z`) and rear (`-Y`, exports to glTF `+Z`)
  faces carry full talud-tablero battered masonry courses, recessed carved
  glyph/step-fret frieze panels, and projecting beveled cornices so the wall
  reads richly from either side of the Temple Road.
- Anchor pier / stepped stone buttress at the `-X` end (`~3.40 m` tall) with
  carved cornice, dentils, and stepped capstone; dramatic stepped ruin breach
  across the mid-right span (`~2.18–2.82 m` crest); stepped right-end shoulder
  buttress (`~2.92 m`) that tucks naturally into the next module's anchor pier.
- Tumbled mossy carved blocks rest solidly beside the base with deep buried
  roots so nothing floats on steep hillsides.
- Buried battered limestone foundation skirt extends solidly to `Z = -1.60 m`
  with closed bottom caps (`origin_at_base: false`, `lift_m: 0.0`).
- Default smooth shading (`face.smooth = True`) with beveled masonry profiles
  and selective masonry creases via `EDGE_SPLIT` (42 deg).
- Verified for `1,800–4,200` tris, 0 inverted closed shells, 0 non-oriented
  shells, 0 normal mismatches, linear `COLOR_0 >= 0.27`, zero `COLOR_1`,
  OPAQUE matte PBR (`roughnessFactor = 0.96`, `metallicFactor = 0.0`,
  `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_ruin_wall.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
STATS_PATH = os.path.join(ROOT, "target", "pp_jungle_ruin_wall_stats.json")

ASSET_ID = "pp_jungle_ruin_wall"
STONE_TEX_NAME = "stone_ruin_carved.png"
MOSS_TEX_NAME = "jungle_foliage.png"
BARK_TEX_NAME = "jungle_bark.png"
BLOOM_TEX_NAME = "undergrowth_matte.png"

PLINTH_Z0 = -1.60
SHARP_ANGLE_DEG = 42.0
UV_SCALE = 0.36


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
# Materials — exact visual match with pp_jungle_ruin_temple & pp_jungle_ruin_pillar
# plus shared jungle bark & restrained terracotta bloom accent
# ---------------------------------------------------------------------------

# (material_name, shared_texture_filename, linear_rgba_tint_or_None)
MATERIAL_DEFS: list[tuple[str, str, tuple[float, float, float, float] | None]] = [
    ("RuinStone", STONE_TEX_NAME, None),                                # 0: main limestone ashlar (#8C856F)
    ("RuinStoneSun", STONE_TEX_NAME, hex_lin_rgba(0xF5EFE0)),           # 1: sunlit cornices, carved reliefs, caps
    ("RuinStoneDeep", STONE_TEX_NAME, hex_lin_rgba(0xC8C0AA)),          # 2: recessed talud-tablero bands & friezes
    ("RuinSanctum", STONE_TEX_NAME, hex_lin_rgba(0x5E5B4F)),            # 3: deep shadowed carved glyph recesses
    ("RuinMoss", MOSS_TEX_NAME, hex_lin_rgba(0xB8CC8A)),                # 4: sculpted matte rainforest moss & foliage
    ("RuinRootBark", BARK_TEX_NAME, None),                              # 5: gnarled strangler-fig roots
    ("RuinBloomTerracotta", BLOOM_TEX_NAME, (0.9350, 0.3810, 0.1070, 1.0)),  # 6: restrained #D96B43 tropical bloom
]
MAT_STONE = 0
MAT_SUN = 1
MAT_DEEP = 2
MAT_SANCTUM = 3
MAT_MOSS = 4
MAT_BARK = 5
MAT_BLOOM = 6


def make_materials() -> list[bpy.types.Material]:
    tex_files = (STONE_TEX_NAME, MOSS_TEX_NAME, BARK_TEX_NAME, BLOOM_TEX_NAME)
    imgs = {}
    for fname in tex_files:
        fpath = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(fpath), f"Missing read-only shared texture: {fpath}"
        im = bpy.data.images.load(fpath, check_existing=True)
        im.name = fname
        im.colorspace_settings.name = "sRGB"
        imgs[fname] = im

    mats: list[bpy.types.Material] = []
    for mname, tname, tint_lin in MATERIAL_DEFS:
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

        if tint_lin is not None:
            mix_t = nt.nodes.new("ShaderNodeMix")
            mix_t.data_type = "RGBA"
            mix_t.blend_type = "MULTIPLY"
            mix_t.inputs["Factor"].default_value = 1.0
            mix_t.inputs["B"].default_value = tint_lin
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
    z_hi: float = 3.45,
    ao_lo: float = 0.68,
    ao_hi: float = 0.99,
    uv_scale: float = UV_SCALE,
    cool_bias: float = 0.0,
    warm_bias: float = 0.0,
    preserve_uvs: bool = False,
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
            if not preserve_uvs:
                if mat_idx == MAT_MOSS:
                    u = 0.5 + 0.32 * math.sin(p.x * 1.4 + p.y * 1.0)
                    v = 0.5 + 0.32 * math.cos(p.y * 1.2 - p.z * 1.5)
                elif mat_idx == MAT_BLOOM:
                    u = 0.5 + 0.25 * math.sin(p.x * 2.1 + p.z * 1.7)
                    v = 0.5 + 0.25 * math.cos(p.y * 2.3 - p.z * 1.4)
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
            elif mat_idx == MAT_BLOOM:
                up = clamp01((n.z + 0.40) / 1.40)
                bv = ao_lo + (ao_hi - ao_lo) * (0.40 + 0.60 * up)
                loop[col_layer] = ao_col(bv, cool=0.18 * (1.0 - up), warm=0.55 * up)
            elif mat_idx == MAT_BARK:
                tz = clamp01((p.z - z_lo) / span)
                up = clamp01((n.z + 0.45) / 1.45)
                bv = ao_lo + (ao_hi - ao_lo) * (0.30 + 0.45 * tz + 0.25 * up)
                loop[col_layer] = ao_col(
                    bv,
                    cool=0.50 * (1.0 - tz) + 0.28 * max(0.0, -n.z),
                    warm=0.38 * up,
                )
            else:
                tz = clamp01((p.z - z_lo) / span)
                base_v = ao_lo + (ao_hi - ao_lo) * (0.28 + 0.72 * tz)
                up_boost = 0.05 * max(0.0, n.z)
                down_drop = 0.08 * max(0.0, -n.z)
                cool = cool_bias + 0.52 * clamp01(1.0 - tz * 1.15) + 0.36 * max(0.0, -n.z)
                warm = warm_bias + 0.52 * max(0.0, n.z) * (0.35 + 0.65 * tz) + 0.14 * abs(n.y)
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
    c = min(ch, (x1 - x0) * 0.28, (y1 - y0) * 0.28)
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
    ch_xy: float = 0.08,
    ch_top: float = 0.035,
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = UV_SCALE,
) -> list[bmesh.types.BMFace]:
    """Closed outward-wound chamfered stone tier with optional beveled top lip."""
    rings: list[list[bmesh.types.BMVert]] = [_make_oct_ring(bm, bx0, bx1, by0, by1, z0, ch_xy)]
    if ch_top > 1e-4 and (z1 - z0) > ch_top * 2.4:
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
                max(0.015, ch_xy - ch_top * 0.4),
            )
        )
    else:
        rings.append(_make_oct_ring(bm, tx0, tx1, ty0, ty1, z1, ch_xy))

    faces: list[bmesh.types.BMFace] = [bm.faces.new(list(reversed(rings[0])))]
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        k = len(r0)
        for i in range(k):
            j = (i + 1) % k
            faces.append(bm.faces.new([r0[i], r0[j], r1[j], r1[i]]))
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
    ch_xy: float = 0.04,
    ch_top: float = 0.025,
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.68,
    ao_hi: float = 0.98,
    uv_scale: float = UV_SCALE,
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
    uv_scale: float = UV_SCALE,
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


def add_tilted_ashlar_block(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    rot_deg: tuple[float, float, float],
    ch_xy: float = 0.055,
    ch_top: float = 0.035,
    mat_idx: int = MAT_STONE,
    ao_lo: float = 0.70,
    ao_hi: float = 0.97,
    buried_tail_z: float | None = None,
) -> list[bmesh.types.BMFace]:
    """Closed chamfered carved block with deterministic tilt; optional buried earth-anchor skirt."""
    sx, sy, sz = size
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    sub = bmesh.new()
    s_uv = sub.loops.layers.uv.verify()
    s_col = sub.loops.layers.color.new("COLOR_0")
    add_chamfered_box(
        sub, s_uv, s_col,
        -hx, +hx, -hy, +hy, -hz, +hz,
        ch_xy=ch_xy, ch_top=ch_top,
        mat_idx=mat_idx, ao_lo=ao_lo, ao_hi=ao_hi,
    )
    rot_m = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix().to_4x4()
    trans_m = Matrix.Translation(Vector(center))
    xform = trans_m @ rot_m
    for v in sub.verts:
        v.co = xform @ v.co

    vmap = {v: bm.verts.new(v.co) for v in sub.verts}
    faces = [bm.faces.new([vmap[v] for v in f.verts]) for f in sub.faces]
    sub.free()
    _tag_shell(faces, uv_layer, col_layer, mat_idx, ao_lo=ao_lo, ao_hi=ao_hi)

    # Optional buried bedrock/masonry sub-pedestal directly beneath tumbled base blocks
    # so they sit organically half-sunk on flat ground and NEVER float on 35-degree slopes!
    if buried_tail_z is not None:
        cx, cy, cz = center
        yaw_m = Euler((0.0, 0.0, math.radians(rot_deg[2])), "XYZ").to_matrix().to_4x4()
        top_z = min(cz + hz * 0.15, 0.14)
        b_hx, b_hy = hx * 0.95, hy * 0.95
        t_hx, t_hy = hx * 0.88, hy * 0.88
        local_pts = [
            (-b_hx, -b_hy, buried_tail_z),
            (+b_hx, -b_hy, buried_tail_z),
            (+b_hx, +b_hy, buried_tail_z),
            (-b_hx, +b_hy, buried_tail_z),
            (-t_hx, -t_hy, top_z),
            (+t_hx, -t_hy, top_z),
            (+t_hx, +t_hy, top_z),
            (-t_hx, +t_hy, top_z),
        ]
        t_b = Matrix.Translation(Vector((cx, cy, 0.0))) @ yaw_m
        bv = []
        for lx, ly, lz in local_pts:
            p2 = t_b @ Vector((lx, ly, 0.0))
            bv.append(bm.verts.new((p2.x, p2.y, lz)))
        fidx = [
            (0, 3, 2, 1),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (2, 3, 7, 6),
            (3, 0, 4, 7),
            (1, 2, 6, 5),
        ]
        bfaces = [bm.faces.new([bv[i] for i in fi]) for fi in fidx]
        _tag_shell(bfaces, uv_layer, col_layer, MAT_STONE, ao_lo=0.64, ao_hi=0.84)
        faces.extend(bfaces)
    return faces


def add_relief_block_on_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    axis: str,
    sign: float,
    u0: float,
    u1: float,
    z0: float,
    z1: float,
    base_d: float,
    proj: float,
    embed: float = 0.04,
    bevel: float = 0.018,
    mat_idx: int = MAT_SUN,
    ao_lo: float = 0.78,
    ao_hi: float = 0.99,
) -> list[bmesh.types.BMFace]:
    """Add a beveled 3D carved relief block projecting cleanly out from a wall/pier face.

    `axis` is 'Y' (front/rear wall faces at y = sign * base_d) or 'X' (end faces at x = sign * base_d).
    """
    d_in = sign * (base_d - embed)
    d_mid = sign * (base_d + proj - bevel)
    d_out = sign * (base_d + proj)

    bu = min(bevel, (u1 - u0) * 0.25)
    bz = min(bevel, (z1 - z0) * 0.25)

    def _pt(u: float, z: float, d: float) -> tuple[float, float, float]:
        return (u, d, z) if axis == "Y" else (d, u, z)

    r_in = [
        bm.verts.new(_pt(u0, z0, d_in)),
        bm.verts.new(_pt(u1, z0, d_in)),
        bm.verts.new(_pt(u1, z1, d_in)),
        bm.verts.new(_pt(u0, z1, d_in)),
    ]
    r_mid = [
        bm.verts.new(_pt(u0, z0, d_mid)),
        bm.verts.new(_pt(u1, z0, d_mid)),
        bm.verts.new(_pt(u1, z1, d_mid)),
        bm.verts.new(_pt(u0, z1, d_mid)),
    ]
    r_out = [
        bm.verts.new(_pt(u0 + bu, z0 + bz, d_out)),
        bm.verts.new(_pt(u1 - bu, z0 + bz, d_out)),
        bm.verts.new(_pt(u1 - bu, z1 - bz, d_out)),
        bm.verts.new(_pt(u0 + bu, z1 - bz, d_out)),
    ]

    faces: list[bmesh.types.BMFace] = [
        bm.faces.new(list(reversed(r_in))),
        bm.faces.new(r_out),
    ]
    for r0, r1 in ((r_in, r_mid), (r_mid, r_out)):
        for i in range(4):
            j = (i + 1) % 4
            faces.append(bm.faces.new([r0[i], r0[j], r1[j], r1[i]]))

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
        ang = math.atan2(p.y, p.x)
        lobe = (
            1.0
            + 0.14 * math.sin(ang * 3.0 + seed * 1.7)
            + 0.09 * math.cos(ang * 5.0 - seed * 2.3)
        )
        lx = p.x * rx * lobe
        ly = p.y * ry * lobe
        if p.z < 0.0:
            lz = p.z * rz * 0.35
        else:
            bump = 1.0 + 0.12 * math.sin(p.x * 3.1 + seed) * math.cos(p.y * 2.9 - seed * 0.7)
            lz = (p.z ** 0.82) * rz * bump
        wx = cx + lx * ca - ly * sa
        wy = cy + lx * sa + ly * ca
        wz = cz + lz
        v.co = Vector((wx, wy, wz))

    vert_map = {v.index: bm.verts.new(v.co) for v in sub.verts}
    faces = [bm.faces.new([vert_map[v.index] for v in f.verts]) for f in sub.faces]
    sub.free()

    _tag_shell(faces, uv_layer, col_layer, MAT_MOSS, ao_lo=0.72, ao_hi=0.98)
    return faces


def add_strangler_root(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[tuple[float, float, float, float]],
    sides: int = 10,
    seed: int = 1,
) -> list[bmesh.types.BMFace]:
    """Closed smooth-shaded fluted strangler-fig root tube clasping over stone masonry.

    `points`: sequence of `(x, y, z, radius)` along the root centerline.
    Uses `sides=10` (36 deg dihedral < 42 deg EDGE_SPLIT) so the bark tube stays
    velvety smooth-shaded with continuous longitudinal bark UVs!
    """
    pts = [Vector((p[0], p[1], p[2])) for p in points]
    rads = [p[3] for p in points]
    n_pts = len(pts)
    assert n_pts >= 2

    # Parallel-transport orthonormal frames to avoid twist kinks
    tangents: list[Vector] = []
    for i in range(n_pts):
        if i == 0:
            t = (pts[1] - pts[0]).normalized()
        elif i == n_pts - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t = (pts[i + 1] - pts[i - 1]).normalized()
        tangents.append(t)

    ref = Vector((0.0, 0.0, 1.0)) if abs(tangents[0].z) < 0.85 else Vector((1.0, 0.0, 0.0))
    u_vec = tangents[0].cross(ref).normalized()
    v_vec = tangents[0].cross(u_vec).normalized()
    frames = [(u_vec, v_vec)]
    for i in range(1, n_pts):
        t = tangents[i]
        # Project previous u onto plane orthogonal to new tangent
        u_next = u_vec - t * u_vec.dot(t)
        if u_next.length < 1e-5:
            ref2 = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.85 else Vector((1.0, 0.0, 0.0))
            u_next = t.cross(ref2)
        u_vec = u_next.normalized()
        v_vec = t.cross(u_vec).normalized()
        frames.append((u_vec, v_vec))

    # Compute cumulative arc length for seamless bark V coordinate
    arc = [0.0]
    for i in range(1, n_pts):
        arc.append(arc[-1] + (pts[i] - pts[i - 1]).length)

    rings: list[list[bmesh.types.BMVert]] = []
    for i in range(n_pts):
        c = pts[i]
        r = rads[i]
        uv_u, uv_v = frames[i]
        ring = []
        for s in range(sides):
            ang = (s / sides) * math.tau
            # Gentle gnarled organic fluting (never sharp polygon spikes)
            flute = 1.0 + 0.12 * math.sin(ang * 3.0 + arc[i] * 1.6 + seed * 1.3)
            # Slightly flatten toward wall-hugging oval cross-section
            rx = r * flute * 1.12
            ry = r * flute * 0.88
            pos = c + uv_u * (math.cos(ang) * rx) + uv_v * (math.sin(ang) * ry)
            ring.append(bm.verts.new(pos))
        rings.append(ring)

    # Tapered closed end tips (adds watertight closure with smooth cap)
    tip0 = bm.verts.new(pts[0] - tangents[0] * (rads[0] * 0.55))
    tip1 = bm.verts.new(pts[-1] + tangents[-1] * (rads[-1] * 0.55))

    faces: list[bmesh.types.BMFace] = []
    for s in range(sides):
        sn = (s + 1) % sides
        faces.append(bm.faces.new([tip0, rings[0][sn], rings[0][s]]))
    for i in range(n_pts - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(sides):
            sn = (s + 1) % sides
            faces.append(bm.faces.new([r0[s], r0[sn], r1[sn], r1[s]]))
    for s in range(sides):
        sn = (s + 1) % sides
        faces.append(bm.faces.new([tip1, rings[-1][s], rings[-1][sn]]))

    # Assign continuous cylindrical bark UVs before tagging vertex colours
    vert_uv_lookup: dict[bmesh.types.BMVert, tuple[float, float]] = {}
    vert_uv_lookup[tip0] = (0.5, -0.05)
    vert_uv_lookup[tip1] = (0.5, arc[-1] * 0.85 + 0.05)
    for i, ring in enumerate(rings):
        v_coord = arc[i] * 0.85
        for s, vert in enumerate(ring):
            vert_uv_lookup[vert] = (s / sides, v_coord)

    for f in faces:
        for loop in f.loops:
            u_c, v_c = vert_uv_lookup[loop.vert]
            loop[uv_layer].uv = (u_c, v_c)

    _tag_shell(
        faces, uv_layer, col_layer, MAT_BARK,
        ao_lo=0.68, ao_hi=0.95, preserve_uvs=True,
    )
    return faces


def add_tropical_leaf_tuft(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base: tuple[float, float, float],
    n_blades: int = 5,
    blade_len: float = 0.56,
    blade_w: float = 0.16,
    pitch_deg: float = 34.0,
    seed: int = 1,
    mat_idx: int = MAT_MOSS,
) -> list[bmesh.types.BMFace]:
    """Compact opaque 3D sculpted tropical palm/bromeliad leaf rosette (zero alpha cards!).

    Each blade is a closed 4-sided thick arching 3D prism tapering to a crisp tip
    (3 longitudinal segments -> 20 tris per blade), outward-wound and smooth-shaded.
    """
    bx, by, bz = base
    all_faces: list[bmesh.types.BMFace] = []

    for bi in range(n_blades):
        yaw = (bi / n_blades) * math.tau + seed * 0.73 + 0.22 * math.sin(bi * 2.1 + seed)
        b_len = blade_len * (0.84 + 0.28 * ((bi * 7 + seed * 3) % 5) / 4.0)
        b_w = blade_w * (0.88 + 0.22 * ((bi * 5 + seed) % 3) / 2.0)
        pitch = math.radians(pitch_deg + 14.0 * math.sin(bi * 1.7 + seed))

        dir_xy = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        side_xy = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
        up_z = Vector((0.0, 0.0, 1.0))

        # 3 cross-sections along blade: base -> broad mid-swell -> crisp tip
        # Each ring has 4 vertices (left, top-ridge, right, bottom-keel) -> solid diamond section!
        sec_t = (0.0, 0.44) if mat_idx == MAT_BLOOM else (0.0, 0.36, 0.72)
        sec_w = (0.48 * b_w, 1.00 * b_w) if mat_idx == MAT_BLOOM else (0.45 * b_w, 1.00 * b_w, 0.62 * b_w)
        sec_th = (0.028, 0.024) if mat_idx == MAT_BLOOM else (0.032, 0.028, 0.018)

        def _spine(t: float) -> Vector:
            dist = t * b_len
            # Graceful upward launch then natural tropical outward droop
            rise = math.sin(pitch) * dist - 0.34 * b_len * (t ** 2.15)
            horiz = math.cos(pitch) * dist + 0.14 * b_len * (t ** 1.6)
            return Vector((bx, by, bz)) + dir_xy * horiz + up_z * rise

        rings: list[list[bmesh.types.BMVert]] = []
        for t, w, th in zip(sec_t, sec_w, sec_th):
            c = _spine(t)
            # Slight inward V-trough on upper face + solid keel below
            rings.append([
                bm.verts.new(c - side_xy * w + up_z * (th * 0.25)),
                bm.verts.new(c + up_z * th),
                bm.verts.new(c + side_xy * w + up_z * (th * 0.25)),
                bm.verts.new(c - up_z * th),
            ])
        tip = bm.verts.new(_spine(1.0))
        base_cap = bm.verts.new(_spine(0.0) - dir_xy * 0.03 - up_z * 0.03)

        faces: list[bmesh.types.BMFace] = []
        for s in range(4):
            sn = (s + 1) % 4
            faces.append(bm.faces.new([base_cap, rings[0][sn], rings[0][s]]))
        for ri in range(len(rings) - 1):
            r0, r1 = rings[ri], rings[ri + 1]
            for s in range(4):
                sn = (s + 1) % 4
                faces.append(bm.faces.new([r0[s], r0[sn], r1[sn], r1[s]]))
        for s in range(4):
            sn = (s + 1) % 4
            faces.append(bm.faces.new([tip, rings[-1][s], rings[-1][sn]]))

        _tag_shell(
            faces, uv_layer, col_layer, mat_idx,
            ao_lo=0.72 if mat_idx == MAT_MOSS else 0.78,
            ao_hi=0.99,
        )
        all_faces.extend(faces)
    return all_faces


# ---------------------------------------------------------------------------
# Carved Wall Frieze Helper (symmetric +Y and -Y carved Mayan/Angkor relief!)
# ---------------------------------------------------------------------------


def add_carved_frieze_panel_both_sides(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    z0: float,
    z1: float,
    frieze_hy: float,
    style: str = "cartouche",
) -> None:
    """Carve a shadowed glyph recess + raised step-fret relief on BOTH +Y and -Y wall faces."""
    xm = 0.5 * (x0 + x1)
    zm = 0.5 * (z0 + z1)
    hw = 0.5 * (x1 - x0)
    hh = 0.5 * (z1 - z0)

    for sign in (+1.0, -1.0):
        # Shadowed sanctum recess plate (clean box inset into wall plane)
        y0_s = sign * (frieze_hy - 0.04)
        y1_s = sign * (frieze_hy + 0.024)
        add_box(
            bm, uv_layer, col_layer,
            x0, x1, min(y0_s, y1_s), max(y0_s, y1_s), z0, z1,
            mat_idx=MAT_SANCTUM, ao_lo=0.66, ao_hi=0.76,
        )
        if style == "cartouche":
            # Stepped Mayan sun-cartouche medallion (outer bar + inner raised keystone)
            add_relief_block_on_face(
                bm, uv_layer, col_layer, "Y", sign,
                xm - hw * 0.74, xm + hw * 0.74,
                zm - hh * 0.62, zm + hh * 0.62,
                base_d=frieze_hy, proj=0.068, bevel=0.016,
                mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.96,
            )
            add_relief_block_on_face(
                bm, uv_layer, col_layer, "Y", sign,
                xm - hw * 0.42, xm + hw * 0.42,
                zm - hh * 0.34, zm + hh * 0.34,
                base_d=frieze_hy, proj=0.095, bevel=0.015,
                mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
            )
        else:
            # Twin horizontal Mesoamerican step-fret lintel bars
            add_relief_block_on_face(
                bm, uv_layer, col_layer, "Y", sign,
                xm - hw * 0.78, xm + hw * 0.78,
                zm + hh * 0.10, zm + hh * 0.64,
                base_d=frieze_hy, proj=0.082, bevel=0.016,
                mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.98,
            )
            add_relief_block_on_face(
                bm, uv_layer, col_layer, "Y", sign,
                xm - hw * 0.56, xm + hw * 0.56,
                zm - hh * 0.64, zm - hh * 0.10,
                base_d=frieze_hy, proj=0.074, bevel=0.016,
                mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.96,
            )


# ---------------------------------------------------------------------------
# Main Wall Assembly
# ---------------------------------------------------------------------------


def build_wall(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    col = bm.loops.layers.color.new("COLOR_0")

    # =========================================================================
    # 1. BURIED BATTERED MEGALITHIC FOUNDATION SKIRT (Z = -1.60 .. +0.52 m)
    # =========================================================================
    # Full-span buried battered bedrock foundation along X = [-4.02, +4.00]
    add_chamfered_frustum(
        bm, uv, col,
        -4.02, +4.00, -0.92, +0.92,
        -3.98, +3.98, -0.73, +0.73,
        PLINTH_Z0, 0.34,
        ch_xy=0.10, ch_top=0.035,
        mat_idx=MAT_STONE, ao_lo=0.64, ao_hi=0.88,
    )
    # Two stepped dressed plinth coping slabs across the wall base
    plinth_slabs = [
        (-4.04, -2.44, -0.84, +0.84, 0.32, 0.54, MAT_SUN),   # Pier plinth coping
        (-2.48, +4.02, -0.78, +0.78, 0.32, 0.50, MAT_SUN),   # Main wall plinth coping
    ]
    for x0, x1, y0, y1, z0, z1, m in plinth_slabs:
        add_chamfered_frustum(
            bm, uv, col,
            x0, x1, y0, y1,
            x0 + 0.03, x1 - 0.03, y0 + 0.04, y1 - 0.04,
            z0, z1,
            ch_xy=0.08, ch_top=0.035,
            mat_idx=m, ao_lo=0.72, ao_hi=0.96,
        )

    # =========================================================================
    # 2. HERO LEFT ANCHOR PIER / STEPPED BUTTRESS (X = -4.00 .. -2.54 m, H = 3.40 m)
    # =========================================================================
    px0, px1 = -3.96, -2.56
    pxc = 0.5 * (px0 + px1)  # -3.26 m
    phx = 0.5 * (px1 - px0)  # 0.70 m

    # Four battered anchor pier corner buttresses extending all the way down to Z = -1.60 m
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx = pxc + sx * 0.64
            cy = sy * 0.76
            add_chamfered_frustum(
                bm, uv, col,
                cx - 0.24, cx + 0.24, cy - 0.24, cy + 0.24,
                cx - 0.17, cx + 0.17, cy - 0.17, cy + 0.17,
                PLINTH_Z0, 0.70,
                ch_xy=0.05, ch_top=0.025,
                mat_idx=MAT_STONE, ao_lo=0.65, ao_hi=0.92,
            )

    # Pier lower battered talud pedestal (Z = 0.50 .. 1.18 m)
    add_chamfered_frustum(
        bm, uv, col,
        px0 - 0.05, px1 + 0.05, -0.78, +0.78,
        px0 + 0.02, px1 - 0.02, -0.70, +0.70,
        0.50, 1.18,
        ch_xy=0.09, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.70, ao_hi=0.94,
    )
    # Pier recessed dark tablero band (Z = 1.16 .. 1.88 m)
    add_chamfered_frustum(
        bm, uv, col,
        px0 + 0.08, px1 - 0.08, -0.63, +0.63,
        px0 + 0.08, px1 - 0.08, -0.63, +0.63,
        1.16, 1.88,
        ch_xy=0.07, ch_top=0.0,
        mat_idx=MAT_DEEP, ao_lo=0.68, ao_hi=0.88,
    )
    # Pier 4 corner quoin pilasters framing the lower pier tablero
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            qx = pxc + sx * (phx - 0.12)
            qy = sy * 0.62
            add_chamfered_box(
                bm, uv, col,
                qx - 0.13, qx + 0.13, qy - 0.13, qy + 0.13,
                1.14, 1.90,
                ch_xy=0.03, ch_top=0.0,
                mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.95,
            )
    # Pier lower carved sun-cartouche medallions on +Y, -Y, and outer -X faces
    add_carved_frieze_panel_both_sides(
        bm, uv, col,
        pxc - 0.34, pxc + 0.34, 1.24, 1.80,
        frieze_hy=0.63, style="cartouche",
    )
    # Outer -X face carved panel on anchor pier (reads cleanly at courtyard gateways!)
    add_box(
        bm, uv, col,
        px0 + 0.08 - 0.024, px0 + 0.08 + 0.04,
        -0.36, +0.36, 1.24, 1.80,
        mat_idx=MAT_SANCTUM, ao_lo=0.66, ao_hi=0.76,
    )
    add_relief_block_on_face(
        bm, uv, col, "X", -1.0,
        -0.24, +0.24, 1.36, 1.68,
        base_d=abs(px0 + 0.08), proj=0.082, bevel=0.016,
        mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.98,
    )

    # Pier mid cornice belt (ties cleanly into main wall cornice height Z = 1.88 .. 2.12 m)
    add_chamfered_frustum(
        bm, uv, col,
        px0 - 0.06, px1 + 0.06, -0.78, +0.78,
        px0 - 0.01, px1 + 0.01, -0.72, +0.72,
        1.88, 2.12,
        ch_xy=0.09, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
    )
    # Upper pier shaft (Z = 2.10 .. 2.84 m)
    add_chamfered_frustum(
        bm, uv, col,
        px0 + 0.06, px1 - 0.06, -0.64, +0.64,
        px0 + 0.11, px1 - 0.11, -0.59, +0.59,
        2.10, 2.84,
        ch_xy=0.08, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.76, ao_hi=0.97,
    )
    # Upper pier recessed glyph cartouches on +Y, -Y, and -X
    add_carved_frieze_panel_both_sides(
        bm, uv, col,
        pxc - 0.34, pxc + 0.34, 2.22, 2.74,
        frieze_hy=0.61, style="fret",
    )
    # Recessed necking shadow collar (Z = 2.82 .. 2.98 m)
    add_chamfered_frustum(
        bm, uv, col,
        px0 + 0.15, px1 - 0.15, -0.54, +0.54,
        px0 + 0.15, px1 - 0.15, -0.54, +0.54,
        2.82, 2.98,
        ch_xy=0.07, ch_top=0.0,
        mat_idx=MAT_DEEP, ao_lo=0.74, ao_hi=0.90,
    )
    # Corbelled dentil blocks ringing the anchor pier cornice (signature temple/pillar motif!)
    for i in range(3):
        dx = pxc - 0.38 + i * 0.38
        for sy in (-1.0, 1.0):
            dy = sy * 0.67
            add_box(
                bm, uv, col,
                dx - 0.08, dx + 0.08,
                dy - 0.10, dy + 0.10,
                2.88, 3.04,
                mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.96,
            )
    for sy in (-0.28, +0.28):
        add_box(
            bm, uv, col,
            px0 - 0.06, px0 + 0.14,
            sy - 0.08, sy + 0.08,
            2.88, 3.04,
            mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.96,
        )
    # Wide projecting beveled abacus cornice cap (Z = 3.02 .. 3.22 m)
    add_chamfered_frustum(
        bm, uv, col,
        px0 - 0.08, px1 + 0.08, -0.80, +0.80,
        px0 - 0.02, px1 + 0.02, -0.73, +0.73,
        3.02, 3.22,
        ch_xy=0.10, ch_top=0.04,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )
    # Stepped weathered crown capstone crowning anchor pier at exact Z = 3.40 m
    add_chamfered_frustum(
        bm, uv, col,
        px0 + 0.18, px1 - 0.18, -0.54, +0.54,
        px0 + 0.25, px1 - 0.25, -0.46, +0.46,
        3.20, 3.40,
        ch_xy=0.07, ch_top=0.035,
        mat_idx=MAT_STONE, ao_lo=0.86, ao_hi=0.99,
    )

    # =========================================================================
    # 3. MAIN BATTERED COURTYARD WALL & RECESSED CARVED FRIEZE (X = -2.56 .. +4.00 m)
    # =========================================================================
    # Lower continuous battered talud apron (Z = 0.48 .. 1.12 m, thickness 1.36 -> 1.20 m)
    add_chamfered_frustum(
        bm, uv, col,
        -2.62, +3.96, -0.68, +0.68,
        -2.60, +3.94, -0.60, +0.60,
        0.48, 1.12,
        ch_xy=0.07, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.70, ao_hi=0.93,
    )

    # Recessed dark tablero frieze core spanning main wall (Z = 1.10 .. 1.86 m)
    add_chamfered_frustum(
        bm, uv, col,
        -2.60, +3.92, -0.53, +0.53,
        -2.60, +3.92, -0.53, +0.53,
        1.10, 1.86,
        ch_xy=0.06, ch_top=0.0,
        mat_idx=MAT_DEEP, ao_lo=0.69, ao_hi=0.89,
    )

    # Two intermediate battered structural buttress piers dividing the wall into 3 carved bays
    # (extend solidly all the way down to Z = -1.60 m for anti-floating hillside mass!)
    for bx in (-0.36, +1.86):
        # Buried lower buttress foot
        add_chamfered_frustum(
            bm, uv, col,
            bx - 0.30, bx + 0.30, -0.84, +0.84,
            bx - 0.24, bx + 0.24, -0.68, +0.68,
            PLINTH_Z0, 1.12,
            ch_xy=0.06, ch_top=0.025,
            mat_idx=MAT_STONE, ao_lo=0.65, ao_hi=0.93,
        )
        # Upper vertical pilaster framing the recessed tablero panels
        add_chamfered_box(
            bm, uv, col,
            bx - 0.21, bx + 0.21, -0.62, +0.62,
            1.10, 1.92,
            ch_xy=0.04, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.96,
        )

    # Carved Mesoamerican glyph & step-fret frieze panels on BOTH +Y and -Y faces
    # Bay 1 (X = -2.56 .. -0.36): grand wide stepped glyph panel
    add_carved_frieze_panel_both_sides(bm, uv, col, -2.28, -0.64, 1.20, 1.76, 0.53, "fret")
    # Bay 2 (X = -0.36 .. +1.86, beneath the ruin breach): twin recessed cartouche panels
    add_carved_frieze_panel_both_sides(bm, uv, col, -0.08, +0.66, 1.20, 1.76, 0.53, "cartouche")
    add_carved_frieze_panel_both_sides(bm, uv, col, +0.84, +1.58, 1.20, 1.76, 0.53, "fret")
    # Bay 3 (X = +1.86 .. +3.32): carved cartouche panel leading to right shoulder buttress
    add_carved_frieze_panel_both_sides(bm, uv, col, +2.14, +3.08, 1.20, 1.76, 0.53, "cartouche")

    # Projecting beveled upper wall cornice (broken cleanly across the deepest breach notch!)
    # Left intact cornice run (X = -2.60 .. +0.68 m)
    add_chamfered_frustum(
        bm, uv, col,
        -2.60, +0.68, -0.67, +0.67,
        -2.60, +0.64, -0.62, +0.62,
        1.84, 2.06,
        ch_xy=0.06, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
    )
    # Recessed weathered inner core exposed through the broken cornice gap (X = +0.58 .. +1.64 m)
    add_chamfered_frustum(
        bm, uv, col,
        +0.58, +1.64, -0.56, +0.56,
        +0.60, +1.62, -0.52, +0.52,
        1.84, 2.18,
        ch_xy=0.05, ch_top=0.03,
        mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.95,
    )
    # Right cornice run resuming past the breach (X = +1.54 .. +3.44 m)
    add_chamfered_frustum(
        bm, uv, col,
        +1.54, +3.44, -0.67, +0.67,
        +1.58, +3.42, -0.62, +0.62,
        1.84, 2.06,
        ch_xy=0.06, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
    )

    # =========================================================================
    # 4. STEPPED BROKEN-BATTLEMENT PARAPET CREST (Z = 2.04 .. 2.92 m)
    #    Organically stepped Mayan ashlar courses — NEVER a flat jersey barrier!
    # =========================================================================
    # Bay 1 High Intact Parapet Merlon & Capstone (X = -2.58 .. -0.32 m, Z -> 2.84 m)
    add_chamfered_frustum(
        bm, uv, col,
        -2.58, -0.34, -0.54, +0.54,
        -2.56, -0.38, -0.50, +0.50,
        2.04, 2.66,
        ch_xy=0.06, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.97,
    )
    # Twin beveled coping slabs crowning Bay 1 (subtle weathered separation gap)
    add_chamfered_box(
        bm, uv, col,
        -2.54, -1.48, -0.57, +0.57,
        2.64, 2.84,
        ch_xy=0.05, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )
    add_chamfered_box(
        bm, uv, col,
        -1.36, -0.36, -0.56, +0.56,
        2.64, 2.80,
        ch_xy=0.05, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.83, ao_hi=0.99,
    )

    # Dramatic Stepped Ruin Breach Courses descending into the central notch:
    # Step-down shoulder block left of breach (X = -0.38 .. +0.34 m, Z = 2.48 m)
    add_chamfered_box(
        bm, uv, col,
        -0.38, +0.32, -0.52, +0.52,
        2.04, 2.48,
        ch_xy=0.05, ch_top=0.03,
        mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.97,
    )
    # Slightly shifted/tilted broken coping stone teetering on left breach lip
    add_tilted_ashlar_block(
        bm, uv, col,
        center=(-0.02, 0.04, 2.55),
        size=(0.66, 0.94, 0.22),
        rot_deg=(-3.0, +4.5, +4.0),
        ch_xy=0.045, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.99,
    )
    # Lowest exposed ragged ashlar step in the breach saddle (X = +0.26 .. +0.92 m, Z = 2.26 m)
    add_chamfered_box(
        bm, uv, col,
        +0.26, +0.92, -0.49, +0.46,
        2.02, 2.26,
        ch_xy=0.05, ch_top=0.03,
        mat_idx=MAT_STONE, ao_lo=0.76, ao_hi=0.95,
    )
    # Step back up on right side of breach (X = +1.46 .. +2.16 m, Z = 2.44 m)
    add_chamfered_box(
        bm, uv, col,
        +1.46, +2.16, -0.52, +0.52,
        2.04, 2.44,
        ch_xy=0.05, ch_top=0.03,
        mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.96,
    )
    # Right intact parapet section (X = +2.10 .. +3.32 m, Z -> 2.74 m)
    add_chamfered_frustum(
        bm, uv, col,
        +2.10, +3.32, -0.54, +0.54,
        +2.12, +3.30, -0.50, +0.50,
        2.04, 2.58,
        ch_xy=0.06, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.97,
    )
    add_chamfered_box(
        bm, uv, col,
        +2.14, +3.24, -0.56, +0.56,
        2.56, 2.74,
        ch_xy=0.05, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )

    # Right End Stepped Buttress / Return Pier (X = +3.26 .. +4.00 m, Z -> 2.94 m)
    # Gives a finished ruin termination standalone AND tucks cleanly into the next wall's anchor pier!
    add_chamfered_frustum(
        bm, uv, col,
        +3.24, +4.02, -0.82, +0.82,
        +3.26, +3.98, -0.68, +0.68,
        PLINTH_Z0, 1.14,
        ch_xy=0.07, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.65, ao_hi=0.93,
    )
    add_chamfered_frustum(
        bm, uv, col,
        +3.26, +3.98, -0.64, +0.64,
        +3.28, +3.96, -0.58, +0.58,
        1.12, 2.68,
        ch_xy=0.07, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.96,
    )
    add_chamfered_box(
        bm, uv, col,
        +3.22, +4.02, -0.66, +0.66,
        2.66, 2.84,
        ch_xy=0.06, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.99,
    )
    # Partial weathered upper stone remaining on inner half of right buttress (Z = 2.96 m)
    add_tilted_ashlar_block(
        bm, uv, col,
        center=(+3.58, -0.06, 2.90),
        size=(0.56, 0.72, 0.18),
        rot_deg=(+2.0, -3.5, -6.0),
        ch_xy=0.04, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.84, ao_hi=0.98,
    )

    # =========================================================================
    # 5. TUMBLED MOSSY STONE BLOCKS RESTING SOLIDLY AT BASE (BOTH +Y AND -Y)
    #    Each carries a buried masonry base to Z = -1.40 m -> zero float on 35 deg!
    # =========================================================================
    tumbled_blocks = [
        # (center_xyz, size_xyz, rot_deg, mat_idx)
        # Front (+Y) beneath the ruin breach — fallen carved parapet cap & ashlar
        ((+0.88, +0.96, 0.24), (0.78, 0.58, 0.52), (+5.0, -7.0, +18.0), MAT_SUN),
        # Front (+Y) tucked against anchor pier plinth toe
        ((-2.28, +0.90, 0.20), (0.64, 0.50, 0.44), (+4.0, +5.0, -14.0), MAT_STONE),
        # Rear (-Y) spilled behind the ruin breach so both sides feel ancient & lived-in
        ((+0.42, -0.94, 0.22), (0.74, 0.56, 0.48), (-6.0, +5.0, -22.0), MAT_SUN),
        ((+1.22, -0.84, 0.17), (0.56, 0.46, 0.38), (+3.0, -8.0, +31.0), MAT_STONE),
    ]
    for ctr, sz, rot, m in tumbled_blocks:
        add_tilted_ashlar_block(
            bm, uv, col,
            center=ctr, size=sz, rot_deg=rot,
            ch_xy=0.055, ch_top=0.035,
            mat_idx=m, ao_lo=0.70, ao_hi=0.96,
            buried_tail_z=-1.52,
        )

    # =========================================================================
    # 6. GNARLED STRANGLER-FIG ROOTS CLASPING THE BROKEN CREST & ANCHOR PIER
    #    Reuses `jungle_bark.png` strictly read-only; hugs stone tightly &
    #    plunges cleanly to Z = -1.50 m so hillside slopes never expose tips!
    # =========================================================================
    # Root 1: Hero strangler trunk crowning the breach saddle & hugging front (+Y) masonry
    add_strangler_root(
        bm, uv, col,
        points=[
            (+0.98, +0.02, 2.19, 0.135),
            (+1.08, +0.46, 2.08, 0.120),
            (+1.00, +0.60, 1.54, 0.108),
            (+0.78, +0.65, 0.92, 0.104),
            (+0.62, +0.74, 0.24, 0.115),
            (+0.48, +0.86, -1.50, 0.130),
        ],
        sides=9, seed=11,
    )
    # Root 2: Secondary clasping tendril branching from the same breach crown down rear (-Y) face
    add_strangler_root(
        bm, uv, col,
        points=[
            (+1.06, -0.04, 2.18, 0.120),
            (+1.22, -0.46, 2.02, 0.102),
            (+1.38, -0.58, 1.42, 0.092),
            (+1.48, -0.66, 0.76, 0.095),
            (+1.60, -0.84, -1.50, 0.115),
        ],
        sides=9, seed=23,
    )
    # Root 3: Horizontal creeping strangler runner gripping along the broken parapet top toward Bay 1
    add_strangler_root(
        bm, uv, col,
        points=[
            (+0.94, +0.08, 2.19, 0.105),
            (+0.38, +0.34, 2.38, 0.088),
            (-0.24, +0.52, 2.44, 0.078),
            (-0.48, +0.62, 1.84, 0.074),
            (-0.56, +0.68, 0.74, 0.078),
            (-0.66, +0.84, -1.48, 0.090),
        ],
        sides=9, seed=37,
    )
    # Root 4: Aged root hugging the junction of the left anchor pier & Bay 1 cornice
    add_strangler_root(
        bm, uv, col,
        points=[
            (-2.62, -0.08, 2.86, 0.090),
            (-2.50, +0.54, 2.62, 0.082),
            (-2.52, +0.66, 1.86, 0.076),
            (-2.62, +0.72, 0.88, 0.080),
            (-2.72, +0.86, -1.48, 0.095),
        ],
        sides=9, seed=53,
    )

    # =========================================================================
    # 7. SCULPTED MOSS CUSHIONS & COMPACT OPAQUE TROPICAL FOLIAGE + BLOOMS
    #    Zero alpha cards! Reuses `jungle_foliage.png` & `undergrowth_matte.png`.
    # =========================================================================
    moss_specs = [
        # (center_xyz, radii_xyz, seed, yaw)
        # Anchor pier upper cornice shelf & crown shoulder
        ((-3.52, +0.46, 3.22), (0.36, 0.25, 0.13), 11, 0.30),
        ((-2.90, -0.44, 3.22), (0.32, 0.23, 0.12), 17, -0.35),
        # Bay 1 parapet coping lip
        ((-1.92, +0.34, 2.84), (0.44, 0.28, 0.14), 23, 0.20),
        # Breach saddle lush mossy crest pillow around the strangler-fig root crown!
        ((+1.04, +0.02, 2.20), (0.62, 0.48, 0.21), 31, -0.15),
        # Right parapet & buttress terrace cushion
        ((+2.68, -0.28, 2.74), (0.40, 0.26, 0.13), 43, -0.25),
        # Moss pillows resting on tumbled breach stones
        ((+0.88, +0.94, 0.49), (0.36, 0.25, 0.12), 61, 0.25),
        ((+0.42, -0.92, 0.45), (0.34, 0.23, 0.11), 67, -0.30),
    ]
    for ctr, rad, seed, yaw in moss_specs:
        add_moss_cushion(bm, uv, col, ctr, rad, seed=seed, yaw=yaw)

    # Compact opaque 3D tropical foliage rosettes sprouting from the breach crest & pier nook
    add_tropical_leaf_tuft(
        bm, uv, col,
        base=(+1.06, +0.02, 2.28),
        n_blades=5, blade_len=0.62, blade_w=0.15, pitch_deg=38.0,
        seed=7, mat_idx=MAT_MOSS,
    )
    add_tropical_leaf_tuft(
        bm, uv, col,
        base=(-2.56, +0.36, 2.83),
        n_blades=4, blade_len=0.48, blade_w=0.13, pitch_deg=42.0,
        seed=19, mat_idx=MAT_MOSS,
    )
    add_tropical_leaf_tuft(
        bm, uv, col,
        base=(+2.66, -0.26, 2.78),
        n_blades=4, blade_len=0.46, blade_w=0.12, pitch_deg=36.0,
        seed=29, mat_idx=MAT_MOSS,
    )

    # Restrained terracotta (`#D96B43`) bromeliad / tropical bloom accents nestled inside foliage!
    # Visible cleanly from both +Y (roadside) and -Y (courtyard) passes
    add_tropical_leaf_tuft(
        bm, uv, col,
        base=(+1.06, +0.02, 2.34),
        n_blades=5, blade_len=0.36, blade_w=0.095, pitch_deg=52.0,
        seed=41, mat_idx=MAT_BLOOM,
    )
    add_tropical_leaf_tuft(
        bm, uv, col,
        base=(-2.54, +0.36, 2.87),
        n_blades=4, blade_len=0.30, blade_w=0.082, pitch_deg=54.0,
        seed=59, mat_idx=MAT_BLOOM,
    )
    add_tropical_leaf_tuft(
        bm, uv, col,
        base=(+2.66, -0.26, 2.81),
        n_blades=3, blade_len=0.28, blade_w=0.078, pitch_deg=54.0,
        seed=73, mat_idx=MAT_BLOOM,
    )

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


def _finalize_wall_mesh(
    asset_id: str,
    bm: bmesh.types.BMesh,
    mats: list[bpy.types.Material],
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(asset_id)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for mat in mats:
        mesh.materials.append(mat)

    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(SHARP_ANGLE_DEG)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def _add_shared_wall_base(
    bm: bmesh.types.BMesh,
    uv,
    col,
    buttress_xs: tuple[float, ...],
) -> None:
    """Full-span buried foundation, dressed plinth coping, lower talud, and tablero core."""
    add_chamfered_frustum(
        bm, uv, col,
        -4.02, +4.00, -0.92, +0.92,
        -3.98, +3.98, -0.73, +0.73,
        PLINTH_Z0, 0.34,
        ch_xy=0.10, ch_top=0.035,
        mat_idx=MAT_STONE, ao_lo=0.64, ao_hi=0.88,
    )
    add_chamfered_frustum(
        bm, uv, col,
        -4.04, +4.02, -0.78, +0.78,
        -4.00, +3.98, -0.74, +0.74,
        0.32, 0.50,
        ch_xy=0.08, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.72, ao_hi=0.96,
    )
    add_chamfered_frustum(
        bm, uv, col,
        -3.98, +3.96, -0.68, +0.68,
        -3.96, +3.94, -0.60, +0.60,
        0.48, 1.12,
        ch_xy=0.07, ch_top=0.0,
        mat_idx=MAT_STONE, ao_lo=0.70, ao_hi=0.93,
    )
    add_chamfered_frustum(
        bm, uv, col,
        -3.94, +3.92, -0.53, +0.53,
        -3.94, +3.92, -0.53, +0.53,
        1.10, 1.86,
        ch_xy=0.06, ch_top=0.0,
        mat_idx=MAT_DEEP, ao_lo=0.69, ao_hi=0.89,
    )
    # Matching low-profile end return buttresses so adjacent modules tuck cleanly at X = +/-4.0 m
    for x0, x1 in ((-4.02, -3.28), (+3.26, +4.02)):
        add_chamfered_frustum(
            bm, uv, col,
            x0, x1, -0.82, +0.82,
            x0 + 0.02, x1 - 0.02, -0.68, +0.68,
            PLINTH_Z0, 1.14,
            ch_xy=0.07, ch_top=0.025,
            mat_idx=MAT_STONE, ao_lo=0.65, ao_hi=0.93,
        )
        add_chamfered_frustum(
            bm, uv, col,
            x0 + 0.02, x1 - 0.02, -0.64, +0.64,
            x0 + 0.04, x1 - 0.04, -0.58, +0.58,
            1.12, 2.68,
            ch_xy=0.07, ch_top=0.025,
            mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.96,
        )
        add_chamfered_box(
            bm, uv, col,
            x0 - 0.02, x1 + 0.02, -0.66, +0.66,
            2.66, 2.84,
            ch_xy=0.06, ch_top=0.035,
            mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.99,
        )
    for bx in buttress_xs:
        add_chamfered_frustum(
            bm, uv, col,
            bx - 0.30, bx + 0.30, -0.84, +0.84,
            bx - 0.24, bx + 0.24, -0.68, +0.68,
            PLINTH_Z0, 1.12,
            ch_xy=0.06, ch_top=0.025,
            mat_idx=MAT_STONE, ao_lo=0.65, ao_hi=0.93,
        )
        add_chamfered_box(
            bm, uv, col,
            bx - 0.21, bx + 0.21, -0.62, +0.62,
            1.10, 1.92,
            ch_xy=0.04, ch_top=0.0,
            mat_idx=MAT_STONE, ao_lo=0.74, ao_hi=0.96,
        )


def build_wall_intact(mats: list[bpy.types.Material]) -> bpy.types.Object:
    """Workhorse continuous carved temple wall (8.0 m drop-in variant, no breach)."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    col = bm.loops.layers.color.new("COLOR_0")

    _add_shared_wall_base(bm, uv, col, buttress_xs=(-1.12, +1.12))

    # Three grand balanced carved frieze bays on BOTH +Y and -Y faces
    add_carved_frieze_panel_both_sides(bm, uv, col, -3.02, -1.40, 1.20, 1.76, 0.53, "fret")
    add_carved_frieze_panel_both_sides(bm, uv, col, -0.82, -0.08, 1.20, 1.76, 0.53, "cartouche")
    add_carved_frieze_panel_both_sides(bm, uv, col, +0.08, +0.82, 1.20, 1.76, 0.53, "cartouche")
    add_carved_frieze_panel_both_sides(bm, uv, col, +1.40, +3.02, 1.20, 1.76, 0.53, "fret")

    # Continuous projecting beveled upper cornice across full span
    add_chamfered_frustum(
        bm, uv, col,
        -3.36, +3.36, -0.67, +0.67,
        -3.34, +3.34, -0.62, +0.62,
        1.84, 2.06,
        ch_xy=0.06, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
    )

    # Unbroken monumental parapet body (Z = 2.04 .. 2.64 m)
    add_chamfered_frustum(
        bm, uv, col,
        -3.32, +3.32, -0.54, +0.54,
        -3.30, +3.30, -0.50, +0.50,
        2.04, 2.64,
        ch_xy=0.06, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.97,
    )
    # Four slightly varied dressed coping slabs crowning the parapet
    coping_runs = [
        (-3.26, -1.70, 2.62, 2.82),
        (-1.62, -0.06, 2.62, 2.84),
        (+0.04, +1.62, 2.62, 2.80),
        (+1.70, +3.26, 2.62, 2.82),
    ]
    for x0, x1, z0, z1 in coping_runs:
        add_chamfered_box(
            bm, uv, col,
            x0, x1, -0.57, +0.57,
            z0, z1,
            ch_xy=0.05, ch_top=0.035,
            mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
        )
    # Subtle cornice dentil accents along the centre bay so intact bays feel stately
    for dx in (-0.54, 0.0, +0.54):
        for sy in (-1.0, 1.0):
            add_box(
                bm, uv, col,
                dx - 0.08, dx + 0.08,
                sy * 0.62 - 0.08, sy * 0.62 + 0.08,
                1.76, 1.90,
                mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.96,
            )

    # Restrained moss cushions along the coping joints (quiet silhouette, zero breach)
    moss_specs = [
        ((-2.45, +0.36, 2.82), (0.38, 0.24, 0.11), 101, 0.18),
        ((+0.88, -0.34, 2.80), (0.42, 0.25, 0.12), 113, -0.22),
        ((+3.55, +0.30, 2.84), (0.32, 0.22, 0.10), 127, 0.30),
    ]
    for ctr, rad, seed, yaw in moss_specs:
        add_moss_cushion(bm, uv, col, ctr, rad, seed=seed, yaw=yaw)

    return _finalize_wall_mesh("pp_jungle_ruin_wall_intact", bm, mats)


def build_wall_mossy(mats: list[bpy.types.Material]) -> bpy.types.Object:
    """Weathered mossy temple wall (8.0 m drop-in variant: gentle slipped coping, lush moss, single creeping root)."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    col = bm.loops.layers.color.new("COLOR_0")

    _add_shared_wall_base(bm, uv, col, buttress_xs=(-1.24, +1.04))

    # Carved frieze bays on BOTH +Y and -Y faces
    add_carved_frieze_panel_both_sides(bm, uv, col, -3.02, -1.52, 1.20, 1.76, 0.53, "cartouche")
    add_carved_frieze_panel_both_sides(bm, uv, col, -0.94, +0.74, 1.20, 1.76, 0.53, "fret")
    add_carved_frieze_panel_both_sides(bm, uv, col, +1.34, +3.02, 1.20, 1.76, 0.53, "cartouche")

    # Continuous projecting upper cornice (structurally whole—no deep breach!)
    add_chamfered_frustum(
        bm, uv, col,
        -3.36, +3.36, -0.67, +0.67,
        -3.34, +3.34, -0.62, +0.62,
        1.84, 2.06,
        ch_xy=0.06, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.78, ao_hi=0.98,
    )

    # Gently weathered parapet: intact left & right shoulders, one shallow missing-coping dip
    add_chamfered_frustum(
        bm, uv, col,
        -3.32, -0.68, -0.54, +0.54,
        -3.30, -0.72, -0.50, +0.50,
        2.04, 2.64,
        ch_xy=0.06, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.97,
    )
    add_chamfered_box(
        bm, uv, col,
        -3.26, -1.96, -0.57, +0.57,
        2.62, 2.82,
        ch_xy=0.05, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )
    # Slightly settled/crooked mid-left coping stone
    add_tilted_ashlar_block(
        bm, uv, col,
        center=(-1.32, +0.02, 2.71),
        size=(1.18, 1.08, 0.20),
        rot_deg=(+2.2, -2.5, +1.8),
        ch_xy=0.045, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.82, ao_hi=0.99,
    )
    # Shallow weathered dip where two coping capstones fell away (Z = 2.46 m—still tall & calm!)
    add_chamfered_frustum(
        bm, uv, col,
        -0.76, +1.10, -0.52, +0.52,
        -0.74, +1.08, -0.49, +0.49,
        2.04, 2.46,
        ch_xy=0.05, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.76, ao_hi=0.96,
    )
    # Intact right parapet run
    add_chamfered_frustum(
        bm, uv, col,
        +1.04, +3.32, -0.54, +0.54,
        +1.06, +3.30, -0.50, +0.50,
        2.04, 2.62,
        ch_xy=0.06, ch_top=0.025,
        mat_idx=MAT_STONE, ao_lo=0.78, ao_hi=0.97,
    )
    add_chamfered_box(
        bm, uv, col,
        +1.12, +2.22, -0.56, +0.56,
        2.60, 2.78,
        ch_xy=0.05, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )
    add_chamfered_box(
        bm, uv, col,
        +2.30, +3.26, -0.56, +0.56,
        2.60, 2.80,
        ch_xy=0.05, ch_top=0.035,
        mat_idx=MAT_SUN, ao_lo=0.84, ao_hi=0.99,
    )

    # Single grounded fallen coping stone tucked against base (buried tail to -1.52 m)
    add_tilted_ashlar_block(
        bm, uv, col,
        center=(+0.18, +0.92, 0.21),
        size=(0.68, 0.52, 0.44),
        rot_deg=(+4.0, -5.0, +14.0),
        ch_xy=0.05, ch_top=0.03,
        mat_idx=MAT_SUN, ao_lo=0.72, ao_hi=0.96,
        buried_tail_z=-1.52,
    )

    # One slender creeping root hugging the weathered pilaster down to Z = -1.50 m
    add_strangler_root(
        bm, uv, col,
        points=[
            (-1.26, +0.06, 2.52, 0.088),
            (-1.18, +0.54, 2.28, 0.078),
            (-1.24, +0.66, 1.56, 0.072),
            (-1.32, +0.72, 0.72, 0.076),
            (-1.42, +0.86, -1.50, 0.090),
        ],
        sides=9, seed=71,
    )

    # Rich rainforest moss cushions draped across the weathered parapet & cornice
    moss_specs = [
        ((-3.56, +0.34, 2.84), (0.36, 0.24, 0.13), 211, 0.25),
        ((-1.98, -0.32, 2.82), (0.46, 0.28, 0.14), 223, -0.18),
        ((-0.18, +0.26, 2.48), (0.58, 0.36, 0.16), 239, 0.12),
        ((+0.68, -0.24, 2.47), (0.48, 0.32, 0.15), 251, -0.26),
        ((+1.84, +0.34, 2.78), (0.44, 0.27, 0.13), 263, 0.20),
        ((+3.52, -0.30, 2.84), (0.34, 0.23, 0.12), 277, -0.32),
        ((+0.18, +0.90, 0.43), (0.30, 0.22, 0.10), 283, 0.15),
    ]
    for ctr, rad, seed, yaw in moss_specs:
        add_moss_cushion(bm, uv, col, ctr, rad, seed=seed, yaw=yaw)

    # Two compact opaque tropical fern rosettes on the shallow weathered shelf (no blooms)
    add_tropical_leaf_tuft(
        bm, uv, col,
        base=(-0.12, +0.18, 2.54),
        n_blades=4, blade_len=0.50, blade_w=0.13, pitch_deg=38.0,
        seed=83, mat_idx=MAT_MOSS,
    )
    add_tropical_leaf_tuft(
        bm, uv, col,
        base=(+1.82, +0.28, 2.83),
        n_blades=4, blade_len=0.44, blade_w=0.12, pitch_deg=42.0,
        seed=97, mat_idx=MAT_MOSS,
    )

    return _finalize_wall_mesh("pp_jungle_ruin_wall_mossy", bm, mats)


# ---------------------------------------------------------------------------
# glTF Export & Strict Verification
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, asset_id: str = ASSET_ID) -> str:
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

    allowed_files = [STONE_TEX_NAME, MOSS_TEX_NAME, BARK_TEX_NAME, BLOOM_TEX_NAME]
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

    def_by_name = {name: tint_lin for name, _, tint_lin in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            tlin = def_by_name[mname]
            pbr["baseColorFactor"] = list(tlin) if tlin is not None else [1.0, 1.0, 1.0, 1.0]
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


def verify_gltf(path: str, asset_id: str = ASSET_ID, min_tris: int = 900) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    allowed_uris = {
        f"../textures/{STONE_TEX_NAME}",
        f"../textures/{MOSS_TEX_NAME}",
        f"../textures/{BARK_TEX_NAME}",
        f"../textures/{BLOOM_TEX_NAME}",
    }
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
    assert min_tris <= total_tris <= 4200, f"triangle budget violated: {total_tris} not in [{min_tris}, 4200]"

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
    open_shells = 0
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
        else:
            open_shells += 1

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"inverted shells: {inverted_shells}"
    assert open_shells == 0, f"unexpected open shells: {open_shells}"

    # Verify 35-degree cross-slope grounding mathematically:
    # For any ground-resting element (min Y < 0.05 in glTF), its bottom must stay below -|Z|*tan(35 deg)
    tan35 = math.tan(math.radians(35.0))
    assert mn[1] <= -1.59, f"buried foundation too shallow: glTF Y min = {mn[1]:.3f}"
    # Check max extent in Z against buried depth
    assert mn[1] < -(max(abs(mn[2]), abs(mx[2])) * tan35), (
        f"wall outer depth ({max(abs(mn[2]), abs(mx[2])):.2f} m) exceeds 35 deg burial depth ({mn[1]:.2f} m)"
    )

    stats = {
        "asset_id": asset_id,
        "aabb_min": [round(v, 4) for v in mn],
        "aabb_max": [round(v, 4) for v in mx],
        "size": [round(mx[i] - mn[i], 4) for i in range(3)],
        "length_x_m": round(mx[0] - mn[0], 4),
        "height_above_ground_m": round(mx[1], 4),
        "buried_depth_m": round(mn[1], 4),
        "thickness_z_m": round(mx[2] - mn[2], 4),
        "footprint_radius": round(max_r_xz, 4),
        "tris": total_tris,
        "closed_shells": closed_shells,
        "open_shells": open_shells,
        "inverted_shells": inverted_shells,
        "non_oriented_shells": non_oriented_shells,
        "normal_mismatches": normal_mismatches,
        "min_color0_lin": round(min_c0, 4),
        "max_color0_lin": round(max_c0, 4),
        "materials": [m["name"] for m in doc.get("materials", [])],
        "textures": sorted(uris),
    }

    stats_path = os.path.join(ROOT, "target", f"{asset_id}_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as sf:
        json.dump(stats, sf, indent=2)
        sf.write("\n")
    return stats


# ---------------------------------------------------------------------------
# Cycles Verification Preview Sheets (1280x800 each)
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


def _aim_camera(
    cam: bpy.types.Object,
    loc: tuple[float, float, float],
    tgt: tuple[float, float, float],
    lens: float,
) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(tgt) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 250.0


def _stitch_2x2(paths: list[str], out_path: str) -> dict:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = np.zeros((ch, cw, 4), dtype=np.float32)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    panel_luma = []
    for im, (ox, oy) in zip(imgs, placements):
        px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
        luma = 0.2126 * px[..., 0] + 0.7152 * px[..., 1] + 0.0722 * px[..., 2]
        panel_luma.append((float(np.percentile(luma, 5)), float(np.mean(luma)), float(np.percentile(luma, 95))))
        canvas[oy : oy + h, ox : ox + w, :] = px
        bpy.data.images.remove(im)
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08

    out_img = bpy.data.images.new("_wall_preview_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")
    return {"path": out_path, "panel_luma_p5_mean_p95": panel_luma}


def render_previews(obj: bpy.types.Object) -> list[str]:
    """Render two 1280x800 Cycles 4-panel verification sheets:
    1) `pp_jungle_ruin_wall.png`:
       - Top-Left:     Front-Left 3/4 (+Y roadside elevation)
       - Top-Right:    Hero Close-Up (breach, strangler-fig roots, carved reliefs, blooms, moss)
       - Bottom-Left:  Rear-Right 3/4 (-Y courtyard elevation)
       - Bottom-Right: 35-degree hillside cross-slope grounding check
    2) `pp_jungle_ruin_wall_turntable.png`:
       - Top-Left:     Straight-on Front Elevation (+Y)
       - Top-Right:    Straight-on Rear Elevation (-Y)
       - Bottom-Left:  End-on 3/4 from -X (anchor pier, dentils, profile thickness)
       - Bottom-Right: 2-module tiled Temple Road courtyard run (16 m span!)
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_main = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    out_turn = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_turntable.png")

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.04

    world = scene.world or bpy.data.worlds.new("JungleWallWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = hex_lin_rgba(0xB4DCCB)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = hex_lin_rgba(0x2B748C)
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
    fill_d.color = (0.70, 0.88, 0.86)
    fill_o = bpy.data.objects.new("JungleFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.55, 0.50, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()

    # Flat forest floor loam plane at Z = 0.00 m
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground"
    ground.data.materials.append(_make_flat_mat("_JungleLoam", hex_lin_rgba(0x2F5934)))

    # 35-degree downhill tropical laterite slope passing cleanly through (0, 0, 0)
    # Rotating local +Z by rx = -35 deg around +X makes +Y drop downhill (z = -y * tan(35 deg))
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope_slab = bpy.context.active_object
    slope_slab.name = "_preview_35deg_slope"
    ang_s = math.radians(-35.0)
    slab_thick = 12.0
    slope_slab.scale = (44.0, 44.0, slab_thick)
    slope_slab.rotation_euler = (ang_s, 0.0, 0.0)
    ny = -math.sin(ang_s)
    nz = math.cos(ang_s)
    slope_slab.location = (0.0, -ny * slab_thick * 0.5, -nz * slab_thick * 0.5)
    slope_slab.data.materials.append(_make_flat_mat("_JungleLaterite", hex_lin_rgba(0x8A6044)))
    slope_slab.hide_render = True

    # Linked duplicate for modular 2-span tiled courtyard run check (hidden except in panel 7)
    tiled_dup = obj.copy()
    tiled_dup.name = f"{ASSET_ID}_tile2"
    tiled_dup.location = Vector((7.96, 0.0, 0.0))
    bpy.context.collection.objects.link(tiled_dup)
    tiled_dup.hide_render = True

    cam_d = bpy.data.cameras.new("FinalCam")
    cam_o = bpy.data.objects.new("FinalCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    pw, ph = 640, 400
    scene.render.resolution_x = pw
    scene.render.resolution_y = ph

    # --- Sheet 1: Primary 4-panel verification ---
    tmps1 = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_s1_{i}.png") for i in range(4)]
    views1 = [
        # (cam_loc, target, lens, is_slope, flip_sun)
        # 0: Front-Left 3/4 (+Y roadside elevation)
        ((-6.6, +8.2, 3.2), (-0.15, 0.0, 1.55), 36.0, False, False),
        # 1: Hero close-up on breach, strangler-fig roots, carved reliefs, foliage & blooms
        ((+3.3, +5.0, 2.65), (+0.60, 0.10, 1.78), 42.0, False, False),
        # 2: Rear-Right 3/4 (-Y courtyard elevation)
        ((+6.8, -8.0, 3.3), (0.0, 0.0, 1.55), 36.0, False, True),
        # 3: 35-degree cross-slope grounding check (downhill +Y side exposed!)
        ((+7.2, +8.4, 2.0), (0.0, 0.25, 1.05), 32.0, True, False),
    ]
    for idx, (loc, tgt, lens, is_slope, flip_sun) in enumerate(views1):
        ground.hide_render = is_slope
        slope_slab.hide_render = not is_slope
        tiled_dup.hide_render = True
        if flip_sun:
            sun_o.rotation_euler = Vector((0.52, 0.62, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((-0.56, -0.52, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps1[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps1, out_main)
    for p in tmps1:
        if os.path.isfile(p):
            os.remove(p)

    # --- Sheet 2: Turntable & Modular Tiled Run ---
    tmps2 = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_s2_{i}.png") for i in range(4)]
    views2 = [
        # (cam_loc, target, lens, show_tiled, flip_sun)
        # 0: Straight-on Front Elevation (+Y)
        ((0.0, +11.6, 2.2), (0.0, 0.0, 1.55), 38.0, False, False),
        # 1: Straight-on Rear Elevation (-Y)
        ((0.0, -11.6, 2.2), (0.0, 0.0, 1.55), 38.0, False, True),
        # 2: End-on 3/4 from -X (anchor pier, dentils, thickness)
        ((-9.2, +5.4, 3.3), (-1.4, 0.0, 1.65), 38.0, False, False),
        # 3: 2-module tiled Temple Road courtyard run (~16 m span!)
        ((+3.8, +17.5, 4.6), (+3.9, 0.0, 1.55), 35.0, True, False),
    ]
    ground.hide_render = False
    slope_slab.hide_render = True
    for idx, (loc, tgt, lens, show_tiled, flip_sun) in enumerate(views2):
        tiled_dup.hide_render = not show_tiled
        if flip_sun:
            sun_o.rotation_euler = Vector((0.52, 0.62, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((-0.56, -0.52, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps2[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps2, out_turn)
    for p in tmps2:
        if os.path.isfile(p):
            os.remove(p)

    for o in (ground, slope_slab, tiled_dup, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return [out_main, out_turn]


def render_variants_preview(
    obj_intact: bpy.types.Object,
    obj_ruined: bpy.types.Object,
    obj_mossy: bpy.types.Object,
) -> str:
    """4-panel Cycles sheet comparing intact, mossy, and a 24 m 3-variant chained run."""
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_variants.png")

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0

    world = bpy.data.worlds.new("JungleVariantsWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.58, 0.78, 0.86, 1.0)
        bg.inputs["Strength"].default_value = 0.88

    sun_d = bpy.data.lights.new("JungleSunV", type="SUN")
    sun_d.energy = 3.2
    sun_d.color = (1.0, 0.94, 0.82)
    sun_d.angle = math.radians(1.5)
    sun_o = bpy.data.objects.new("JungleSunV", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("JungleFillV", type="SUN")
    fill_d.energy = 0.95
    fill_d.color = (0.70, 0.88, 0.86)
    fill_o = bpy.data.objects.new("JungleFillV", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.55, 0.50, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()

    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_preview_ground_v"
    ground.data.materials.append(_make_flat_mat("_JungleLoamV", hex_lin_rgba(0x2F5934)))

    cam_d = bpy.data.cameras.new("VariantsCam")
    cam_o = bpy.data.objects.new("VariantsCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    scene.render.resolution_x = 640
    scene.render.resolution_y = 400

    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_var_{i}.png") for i in range(4)]

    # Panel 0: Intact workhorse solo
    obj_intact.location = Vector((0.0, 0.0, 0.0))
    obj_intact.hide_render = False
    obj_ruined.hide_render = True
    obj_mossy.hide_render = True
    sun_o.rotation_euler = Vector((-0.56, -0.52, -0.64)).normalized().to_track_quat("-Z", "Y").to_euler()
    _aim_camera(cam_o, (-6.6, +8.2, 3.2), (0.0, 0.0, 1.50), 36.0)
    scene.render.filepath = tmps[0]
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    # Panel 1: Mossy weathered solo
    obj_intact.hide_render = True
    obj_mossy.location = Vector((0.0, 0.0, 0.0))
    obj_mossy.hide_render = False
    _aim_camera(cam_o, (-6.6, +8.2, 3.2), (0.0, 0.0, 1.50), 36.0)
    scene.render.filepath = tmps[1]
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    # Panel 2: 24 m 3-variant chained run (intact -> ruined -> mossy) front 3/4
    obj_intact.location = Vector((-7.96, 0.0, 0.0))
    obj_ruined.location = Vector((0.0, 0.0, 0.0))
    obj_mossy.location = Vector((+7.96, 0.0, 0.0))
    obj_intact.hide_render = False
    obj_ruined.hide_render = False
    obj_mossy.hide_render = False
    _aim_camera(cam_o, (-11.5, +17.5, 4.8), (0.0, 0.0, 1.55), 34.0)
    scene.render.filepath = tmps[2]
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    # Panel 3: Rear 3/4 of the 24 m 3-variant chained run
    sun_o.rotation_euler = Vector((0.52, 0.62, -0.58)).normalized().to_track_quat("-Z", "Y").to_euler()
    _aim_camera(cam_o, (+11.5, -17.5, 4.8), (0.0, 0.0, 1.55), 34.0)
    scene.render.filepath = tmps[3]
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)

    for ob in (obj_intact, obj_ruined, obj_mossy):
        ob.location = Vector((0.0, 0.0, 0.0))
        ob.hide_render = False
    return out_path


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = make_materials()
    obj_ruined = build_wall(mats)
    obj_intact = build_wall_intact(mats)
    obj_mossy = build_wall_mossy(mats)

    variants = [
        (ASSET_ID, obj_ruined, 1800),
        ("pp_jungle_ruin_wall_intact", obj_intact, 900),
        ("pp_jungle_ruin_wall_mossy", obj_mossy, 1200),
    ]
    for asset_id, obj, min_tris in variants:
        gltf_path = export_gltf(obj, asset_id)
        stats = verify_gltf(gltf_path, asset_id, min_tris=min_tris)
        mn = stats["aabb_min"]
        mx = stats["aabb_max"]
        sz = stats["size"]
        print(
            f"=== {asset_id} === tris={stats['tris']} "
            f"size=({sz[0]:.2f}, {sz[1]:.2f}, {sz[2]:.2f}) "
            f"min_y={mn[1]:.2f} max_y={mx[1]:.2f} rad={stats['footprint_radius']:.3f} "
            f"shells={stats['closed_shells']} c0=[{stats['min_color0_lin']:.3f}, {stats['max_color0_lin']:.3f}]"
        )

    preview = render_variants_preview(obj_intact, obj_ruined, obj_mossy)
    print(f"Variants preview: {preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
