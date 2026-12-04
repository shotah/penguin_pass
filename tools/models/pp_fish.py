# SPDX-License-Identifier: CC0-1.0
"""Sculpted 3D faceted origami collectible fish for Penguin Pass (`pp_fish`, `pp_fish_gold`).

Builds two sleek, watertight, outward-wound, flat-shaded 3D faceted origami fish
matching `docs/art-direction.md`, `docs/ui.md`, and `docs/blender-assets.md`:
- `pp_fish`: normal collectible (~0.46 m long x ~0.18 m tall x ~0.12 m thick,
  140-260 tris). Crisp glacier-silver / ice-blue faceted body (`#AEE0F0`-`#D8F0F8`),
  cool glacier shadow underside (`#74A6BC`, sRGB >= 0.45), and warm `sun` gold
  (`#FFD166`) beveled 3D fins.
- `pp_fish_gold`: golden boost powerup (~0.62 m long x ~0.24 m tall fish body x
  ~0.15 m thick, plus a tilted faceted octagonal `sun`-gold halo orbiting cleanly
  around its waist, 220-380 tris). Sculpted `sun` gold (`#FFD166`) body, luminous
  ivory-gold belly ridge (`#F8E5A8`), and warm `ember` (`#F08A4B`) beveled fins.

Coordinate & glTF contract:
- Pointed nose along Blender `+X` (glTF `+X`).
- Forked 3D swallowtail along Blender `-X` (glTF `-X`).
- Dorsal ridge up along Blender `+Z` (glTF `+Y`).
- Symmetric left/right flanks along Blender `±Y` (glTF `∓Z`).
- Centered cleanly around `[0, 0, 0]` (`origin_at_base: false`, `lift_m: 0.0`).
- Opaque (`alphaMode: OPAQUE`), single-sided (`doubleSided: false`), flat-shaded,
  single mesh & single matte material (`Fish`), external 512x512 neutral bright
  matte paper/alabaster grain texture (`../textures/fish_matte.png`), linear
  `COLOR_0` carrying palette hues, no `COLOR_1`, `baseColorFactor: [1, 1, 1, 1]`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fish.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

TEX_NAME = "fish_matte.png"
TEX_SIZE = 512
TEX_MEAN_SRGB = 0.955

# Face region tags stored in a BMesh int layer during geometry construction.
REG_DORSAL_CROWN = 0
REG_UPPER_FLANK = 1
REG_MID_FLANK = 2
REG_LOWER_BELLY = 3
REG_VENTRAL_KEEL = 4
REG_FIN_UPPER = 5
REG_FIN_LOWER = 6
REG_FIN_TAIL = 7
REG_HALO_OUTER = 8
REG_HALO_INNER = 9

# Brand & art-direction sRGB palette anchors:
#   sun   #FFD166 = (1.000, 0.820, 0.400)
#   ember #F08A4B = (0.941, 0.541, 0.294)
#   snow  #F4F8FF = (0.957, 0.973, 1.000)
#   ink   #0B1220 = (0.043, 0.071, 0.125)

NORMAL_PALETTE = {
    "crown": (0.855, 0.949, 0.980),         # #DAF2FA crisp sunlit glacier-silver
    "upper_flank": (0.745, 0.906, 0.961),   # #BEE7F5 ice-silver upper flank
    "mid_flank": (0.640, 0.855, 0.933),     # #A3DAEE glacier ice-blue fold
    "gill_accent": (0.565, 0.796, 0.886),   # #90CBE2 crisp sculpted cheek crease
    "lower_belly": (0.478, 0.690, 0.788),   # #7AB0C9 cool shadow belly (>= 0.45 sRGB)
    "keel": (0.455, 0.643, 0.729),          # #74A4BA cool glacier underside >= 0.45
    "fin_bright": (1.000, 0.820, 0.400),    # #FFD166 brand sun gold
    "fin_shade": (0.935, 0.700, 0.240),     # #EEB33D rich beveled gold underside
    "tail_bright": (1.000, 0.835, 0.430),   # #FFD56E sunlit swallowtail
    "tail_shade": (0.920, 0.680, 0.235),    # #EBAD3C folded gold tail facet
}

GOLD_PALETTE = {
    "crown": (1.000, 0.845, 0.430),         # #FFD76E gleaming sunlit sun gold
    "upper_flank": (1.000, 0.820, 0.400),   # #FFD166 rich brand sun gold
    "mid_flank": (0.985, 0.765, 0.290),     # #FBC34A saturated sculpted gold
    "gill_accent": (0.945, 0.700, 0.245),   # #F1B33E crisp origami cheek fold
    "lower_belly": (0.973, 0.898, 0.659),   # #F8E5A8 luminous ivory-gold belly
    "keel": (0.945, 0.845, 0.550),          # #F1D78C warm ivory-gold ventral ridge
    "fin_bright": (0.955, 0.545, 0.290),    # #F48B4A vivid brand ember fins
    "fin_shade": (0.865, 0.425, 0.195),     # #DD6C32 deep sculpted ember bevel
    "tail_bright": (0.960, 0.565, 0.305),   # #F5904E bright ember swallowtail
    "tail_shade": (0.855, 0.420, 0.190),    # #DA6B30 folded ember tail bevel
    "halo_outer": (1.000, 0.820, 0.400),    # #FFD166 crisp sun-gold halo
    "halo_inner": (1.000, 0.885, 0.520),    # #FFE285 bright sunlit inner bevel
    "halo_shade": (0.945, 0.705, 0.245),    # #F1B43E warm gold lower bevel
}


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash2(x: float, y: float, salt: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + salt * 74.7) * 43758.5453123)


def hash3(x: float, y: float, z: float, salt: float = 0.0) -> float:
    return _fract(
        math.sin(x * 127.1 + y * 311.7 + z * 74.7 + salt * 19.19) * 43758.5453123
    )


def mix3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    t = clamp(t, 0.0, 1.0)
    return (
        a[0] * (1.0 - t) + b[0] * t,
        a[1] * (1.0 - t) + b[1] * t,
        a[2] * (1.0 - t) + b[2] * t,
    )


def srgb_to_linear(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def srgb_rgb_to_vc_linear(
    rgb: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Convert target sRGB albedo into linear COLOR_0 compensating for texture brightness."""
    tex_lin = srgb_to_linear(TEX_MEAN_SRGB)
    return (
        clamp(srgb_to_linear(rgb[0]) / tex_lin, 0.0, 1.0),
        clamp(srgb_to_linear(rgb[1]) / tex_lin, 0.0, 1.0),
        clamp(srgb_to_linear(rgb[2]) / tex_lin, 0.0, 1.0),
    )


def value_noise_periodic(u: float, v: float, period: int, salt: float) -> float:
    """Seamlessly tileable 2D value noise on [0, 1)^2 with integer period."""
    fx = (u * period) % period
    fy = (v * period) % period
    ix = int(math.floor(fx))
    iy = int(math.floor(fy))
    tx = fx - ix
    ty = fy - iy
    sx = tx * tx * (3.0 - 2.0 * tx)
    sy = ty * ty * (3.0 - 2.0 * ty)
    x0, x1 = ix % period, (ix + 1) % period
    y0, y1 = iy % period, (iy + 1) % period
    n00 = hash2(x0, y0, salt)
    n10 = hash2(x1, y0, salt)
    n01 = hash2(x0, y1, salt)
    n11 = hash2(x1, y1, salt)
    a = n00 * (1.0 - sx) + n10 * sx
    b = n01 * (1.0 - sx) + n11 * sx
    return a * (1.0 - sy) + b * sy


def fbm_periodic(u: float, v: float, base_period: int, octaves: int, salt: float) -> float:
    total = 0.0
    amp = 0.5
    norm = 0.0
    period = base_period
    for i in range(octaves):
        total += amp * value_noise_periodic(u, v, period, salt + i * 17.3)
        norm += amp
        amp *= 0.5
        period *= 2
    return total / norm


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


# ---------------------------------------------------------------------------
# Neutral Bright Matte Paper / Carved-Alabaster Texture (512x512)
# ---------------------------------------------------------------------------


def paint_fish_matte_texture(out_dir: str) -> str:
    """Generate a seamless 512x512 neutral bright matte grain texture.

    Subtle low-frequency origami paper fibre / satin alabaster texture centered
    around sRGB ~0.955 so `COLOR_0` carries crisp travel-poster palette hues
    without high-frequency noise or dark blotches.
    """
    os.makedirs(out_dir, exist_ok=True)
    size = TEX_SIZE
    img = bpy.data.images.new(TEX_NAME, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)
    min_v, max_v, sum_v = 1.0, 0.0, 0.0

    for y in range(size):
        v = y / size
        row = y * size
        for x in range(size):
            u = x / size
            broad = fbm_periodic(u, v, 4, 2, 3.7) - 0.5
            # Subtle directional origami paper fibre weave (low contrast, clean at 800p).
            fibre_u = value_noise_periodic(u, v * 0.25, 16, 11.4) - 0.5
            fibre_v = value_noise_periodic(u * 0.25, v, 16, 23.8) - 0.5
            val = TEX_MEAN_SRGB + 0.032 * broad + 0.014 * fibre_u + 0.012 * fibre_v
            val = clamp(val, 0.915, 0.985)
            min_v = min(min_v, val)
            max_v = max(max_v, val)
            sum_v += val
            i = (row + x) * 4
            buf[i] = val
            buf[i + 1] = val
            buf[i + 2] = val
            buf[i + 3] = 1.0

    mean_v = sum_v / (size * size)
    img.pixels.foreach_set(buf)
    img.file_format = "PNG"
    path = os.path.join(out_dir, TEX_NAME)
    img.filepath_raw = path
    img.save()
    img.reload()
    print(f"wrote {path} (sRGB min={min_v:.3f} mean={mean_v:.3f} max={max_v:.3f})")
    return path


# ---------------------------------------------------------------------------
# Outward-Wound Origami BMesh Builders
# ---------------------------------------------------------------------------


def _add_outward_tri(
    bm: bmesh.types.BMesh,
    reg_layer,
    v0: bmesh.types.BMVert,
    v1: bmesh.types.BMVert,
    v2: bmesh.types.BMVert,
    interior_ref: Vector,
    region: int,
) -> bmesh.types.BMFace:
    """Create a triangle wound CCW from outside (away from `interior_ref`)."""
    p0, p1, p2 = v0.co, v1.co, v2.co
    centroid = (p0 + p1 + p2) / 3.0
    hint = centroid - interior_ref
    n = (p1 - p0).cross(p2 - p0)
    verts = (v0, v2, v1) if n.dot(hint) < 0.0 else (v0, v1, v2)
    face = bm.faces.new(verts)
    face.smooth = False
    face[reg_layer] = region
    return face


def _add_bipyramid_fin(
    bm: bmesh.types.BMesh,
    reg_layer,
    perimeter: list[Vector],
    apex_pos: Vector,
    apex_neg: Vector,
    reg_pos: int,
    reg_neg: int,
) -> None:
    """Build a closed 3D beveled origami fin around a planar perimeter + 2 ridge apexes."""
    p_verts = [bm.verts.new(p) for p in perimeter]
    vp = bm.verts.new(apex_pos)
    vn = bm.verts.new(apex_neg)
    center = (apex_pos + apex_neg) * 0.5
    n = len(p_verts)
    for i in range(n):
        a = p_verts[i]
        b = p_verts[(i + 1) % n]
        _add_outward_tri(bm, reg_layer, vp, a, b, center, reg_pos)
        _add_outward_tri(bm, reg_layer, vn, b, a, center, reg_neg)


def _add_ridged_fin(
    bm: bmesh.types.BMesh,
    reg_layer,
    perimeter: list[Vector],
    ridge_front_pos: Vector,
    ridge_back_pos: Vector,
    ridge_front_neg: Vector,
    ridge_back_neg: Vector,
    split_indices: tuple[int, int],
    reg_pos: int,
    reg_neg: int,
) -> None:
    """Closed 3D beveled fin with a 2-point sculpted central spine ridge on each side.

    `perimeter` is ordered around the silhouette; `split_indices = (i_top, i_bot)`
    connects the front spine vertex to `perimeter[0..=i_top]` and `[i_bot..n]` and
    the back spine vertex to `perimeter[i_top..=i_bot]`, creating a crisp multi-facet
    tapered dorsal fin ridge.
    """
    p_verts = [bm.verts.new(p) for p in perimeter]
    n = len(p_verts)
    i_top, i_bot = split_indices

    rf_p = bm.verts.new(ridge_front_pos)
    rb_p = bm.verts.new(ridge_back_pos)
    rf_n = bm.verts.new(ridge_front_neg)
    rb_n = bm.verts.new(ridge_back_neg)

    center = (ridge_front_pos + ridge_back_pos + ridge_front_neg + ridge_back_neg) * 0.25

    for rf, rb, reg in ((rf_p, rb_p, reg_pos), (rf_n, rb_n, reg_neg)):
        # Front fan: perimeter[i_bot..n-1..0..i_top] around rf
        idx = i_bot
        while idx != i_top:
            nxt = (idx + 1) % n
            _add_outward_tri(bm, reg_layer, rf, p_verts[idx], p_verts[nxt], center, reg)
            idx = nxt
        # Back fan: perimeter[i_top..i_bot] around rb
        idx = i_top
        while idx != i_bot:
            nxt = (idx + 1) % n
            _add_outward_tri(bm, reg_layer, rb, p_verts[idx], p_verts[nxt], center, reg)
            idx = nxt
        # Bridge triangles joining the two spine vertices cleanly to the split boundary
        _add_outward_tri(bm, reg_layer, rf, p_verts[i_top], rb, center, reg)
        _add_outward_tri(bm, reg_layer, rb, p_verts[i_bot], rf, center, reg)


def _add_octagonal_halo(
    bm: bmesh.types.BMesh,
    reg_layer,
    radius: float,
    half_r: float,
    half_t: float,
    tilt_euler_deg: tuple[float, float, float],
    center_offset: Vector,
) -> list[Vector]:
    """Add a sleek tilted diamond-pointed faceted octagonal geometric halo ring.

    Vertices sit at 0/45/90/135... deg so crisp pointed crown/keel apexes frame
    the fish instead of boxy flat horizontal bars. Built as a closed watertight
    diamond-section torus (8 segments x 4 sides x 2 = 64 tris), wound outward.
    Returns all halo vertex positions for programmatic clearance checks.
    """
    segments = 8
    rot = Euler(tuple(math.radians(a) for a in tilt_euler_deg), "XYZ").to_matrix()

    ring_verts: list[list[bmesh.types.BMVert]] = []
    ring_centers: list[Vector] = []
    halo_pts: list[Vector] = []
    for i in range(segments):
        # Diamond-pointed octagon in the Y-Z plane (apexes at top/bottom/flanks).
        ang = (i / segments) * math.tau
        rad_dir = Vector((0.0, math.cos(ang), math.sin(ang)))
        ax_dir = Vector((1.0, 0.0, 0.0))
        c_local = rad_dir * radius
        pts_local = [
            c_local + rad_dir * half_r,       # 0: outer sharp ridge
            c_local + ax_dir * half_t,        # 1: +X side bevel
            c_local - rad_dir * half_r,       # 2: inner sharp ridge
            c_local - ax_dir * half_t,        # 3: -X side bevel
        ]
        c_world = (rot @ c_local) + center_offset
        ring_centers.append(c_world)
        verts = []
        for p in pts_local:
            pw = (rot @ p) + center_offset
            halo_pts.append(pw)
            verts.append(bm.verts.new(pw))
        ring_verts.append(verts)

    for i in range(segments):
        nxt = (i + 1) % segments
        tube_mid = (ring_centers[i] + ring_centers[nxt]) * 0.5
        for side in range(4):
            s_nxt = (side + 1) % 4
            a = ring_verts[i][side]
            b = ring_verts[i][s_nxt]
            c = ring_verts[nxt][s_nxt]
            d = ring_verts[nxt][side]
            # Outer facets (sides 0 and 3) vs luminous inner bevels (sides 1 and 2)
            reg = REG_HALO_OUTER if side in (0, 3) else REG_HALO_INNER
            _add_outward_tri(bm, reg_layer, a, b, c, tube_mid, reg)
            _add_outward_tri(bm, reg_layer, a, c, d, tube_mid, reg)

    return halo_pts


def build_origami_fish(
    name: str,
    target_length_m: float,
    golden: bool,
) -> tuple[bpy.types.Object, list[int]]:
    """Construct a sleek sculpted 3D faceted origami fish centered at [0, 0, 0].

    Normalized coordinates span x in [-0.50, +0.50] along Blender X:
    - Nose tip at +0.50 (Blender +X -> glTF +X)
    - Swallowtail tips at -0.50 (Blender -X -> glTF -X)
    - Dorsal up along Blender +Z (glTF +Y)
    - Symmetric flanks along Blender ±Y (glTF ∓Z)
    """
    s = target_length_m
    bm = bmesh.new()
    reg_layer = bm.faces.layers.int.new("region")

    # 6 octagonal origami cross-section rings from chiseled prow to tail peduncle.
    # Each tuple: (x, z_top, z_upper, z_lat, z_lower, z_bot, y_upper, y_lat, y_lower)
    # Widest hydrodynamic shoulder sits at Ring 2 (x = +0.165, ~33% back from nose).
    ring_specs = [
        (0.405, 0.064, 0.042, 0.002, -0.034, -0.052, 0.028, 0.052, 0.026),
        (0.285, 0.114, 0.076, 0.006, -0.058, -0.090, 0.054, 0.094, 0.048),
        (0.155, 0.136, 0.090, 0.008, -0.068, -0.106, 0.068, 0.116, 0.060),
        (-0.025, 0.120, 0.078, 0.005, -0.058, -0.092, 0.054, 0.092, 0.048),
        (-0.185, 0.072, 0.046, 0.002, -0.036, -0.056, 0.029, 0.050, 0.026),
        (-0.295, 0.032, 0.020, 0.000, -0.018, -0.030, 0.013, 0.023, 0.013),
    ]

    rings: list[list[bmesh.types.BMVert]] = []
    for x, z_top, z_u, z_lat, z_l, z_bot, y_u, y_lat, y_l in ring_specs:
        pts = [
            Vector((x * s, 0.0, z_top * s)),         # 0: dorsal ridge
            Vector((x * s, y_u * s, z_u * s)),       # 1: +Y upper chine
            Vector((x * s, y_lat * s, z_lat * s)),   # 2: +Y lateral crease
            Vector((x * s, y_l * s, z_l * s)),       # 3: +Y lower chine
            Vector((x * s, 0.0, z_bot * s)),         # 4: ventral keel
            Vector((x * s, -y_l * s, z_l * s)),      # 5: -Y lower chine
            Vector((x * s, -y_lat * s, z_lat * s)),  # 6: -Y lateral crease
            Vector((x * s, -y_u * s, z_u * s)),      # 7: -Y upper chine
        ]
        rings.append([bm.verts.new(p) for p in pts])

    nose_v = bm.verts.new(Vector((0.500 * s, 0.0, -0.002 * s)))
    tail_cap_v = bm.verts.new(Vector((-0.330 * s, 0.0, 0.0)))

    # Segment interior centers strictly inside each convex ring slice.
    def ring_region(seg_idx: int) -> int:
        # 0: top->u_pos, 1: u_pos->lat_pos, 2: lat_pos->l_pos, 3: l_pos->bot
        # 4: bot->l_neg, 5: l_neg->lat_neg, 6: lat_neg->u_neg, 7: u_neg->top
        if seg_idx in (0, 7):
            return REG_DORSAL_CROWN
        if seg_idx in (1, 6):
            return REG_UPPER_FLANK
        if seg_idx in (2, 5):
            return REG_MID_FLANK
        return REG_VENTRAL_KEEL

    # 1. Pointed origami nose prow pyramid (8 tris).
    nose_ref = Vector((0.36 * s, 0.0, 0.0))
    r0 = rings[0]
    for i in range(8):
        nxt = (i + 1) % 8
        _add_outward_tri(bm, reg_layer, nose_v, r0[i], r0[nxt], nose_ref, ring_region(i))

    # 2. Mirror-symmetric faceted origami fuselage strips between consecutive rings (80 tris).
    for r_idx in range(len(rings) - 1):
        ra = rings[r_idx]
        rb = rings[r_idx + 1]
        xa = ring_specs[r_idx][0]
        xb = ring_specs[r_idx + 1][0]
        seg_ref = Vector((0.5 * (xa + xb) * s, 0.0, 0.0))
        expanding = ring_specs[r_idx + 1][7] >= ring_specs[r_idx][7]

        for i in range(8):
            nxt = (i + 1) % 8
            reg = ring_region(i)
            # Mark lower belly slightly distinctly on the wide belly facets.
            if i in (2, 5) and r_idx in (1, 2, 3):
                reg = REG_LOWER_BELLY
            # Keep left (+Y: i in 0..3) and right (-Y: i in 4..7) diagonals strictly mirrored!
            is_pos_side = i < 4
            # Forward chevron sweep on expanding bow, aft chevron sweep on tapering stern.
            flip_diag = (not is_pos_side) ^ (not expanding)
            a0, a1 = ra[i], ra[nxt]
            b0, b1 = rb[i], rb[nxt]
            if not flip_diag:
                _add_outward_tri(bm, reg_layer, a0, a1, b1, seg_ref, reg)
                _add_outward_tri(bm, reg_layer, a0, b1, b0, seg_ref, reg)
            else:
                _add_outward_tri(bm, reg_layer, a0, a1, b0, seg_ref, reg)
                _add_outward_tri(bm, reg_layer, a1, b1, b0, seg_ref, reg)

    # 3. Closed peduncle cap tucked cleanly inside the caudal tail root (8 tris).
    r_last = rings[-1]
    tail_ref = Vector((-0.24 * s, 0.0, 0.0))
    for i in range(8):
        nxt = (i + 1) % 8
        _add_outward_tri(bm, reg_layer, tail_cap_v, r_last[nxt], r_last[i], tail_ref, ring_region(i))

    # 4. Swept 3D beveled dorsal fin (bold crisp origami crest, 14 tris).
    dorsal_perim = [
        Vector((0.158 * s, 0.0, 0.100 * s)),   # 0: embedded root front
        Vector((0.032 * s, 0.0, 0.198 * s)),   # 1: leading sweep shoulder
        Vector((-0.078 * s, 0.0, 0.220 * s)),  # 2: crisp swept dorsal tip
        Vector((-0.094 * s, 0.0, 0.144 * s)),  # 3: sleek concave trailing notch
        Vector((-0.142 * s, 0.0, 0.074 * s)),  # 4: embedded root back
    ]
    _add_ridged_fin(
        bm,
        reg_layer,
        dorsal_perim,
        ridge_front_pos=Vector((0.040 * s, 0.025 * s, 0.134 * s)),
        ridge_back_pos=Vector((-0.034 * s, 0.016 * s, 0.172 * s)),
        ridge_front_neg=Vector((0.040 * s, -0.025 * s, 0.134 * s)),
        ridge_back_neg=Vector((-0.034 * s, -0.016 * s, 0.172 * s)),
        split_indices=(1, 4),
        reg_pos=REG_FIN_UPPER,
        reg_neg=REG_FIN_UPPER,
    )

    # 5. Subtle faceted alpine adipose finlet behind dorsal fin (6 tris).
    adipose_perim = [
        Vector((-0.165 * s, 0.0, 0.062 * s)),
        Vector((-0.238 * s, 0.0, 0.092 * s)),
        Vector((-0.248 * s, 0.0, 0.036 * s)),
    ]
    _add_bipyramid_fin(
        bm,
        reg_layer,
        adipose_perim,
        apex_pos=Vector((-0.212 * s, 0.011 * s, 0.058 * s)),
        apex_neg=Vector((-0.212 * s, -0.011 * s, 0.058 * s)),
        reg_pos=REG_FIN_UPPER,
        reg_neg=REG_FIN_UPPER,
    )

    # 6. Sleek beveled anal fin balancing the aft underside (6 tris).
    anal_perim = [
        Vector((-0.078 * s, 0.0, -0.064 * s)),
        Vector((-0.208 * s, 0.0, -0.146 * s)),
        Vector((-0.220 * s, 0.0, -0.036 * s)),
    ]
    _add_bipyramid_fin(
        bm,
        reg_layer,
        anal_perim,
        apex_pos=Vector((-0.158 * s, 0.016 * s, -0.082 * s)),
        apex_neg=Vector((-0.158 * s, -0.016 * s, -0.082 * s)),
        reg_pos=REG_FIN_LOWER,
        reg_neg=REG_FIN_LOWER,
    )

    # 7. Crisp 3D forked swallowtail caudal fin (upper + lower beveled blades, 24 tris).
    tail_root_mid = Vector((-0.285 * s, 0.0, 0.0))
    tail_notch = Vector((-0.382 * s, 0.0, 0.0))
    upper_tail_perim = [
        Vector((-0.268 * s, 0.0, 0.022 * s)),
        Vector((-0.392 * s, 0.0, 0.130 * s)),
        Vector((-0.500 * s, 0.0, 0.184 * s)),
        Vector((-0.426 * s, 0.0, 0.072 * s)),
        tail_notch,
        tail_root_mid,
    ]
    _add_bipyramid_fin(
        bm,
        reg_layer,
        upper_tail_perim,
        apex_pos=Vector((-0.378 * s, 0.023 * s, 0.078 * s)),
        apex_neg=Vector((-0.378 * s, -0.023 * s, 0.078 * s)),
        reg_pos=REG_FIN_TAIL,
        reg_neg=REG_FIN_TAIL,
    )
    lower_tail_perim = [
        tail_root_mid,
        tail_notch,
        Vector((-0.422 * s, 0.0, -0.068 * s)),
        Vector((-0.494 * s, 0.0, -0.174 * s)),
        Vector((-0.388 * s, 0.0, -0.122 * s)),
        Vector((-0.268 * s, 0.0, -0.020 * s)),
    ]
    _add_bipyramid_fin(
        bm,
        reg_layer,
        lower_tail_perim,
        apex_pos=Vector((-0.376 * s, 0.023 * s, -0.076 * s)),
        apex_neg=Vector((-0.376 * s, -0.023 * s, -0.076 * s)),
        reg_pos=REG_FIN_TAIL,
        reg_neg=REG_FIN_TAIL,
    )

    # 8. Swept 3D beveled pectoral fins tucked cleanly into both lower flanks (16 tris).
    for side in (1.0, -1.0):
        p_rf = Vector((0.165 * s, side * 0.068 * s, -0.026 * s))
        p_el = Vector((0.062 * s, side * 0.115 * s, -0.070 * s))
        p_tip = Vector((-0.082 * s, side * 0.126 * s, -0.114 * s))
        p_rb = Vector((0.018 * s, side * 0.056 * s, -0.048 * s))
        mid = (p_rf + p_el + p_tip + p_rb) * 0.25
        fin_n = (p_el - p_rf).cross(p_tip - p_rf).normalized()
        half_thick = 0.015 * s
        _add_bipyramid_fin(
            bm,
            reg_layer,
            [p_rf, p_el, p_tip, p_rb],
            apex_pos=mid + fin_n * half_thick,
            apex_neg=mid - fin_n * half_thick,
            reg_pos=REG_FIN_UPPER if fin_n.z >= 0 else REG_FIN_LOWER,
            reg_neg=REG_FIN_LOWER if fin_n.z >= 0 else REG_FIN_UPPER,
        )

    # Center the fish body cleanly on [0, 0, 0] BEFORE adding the golden halo,
    # so the fish spine and the halo both orbit cleanly around the true origin!
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    cz = 0.5 * (min(zs) + max(zs))
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((-cx, -cy, -cz)))

    body_pts = [v.co.copy() for v in bm.verts]
    b_xs = [p.x for p in body_pts]
    b_ys = [p.y for p in body_pts]
    b_zs = [p.z for p in body_pts]
    print(
        f"{name} body-only bounds (Blender X,Y,Z): "
        f"L={max(b_xs)-min(b_xs):.3f} m  W={max(b_ys)-min(b_ys):.3f} m  H={max(b_zs)-min(b_zs):.3f} m"
    )

    # 9. Golden boost fish: sleek thin tilted diamond-pointed octagonal halo ring!
    if golden:
        # Swept diagonal tilt around the waist: clears dorsal crest and pectoral tips
        # with generous air gap, and reads wide open from side, 3/4, and front-3/4 views.
        halo_pts = _add_octagonal_halo(
            bm,
            reg_layer,
            radius=0.164,
            half_r=0.0095,
            half_t=0.0075,
            tilt_euler_deg=(8.0, 26.0, 28.0),
            center_offset=Vector((0.0, 0.0, 0.0)),
        )
        min_gap = min((hp - bp).length for hp in halo_pts for bp in body_pts)
        print(f"{name} halo min vertex clearance to body: {min_gap:.3f} m")
        if min_gap < 0.020:
            raise RuntimeError(f"{name}: halo too close to body ({min_gap:.3f} m)")
        # Re-center combined AABB cleanly around [0, 0, 0].
        xs = [v.co.x for v in bm.verts]
        ys = [v.co.y for v in bm.verts]
        zs = [v.co.z for v in bm.verts]
        bmesh.ops.translate(
            bm,
            verts=bm.verts[:],
            vec=Vector((-0.5 * (min(xs) + max(xs)), -0.5 * (min(ys) + max(ys)), -0.5 * (min(zs) + max(zs)))),
        )

    bm.faces.ensure_lookup_table()
    face_regions = [int(f[reg_layer]) for f in bm.faces]

    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    # Keep crisp flat shading on every origami facet.
    for poly in mesh.polygons:
        poly.use_smooth = False

    return obj, face_regions


def assign_uvs(obj: bpy.types.Object) -> None:
    """Clean position-projected UVs keeping all facets inside [0.05..0.95] seamless grain."""
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data
    uv_scale = 1.6
    for poly in mesh.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            if ay >= ax and ay >= az:
                u, v = 0.5 + co.x * uv_scale, 0.5 + co.z * uv_scale
            elif az >= ax:
                u, v = 0.5 + co.x * uv_scale, 0.5 + co.y * uv_scale
            else:
                u, v = 0.5 + co.y * uv_scale, 0.5 + co.z * uv_scale
            uv_data[li].uv = (u, v)


def paint_vertex_colors(
    obj: bpy.types.Object,
    face_regions: list[int],
    golden: bool,
) -> None:
    """Paint crisp flat-faceted travel-poster linear COLOR_0 values."""
    mesh = obj.data
    for layer in list(mesh.color_attributes):
        mesh.color_attributes.remove(layer)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    pal = GOLD_PALETTE if golden else NORMAL_PALETTE
    xs = [v.co.x for v in mesh.vertices]
    x_span = max(max(xs) - min(xs), 1e-5)

    for poly_idx, poly in enumerate(mesh.polygons):
        reg = face_regions[poly_idx] if poly_idx < len(face_regions) else REG_UPPER_FLANK
        fn = poly.normal
        c = poly.center
        # Subtle deterministic origami facet separation (mirror-symmetric across Y=0!).
        facet_jitter = (
            hash3(round(c.x * 40.0), round(abs(c.y) * 40.0), round(c.z * 40.0), float(reg)) - 0.5
        )
        # Forward-to-aft gradient factor (1 near nose, 0 near tail).
        fwd_t = clamp((c.x / x_span) + 0.5, 0.0, 1.0)

        if reg == REG_DORSAL_CROWN:
            srgb = mix3(pal["upper_flank"], pal["crown"], 0.65 + 0.25 * max(0.0, fn.z))
        elif reg == REG_UPPER_FLANK:
            # Subtle sculpted origami gill/cheek plane differentiation near widest shoulder.
            cheek_band = 1.0 if (0.04 < c.x / x_span < 0.24 and fn.x < -0.02) else 0.0
            base = mix3(pal["mid_flank"], pal["upper_flank"], 0.45 + 0.35 * fwd_t)
            srgb = mix3(base, pal["gill_accent"], 0.42 * cheek_band)
        elif reg == REG_MID_FLANK:
            if golden:
                # Keep mid-flank rich sculpted gold; reserve ivory-gold for the ventral ridge.
                srgb = mix3(pal["mid_flank"], pal["upper_flank"], 0.45 + 0.30 * max(0.0, fn.z + 0.3))
            else:
                srgb = mix3(pal["lower_belly"], pal["mid_flank"], 0.62 + 0.25 * max(0.0, fn.z + 0.3))
        elif reg == REG_LOWER_BELLY:
            if golden:
                srgb = mix3(pal["mid_flank"], pal["lower_belly"], 0.45 + 0.35 * fwd_t)
            else:
                srgb = mix3(pal["keel"], pal["lower_belly"], 0.55 + 0.30 * fwd_t)
        elif reg == REG_VENTRAL_KEEL:
            srgb = mix3(pal["keel"], pal["lower_belly"], 0.38 + 0.28 * max(0.0, fn.x))
        elif reg == REG_FIN_UPPER:
            t = 0.58 + 0.32 * clamp(fn.z + 0.35 * fn.x, -0.5, 0.8)
            srgb = mix3(pal["fin_shade"], pal["fin_bright"], t)
        elif reg == REG_FIN_LOWER:
            t = 0.34 + 0.35 * clamp(fn.z + 0.40 * fn.x, -0.4, 0.7)
            srgb = mix3(pal["fin_shade"], pal["fin_bright"], t)
        elif reg == REG_FIN_TAIL:
            t = 0.52 + 0.36 * clamp(fn.z + 0.30 * abs(fn.y), -0.4, 0.8)
            srgb = mix3(pal["tail_shade"], pal["tail_bright"], t)
        elif reg == REG_HALO_OUTER:
            if fn.z >= 0.0:
                srgb = mix3(pal["halo_outer"], pal["halo_inner"], 0.18 + 0.40 * fn.z)
            else:
                srgb = mix3(pal["halo_shade"], pal["halo_outer"], 1.0 + 0.65 * fn.z)
        elif reg == REG_HALO_INNER:
            if fn.z >= -0.1:
                srgb = mix3(pal["halo_outer"], pal["halo_inner"], 0.45 + 0.40 * max(0.0, fn.z))
            else:
                srgb = mix3(pal["halo_shade"], pal["halo_outer"], 0.65)
        else:
            srgb = pal["upper_flank"]

        # Apply tiny crisp facet lift/drop so origami folds separate cleanly under matte light.
        lift = 1.0 + 0.032 * facet_jitter + 0.025 * clamp(fn.z, -0.5, 0.6)
        srgb = (
            clamp(srgb[0] * lift, 0.22, 1.0),
            clamp(srgb[1] * lift, 0.22, 1.0),
            clamp(srgb[2] * lift, 0.22, 1.0),
        )
        vc_lin = srgb_rgb_to_vc_linear(srgb)
        for li in poly.loop_indices:
            layer.data[li].color = (vc_lin[0], vc_lin[1], vc_lin[2], 1.0)


def make_material(name: str, image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    tex = nodes.new(type="ShaderNodeTexImage")
    mult = nodes.new(type="ShaderNodeMixRGB")
    vc = nodes.new(type="ShaderNodeVertexColor")
    tex.image = bpy.data.images.load(image_path, check_existing=True)
    tex.image.reload()
    mult.blend_type = "MULTIPLY"
    mult.inputs["Fac"].default_value = 1.0
    vc.layer_name = "Col"
    links.new(tex.outputs["Color"], mult.inputs["Color1"])
    links.new(vc.outputs["Color"], mult.inputs["Color2"])
    links.new(mult.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# glTF Export & Programmatic Contract Verification
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, model_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{model_id}.gltf")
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
        export_all_vertex_colors=False,
        export_vertex_color="ACTIVE",
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_vertex_color", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    uri = f"../textures/{TEX_NAME}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = uri
        img["name"] = TEX_NAME
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        mat["name"] = "Fish"
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96

    # Ensure single clean node with no residual transform.
    for node in doc.get("nodes", []):
        node.pop("translation", None)
        node.pop("rotation", None)
        node.pop("scale", None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    print(f"exported {path}")
    return path


def _read_indices(doc: dict, blob: bytes, acc_idx: int) -> list[int]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ctype = acc["componentType"]
    fmt = {5121: "<B", 5123: "<H", 5125: "<I"}[ctype]
    step = struct.calcsize(fmt)
    return [struct.unpack_from(fmt, blob, start + i * step)[0] for i in range(acc["count"])]


def inspect_gltf(path: str, tri_range: tuple[int, int]) -> dict:
    """Verify glTF contract in exported Y-up space: bounds, tris, winding, normals, COLOR_0."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    assert len(doc["meshes"]) == 1, f"{path}: expected 1 mesh"
    assert len(doc["materials"]) == 1, f"{path}: expected 1 material"
    mat = doc["materials"][0]
    assert mat.get("alphaMode", "OPAQUE") == "OPAQUE", f"{path}: material must be OPAQUE"
    assert mat.get("doubleSided") is False, f"{path}: material must be single-sided"
    assert mat["pbrMetallicRoughness"]["baseColorFactor"] == [1.0, 1.0, 1.0, 1.0]

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]

    p_acc = accessors[attrs["POSITION"]]
    p_bv = views[p_acc["bufferView"]]
    p_start = p_bv.get("byteOffset", 0) + p_acc.get("byteOffset", 0)
    p_stride = p_bv.get("byteStride", 12)
    positions: list[Vector] = []
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    for i in range(p_acc["count"]):
        x, y, z = struct.unpack_from("<3f", blob, p_start + i * p_stride)
        positions.append(Vector((x, y, z)))
        mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
        maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
        max_r = max(max_r, math.hypot(x, z))

    n_acc = accessors[attrs["NORMAL"]]
    n_bv = views[n_acc["bufferView"]]
    n_start = n_bv.get("byteOffset", 0) + n_acc.get("byteOffset", 0)
    n_stride = n_bv.get("byteStride", 12)
    normals: list[Vector] = []
    for i in range(n_acc["count"]):
        nx, ny, nz = struct.unpack_from("<3f", blob, n_start + i * n_stride)
        normals.append(Vector((nx, ny, nz)))

    indices = _read_indices(doc, blob, prim["indices"])
    tris = len(indices) // 3
    if not (tri_range[0] <= tris <= tri_range[1]):
        raise RuntimeError(f"{path}: tris={tris} outside target {tri_range}")

    # Verify CCW outward winding, positive enclosed signed volume, and exact flat normal match!
    signed_vol = 0.0
    bad_normals = 0
    for t in range(tris):
        i0, i1, i2 = indices[t * 3], indices[t * 3 + 1], indices[t * 3 + 2]
        v0, v1, v2 = positions[i0], positions[i1], positions[i2]
        signed_vol += v0.dot(v1.cross(v2)) / 6.0
        gn = (v1 - v0).cross(v2 - v0)
        if gn.length < 1e-8:
            raise RuntimeError(f"{path}: degenerate triangle {t}")
        gn.normalize()
        for idx in (i0, i1, i2):
            if gn.dot(normals[idx]) < 0.995:
                bad_normals += 1
    if signed_vol <= 0.0:
        raise RuntimeError(f"{path}: non-positive signed volume {signed_vol:.6f}")
    if bad_normals > 0:
        raise RuntimeError(f"{path}: {bad_normals} vertex normals disagree with outward CCW faces")

    # Directional sanity checks in exported glTF Y-up space:
    # Nose at +X, dorsal up at +Y, flanks at ±Z.
    nose_ok = sum(
        1 for p, n in zip(positions, normals) if p.x > maxs[0] - 0.02 and n.x > 0.15
    )
    nose_tot = sum(1 for p in positions if p.x > maxs[0] - 0.02)
    if nose_tot == 0 or nose_ok != nose_tot:
        raise RuntimeError(f"{path}: nose normals failed ({nose_ok}/{nose_tot})")

    # Verify COLOR_0 is populated (non-white, non-black) and COLOR_1 is absent.
    has_c0 = "COLOR_0" in attrs
    has_c1 = "COLOR_1" in attrs
    c0_min = 1.0
    c0_max = 0.0
    if has_c0:
        cacc = accessors[attrs["COLOR_0"]]
        cbv = views[cacc["bufferView"]]
        cstart = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
        ctype = cacc["componentType"]
        ncomp = 4 if cacc["type"] == "VEC4" else 3
        if ctype == 5123:
            cstride = cbv.get("byteStride") or (ncomp * 2)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{ncomp}H", blob, cstart + i * cstride)
                c0_min = min(c0_min, min(vals[:3]) / 65535.0)
                c0_max = max(c0_max, max(vals[:3]) / 65535.0)
        elif ctype == 5121:
            cstride = cbv.get("byteStride") or ncomp
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{ncomp}B", blob, cstart + i * cstride)
                c0_min = min(c0_min, min(vals[:3]) / 255.0)
                c0_max = max(c0_max, max(vals[:3]) / 255.0)
        elif ctype == 5126:
            cstride = cbv.get("byteStride") or (ncomp * 4)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{ncomp}f", blob, cstart + i * cstride)
                c0_min = min(c0_min, min(vals[:3]))
                c0_max = max(c0_max, max(vals[:3]))
    if not has_c0 or has_c1 or c0_min < 0.04 or c0_min > 0.85 or c0_max < 0.65:
        raise RuntimeError(
            f"{path}: bad COLOR_0 has_c0={has_c0} has_c1={has_c1} "
            f"c0_min={c0_min:.3f} c0_max={c0_max:.3f}"
        )

    center = [0.5 * (mins[i] + maxs[i]) for i in range(3)]
    for axis, cval in enumerate(center):
        if abs(cval) > 0.002:
            raise RuntimeError(f"{path}: not centered on axis {axis}: center={cval:.4f}")

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = {
        "triangles": tris,
        "height_m": round(size[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_size_m": size,
        "signed_volume_cm3": round(signed_vol * 1e6, 2),
        "c0_min_lin": round(c0_min, 3),
        "c0_max_lin": round(c0_max, 3),
        "nose_normals_ok": f"{nose_ok}/{nose_tot}",
        "bad_normals": bad_normals,
    }
    print(f"verified {os.path.basename(path)}: {json.dumps(stats)}")
    return stats


# ---------------------------------------------------------------------------
# Studio Multi-Angle Preview Sheet (`pp_fish_lineup.png`)
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgb: tuple[float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        lin = tuple(srgb_to_linear(c) for c in rgb)
        bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.96
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def _make_unlit_mat(name: str, rgb: tuple[float, float, float]) -> bpy.types.Material:
    """Clean shadeless studio backdrop / hairline material (zero cluttered cast shadows)."""
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    em = nodes.new("ShaderNodeEmission")
    lin = tuple(srgb_to_linear(c) for c in rgb)
    em.inputs["Color"].default_value = (*lin, 1.0)
    em.inputs["Strength"].default_value = 1.0
    links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def _build_scale_bar(
    length_m: float,
    location: tuple[float, float, float],
    vertical: bool = False,
) -> list[bpy.types.Object]:
    """Segmented 0.5 m reference bar in 0.1 m alternating `snow` / `ink` blocks."""
    mat_light = _make_unlit_mat("ScaleLight", (0.957, 0.973, 1.000))  # snow #F4F8FF
    mat_dark = _make_unlit_mat("ScaleDark", (0.043, 0.071, 0.125))    # ink #0B1220
    objs: list[bpy.types.Object] = []
    segs = 5
    seg_len = length_m / segs
    thick = 0.013
    for i in range(segs):
        offset = -0.5 * length_m + (i + 0.5) * seg_len
        if vertical:
            sx, sy, sz = thick, thick, seg_len
            loc = (location[0], location[1], location[2] + offset)
        else:
            sx, sy, sz = seg_len, thick, thick
            loc = (location[0] + offset, location[1], location[2])
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        ob = bpy.context.active_object
        ob.scale = (sx, sy, sz)
        bpy.ops.object.transform_apply(scale=True)
        ob.data.materials.append(mat_light if i % 2 == 0 else mat_dark)
        ob.visible_shadow = False
        objs.append(ob)
    return objs


def render_lineup_preview(
    fish_norm: bpy.types.Object,
    fish_gold: bpy.types.Object,
    out_path: str,
) -> None:
    """Render 3-row multi-angle comparison sheet next to a 0.5 m scale bar.

    Rows (top to bottom):
      1. Side Profile (exact rider's-eye flank view) + horizontal & vertical 0.5 m scale bars
      2. Hero 3/4 View (showing sculpted thickness, beveled fins, and tilted waist halo)
      3. Front-3/4 View (looking down the prow & tucked pectoral fins, zero googly eyes)
    Left column: `pp_fish` (0.46 m). Right column: `pp_fish_gold` (0.62 m + halo).
    """
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    fish_norm.hide_render = True
    fish_gold.hide_render = True

    preview_objs: list[bpy.types.Object] = []

    def spawn_copy(
        src: bpy.types.Object,
        loc: tuple[float, float, float],
        rot_deg: tuple[float, float, float],
    ) -> bpy.types.Object:
        dup = src.copy()
        dup.data = src.data.copy()
        dup.hide_render = False
        bpy.context.collection.objects.link(dup)
        dup.location = loc
        dup.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        preview_objs.append(dup)
        return dup

    # Layout coordinates (camera sits on -Y looking straight toward +Y, ortho).
    # Row 1 (top, z = +0.46): Side profile (+X nose right, +Z dorsal up) + 0.5 m scale bars
    # Row 2 (mid, z =  0.00): Hero 3/4 view (yaw +32 deg -> opens halo wide & shows crown/flank!)
    # Row 3 (bot, z = -0.45): Front-3/4 view (yaw -128 deg -> prow toward camera-left & pectorals)
    col_norm_x = -0.30
    col_gold_x = 0.42

    # Row 1: Side Profile (exact flank view seen by rider)
    spawn_copy(fish_norm, (col_norm_x, 0.0, 0.46), (0.0, 0.0, 0.0))
    spawn_copy(fish_gold, (col_gold_x, 0.0, 0.46), (0.0, 0.0, 0.0))

    # 0.50 m scale bars: vertical on left of Row 1, horizontal underneath Row 1 normal fish!
    preview_objs.extend(_build_scale_bar(0.50, (-0.72, 0.0, 0.46), vertical=True))
    preview_objs.extend(_build_scale_bar(0.50, (col_norm_x, 0.0, 0.30), vertical=False))

    # Row 2: Hero 3/4 view (angled toward camera-right & slightly pitched down to show crown/bevels)
    spawn_copy(fish_norm, (col_norm_x, 0.0, 0.00), (18.0, -5.0, 32.0))
    spawn_copy(fish_gold, (col_gold_x, 0.0, 0.00), (18.0, -5.0, 32.0))

    # Row 3: Front-3/4 view (nose pointing toward front-left camera, showing faceted prow & pectorals)
    spawn_copy(fish_norm, (col_norm_x, 0.0, -0.45), (15.0, -8.0, -126.0))
    spawn_copy(fish_gold, (col_gold_x, 0.0, -0.45), (15.0, -8.0, -126.0))

    bpy.context.view_layer.update()

    # Clean matte charcoal backdrop matching Penguin Pass road asphalt (#383E47),
    # set non-bounce/unlit so fish cast zero cluttered shadows onto lower rows while
    # still receiving full directional Cycles lighting and crisp self-shadowing!
    bpy.ops.mesh.primitive_plane_add(size=8.0, location=(0.0, 1.80, 0.0))
    backdrop = bpy.context.active_object
    backdrop.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    backdrop.data.materials.append(_make_unlit_mat("RoadBackdrop", (0.220, 0.243, 0.278)))
    backdrop.visible_diffuse = False
    backdrop.visible_shadow = False
    preview_objs.append(backdrop)

    # Subtle dividing hairlines between the 3 rows for clean contact-sheet reading.
    line_mat = _make_unlit_mat("RuleLine", (0.310, 0.345, 0.395))
    for z_rule in (0.20, -0.23):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.02, 1.50, z_rule))
        rule = bpy.context.active_object
        rule.scale = (1.76, 0.004, 0.004)
        bpy.ops.object.transform_apply(scale=True)
        rule.data.materials.append(line_mat)
        rule.visible_diffuse = False
        rule.visible_shadow = False
        preview_objs.append(rule)

    # Neutral matte alpine daylight rig (key sun from upper front-left + soft sky fill).
    scene = bpy.context.scene
    scene.render.resolution_x = 1680
    scene.render.resolution_y = 1320
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("FishPreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.38, 0.45, 0.54, 1.0)
        bg.inputs[1].default_value = 0.65

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.6
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48.0), math.radians(10.0), math.radians(-28.0))

    bpy.ops.object.light_add(type="AREA", location=(-0.5, -2.4, 0.8))
    fill = bpy.context.active_object
    fill.data.energy = 11.0
    fill.data.size = 2.6
    fill.data.color = (0.90, 0.95, 1.0)
    fill.rotation_euler = (math.radians(74.0), 0.0, math.radians(-12.0))

    bpy.ops.object.light_add(type="AREA", location=(1.1, -1.8, -0.5))
    rim = bpy.context.active_object
    rim.data.energy = 5.5
    rim.data.size = 1.8
    rim.data.color = (1.0, 0.94, 0.84)
    rim.rotation_euler = (math.radians(105.0), 0.0, math.radians(26.0))

    # Orthographic camera straight along +Y so scale bars & profiles are undistorted.
    bpy.ops.object.camera_add(location=(0.04, -2.5, 0.02))
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.ortho_scale = 1.86
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    cam.data.clip_start = 0.05
    cam.data.clip_end = 20.0
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 32
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {eng}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for ob in [cam, sun, fill, rim] + preview_objs:
        bpy.data.objects.remove(ob, do_unlink=True)


def main() -> int:
    clear_scene()
    tex_path = paint_fish_matte_texture(TEX_DIR)

    # 1. Normal collectible fish: exact ~0.46 m nose-to-tail length.
    fish_norm, regs_norm = build_origami_fish("pp_fish", target_length_m=0.460, golden=False)
    assign_uvs(fish_norm)
    paint_vertex_colors(fish_norm, regs_norm, golden=False)
    fish_norm.data.materials.clear()
    fish_norm.data.materials.append(make_material("Fish", tex_path))
    norm_path = export_gltf(fish_norm, "pp_fish")
    norm_stats = inspect_gltf(norm_path, tri_range=(140, 260))

    # 2. Golden boost powerup fish: exact ~0.62 m nose-to-tail length + tilted octagonal halo.
    fish_gold, regs_gold = build_origami_fish("pp_fish_gold", target_length_m=0.620, golden=True)
    assign_uvs(fish_gold)
    paint_vertex_colors(fish_gold, regs_gold, golden=True)
    fish_gold.data.materials.clear()
    fish_gold.data.materials.append(make_material("Fish", tex_path))
    gold_path = export_gltf(fish_gold, "pp_fish_gold")
    gold_stats = inspect_gltf(gold_path, tri_range=(220, 380))

    # Render multi-angle visual verification preview sheet.
    render_lineup_preview(
        fish_norm,
        fish_gold,
        os.path.join(PREVIEW_DIR, "pp_fish_lineup.png"),
    )

    print("PP_FISH_STATS=" + json.dumps({"pp_fish": norm_stats, "pp_fish_gold": gold_stats}))
    print("PP_FISH_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
