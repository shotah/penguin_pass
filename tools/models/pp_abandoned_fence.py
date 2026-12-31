# SPDX-License-Identifier: CC0-1.0
"""Abandoned modular 4.00 m weathered split-rail fence for Penguin Pass (`pp_abandoned_fence`).

Stage 3 High-Detail Craftsmanship Pass — Lonely Road abandoned roadside prop:
Drop-in modular match for `FENCE_TILE_M = 4.0` along Blender X (`glTF X`),
exact span `-2.00 .. +2.00 m`, nominal height `~1.09 m` above ground, with
buried timber roots extending down to Blender `Z = -0.80 m` (`glTF Y = -0.80 m`)
so posts and plunging rails never float on 30-degree slopes
(`origin_at_base: false`, `lift_m: 0.0`).

Stage 3 high-detail craftsmanship upgrades (preserving Stage 2 modular span,
buried roots, plunging rails, strict matte PBR & single-material 1 draw call):
1. Rusted iron hardware & mending bands (~2 cm graphic thickness, warm dark
   slate-rust `COLOR_0` tint >= 0.27 linear on the shared material):
   - Bent rusted-iron mending strap with 2 proud beveled square bolt heads
     wrapped around the tilting center post's lower rail joint.
   - Chunky forged iron U-staples and proud / backed-out square-head spikes
     at the post-rail connections.
   - Weathered rusted-iron gate-latch U-staple and crookedly hanging forged
     ring off the left post (`X = -1.85 m`).
2. Sculpted mortise notches & weather-checked timber:
   - Recessed dark rail-mortise notches on the posts, highlighted by an empty
     torn upper mortise pocket on the snapped right post where the upper rail
     ripped out and dropped below.
   - Beveled 7-sided split-cedar rails with subtle recessed axial seasoning
     checks along the sunlit front-upper bevel.
3. Grounded post-base storytelling (zero floating on 30-deg slopes):
   - Three faceted weathered alpine fieldstones wedged beside the tilting
     center post collar, buried down to `Z = -0.35 m`.
   - Small snapped wooden splinter/wedge half-buried near the right post base,
     buried down to `Z = -0.30 m`.
4. Shading & AO polish:
   - Default smooth shading (`face.smooth = True`) with selective 45-degree
     sharp-crease edge splits (`bmesh.ops.split_edges`), tuned sunlit-top vs
     cool-shadow underside `COLOR_0` gradient separating driftwood, rust iron,
     weathered granite, and moss-tinted post bases.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_abandoned_fence.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_abandoned_fence"

# ---------------------------------------------------------------------------
# Geometric & material constants (Blender coords: X along fence, Y depth, Z up)
# ---------------------------------------------------------------------------

FENCE_HALF_LEN = 2.00       # Exact 4.000 m modular span along X (-2.00..+2.00)
FENCE_ROOT_Z = -0.80        # Buried post roots down to glTF Y = -0.80 m
FENCE_NOMINAL_TOP_Z = 1.09  # Left weathered post peak height (~1.05..1.12 m)
RAIL_LOW_Z = 0.43           # Lower rail modular end height at X = +-2.00
RAIL_HIGH_Z = 0.89          # Upper rail left-post height

ROUGHNESS_MATTE = 0.96      # Strict travel-poster matte wood roughness
TEX_NAME = "abandoned_fence_wood.png"
TEX_SIZE = 512


# ---------------------------------------------------------------------------
# Palette & colour helpers (painted sRGB >= 0.57 => linear COLOR_0 >= 0.285)
# ---------------------------------------------------------------------------


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_lum(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def safe_srgb(c: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """Guarantee painted sRGB vertex colour stays >= 0.57 (linear COLOR_0 >= 0.28)."""
    return (
        max(0.57, clamp01(c[0])),
        max(0.57, clamp01(c[1])),
        max(0.57, clamp01(c[2])),
        1.0,
    )


def lerp_rgba(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    t: float,
) -> tuple[float, float, float, float]:
    t = clamp01(t)
    return safe_srgb((
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
        1.0,
    ))


def mul_rgba(
    c: tuple[float, float, float, float],
    tint: tuple[float, float, float],
) -> tuple[float, float, float, float]:
    return safe_srgb((
        c[0] * tint[0],
        c[1] * tint[1],
        c[2] * tint[2],
        1.0,
    ))


# ---------------------------------------------------------------------------
# Deterministic periodic noise & 512x512 seamless sun-bleached driftwood timber
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def _hash2(x: int, y: int, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def _vnoise(u: float, v: float, px: int, py: int, seed: float) -> float:
    x = u * px
    y = v * py
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % px, (ix + 1) % px
    y0, y1 = iy % py, (iy + 1) % py
    a = _hash2(x0, y0, seed)
    b = _hash2(x1, y0, seed)
    c = _hash2(x0, y1, seed)
    d = _hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm(u: float, v: float, fx: int, fy: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _vnoise(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def generate_texture() -> str:
    """Generate 512x512 seamless matte painterly sun-bleached driftwood /
    grey-taupe weathered cedar texture (`abandoned_fence_wood.png`), strictly
    within sRGB luminance [0.18, 0.88]. Features crisp lengthwise dry seasoning
    checks, sun-silvered fiber bands, and subtle pale dusty-lichen mottling."""
    os.makedirs(TEX_DIR, exist_ok=True)

    driftwood_silver = hex_srgb(0xA6A096)   # Primary sun-bleached silver-taupe
    dry_ash_taupe = hex_srgb(0x766F64)      # Deeper weathered grey-umber grain troughs
    bleached_chalk = hex_srgb(0xC9C4BA)     # Sun-baked pale silvered fiber ridges
    aged_heartwood = hex_srgb(0x9A8C77)     # Subtle dry prairie cedar undertone
    pale_lichen = hex_srgb(0x9EA593)        # Very subtle dry weathered sage-lichen patina
    check_groove = hex_srgb(0x4E4841)       # Crisp lengthwise dry-check fissures

    # Periodic lengthwise check fissure U-centres (broad, clean, painterly for 800p)
    check_specs = (
        (0.11, 0.014, 71.0),
        (0.32, 0.010, 83.4),
        (0.56, 0.015, 97.2),
        (0.76, 0.011, 113.5),
        (0.91, 0.013, 129.1),
    )

    img = bpy.data.images.new(TEX_NAME, TEX_SIZE, TEX_SIZE, alpha=False)
    buf = [0.0] * (TEX_SIZE * TEX_SIZE * 4)
    lum_min = 1.0
    lum_max = 0.0
    lum_sum = 0.0

    inv_sz = 1.0 / TEX_SIZE
    two_pi = 2.0 * math.pi

    for y in range(TEX_SIZE):
        v = y * inv_sz
        for x in range(TEX_SIZE):
            u = x * inv_sz

            # 4 broad hand-split cedar board zones across U with smooth organic blending
            strip_f = (u * 4.0) % 4.0
            s0 = int(strip_f) % 4
            s1 = (s0 + 1) % 4
            frac = strip_f - math.floor(strip_f)
            blend = clamp01((frac - 0.82) / 0.18)
            blend = blend * blend * (3.0 - 2.0 * blend)

            h_tone = _hash2(s0, 4, 7.3) * (1.0 - blend) + _hash2(s1, 4, 7.3) * blend
            h_bleach = _hash2(s0 + 9, 11, 15.1) * (1.0 - blend) + _hash2(s1 + 9, 11, 15.1) * blend

            # Periodic warp along V (painterly dry split-rail grain, zero photo noise)
            warp = (_fbm(u, v, 3, 2, 2, 12.4) - 0.5) * 0.072
            u_w = (u + warp) % 1.0

            # Lengthwise sun-bleached cedar fiber bands
            band_broad = _fbm(u_w, v, 8, 2, 3, 21.7)
            band_fine = _fbm(u_w, v, 20, 3, 2, 37.9)
            ring_wave = 0.5 + 0.5 * math.sin((u_w * 6.0 + band_broad * 1.65) * two_pi)
            ring_soft = ring_wave * ring_wave * (3.0 - 2.0 * ring_wave)

            # Macro sun-bleach & faint dusty lichen weathering patches
            weather_patch = _fbm(u, v, 2, 3, 2, 53.3)
            lichen_patch = _fbm(u, v, 4, 4, 2, 149.6)
            bleach_mix = clamp01(0.20 + 0.34 * h_bleach + 0.30 * (weather_patch - 0.45))

            warm_mix = clamp01(0.15 + 0.22 * (1.0 - h_bleach) * (0.5 + 0.5 * band_fine))
            base_r = driftwood_silver[0] * (1.0 - warm_mix) + aged_heartwood[0] * warm_mix
            base_g = driftwood_silver[1] * (1.0 - warm_mix) + aged_heartwood[1] * warm_mix
            base_b = driftwood_silver[2] * (1.0 - warm_mix) + aged_heartwood[2] * warm_mix

            # Crisp graphic fiber ridge vs trough separation
            ridge = clamp01(0.48 * band_broad + 0.32 * ring_soft + 0.20 * band_fine)
            if ridge < 0.48:
                t_low = ridge / 0.48
                r = dry_ash_taupe[0] * (1.0 - t_low) + base_r * t_low
                g = dry_ash_taupe[1] * (1.0 - t_low) + base_g * t_low
                b = dry_ash_taupe[2] * (1.0 - t_low) + base_b * t_low
            else:
                t_hi = ((ridge - 0.48) / 0.52) * (0.58 + 0.42 * bleach_mix)
                r = base_r * (1.0 - t_hi) + bleached_chalk[0] * t_hi
                g = base_g * (1.0 - t_hi) + bleached_chalk[1] * t_hi
                b = base_b * (1.0 - t_hi) + bleached_chalk[2] * t_hi

            tone = 0.91 + 0.16 * h_tone
            r *= tone
            g *= tone
            b *= tone

            # Subtle pale sage-lichen patina in occasional weathered pockets
            if lichen_patch > 0.64:
                lm = clamp01((lichen_patch - 0.64) * 1.45) * 0.28
                r = r * (1.0 - lm) + pale_lichen[0] * lm
                g = g * (1.0 - lm) + pale_lichen[1] * lm
                b = b * (1.0 - lm) + pale_lichen[2] * lm

            # Crisp lengthwise dry seasoning checks that open & taper organically along V
            check_dark = 0.0
            check_rim = 0.0
            for cu, base_w, seed in check_specs:
                du = ((u_w - cu + 0.5) % 1.0) - 0.5
                adu = abs(du)
                if adu < base_w * 2.4:
                    v_env = _vnoise(cu * 1.9, v, 2, 3, seed)
                    if v_env > 0.34:
                        width = base_w * (0.65 + 0.90 * (v_env - 0.34))
                        if adu < width:
                            f_chk = 1.0 - (adu / width)
                            f_chk = f_chk * f_chk * (3.0 - 2.0 * f_chk)
                            strength = clamp01((v_env - 0.34) * 2.2) * 0.72 * f_chk
                            if strength > check_dark:
                                check_dark = strength
                        elif du > 0.0 and adu < width * 1.85:
                            # Subtle pale bleached ridge along one lip of the dry crack
                            f_rim = 1.0 - ((adu - width) / (width * 0.85))
                            f_rim = f_rim * f_rim * (3.0 - 2.0 * f_rim)
                            rim_s = clamp01((v_env - 0.34) * 1.8) * 0.18 * f_rim
                            if rim_s > check_rim:
                                check_rim = rim_s

            if check_rim > 0.0:
                r = r * (1.0 - check_rim) + bleached_chalk[0] * check_rim
                g = g * (1.0 - check_rim) + bleached_chalk[1] * check_rim
                b = b * (1.0 - check_rim) + bleached_chalk[2] * check_rim
            if check_dark > 0.0:
                r = r * (1.0 - check_dark) + check_groove[0] * check_dark
                g = g * (1.0 - check_dark) + check_groove[1] * check_dark
                b = b * (1.0 - check_dark) + check_groove[2] * check_dark

            r, g, b = clamp01(r), clamp01(g), clamp01(b)
            lum = srgb_lum((r, g, b))
            if lum < lum_min:
                lum_min = lum
            if lum > lum_max:
                lum_max = lum
            lum_sum += lum
            i = (y * TEX_SIZE + x) * 4
            buf[i : i + 4] = (r, g, b, 1.0)

    avg = lum_sum / (TEX_SIZE * TEX_SIZE)
    assert 0.18 <= lum_min and lum_max <= 0.88, (
        f"{TEX_NAME}: sRGB luma [{lum_min:.4f}, {lum_max:.4f}] outside [0.18, 0.88]"
    )
    img.pixels.foreach_set(buf)
    img.update()
    path = os.path.join(TEX_DIR, TEX_NAME)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} ({TEX_SIZE}x{TEX_SIZE}, luma min={lum_min:.3f} avg={avg:.3f} max={lum_max:.3f})")
    return path


# ---------------------------------------------------------------------------
# Manifold closed-shell BMesh builders (outward-wound, safe linear COLOR_0)
# ---------------------------------------------------------------------------


def _face_normal_verts(verts: list[bmesh.types.BMVert]) -> Vector:
    a = verts[1].co - verts[0].co
    b = verts[2].co - verts[0].co
    n = a.cross(b)
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _add_shell_face(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    uvs: list[tuple[float, float]],
    cols: list[tuple[float, float, float, float]],
    expected_normal: Vector,
    material: int = 0,
) -> None:
    """Add one manifold face using existing shared BMVerts; flips winding if
    the computed normal disagrees with expected_normal."""
    vs = list(verts)
    us = list(uvs)
    cs = [safe_srgb(c) for c in cols]
    exp = expected_normal.normalized() if expected_normal.length > 1e-8 else Vector((0, 0, 1))
    if _face_normal_verts(vs).dot(exp) < 0.0:
        vs.reverse()
        us.reverse()
        cs.reverse()
    face = bm.faces.new(vs)
    face.material_index = material
    face.smooth = True
    for loop, uv_val, c_val in zip(face.loops, us, cs):
        loop[uv_layer].uv = uv_val
        loop[col_layer] = c_val


def _chamfer_ring_2d(hx: float, hy: float, chamfer: float, rot_z: float = 0.0) -> list[tuple[float, float]]:
    """8-vertex CCW chamfered rough-hewn timber cross-section in local XY."""
    c = min(chamfer, hx * 0.44, hy * 0.44)
    raw = [
        (-hx + c, -hy),
        (hx - c, -hy),
        (hx, -hy + c),
        (hx, hy - c),
        (hx - c, hy),
        (-hx + c, hy),
        (-hx, hy - c),
        (-hx, -hy + c),
    ]
    if abs(rot_z) > 1e-6:
        cr, sr = math.cos(rot_z), math.sin(rot_z)
        return [(dx * cr - dy * sr, dx * sr + dy * cr) for dx, dy in raw]
    return raw


def _shade_by_normal(
    n: Vector,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Blend pale sun-bleached top highlight, weathered grey sides, and cool shaded underside."""
    if n.z >= 0.0:
        return lerp_rgba(col_side, col_top, n.z ** 0.72)
    return lerp_rgba(col_side, col_bot, (-n.z) ** 0.78)


def add_splinter_shard(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base_center: Vector,
    axis_dir: Vector,
    right_dir: Vector,
    up_dir: Vector,
    root_embed: float,
    tip_length: float,
    base_hr: float,
    base_hu: float,
    tip_hr: float,
    tip_hu: float,
    tip_skew_r: float,
    tip_skew_u: float,
    col_outer: tuple[float, float, float, float],
    col_heart: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    u_offset: float = 0.0,
    material: int = 0,
    ground_rot_ao: bool = False,
) -> None:
    """Watertight 4-sided asymmetric tapered wood splinter shard (2 stations +
    sheared chisel tip, NOT a symmetrical needle cone). Embedded by `root_embed`
    inside the parent post, rail, or soil so joints have zero gaps and zero coplanar faces."""
    ad = axis_dir.normalized()
    rd = right_dir.normalized()
    ud = up_dir.normalized()

    p0 = base_center - ad * root_embed
    p1 = base_center + ad * (tip_length * 0.55) + rd * (tip_skew_r * 0.45) + ud * (tip_skew_u * 0.45)
    p2 = base_center + ad * tip_length + rd * tip_skew_r + ud * tip_skew_u

    # Staggered bevelled chisel offsets along the tip so each shard ends in a crisp broken wood edge
    def make_ring(c: Vector, hr: float, hu: float, jag_d: tuple[float, float, float, float]) -> list[bmesh.types.BMVert]:
        pts = [
            c - rd * hr - ud * hu + ad * jag_d[0],
            c + rd * hr - ud * hu + ad * jag_d[1],
            c + rd * hr + ud * hu + ad * jag_d[2],
            c - rd * hr + ud * hu + ad * jag_d[3],
        ]
        return [bm.verts.new(p) for p in pts]

    r0 = make_ring(p0, base_hr, base_hu, (0.0, 0.0, 0.0, 0.0))
    r1 = make_ring(p1, 0.5 * (base_hr + tip_hr) * 1.05, 0.5 * (base_hu + tip_hu) * 1.05, (-0.008, 0.006, 0.010, -0.004))
    r2 = make_ring(p2, tip_hr, tip_hu, (-0.016, 0.014, 0.022, -0.008))

    rings = [r0, r1, r2]
    mids = [p0, p1, p2]
    vs_arc = [0.0, 0.22, 0.44]

    def gnd_tint(c_in: tuple[float, float, float, float], z_val: float) -> tuple[float, float, float, float]:
        if not ground_rot_ao:
            return c_in
        if z_val <= 0.03:
            return lerp_rgba(c_in, (0.58, 0.57, 0.57, 1.0), 0.78)
        if z_val <= 0.11:
            t_m = 1.0 - (z_val - 0.03) / 0.08
            return lerp_rgba(c_in, (0.71, 0.78, 0.67, 1.0), 0.35 * t_m)
        return c_in

    for k in range(2):
        ra, rb = rings[k], rings[k + 1]
        seg_mid = 0.5 * (mids[k] + mids[k + 1])
        for i in range(4):
            j = (i + 1) % 4
            quad = [ra[i], ra[j], rb[j], rb[i]]
            f_mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            out_n = (f_mid - seg_mid).normalized()
            # Brighter exposed dry heartwood on upper/inner shear faces, weathered outer on sides
            c_base = _shade_by_normal(out_n, col_heart, col_outer, col_bot)
            c_a = gnd_tint(lerp_rgba(c_base, col_heart, 0.35 if k == 0 else 0.65), mids[k].z)
            c_b = gnd_tint(lerp_rgba(c_base, col_heart, 0.65 if k == 0 else 0.90), mids[k + 1].z)
            u0 = u_offset + i * 0.22
            u1 = u_offset + (i + 1) * 0.22
            uvs = [(u0, vs_arc[k]), (u1, vs_arc[k]), (u1, vs_arc[k + 1]), (u0, vs_arc[k + 1])]
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_a, c_a, c_b, c_b], out_n, material)

    # Embedded root cap (-ad)
    c_root = gnd_tint(col_outer, p0.z)
    _add_shell_face(
        bm, uv_layer, col_layer,
        [r0[0], r0[3], r0[2], r0[1]],
        [(u_offset, 0.0), (u_offset + 0.1, 0.0), (u_offset + 0.1, 0.1), (u_offset, 0.1)],
        [c_root] * 4, -ad, material,
    )
    # Jagged chisel tip cap (+ad, pale exposed dry heartwood)
    _add_shell_face(
        bm, uv_layer, col_layer,
        [r2[0], r2[1], r2[2], r2[3]],
        [(u_offset, 0.44), (u_offset + 0.1, 0.44), (u_offset + 0.1, 0.54), (u_offset, 0.54)],
        [col_heart] * 4, ad, material,
    )


def add_weathered_post(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    rings_spec: list[tuple[Vector, float, float, float, tuple[float, float, float, float], float, list[float] | None]],
    cap_mode: str,
    cap_z_offset: float,
    col_cap: tuple[float, float, float, float],
    col_side_top: tuple[float, float, float, float],
    col_bot_tint: tuple[float, float, float, float],
    u_offset: float = 0.0,
    uv_v_scale: float = 0.68,
    material: int = 0,
    post_shards: list[tuple[float, float, float, float, float, float, float]] | None = None,
    ring_indents: dict[int, dict[int, tuple[float, float]]] | None = None,
    mortise_dark_quads: dict[int, set[int]] | None = None,
) -> None:
    """Build a watertight manifold 8-sided rough-hewn timber post supporting:
    - `cap_mode == "weathered_flat"`: slightly crowned, asymmetrical worn post top
      (not a sharp brand-new pyramid).
    - `cap_mode == "snapped"`: oblique rough-sheared fracture shelf plus stepped
      multi-shard jagged vertical timber splinters (`post_shards`).
    - Optional `ring_indents` & `mortise_dark_quads`: sculpted recessed rail-mortise
      notches and empty torn mortise pockets directly in the manifold post shell.

    rings_spec entries:
      (center_pos, hx, hy, chamfer, srgb_col, twist_rad, z_jags_or_None)
    ordered from root bottom (Z = -0.80) upward to the top shoulder ring.
    """
    n_sides = 8
    ring_verts: list[list[bmesh.types.BMVert]] = []
    ring_centers: list[Vector] = []
    ring_cols: list[tuple[float, float, float, float]] = []

    for r_idx, (center, hx, hy, ch, c_ring, twist, z_jags) in enumerate(rings_spec):
        pts_2d = _chamfer_ring_2d(hx, hy, ch, rot_z=twist)
        ind_map = ring_indents.get(r_idx) if ring_indents else None
        verts_k = []
        for idx, (dx, dy) in enumerate(pts_2d):
            if ind_map and idx in ind_map:
                dx += ind_map[idx][0]
                dy += ind_map[idx][1]
            dz = z_jags[idx] if z_jags is not None else 0.0
            verts_k.append(bm.verts.new(Vector((center.x + dx, center.y + dy, center.z + dz))))
        ring_verts.append(verts_k)
        ring_centers.append(center)
        ring_cols.append(c_ring)

    # Bottom root cap (flat at Z = -0.80, strictly downward normal)
    r0 = ring_verts[0]
    c0 = ring_centers[0]
    col_root = ring_cols[0]
    for i in range(1, n_sides - 1):
        tri = [r0[0], r0[i + 1], r0[i]]
        uvs = [(u_offset + 0.12 + 0.18 * (v.co.x - c0.x), 0.12 + 0.18 * (v.co.y - c0.y)) for v in tri]
        _add_shell_face(
            bm, uv_layer, col_layer, tri, uvs, [col_root] * 3, Vector((0.0, 0.0, -1.0)), material
        )

    c_mortise_shadow = (0.58, 0.57, 0.57, 1.0)
    c_mortise_ledge = (0.63, 0.61, 0.59, 1.0)

    # Side wall lofts between consecutive rings
    for k in range(len(ring_verts) - 1):
        ra, rb = ring_verts[k], ring_verts[k + 1]
        ca, cb = ring_cols[k], ring_cols[k + 1]
        dark_set = mortise_dark_quads.get(k) if mortise_dark_quads else None
        for i in range(n_sides):
            j = (i + 1) % n_sides
            quad = [ra[i], ra[j], rb[j], rb[i]]
            mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            # CCW rings ordered upward (rb above ra) always yield outward winding on [ra[i], ra[j], rb[j], rb[i]]
            exp = _face_normal_verts(quad)

            if dark_set and i in dark_set:
                # Deep recessed dark rail-mortise pocket interior / torn notch floor
                c_m = c_mortise_ledge if exp.z > 0.35 else c_mortise_shadow
                ca_f = c_m
                cb_f = c_m
            else:
                # Directional travel-poster shading + clearer sage-moss band near Z = 0.06..0.24
                face_tint = (1.0, 1.0, 1.0)
                if exp.z < -0.22:
                    face_tint = (0.78, 0.81, 0.88)
                elif exp.z > 0.22:
                    face_tint = (1.08, 1.06, 1.01)
                elif abs(exp.x) > 0.42 and abs(exp.y) > 0.42:
                    face_tint = (1.05, 1.03, 0.99) if exp.y < 0.0 else (0.91, 0.93, 0.98)

                # Distinct cool sage-moss tint on shady/lower facets near ground collar
                if 0.04 <= mid.z <= 0.25 and exp.y > 0.05:
                    face_tint = (face_tint[0] * 0.93, face_tint[1] * 1.05, face_tint[2] * 0.89)

                ca_f = mul_rgba(ca, face_tint)
                cb_f = mul_rgba(cb, face_tint)

            u0 = u_offset + i / n_sides
            u1 = u_offset + (i + 1) / n_sides
            va_i = (ra[i].co.z - FENCE_ROOT_Z) * uv_v_scale
            va_j = (ra[j].co.z - FENCE_ROOT_Z) * uv_v_scale
            vb_j = (rb[j].co.z - FENCE_ROOT_Z) * uv_v_scale
            vb_i = (rb[i].co.z - FENCE_ROOT_Z) * uv_v_scale
            uvs = [(u0, va_i), (u1, va_j), (u1, vb_j), (u0, vb_i)]
            _add_shell_face(
                bm, uv_layer, col_layer, quad, uvs, [ca_f, ca_f, cb_f, cb_f], exp, material
            )

    r_top = ring_verts[-1]
    cen_top = ring_centers[-1]

    if cap_mode == "weathered_flat":
        # Inset chamfered worn crown ring + flat weathered top (reads like real aged split timber)
        top_hx = rings_spec[-1][1] * 0.68
        top_hy = rings_spec[-1][2] * 0.68
        top_ch = rings_spec[-1][3] * 0.68
        top_twist = rings_spec[-1][5]
        z_jags_top = rings_spec[-1][6]
        pts_in = _chamfer_ring_2d(top_hx, top_hy, top_ch, rot_z=top_twist)
        r_crown = []
        for idx, (dx, dy) in enumerate(pts_in):
            dz = (z_jags_top[idx] * 0.55) if z_jags_top is not None else 0.0
            r_crown.append(bm.verts.new(Vector((cen_top.x + dx, cen_top.y + dy, cen_top.z + cap_z_offset + dz))))

        c_bevel = lerp_rgba(ring_cols[-1], col_cap, 0.55)
        for i in range(n_sides):
            j = (i + 1) % n_sides
            quad = [r_top[i], r_top[j], r_crown[j], r_crown[i]]
            mid = (r_top[i].co + r_top[j].co + r_crown[j].co + r_crown[i].co) * 0.25
            out_hint = Vector((mid.x - cen_top.x, mid.y - cen_top.y, 0.72)).normalized()
            u0 = u_offset + i / n_sides
            u1 = u_offset + (i + 1) / n_sides
            uvs = [
                (u0, (r_top[i].co.z - FENCE_ROOT_Z) * uv_v_scale),
                (u1, (r_top[j].co.z - FENCE_ROOT_Z) * uv_v_scale),
                (u1, (r_crown[j].co.z - FENCE_ROOT_Z) * uv_v_scale),
                (u0, (r_crown[i].co.z - FENCE_ROOT_Z) * uv_v_scale),
            ]
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_bevel, c_bevel, col_cap, col_cap], out_hint, material)

        # Flat weathered top cap
        for i in range(1, n_sides - 1):
            tri = [r_crown[0], r_crown[i], r_crown[i + 1]]
            uvs = [(u_offset + 0.15 + 1.8 * (v.co.x - cen_top.x), 0.15 + 1.8 * (v.co.y - cen_top.y)) for v in tri]
            _add_shell_face(bm, uv_layer, col_layer, tri, uvs, [col_cap] * 3, Vector((0.0, 0.0, 1.0)), material)
    else:
        # "snapped": oblique sheared fracture shelf (NO symmetrical pencil cone!)
        # Off-center stepped break vertex sitting slightly recessed in the fractured core
        avg_z = sum(v.co.z for v in r_top) / n_sides
        v_core = bm.verts.new(Vector((cen_top.x + 0.012, cen_top.y + 0.006, avg_z + cap_z_offset)))
        c_core = lerp_rgba(col_cap, col_side_top, 0.18)
        for i in range(n_sides):
            j = (i + 1) % n_sides
            tri = [r_top[i], r_top[j], v_core]
            out_hint = Vector((0.0, 0.0, 1.0))
            uvs = [
                (u_offset + 0.18 + 1.9 * (r_top[i].co.x - cen_top.x), 0.20 + 1.9 * (r_top[i].co.y - cen_top.y)),
                (u_offset + 0.18 + 1.9 * (r_top[j].co.x - cen_top.x), 0.20 + 1.9 * (r_top[j].co.y - cen_top.y)),
                (u_offset + 0.18, 0.20),
            ]
            # Keep the torn mortise lip dark inside and pale heartwood on the splinter rim
            c_t = c_mortise_ledge if (ring_indents and (len(rings_spec) - 1) in ring_indents and i in (5, 6, 7)) else col_cap
            _add_shell_face(bm, uv_layer, col_layer, tri, uvs, [c_t, c_t, c_core], out_hint, material)

        # Stepped multi-shard jagged vertical cedar splinters sprouting from the snapped rim!
        if post_shards:
            post_axis = (ring_centers[-1] - ring_centers[-2]).normalized()
            r_dir = Vector((1.0, 0.0, 0.0))
            u_dir = post_axis.cross(r_dir).normalized()
            r_dir = u_dir.cross(post_axis).normalized()
            for idx, (ox, oy, oz, length, hr, hu, skew_x) in enumerate(post_shards):
                base_p = cen_top + Vector((ox, oy, oz))
                add_splinter_shard(
                    bm, uv_layer, col_layer,
                    base_center=base_p,
                    axis_dir=post_axis,
                    right_dir=r_dir,
                    up_dir=u_dir,
                    root_embed=0.055,
                    tip_length=length,
                    base_hr=hr,
                    base_hu=hu,
                    tip_hr=hr * 0.36,
                    tip_hu=hu * 0.32,
                    tip_skew_r=skew_x,
                    tip_skew_u=0.004 * (1 if idx % 2 == 0 else -1),
                    col_outer=col_side_top,
                    col_heart=col_cap,
                    col_bot=col_bot_tint,
                    u_offset=u_offset + 0.13 * idx,
                    material=material,
                )


def _hewn_beam_ring(
    center: Vector,
    right: Vector,
    up: Vector,
    hy: float,
    hz: float,
    bevel_frac: float = 0.28,
    roll_rad: float = 0.0,
    tangent: Vector | None = None,
    long_jags: tuple[float, ...] | None = None,
    axial_check: bool = True,
) -> list[Vector]:
    """7-sided beveled hand-hewn split-cedar cross-section (CCW looking down -tangent)
    with a subtle recessed axial seasoning-check cleft along the front-upper bevel."""
    by = hy * (1.0 - bevel_frac)
    chk_y = -hy * (0.71 if axial_check else 0.90)
    pts_2d = [
        (-by, -hz),         # 0: front-bottom bevel
        (by, -hz),          # 1: back-bottom bevel
        (hy, 0.0),          # 2: back mid-ridge
        (by, hz),           # 3: back-top bevel
        (-by, hz),          # 4: front-top bevel
        (chk_y, hz * 0.26), # 5: recessed front-upper axial seasoning-check cleft
        (-hy, -hz * 0.14),  # 6: front lower ridge
    ]
    if abs(roll_rad) > 1e-6:
        cr, sr = math.cos(roll_rad), math.sin(roll_rad)
        r_vec = right * cr + up * sr
        u_vec = -right * sr + up * cr
    else:
        r_vec = right
        u_vec = up

    out = []
    for idx, (ly, lz) in enumerate(pts_2d):
        p = center + r_vec * ly + u_vec * lz
        if tangent is not None and long_jags is not None:
            p = p + tangent * long_jags[idx]
        out.append(p)
    return out


def add_hewn_beam(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    stations: list[tuple[Vector, float, float, float, float]],
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    u_offset: float = 0.0,
    uv_v_scale: float = 0.42,
    material: int = 0,
    square_start: bool = False,
    square_end: bool = False,
    splinter_start_shards: list[tuple[float, float, float, float, float, float]] | None = None,
    splinter_end_shards: list[tuple[float, float, float, float, float, float]] | None = None,
    col_splinter: tuple[float, float, float, float] | None = None,
    ground_rot_ao: bool = False,
) -> None:
    """Build a watertight manifold 7-sided rough-hewn split-cedar rail with
    subtle beveled axial checks along a list of stations:
      (center_pos, half_width_y, half_height_z, ao_mult, roll_rad).

    Supports:
    - Flush YZ ends (`square_start` / `square_end`) for modular 4.00 m tiling.
    - Asymmetric oblique shear breaks + stepped multi-shard wood splinters
      (`splinter_start_shards` / `splinter_end_shards`: list of
      `(dy_off, dz_off, length, hr, hu, skew_z)` in local frame) — zero pencil cones!
    - Optional localized ground-collar rot/moss tint (`ground_rot_ao=True`) where
      a plunging or fallen rail enters the dirt around `Z = 0.0`.
    """
    n_st = len(stations)
    assert n_st >= 2
    n_sides = 7

    ring_verts: list[list[bmesh.types.BMVert]] = []
    arc_v: list[float] = [0.0]
    for k in range(1, n_st):
        arc_v.append(arc_v[-1] + (stations[k][0] - stations[k - 1][0]).length * uv_v_scale)

    tangents: list[Vector] = []
    rights: list[Vector] = []
    ups: list[Vector] = []

    # Asymmetric shear offsets on snapped ends so the main beam itself breaks diagonally
    start_jags = (0.025, -0.020, -0.032, 0.015, 0.035, 0.018, 0.005) if splinter_start_shards else None
    end_jags = (-0.028, 0.018, 0.036, -0.012, -0.034, -0.016, 0.008) if splinter_end_shards else None

    for k in range(n_st):
        if square_start and k == 0:
            t = Vector((1.0, 0.0, 0.0))
        elif square_end and k == n_st - 1:
            t = Vector((1.0, 0.0, 0.0))
        elif k == 0:
            t = stations[1][0] - stations[0][0]
        elif k == n_st - 1:
            t = stations[-1][0] - stations[-2][0]
        else:
            t = stations[k + 1][0] - stations[k - 1][0]
        t = t.normalized() if t.length > 1e-8 else Vector((1.0, 0.0, 0.0))
        tangents.append(t)

        world_up = Vector((0.0, 0.0, 1.0))
        right = world_up.cross(t)
        if right.length < 1e-5:
            right = Vector((0.0, 1.0, 0.0))
        else:
            right.normalize()
        if right.y < 0.0 and abs(t.x) > 0.35:
            right = -right
        up = t.cross(right).normalized()
        if up.z < 0.0:
            up = -up
            right = -right
        rights.append(right)
        ups.append(up)

        pos, hy, hz, _, roll = stations[k]
        jags = start_jags if k == 0 else (end_jags if k == n_st - 1 else None)
        coords = _hewn_beam_ring(pos, right, up, hy, hz, roll_rad=roll, tangent=t, long_jags=jags, axial_check=True)
        ring_verts.append([bm.verts.new(p) for p in coords])

    def apply_ground_weather(c_in: tuple[float, float, float, float], z_val: float) -> tuple[float, float, float, float]:
        if not ground_rot_ao:
            return c_in
        if z_val <= 0.04:
            # Dark damp soil-rot collar at/below ground entry
            return lerp_rgba(c_in, (0.58, 0.57, 0.57, 1.0), 0.74)
        if z_val <= 0.17:
            # Subtle pale sage-moss transition just above dirt contact
            t_m = 1.0 - (z_val - 0.04) / 0.13
            return lerp_rgba(c_in, (0.71, 0.79, 0.67, 1.0), 0.36 * t_m)
        return c_in

    # Side faces between consecutive stations
    for k in range(n_st - 1):
        ra, rb = ring_verts[k], ring_verts[k + 1]
        pa, pb = stations[k][0], stations[k + 1][0]
        ao_a, ao_b = stations[k][3], stations[k + 1][3]
        va, vb = arc_v[k], arc_v[k + 1]
        seg_mid = 0.5 * (pa + pb)
        for i in range(n_sides):
            j = (i + 1) % n_sides
            quad = [ra[i], ra[j], rb[j], rb[i]]
            f_mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            out_n = (f_mid - seg_mid).normalized()
            base_c = _shade_by_normal(out_n, col_top, col_side, col_bot)
            # Subtle axial seasoning-check crease darkening inside the cleft (vert 5)
            ca_i = apply_ground_weather(mul_rgba(base_c, (ao_a, ao_a, ao_a)), pa.z)
            cb_i = apply_ground_weather(mul_rgba(base_c, (ao_b, ao_b, ao_b)), pb.z)
            ca_j = ca_i
            cb_j = cb_i
            if i == 4:
                # Upper check lip -> groove (j == 5)
                ca_j = mul_rgba(ca_i, (0.80, 0.80, 0.83))
                cb_j = mul_rgba(cb_i, (0.80, 0.80, 0.83))
            elif i == 5:
                # Groove (i == 5) -> sunlit lower front ridge
                ca_i = mul_rgba(ca_i, (0.80, 0.80, 0.83))
                cb_i = mul_rgba(cb_i, (0.80, 0.80, 0.83))
            u0 = u_offset + i / n_sides
            u1 = u_offset + (i + 1) / n_sides
            uvs = [(u0, va), (u1, va), (u1, vb), (u0, vb)]
            _add_shell_face(
                bm, uv_layer, col_layer, quad, uvs, [ca_i, ca_j, cb_j, cb_i], out_n, material
            )

    c_heart = col_splinter if col_splinter is not None else lerp_rgba(col_side, col_top, 0.75)

    # Start cap (-tangents[0]), fanned from back mid-ridge (index 2) so concave check is strictly convex
    r0 = ring_verts[0]
    if splinter_start_shards:
        v_c0 = bm.verts.new(stations[0][0] - tangents[0] * 0.012 + ups[0] * 0.006)
        for i in range(n_sides):
            j = (i + 1) % n_sides
            tri = [r0[j], r0[i], v_c0]
            uvs = [(u_offset + 0.1 + 0.12 * idx, 0.15) for idx in range(3)]
            _add_shell_face(bm, uv_layer, col_layer, tri, uvs, [c_heart] * 3, -tangents[0], material)
        for idx, (dy, dz, slen, hr, hu, skz) in enumerate(splinter_start_shards):
            base_p = stations[0][0] + rights[0] * dy + ups[0] * dz
            add_splinter_shard(
                bm, uv_layer, col_layer,
                base_center=base_p,
                axis_dir=-tangents[0],
                right_dir=-rights[0],
                up_dir=ups[0],
                root_embed=0.060,
                tip_length=slen,
                base_hr=hr,
                base_hu=hu,
                tip_hr=hr * 0.35,
                tip_hu=hu * 0.32,
                tip_skew_r=0.005 * (1 if idx % 2 == 0 else -1),
                tip_skew_u=skz,
                col_outer=col_side,
                col_heart=c_heart,
                col_bot=col_bot,
                u_offset=u_offset + 0.17 * idx,
                material=material,
            )
    else:
        c_end0 = apply_ground_weather(mul_rgba(col_side, (0.88, 0.87, 0.88)), stations[0][0].z)
        pivot = 2
        for step in range(1, n_sides - 1):
            ia = (pivot + step) % n_sides
            ib = (pivot + step + 1) % n_sides
            tri = [r0[pivot], r0[ib], r0[ia]]
            uvs = [(u_offset + 0.1 + 0.15 * idx, 0.15) for idx in range(3)]
            _add_shell_face(
                bm, uv_layer, col_layer, tri, uvs, [c_end0] * 3, -tangents[0], material
            )

    # End cap (+tangents[-1]), fanned from back mid-ridge (index 2)
    rn = ring_verts[-1]
    if splinter_end_shards:
        v_cn = bm.verts.new(stations[-1][0] + tangents[-1] * 0.014 - ups[-1] * 0.005)
        for i in range(n_sides):
            j = (i + 1) % n_sides
            tri = [rn[i], rn[j], v_cn]
            uvs = [(u_offset + 0.1 + 0.12 * idx, 0.85) for idx in range(3)]
            _add_shell_face(bm, uv_layer, col_layer, tri, uvs, [c_heart] * 3, tangents[-1], material)
        for idx, (dy, dz, slen, hr, hu, skz) in enumerate(splinter_end_shards):
            base_p = stations[-1][0] + rights[-1] * dy + ups[-1] * dz
            add_splinter_shard(
                bm, uv_layer, col_layer,
                base_center=base_p,
                axis_dir=tangents[-1],
                right_dir=rights[-1],
                up_dir=ups[-1],
                root_embed=0.060,
                tip_length=slen,
                base_hr=hr,
                base_hu=hu,
                tip_hr=hr * 0.35,
                tip_hu=hu * 0.32,
                tip_skew_r=0.005 * (-1 if idx % 2 == 0 else 1),
                tip_skew_u=skz,
                col_outer=col_side,
                col_heart=c_heart,
                col_bot=col_bot,
                u_offset=u_offset + 0.19 * idx,
                material=material,
            )
    else:
        c_end1 = apply_ground_weather(mul_rgba(col_side, (0.88, 0.87, 0.88)), stations[-1][0].z)
        pivot = 2
        for step in range(1, n_sides - 1):
            ia = (pivot + step) % n_sides
            ib = (pivot + step + 1) % n_sides
            tri = [rn[pivot], rn[ia], rn[ib]]
            uvs = [(u_offset + 0.1 + 0.15 * idx, 0.85) for idx in range(3)]
            _add_shell_face(
                bm, uv_layer, col_layer, tri, uvs, [c_end1] * 3, tangents[-1], material
            )


def add_iron_strap_band(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    up_hint: Vector,
    half_h: float,
    half_t: float,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    u_offset: float = 0.08,
    material: int = 0,
) -> None:
    """Watertight 4-sided swept rusted-iron band / bent strap / forged U-staple.
    Uses >= ~2 cm graphic cross-section thickness so hardware reads crisply at 1280x800."""
    n_pts = len(points)
    assert n_pts >= 2
    uh = up_hint.normalized()

    rings: list[list[bmesh.types.BMVert]] = []
    tangents: list[Vector] = []
    arc_v: list[float] = [0.0]
    for k in range(1, n_pts):
        arc_v.append(arc_v[-1] + (points[k] - points[k - 1]).length * 0.9)

    for k in range(n_pts):
        if k == 0:
            t = (points[1] - points[0]).normalized()
        elif k == n_pts - 1:
            t = (points[-1] - points[-2]).normalized()
        else:
            t1 = (points[k] - points[k - 1]).normalized()
            t2 = (points[k + 1] - points[k]).normalized()
            t = t1 + t2
            t = t.normalized() if t.length > 1e-6 else t1
        tangents.append(t)

        # Build mitered local (w_dir, n_dir) frame orthogonal to tangent
        n_dir = uh.cross(t)
        if n_dir.length < 1e-5:
            alt = Vector((0.0, 1.0, 0.0)) if abs(t.y) < 0.8 else Vector((1.0, 0.0, 0.0))
            n_dir = alt.cross(t).normalized()
        else:
            n_dir.normalize()
        w_dir = t.cross(n_dir).normalized()

        # Mild miter compensation at sharp bends so strap thickness never pinches
        miter = 1.0
        if 0 < k < n_pts - 1:
            t1 = (points[k] - points[k - 1]).normalized()
            cos_h = max(0.55, t1.dot(t))
            miter = min(1.42, 1.0 / cos_h)

        c = points[k]
        ht = half_t * miter
        pts = [
            c - w_dir * half_h - n_dir * ht,
            c + w_dir * half_h - n_dir * ht,
            c + w_dir * half_h + n_dir * ht,
            c - w_dir * half_h + n_dir * ht,
        ]
        rings.append([bm.verts.new(p) for p in pts])

    for k in range(n_pts - 1):
        ra, rb = rings[k], rings[k + 1]
        seg_mid = 0.5 * (points[k] + points[k + 1])
        va, vb = arc_v[k], arc_v[k + 1]
        for i in range(4):
            j = (i + 1) % 4
            quad = [ra[i], ra[j], rb[j], rb[i]]
            f_mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            out_n = (f_mid - seg_mid).normalized()
            c_face = _shade_by_normal(out_n, col_top, col_side, col_bot)
            uvs = [
                (u_offset + i * 0.08, va),
                (u_offset + (i + 1) * 0.08, va),
                (u_offset + (i + 1) * 0.08, vb),
                (u_offset + i * 0.08, vb),
            ]
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_face] * 4, out_n, material)

    # Start cap (-tangents[0]) and end cap (+tangents[-1])
    c_cap0 = _shade_by_normal(-tangents[0], col_top, col_side, col_bot)
    _add_shell_face(
        bm, uv_layer, col_layer,
        [rings[0][0], rings[0][3], rings[0][2], rings[0][1]],
        [(u_offset, 0.0), (u_offset + 0.08, 0.0), (u_offset + 0.08, 0.08), (u_offset, 0.08)],
        [c_cap0] * 4, -tangents[0], material,
    )
    c_cap1 = _shade_by_normal(tangents[-1], col_top, col_side, col_bot)
    _add_shell_face(
        bm, uv_layer, col_layer,
        [rings[-1][0], rings[-1][1], rings[-1][2], rings[-1][3]],
        [(u_offset, 0.1), (u_offset + 0.08, 0.1), (u_offset + 0.08, 0.18), (u_offset, 0.18)],
        [c_cap1] * 4, tangents[-1], material,
    )


def add_iron_bolt_or_spike(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base_pos: Vector,
    axis_dir: Vector,
    shank_embed: float,
    shank_proud: float,
    shank_r: float,
    head_r: float,
    head_h: float,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    roll_rad: float = 0.0,
    u_offset: float = 0.12,
    material: int = 0,
) -> None:
    """Watertight forged rusted-iron proud square bolt head or backed-out spike.
    `axis_dir` points outward from the timber/strap surface."""
    ad = axis_dir.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(ad.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    ax = ref.cross(ad).normalized()
    ay = ad.cross(ax).normalized()
    cr, sr = math.cos(roll_rad), math.sin(roll_rad)
    ux = ax * cr + ay * sr
    uy = -ax * sr + ay * cr

    # 3 stations if bolt sits flush on strap (shank_proud <= 0.002), 4 stations if backed-out spike
    if shank_proud <= 0.002:
        specs = [
            (-shank_embed, head_r * 0.95),
            (head_h * 0.68, head_r),
            (head_h, head_r * 0.78),
        ]
    else:
        specs = [
            (-shank_embed, shank_r),
            (shank_proud, shank_r * 1.02),
            (shank_proud + head_h * 0.25, head_r),
            (shank_proud + head_h, head_r * 0.80),
        ]

    rings: list[list[bmesh.types.BMVert]] = []
    centers: list[Vector] = []
    for dist, rad in specs:
        c = base_pos + ad * dist
        centers.append(c)
        pts = [
            c - ux * rad - uy * rad,
            c + ux * rad - uy * rad,
            c + ux * rad + uy * rad,
            c - ux * rad + uy * rad,
        ]
        rings.append([bm.verts.new(p) for p in pts])

    for k in range(len(rings) - 1):
        ra, rb = rings[k], rings[k + 1]
        seg_mid = 0.5 * (centers[k] + centers[k + 1])
        for i in range(4):
            j = (i + 1) % 4
            quad = [ra[i], ra[j], rb[j], rb[i]]
            f_mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            out_n = (f_mid - seg_mid).normalized()
            c_face = _shade_by_normal(out_n, col_top, col_side, col_bot)
            uvs = [
                (u_offset + i * 0.07, k * 0.12),
                (u_offset + (i + 1) * 0.07, k * 0.12),
                (u_offset + (i + 1) * 0.07, (k + 1) * 0.12),
                (u_offset + i * 0.07, (k + 1) * 0.12),
            ]
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_face] * 4, out_n, material)

    # Embedded base cap (-ad) and proud forged square head cap (+ad)
    _add_shell_face(
        bm, uv_layer, col_layer,
        [rings[0][0], rings[0][3], rings[0][2], rings[0][1]],
        [(u_offset, 0.0), (u_offset + 0.07, 0.0), (u_offset + 0.07, 0.07), (u_offset, 0.07)],
        [col_bot] * 4, -ad, material,
    )
    c_head = _shade_by_normal(ad, col_top, col_side, col_bot)
    c_head = lerp_rgba(c_head, col_top, 0.45)
    _add_shell_face(
        bm, uv_layer, col_layer,
        [rings[-1][0], rings[-1][1], rings[-1][2], rings[-1][3]],
        [(u_offset, 0.18), (u_offset + 0.07, 0.18), (u_offset + 0.07, 0.25), (u_offset, 0.25)],
        [c_head] * 4, ad, material,
    )


def add_iron_latch_ring(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    ring_normal: Vector,
    ring_up: Vector,
    major_r: float,
    tube_r: float,
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    n_seg: int = 8,
    u_offset: float = 0.16,
    material: int = 0,
) -> None:
    """Watertight closed octagonal forged-iron gate-latch ring (diamond 4-sided tube)."""
    rn = ring_normal.normalized()
    ru = (ring_up - rn * ring_up.dot(rn)).normalized()
    rr = ru.cross(rn).normalized()

    rings: list[list[bmesh.types.BMVert]] = []
    centers: list[Vector] = []
    for s in range(n_seg):
        ang = (2.0 * math.pi * s) / n_seg
        rad_dir = rr * math.cos(ang) + ru * math.sin(ang)
        c = center + rad_dir * major_r
        centers.append(c)
        # 4-sided diamond forged bar cross-section
        pts = [
            c + rad_dir * tube_r,
            c + rn * tube_r,
            c - rad_dir * tube_r,
            c - rn * tube_r,
        ]
        rings.append([bm.verts.new(p) for p in pts])

    for s in range(n_seg):
        sn = (s + 1) % n_seg
        ra, rb = rings[s], rings[sn]
        seg_mid = 0.5 * (centers[s] + centers[sn])
        for i in range(4):
            j = (i + 1) % 4
            quad = [ra[i], ra[j], rb[j], rb[i]]
            f_mid = (ra[i].co + ra[j].co + rb[j].co + rb[i].co) * 0.25
            out_n = (f_mid - seg_mid).normalized()
            c_face = _shade_by_normal(out_n, col_top, col_side, col_bot)
            uvs = [
                (u_offset + i * 0.06, s * 0.12),
                (u_offset + (i + 1) * 0.06, s * 0.12),
                (u_offset + (i + 1) * 0.06, (s + 1) * 0.12),
                (u_offset + i * 0.06, (s + 1) * 0.12),
            ]
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_face] * 4, out_n, material)


def add_faceted_fieldstone(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center_xy: tuple[float, float],
    z_bot: float,
    z_shoulder: float,
    z_top: float,
    angles: list[float],
    radii_bot: list[float],
    radii_mid: list[float],
    radii_top: list[float],
    top_shift: tuple[float, float],
    top_tilt: tuple[float, float],
    col_top: tuple[float, float, float, float],
    col_side: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    u_offset: float = 0.42,
    material: int = 0,
) -> None:
    """Watertight angular cleaved alpine fieldstone wedged beside a post collar,
    with an above-ground fractured boulder shoulder (`z_shoulder`) and broad
    tilted top table, extending solidly down to `z_bot` (-0.35 m) so it NEVER
    floats on 30-deg slopes."""
    n = len(angles)
    assert n >= 5
    cx, cy = center_xy
    sx, sy = top_shift
    tx, ty = top_tilt

    ring_specs = [
        (z_bot, -sx * 0.20, -sy * 0.20, radii_bot, False),
        (z_shoulder, sx * 0.35, sy * 0.35, radii_mid, True),
        (z_top, sx, sy, radii_top, True),
    ]
    rings: list[list[bmesh.types.BMVert]] = []
    for z_val, ox, oy, rads, use_tilt in ring_specs:
        verts = []
        for ang, rad in zip(angles, rads):
            px = cx + ox + math.cos(ang) * rad
            py = cy + oy + math.sin(ang) * rad
            tilt_s = 0.45 if abs(z_val - z_shoulder) < 1e-4 else 1.0
            pz = z_val + (((px - cx) * tx + (py - cy) * ty) * tilt_s if use_tilt else 0.0)
            verts.append(bm.verts.new(Vector((px, py, pz))))
        rings.append(verts)

    # Flat buried bottom cap (-Z)
    r0 = rings[0]
    for i in range(1, n - 1):
        tri = [r0[0], r0[i + 1], r0[i]]
        uvs = [(u_offset + 0.08 * idx, 0.08) for idx in range(3)]
        _add_shell_face(bm, uv_layer, col_layer, tri, uvs, [col_bot] * 3, Vector((0.0, 0.0, -1.0)), material)

    # Side cleaved granite facets
    for k in range(2):
        ra, rb = rings[k], rings[k + 1]
        for i in range(n):
            j = (i + 1) % n
            quad = [ra[i], ra[j], rb[j], rb[i]]
            out_n = _face_normal_verts(quad)
            c_face = _shade_by_normal(out_n, col_top, col_side, col_bot)
            # Ground-contact cool shadow AO below shoulder, crisp sunlit bevel above shoulder
            ca = lerp_rgba(c_face, col_bot, 0.80) if k == 0 else lerp_rgba(c_face, col_bot, 0.14)
            cb = lerp_rgba(c_face, col_bot, 0.18) if k == 0 else lerp_rgba(c_face, col_top, 0.28)
            uvs = [
                (u_offset + i / n * 0.35, k * 0.22),
                (u_offset + (i + 1) / n * 0.35, k * 0.22),
                (u_offset + (i + 1) / n * 0.35, (k + 1) * 0.22),
                (u_offset + i / n * 0.35, (k + 1) * 0.22),
            ]
            _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [ca, ca, cb, cb], out_n, material)

    # Tilted angular top crown cap (+Z)
    rt = rings[-1]
    for i in range(1, n - 1):
        tri = [rt[0], rt[i], rt[i + 1]]
        out_n = _face_normal_verts(tri)
        c_t = _shade_by_normal(out_n, col_top, col_side, col_bot)
        c_t = lerp_rgba(c_t, col_top, 0.62)
        uvs = [(u_offset + 0.1 + 0.08 * idx, 0.45) for idx in range(3)]
        _add_shell_face(bm, uv_layer, col_layer, tri, uvs, [c_t] * 3, Vector((0.0, 0.0, 1.0)), material)


def add_wooden_peg(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    axis_y: Vector,
    half_len: float,
    radius: float,
    col_top: tuple[float, float, float, float],
    col_bot: tuple[float, float, float, float],
    u_offset: float = 0.0,
    material: int = 0,
) -> None:
    """Watertight 4-sided diamond-rotated weathered wooden through-peg pinned
    through a post-rail joint along `axis_y`."""
    ay = axis_y.normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    ax = ay.cross(world_up)
    if ax.length < 1e-5:
        ax = Vector((1.0, 0.0, 0.0))
    else:
        ax.normalize()
    az = ax.cross(ay).normalized()
    if az.z < 0.0:
        az = -az

    offsets = [
        (0.0, -radius),
        (radius, 0.0),
        (0.0, radius),
        (-radius, 0.0),
    ]
    c_front = center - ay * half_len
    c_back = center + ay * half_len
    r_front = [bm.verts.new(c_front + ax * dx + az * dz) for dx, dz in offsets]
    r_back = [bm.verts.new(c_back + ax * dx + az * dz) for dx, dz in offsets]

    for i in range(4):
        j = (i + 1) % 4
        quad = [r_front[i], r_front[j], r_back[j], r_back[i]]
        mid = (r_front[i].co + r_front[j].co + r_back[j].co + r_back[i].co) * 0.25
        out_n = mid - center
        out_n = (out_n - ay * out_n.dot(ay)).normalized()
        c_face = col_top if out_n.z > 0.0 else col_bot
        u0 = u_offset + i * 0.25
        u1 = u_offset + (i + 1) * 0.25
        uvs = [(u0, 0.15), (u1, 0.15), (u1, 0.45), (u0, 0.45)]
        _add_shell_face(bm, uv_layer, col_layer, quad, uvs, [c_face] * 4, out_n, material)

    c_end = lerp_rgba(col_bot, col_top, 0.58)
    _add_shell_face(
        bm, uv_layer, col_layer,
        [r_front[0], r_front[1], r_front[2], r_front[3]],
        [(u_offset + 0.1, 0.1), (u_offset + 0.2, 0.1), (u_offset + 0.2, 0.2), (u_offset + 0.1, 0.2)],
        [c_end] * 4, -ay, material,
    )
    _add_shell_face(
        bm, uv_layer, col_layer,
        [r_back[0], r_back[3], r_back[2], r_back[1]],
        [(u_offset + 0.1, 0.1), (u_offset + 0.2, 0.1), (u_offset + 0.2, 0.2), (u_offset + 0.1, 0.2)],
        [c_end] * 4, ay, material,
    )


def verify_bmesh_manifold(bm: bmesh.types.BMesh, asset_id: str) -> None:
    """Assert every edge in the BMesh belongs to exactly 2 faces (100% closed
    watertight manifold shells) and total signed volume is strictly positive."""
    bad_edges = [e for e in bm.edges if (not e.is_manifold) or len(e.link_faces) != 2]
    assert not bad_edges, f"{asset_id}: {len(bad_edges)} non-manifold/open edges detected"
    vol = bm.calc_volume(signed=True)
    assert vol > 0.0, f"{asset_id}: non-positive signed volume ({vol:.5f})"


# ---------------------------------------------------------------------------
# pp_abandoned_fence — Modular 4.00 m Broken Weathered Split-Rail Fence
# ---------------------------------------------------------------------------


def build_abandoned_fence(mat_timber: bpy.types.Material) -> bpy.types.Object:
    """Build Stage 3 High-Detail `pp_abandoned_fence` along Blender X
    (-2.00..+2.00 m exact tileable span, ~1.09 m height, buried roots to -0.80 m)."""
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat_timber)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    # Sun-bleached silvered driftwood COLOR_0 tonal palette (all sRGB >= 0.57 => linear >= 0.285)
    c_post_root = (0.58, 0.58, 0.61, 1.0)     # Buried root at Z = -0.80 (cool earth shadow)
    c_post_rot = (0.59, 0.58, 0.57, 1.0)      # Damp darkened soil-rot collar right at Z = 0.00..0.04
    c_post_moss = (0.70, 0.80, 0.66, 1.0)     # Distinct alpine sage-moss / lichen band at Z = 0.18
    c_post_mid = (0.83, 0.82, 0.79, 1.0)      # Dry silvered mid-shaft
    c_post_top = (0.90, 0.89, 0.85, 1.0)      # Sun-bleached upper post shaft
    c_post_cap = (0.99, 0.98, 0.93, 1.0)      # Pale sun-bleached worn post top

    # Rails: warm sunlit-top vs cool sky-slate underside separation
    c_rail_top = (1.00, 0.99, 0.94, 1.0)
    c_rail_side = (0.89, 0.88, 0.84, 1.0)
    c_rail_bot = (0.60, 0.64, 0.72, 1.0)

    # Exposed dry heartwood tint on snapped post & multi-shard broken rail splinters
    c_splinter = (0.99, 0.93, 0.81, 1.0)

    # Slightly darker earth-aged detached loose rail
    c_loose_top = (0.95, 0.93, 0.87, 1.0)
    c_loose_side = (0.84, 0.82, 0.78, 1.0)
    c_loose_bot = (0.59, 0.63, 0.70, 1.0)

    # Hand-whittled pegs
    c_peg_top = (0.96, 0.94, 0.88, 1.0)
    c_peg_bot = (0.62, 0.65, 0.71, 1.0)

    # Warm dark slate-rust forged iron hardware (all channels >= 0.57 sRGB => linear >= 0.285)
    c_iron_top = (0.88, 0.66, 0.58, 1.0)      # Sunlit oxidized rust-ochre catchlight
    c_iron_side = (0.75, 0.59, 0.57, 1.0)     # Warm weathered dark slate-rust body
    c_iron_bot = (0.60, 0.57, 0.59, 1.0)      # Cool shaded iron underside

    # Cool weathered alpine granite fieldstones (contrasts cleanly vs warm rust & taupe wood)
    c_stone_top = (0.93, 0.95, 0.98, 1.0)
    c_stone_side = (0.75, 0.79, 0.86, 1.0)
    c_stone_bot = (0.58, 0.61, 0.68, 1.0)

    # =========================================================================
    # 1) THREE CROOKED & WEATHERED ROUGH-HEWN POSTS WITH SCULPTED MORTISES
    # =========================================================================

    # 1a) Left post (X = -1.90): weathered, leaning ~3.2 deg forward (-Y) & inward (+X),
    #     peaking at Z = 1.090 m with worn flat crown + sculpted upper & lower rail mortises.
    left_lean_x = 0.032
    left_lean_y = -0.052

    def left_pos_at_z(z: float) -> Vector:
        if z <= 0.0:
            return Vector((-1.90, 0.00, z))
        t = z / 1.055
        return Vector((-1.90 + left_lean_x * t, left_lean_y * t, z))

    left_rings = [
        (left_pos_at_z(FENCE_ROOT_Z), 0.082, 0.082, 0.021, c_post_root, 0.02, None),
        (left_pos_at_z(0.03), 0.079, 0.078, 0.020, c_post_rot, 0.03, None),
        (left_pos_at_z(0.19), 0.075, 0.074, 0.020, c_post_moss, 0.045, None),
        (left_pos_at_z(0.355), 0.073, 0.072, 0.019, c_post_mid, 0.055, None),
        (left_pos_at_z(RAIL_LOW_Z), 0.073, 0.072, 0.019, c_post_mid, 0.058, None),
        (left_pos_at_z(0.505), 0.072, 0.071, 0.019, c_post_mid, 0.062, None),
        (left_pos_at_z(0.815), 0.070, 0.069, 0.018, c_post_top, 0.072, None),
        (left_pos_at_z(RAIL_HIGH_Z), 0.069, 0.068, 0.018, c_post_top, 0.075, None),
        (left_pos_at_z(0.965), 0.069, 0.068, 0.018, c_post_top, 0.078, None),
        (left_pos_at_z(1.055), 0.068, 0.067, 0.018, c_post_top, 0.080,
         [-0.009, -0.004, 0.005, 0.009, 0.005, -0.002, -0.010, -0.012]),
    ]
    left_indents = {
        4: {2: (-0.015, 0.0), 3: (-0.015, 0.0), 6: (0.015, 0.0), 7: (0.015, 0.0)},
        7: {2: (-0.015, 0.0), 3: (-0.015, 0.0), 6: (0.015, 0.0), 7: (0.015, 0.0)},
    }
    left_dark_mortises = {
        3: {2, 6},
        4: {2, 6},
        6: {2, 6},
        7: {2, 6},
    }
    add_weathered_post(
        bm, uv, col, left_rings,
        cap_mode="weathered_flat",
        cap_z_offset=0.030,
        col_cap=c_post_cap,
        col_side_top=c_post_top,
        col_bot_tint=c_rail_bot,
        u_offset=0.00,
        ring_indents=left_indents,
        mortise_dark_quads=left_dark_mortises,
    )

    # 1b) Center post (X = 0.00): TILTING PROMINENTLY ~11.5 degrees forward (-Y) & sideways (+X),
    #     with sculpted upper rail mortise pocket (lower joint wrapped in bent rusted-iron strap).
    def center_pos_at_z(z: float) -> Vector:
        if z <= 0.0:
            t = z / FENCE_ROOT_Z
            return Vector((-0.035 * t, 0.068 * t, z))
        return Vector((0.105 * z, -0.175 * z, z))

    center_rings = [
        (center_pos_at_z(FENCE_ROOT_Z), 0.078, 0.078, 0.020, c_post_root, -0.04, None),
        (center_pos_at_z(0.03), 0.075, 0.075, 0.019, c_post_rot, -0.03, None),
        (center_pos_at_z(0.19), 0.071, 0.070, 0.018, c_post_moss, -0.015, None),
        (center_pos_at_z(0.58), 0.067, 0.066, 0.017, c_post_mid, 0.015, None),
        (center_pos_at_z(0.760), 0.065, 0.064, 0.017, c_post_top, 0.028, None),
        (center_pos_at_z(0.835), 0.065, 0.064, 0.017, c_post_top, 0.032, None),
        (center_pos_at_z(0.910), 0.064, 0.063, 0.017, c_post_top, 0.036, None),
        (center_pos_at_z(1.015), 0.063, 0.062, 0.017, c_post_top, 0.040,
         [-0.012, -0.005, 0.004, 0.010, 0.008, 0.002, -0.006, -0.014]),
    ]
    center_indents = {
        5: {2: (-0.020, 0.0), 3: (-0.020, 0.0), 6: (0.016, 0.0), 7: (0.016, 0.0)},
    }
    center_dark_mortises = {
        4: {2, 6},
        5: {2, 6},
    }
    add_weathered_post(
        bm, uv, col, center_rings,
        cap_mode="weathered_flat",
        cap_z_offset=0.028,
        col_cap=c_post_cap,
        col_side_top=c_post_top,
        col_bot_tint=c_rail_bot,
        u_offset=0.31,
        ring_indents=center_indents,
        mortise_dark_quads=center_dark_mortises,
    )

    # 1c) Right post (X = +1.90): SNAPPED SHORTER (~0.88 m) with stepped multi-shard
    #     jagged timber splinters AND an EMPTY TORN UPPER MORTISE POCKET (Z = 0.66..0.77)
    #     where the upper rail ripped loose and dropped down!
    right_lean_x = -0.026
    right_lean_y = 0.030

    def right_pos_at_z(z: float) -> Vector:
        if z <= 0.0:
            return Vector((1.90, 0.00, z))
        t = z / 0.770
        return Vector((1.90 + right_lean_x * t, right_lean_y * t, z))

    # Oblique stepped shear shelf around Z = 0.77 m (low on -X/-Y torn mortise side, higher on +X/+Y)
    right_jags = [-0.038, -0.020, 0.008, 0.036, 0.044, 0.018, -0.022, -0.036]
    right_rings = [
        (right_pos_at_z(FENCE_ROOT_Z), 0.082, 0.082, 0.021, c_post_root, -0.02, None),
        (right_pos_at_z(0.03), 0.079, 0.078, 0.020, c_post_rot, -0.03, None),
        (right_pos_at_z(0.19), 0.075, 0.074, 0.019, c_post_moss, -0.045, None),
        (right_pos_at_z(0.355), 0.073, 0.072, 0.018, c_post_mid, -0.052, None),
        (right_pos_at_z(RAIL_LOW_Z), 0.072, 0.071, 0.018, c_post_mid, -0.056, None),
        (right_pos_at_z(0.505), 0.071, 0.070, 0.018, c_post_mid, -0.060, None),
        (right_pos_at_z(0.658), 0.069, 0.068, 0.017, c_post_top, -0.065, None),
        (right_pos_at_z(0.676), 0.068, 0.067, 0.017, c_post_top, -0.067, None),
        (right_pos_at_z(0.770), 0.067, 0.066, 0.017, c_post_top, -0.070, right_jags),
    ]
    right_indents = {
        # Lower rail mortise notch
        4: {2: (-0.015, 0.0), 3: (-0.015, 0.0), 6: (0.015, 0.0), 7: (0.015, 0.0)},
        # Deeply recessed EMPTY TORN UPPER MORTISE POCKET opening toward -X / front-left (-Y)!
        7: {6: (0.044, 0.002), 7: (0.046, 0.020), 0: (0.008, 0.018), 2: (-0.024, 0.0), 3: (-0.024, 0.0)},
        8: {6: (0.044, 0.002), 7: (0.046, 0.020), 0: (0.008, 0.018), 2: (-0.024, 0.0), 3: (-0.024, 0.0)},
    }
    right_dark_mortises = {
        3: {2, 6},
        4: {2, 6},
        # Dark recessed floor shelf & vertical cavity of the empty torn upper mortise pocket
        6: {2, 5, 6, 7},
        7: {2, 5, 6, 7},
    }
    # 3 distinct asymmetric vertical wood splinter shards rising from the broken rim
    # (framed around the torn mortise cavity so the dark hollow stays clearly visible)
    right_post_shards = [
        (0.020, 0.024, 0.022, 0.095, 0.024, 0.021, -0.006),   # tallest jagged tooth (~0.89 m)
        (-0.014, 0.026, 0.008, 0.072, 0.019, 0.017, -0.008),  # back-left rim tooth framing torn mortise
        (0.026, -0.024, -0.016, 0.058, 0.019, 0.016, 0.007),  # front-right chipped splinter (~0.81 m)
    ]
    add_weathered_post(
        bm, uv, col, right_rings,
        cap_mode="snapped",
        cap_z_offset=-0.008,
        col_cap=c_splinter,
        col_side_top=c_post_top,
        col_bot_tint=c_rail_bot,
        u_offset=0.63,
        post_shards=right_post_shards,
        ring_indents=right_indents,
        mortise_dark_quads=right_dark_mortises,
    )

    # =========================================================================
    # 2) CONTINUOUS LOWER RAIL (EXACT X = -2.000 .. +2.000, BEVELED + AXIAL CHECK)
    # =========================================================================
    c_low = center_pos_at_z(0.415)
    rail_low_stations = [
        (Vector((-FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.043, 0.058, 0.93, 0.00),
        (Vector((-1.02, -0.042, 0.382)), 0.045, 0.061, 1.00, 0.09),
        (Vector((c_low.x, c_low.y, 0.415)), 0.042, 0.057, 0.92, 0.14),
        (Vector((1.02, -0.032, 0.372)), 0.044, 0.060, 1.00, -0.08),
        (Vector((FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.043, 0.058, 0.93, 0.00),
    ]
    add_hewn_beam(
        bm, uv, col, rail_low_stations,
        c_rail_top, c_rail_side, c_rail_bot,
        u_offset=0.14,
        square_start=True,
        square_end=True,
    )

    # =========================================================================
    # 3) LEFT BAY UPPER RAIL — NOTICEABLY SAGGING BETWEEN LEFT & CENTER POSTS
    # =========================================================================
    c_hi = center_pos_at_z(0.835)
    rail_left_hi_stations = [
        (Vector((-1.995, left_lean_y * 0.84, RAIL_HIGH_Z)), 0.044, 0.060, 0.93, 0.04),
        (Vector((-1.32, -0.092, 0.818)), 0.046, 0.062, 1.00, 0.10),
        (Vector((-0.65, -0.138, 0.792)), 0.045, 0.061, 1.00, 0.13),
        (Vector((c_hi.x + 0.01, c_hi.y, 0.835)), 0.043, 0.058, 0.92, 0.16),
    ]
    add_hewn_beam(
        bm, uv, col, rail_left_hi_stations,
        c_rail_top, c_rail_side, c_rail_bot,
        u_offset=0.58,
        square_start=True,
    )

    # =========================================================================
    # 4) RIGHT BAY UPPER RAIL — SNAPPED IN TWO (MULTI-SHARD SPLINTERS!)
    # =========================================================================
    # 4a) Splintered stub still pegged to the leaning center post, breaking into
    #     3 stepped asymmetric jagged cedar shards (NOT a pencil point!).
    stub_stations = [
        (Vector((c_hi.x - 0.01, c_hi.y, 0.835)), 0.043, 0.058, 0.92, 0.16),
        (Vector((0.35, c_hi.y - 0.012, 0.792)), 0.044, 0.059, 1.00, 0.18),
        (Vector((0.56, c_hi.y - 0.018, 0.755)), 0.041, 0.054, 0.98, 0.19),
    ]
    stub_shards = [
        (0.012, 0.022, 0.155, 0.019, 0.018, 0.010),    # long upper jagged cedar shard
        (-0.016, -0.020, 0.105, 0.018, 0.017, -0.012), # medium lower-front torn shard
        (0.004, -0.004, 0.062, 0.015, 0.015, 0.002),   # short middle splinter tooth
    ]
    add_hewn_beam(
        bm, uv, col, stub_stations,
        c_rail_top, c_rail_side, c_rail_bot,
        u_offset=0.74,
        splinter_end_shards=stub_shards,
        col_splinter=c_splinter,
    )

    # 4b) Broken second half slipped BELOW the empty torn upper mortise pocket (Z = 0.595)
    #     and plunging diagonally straight into the dirt down to Z = -0.35 m (zero slab!).
    p_top_r = Vector((1.875, right_lean_y * 0.77, 0.592))
    p_gnd_r = Vector((0.88, -0.135, 0.000))
    plunge_dir = (p_gnd_r - p_top_r).normalized()
    t_buried = (-0.35 - p_gnd_r.z) / plunge_dir.z
    p_root_r = p_gnd_r + plunge_dir * t_buried
    p_mid_r = p_top_r.lerp(p_gnd_r, 0.50) + Vector((0.0, -0.014, 0.010))

    broken_half_stations = [
        (p_root_r, 0.039, 0.051, 0.78, 0.12),
        (p_gnd_r, 0.042, 0.056, 0.86, 0.13),
        (p_mid_r, 0.044, 0.059, 1.00, 0.12),
        (p_top_r, 0.042, 0.056, 0.93, 0.06),
        (Vector((1.938, right_lean_y * 0.79, 0.616)), 0.038, 0.050, 0.92, 0.04),
    ]
    add_hewn_beam(
        bm, uv, col, broken_half_stations,
        c_rail_top, c_rail_side, c_rail_bot,
        u_offset=0.39,
        ground_rot_ao=True,
    )

    # =========================================================================
    # 5) DETACHED LOOSE BROKEN RAIL (NO BOXY KEEL! STRAIGHT ~17-DEG NATURAL LIE)
    # =========================================================================
    p_loose_hi = Vector((0.06, -0.125, 0.300))
    p_loose_gnd = Vector((1.02, -0.300, 0.000))
    loose_dir = (p_loose_gnd - p_loose_hi).normalized()
    t_loose_root = (-0.250 - p_loose_gnd.z) / loose_dir.z
    p_loose_root = p_loose_gnd + loose_dir * t_loose_root
    p_loose_mid = p_loose_hi.lerp(p_loose_gnd, 0.50) + Vector((0.0, -0.010, 0.008))

    loose_rail_stations = [
        (p_loose_hi, 0.040, 0.052, 0.92, -0.22),
        (p_loose_mid, 0.043, 0.056, 1.00, -0.18),
        (p_loose_gnd, 0.042, 0.054, 0.86, -0.16),
        (p_loose_root, 0.036, 0.046, 0.78, -0.14),
    ]
    loose_start_shards = [
        (-0.012, 0.018, 0.130, 0.018, 0.016, 0.012),   # upper jagged break tooth
        (0.014, -0.018, 0.088, 0.016, 0.015, -0.008),  # lower splinter shard
    ]
    add_hewn_beam(
        bm, uv, col, loose_rail_stations,
        c_loose_top, c_loose_side, c_loose_bot,
        u_offset=0.22,
        splinter_start_shards=loose_start_shards,
        col_splinter=c_splinter,
        ground_rot_ao=True,
    )

    # =========================================================================
    # 6) WEATHERED WOODEN THROUGH-PEGS AT REMAINING WOOD-PINNED JOINTS
    # =========================================================================
    peg_specs = [
        (Vector((-1.90 + left_lean_x * 0.40, left_lean_y * 0.40, RAIL_LOW_Z)), Vector((0.0, 1.0, 0.04)), 0.098, 0.021, 0.06),
        (Vector((-1.90 + left_lean_x * 0.84, left_lean_y * 0.84, RAIL_HIGH_Z)), Vector((0.0, 1.0, 0.05)), 0.096, 0.021, 0.26),
        # Center upper peg worked loose & sticking further forward (-Y) at the broken rail joint
        (Vector((c_hi.x, c_hi.y - 0.022, 0.835)), Vector((0.06, 0.97, 0.21)), 0.104, 0.020, 0.66),
        (Vector((1.90 + right_lean_x * 0.56, right_lean_y * 0.56, RAIL_LOW_Z)), Vector((0.0, 1.0, -0.03)), 0.098, 0.021, 0.16),
    ]
    for p_cen, p_ax, p_hl, p_rad, u_off in peg_specs:
        add_wooden_peg(
            bm, uv, col, p_cen, p_ax, p_hl, p_rad, c_peg_top, c_peg_bot, u_offset=u_off
        )

    # =========================================================================
    # 7) RUSTED IRON HARDWARE & MENDING BANDS (~2 cm GRAPHIC THICKNESS)
    # =========================================================================

    # 7a) Bent rusted-iron mending strap wrapped around tilting center post's lower rail joint
    #     with 2 proud beveled square bolt heads (sprung slightly outward on right wing!)
    strap_front_pts = [
        Vector((c_low.x - 0.215, c_low.y - 0.045, 0.401)),
        Vector((c_low.x - 0.094, c_low.y - 0.050, 0.408)),
        Vector((c_low.x - 0.074, c_low.y - 0.078, 0.413)),
        Vector((c_low.x + 0.002, c_low.y - 0.082, 0.417)),
        Vector((c_low.x + 0.076, c_low.y - 0.076, 0.418)),
        Vector((c_low.x + 0.100, c_low.y - 0.055, 0.413)),
        Vector((c_low.x + 0.222, c_low.y - 0.066, 0.399)),
    ]
    add_iron_strap_band(
        bm, uv, col, strap_front_pts,
        up_hint=Vector((0.08, -0.15, 0.98)),
        half_h=0.025,
        half_t=0.011,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        u_offset=0.08,
    )
    # Matching rear wrap-around band hugging the back (+Y) of the tilting center post
    strap_back_pts = [
        Vector((c_low.x - 0.076, c_low.y - 0.015, 0.414)),
        Vector((c_low.x - 0.074, c_low.y + 0.074, 0.416)),
        Vector((c_low.x + 0.074, c_low.y + 0.074, 0.418)),
        Vector((c_low.x + 0.076, c_low.y - 0.015, 0.416)),
    ]
    add_iron_strap_band(
        bm, uv, col, strap_back_pts,
        up_hint=Vector((0.08, -0.15, 0.98)),
        half_h=0.023,
        half_t=0.010,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        u_offset=0.14,
    )
    # 2 proud beveled square forged bolt heads clamping the bent mending strap
    add_iron_bolt_or_spike(
        bm, uv, col,
        base_pos=Vector((c_low.x - 0.148, c_low.y - 0.056, 0.405)),
        axis_dir=Vector((-0.05, -0.99, 0.08)),
        shank_embed=0.018,
        shank_proud=0.001,
        shank_r=0.011,
        head_r=0.018,
        head_h=0.022,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        roll_rad=0.22,
        u_offset=0.10,
    )
    add_iron_bolt_or_spike(
        bm, uv, col,
        base_pos=Vector((c_low.x + 0.152, c_low.y - 0.068, 0.407)),
        axis_dir=Vector((0.10, -0.98, 0.06)),
        shank_embed=0.018,
        shank_proud=0.001,
        shank_r=0.011,
        head_r=0.018,
        head_h=0.022,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        roll_rad=-0.31,
        u_offset=0.18,
    )

    # 7b) Chunky forged iron fence U-staples & proud / backed-out square-head spikes
    #     Left post upper joint: chunky forged U-staple straddling the front rail edge
    lp_hi = left_pos_at_z(RAIL_HIGH_Z)
    add_iron_strap_band(
        bm, uv, col,
        [
            Vector((lp_hi.x + 0.048, lp_hi.y - 0.020, RAIL_HIGH_Z + 0.048)),
            Vector((lp_hi.x + 0.048, lp_hi.y - 0.086, RAIL_HIGH_Z + 0.046)),
            Vector((lp_hi.x + 0.056, lp_hi.y - 0.086, RAIL_HIGH_Z - 0.046)),
            Vector((lp_hi.x + 0.056, lp_hi.y - 0.020, RAIL_HIGH_Z - 0.048)),
        ],
        up_hint=Vector((1.0, 0.0, 0.0)),
        half_h=0.010,
        half_t=0.010,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        u_offset=0.22,
    )
    #     Center post upper joint: crooked U-staple on left rail + backed-out spike on torn right stub
    add_iron_strap_band(
        bm, uv, col,
        [
            Vector((c_hi.x - 0.068, c_hi.y - 0.018, 0.875)),
            Vector((c_hi.x - 0.072, c_hi.y - 0.082, 0.868)),
            Vector((c_hi.x - 0.058, c_hi.y - 0.082, 0.785)),
            Vector((c_hi.x - 0.056, c_hi.y - 0.018, 0.788)),
        ],
        up_hint=Vector((1.0, 0.0, 0.0)),
        half_h=0.010,
        half_t=0.010,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        u_offset=0.28,
    )
    add_iron_bolt_or_spike(
        bm, uv, col,
        base_pos=Vector((c_hi.x + 0.046, c_hi.y - 0.062, 0.862)),
        axis_dir=Vector((0.28, -0.92, -0.26)),
        shank_embed=0.032,
        shank_proud=0.034,
        shank_r=0.009,
        head_r=0.016,
        head_h=0.014,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        roll_rad=0.40,
        u_offset=0.34,
    )
    #     Left post lower joint: proud forged spike angled into front-inner corner
    lp_lo = left_pos_at_z(RAIL_LOW_Z)
    add_iron_bolt_or_spike(
        bm, uv, col,
        base_pos=Vector((lp_lo.x + 0.038, lp_lo.y - 0.070, RAIL_LOW_Z + 0.042)),
        axis_dir=Vector((0.18, -0.97, 0.14)),
        shank_embed=0.030,
        shank_proud=0.022,
        shank_r=0.009,
        head_r=0.016,
        head_h=0.014,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        roll_rad=0.15,
        u_offset=0.40,
    )
    #     Snapped right post lower joint: chunky forged U-staple
    rp_lo = right_pos_at_z(RAIL_LOW_Z)
    add_iron_strap_band(
        bm, uv, col,
        [
            Vector((rp_lo.x - 0.048, rp_lo.y - 0.020, RAIL_LOW_Z + 0.048)),
            Vector((rp_lo.x - 0.048, rp_lo.y - 0.085, RAIL_LOW_Z + 0.044)),
            Vector((rp_lo.x - 0.056, rp_lo.y - 0.085, RAIL_LOW_Z - 0.046)),
            Vector((rp_lo.x - 0.056, rp_lo.y - 0.020, RAIL_LOW_Z - 0.048)),
        ],
        up_hint=Vector((1.0, 0.0, 0.0)),
        half_h=0.010,
        half_t=0.010,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        u_offset=0.46,
    )
    #     Snapped right post dropped upper rail joint (just below empty torn mortise):
    #     backed-out bent forged iron spike wrenched downward by the falling rail!
    rp_drop = right_pos_at_z(0.595)
    add_iron_bolt_or_spike(
        bm, uv, col,
        base_pos=Vector((rp_drop.x - 0.022, rp_drop.y - 0.064, 0.600)),
        axis_dir=Vector((-0.34, -0.90, -0.27)),
        shank_embed=0.032,
        shank_proud=0.038,
        shank_r=0.009,
        head_r=0.017,
        head_h=0.014,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        roll_rad=-0.25,
        u_offset=0.52,
    )

    # 7c) Weathered rusted-iron gate-latch U-staple & crookedly hanging ring off left post (X = -1.85 m)
    lp_latch = left_pos_at_z(0.675)
    add_iron_strap_band(
        bm, uv, col,
        [
            Vector((-1.858, lp_latch.y - 0.028, 0.684)),
            Vector((-1.862, lp_latch.y - 0.105, 0.682)),
            Vector((-1.820, lp_latch.y - 0.102, 0.672)),
            Vector((-1.828, lp_latch.y - 0.026, 0.674)),
        ],
        up_hint=Vector((0.0, 0.0, 1.0)),
        half_h=0.010,
        half_t=0.010,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        u_offset=0.58,
    )
    add_iron_latch_ring(
        bm, uv, col,
        center=Vector((-1.828, lp_latch.y - 0.106, 0.618)),
        ring_normal=Vector((0.30, -0.95, 0.08)),
        ring_up=Vector((-0.18, 0.12, 0.98)),
        major_r=0.058,
        tube_r=0.011,
        col_top=c_iron_top,
        col_side=c_iron_side,
        col_bot=c_iron_bot,
        n_seg=8,
        u_offset=0.64,
    )

    # =========================================================================
    # 8) GROUNDED POST-BASE STORYTELLING (ZERO FLOATING ON 30-DEG SLOPES!)
    # =========================================================================

    # 8a) 3 asymmetric faceted weathered alpine fieldstones wedged beside tilting center post
    #     (all buried solidly down to Z = -0.35 m; broad cleaved boulder shoulders above Z = 0)
    # Stone 1: hero angular brace boulder, front-left of center post (elongated along X)
    add_faceted_fieldstone(
        bm, uv, col,
        center_xy=(-0.165, -0.092),
        z_bot=-0.35,
        z_shoulder=0.068,
        z_top=0.142,
        angles=[0.12, 1.05, 2.25, 3.22, 4.40, 5.45],
        radii_bot=[0.128, 0.096, 0.122, 0.132, 0.105, 0.118],
        radii_mid=[0.136, 0.102, 0.130, 0.138, 0.110, 0.124],
        radii_top=[0.094, 0.072, 0.090, 0.096, 0.076, 0.086],
        top_shift=(0.022, 0.012),
        top_tilt=(0.24, -0.14),
        col_top=c_stone_top,
        col_side=c_stone_side,
        col_bot=c_stone_bot,
        u_offset=0.38,
    )
    # Stone 2: smaller low angular wedge cobble, front-right of center post (breaks symmetry)
    add_faceted_fieldstone(
        bm, uv, col,
        center_xy=(0.138, -0.112),
        z_bot=-0.35,
        z_shoulder=0.044,
        z_top=0.092,
        angles=[0.08, 1.38, 2.62, 3.90, 5.12],
        radii_bot=[0.094, 0.078, 0.098, 0.088, 0.082],
        radii_mid=[0.098, 0.082, 0.104, 0.094, 0.086],
        radii_top=[0.070, 0.056, 0.074, 0.066, 0.058],
        top_shift=(-0.016, 0.010),
        top_tilt=(-0.20, -0.10),
        col_top=c_stone_top,
        col_side=c_stone_side,
        col_bot=c_stone_bot,
        u_offset=0.52,
    )
    # Stone 3: medium rear-left counter-brace cobble
    add_faceted_fieldstone(
        bm, uv, col,
        center_xy=(-0.094, 0.128),
        z_bot=-0.35,
        z_shoulder=0.052,
        z_top=0.108,
        angles=[0.35, 1.65, 2.92, 4.18, 5.42],
        radii_bot=[0.100, 0.086, 0.106, 0.092, 0.084],
        radii_mid=[0.106, 0.092, 0.112, 0.098, 0.088],
        radii_top=[0.074, 0.062, 0.078, 0.068, 0.060],
        top_shift=(0.012, -0.014),
        top_tilt=(0.16, 0.18),
        col_top=c_stone_top,
        col_side=c_stone_side,
        col_bot=c_stone_bot,
        u_offset=0.66,
    )

    # 8b) Small snapped wooden splinter/wedge half-buried at a natural ~40-deg angle
    #     near the right post base (solid buried root reaching Z <= -0.30 m)
    wedge_axis = Vector((-0.58, -0.14, 0.802)).normalized()
    wedge_r = Vector((0.0, 1.0, 0.0)).cross(wedge_axis).normalized()
    wedge_u = wedge_axis.cross(wedge_r).normalized()
    add_splinter_shard(
        bm, uv, col,
        base_center=Vector((1.655, -0.148, 0.000)),
        axis_dir=wedge_axis,
        right_dir=wedge_r,
        up_dir=wedge_u,
        root_embed=0.390,       # Buried cleanly to Z = -0.313 m
        tip_length=0.168,       # Jagged pale dry heartwood wedge tip rises to Z ~ +0.135 m
        base_hr=0.036,
        base_hu=0.018,
        tip_hr=0.013,
        tip_hu=0.008,
        tip_skew_r=-0.010,
        tip_skew_u=0.008,
        col_outer=c_loose_side,
        col_heart=c_splinter,
        col_bot=c_loose_bot,
        u_offset=0.44,
        ground_rot_ao=True,
    )

    # Verify 100% closed watertight manifold geometry BEFORE splitting sharp crease edges
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    verify_bmesh_manifold(bm, ASSET_ID)

    # Smooth shading by default with selective sharp creases (~45 deg) for crisp timber, stone & iron facets
    bm.normal_update()
    crease_rad = math.radians(45.0)
    sharp_edges = []
    for e in bm.edges:
        if len(e.link_faces) == 2 and e.calc_face_angle(0.0) >= crease_rad:
            e.smooth = False
            sharp_edges.append(e)
        else:
            e.smooth = True
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def _finalize_fence_obj(
    asset_id: str,
    bm: bmesh.types.BMesh,
    mat_timber: bpy.types.Material,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(asset_id)
    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat_timber)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    verify_bmesh_manifold(bm, asset_id)

    bm.normal_update()
    crease_rad = math.radians(45.0)
    sharp_edges = []
    for e in bm.edges:
        if len(e.link_faces) == 2 and e.calc_face_angle(0.0) >= crease_rad:
            e.smooth = False
            sharp_edges.append(e)
        else:
            e.smooth = True
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def _add_intact_weathered_post(
    bm: bmesh.types.BMesh,
    uv,
    col,
    base_x: float,
    lean_x: float,
    lean_y: float,
    top_z: float,
    u_offset: float,
    palette: dict,
) -> object:
    def pos_at_z(z: float) -> Vector:
        if z <= 0.0:
            return Vector((base_x, 0.0, z))
        t = z / top_z
        return Vector((base_x + lean_x * t, lean_y * t, z))

    rings = [
        (pos_at_z(FENCE_ROOT_Z), 0.082, 0.082, 0.021, palette["root"], 0.01, None),
        (pos_at_z(0.03), 0.079, 0.078, 0.020, palette["rot"], 0.02, None),
        (pos_at_z(0.19), 0.075, 0.074, 0.020, palette["moss"], 0.03, None),
        (pos_at_z(0.355), 0.073, 0.072, 0.019, palette["mid"], 0.04, None),
        (pos_at_z(RAIL_LOW_Z), 0.073, 0.072, 0.019, palette["mid"], 0.042, None),
        (pos_at_z(0.505), 0.072, 0.071, 0.019, palette["mid"], 0.045, None),
        (pos_at_z(0.815), 0.070, 0.069, 0.018, palette["top"], 0.052, None),
        (pos_at_z(RAIL_HIGH_Z), 0.069, 0.068, 0.018, palette["top"], 0.055, None),
        (pos_at_z(0.965), 0.069, 0.068, 0.018, palette["top"], 0.058, None),
        (pos_at_z(top_z), 0.068, 0.067, 0.018, palette["top"], 0.060,
         [-0.008, -0.003, 0.004, 0.008, 0.004, -0.002, -0.008, -0.010]),
    ]
    indents = {
        4: {2: (-0.014, 0.0), 3: (-0.014, 0.0), 6: (0.014, 0.0), 7: (0.014, 0.0)},
        7: {2: (-0.014, 0.0), 3: (-0.014, 0.0), 6: (0.014, 0.0), 7: (0.014, 0.0)},
    }
    dark = {3: {2, 6}, 4: {2, 6}, 6: {2, 6}, 7: {2, 6}}
    add_weathered_post(
        bm, uv, col, rings,
        cap_mode="weathered_flat",
        cap_z_offset=0.028,
        col_cap=palette["cap"],
        col_side_top=palette["top"],
        col_bot_tint=palette["rail_bot"],
        u_offset=u_offset,
        ring_indents=indents,
        mortise_dark_quads=dark,
    )
    return pos_at_z


def build_abandoned_fence_intact(mat_timber: bpy.types.Material) -> bpy.types.Object:
    """Weathered intact 4.00 m split-rail fence (both rails intact, subtle rustic lean, no gate ring)."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    pal = dict(
        root=(0.58, 0.58, 0.61, 1.0),
        rot=(0.59, 0.58, 0.57, 1.0),
        moss=(0.70, 0.80, 0.66, 1.0),
        mid=(0.83, 0.82, 0.79, 1.0),
        top=(0.90, 0.89, 0.85, 1.0),
        cap=(0.99, 0.98, 0.93, 1.0),
        rail_top=(1.00, 0.99, 0.94, 1.0),
        rail_side=(0.89, 0.88, 0.84, 1.0),
        rail_bot=(0.60, 0.64, 0.72, 1.0),
        peg_top=(0.96, 0.94, 0.88, 1.0),
        peg_bot=(0.62, 0.65, 0.71, 1.0),
    )

    p_l = _add_intact_weathered_post(bm, uv, col, -1.90, +0.022, -0.032, 1.058, 0.00, pal)
    p_c = _add_intact_weathered_post(bm, uv, col,  0.00, -0.036, +0.044, 1.045, 0.33, pal)
    p_r = _add_intact_weathered_post(bm, uv, col, +1.90, -0.018, -0.028, 1.052, 0.66, pal)

    c_low = p_c(RAIL_LOW_Z - 0.010)
    c_hi = p_c(RAIL_HIGH_Z - 0.012)

    rail_low = [
        (Vector((-FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.043, 0.058, 0.93, 0.00),
        (Vector((-0.98, -0.016, RAIL_LOW_Z - 0.024)), 0.045, 0.060, 1.00, 0.05),
        (Vector((c_low.x, c_low.y, RAIL_LOW_Z - 0.010)), 0.043, 0.058, 0.93, -0.04),
        (Vector((0.98, +0.018, RAIL_LOW_Z - 0.028)), 0.044, 0.059, 1.00, 0.06),
        (Vector((FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.043, 0.058, 0.93, 0.00),
    ]
    add_hewn_beam(bm, uv, col, rail_low, pal["rail_top"], pal["rail_side"], pal["rail_bot"], u_offset=0.12, square_start=True, square_end=True)

    rail_hi = [
        (Vector((-FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.043, 0.059, 0.93, 0.00),
        (Vector((-0.96, -0.020, RAIL_HIGH_Z - 0.030)), 0.045, 0.061, 1.00, -0.06),
        (Vector((c_hi.x, c_hi.y, RAIL_HIGH_Z - 0.012)), 0.043, 0.058, 0.93, 0.04),
        (Vector((0.96, +0.015, RAIL_HIGH_Z - 0.022)), 0.044, 0.060, 1.00, -0.05),
        (Vector((FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.043, 0.059, 0.93, 0.00),
    ]
    add_hewn_beam(bm, uv, col, rail_hi, pal["rail_top"], pal["rail_side"], pal["rail_bot"], u_offset=0.54, square_start=True, square_end=True)

    for pf, z_low, z_hi, u0 in ((p_l, RAIL_LOW_Z, RAIL_HIGH_Z, 0.05), (p_c, RAIL_LOW_Z - 0.010, RAIL_HIGH_Z - 0.012, 0.38), (p_r, RAIL_LOW_Z, RAIL_HIGH_Z, 0.72)):
        add_wooden_peg(bm, uv, col, pf(z_low), Vector((0.0, 1.0, 0.03)), 0.096, 0.021, pal["peg_top"], pal["peg_bot"], u_offset=u0)
        add_wooden_peg(bm, uv, col, pf(z_hi), Vector((0.0, 1.0, -0.04)), 0.096, 0.021, pal["peg_top"], pal["peg_bot"], u_offset=u0 + 0.14)

    return _finalize_fence_obj("pp_abandoned_fence_intact", bm, mat_timber)


def build_abandoned_fence_sagging(mat_timber: bpy.types.Material) -> bpy.types.Object:
    """Weathered 4.00 m split-rail fence with continuous upper rail and sagging/missing right lower rail."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("Col")

    pal = dict(
        root=(0.58, 0.58, 0.61, 1.0),
        rot=(0.59, 0.58, 0.57, 1.0),
        moss=(0.70, 0.80, 0.66, 1.0),
        mid=(0.83, 0.82, 0.79, 1.0),
        top=(0.90, 0.89, 0.85, 1.0),
        cap=(0.99, 0.98, 0.93, 1.0),
        rail_top=(1.00, 0.99, 0.94, 1.0),
        rail_side=(0.89, 0.88, 0.84, 1.0),
        rail_bot=(0.60, 0.64, 0.72, 1.0),
        peg_top=(0.96, 0.94, 0.88, 1.0),
        peg_bot=(0.62, 0.65, 0.71, 1.0),
    )
    c_iron_top = (0.88, 0.66, 0.58, 1.0)
    c_iron_side = (0.75, 0.59, 0.57, 1.0)
    c_iron_bot = (0.60, 0.57, 0.59, 1.0)

    p_l = _add_intact_weathered_post(bm, uv, col, -1.90, +0.025, -0.040, 1.055, 0.02, pal)
    p_c = _add_intact_weathered_post(bm, uv, col,  0.00, +0.068, -0.088, 1.038, 0.35, pal)
    p_r = _add_intact_weathered_post(bm, uv, col, +1.90, -0.028, +0.036, 1.048, 0.68, pal)

    c_low = p_c(RAIL_LOW_Z - 0.015)
    c_hi = p_c(RAIL_HIGH_Z - 0.032)

    # Continuous weathered upper rail with visible middle sag (exact -2.00..+2.00 m)
    rail_hi = [
        (Vector((-FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.043, 0.059, 0.93, 0.00),
        (Vector((-0.96, -0.048, RAIL_HIGH_Z - 0.052)), 0.045, 0.061, 1.00, 0.08),
        (Vector((c_hi.x, c_hi.y, RAIL_HIGH_Z - 0.032)), 0.043, 0.058, 0.93, 0.11),
        (Vector((0.96, -0.032, RAIL_HIGH_Z - 0.058)), 0.044, 0.060, 1.00, -0.07),
        (Vector((FENCE_HALF_LEN, 0.000, RAIL_HIGH_Z)), 0.043, 0.059, 0.93, 0.00),
    ]
    add_hewn_beam(bm, uv, col, rail_hi, pal["rail_top"], pal["rail_side"], pal["rail_bot"], u_offset=0.50, square_start=True, square_end=True)

    # Left bay lower rail intact (-2.00..0.00 m); right bay lower rail slipped/dipped at center & sagging low
    rail_low = [
        (Vector((-FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.043, 0.058, 0.93, 0.00),
        (Vector((-0.98, -0.035, RAIL_LOW_Z - 0.025)), 0.045, 0.060, 1.00, 0.06),
        (Vector((c_low.x, c_low.y, RAIL_LOW_Z - 0.015)), 0.042, 0.057, 0.92, 0.10),
        (Vector((0.95, -0.060, 0.235)), 0.044, 0.059, 0.96, -0.14),
        (Vector((FENCE_HALF_LEN, 0.000, RAIL_LOW_Z)), 0.043, 0.058, 0.93, 0.00),
    ]
    add_hewn_beam(bm, uv, col, rail_low, pal["rail_top"], pal["rail_side"], pal["rail_bot"], u_offset=0.16, square_start=True, square_end=True)

    # Wooden pegs + 1 modest rusted-iron U-staple on center post upper joint
    for pf, z_low, z_hi, u0 in ((p_l, RAIL_LOW_Z, RAIL_HIGH_Z, 0.08), (p_c, RAIL_LOW_Z - 0.015, RAIL_HIGH_Z - 0.032, 0.42), (p_r, RAIL_LOW_Z, RAIL_HIGH_Z, 0.74)):
        add_wooden_peg(bm, uv, col, pf(z_low), Vector((0.0, 1.0, 0.04)), 0.096, 0.021, pal["peg_top"], pal["peg_bot"], u_offset=u0)
        add_wooden_peg(bm, uv, col, pf(z_hi), Vector((0.0, 1.0, -0.05)), 0.096, 0.021, pal["peg_top"], pal["peg_bot"], u_offset=u0 + 0.12)

    add_iron_strap_band(
        bm, uv, col,
        [
            Vector((c_hi.x - 0.052, c_hi.y - 0.018, c_hi.z + 0.046)),
            Vector((c_hi.x - 0.054, c_hi.y - 0.082, c_hi.z + 0.044)),
            Vector((c_hi.x - 0.048, c_hi.y - 0.082, c_hi.z - 0.044)),
            Vector((c_hi.x - 0.046, c_hi.y - 0.018, c_hi.z - 0.046)),
        ],
        up_hint=Vector((1.0, 0.0, 0.0)),
        half_h=0.010, half_t=0.010,
        col_top=c_iron_top, col_side=c_iron_side, col_bot=c_iron_bot,
        u_offset=0.26,
    )

    return _finalize_fence_obj("pp_abandoned_fence_sagging", bm, mat_timber)


# ---------------------------------------------------------------------------
# Materials, glTF export, and strict programmatic verification
# ---------------------------------------------------------------------------


def make_timber_material(image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="AbandonedFenceWood")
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
    mix = nodes.new(type="ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = ROUGHNESS_MATTE
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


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
        raise RuntimeError(f"export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Point external texture URI strictly to ../textures/abandoned_fence_wood.png & prune stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = f"../textures/{TEX_NAME}"
        img["name"] = TEX_NAME
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    # Enforce strict opaque matte PBR contract
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = ROUGHNESS_MATTE
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

    # Ensure zero translation / rotation / scale on exported nodes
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


def verify_gltf(path: str, asset_id: str) -> dict:
    """Verify exported glTF Y-up bounds, outward normals, matte PBR contract,
    zero node transforms, buried -0.80 m root depth, and linear COLOR_0 >= 0.27 (no COLOR_1)."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"{asset_id}: unexpected node transform '{k}'"

    assert len(doc.get("materials", [])) == 1, f"{asset_id}: expected 1 material"
    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE", f"{asset_id}: alphaMode != OPAQUE"
        assert mat.get("doubleSided") is False, f"{asset_id}: doubleSided not false"
        assert pbr["metallicFactor"] == 0.0, f"{asset_id}: metallic != 0"
        assert abs(pbr["roughnessFactor"] - ROUGHNESS_MATTE) < 1e-4, (
            f"{asset_id}: roughness {pbr['roughnessFactor']} != {ROUGHNESS_MATTE}"
        )
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        assert spec == 0.0, f"{asset_id}: specularFactor != 0 ({spec})"

    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    total_tris = 0
    surfaces = []
    c0_min = 1.0
    c0_max = 0.0
    has_c1 = False

    tris_data: list[tuple[str, tuple[float, float, float], Vector]] = []

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        if "COLOR_1" in attrs:
            has_c1 = True
        assert "COLOR_0" in attrs, f"{asset_id}: missing COLOR_0"

        mat_name = doc["materials"][prim["material"]]["name"]
        positions = _read_accessor(doc, blob, attrs["POSITION"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))

        for c in colors:
            c0_min = min(c0_min, min(c[:3]))
            c0_max = max(c0_max, max(c[:3]))

        tri_count = len(indices) // 3
        total_tris += tri_count
        surfaces.append(
            dict(
                material=mat_name,
                triangles=tri_count,
                transparency="none",
                alpha_scissor_threshold=None,
                cull_disabled=False,
                vertex_color=True,
            )
        )

        for t in range(tri_count):
            i0, i1, i2 = indices[t * 3], indices[t * 3 + 1], indices[t * 3 + 2]
            p0, p1, p2 = Vector(positions[i0]), Vector(positions[i1]), Vector(positions[i2])
            cen = (
                (p0.x + p1.x + p2.x) / 3.0,
                (p0.y + p1.y + p2.y) / 3.0,
                (p0.z + p1.z + p2.z) / 3.0,
            )
            fn = (p1 - p0).cross(p2 - p0)
            if fn.length > 1e-8:
                fn.normalize()
                tris_data.append((mat_name, cen, fn))

    assert not has_c1, f"{asset_id}: unexpected COLOR_1 present"
    assert c0_min >= 0.27 and c0_max > 0.75, (
        f"{asset_id}: linear COLOR_0 range [{c0_min:.4f}, {c0_max:.4f}] violates >= 0.27 floor"
    )

    def check_dir(label: str, pred, axis: int, sign: float, thresh: float = 0.55) -> None:
        hits = 0
        wrong = 0
        for _, cen, fn in tris_data:
            if not pred(cen):
                continue
            if abs(fn[axis]) < thresh:
                continue
            if fn[axis] * sign > thresh:
                hits += 1
            else:
                wrong += 1
        assert hits > 0 and wrong == 0, (
            f"{asset_id} normal check '{label}' FAILED (hits={hits}, wrong={wrong})"
        )

    # Exact 4.00 m modular contract & grounding checks in glTF Y-up space:
    # Blender (x, y, z) -> glTF (x, z, -y)
    assert abs(mins[0] - (-FENCE_HALF_LEN)) < 0.004 and abs(maxs[0] - FENCE_HALF_LEN) < 0.004, (
        f"{asset_id}: X bounds [{mins[0]:.4f}, {maxs[0]:.4f}] != [-2.00, +2.00]"
    )
    assert abs(mins[1] - FENCE_ROOT_Z) < 0.005, f"{asset_id}: root min Y={mins[1]:.4f} != {FENCE_ROOT_Z}"
    assert 1.04 <= maxs[1] <= 1.14, f"{asset_id}: top max Y={maxs[1]:.4f} outside [1.04, 1.14]"

    check_dir("post_root_bot", lambda c: c[1] < FENCE_ROOT_Z + 0.01, axis=1, sign=-1.0)
    check_dir("post_caps_up", lambda c: c[1] > 1.02, axis=1, sign=1.0, thresh=0.35)
    check_dir("rail_left_end", lambda c: c[0] < -1.99, axis=0, sign=-1.0)
    check_dir("rail_right_end", lambda c: c[0] > 1.99, axis=0, sign=1.0)

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    mins_r = [round(v, 3) for v in mins]
    return dict(
        id=asset_id,
        triangles=total_tris,
        height_m=size[1],
        footprint_radius_m=round(max_r, 3),
        aabb_min_m=mins_r,
        aabb_size_m=size,
        material_count=len(doc["materials"]),
        surfaces=surfaces,
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
    )


# ---------------------------------------------------------------------------
# 2-Row Studio Preview Render (1280x960):
#   Top row (1280x480): Large close-up 3/4 view of ONE 4.00 m module
#   Bottom row (1280x480): 3-section flat chain + 2-section 30-deg slope check
# ---------------------------------------------------------------------------


def _make_simple_mat(
    name: str,
    rgba_val: tuple[float, float, float, float],
    alpha: float = 1.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_val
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


def _place_copy(
    src: bpy.types.Object,
    name: str,
    loc: tuple[float, float, float],
    rot_euler: tuple[float, float, float],
) -> bpy.types.Object:
    dup = src.copy()
    dup.name = name
    dup.location = loc
    dup.rotation_euler = rot_euler
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)
    return dup


def _setup_lighting_and_world(scene: bpy.types.Scene) -> None:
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
    sun.data.energy = 2.85
    sun.data.color = (1.0, 0.95, 0.87)
    sun.rotation_euler = (math.radians(42), 0.0, math.radians(-32))

    bpy.ops.object.light_add(type="AREA", location=(10.0, -18.0, 8.0))
    fill = bpy.context.active_object
    fill.data.energy = 520.0
    fill.data.size = 16.0
    fill.data.color = (0.85, 0.92, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(24))


def _render_to_file(scene: bpy.types.Scene, path: str, width: int, height: int, samples: int = 36) -> None:
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = samples
            bpy.ops.render.render(write_still=True)
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def _clear_preview_objs(objs: list[bpy.types.Object]) -> None:
    for o in objs:
        if o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)


def render_preview(fence: bpy.types.Object) -> str:
    """Render 1280x960 2-row studio preview sheet:
    - Top row (1280x480): Large close-up 3/4 view of one 4.00 m module (front 3/4
      on left + angled close-up on right) showing tilting center post, stepped
      multi-shard wood splinters, joints/pegs, ground-collar rot/moss, plunging
      snapped rail, natural angled loose rail, and -0.80 m buried roots.
    - Bottom row (1280x480): 3-section flat chained run (12.0 m) + 2-section
      30-degree slope check proving seamless tiling and zero floating roots."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    top_tmp = os.path.join(PREVIEW_DIR, f"._{ASSET_ID}_top_tmp.png")
    bot_tmp = os.path.join(PREVIEW_DIR, f"._{ASSET_ID}_bot_tmp.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    scene = bpy.context.scene
    _setup_lighting_and_world(scene)

    mat_ground = _make_simple_mat("PrairieDatum", (0.42, 0.37, 0.25, 1.0), alpha=0.40)
    mat_datum = _make_simple_mat("DatumLine", (0.95, 0.97, 1.00, 1.0), alpha=0.95)
    mat_scale = _make_simple_mat("ScalePostOrange", (0.92, 0.36, 0.10, 1.0), alpha=1.0)
    mat_scale_band = _make_simple_mat("ScaleBandWhite", (0.95, 0.96, 0.98, 1.0), alpha=1.0)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.clip_start = 0.05
    cam.data.clip_end = 160.0
    scene.camera = cam

    # =========================================================================
    # TOP ROW (1280x480): LARGE CLOSE-UP 3/4 VIEW OF ONE 4.00 m MODULE
    # =========================================================================
    top_objs: list[bpy.types.Object] = []
    hero_yaw = math.radians(22.0)
    ux_h = Vector((math.cos(hero_yaw), math.sin(hero_yaw), 0.0))
    uy_h = Vector((-math.sin(hero_yaw), math.cos(hero_yaw), 0.0))

    top_objs.append(_place_copy(fence, "hero_closeup", (0.0, 0.0, 0.0), (0.0, 0.0, hero_yaw)))

    # Translucent Z = 0 datum plane framing the single 4.00 m module
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    g_top = bpy.context.active_object
    g_top.scale = (5.2, 2.2, 1.0)
    g_top.rotation_euler = (0.0, 0.0, hero_yaw)
    g_top.data.materials.append(mat_ground)
    top_objs.append(g_top)

    dt_pos = -uy_h * 1.10
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=tuple(dt_pos))
    dt = bpy.context.active_object
    dt.scale = (5.2, 0.024, 0.024)
    dt.rotation_euler = (0.0, 0.0, hero_yaw)
    dt.data.materials.append(mat_datum)
    top_objs.append(dt)

    # 1.80 m scale post tucked neatly at the right edge of the close-up
    sp_pos = ux_h * 2.42 - uy_h * 0.05
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(sp_pos.x, sp_pos.y, 0.90))
    sp_t = bpy.context.active_object
    sp_t.scale = (0.075, 0.075, 1.80)
    sp_t.rotation_euler = (0.0, 0.0, hero_yaw)
    sp_t.data.materials.append(mat_scale)
    top_objs.append(sp_t)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(sp_pos.x, sp_pos.y, 1.00))
    sb_t = bpy.context.active_object
    sb_t.scale = (0.090, 0.090, 0.038)
    sb_t.rotation_euler = (0.0, 0.0, hero_yaw)
    sb_t.data.materials.append(mat_scale_band)
    top_objs.append(sb_t)

    bpy.context.view_layer.update()
    cam.data.lens = 46.0
    _aim_camera(cam, Vector((0.28, -8.30, 1.65)), Vector((0.14, 0.0, 0.16)))
    _render_to_file(scene, top_tmp, 1280, 480, samples=44)
    _clear_preview_objs(top_objs)

    # =========================================================================
    # BOTTOM ROW (1280x480): 3-SECTION FLAT CHAIN + 2-SECTION 30-DEG SLOPE
    # =========================================================================
    bot_objs: list[bpy.types.Object] = []

    # Left group: 3 chained sections (12.0 m) + 1.80 m scale post on flat Z = 0
    left_origin = Vector((-5.60, 0.35, 0.0))
    left_yaw = math.radians(18.0)
    ux_l = Vector((math.cos(left_yaw), math.sin(left_yaw), 0.0))
    uy_l = Vector((-math.sin(left_yaw), math.cos(left_yaw), 0.0))

    for i, offset in enumerate((-4.0, 0.0, 4.0)):
        pos = left_origin + ux_l * offset
        bot_objs.append(_place_copy(fence, f"abandoned_chain_{i}", tuple(pos), (0.0, 0.0, left_yaw)))

    scale_pos = left_origin + ux_l * 6.55 - uy_l * 0.10
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(scale_pos.x, scale_pos.y, 0.90))
    spost = bpy.context.active_object
    spost.scale = (0.09, 0.09, 1.80)
    spost.rotation_euler = (0.0, 0.0, left_yaw)
    spost.data.materials.append(mat_scale)
    bot_objs.append(spost)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(scale_pos.x, scale_pos.y, 1.00))
    sband = bpy.context.active_object
    sband.scale = (0.105, 0.105, 0.045)
    sband.rotation_euler = (0.0, 0.0, left_yaw)
    sband.data.materials.append(mat_scale_band)
    bot_objs.append(sband)

    g_left_pos = left_origin + ux_l * 0.45
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(g_left_pos.x, g_left_pos.y, 0.0))
    g_left = bpy.context.active_object
    g_left.scale = (14.2, 3.4, 1.0)
    g_left.rotation_euler = (0.0, 0.0, left_yaw)
    g_left.data.materials.append(mat_ground)
    bot_objs.append(g_left)

    dl_pos = g_left_pos - uy_l * 1.70
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=tuple(dl_pos))
    dl = bpy.context.active_object
    dl.scale = (14.2, 0.035, 0.035)
    dl.rotation_euler = (0.0, 0.0, left_yaw)
    dl.data.materials.append(mat_datum)
    bot_objs.append(dl)

    # Right group: 2 chained sections on a 30-DEGREE TEST SLOPE (26-deg pitch -> 4-deg mismatch)
    slope_rad = math.radians(30.0)
    fence_pitch_rad = math.radians(26.0)
    right_origin = Vector((6.20, 0.25, 0.85))
    right_yaw = math.radians(-16.0)

    rot_hill = Matrix.Rotation(right_yaw, 3, "Z") @ Matrix.Rotation(-slope_rad, 3, "Y")
    rot_fence = Matrix.Rotation(right_yaw, 3, "Z") @ Matrix.Rotation(-fence_pitch_rad, 3, "Y")
    fence_euler = rot_fence.to_euler()
    hill_euler = rot_hill.to_euler()

    for i, local_x in enumerate((-2.0, 2.0)):
        pos = right_origin + rot_fence @ Vector((local_x, 0.0, 0.0))
        bot_objs.append(_place_copy(fence, f"abandoned_slope_{i}", tuple(pos), tuple(fence_euler)))

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=tuple(right_origin))
    g_right = bpy.context.active_object
    g_right.scale = (9.4, 3.4, 1.0)
    g_right.rotation_euler = tuple(hill_euler)
    g_right.data.materials.append(mat_ground)
    bot_objs.append(g_right)

    dr_pos = right_origin + rot_hill @ Vector((0.0, -1.70, 0.0))
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=tuple(dr_pos))
    dr = bpy.context.active_object
    dr.scale = (9.4, 0.035, 0.035)
    dr.rotation_euler = tuple(hill_euler)
    dr.data.materials.append(mat_datum)
    bot_objs.append(dr)

    hr_pos = right_origin + rot_hill @ Vector((-4.7, -1.70, 0.0))
    bpy.ops.mesh.primitive_cube_add(
        size=1.0,
        location=(hr_pos.x + 2.4 * math.cos(right_yaw), hr_pos.y + 2.4 * math.sin(right_yaw), hr_pos.z),
    )
    h_ref = bpy.context.active_object
    h_ref.scale = (4.8, 0.026, 0.026)
    h_ref.rotation_euler = (0.0, 0.0, right_yaw)
    h_ref.data.materials.append(_make_simple_mat("HorizRef", (0.85, 0.90, 0.96, 1.0), alpha=0.65))
    bot_objs.append(h_ref)

    bpy.context.view_layer.update()
    cam.data.lens = 36.0
    _aim_camera(cam, Vector((-0.25, -26.5, 4.75)), Vector((-0.25, 0.25, 0.72)))
    _render_to_file(scene, bot_tmp, 1280, 480, samples=36)
    _clear_preview_objs(bot_objs)

    # =========================================================================
    # COMPOSITE TOP + BOTTOM ROWS INTO SINGLE 1280x960 PNG (PURE BLENDER API)
    # =========================================================================
    img_top = bpy.data.images.load(top_tmp, check_existing=False)
    img_bot = bpy.data.images.load(bot_tmp, check_existing=False)
    w, h_row = 1280, 480
    div_h = 4
    total_h = h_row * 2 + div_h

    px_top = [0.0] * (w * h_row * 4)
    px_bot = [0.0] * (w * h_row * 4)
    img_top.pixels.foreach_get(px_top)
    img_bot.pixels.foreach_get(px_bot)

    div_row = [0.15, 0.20, 0.27, 1.0] * (w * div_h)
    combined = px_bot + div_row + px_top  # Blender image rows go bottom-to-top

    out_img = bpy.data.images.new(f"{ASSET_ID}_sheet", w, total_h, alpha=False)
    out_img.pixels.foreach_set(combined)
    out_img.update()
    out_img.filepath_raw = out_path
    out_img.file_format = "PNG"
    out_img.save()

    bpy.data.images.remove(img_top)
    bpy.data.images.remove(img_bot)
    bpy.data.images.remove(out_img)
    for tmp in (top_tmp, bot_tmp):
        if os.path.isfile(tmp):
            os.remove(tmp)

    print(f"rendered 2-row studio preview {out_path} ({w}x{total_h})")
    return out_path


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def render_variants_preview(
    fence_intact: bpy.types.Object,
    fence_hero: bpy.types.Object,
    fence_sagging: bpy.types.Object,
) -> str:
    """Cycles studio render of all 3 abandoned fence variants chained end-to-end (12 m run)."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_variants.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT") or o.name.startswith("Preview"):
            bpy.data.objects.remove(o, do_unlink=True)

    fence_intact.location = Vector((-4.0, 0.0, 0.0))
    fence_hero.location = Vector((0.0, 0.0, 0.0))
    fence_sagging.location = Vector((4.0, 0.0, 0.0))

    scene = bpy.context.scene
    _setup_lighting_and_world(scene)
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "PreviewGround"
    ground.data.materials.append(_make_simple_mat("PrairieGroundF", (0.34, 0.42, 0.24, 1.0)))

    cam_d = bpy.data.cameras.new("CamFV")
    cam_d.lens = 38.0
    cam_o = bpy.data.objects.new("CamFV", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o
    _aim_camera(cam_o, Vector((-5.5, -10.0, 2.4)), Vector((0.0, 0.0, 0.52)))

    _render_to_file(scene, out_path, 1280, 640, samples=24)
    for f in (fence_intact, fence_hero, fence_sagging):
        f.location = Vector((0.0, 0.0, 0.0))
    return out_path


def main() -> int:
    clear_scene()
    existing_tex = os.path.join(TEX_DIR, TEX_NAME)
    tex_path = existing_tex if os.path.isfile(existing_tex) else generate_texture()
    mat_timber = make_timber_material(tex_path)

    fence_hero = build_abandoned_fence(mat_timber)
    fence_intact = build_abandoned_fence_intact(mat_timber)
    fence_sagging = build_abandoned_fence_sagging(mat_timber)

    for asset_id, fence in (
        (ASSET_ID, fence_hero),
        ("pp_abandoned_fence_intact", fence_intact),
        ("pp_abandoned_fence_sagging", fence_sagging),
    ):
        gltf_path = export_gltf(fence, asset_id)
        info = verify_gltf(gltf_path, asset_id)
        print(
            f"VERIFIED {asset_id}: tris={info['triangles']} mats={info['material_count']} "
            f"aabb_min={info['aabb_min_m']} aabb_size={info['aabb_size_m']} "
            f"footprint_r={info['footprint_radius_m']} c0=[{info['c0_min']}, {info['c0_max']}]"
        )
        print("SURFACES:", json.dumps(info["surfaces"]))

    preview = render_variants_preview(fence_intact, fence_hero, fence_sagging)
    print(f"PREVIEW: {preview}")
    print("PP_ABANDONED_FENCE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
