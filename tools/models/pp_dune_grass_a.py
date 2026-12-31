# SPDX-License-Identifier: CC0-1.0
"""Final pass: roadside marram / dune grass (`pp_dune_grass_a`).

Thick opaque marram blades, a dense tuft, dry seed-head spikes, a buried
stem skirt, COLOR_0 toward dune green with dry tips, and shared
`foliage_marram.png`. Opaque solid foliage; zero alpha cards.

Outputs:
- godot/assets/penguin-pass/models/pp_dune_grass_a.gltf (+ .bin)
- godot/assets/penguin-pass/textures/foliage_marram.png
- tools/models/previews/pp_dune_grass_a_final_turntable.png
- tools/models/previews/pp_dune_grass_a_final_closeup.png

Spec (docs/courses/coast-kit.md `pp_dune_grass_a`):
- Target height 0.92 m above Z = 0; footprint 0.85 m plan diameter.
- Buried skirt -0.12 m stem collar, closed bottom.
- Triangle budget 80-450. Opaque 3D blades, zero alpha cards.
- Parts: root collar; primary blade fan; secondary shorter blades;
  seed-head spikes on a few stems; buried stem skirt.
- Authors `foliage_marram.png`. COLOR_0 toward dune grass `#7A8F4A`
  and dry tips `#D8BE8A`, with linear COLOR_0 >= 0.27.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_dune_grass_a.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_dune_grass_a"
MARRAM_TEX = "foliage_marram.png"
TEX_SIZE = 512
BURIED_Z = -0.12
TARGET_HEIGHT_M = 0.92
TARGET_FOOTPRINT_M = 0.85

# COLOR_0 (sRGB). Channels stay >= 0.55. Texture carries dune green
# `#7A8F4A`; these tints lean the multiply toward marram and dry straw.
MARRAM = (0.62, 0.74, 0.55)
MARRAM_LIT = (0.70, 0.80, 0.56)
DRY_TIP = (0.88, 0.80, 0.58)
SKIRT = (0.76, 0.70, 0.56)
SEED = (0.90, 0.82, 0.58)
SEED_LIT = (0.92, 0.86, 0.62)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    t = clamp01(t)
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def srgb_luma(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def hex_rgb(code: str) -> tuple[float, float, float]:
    s = code.lstrip("#")
    return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)


def safe_vcol(
    rgb: tuple[float, float, float],
    ao: float = 1.0,
    min_luma: float = 0.56,
    max_luma: float = 0.90,
) -> tuple[float, float, float, float]:
    # 0.57 sRGB keeps linear COLOR_0 above 0.27 after glTF export.
    floor = 0.57
    r = clamp01(max(floor, rgb[0] * ao))
    g = clamp01(max(floor, rgb[1] * ao))
    b = clamp01(max(floor, rgb[2] * ao))
    lum = srgb_luma((r, g, b))
    if lum < min_luma and lum > 1e-5:
        s = min_luma / lum
        r, g, b = clamp01(max(floor, r * s)), clamp01(max(floor, g * s)), clamp01(max(floor, b * s))
    elif lum > max_luma:
        s = max_luma / lum
        r, g, b = clamp01(max(floor, r * s)), clamp01(max(floor, g * s)), clamp01(max(floor, b * s))
    return (r, g, b, 1.0)


def value_noise_2d(x: float, y: float, period_x: int, period_y: int, seed: float) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0 = ix % period_x
    x1 = (ix + 1) % period_x
    y0 = iy % period_y
    y1 = (iy + 1) % period_y
    a = hash2(x0, y0, seed)
    b = hash2(x1, y0, seed)
    c = hash2(x0, y1, seed)
    d = hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm_periodic(u: float, v: float, freq_x: int, freq_y: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    fx = freq_x
    fy = freq_y
    for o in range(octaves):
        val += amp * value_noise_2d(u * fx, v * fy, fx, fy, seed + o * 19.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / max(norm, 1e-6)


def _ortho_frame(tangent: Vector, fallback_right: Vector) -> tuple[Vector, Vector]:
    t = tangent.normalized()
    r = fallback_right - t * fallback_right.dot(t)
    if r.length < 1e-5:
        alt = Vector((1.0, 0.0, 0.0)) if abs(t.x) < 0.8 else Vector((0.0, 1.0, 0.0))
        r = alt - t * alt.dot(t)
    r.normalize()
    b = t.cross(r).normalized()
    return r, b


def _add_face_outward(
    bm: bmesh.types.BMesh,
    verts: tuple[bmesh.types.BMVert, ...],
    expected_out: Vector,
    uv_layer,
    col_layer,
    uvs: tuple[tuple[float, float], ...],
    cols: tuple[tuple[float, float, float, float], ...],
    smooth: bool = True,
) -> bmesh.types.BMFace:
    vl, ul, cl = list(verts), list(uvs), list(cols)
    e1, e2 = vl[1].co - vl[0].co, vl[2].co - vl[0].co
    if e1.cross(e2).dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    face = bm.faces.new(vl)
    face.material_index = 0
    face.smooth = smooth
    for loop, uv, col in zip(face.loops, ul, cl):
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return face


def _closed_shell_volume(faces: list[bmesh.types.BMFace]) -> float:
    vol6 = 0.0
    for face in faces:
        fv = face.verts
        p0 = fv[0].co
        for i in range(1, len(fv) - 1):
            vol6 += p0.dot(fv[i].co.cross(fv[i + 1].co))
    return vol6


def _ensure_outward(faces: list[bmesh.types.BMFace]) -> None:
    if _closed_shell_volume(faces) < 0.0:
        for face in faces:
            face.normal_flip()
            face.normal_update()


# ---------------------------------------------------------------------------
# Shared marram albedo
# ---------------------------------------------------------------------------


def _save_png_atomic(name: str, buf: list[float], path: str, n: int) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = os.path.join(os.path.dirname(path), f".{name}.{os.getpid()}.tmp.png")
    img = bpy.data.images.new(name, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)
    print(f"wrote {path}")


def _assert_albedo_luma(buf: list[float], n: int, name: str) -> None:
    luma_min = 1.0
    luma_max = 0.0
    for i in range(n * n):
        r, g, b = buf[i * 4], buf[i * 4 + 1], buf[i * 4 + 2]
        lum = srgb_luma((r, g, b))
        luma_min = min(luma_min, lum)
        luma_max = max(luma_max, lum)
        if buf[i * 4 + 3] < 0.999:
            raise RuntimeError(f"{name} is not fully opaque")
    if luma_min < 0.18 or luma_max > 0.88:
        raise RuntimeError(f"{name} albedo luminance {luma_min:.3f}..{luma_max:.3f} outside 0.18..0.88")
    print(f"{name} luma {luma_min:.3f}..{luma_max:.3f}")


def generate_marram_texture() -> str:
    """512x512 opaque dune-marram albedo. Lifted so COLOR_0 lands near #7A8F4A.

    v = 0 is the blade base, v = 1 is the dry sunlit tip. Broad vertical
    ribs stay calm at 800p; dry straw streaks sit in the upper third.
    """
    path = os.path.join(TEX_DIR, MARRAM_TEX)
    n = TEX_SIZE
    dune = hex_rgb("#7A8F4A")
    dry = hex_rgb("#D8BE8A")
    # Lift the locked hex so a COLOR_0 multiply near 0.78 still reads as marram.
    base = lerp3(dune, (0.50, 0.58, 0.32), 0.28)
    mid = lerp3(dune, (0.58, 0.66, 0.36), 0.34)
    sun = lerp3(dune, (0.66, 0.72, 0.40), 0.38)
    straw = lerp3(dry, (0.86, 0.76, 0.54), 0.22)
    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        grad = smoothstep(0.02, 0.90, v)
        dry_band = smoothstep(0.52, 0.96, v)
        for px in range(n):
            u = px / n
            warp = (fbm_periodic(u, v, 3, 2, 2, 17.0) - 0.5) * 0.06
            uw = (u + warp) % 1.0
            rib = 0.5 + 0.5 * math.cos((uw * 7.0 + fbm_periodic(uw, v, 4, 2, 2, 29.0) * 0.35) * math.tau)
            macro = fbm_periodic(uw, v, 3, 4, 3, 53.0)
            fibre = fbm_periodic(uw, v, 8, 3, 2, 71.0)
            tone = clamp01(0.18 + 0.58 * grad + (rib - 0.5) * 0.18 + (macro - 0.5) * 0.16)
            if tone < 0.48:
                col = lerp3(base, mid, tone / 0.48)
            else:
                col = lerp3(mid, sun, (tone - 0.48) / 0.52)
            dry_n = dry_band * (0.50 + 0.50 * fibre)
            if dry_n > 0.08:
                col = lerp3(col, straw, clamp01((dry_n - 0.08) / 0.70) * 0.92)
            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0
    _assert_albedo_luma(buf, n, MARRAM_TEX)
    _save_png_atomic(MARRAM_TEX, buf, path, n)
    return path


# ---------------------------------------------------------------------------
# Buried stem skirt + root collar
# ---------------------------------------------------------------------------


def add_stem_skirt(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Closed stem collar from Z = -0.12 m up through a flush root crown."""
    sides = 6
    rings_spec = [
        (BURIED_Z, 0.072, 0.90),
        (-0.040, 0.092, 0.96),
        (0.016, 0.098, 1.00),
    ]
    ring_verts: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []
    for r_idx, (z_base, rad_base, ao_v) in enumerate(rings_spec):
        verts_r: list[bmesh.types.BMVert] = []
        cols_r: list[tuple[float, float, float, float]] = []
        for s in range(sides):
            ang = (s / sides) * math.tau + 0.18
            lobe = 1.0 + 0.12 * math.sin(ang * 3.0 + 0.5) + 0.06 * math.cos(ang * 2.0 + 0.8)
            r = rad_base * lobe
            z = z_base if r_idx == 0 else z_base + 0.005 * math.sin(ang * 3.0 + r_idx)
            verts_r.append(bm.verts.new(Vector((math.cos(ang) * r, math.sin(ang) * r, z))))
            body = lerp3(SKIRT, MARRAM, 0.18 + 0.22 * (r_idx / (len(rings_spec) - 1)))
            cols_r.append(safe_vcol(body, ao=ao_v))
        ring_verts.append(verts_r)
        ring_cols.append(cols_r)

    faces: list[bmesh.types.BMFace] = []
    for r_idx in range(len(ring_verts) - 1):
        r0, r1 = ring_verts[r_idx], ring_verts[r_idx + 1]
        c0, c1 = ring_cols[r_idx], ring_cols[r_idx + 1]
        v0 = r_idx / (len(ring_verts) - 1)
        v1 = (r_idx + 1) / (len(ring_verts) - 1)
        for s in range(sides):
            sn = (s + 1) % sides
            quad = (r0[s], r0[sn], r1[sn], r1[s])
            center = (r0[s].co + r0[sn].co + r1[sn].co + r1[s].co) * 0.25
            faces.append(
                _add_face_outward(
                    bm,
                    quad,
                    Vector((center.x, center.y, 0.10)),
                    uv_layer,
                    col_layer,
                    ((s / sides, v0), ((s + 1) / sides, v0), ((s + 1) / sides, v1), (s / sides, v1)),
                    (c0[s], c0[sn], c1[sn], c1[s]),
                    smooth=True,
                )
            )

    bot_center = bm.verts.new(Vector((0.0, 0.0, BURIED_Z)))
    bot_c = safe_vcol(SKIRT, ao=0.88)
    for s in range(sides):
        sn = (s + 1) % sides
        ang0 = (s / sides) * math.tau
        ang1 = (sn / sides) * math.tau
        faces.append(
            _add_face_outward(
                bm,
                (bot_center, ring_verts[0][sn], ring_verts[0][s]),
                Vector((0.0, 0.0, -1.0)),
                uv_layer,
                col_layer,
                (
                    (0.5, 0.5),
                    (0.5 + 0.35 * math.cos(ang1), 0.5 + 0.35 * math.sin(ang1)),
                    (0.5 + 0.35 * math.cos(ang0), 0.5 + 0.35 * math.sin(ang0)),
                ),
                (bot_c, ring_cols[0][sn], ring_cols[0][s]),
                smooth=False,
            )
        )

    top_center = bm.verts.new(Vector((0.0, 0.0, 0.022)))
    top_c = safe_vcol(MARRAM, ao=0.90)
    for s in range(sides):
        sn = (s + 1) % sides
        ang0 = (s / sides) * math.tau
        ang1 = (sn / sides) * math.tau
        faces.append(
            _add_face_outward(
                bm,
                (top_center, ring_verts[-1][s], ring_verts[-1][sn]),
                Vector((0.0, 0.0, 1.0)),
                uv_layer,
                col_layer,
                (
                    (0.5, 0.5),
                    (0.5 + 0.35 * math.cos(ang0), 0.5 + 0.35 * math.sin(ang0)),
                    (0.5 + 0.35 * math.cos(ang1), 0.5 + 0.35 * math.sin(ang1)),
                ),
                (top_c, ring_cols[-1][s], ring_cols[-1][sn]),
                smooth=True,
            )
        )
    _ensure_outward(faces)


# ---------------------------------------------------------------------------
# Opaque 3D marram blades
# ---------------------------------------------------------------------------


def _blade_half_width(base_width: float, t: float) -> float:
    """Keep a readable face through most of the blade; taper only near the tip."""
    if t < 0.72:
        w_scale = 0.96 + 0.06 * math.sin(t * math.pi)
    else:
        fade = (t - 0.72) / 0.28
        w_scale = 0.96 * (1.0 - fade) ** 0.55
        w_scale = max(0.34, w_scale)
    return max(0.030, 0.5 * base_width * w_scale)


def add_marram_blade(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base_xy: tuple[float, float],
    azimuth: float,
    height: float,
    reach: float,
    base_width: float,
    twist: float,
    droop: float,
    segments: int,
    dry_tip: float,
    u_offset: float = 0.0,
    base_z: float = -0.03,
) -> None:
    """Closed curved V-keel marram blade. Wide enough to hold colour at 800p."""
    out_dir = Vector((math.cos(azimuth), math.sin(azimuth), 0.0))
    lat_dir = Vector((-math.sin(azimuth), math.cos(azimuth), 0.0))
    base_pos = Vector((base_xy[0], base_xy[1], base_z))

    n_pts = segments + 2
    pts: list[Vector] = []
    for k in range(n_pts):
        t = k / (n_pts - 1)
        r_out = reach * (t ** 1.08)
        z_up = height * (t ** 0.76) - droop * (t ** 1.70)
        sway = math.sin(t * math.pi) * twist * 0.060
        pts.append(base_pos + out_dir * r_out + lat_dir * sway + Vector((0.0, 0.0, z_up)))

    rings: list[list[bmesh.types.BMVert]] = []
    ring_centers: list[Vector] = []
    ring_cols: list[tuple[float, float, float, float]] = []
    for k in range(segments + 1):
        t = k / (n_pts - 1)
        if k == 0:
            tan = (pts[1] - pts[0]).normalized()
        else:
            tan = (pts[k + 1] - pts[k - 1]).normalized()
        right, back = _ortho_frame(tan, lat_dir)
        tw = twist * t * 0.32
        ct, st = math.cos(tw), math.sin(tw)
        r_vec = right * ct + back * st
        b_vec = -right * st + back * ct

        half_w = _blade_half_width(base_width, t)
        keel_d = max(0.022, half_w * 0.86)

        v_l = bm.verts.new(pts[k] - r_vec * half_w)
        v_r = bm.verts.new(pts[k] + r_vec * half_w)
        v_k = bm.verts.new(pts[k] + b_vec * keel_d)
        rings.append([v_l, v_r, v_k])
        ring_centers.append((v_l.co + v_r.co + v_k.co) / 3.0)

        body = lerp3(MARRAM, MARRAM_LIT, t ** 0.65)
        if dry_tip > 0.0:
            dry_t = clamp01((t - 0.38) / 0.62)
            body = lerp3(body, DRY_TIP, dry_tip * (dry_t ** 0.85))
        ring_cols.append(safe_vcol(body, ao=0.88 + 0.12 * t))

    apex = bm.verts.new(pts[-1])
    tip_rgb = lerp3(MARRAM_LIT, DRY_TIP, dry_tip)
    apex_col = safe_vcol(tip_rgb, ao=1.02)
    blade_faces: list[bmesh.types.BMFace] = []

    for k in range(segments):
        r0, r1 = rings[k], rings[k + 1]
        c0, c1 = ring_cols[k], ring_cols[k + 1]
        t0 = k / (n_pts - 1)
        t1 = (k + 1) / (n_pts - 1)
        v0 = 0.06 + 0.92 * (t0 ** 0.70)
        v1 = 0.06 + 0.92 * (t1 ** 0.70)
        ring_center = (ring_centers[k] + ring_centers[k + 1]) * 0.5
        for side in range(3):
            sn = (side + 1) % 3
            u0 = u_offset + side * 0.22
            u1 = u_offset + (side + 1) * 0.22
            fc = (r0[side].co + r0[sn].co + r1[sn].co + r1[side].co) * 0.25
            blade_faces.append(
                _add_face_outward(
                    bm,
                    (r0[side], r0[sn], r1[sn], r1[side]),
                    (fc - ring_center).normalized(),
                    uv_layer,
                    col_layer,
                    ((u0, v0), (u1, v0), (u1, v1), (u0, v1)),
                    (c0, c0, c1, c1),
                    smooth=True,
                )
            )

    last_r = rings[-1]
    last_c = ring_cols[-1]
    v_last = 0.06 + 0.92 * ((segments / (n_pts - 1)) ** 0.70)
    tip_ref = (last_r[0].co + last_r[1].co + last_r[2].co + apex.co) * 0.25
    for side in range(3):
        sn = (side + 1) % 3
        u0 = u_offset + side * 0.22
        u1 = u_offset + (side + 1) * 0.22
        fc = (last_r[side].co + last_r[sn].co + apex.co) / 3.0
        blade_faces.append(
            _add_face_outward(
                bm,
                (last_r[side], last_r[sn], apex),
                (fc - tip_ref).normalized(),
                uv_layer,
                col_layer,
                ((u0, v_last), (u1, v_last), (0.5 * (u0 + u1), 0.99)),
                (last_c, last_c, apex_col),
                smooth=True,
            )
        )

    base_out = (pts[0] - pts[1]).normalized()
    blade_faces.append(
        _add_face_outward(
            bm,
            (rings[0][0], rings[0][2], rings[0][1]),
            base_out,
            uv_layer,
            col_layer,
            ((0.10, 0.06), (0.30, 0.10), (0.50, 0.06)),
            (ring_cols[0], ring_cols[0], ring_cols[0]),
            smooth=False,
        )
    )
    _ensure_outward(blade_faces)


# ---------------------------------------------------------------------------
# Seed-head spikes
# ---------------------------------------------------------------------------


def add_seed_spike(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base_xy: tuple[float, float],
    azimuth: float,
    stem_h: float,
    lean: float,
    spike_len: float,
    spike_rad: float,
) -> None:
    """Upright marram stem with a thin dry seed panicle, not a club."""
    out_dir = Vector((math.cos(azimuth), math.sin(azimuth), 0.0))
    lat_dir = Vector((-math.sin(azimuth), math.cos(azimuth), 0.0))
    faces: list[bmesh.types.BMFace] = []

    stem_sides = 4
    stem_zs = [-0.03, stem_h]
    stem_rads = [0.012, 0.008]
    stem_pts: list[Vector] = []
    for k, z in enumerate(stem_zs):
        t = float(k)
        stem_pts.append(Vector((base_xy[0], base_xy[1], z)) + out_dir * (lean * t))

    stem_rings: list[list[bmesh.types.BMVert]] = []
    stem_cols: list[tuple[float, float, float, float]] = []
    for k in range(2):
        tan = (stem_pts[1] - stem_pts[0]).normalized()
        right, back = _ortho_frame(tan, lat_dir)
        ring: list[bmesh.types.BMVert] = []
        for s in range(stem_sides):
            ang = (s / stem_sides) * math.tau + 0.35
            offset = right * math.cos(ang) * stem_rads[k] + back * math.sin(ang) * stem_rads[k]
            ring.append(bm.verts.new(stem_pts[k] + offset))
        stem_rings.append(ring)
        stem_cols.append(safe_vcol(lerp3(MARRAM, DRY_TIP, 0.22 + 0.28 * k), ao=0.92 + 0.06 * k))

    r0, r1 = stem_rings[0], stem_rings[1]
    mid = (stem_pts[0] + stem_pts[1]) * 0.5
    for s in range(stem_sides):
        sn = (s + 1) % stem_sides
        fc = (r0[s].co + r0[sn].co + r1[sn].co + r1[s].co) * 0.25
        faces.append(
            _add_face_outward(
                bm,
                (r0[s], r0[sn], r1[sn], r1[s]),
                fc - mid,
                uv_layer,
                col_layer,
                (
                    (s / stem_sides, 0.18),
                    ((s + 1) / stem_sides, 0.18),
                    ((s + 1) / stem_sides, 0.52),
                    (s / stem_sides, 0.52),
                ),
                (stem_cols[0], stem_cols[0], stem_cols[1], stem_cols[1]),
                smooth=True,
            )
        )

    spike_sides = 4
    spike_base = stem_pts[-1]
    spike_tip_z = min(TARGET_HEIGHT_M - 0.008, stem_h + spike_len)
    # Narrow neck, modest panicle body, sharp dry tip. No cattail bulge.
    spike_stations = [
        (0.00, spike_rad * 0.58, 0.96),
        (0.38, spike_rad, 1.01),
        (1.00, spike_rad * 0.20, 1.05),
    ]
    spike_rings: list[list[bmesh.types.BMVert]] = []
    spike_cols: list[tuple[float, float, float, float]] = []
    spike_centers: list[Vector] = []
    for t, rad, ao_v in spike_stations:
        z = lerp(stem_h, spike_tip_z, t)
        ctr = Vector((spike_base.x, spike_base.y, z)) + out_dir * (lean * 0.28 * t)
        spike_centers.append(ctr)
        ring = []
        tan = (Vector((0.0, 0.0, 1.0)) + out_dir * 0.18).normalized()
        right, back = _ortho_frame(tan, lat_dir)
        half_w = rad
        half_d = rad * 0.62
        for s in range(spike_sides):
            ang = (s / spike_sides) * math.tau + 0.2
            ring.append(
                bm.verts.new(ctr + right * math.cos(ang) * half_w + back * math.sin(ang) * half_d)
            )
        spike_rings.append(ring)
        spike_cols.append(safe_vcol(lerp3(SEED, SEED_LIT, t), ao=ao_v))

    for k in range(len(spike_rings) - 1):
        r0, r1 = spike_rings[k], spike_rings[k + 1]
        mid = (spike_centers[k] + spike_centers[k + 1]) * 0.5
        for s in range(spike_sides):
            sn = (s + 1) % spike_sides
            fc = (r0[s].co + r0[sn].co + r1[sn].co + r1[s].co) * 0.25
            faces.append(
                _add_face_outward(
                    bm,
                    (r0[s], r0[sn], r1[sn], r1[s]),
                    fc - mid,
                    uv_layer,
                    col_layer,
                    (
                        (s / spike_sides, 0.74 + 0.10 * k),
                        ((s + 1) / spike_sides, 0.74 + 0.10 * k),
                        ((s + 1) / spike_sides, 0.84 + 0.10 * k),
                        (s / spike_sides, 0.84 + 0.10 * k),
                    ),
                    (spike_cols[k], spike_cols[k], spike_cols[k + 1], spike_cols[k + 1]),
                    smooth=True,
                )
            )

    tip = bm.verts.new(spike_centers[-1] + out_dir * 0.006 + Vector((0.0, 0.0, 0.028)))
    tip_c = safe_vcol(DRY_TIP, ao=1.04)
    last = spike_rings[-1]
    for s in range(spike_sides):
        sn = (s + 1) % spike_sides
        fc = (last[s].co + last[sn].co + tip.co) / 3.0
        faces.append(
            _add_face_outward(
                bm,
                (last[s], last[sn], tip),
                fc - spike_centers[-1],
                uv_layer,
                col_layer,
                ((s / spike_sides, 0.94), ((s + 1) / spike_sides, 0.94), (0.5, 0.99)),
                (spike_cols[-1], spike_cols[-1], tip_c),
                smooth=True,
            )
        )

    base_c = bm.verts.new(stem_pts[0] + Vector((0.0, 0.0, -0.004)))
    base_col = stem_cols[0]
    for s in range(stem_sides):
        sn = (s + 1) % stem_sides
        faces.append(
            _add_face_outward(
                bm,
                (base_c, stem_rings[0][sn], stem_rings[0][s]),
                Vector((0.0, 0.0, -1.0)),
                uv_layer,
                col_layer,
                ((0.5, 0.02), (0.7, 0.02), (0.3, 0.02)),
                (base_col, base_col, base_col),
                smooth=False,
            )
        )
    _ensure_outward(faces)


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

# Hash-picked, not a perfect ring.
# (seed, yaw_deg, rad, height, reach, width, twist, droop, dry)
PRIMARY_BLADES = [
    (11.0, 12.0, 0.024, 0.86, 0.35, 0.112, 0.26, 0.30, 0.96),
    (23.0, 58.0, 0.036, 0.78, 0.38, 0.106, -0.22, 0.32, 0.86),
    (37.0, 108.0, 0.022, 0.84, 0.34, 0.116, 0.20, 0.28, 1.00),
    (41.0, 156.0, 0.038, 0.74, 0.39, 0.104, -0.24, 0.34, 0.80),
    (53.0, 206.0, 0.026, 0.88, 0.35, 0.118, 0.22, 0.27, 1.00),
    (67.0, 254.0, 0.034, 0.76, 0.37, 0.108, -0.20, 0.31, 0.88),
    (79.0, 304.0, 0.020, 0.82, 0.36, 0.114, 0.24, 0.29, 0.94),
    (83.0, 342.0, 0.032, 0.80, 0.35, 0.106, -0.18, 0.30, 0.84),
]

SECONDARY_BLADES = [
    (97.0, 34.0, 0.044, 0.52, 0.26, 0.108, 0.16, 0.16, 0.66),
    (101.0, 96.0, 0.050, 0.44, 0.28, 0.104, -0.16, 0.18, 0.58),
    (107.0, 154.0, 0.042, 0.50, 0.25, 0.110, 0.18, 0.15, 0.70),
    (113.0, 214.0, 0.052, 0.40, 0.27, 0.102, -0.18, 0.18, 0.54),
    (127.0, 272.0, 0.046, 0.48, 0.26, 0.106, 0.16, 0.17, 0.64),
    (139.0, 328.0, 0.040, 0.54, 0.24, 0.112, 0.18, 0.14, 0.72),
]

FILL_BLADES = [
    (149.0, 8.0, 0.012, 0.50, 0.12, 0.100, 0.12, 0.10, 0.48),
    (157.0, 118.0, 0.016, 0.46, 0.13, 0.096, -0.12, 0.11, 0.44),
    (167.0, 188.0, 0.010, 0.52, 0.11, 0.102, 0.14, 0.10, 0.50),
    (181.0, 292.0, 0.014, 0.48, 0.12, 0.098, 0.12, 0.11, 0.46),
]

SEED_SPIKES = [
    (151.0, 24.0, 0.016, 0.58, 0.022, 0.32, 0.0165),
    (163.0, 172.0, 0.018, 0.54, 0.028, 0.36, 0.0175),
    (179.0, 278.0, 0.014, 0.56, 0.018, 0.34, 0.0155),
]


def build_dune_grass(mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    add_stem_skirt(bm, uv_layer, col_layer)

    for seed, yaw_deg, rad, height, reach, width, twist, droop, dry in PRIMARY_BLADES:
        yaw = math.radians(yaw_deg + (hash1(seed, 1.7) - 0.5) * 8.0)
        bx = math.cos(yaw) * rad
        by = math.sin(yaw) * rad
        add_marram_blade(
            bm,
            uv_layer,
            col_layer,
            base_xy=(bx, by),
            azimuth=yaw,
            height=height,
            reach=reach,
            base_width=width,
            twist=twist,
            droop=droop,
            segments=3,
            dry_tip=dry,
            u_offset=hash1(seed, 4.1) * 0.2,
        )

    for seed, yaw_deg, rad, height, reach, width, twist, droop, dry in SECONDARY_BLADES:
        yaw = math.radians(yaw_deg + (hash1(seed, 2.3) - 0.5) * 10.0)
        bx = math.cos(yaw) * rad
        by = math.sin(yaw) * rad
        add_marram_blade(
            bm,
            uv_layer,
            col_layer,
            base_xy=(bx, by),
            azimuth=yaw,
            height=height,
            reach=reach,
            base_width=width,
            twist=twist,
            droop=droop,
            segments=2,
            dry_tip=dry,
            u_offset=hash1(seed, 5.3) * 0.2,
        )

    for seed, yaw_deg, rad, height, reach, width, twist, droop, dry in FILL_BLADES:
        yaw = math.radians(yaw_deg + (hash1(seed, 6.1) - 0.5) * 12.0)
        bx = math.cos(yaw) * rad
        by = math.sin(yaw) * rad
        add_marram_blade(
            bm,
            uv_layer,
            col_layer,
            base_xy=(bx, by),
            azimuth=yaw,
            height=height,
            reach=reach,
            base_width=width,
            twist=twist,
            droop=droop,
            segments=1,
            dry_tip=dry,
            u_offset=hash1(seed, 7.7) * 0.2,
        )

    for seed, yaw_deg, rad, stem_h, lean, spike_len, spike_rad in SEED_SPIKES:
        yaw = math.radians(yaw_deg + (hash1(seed, 3.1) - 0.5) * 6.0)
        bx = math.cos(yaw) * rad
        by = math.sin(yaw) * rad
        add_seed_spike(
            bm,
            uv_layer,
            col_layer,
            base_xy=(bx, by),
            azimuth=yaw,
            stem_h=stem_h,
            lean=lean,
            spike_len=spike_len,
            spike_rad=spike_rad,
        )

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# Material, export, inspect
# ---------------------------------------------------------------------------


def make_marram_mat(tex_path: str) -> bpy.types.Material:
    assert os.path.isfile(tex_path), f"Missing marram texture: {tex_path}"
    mat = bpy.data.materials.new(name="Foliage_Marram")
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)
    vc = nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nodes.new("ShaderNodeMix")
    mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.88
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _read_vec3(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    st = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    return [struct.unpack_from("<3f", blob, st + i * stride) for i in range(acc["count"])]


def _read_indices(doc: dict, blob: bytes, acc_idx: int) -> list[int]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    st = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    fmt, step = {5123: ("<H", 2), 5125: ("<I", 4), 5121: ("<B", 1)}[acc["componentType"]]
    stride = bv.get("byteStride", step)
    return [struct.unpack_from(fmt, blob, st + i * stride)[0] for i in range(acc["count"])]


def inspect_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    node = doc["nodes"][0]
    for k in ("translation", "rotation", "scale", "matrix"):
        assert k not in node, f"{path}: non-identity node transform key {k}={node[k]}"

    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    max_r, total_tris = 0.0, 0
    has_c0, has_c1 = False, False
    luma_min, luma_max = 1.0, 0.0
    lin_min = 1.0
    out_ok, out_tot = 0, 0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        has_c0 = has_c0 or ("COLOR_0" in attrs)
        has_c1 = has_c1 or ("COLOR_1" in attrs)
        pos = _read_vec3(doc, blob, attrs["POSITION"])
        nrm = _read_vec3(doc, blob, attrs["NORMAL"])
        idx = _read_indices(doc, blob, prim["indices"])
        for x, y, z in pos:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for ti in range(0, len(idx), 3):
            pa, pb, pc = Vector(pos[idx[ti]]), Vector(pos[idx[ti + 1]]), Vector(pos[idx[ti + 2]])
            gn = (pb - pa).cross(pc - pa)
            if gn.length < 1e-8:
                continue
            an = Vector(nrm[idx[ti]]) + Vector(nrm[idx[ti + 1]]) + Vector(nrm[idx[ti + 2]])
            out_tot += 1
            if gn.dot(an) > 0.0:
                out_ok += 1
        if "COLOR_0" in attrs:
            cacc = doc["accessors"][attrs["COLOR_0"]]
            cbv = doc["bufferViews"][cacc["bufferView"]]
            cs = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            comps = 4 if cacc["type"] == "VEC4" else 3
            ctype = cacc["componentType"]
            fmt, div, bsz = {5123: ("H", 65535.0, 2), 5126: ("f", 1.0, 4), 5121: ("B", 255.0, 1)}[ctype]
            stride = cbv.get("byteStride", comps * bsz)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{comps}{fmt}", blob, cs + i * stride)
                lr, lg, lb = vals[0] / div, vals[1] / div, vals[2] / div
                lin_min = min(lin_min, lr, lg, lb)
                sr, sg, sb = lr ** (1.0 / 2.2), lg ** (1.0 / 2.2), lb ** (1.0 / 2.2)
                lum = srgb_luma((sr, sg, sb))
                luma_min, luma_max = min(luma_min, lum), max(luma_max, lum)
        total_tris += len(idx) // 3

    height_m = maxs[1]
    footprint_m = max_r * 2.0
    textures = [img.get("uri", "") for img in doc.get("images", [])]
    stats = dict(
        id=ASSET_ID,
        triangles=total_tris,
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        height_m=round(height_m, 3),
        footprint_m=round(footprint_m, 3),
        srgb_luma=[round(luma_min, 3), round(luma_max, 3)],
        linear_min=round(lin_min, 3),
        has_c0=has_c0,
        has_c1=has_c1,
        normals_ok=f"{out_ok}/{out_tot}",
        textures=textures,
        alpha=[mat.get("alphaMode", "OPAQUE") for mat in doc.get("materials", [])],
    )
    print(
        f"  {ASSET_ID}: tris={total_tris} height={stats['height_m']}m "
        f"ymin={stats['aabb_min_m'][1]}m footprint={stats['footprint_m']}m "
        f"srgb_luma={stats['srgb_luma']} lin_min={stats['linear_min']} "
        f"normals={stats['normals_ok']} textures={textures}"
    )
    assert has_c0 and not has_c1, f"{path}: COLOR_0={has_c0}, COLOR_1={has_c1}"
    assert lin_min >= 0.27, f"{path}: linear COLOR_0 {lin_min:.3f} < 0.27"
    assert 0.55 <= luma_min, f"{path}: srgb_luma min {luma_min:.3f} < 0.55"
    assert abs(mins[1] - BURIED_Z) <= 0.02, f"{path}: y_min={mins[1]} != {BURIED_Z}"
    assert 80 <= total_tris <= 450, f"{path}: tris {total_tris} outside 80-450"
    assert 0.84 <= height_m <= 0.98, f"{path}: height {height_m:.3f} off 0.92"
    assert 0.74 <= footprint_m <= 0.92, f"{path}: footprint {footprint_m:.3f} off 0.85"
    assert out_ok == out_tot, f"{path}: outward normals {out_ok}/{out_tot}"
    for uri in textures:
        assert uri == f"../textures/{MARRAM_TEX}", f"unexpected texture uri: {uri}"
    for mode in stats["alpha"]:
        assert mode == "OPAQUE", f"{path}: alphaMode {mode}"
    return stats


def export_asset(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_viewport = False
    obj.hide_render = False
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
    assert ret == {"FINISHED"}, f"glTF export failed for {ASSET_ID}"

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = f"../textures/{MARRAM_TEX}"
        img["name"] = MARRAM_TEX
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.88
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        mat["name"] = "Foliage_Marram"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return inspect_gltf(path)


# ---------------------------------------------------------------------------
# Previews
# ---------------------------------------------------------------------------


def _flat_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if alpha < 1.0 and hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    return mat


def _clear_prev() -> None:
    for ob in list(bpy.data.objects):
        if ob.name.startswith("_prev_"):
            bpy.data.objects.remove(ob, do_unlink=True)


def _place_copy(src: bpy.types.Object, name: str, loc: tuple[float, float, float], rot_z: float = 0.0) -> None:
    dup = src.copy()
    dup.data = src.data
    dup.name = name
    dup.location = loc
    dup.rotation_euler = (0.0, 0.0, rot_z)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)


def _render_frame(out_path: str, cam: bpy.types.Object, rx: int, ry: int) -> None:
    scene = bpy.context.scene
    scene.camera = cam
    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    world = scene.world or bpy.data.worlds.new("DuneGrassPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.62, 0.76, 0.84, 1.0)
        bg.inputs[1].default_value = 0.86
    bpy.context.view_layer.update()
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
            bpy.ops.render.render(write_still=True)
            print(f"wrote {out_path} ({eng})")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"all render engines failed for {out_path}")


def render_previews(grass_obj: bpy.types.Object) -> tuple[str, str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    grass_obj.hide_render = True

    sand = _flat_mat("_prev_sand", (0.78, 0.68, 0.48, 1.0))
    rider = _flat_mat("_prev_rider", (0.95, 0.34, 0.08, 1.0))
    glass = _flat_mat("_prev_datum", (0.42, 0.58, 0.40, 1.0), alpha=0.34)
    ang35 = math.radians(35.0)

    turntable_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_turntable.png")
    closeup_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_closeup.png")

    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-0.85, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.scale = (5.2, 3.6, 1.0)
    ground.data.materials.append(sand)

    for idx, (x, rz) in enumerate(((-2.35, 0.20), (-1.05, 2.20), (0.25, 4.30))):
        _place_copy(grass_obj, f"_prev_turn_{idx}", (x, 0.0, 0.0), rot_z=rz)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.045, depth=1.8, location=(-1.70, 0.0, 0.90))
    pole = bpy.context.active_object
    pole.name = "_prev_rider"
    pole.data.materials.append(rider)

    slope_x = 1.85
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(slope_x, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.name = "_prev_slope"
    slope.scale = (1.55, 1.35, 0.14)
    slope.rotation_euler = (0.0, ang35, 0.0)
    slope.location = (
        slope_x + math.sin(ang35) * 0.07,
        0.0,
        -math.cos(ang35) * 0.07,
    )
    slope.data.materials.append(sand)
    _place_copy(grass_obj, "_prev_turn_slope", (slope_x, 0.0, 0.0), rot_z=0.55)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.1
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(48.0), math.radians(12.0), math.radians(-30.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 6.1
    cam.data.clip_end = 40.0
    target = Vector((-0.20, 0.0, 0.38))
    cam.location = Vector((-0.20, -7.8, 1.45))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(turntable_path, cam, 1600, 720)

    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(-0.70, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_prev_ground"
    ground.scale = (2.8, 3.2, 1.0)
    ground.data.materials.append(sand)

    _place_copy(grass_obj, "_prev_close_a", (-0.85, 0.0, 0.0), rot_z=0.40)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.04, depth=1.8, location=(-0.18, 0.10, 0.90))
    pole = bpy.context.active_object
    pole.name = "_prev_rider"
    pole.data.materials.append(rider)

    slope_x = 0.95
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(slope_x, 0.0, 0.0))
    slope = bpy.context.active_object
    slope.name = "_prev_slope"
    slope.scale = (1.45, 1.25, 0.14)
    slope.rotation_euler = (0.0, ang35, 0.0)
    slope.location = (
        slope_x + math.sin(ang35) * 0.07,
        0.0,
        -math.cos(ang35) * 0.07,
    )
    slope.data.materials.append(sand)
    _place_copy(grass_obj, "_prev_close_b", (slope_x, 0.0, 0.0), rot_z=2.50)

    bpy.ops.mesh.primitive_plane_add(size=1.15, location=(-0.85, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_prev_datum"
    datum.data.materials.append(glass)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.96, 0.86)
    sun.rotation_euler = (math.radians(50.0), math.radians(10.0), math.radians(-26.0))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 50.0
    cam.data.clip_end = 40.0
    target = Vector((0.05, 0.0, 0.36))
    cam.location = Vector((0.05, -3.55, 1.22))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    _render_frame(closeup_path, cam, 1500, 860)

    return turntable_path, closeup_path


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex_path = generate_marram_texture()
    mat = make_marram_mat(tex_path)
    obj = build_dune_grass(mat)
    stats = export_asset(obj)
    turntable_path, closeup_path = render_previews(obj)
    print(f"DONE FINAL {ASSET_ID}: {json.dumps(stats)}")
    print(f"PREVIEWS: {turntable_path}, {closeup_path}")


if __name__ == "__main__":
    main()
