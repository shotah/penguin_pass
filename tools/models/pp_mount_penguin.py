# SPDX-License-Identifier: CC0-1.0
"""Mount Penguin (Penguin Rushmore) — monumental faceted alpine peak.

Sculpts a single unified, outward-wound, flat-shaded granite massif (~240 m wide
x ~180 m deep x ~165 m tall) with sweeping snow-blanketed alpine shoulders,
jagged flanking rock buttresses, and a noble carved granite penguin head and
beak rising organically from the central summit buttress.

Coordinate & orientation contract:
- Built at hero scale: ~240 m wide (Blender X) x ~180 m deep (Blender Y) x ~165 m tall (Blender Z).
- Base skirt grounded flat at Blender Z = 0.0 m (glTF Y = 0.0 m), origin_at_base = true, lift_m = 0.0.
- Sculpted penguin bust faces Blender +Y, which exports to glTF -Z (matching pp_hut).
- One mesh, one matte material (`Rock`), self-contained 512x512 seamless granite
  grain texture (`../textures/mount_penguin_rock.png`), and linear `COLOR_0`
  vertex colours (no `COLOR_1`, `baseColorFactor` = [1, 1, 1, 1]).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_mount_penguin.py"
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

TEX_NAME = "mount_penguin_rock.png"
MODEL_ID = "pp_mount_penguin"
TEX_SIZE = 512

# Region face tags (stored in a BMesh int face layer during construction).
REG_MOUNTAIN = 0
REG_CHEST = 1
REG_HEAD = 2
REG_BROW = 3
REG_EYE = 4
REG_BEAK_TOP = 5
REG_BEAK_SIDE = 6
REG_BEAK_UNDER = 7
REG_THROAT = 8
REG_BUTTRESS = 9

# Palette targets (sRGB hex from docs/art-direction.md & Mount Penguin brief).
# Compensated for texture mean sRGB ~0.935 when written to linear COLOR_0.
TEX_MEAN_SRGB = 0.935

COL_SNOW_SRGB = (0.925, 0.945, 0.965)        # #ECF1F6 summit snow
COL_SNOW_SHADE_SRGB = (0.835, 0.875, 0.925)  # cool alpine snow shadow
COL_GRANITE_LIGHT_SRGB = (0.615, 0.656, 0.702)
COL_GRANITE_SRGB = (0.490, 0.533, 0.580)     # #7D8894 mountain rock
COL_GRANITE_MID_SRGB = (0.420, 0.464, 0.514)
COL_BEAK_TOP_SRGB = (0.595, 0.638, 0.688)    # crisp sunlit / frosted beak ridge
COL_BEAK_SIDE_SRGB = (0.365, 0.404, 0.451)   # #5D6773 sculpted beak granite
COL_CREVICE_SRGB = (0.298, 0.337, 0.388)     # #4C5663 shadowed crevices / under-beak
COL_EYE_SRGB = (0.232, 0.272, 0.328)         # recessed eye socket slate (lum ~0.27 >= 0.18)


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(seed: float) -> float:
    return _fract(math.sin(seed * 127.1 + 311.7) * 43758.5453123)


def hash2(x: float, y: float, salt: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + salt * 74.7) * 43758.5453123)


def hash3(x: float, y: float, z: float, salt: float = 0.0) -> float:
    return _fract(
        math.sin(x * 127.1 + y * 311.7 + z * 74.7 + salt * 19.19) * 43758.5453123
    )


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-8:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def mix3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    )


def srgb_to_linear(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def srgb_rgb_to_vc_linear(
    rgb: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Convert desired final sRGB albedo into linear COLOR_0 compensating for texture brightness."""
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


def fbm_periodic(
    u: float, v: float, base_period: int, octaves: int, salt: float
) -> float:
    total = 0.0
    amp = 0.5
    norm = 0.0
    period = base_period
    for i in range(octaves):
        total += amp * value_noise_periodic(u, v, period, salt + i * 19.3)
        norm += amp
        amp *= 0.5
        period *= 2
    return total / norm


def fbm3_simple(x: float, y: float, z: float, salt: float = 0.0) -> float:
    """Smooth deterministic 3D value noise for rock variation & snowline organic breakup."""
    def sample(px: float, py: float, pz: float, s: float) -> float:
        ix, iy, iz = math.floor(px), math.floor(py), math.floor(pz)
        tx, ty, tz = px - ix, py - iy, pz - iz
        sx = tx * tx * (3.0 - 2.0 * tx)
        sy = ty * ty * (3.0 - 2.0 * ty)
        sz = tz * tz * (3.0 - 2.0 * tz)
        c000 = hash3(ix, iy, iz, s)
        c100 = hash3(ix + 1, iy, iz, s)
        c010 = hash3(ix, iy + 1, iz, s)
        c110 = hash3(ix + 1, iy + 1, iz, s)
        c001 = hash3(ix, iy, iz + 1, s)
        c101 = hash3(ix + 1, iy, iz + 1, s)
        c011 = hash3(ix, iy + 1, iz + 1, s)
        c111 = hash3(ix + 1, iy + 1, iz + 1, s)
        x00 = lerp(c000, c100, sx)
        x10 = lerp(c010, c110, sx)
        x01 = lerp(c001, c101, sx)
        x11 = lerp(c011, c111, sx)
        return lerp(lerp(x00, x10, sy), lerp(x01, x11, sy), sz)

    return (
        0.58 * sample(x, y, z, salt)
        + 0.28 * sample(x * 2.07 + 3.1, y * 2.07 - 1.7, z * 2.07 + 5.3, salt + 11.7)
        + 0.14 * sample(x * 4.13 - 2.3, y * 4.13 + 4.9, z * 4.13 - 3.1, salt + 29.3)
    )


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


# ---------------------------------------------------------------------------
# Self-contained 512x512 seamless matte alpine granite grain texture
# ---------------------------------------------------------------------------


def paint_rock_texture(out_dir: str) -> str:
    """Paint clean, worm-free, high-value neutral matte alpine rock grain (512x512).

    Centred near sRGB ~0.935 (gentle broad tonal variation + soft mineral grain,
    range ~0.88..0.98, ZERO contour-ring camo lines) so linear COLOR_0 cleanly
    separates pure alpine snow (#ECF1F6), cool granite (#7D8894), darker beak
    granite (#5D6773), and shadowed crevices (#4C5663).
    """
    os.makedirs(out_dir, exist_ok=True)
    size = TEX_SIZE
    img = bpy.data.images.new(TEX_NAME, size, size, alpha=False)
    buf = [0.0] * (size * size * 4)

    for y in range(size):
        v = y / size
        row = y * size
        for x in range(size):
            u = x / size
            broad = fbm_periodic(u, v, 4, 3, 3.1)
            med = fbm_periodic(u, v, 12, 3, 17.4)
            fine = value_noise_periodic(u, v, 48, 31.9)

            val = (
                0.892
                + 0.052 * broad
                + 0.028 * med
                + 0.018 * (fine - 0.5)
            )
            if fine > 0.90:
                val += 0.014
            elif fine < 0.09:
                val -= 0.016

            r = clamp(val * 0.996, 0.86, 0.982)
            g = clamp(val * 1.000, 0.86, 0.985)
            b = clamp(val * 1.005, 0.86, 0.990)

            i = (row + x) * 4
            buf[i] = r
            buf[i + 1] = g
            buf[i + 2] = b
            buf[i + 3] = 1.0

    img.pixels.foreach_set(buf)
    img.file_format = "PNG"
    path = os.path.join(out_dir, TEX_NAME)
    img.filepath_raw = path
    img.save()
    img.reload()
    print(f"wrote {path}")
    return path


# ---------------------------------------------------------------------------
# Cleaved rock buttress helper (same fracture-plane grammar as pp_rocks.py)
# ---------------------------------------------------------------------------


def _bisect_solid(bm: bmesh.types.BMesh, plane_co: Vector, plane_no: Vector) -> None:
    """Slice a solid manifold bmesh by a half-space and cleanly cap the cut."""
    n = plane_no.normalized()
    res = bmesh.ops.bisect_plane(
        bm,
        geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
        dist=1e-3,
        plane_co=plane_co,
        plane_no=n,
        use_snap_center=False,
        clear_outer=True,
        clear_inner=False,
    )
    cut_edges = [g for g in res["geom_cut"] if isinstance(g, bmesh.types.BMEdge)]
    if len(cut_edges) >= 3:
        try:
            bmesh.ops.contextual_create(bm, geom=cut_edges)
        except Exception:
            pass


def build_buttress_crag(
    seed: int,
    radii: tuple[float, float, float],
    offset: tuple[float, float, float],
    rot_deg: tuple[float, float, float],
    side_cuts: int = 9,
    top_cuts: int = 5,
    taper_tilt: tuple[float, float] = (0.18, 0.42),
) -> bmesh.types.BMesh:
    """Carve one steep, well-faceted alpine granite ridge buttress via fracture planes."""
    rx, ry, rz = radii
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=max(rx, ry, rz) * 4.0)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, rz * 0.48)))
    _bisect_solid(bm, Vector((0.0, 0.0, -4.0)), Vector((0.0, 0.0, -1.0)))

    for i in range(side_cuts):
        base_ang = (i / side_cuts) * math.tau
        ang = base_ang + (hash1(seed * 17.3 + i * 5.1) - 0.5) * (math.tau / side_cuts) * 0.48
        tilt = lerp(taper_tilt[0], taper_tilt[1], hash1(seed * 23.1 + i * 7.7))
        n = Vector((
            math.cos(ang) * math.cos(tilt),
            math.sin(ang) * math.cos(tilt),
            math.sin(tilt),
        )).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = r_dir * (0.78 + 0.22 * hash1(seed * 31.7 + i * 11.3))
        _bisect_solid(bm, n * d + Vector((0.0, 0.0, rz * 0.18)), n)

    for i in range(top_cuts):
        ang = hash1(seed * 53.9 + i * 13.7) * math.tau
        elev = 0.52 + 0.52 * hash1(seed * 59.1 + i * 17.3)
        n = Vector((
            math.cos(ang) * math.cos(elev),
            math.sin(ang) * math.cos(elev),
            math.sin(elev),
        )).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        d = (r_dir * math.cos(elev) + rz * math.sin(elev)) * (
            0.78 + 0.18 * hash1(seed * 67.3 + i * 19.1)
        )
        _bisect_solid(bm, n * d, n)

    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.45)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])

    rot_m = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix().to_4x4()
    xform = Matrix.Translation(Vector(offset)) @ rot_m
    bmesh.ops.transform(bm, matrix=xform, verts=bm.verts[:])

    # Slice cleanly at Z = 0.0 so buttresses sit flush with the base skirt.
    _bisect_solid(bm, Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, -1.0)))
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


# ---------------------------------------------------------------------------
# Unified Mount Penguin Massif + Sculpted Granite Penguin Bust
# ---------------------------------------------------------------------------

N_ANG = 40


def _add_tri_outward(
    bm: bmesh.types.BMesh,
    v0: bmesh.types.BMVert,
    v1: bmesh.types.BMVert,
    v2: bmesh.types.BMVert,
    out_hint: Vector,
    reg_layer,
    region: int,
) -> bmesh.types.BMFace | None:
    if v0 == v1 or v1 == v2 or v2 == v0:
        return None
    n = (v1.co - v0.co).cross(v2.co - v0.co)
    if n.length_squared < 1e-8:
        return None
    verts = (v0, v1, v2) if n.dot(out_hint) >= 0.0 else (v0, v2, v1)
    try:
        f = bm.faces.new(verts)
        f.smooth = False
        f[reg_layer] = region
        return f
    except ValueError:
        return None


def _add_quad_triangulated(
    bm: bmesh.types.BMesh,
    v00: bmesh.types.BMVert,
    v10: bmesh.types.BMVert,
    v11: bmesh.types.BMVert,
    v01: bmesh.types.BMVert,
    out_hint: Vector,
    reg_layer,
    region: int,
    diag_flip: bool = False,
) -> None:
    if not diag_flip:
        _add_tri_outward(bm, v00, v10, v11, out_hint, reg_layer, region)
        _add_tri_outward(bm, v00, v11, v01, out_hint, reg_layer, region)
    else:
        _add_tri_outward(bm, v00, v10, v01, out_hint, reg_layer, region)
        _add_tri_outward(bm, v10, v11, v01, out_hint, reg_layer, region)


def _eval_ring_point(
    ring_idx: int,
    z_base: float,
    j: int,
) -> Vector:
    """Evaluate one vertex of the unified mountain massif + carved penguin bust."""
    sym_j = min(j, N_ANG - j)
    phi_base = math.tau * j / N_ANG
    stagger_mask = (1.0 - smoothstep(88.0, 120.0, z_base)) * smoothstep(2.0, 5.0, float(sym_j))
    if ring_idx > 0 and (ring_idx % 2 == 1):
        phi = phi_base + 0.40 * (math.tau / N_ANG) * stagger_mask
    else:
        phi = phi_base

    sx = math.sin(phi)
    cy = math.cos(phi)
    side = 1.0 if sx >= 0.0 else -1.0
    abs_phi = abs(math.atan2(sx, cy))

    # ------------------------------------------------------------------
    # 1. Broad Sweeping Faceted Alpine Mountain Massif (Z = 0..148 m)
    # ------------------------------------------------------------------
    # Calibrated cleanly to ~240 m wide (X: -120..+120) x ~180 m deep (Y: -94..+86) x 165 m tall.
    front_weight = max(0.0, cy) ** 1.6
    back_weight = max(0.0, -cy) ** 1.15
    shoulder_weight = math.sin(abs_phi) ** 1.2

    apron_flare = 1.0 + 0.08 * (1.0 - smoothstep(0.0, 16.0, z_base))

    # Sweeping alpine shoulders swell proudly between Z = 55..100 m before plunging
    # in dramatic faceted cliffs to the ~240 m base!
    left_side = smoothstep(0.15, -0.35, sx)
    right_side = smoothstep(-0.15, 0.35, sx)

    mtn_t_x = smoothstep(0.0, 132.0, z_base)
    rx_mtn = (
        98.0 * ((1.0 - mtn_t_x) ** 0.82)
        + left_side * (shoulder_weight ** 1.3) * math.exp(-((z_base - 76.0) / 38.0) ** 2) * 32.0
        + right_side * (shoulder_weight ** 1.35) * math.exp(-((z_base - 66.0) / 36.0) ** 2) * 26.0
    ) * apron_flare

    # Front chest cliff rises steeply & heroically to the throat overhang (Z ~ 108 m).
    ry_front_mtn = (
        70.0 * ((1.0 - smoothstep(0.0, 114.0, z_base)) ** 0.78)
        + front_weight * math.exp(-((z_base - 54.0) / 38.0) ** 2) * 10.0
    ) * apron_flare

    # Sweeping snowy alpine back ridge flows directly down from the penguin's nape!
    ry_back_mtn = (
        78.0 * ((1.0 - smoothstep(0.0, 152.0, z_base)) ** 0.76)
        + back_weight * math.exp(-((z_base - 88.0) / 46.0) ** 2) * 34.0
    ) * apron_flare

    ry_mtn = ry_front_mtn if cy >= 0.0 else ry_back_mtn

    if rx_mtn > 1.0 and ry_mtn > 1.0:
        r_mtn_dir = 1.0 / math.hypot(sx / rx_mtn, cy / ry_mtn)
    else:
        r_mtn_dir = 0.0

    # Bold ridged alpine arêtes & carved couloirs radiating down the flanks!
    ridge1 = 1.0 - abs(math.sin(phi * 4.0 + 0.50))
    ridge2 = 1.0 - abs(math.sin(phi * 7.0 - 0.85))
    ridge3 = 1.0 - abs(math.sin(phi * 11.0 + 1.45))
    arete_profile = (ridge1 * 0.50 + ridge2 * 0.30 + ridge3 * 0.20) - 0.52
    arete_mask = (1.0 - 0.45 * front_weight) * (1.0 - smoothstep(94.0, 136.0, z_base))
    r_mtn = r_mtn_dir * (1.0 + 0.25 * arete_profile * arete_mask)

    # ------------------------------------------------------------------
    # 2. Monumental Integrated Penguin Bust (Broad Neck -> Head -> Dome)
    # ------------------------------------------------------------------
    if z_base < 106.0:
        head_y_offset = lerp(5.0, 4.5, smoothstep(50.0, 106.0, z_base))
    elif z_base < 144.0:
        head_y_offset = lerp(4.5, 6.2, smoothstep(106.0, 144.0, z_base))
    else:
        head_y_offset = lerp(6.2, -1.8, smoothstep(144.0, 165.0, z_base))

    if z_base <= 102.0:
        t = smoothstep(20.0, 102.0, z_base)
        bx = lerp(56.0, 38.0, t)
        by_f = lerp(54.0, 31.5, t)
        by_b = lerp(64.0, 44.5, t)
    elif z_base <= 122.0:
        t = smoothstep(102.0, 122.0, z_base)
        bx = lerp(38.0, 32.0, t)
        by_f = lerp(31.5, 27.5, t)
        by_b = lerp(44.5, 36.0, t)
    elif z_base <= 143.0:
        t = smoothstep(122.0, 143.0, z_base)
        bx = lerp(32.0, 27.0, t) + 1.4 * math.sin(t * math.pi)
        by_f = lerp(27.5, 29.0, t)
        by_b = lerp(36.0, 28.0, t)
    else:
        t = clamp((z_base - 143.0) / (165.0 - 143.0), 0.0, 1.0)
        dome = math.sqrt(max(0.0, 1.0 - (t ** 2.20)))
        bx = 27.0 * dome
        by_f = 29.0 * dome
        by_b = 28.0 * dome

    by = by_f if cy >= 0.0 else by_b
    x_bust = sx * bx
    y_bust = cy * by + head_y_offset * smoothstep(55.0, 114.0, z_base)
    r_bust = math.hypot(x_bust, y_bust)

    blend_k = lerp(18.0, 6.0, smoothstep(70.0, 134.0, z_base))
    if r_mtn > 0.01 and r_bust > 0.01:
        r_max = max(r_mtn, r_bust)
        r_min = min(r_mtn, r_bust)
        r_comb = r_max + blend_k * math.log1p(math.exp((r_min - r_max) / max(blend_k, 1.0))) * 0.45
    else:
        r_comb = max(r_mtn, r_bust)

    head_lock = smoothstep(112.0, 132.0, z_base) * (
        1.0 - 0.42 * back_weight * (1.0 - smoothstep(134.0, 150.0, z_base))
    )
    x = lerp(sx * r_comb, x_bust, head_lock)
    y = lerp(cy * r_comb, y_bust, head_lock)
    z = z_base

    # ------------------------------------------------------------------
    # 3. Sculpted Facial Relief: Throat Recess, Faceted Cheekbones,
    #    Sleek Recessed Eye Hollows, and Noble Overhanging Brow Arch!
    # ------------------------------------------------------------------
    if 96.0 <= z_base <= 119.0 and sym_j <= 4:
        throat_v = math.exp(-((z_base - 110.0) / 7.2) ** 2)
        throat_h = clamp(1.0 - (sym_j / 4.2) ** 2, 0.0, 1.0)
        y -= 7.5 * throat_v * throat_h

    if 8.0 <= z_base <= 102.0 and sym_j <= 6:
        chest_v = math.sin(smoothstep(8.0, 102.0, z_base) * math.pi)
        chest_h = math.cos((sym_j / 6.5) * (math.pi * 0.5)) ** 1.3
        rib = 1.0 + 0.22 * math.cos(sym_j * 1.8)
        y += 8.5 * chest_v * chest_h * rib

    if 122.0 <= z_base <= 135.5 and 3 <= sym_j <= 8:
        ck_v = math.exp(-((z_base - 129.0) / 4.8) ** 2)
        ck_h = math.exp(-((sym_j - 5.2) / 2.0) ** 2)
        x += side * 3.4 * ck_v * ck_h
        y += 3.0 * ck_v * ck_h

    if 134.5 <= z_base <= 143.5 and 3 <= sym_j <= 7:
        eye_v = math.exp(-((z_base - 138.8) / 2.8) ** 2)
        eye_h = math.exp(-((sym_j - 4.8) / 1.25) ** 2)
        recess = 6.8 * eye_v * eye_h
        x -= side * recess * 0.74
        y -= recess * 0.67
        if sym_j == 4:
            z -= 1.0 * eye_v
        elif sym_j == 6:
            z += 0.9 * eye_v

    if 141.5 <= z_base <= 151.0 and sym_j <= 8:
        brow_v = math.exp(-((z_base - 145.2) / 3.2) ** 2)
        brow_h = 0.42 * math.exp(-(sym_j / 2.8) ** 2) + 0.92 * math.exp(-((sym_j - 4.6) / 2.1) ** 2)
        x += side * 2.8 * brow_v * brow_h * smoothstep(0.0, 2.2, float(sym_j))
        y += 4.2 * brow_v * brow_h
        if sym_j in (4, 5):
            z += 0.8 * brow_v

    # ------------------------------------------------------------------
    # 4. Crisp Angular Granite Cleavage Displacement
    # ------------------------------------------------------------------
    if ring_idx > 0 and z_base < 163.5:
        n1 = fbm3_simple(x * 0.030, y * 0.030, z * 0.034, 9.1) - 0.5
        n2 = fbm3_simple(x * 0.058 + 4.7, y * 0.058 - 2.9, z * 0.058, 23.4) - 0.5
        v_hash = hash2(ring_idx * 13.7, j * 7.3, 41.2) - 0.5

        in_face_detail = (114.0 <= z_base <= 149.0) and (sym_j <= 7)
        if in_face_detail:
            nsym = fbm3_simple(abs(x) * 0.044, y * 0.044, z * 0.044, 31.1) - 0.5
            rad_j = nsym * 1.5
            z_j = nsym * 0.65
        elif z_base >= 149.0:
            rad_j = n1 * 2.4 + n2 * 1.0
            z_j = n2 * 1.2
        else:
            amp_mtn = lerp(11.0, 5.2, smoothstep(8.0, 118.0, z_base))
            rad_j = (n1 * 0.65 + n2 * 0.35) * amp_mtn + v_hash * lerp(4.0, 1.8, smoothstep(8.0, 118.0, z_base))
            z_j = (n2 * 4.8 + v_hash * 3.8) * (1.0 - smoothstep(88.0, 118.0, z_base))

        rad = math.hypot(x, y)
        if rad > 1e-3:
            x += (x / rad) * rad_j
            y += (y / rad) * rad_j
        z = max(0.0, z + z_j)

    if ring_idx == 0:
        z = 0.0

    return Vector((x, y, z))


def _graft_sculpted_beak(
    bm: bmesh.types.BMesh,
    rings: list[list[bmesh.types.BMVert]],
    beak_bot_ring: int,
    beak_top_ring: int,
    reg_layer,
) -> None:
    """Build a proud, stout, unmistakable sculpted granite penguin beak integrated
    watertight into the front face opening (j in {-2, -1, 0, +1, +2})."""
    r_bot = beak_bot_ring
    r_top = beak_top_ring
    assert r_top - r_bot == 4, f"Expected 4 beak vertical spans, got {r_top - r_bot}"

    def rv(r: int, j_signed: int) -> bmesh.types.BMVert:
        return rings[r][j_signed % N_ANG]

    collar_top_c = rv(r_top, 0)
    y_face = collar_top_c.co.y
    z_top_root = collar_top_c.co.z
    z_bot_root = rv(r_bot, 0).co.z
    z_mid_mouth = lerp(z_bot_root, z_top_root, 0.47)

    rv(r_top, 0).co.y += 1.0
    rv(r_top, 1).co.y += 0.8
    rv(r_top, -1).co.y += 0.8

    y1 = y_face + 7.6
    st1_pts = [
        Vector((0.0,   y1 + 2.4, z_top_root - 1.1)),
        Vector((7.6,   y1 + 0.5, z_top_root - 3.9)),
        Vector((11.4,  y1 + 0.0, z_mid_mouth + 0.8)),
        Vector((7.6,   y1 - 2.0, z_mid_mouth - 4.4)),
        Vector((0.0,   y1 - 2.8, z_bot_root + 1.0)),
        Vector((-7.6,  y1 - 2.0, z_mid_mouth - 4.4)),
        Vector((-11.4, y1 + 0.0, z_mid_mouth + 0.8)),
        Vector((-7.6,  y1 + 0.5, z_top_root - 3.9)),
    ]

    y2 = y_face + 15.8
    st2_pts = [
        Vector((0.0,  y2 + 2.2, z_top_root - 4.1)),
        Vector((4.6,  y2 + 0.7, z_top_root - 6.3)),
        Vector((7.3,  y2 + 0.2, z_mid_mouth + 0.0)),
        Vector((4.1,  y2 - 2.4, z_mid_mouth - 3.9)),
        Vector((0.0,  y2 - 3.2, z_mid_mouth - 4.9)),
        Vector((-4.1, y2 - 2.4, z_mid_mouth - 3.9)),
        Vector((-7.3, y2 + 0.2, z_mid_mouth + 0.0)),
        Vector((-4.6, y2 + 0.7, z_top_root - 6.3)),
    ]

    y3 = y_face + 22.0
    st3_pts = [
        Vector((0.0,  y3 + 1.4, z_top_root - 7.7)),
        Vector((2.1,  y3 + 0.3, z_top_root - 9.1)),
        Vector((3.3,  y3 - 0.2, z_mid_mouth - 1.0)),
        Vector((1.7,  y3 - 3.0, z_mid_mouth - 3.4)),
        Vector((0.0,  y3 - 3.5, z_mid_mouth - 4.0)),
        Vector((-1.7, y3 - 3.0, z_mid_mouth - 3.4)),
        Vector((-3.3, y3 - 0.2, z_mid_mouth - 1.0)),
        Vector((-2.1, y3 + 0.3, z_top_root - 9.1)),
    ]

    y_tip = y_face + 26.2
    tip_top = bm.verts.new(Vector((0.0, y_tip - 0.4, z_mid_mouth - 0.3)))
    tip_l = bm.verts.new(Vector((1.25, y_tip - 1.0, z_mid_mouth - 1.7)))
    tip_r = bm.verts.new(Vector((-1.25, y_tip - 1.0, z_mid_mouth - 1.7)))
    tip_bot = bm.verts.new(Vector((0.0, y_tip - 2.3, z_mid_mouth - 2.7)))

    st1 = [bm.verts.new(p) for p in st1_pts]
    st2 = [bm.verts.new(p) for p in st2_pts]
    st3 = [bm.verts.new(p) for p in st3_pts]

    def beak_seg_region(k: int) -> int:
        if k in (0, 7):
            return REG_BEAK_TOP
        if k in (1, 6):
            return REG_BEAK_SIDE
        return REG_BEAK_UNDER

    def seg_hint(va: bmesh.types.BMVert, vb: bmesh.types.BMVert, vc: bmesh.types.BMVert) -> Vector:
        c = (va.co + vb.co + vc.co) / 3.0
        h = Vector((c.x, 0.35 * max(0.0, c.y - y_face), c.z - z_mid_mouth))
        if h.length_squared < 1e-4:
            return Vector((0.0, 1.0, 0.0))
        return h.normalized()

    collar_ring = [
        rv(r_top, 0),
        rv(r_top, 1),
        rv(r_top, 2),
        rv(r_top - 1, 2),
        rv(r_top - 2, 2),
        rv(r_top - 3, 2),
        rv(r_bot, 2),
        rv(r_bot, 1),
        rv(r_bot, 0),
        rv(r_bot, -1),
        rv(r_bot, -2),
        rv(r_bot + 1, -2),
        rv(r_bot + 2, -2),
        rv(r_bot + 3, -2),
        rv(r_top, -2),
        rv(r_top, -1),
    ]
    for k in range(8):
        c0 = collar_ring[(2 * k) % 16]
        c1 = collar_ring[(2 * k + 1) % 16]
        c2 = collar_ring[(2 * k + 2) % 16]
        s0 = st1[k]
        s1 = st1[(k + 1) % 8]
        reg = beak_seg_region(k)
        _add_tri_outward(bm, c0, c1, s0, seg_hint(c0, c1, s0), reg_layer, reg)
        _add_tri_outward(bm, c1, s1, s0, seg_hint(c1, s1, s0), reg_layer, reg)
        _add_tri_outward(bm, c1, c2, s1, seg_hint(c1, c2, s1), reg_layer, reg)

    for ring_a, ring_b in ((st1, st2), (st2, st3)):
        for k in range(8):
            k_next = (k + 1) % 8
            va0, va1 = ring_a[k], ring_a[k_next]
            vb0, vb1 = ring_b[k], ring_b[k_next]
            reg = beak_seg_region(k)
            hint = seg_hint(va0, vb0, vb1)
            flip = k >= 4
            _add_quad_triangulated(bm, va0, va1, vb1, vb0, hint, reg_layer, reg, diag_flip=flip)

    tip_fwd = Vector((0.0, 1.0, 0.0))
    _add_tri_outward(bm, st3[0], st3[1], tip_top, Vector((0.3, 0.6, 0.8)), reg_layer, REG_BEAK_TOP)
    _add_tri_outward(bm, st3[7], st3[0], tip_top, Vector((-0.3, 0.6, 0.8)), reg_layer, REG_BEAK_TOP)
    _add_tri_outward(bm, st3[1], st3[2], tip_l, Vector((0.8, 0.5, 0.2)), reg_layer, REG_BEAK_SIDE)
    _add_tri_outward(bm, st3[1], tip_l, tip_top, Vector((0.6, 0.6, 0.4)), reg_layer, REG_BEAK_SIDE)
    _add_tri_outward(bm, st3[6], st3[7], tip_r, Vector((-0.8, 0.5, 0.2)), reg_layer, REG_BEAK_SIDE)
    _add_tri_outward(bm, st3[7], tip_top, tip_r, Vector((-0.6, 0.6, 0.4)), reg_layer, REG_BEAK_SIDE)
    _add_tri_outward(bm, st3[2], st3[3], tip_l, Vector((0.7, 0.3, -0.7)), reg_layer, REG_BEAK_UNDER)
    _add_tri_outward(bm, st3[3], tip_bot, tip_l, Vector((0.5, 0.2, -0.9)), reg_layer, REG_BEAK_UNDER)
    _add_tri_outward(bm, st3[3], st3[4], tip_bot, Vector((0.2, 0.1, -1.0)), reg_layer, REG_BEAK_UNDER)
    _add_tri_outward(bm, st3[4], st3[5], tip_bot, Vector((-0.2, 0.1, -1.0)), reg_layer, REG_BEAK_UNDER)
    _add_tri_outward(bm, st3[5], st3[6], tip_r, Vector((-0.7, 0.3, -0.7)), reg_layer, REG_BEAK_UNDER)
    _add_tri_outward(bm, st3[5], tip_r, tip_bot, Vector((-0.5, 0.2, -0.9)), reg_layer, REG_BEAK_UNDER)
    _add_tri_outward(bm, tip_top, tip_l, tip_bot, tip_fwd, reg_layer, REG_BEAK_SIDE)
    _add_tri_outward(bm, tip_top, tip_bot, tip_r, tip_fwd, reg_layer, REG_BEAK_SIDE)


def _classify_shell_quad(
    r_idx: int,
    z_mid: float,
    j: int,
    j_next: int,
) -> int:
    """Assign sculptural region tag to each mountain/head shell face."""
    sj0 = min(j, N_ANG - j)
    sj1 = min(j_next, N_ANG - j_next)
    sj_min = min(sj0, sj1)
    sj_max = max(sj0, sj1)

    if 134.8 <= z_mid <= 142.8 and 3 <= sj_min and sj_max <= 6:
        return REG_EYE
    if 142.8 < z_mid <= 149.2 and sj_max <= 6:
        return REG_BROW
    if 101.0 <= z_mid <= 118.0 and sj_max <= 4:
        return REG_THROAT
    if z_mid >= 116.0:
        return REG_HEAD
    if z_mid >= 16.0 and sj_max <= 5:
        return REG_CHEST
    return REG_MOUNTAIN


def build_mount_penguin() -> tuple[bpy.types.Object, list[int]]:
    """Construct the complete Mount Penguin mesh and return (object, face_regions)."""
    bm = bmesh.new()
    reg_layer = bm.faces.layers.int.new("region")

    z_levels = [
        0.0,     # 0: grounded flared base skirt
        10.0,    # 1: lower talus skirt
        21.0,    # 2: lower alpine cliff band
        33.0,    # 3: lower buttress belt
        45.0,    # 4: lower-mid mountain massif
        57.0,    # 5: mid alpine slopes
        69.0,    # 6: mid-upper shoulder slope
        80.0,    # 7: upper shoulder massif
        91.0,    # 8: high snow shoulder crest
        101.0,   # 9: shoulder-to-neck granite massif
        109.0,   # 10: lower throat / broad neck
        115.0,   # 11: beak bottom collar (r_bot = 11)
        120.2,   # 12: lower beak / chin
        125.5,   # 13: mouth line / cheeks
        131.0,   # 14: upper beak / lower eye rim
        136.0,   # 15: beak top collar (r_top = 15) / lower eye hollow
        139.4,   # 16: deep recessed eye socket center
        142.8,   # 17: upper eye hollow / under-brow
        146.2,   # 18: overhanging brow arch peak
        150.2,   # 19: forehead / upper temples
        154.8,   # 20: lower snow crown dome
        159.2,   # 21: mid snow crown dome
        162.6,   # 22: upper snow crown cap ring
        164.3,   # 23: crown apex ring
    ]
    beak_bot_ring = 11
    beak_top_ring = 15

    rings: list[list[bmesh.types.BMVert]] = []
    for r_idx, zb in enumerate(z_levels):
        ring_verts = []
        for j in range(N_ANG):
            co = _eval_ring_point(r_idx, zb, j)
            ring_verts.append(bm.verts.new(co))
        rings.append(ring_verts)

    beak_open_js = {N_ANG - 2, N_ANG - 1, 0, 1}

    for r_idx in range(len(rings) - 1):
        r0 = rings[r_idx]
        r1 = rings[r_idx + 1]
        z_mid = 0.5 * (z_levels[r_idx] + z_levels[r_idx + 1])
        for j in range(N_ANG):
            if beak_bot_ring <= r_idx < beak_top_ring and j in beak_open_js:
                continue
            j_next = (j + 1) % N_ANG
            v00, v10 = r0[j], r0[j_next]
            v01, v11 = r1[j], r1[j_next]

            mid = (v00.co + v10.co + v11.co + v01.co) * 0.25
            out_hint = Vector((mid.x, mid.y, 0.22 * max(0.0, mid.z - 80.0)))
            if out_hint.length_squared < 1e-4:
                out_hint = Vector((0.0, 1.0, 0.0))

            region = _classify_shell_quad(r_idx, z_mid, j, j_next)
            if z_mid >= 114.0:
                diag_flip = j >= (N_ANG // 2)
            else:
                diag_flip = ((r_idx + j + int(hash2(r_idx, j, 5.1) * 2.0)) % 2) == 1

            _add_quad_triangulated(bm, v00, v10, v11, v01, out_hint, reg_layer, region, diag_flip=diag_flip)

    top_ring = rings[-1]
    crown_apex = bm.verts.new(Vector((0.0, -1.6, 165.0)))
    for j in range(N_ANG):
        j_next = (j + 1) % N_ANG
        _add_tri_outward(
            bm,
            top_ring[j],
            top_ring[j_next],
            crown_apex,
            Vector((0.0, 0.0, 1.0)),
            reg_layer,
            REG_HEAD,
        )

    base_center = bm.verts.new(Vector((0.0, -4.0, 0.0)))
    bot_ring = rings[0]
    for j in range(N_ANG):
        j_next = (j + 1) % N_ANG
        _add_tri_outward(
            bm,
            bot_ring[j_next],
            bot_ring[j],
            base_center,
            Vector((0.0, 0.0, -1.0)),
            reg_layer,
            REG_MOUNTAIN,
        )

    _graft_sculpted_beak(bm, rings, beak_bot_ring, beak_top_ring, reg_layer)

    # ------------------------------------------------------------------
    # Interlocking Cleaved Alpine Granite Shoulder Ridges & Steep Cliff Ribs
    # Steeper, well-faceted alpine rock ribs embedded deeply inside the
    # ~240 m (X) x ~180 m (Y) footprint (zero splayed bottom shark-fins!).
    # ------------------------------------------------------------------
    buttress_specs = [
        # --- Sweeping Left Shoulder & Alpine Wing (-X, reaches ~-120 m) ---
        (101, (30.0, 26.0, 108.0), (-48.0, -16.0, 0.0), (4.0, 12.0, -14.0)),
        (107, (28.0, 24.0, 86.0),  (-74.0, -8.0,  0.0), (-3.0, 14.0, 22.0)),
        (113, (24.0, 20.0, 58.0),  (-94.0, 0.0,   0.0), (3.0, 14.0, -24.0)),
        (127, (24.0, 22.0, 78.0),  (-44.0, 20.0,  0.0), (8.0, 10.0, -30.0)),
        # --- Asymmetric Right Shoulder & Craggy Arête (+X, reaches ~+118 m) ---
        (203, (29.0, 25.0, 98.0),  (46.0, -16.0,  0.0), (-4.0, -11.0, 16.0)),
        (211, (26.0, 24.0, 78.0),  (72.0, -8.0,   0.0), (4.0, -13.0, -18.0)),
        (223, (23.0, 20.0, 52.0),  (92.0, 0.0,    0.0), (-3.0, -14.0, 24.0)),
        (233, (24.0, 22.0, 72.0),  (42.0, 20.0,   0.0), (-7.0, -10.0, 28.0)),
        # --- Steep Faceted Front Chest / Gorge Cliff Ribs (+Y, reaches ~+82 m) ---
        (307, (20.0, 20.0, 84.0),  (-22.0, 34.0,  0.0), (10.0, 6.0, 14.0)),
        (313, (20.0, 20.0, 82.0),  (22.0,  32.0,  0.0), (9.0, -7.0, -16.0)),
        (331, (19.0, 20.0, 56.0),  (-2.0,  50.0,  0.0), (11.0, 2.0, -6.0)),
        # --- Broad Sweeping Back Alpine Spine & Rear Shoulder Crags (-Y down to ~-92 m) ---
        (401, (32.0, 30.0, 124.0), (-18.0, -44.0, 0.0), (-10.0, 6.0, 14.0)),
        (409, (30.0, 28.0, 118.0), (20.0,  -44.0, 0.0), (-9.0, -7.0, -18.0)),
        (421, (28.0, 26.0, 86.0),  (-4.0,  -64.0, 0.0), (-12.0, 2.0, 6.0)),
        (433, (26.0, 24.0, 74.0),  (-48.0, -44.0, 0.0), (-9.0, 12.0, -22.0)),
        (443, (26.0, 24.0, 70.0),  (48.0,  -44.0, 0.0), (-8.0, -12.0, 20.0)),
    ]

    for seed, radii, offset, rot_deg in buttress_specs:
        crag = build_buttress_crag(
            seed=seed,
            radii=radii,
            offset=offset,
            rot_deg=rot_deg,
            side_cuts=9,
            top_cuts=5,
            taper_tilt=(0.18, 0.42),
        )
        v_map = {v.index: bm.verts.new(v.co.copy()) for v in crag.verts}
        for f in crag.faces:
            try:
                nf = bm.faces.new([v_map[v.index] for v in f.verts])
                nf.smooth = False
                nf[reg_layer] = REG_BUTTRESS
            except ValueError:
                pass
        crag.free()

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    zs = [v.co.z for v in bm.verts]
    z_min = min(zs)
    if abs(z_min) > 1e-4:
        bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, -z_min)))

    for f in bm.faces:
        f.smooth = False

    bm.faces.ensure_lookup_table()
    face_regions = [int(f[reg_layer]) for f in bm.faces]

    mesh = bpy.data.meshes.new(MODEL_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    obj = bpy.data.objects.new(MODEL_ID, mesh)
    bpy.context.collection.objects.link(obj)

    xs = [v.co.x for v in mesh.vertices]
    ys = [v.co.y for v in mesh.vertices]
    zs = [v.co.z for v in mesh.vertices]
    tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
    print(
        f"built {MODEL_ID}: tris={tris} "
        f"X=[{min(xs):.1f}, {max(xs):.1f}] ({max(xs)-min(xs):.1f}m) "
        f"Y=[{min(ys):.1f}, {max(ys):.1f}] ({max(ys)-min(ys):.1f}m) "
        f"Z=[{min(zs):.1f}, {max(zs):.1f}] ({max(zs)-min(zs):.1f}m)"
    )
    return obj, face_regions


# ---------------------------------------------------------------------------
# UVs & Snow / Alpine Granite / Sculpted Face Vertex Colours (COLOR_0)
# ---------------------------------------------------------------------------


def assign_uvs(obj: bpy.types.Object) -> None:
    """Clean macro-scale triplanar UVs so matte rock grain never tiles visibly."""
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data
    uv_scale = 0.016
    for poly in mesh.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            if az >= ax and az >= ay:
                u, v = co.x * uv_scale, co.y * uv_scale
            elif ay >= ax:
                u, v = co.x * uv_scale, co.z * uv_scale
            else:
                u, v = co.y * uv_scale, co.z * uv_scale
            uv_data[li].uv = (u, v)


def paint_vertex_colors(obj: bpy.types.Object, face_regions: list[int]) -> None:
    """Paint coherent snow mantle, cool alpine granite, darker beak, and recessed eye slate."""
    mesh = obj.data
    for layer in list(mesh.color_attributes):
        mesh.color_attributes.remove(layer)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    for poly_idx, poly in enumerate(mesh.polygons):
        reg = face_regions[poly_idx] if poly_idx < len(face_regions) else REG_MOUNTAIN
        fn = poly.normal
        c = poly.center

        facet_rng = hash3(
            round(c.x * 0.35),
            round(c.y * 0.35),
            round(c.z * 0.35),
            float(poly_idx % 97) * 0.13,
        )
        snow_noise = fbm3_simple(c.x * 0.020, c.y * 0.020, c.z * 0.024, 41.7) - 0.5

        if reg == REG_EYE:
            srgb = mix3(COL_EYE_SRGB, COL_CREVICE_SRGB, 0.20 * facet_rng)
        elif reg == REG_BEAK_UNDER:
            srgb = mix3(COL_EYE_SRGB, COL_CREVICE_SRGB, 0.42 + 0.22 * facet_rng)
        elif reg == REG_BEAK_SIDE:
            srgb = mix3(COL_BEAK_SIDE_SRGB, COL_GRANITE_MID_SRGB, 0.18 * facet_rng)
        elif reg == REG_BEAK_TOP:
            frost = smoothstep(0.28, 0.68, fn.z) * smoothstep(24.0, 48.0, c.y)
            base_beak = mix3(COL_BEAK_SIDE_SRGB, COL_BEAK_TOP_SRGB, 0.75 + 0.22 * facet_rng)
            srgb = mix3(base_beak, COL_SNOW_SRGB, 0.78 * frost)
        elif reg == REG_THROAT:
            srgb = mix3(COL_CREVICE_SRGB, COL_BEAK_SIDE_SRGB, 0.38 + 0.25 * facet_rng)
        elif reg == REG_BROW:
            if fn.z > 0.56 + 0.08 * snow_noise and c.z > 146.5:
                srgb = mix3(COL_SNOW_SHADE_SRGB, COL_SNOW_SRGB, 0.70 + 0.26 * facet_rng)
            else:
                srgb = mix3(COL_GRANITE_MID_SRGB, COL_GRANITE_LIGHT_SRGB, 0.35 + 0.45 * facet_rng)
        else:
            snow_amount = 0.0

            if reg == REG_HEAD:
                # Full rounded snow-capped penguin crown draping naturally down the back nape
                # directly into the sweeping snow-covered mountain back & shoulders!
                if c.z > 144.8 and fn.z > (0.22 + 0.10 * snow_noise):
                    snow_amount = smoothstep(0.20 + 0.10 * snow_noise, 0.42 + 0.10 * snow_noise, fn.z)
                elif c.z > 112.0 and c.y < -6.0 and fn.z > (0.24 + 0.10 * snow_noise):
                    snow_amount = smoothstep(0.22, 0.48, fn.z) * smoothstep(-4.0, -18.0, c.y)
            elif reg == REG_CHEST:
                # Monumental carved granite front chest cliff stays crisp exposed rock,
                # with only high alpine snow ledges on flat steps.
                if c.z > 54.0 and fn.z > (0.72 + 0.06 * snow_noise):
                    snow_amount = 0.85
            else:
                # Sweeping snowfields blanketing both broad shoulders & the back alpine ridge,
                # breaking cleanly against steep exposed vertical granite cliff walls!
                back_and_shoulder_bias = (
                    0.18 * smoothstep(16.0, -28.0, c.y)
                    + 0.13 * smoothstep(22.0, 62.0, abs(c.x))
                )
                alt_factor = smoothstep(28.0, 90.0, c.z)
                snow_thresh = 0.54 - back_and_shoulder_bias - 0.14 * alt_factor + 0.11 * snow_noise
                if c.z > 26.0 and fn.z > snow_thresh:
                    snow_amount = smoothstep(snow_thresh, snow_thresh + 0.12, fn.z) * smoothstep(24.0, 50.0, c.z)

            if fn.z < -0.10:
                rock_srgb = mix3(COL_CREVICE_SRGB, COL_GRANITE_MID_SRGB, 0.28 + 0.24 * facet_rng)
            elif fn.z < 0.28:
                rock_srgb = mix3(COL_GRANITE_MID_SRGB, COL_GRANITE_SRGB, 0.30 + 0.58 * facet_rng)
            else:
                rock_srgb = mix3(COL_GRANITE_SRGB, COL_GRANITE_LIGHT_SRGB, 0.28 + 0.58 * facet_rng)

            if c.z < 22.0:
                base_u = (1.0 - clamp(c.z / 22.0, 0.0, 1.0)) ** 1.3
                rock_srgb = mix3(rock_srgb, COL_CREVICE_SRGB, 0.42 * base_u)

            if snow_amount > 0.05:
                sn_t = smoothstep(0.16, 0.50, snow_amount)
                snow_col = mix3(COL_SNOW_SHADE_SRGB, COL_SNOW_SRGB, 0.62 + 0.38 * clamp(fn.z, 0.0, 1.0))
                srgb = mix3(rock_srgb, snow_col, sn_t)
            else:
                srgb = rock_srgb

        vc_lin = srgb_rgb_to_vc_linear(srgb)
        for li in poly.loop_indices:
            layer.data[li].color = (vc_lin[0], vc_lin[1], vc_lin[2], 1.0)


def make_material(image_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Rock")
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
# glTF Export & Automated Verification (bounds, tris, normals, COLOR_0)
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{MODEL_ID}.gltf")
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
        mat["name"] = "Rock"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    print(f"exported {path}")
    return path


def inspect_gltf(path: str) -> dict:
    """Measure exact glTF bounds, triangles, COLOR_0 range, and outward normal check."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors = doc["accessors"]
    views = doc["bufferViews"]
    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]

    p_acc = accessors[attrs["POSITION"]]
    p_bv = views[p_acc["bufferView"]]
    p_start = p_bv.get("byteOffset", 0) + p_acc.get("byteOffset", 0)
    p_stride = p_bv.get("byteStride", 12)
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    positions = []
    for i in range(p_acc["count"]):
        x, y, z = struct.unpack_from("<3f", blob, p_start + i * p_stride)
        positions.append((x, y, z))
        mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
        maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
        max_r = max(max_r, math.hypot(x, z))

    n_acc = accessors[attrs["NORMAL"]]
    n_bv = views[n_acc["bufferView"]]
    n_start = n_bv.get("byteOffset", 0) + n_acc.get("byteOffset", 0)
    n_stride = n_bv.get("byteStride", 12)
    crown_up_ok = 0
    crown_total = 0
    beak_fwd_ok = 0
    beak_total = 0
    for i in range(n_acc["count"]):
        nx, ny, nz = struct.unpack_from("<3f", blob, n_start + i * n_stride)
        px, py, pz = positions[i]
        if py > maxs[1] - 4.0:
            crown_total += 1
            if ny > 0.35:
                crown_up_ok += 1
        if py > 110.0 and pz < -45.0:  # glTF -Z is Blender +Y (beak tip!)
            beak_total += 1
            if nz < 0.25:
                beak_fwd_ok += 1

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

    if not has_c0 or has_c1 or c0_min > 0.85 or c0_max < 0.70:
        raise RuntimeError(
            f"{path}: bad COLOR_0 has_c0={has_c0} has_c1={has_c1} "
            f"c0_min={c0_min:.3f} c0_max={c0_max:.3f}"
        )

    tris = accessors[prim["indices"]]["count"] // 3
    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = {
        "triangles": tris,
        "height_m": round(size[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_size_m": size,
        "c0_min": round(c0_min, 3),
        "c0_max": round(c0_max, 3),
        "crown_normals_ok": f"{crown_up_ok}/{crown_total}",
        "beak_tip_normals_ok": f"{beak_fwd_ok}/{beak_total}",
    }
    print(f"glTF stats: {json.dumps(stats, indent=2)}")
    return stats


# ---------------------------------------------------------------------------
# Preview Rendering (Hero 3/4 Viaduct View + 4-Panel Contact Sheet)
# ---------------------------------------------------------------------------


def _setup_preview_lighting_and_sky(scene: bpy.types.Scene) -> list[bpy.types.Object]:
    """Alpine travel-poster morning sky gradient, raking sun, and cool sky fill."""
    world = scene.world or bpy.data.worlds.new("AlpinePreview")
    scene.world = world
    nodes = world.node_tree.nodes
    links = world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    texcoord = nodes.new("ShaderNodeTexCoord")

    # Alpine sky gradient matching art-direction.md (#9DBAC8 horizon -> #3B6D8C zenith)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (
        srgb_to_linear(0.616),
        srgb_to_linear(0.729),
        srgb_to_linear(0.784),
        1.0,
    )
    ramp.color_ramp.elements[1].position = 0.52
    ramp.color_ramp.elements[1].color = (
        srgb_to_linear(0.231),
        srgb_to_linear(0.427),
        srgb_to_linear(0.549),
        1.0,
    )
    links.new(texcoord.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.85
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Morning alpine sun shining from upper-front-left of hero camera (+X, -Y, +Z -> toward -X, +Y, -Z):
    # Lights the sweeping snowy shoulder & crown brightly while raking across the faceted granite face
    # and casting deep shadows into the recessed eye socket and beneath the protruding beak!
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.6
    sun.data.color = (1.0, 0.96, 0.89)
    sun.data.angle = math.radians(1.2)
    sun.rotation_euler = (math.radians(44), math.radians(10), math.radians(52))

    # Cool alpine sky bounce from opposite front-right so shadows hold cool slate tone.
    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.data.energy = 0.72
    fill.data.color = (0.58, 0.76, 0.98)
    fill.rotation_euler = (math.radians(58), 0.0, math.radians(-125))

    bpy.ops.mesh.primitive_plane_add(size=5000.0, location=(0.0, 0.0, -0.2))
    ground = bpy.context.active_object
    gmat = bpy.data.materials.new("ValleyGround")
    gbsdf = gmat.node_tree.nodes.get("Principled BSDF")
    if gbsdf:
        gbsdf.inputs["Base Color"].default_value = (
            srgb_to_linear(0.38),
            srgb_to_linear(0.47),
            srgb_to_linear(0.56),
            1.0,
        )
        gbsdf.inputs["Roughness"].default_value = 0.98
    ground.data.materials.append(gmat)

    return [sun, fill, ground]


def _render_view(
    scene: bpy.types.Scene,
    cam_loc: Vector,
    target: Vector,
    lens_mm: float,
    res_x: int,
    res_y: int,
    out_path: str,
    samples: int = 24,
) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = lens_mm
    cam.data.clip_start = 1.0
    cam.data.clip_end = 5000.0

    forward = (target - cam_loc).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    scene.camera = cam

    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False

    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.15

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = samples
                scene.cycles.use_denoising = False
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} ({eng})")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    bpy.data.objects.remove(cam, do_unlink=True)


def _stitch_2x2(panel_paths: list[str], out_path: str, pw: int, ph: int) -> None:
    """Composite 4 equal-size PNGs into one crisp 2x2 contact sheet with dark dividers."""
    out_w = pw * 2
    out_h = ph * 2
    out_buf = [0.0] * (out_w * out_h * 4)

    offsets = [
        (0, ph),    # top-left
        (pw, ph),   # top-right
        (0, 0),     # bottom-left
        (pw, 0),    # bottom-right
    ]
    for p_path, (ox, oy) in zip(panel_paths, offsets):
        im = bpy.data.images.load(p_path, check_existing=False)
        px = list(im.pixels)
        for y in range(ph):
            src_row = y * pw * 4
            dst_row = ((oy + y) * out_w + ox) * 4
            out_buf[dst_row : dst_row + pw * 4] = px[src_row : src_row + pw * 4]
        bpy.data.images.remove(im)

    div = (0.08, 0.11, 0.16, 1.0)
    for y in range(out_h):
        for x in range(pw - 2, pw + 2):
            i = (y * out_w + x) * 4
            out_buf[i : i + 4] = div
    for y in range(ph - 2, ph + 2):
        for x in range(out_w):
            i = (y * out_w + x) * 4
            out_buf[i : i + 4] = div

    sheet = bpy.data.images.new("views_sheet", out_w, out_h, alpha=False)
    sheet.pixels.foreach_set(out_buf)
    sheet.file_format = "PNG"
    sheet.filepath_raw = out_path
    sheet.save()
    bpy.data.images.remove(sheet)
    print(f"stitched {out_path} ({out_w}x{out_h})")


def render_previews() -> None:
    scene = bpy.context.scene
    helpers = _setup_preview_lighting_and_sky(scene)

    # 1. Hero preview: 3/4 dramatic view from below (like riding across the high viaduct!)
    _render_view(
        scene,
        cam_loc=Vector((265.0, 200.0, 26.0)),
        target=Vector((0.0, 2.0, 82.0)),
        lens_mm=34.0,
        res_x=1600,
        res_y=900,
        out_path=os.path.join(PREVIEW_DIR, "pp_mount_penguin_hero.png"),
        samples=32,
    )

    # 2. 4-panel verification sheet:
    #    TL: Straight-on Front (+Y, valley approach)
    #    TR: 3/4 Viaduct view (+X, +Y -> beak pointing right)
    #    BL: 3/4 Opposite view (-X, +Y -> beak pointing left)
    #    BR: Distant valley silhouette (~1,200 m away, telephoto -> 3 km readability test!)
    pw, ph = 900, 540
    tmp_panels = [
        os.path.join(PREVIEW_DIR, "_tmp_front.png"),
        os.path.join(PREVIEW_DIR, "_tmp_34_right.png"),
        os.path.join(PREVIEW_DIR, "_tmp_34_left.png"),
        os.path.join(PREVIEW_DIR, "_tmp_distant.png"),
    ]
    panel_cams = [
        (Vector((0.0, 380.0, 50.0)), Vector((0.0, 0.0, 82.0)), 38.0),
        (Vector((275.0, 215.0, 54.0)), Vector((0.0, 2.0, 80.0)), 36.0),
        (Vector((-275.0, 215.0, 54.0)), Vector((0.0, 2.0, 80.0)), 36.0),
        (Vector((260.0, 1180.0, 36.0)), Vector((0.0, 0.0, 82.0)), 88.0),
    ]
    for p_path, (loc, tgt, lens) in zip(tmp_panels, panel_cams):
        _render_view(scene, loc, tgt, lens, pw, ph, p_path, samples=20)

    _stitch_2x2(
        tmp_panels,
        os.path.join(PREVIEW_DIR, "pp_mount_penguin_views.png"),
        pw,
        ph,
    )
    for p_path in tmp_panels:
        if os.path.isfile(p_path):
            os.remove(p_path)

    for ob in helpers:
        bpy.data.objects.remove(ob, do_unlink=True)


def main() -> int:
    clear_scene()
    tex_path = paint_rock_texture(TEX_DIR)
    obj, face_regions = build_mount_penguin()
    assign_uvs(obj)
    paint_vertex_colors(obj, face_regions)
    obj.data.materials.clear()
    obj.data.materials.append(make_material(tex_path))

    gltf_path = export_gltf(obj)
    stats = inspect_gltf(gltf_path)
    render_previews()

    manifest_entry = {
        "id": MODEL_ID,
        "pack": "penguin-pass",
        "kind": "landmark",
        "path": f"res://assets/penguin-pass/models/{MODEL_ID}.gltf",
        "license": "CC0-1.0",
        "triangles": stats["triangles"],
        "height_m": stats["height_m"],
        "footprint_radius_m": stats["footprint_radius_m"],
        "origin_at_base": True,
        "lift_m": 0,
        "up_axis": "Y",
        "scale": "1 unit = 1 metre. The glTF node has no translation, rotation, or scale.",
        "material_count": 1,
        "mesh_count": 1,
        "alpha_cutout": False,
        "vertex_color": True,
        "vertex_color_use_as_albedo": True,
        "aabb_min_m": stats["aabb_min_m"],
        "aabb_size_m": stats["aabb_size_m"],
        "surfaces": [
            {
                "material": "Rock",
                "triangles": stats["triangles"],
                "transparency": "none",
                "alpha_scissor_threshold": None,
                "cull_disabled": False,
                "vertex_color": True,
            }
        ],
        "notes": (
            "Monumental faceted granite Mount Penguin (Penguin Rushmore) peak "
            "from tools/models/pp_mount_penguin.py. Sculpted penguin bust faces "
            "glTF -Z (Blender +Y)."
        ),
    }
    print("MANIFEST_ENTRY_JSON:")
    print(json.dumps(manifest_entry, indent=2))
    print("PP_MOUNT_PENGUIN_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
