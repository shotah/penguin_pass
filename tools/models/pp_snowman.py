# SPDX-License-Identifier: CC0-1.0
"""Stylized alpine snowman pair (`pp_snowman` & `pp_snowman_b`) for Penguin Pass.

Authors two playful, chunky Stylized Graphic Travel-Poster snowmen in Blender 5.3
(`docs/art-direction.md`, `docs/blender-assets.md`):
- `pp_snowman`: 3-tier softly faceted snow body (~1.92 m tall above ground), wide buried
  packed-snow mound skirt extending down to Z = -0.65 m (`origin_at_base: false`), bright
  carrot nose, coal eyes/smile/buttons, gnarled forked twig arms, cozy matte-red knit
  scarf with wind-swept trailing tails, teal-and-gold pom-pom alpine beanie, and a rustic
  wooden broom leaned in its right arm.
- `pp_snowman_b`: Cheerful sibling variant (`variant_of: "pp_snowman"`) with classic
  charcoal alpine top hat + sun-yellow hatband, forest-green knit scarf, tilted head,
  and waving twig arms!
- Front faces Blender `+Y` -> glTF `-Z` (`export_yup=True`).
- Strictly outward-wound closed manifold shells, smooth shading + selective sharp creases,
  linear `COLOR_0 >= 0.27`, zero `COLOR_1`, opaque matte PBR (`roughness = 0.96`,
  `metallic = 0.0`, `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_snowman.py"
"""

from __future__ import annotations

import json
import math
import os
from collections import defaultdict

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

SHARED_TEXTURES = {
    "snow": "rock_snowline.png",
    "wood": "mat_alpine_wood.png",
    "iron": "mat_forged_iron.png",
}

MAT_SNOW = 0
MAT_WOOD = 1
MAT_COAL = 2
MAT_CARROT = 3
MAT_SCARF_RED = 4
MAT_HAT_TEAL = 5
MAT_GOLD = 6
MAT_SCARF_GREEN = 7
MAT_STRAW = 8

MATERIAL_DEFS: list[tuple[str, str | None, int | None]] = [
    ("SnowmanSnow", None, 0xEDF3F8),
    ("TwigWood", "wood", None),
    ("CoalPebble", "iron", None),
    ("CarrotOrange", None, 0xE2762B),
    ("KnitScarfRed", None, 0xC63F3B),
    ("BeanieTeal", None, 0x2F7482),
    ("AlpineGold", None, 0xE4B547),
    ("KnitScarfGreen", None, 0x3A6E4E),
    ("BroomStraw", None, 0xC8A55C),
]


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (((h >> 16) & 0xFF) / 255.0, ((h >> 8) & 0xFF) / 255.0, (h & 0xFF) / 255.0)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, r_mul: float = 1.0, g_mul: float = 1.0, b_mul: float = 1.0
) -> tuple[float, float, float, float]:
    v = max(0.70, min(1.0, v))
    return (
        max(0.68, clamp01(v * r_mul)),
        max(0.68, clamp01(v * g_mul)),
        max(0.68, clamp01(v * b_mul)),
        1.0,
    )


def load_shared_textures() -> dict[str, str]:
    out: dict[str, str] = {}
    for k, fname in SHARED_TEXTURES.items():
        p = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(p):
            raise FileNotFoundError(f"Missing shared texture: {p}")
        out[k] = p
    return out


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    img_cache: dict[str, bpy.types.Image] = {}
    for name, tex_key, flat_hex in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        if tex_key is not None:
            tex_n = nt.nodes.new("ShaderNodeTexImage")
            p = tex_paths[tex_key]
            if p not in img_cache:
                img = bpy.data.images.load(p, check_existing=True)
                img.colorspace_settings.name = "sRGB"
                img_cache[p] = img
            tex_n.image = img_cache[p]
            nt.links.new(tex_n.outputs["Color"], mix.inputs["A"])
        else:
            rgb = nt.nodes.new("ShaderNodeRGB")
            rgb.outputs["Color"].default_value = hex_lin_rgba(flat_hex or 0xCCCCCC)
            nt.links.new(rgb.outputs["Color"], mix.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        mats.append(mat)
    return mats


def _box_uv(p: Vector, n: Vector, scale: float = 0.8) -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if az >= ax and az >= ay:
        return (p.x * scale, p.y * scale)
    if ax >= ay:
        return (p.y * scale, p.z * scale)
    return (p.x * scale, p.z * scale)


def add_face(bm, uv, col, verts, expected_out: Vector, mat_idx: int, colors, uv_scale: float = 0.8):
    if len(verts) < 3:
        return None
    n = (verts[1].co - verts[0].co).cross(verts[2].co - verts[0].co)
    if n.length_squared < 1e-12:
        return None
    if n.dot(expected_out) < 0.0:
        verts = list(reversed(verts))
        colors = list(reversed(colors))
        n = -n
    n = n.normalized()
    try:
        f = bm.faces.new(verts)
    except ValueError:
        return None
    f.material_index = mat_idx
    f.smooth = True
    for i, loop in enumerate(f.loops):
        loop[uv].uv = _box_uv(loop.vert.co, n, uv_scale)
        loop[col] = colors[i]
    return f


def add_sculpted_sphere(
    bm, uv, col, center: Vector, rx: float, ry: float, rz: float,
    rings: int, segs: int, mat_idx: int, c_bot, c_top, wobble: float = 0.04, seed: float = 1.0
) -> None:
    """Outward-wound sculpted UV sphere with organic snow-packed irregularity."""
    def pt(theta: float, phi: float) -> Vector:
        st = math.sin(theta)
        ct = math.cos(theta)
        cp = math.cos(phi)
        sp = math.sin(phi)
        w = 1.0 + wobble * (
            math.sin(phi * 3.0 + seed) * math.sin(theta * 2.0)
            + 0.5 * math.cos(phi * 5.0 - seed * 1.7) * st
        )
        return Vector((center.x + rx * st * cp * w, center.y + ry * st * sp * w, center.z + rz * ct * w))

    def col_at(t_z: float):
        t = clamp01(t_z)
        return tuple(c_bot[k] + (c_top[k] - c_bot[k]) * t for k in range(4))

    top_v = bm.verts.new(Vector((center.x, center.y, center.z + rz)))
    bot_v = bm.verts.new(Vector((center.x, center.y, center.z - rz)))
    grid = []
    grid_c = []
    for ri in range(1, rings):
        theta = math.pi * ri / rings
        t_z = 0.5 * (1.0 + math.cos(theta))
        rc = col_at(t_z)
        row = [bm.verts.new(pt(theta, 2.0 * math.pi * si / segs)) for si in range(segs)]
        grid.append(row)
        grid_c.append(rc)

    # Top cap
    for si in range(segs):
        sj = (si + 1) % segs
        v0, v1, v2 = top_v, grid[0][si], grid[0][sj]
        out_n = ((v0.co + v1.co + v2.co) / 3.0 - center)
        add_face(bm, uv, col, [v0, v1, v2], out_n, mat_idx, [c_top, grid_c[0], grid_c[0]])
    # Mid bands
    for ri in range(len(grid) - 1):
        for si in range(segs):
            sj = (si + 1) % segs
            v0, v1, v2, v3 = grid[ri][si], grid[ri + 1][si], grid[ri + 1][sj], grid[ri][sj]
            out_n = ((v0.co + v1.co + v2.co + v3.co) / 4.0 - center)
            add_face(bm, uv, col, [v0, v1, v2, v3], out_n, mat_idx, [grid_c[ri], grid_c[ri + 1], grid_c[ri + 1], grid_c[ri]])
    # Bottom cap
    last = grid[-1]
    lc = grid_c[-1]
    for si in range(segs):
        sj = (si + 1) % segs
        v0, v1, v2 = bot_v, last[sj], last[si]
        out_n = ((v0.co + v1.co + v2.co) / 3.0 - center)
        add_face(bm, uv, col, [v0, v1, v2], out_n, mat_idx, [c_bot, lc, lc])


def add_cylinder(
    bm, uv, col, p0: Vector, p1: Vector, r0: float, r1: float, segs: int, mat_idx: int, c_bot, c_top
) -> None:
    d = p1 - p0
    if d.length < 1e-5:
        return
    ax = d.normalized()
    up = Vector((0, 0, 1)) if abs(ax.z) < 0.92 else Vector((1, 0, 0))
    u = ax.cross(up).normalized()
    v = ax.cross(u).normalized()
    ring0 = [bm.verts.new(p0 + (u * math.cos(2 * math.pi * i / segs) + v * math.sin(2 * math.pi * i / segs)) * r0) for i in range(segs)]
    ring1 = [bm.verts.new(p1 + (u * math.cos(2 * math.pi * i / segs) + v * math.sin(2 * math.pi * i / segs)) * r1) for i in range(segs)]
    add_face(bm, uv, col, list(reversed(ring0)), -ax, mat_idx, [c_bot] * segs)
    add_face(bm, uv, col, ring1, ax, mat_idx, [c_top] * segs)
    for i in range(segs):
        j = (i + 1) % segs
        ang = 2 * math.pi * (i + 0.5) / segs
        out_n = u * math.cos(ang) + v * math.sin(ang)
        add_face(bm, uv, col, [ring0[i], ring0[j], ring1[j], ring1[i]], out_n, mat_idx, [c_bot, c_bot, c_top, c_top])


def add_torus_scarf(
    bm, uv, col, center: Vector, major_r: float, minor_r: float, segs_maj: int, segs_min: int, mat_idx: int, c_lo, c_hi
) -> None:
    grid = []
    for i in range(segs_maj):
        phi = 2.0 * math.pi * i / segs_maj
        cp, sp = math.cos(phi), math.sin(phi)
        rad_dir = Vector((cp, sp, 0.0))
        ring_c = center + rad_dir * major_r
        row = []
        for j in range(segs_min):
            th = 2.0 * math.pi * j / segs_min
            p = ring_c + rad_dir * (minor_r * math.cos(th)) + Vector((0, 0, minor_r * math.sin(th) * 0.85))
            row.append(bm.verts.new(p))
        grid.append(row)
    for i in range(segs_maj):
        ni = (i + 1) % segs_maj
        phi = 2.0 * math.pi * (i + 0.5) / segs_maj
        rc = center + Vector((math.cos(phi), math.sin(phi), 0.0)) * major_r
        for j in range(segs_min):
            nj = (j + 1) % segs_min
            v0, v1, v2, v3 = grid[i][j], grid[ni][j], grid[ni][nj], grid[i][nj]
            fc = (v0.co + v1.co + v2.co + v3.co) / 4.0
            c0 = c_hi if v0.co.z >= center.z else c_lo
            c1 = c_hi if v1.co.z >= center.z else c_lo
            c2 = c_hi if v2.co.z >= center.z else c_lo
            c3 = c_hi if v3.co.z >= center.z else c_lo
            add_face(bm, uv, col, [v0, v1, v2, v3], fc - rc, mat_idx, [c0, c1, c2, c3])


def add_box(bm, uv, col, x0, x1, y0, y1, z0, z1, mat_idx, c_bot, c_top) -> None:
    pts = [
        Vector((x0, y0, z0)), Vector((x1, y0, z0)), Vector((x1, y1, z0)), Vector((x0, y1, z0)),
        Vector((x0, y0, z1)), Vector((x1, y0, z1)), Vector((x1, y1, z1)), Vector((x0, y1, z1)),
    ]
    vs = [bm.verts.new(p) for p in pts]
    cs = [c_bot] * 4 + [c_top] * 4
    for idxs, out_n in (
        ([0, 3, 2, 1], Vector((0, 0, -1))),
        ([4, 5, 6, 7], Vector((0, 0, 1))),
        ([0, 1, 5, 4], Vector((0, -1, 0))),
        ([1, 2, 6, 5], Vector((1, 0, 0))),
        ([2, 3, 7, 6], Vector((0, 1, 0))),
        ([3, 0, 4, 7], Vector((-1, 0, 0))),
    ):
        add_face(bm, uv, col, [vs[i] for i in idxs], out_n, mat_idx, [cs[i] for i in idxs])


def build_snowman(mats: list[bpy.types.Material], asset_id: str, variant_b: bool = False) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Bright alpine snow with cool-blue underside shadow (stays well above linear 0.27!)
    c_sn_lo = ao_col(0.82, 0.92, 0.96, 1.00)
    c_sn_hi = ao_col(1.00, 1.00, 1.00, 1.00)
    c_coal_lo = ao_col(0.76)
    c_coal_hi = ao_col(0.92)
    c_wd_lo = ao_col(0.78, 0.98, 0.90, 0.80)
    c_wd_hi = ao_col(0.96, 1.00, 0.94, 0.86)
    c_scarf_mat = MAT_SCARF_GREEN if variant_b else MAT_SCARF_RED

    # 1) Buried Packed-Snow Mound Base Skirt (Z = -0.65 .. +0.14 m) for slope grounding!
    add_cylinder(bm, uv, col, Vector((0, 0, -0.65)), Vector((0, 0, 0.04)), 0.96, 0.72, 14, MAT_SNOW, c_sn_lo, c_sn_hi)
    add_sculpted_sphere(bm, uv, col, Vector((0, 0, 0.04)), 0.90, 0.88, 0.22, 7, 16, MAT_SNOW, c_sn_lo, c_sn_hi, wobble=0.02, seed=2.1)

    # 2) 3-Tier Snow Body (chunky, playful travel-poster proportions!)
    # Base snowball
    add_sculpted_sphere(bm, uv, col, Vector((0.0, 0.0, 0.48)), 0.56, 0.54, 0.50, 10, 16, MAT_SNOW, c_sn_lo, c_sn_hi, wobble=0.035, seed=1.3 if not variant_b else 4.2)
    # Torso snowball
    mid_x = 0.03 if variant_b else -0.02
    add_sculpted_sphere(bm, uv, col, Vector((mid_x, 0.0, 1.08)), 0.42, 0.40, 0.38, 10, 14, MAT_SNOW, c_sn_lo, c_sn_hi, wobble=0.035, seed=2.7 if not variant_b else 5.1)
    # Head snowball
    hx = 0.05 if variant_b else 0.0
    hz = 1.56
    add_sculpted_sphere(bm, uv, col, Vector((hx, 0.0, hz)), 0.30, 0.29, 0.28, 9, 14, MAT_SNOW, c_sn_lo, c_sn_hi, wobble=0.03, seed=3.5 if not variant_b else 6.4)

    # 3) Face (+Y facing!) & Coal Belly Buttons
    # Chunky Carrot Nose pointing +Y (slightly jaunty upward tilt!)
    add_cylinder(
        bm, uv, col,
        Vector((hx, 0.25, hz + 0.01)),
        Vector((hx + (0.02 if variant_b else 0.0), 0.52, hz + 0.04)),
        0.055, 0.012, 8, MAT_CARROT, ao_col(0.86), ao_col(1.00),
    )
    # Coal Eyes
    for ex in (-0.10, 0.10):
        add_sculpted_sphere(bm, uv, col, Vector((hx + ex, 0.255, hz + 0.095)), 0.042, 0.035, 0.042, 5, 8, MAT_COAL, c_coal_lo, c_coal_hi, wobble=0.08, seed=ex * 7.0)
    # Cheerful 5-pebble coal smile arc
    for k in range(5):
        ang = -0.68 + k * 0.34
        sx = hx + math.sin(ang) * 0.13
        sz = hz - 0.06 - math.cos(ang) * 0.045
        sy = 0.255 + math.cos(ang) * 0.025
        add_sculpted_sphere(bm, uv, col, Vector((sx, sy, sz)), 0.026, 0.024, 0.026, 4, 6, MAT_COAL, c_coal_lo, c_coal_hi, wobble=0.05, seed=k)
    # 3 Coal Belly Buttons down torso (+Y front)
    for bz, by in ((1.22, 0.38), (1.06, 0.405), (0.89, 0.375)):
        add_sculpted_sphere(bm, uv, col, Vector((mid_x, by, bz)), 0.046, 0.034, 0.046, 5, 8, MAT_COAL, c_coal_lo, c_coal_hi, wobble=0.08, seed=bz * 5.0)

    # 4) Knit Scarf around neck + wind-fluttered trailing scarf tails
    add_torus_scarf(bm, uv, col, Vector((hx * 0.5, 0.0, 1.34)), 0.26, 0.075, 16, 8, c_scarf_mat, ao_col(0.82), ao_col(0.98))
    # Two scarf tails draping down front-left chest
    tail_s = 1.0 if variant_b else -1.0
    add_cylinder(bm, uv, col, Vector((tail_s * 0.16, 0.28, 1.32)), Vector((tail_s * 0.26, 0.40, 0.94)), 0.072, 0.085, 6, c_scarf_mat, ao_col(0.82), ao_col(0.98))
    add_cylinder(bm, uv, col, Vector((tail_s * 0.26, 0.40, 0.94)), Vector((tail_s * 0.28, 0.42, 0.86)), 0.085, 0.090, 6, MAT_GOLD, ao_col(0.88), ao_col(1.00))
    add_cylinder(bm, uv, col, Vector((tail_s * 0.08, 0.30, 1.30)), Vector((tail_s * 0.12, 0.41, 1.04)), 0.062, 0.072, 6, c_scarf_mat, ao_col(0.82), ao_col(0.98))

    # 5) Headwear (Variant A: Knit Pom-Pom Alpine Beanie | Variant B: Classic Charcoal Top Hat!)
    if not variant_b:
        # Cozy ribbed knit cuff + teal dome + gold stripe + fluffy pom-pom!
        add_torus_scarf(bm, uv, col, Vector((hx, -0.02, 1.74)), 0.26, 0.065, 14, 7, MAT_SCARF_RED, ao_col(0.84), ao_col(0.98))
        add_cylinder(bm, uv, col, Vector((hx, -0.02, 1.76)), Vector((hx - 0.03, -0.05, 1.90)), 0.26, 0.21, 12, MAT_HAT_TEAL, ao_col(0.84), ao_col(0.98))
        add_cylinder(bm, uv, col, Vector((hx - 0.03, -0.05, 1.88)), Vector((hx - 0.05, -0.07, 1.97)), 0.21, 0.14, 12, MAT_GOLD, ao_col(0.88), ao_col(1.00))
        add_cylinder(bm, uv, col, Vector((hx - 0.05, -0.07, 1.96)), Vector((hx - 0.07, -0.09, 2.06)), 0.14, 0.05, 12, MAT_HAT_TEAL, ao_col(0.84), ao_col(0.98))
        add_sculpted_sphere(bm, uv, col, Vector((hx - 0.08, -0.10, 2.11)), 0.085, 0.085, 0.085, 6, 10, MAT_SCARF_RED, ao_col(0.86), ao_col(1.00), wobble=0.10, seed=9.0)
    else:
        # Classic jaunty tilted charcoal top hat with alpine sun-yellow ribbon band!
        hat_b = Vector((hx + 0.03, -0.02, 1.75))
        hat_dir = Vector((0.12, -0.08, 0.99)).normalized()
        add_cylinder(bm, uv, col, hat_b, hat_b + hat_dir * 0.055, 0.36, 0.35, 14, MAT_COAL, c_coal_lo, c_coal_hi)
        add_cylinder(bm, uv, col, hat_b + hat_dir * 0.05, hat_b + hat_dir * 0.15, 0.23, 0.235, 14, MAT_GOLD, ao_col(0.88), ao_col(1.00))
        add_cylinder(bm, uv, col, hat_b + hat_dir * 0.14, hat_b + hat_dir * 0.44, 0.225, 0.255, 14, MAT_COAL, c_coal_lo, c_coal_hi)

    # 6) Gnarled Forked Twig Arms (+ Broom on Variant A)
    if not variant_b:
        # Left arm (-X) outstretched happily
        p_l0 = Vector((-0.34, 0.02, 1.16))
        p_l1 = Vector((-0.82, 0.16, 1.38))
        add_cylinder(bm, uv, col, p_l0, p_l1, 0.038, 0.024, 6, MAT_WOOD, c_wd_lo, c_wd_hi)
        add_cylinder(bm, uv, col, p_l1 - Vector((-0.14, 0.04, 0.06)), Vector((-0.94, 0.22, 1.54)), 0.022, 0.012, 5, MAT_WOOD, c_wd_lo, c_wd_hi)
        add_cylinder(bm, uv, col, p_l1 - Vector((-0.10, 0.02, 0.04)), Vector((-0.98, 0.26, 1.34)), 0.020, 0.011, 5, MAT_WOOD, c_wd_lo, c_wd_hi)
        # Right arm (+X) holding rustic alpine wooden broom!
        p_r0 = Vector((0.34, 0.04, 1.16))
        p_r1 = Vector((0.76, 0.24, 1.26))
        add_cylinder(bm, uv, col, p_r0, p_r1, 0.038, 0.026, 6, MAT_WOOD, c_wd_lo, c_wd_hi)
        add_cylinder(bm, uv, col, p_r1, Vector((0.88, 0.30, 1.36)), 0.020, 0.011, 5, MAT_WOOD, c_wd_lo, c_wd_hi)
        # Rustic wooden broom handle planted into the snow mound
        b_bot = Vector((0.68, 0.26, 0.18))
        b_top = Vector((0.84, 0.22, 1.88))
        add_cylinder(bm, uv, col, b_bot, b_top, 0.028, 0.026, 7, MAT_WOOD, c_wd_lo, c_wd_hi)
        # Broom straw whisk resting on the snow
        add_cylinder(bm, uv, col, Vector((0.65, 0.27, -0.08)), Vector((0.70, 0.25, 0.32)), 0.16, 0.06, 10, MAT_STRAW, ao_col(0.84), ao_col(0.98))
        add_cylinder(bm, uv, col, Vector((0.69, 0.25, 0.25)), Vector((0.70, 0.25, 0.32)), 0.072, 0.068, 8, MAT_SCARF_RED, ao_col(0.84), ao_col(0.98))
    else:
        # Both arms raised in a cheering wave for passing cyclists!
        for sx, z_up in ((-1.0, 1.56), (1.0, 1.62)):
            p0 = Vector((mid_x + sx * 0.35, 0.02, 1.15))
            p1 = Vector((mid_x + sx * 0.84, 0.18, z_up))
            add_cylinder(bm, uv, col, p0, p1, 0.038, 0.024, 6, MAT_WOOD, c_wd_lo, c_wd_hi)
            add_cylinder(bm, uv, col, p1 * 0.85 + p0 * 0.15, p1 + Vector((sx * 0.14, 0.06, 0.16)), 0.020, 0.011, 5, MAT_WOOD, c_wd_lo, c_wd_hi)
            add_cylinder(bm, uv, col, p1 * 0.88 + p0 * 0.12, p1 + Vector((sx * 0.18, 0.08, -0.02)), 0.018, 0.010, 5, MAT_WOOD, c_wd_lo, c_wd_hi)

    mesh = bpy.data.meshes.new(asset_id)
    bm.to_mesh(mesh)
    bm.free()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(52.0)
    mod.use_edge_sharp = True
    return obj


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_attributes=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_texture_dir="../textures",
        export_keep_originals=True,
    )
    with open(out_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    images = data.get("images", [])
    uri_to_idx: dict[str, int] = {}
    remap: dict[int, int] = {}
    new_images = []
    for i, img in enumerate(images):
        rel = f"../textures/{os.path.basename(img.get('uri', ''))}"
        if rel not in uri_to_idx:
            uri_to_idx[rel] = len(new_images)
            ni = dict(img)
            ni["uri"] = rel
            new_images.append(ni)
        remap[i] = uri_to_idx[rel]
    if images:
        data["images"] = new_images
        for tex in data.get("textures", []):
            if "source" in tex and tex["source"] in remap:
                tex["source"] = remap[tex["source"]]
    used_ext = set(data.get("extensionsUsed", []))
    used_ext.add("KHR_materials_specular")
    data["extensionsUsed"] = sorted(used_ext)
    for m in data.get("materials", []):
        m["doubleSided"] = False
        m["alphaMode"] = "OPAQUE"
        m.pop("alphaCutoff", None)
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["roughnessFactor"] = 0.96
        pbr["metallicFactor"] = 0.0
        m.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    for mesh in data.get("meshes", []):
        for prim in mesh.get("primitives", []):
            prim.get("attributes", {}).pop("COLOR_1", None)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return out_path


def verify_gltf(gltf_path: str) -> dict:
    with open(gltf_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    with open(os.path.join(os.path.dirname(gltf_path), data["buffers"][0]["uri"]), "rb") as f:
        buf = f.read()

    def read_acc(idx: int) -> np.ndarray:
        acc = data["accessors"][idx]
        bv = data["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        ct_map = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
        comp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
        dt = ct_map[acc["componentType"]]
        nc = comp_map[acc["type"]]
        arr = np.frombuffer(buf, dtype=dt, count=acc["count"] * nc, offset=off).reshape(acc["count"], nc)
        if acc.get("normalized") and dt == np.uint16:
            return arr.astype(np.float32) / 65535.0
        if acc.get("normalized") and dt == np.uint8:
            return arr.astype(np.float32) / 255.0
        return arr

    all_pos = []
    tris = 0
    min_c0, max_c0 = 1.0, 0.0
    for mesh in data["meshes"]:
        for prim in mesh["primitives"]:
            all_pos.append(read_acc(prim["attributes"]["POSITION"]))
            tris += len(read_acc(prim["indices"]).ravel()) // 3
            if "COLOR_0" in prim["attributes"]:
                c0 = read_acc(prim["attributes"]["COLOR_0"])[:, :3]
                min_c0 = min(min_c0, float(c0.min()))
                max_c0 = max(max_c0, float(c0.max()))
    cat = np.vstack(all_pos)
    return {
        "aabb_min": cat.min(axis=0).tolist(),
        "aabb_max": cat.max(axis=0).tolist(),
        "size": (cat.max(axis=0) - cat.min(axis=0)).tolist(),
        "tris": tris,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
    }


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.95
    return m


def _aim_camera(cam, loc: Vector, target: Vector, lens: float = 40.0) -> None:
    cam.location = loc
    cam.data.lens = lens
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = []
    for p in paths:
        im = bpy.data.images.load(p)
        w, h = im.size[0], im.size[1]
        imgs.append(np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4))
        bpy.data.images.remove(im)
    h, w, _ = imgs[0].shape
    canvas = np.zeros((h * 2, w * 2, 4), dtype=np.float32)
    canvas[h:, :w] = imgs[0]
    canvas[h:, w:] = imgs[1]
    canvas[:h, :w] = imgs[2]
    canvas[:h, w:] = imgs[3]
    canvas[h - 2 : h + 2, :, :3] = 0.08
    canvas[:, w - 2 : w + 2, :3] = 0.08
    out_img = bpy.data.images.new("_sheet", w * 2, h * 2, alpha=False)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)


def render_pair_preview(obj_a: bpy.types.Object, obj_b: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, "pp_snowman.png")
    obj_a.location = Vector((-1.15, 0.0, 0.0))
    obj_b.location = Vector((1.15, 0.0, 0.0))
    created = []
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0, 0, 0))
    ground = bpy.context.active_object
    ground.data.materials.append(_make_simple_mat("Snow", hex_lin_rgba(0xDCE6F0)))
    created.append(ground)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x7DA8C8)
        bg.inputs[1].default_value = 0.90

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.6
    sun.data.color = (1.0, 0.96, 0.90)
    sun.rotation_euler = (math.radians(42), 0.0, math.radians(145))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(-4.0, 5.0, 4.0))
    fill = bpy.context.active_object
    fill.data.energy = 160.0
    fill.data.size = 5.0
    fill.data.color = (0.82, 0.92, 1.0)
    created.append(fill)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    scene.camera = cam
    created.append(cam)

    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_pp_snowman_{i}.png") for i in range(4)]
    shots = [
        (Vector((0.0, 5.2, 1.6)), Vector((0.0, 0.0, 1.05)), 40.0),
        (Vector((3.8, 4.0, 1.8)), Vector((0.0, 0.0, 1.05)), 40.0),
        (Vector((-3.8, 4.0, 1.8)), Vector((0.0, 0.0, 1.05)), 40.0),
        (Vector((2.8, -4.4, 2.0)), Vector((0.0, 0.0, 1.05)), 40.0),
    ]
    for i, (loc, tgt, lens) in enumerate(shots):
        _aim_camera(cam, loc, tgt, lens)
        scene.render.filepath = tmps[i]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)

    _stitch_2x2(tmps, out_path)
    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    tex_paths = load_shared_textures()
    mats = make_materials(tex_paths)
    obj_a = build_snowman(mats, "pp_snowman", variant_b=False)
    p_a = export_gltf(obj_a, "pp_snowman")
    s_a = verify_gltf(p_a)

    obj_b = build_snowman(mats, "pp_snowman_b", variant_b=True)
    p_b = export_gltf(obj_b, "pp_snowman_b")
    s_b = verify_gltf(p_b)

    prev = render_pair_preview(obj_a, obj_b)
    print("=== pp_snowman & pp_snowman_b Summary ===")
    print(f"pp_snowman:   {p_a} | tris={s_a['tris']} | COLOR_0=[{s_a['min_color0_lin']:.4f},{s_a['max_color0_lin']:.4f}] | size={[round(v,3) for v in s_a['size']]}")
    print(f"pp_snowman_b: {p_b} | tris={s_b['tris']} | COLOR_0=[{s_b['min_color0_lin']:.4f},{s_b['max_color0_lin']:.4f}] | size={[round(v,3) for v in s_b['size']]}")
    print(f"Preview:      {prev}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
