# SPDX-License-Identifier: CC0-1.0
"""Stage 2 stylized roadside cheering fans for Penguin Pass (Blender 5.3).

Imports `tools/models/pp_fans_base.py` and builds 10 distinct, naturally
proportioned roadside spectator glTF assets in
`godot/assets/penguin-pass/models/`:
  1. `pp_fan_alpine`          (~1.74 m) pine puffer vest, cream sweater, scarf, beard, gold beanie, brass cowbell
  2. `pp_fan_jersey`          (~1.77 m) ember cycling jersey, shorts, sunglasses, cycling cap, waving pennant
  3. `pp_fan_hiker`           (~1.65 m) glacier-teal windbreaker, ergonomic ochre daypack, flowing ponytail
  4. `pp_fan_winter`          (~1.79 m) crimson parka, shearling collar, alpine bobble hat, cheer sign
  5. `pp_fan_casual`          (~1.67 m) ochre cardigan, cream collar, dark bob, curved wide-brim sun hat
  6. `pp_fan_photographer`    (~1.75 m) olive field vest, rolled Henley, auburn fringe, telephoto DSLR on chest
  7. `pp_fan_villager`        (~1.60 m) burgundy cardigan, navy midi skirt, silver bun, round glasses
  8. `pp_fan_kid`             (~1.44 m) sky-blue hoodie with draped hood, curly hair, oversized #1 foam hand
  9. `pp_fan_cyclist_offbike` (~1.69 m) mint club gilet, road helmet, blonde ponytail, team bidon bottle
 10. `pp_fan_tourist`         (~1.73 m) terracotta summer shirt, crossbody bag, bucket hat, wooden rattle clapper

Also updates `godot/assets/manifests/cast.json` (`kind: "crowd"`, 5 rigid parts) and
renders studio verification sheets under `tools/models/previews/`.

Run via:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fans.py"
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

import pp_fans_base as base

# ---------------------------------------------------------------------------
# Watertight smooth & hard-surface accessory geometry helpers
# ---------------------------------------------------------------------------


def _color_const(rgb: tuple[float, float, float], ao: float = 0.97, min_lum: float = 0.185):
    return lambda p, n: base.shade_travel_poster(rgb, n, ao=ao, min_lum=min_lum)


def add_oriented_box(
    bm: bmesh.types.BMesh,
    center: Vector | tuple[float, float, float],
    size: tuple[float, float, float],
    color_fn,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    bevel: float = 0.0,
    smooth: bool = False,
) -> None:
    """Watertight outward-wound box (optionally chamfered along Z; flat-shaded by default for crisp props)."""
    c = Vector(center)
    sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    rot = Euler(rot_euler, "XYZ").to_matrix()

    def _rect(z: float, bx: float, by: float) -> list[Vector]:
        corners = [
            Vector((-bx, -by, z)),
            Vector((bx, -by, z)),
            Vector((bx, by, z)),
            Vector((-bx, by, z)),
        ]
        return [c + rot @ pt for pt in corners]

    if bevel > 0.0 and bevel < min(sx, sy, sz) * 0.9:
        rings = [
            _rect(-sz, sx - bevel, sy - bevel),
            _rect(-sz + bevel, sx, sy),
            _rect(sz - bevel, sx, sy),
            _rect(sz, sx - bevel, sy - bevel),
        ]
    else:
        rings = [_rect(-sz, sx, sy), _rect(sz, sx, sy)]

    base.add_faceted_loft(bm, rings, color_fn, start_tip=None, end_tip=None, smooth=smooth)


def add_torus_ring(
    bm: bmesh.types.BMesh,
    center: Vector | tuple[float, float, float],
    major_rx: float,
    major_ry: float,
    tube_r: float,
    color_fn,
    major_segs: int = 24,
    minor_segs: int = 10,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    tube_rz: float | None = None,
    smooth: bool = True,
) -> None:
    """Watertight outward-wound closed smooth torus ring (for hat cuffs, scarves, collars, bands)."""
    uv_layer, col_layer = base._ensure_layers(bm)
    c = Vector(center)
    rot = Euler(rot_euler, "XYZ").to_matrix()
    rz = tube_rz if tube_rz is not None else tube_r

    ring_verts: list[list[bmesh.types.BMVert]] = []
    ring_centers: list[Vector] = []
    for i in range(major_segs):
        theta = 2.0 * math.pi * i / major_segs
        ct, st = math.cos(theta), math.sin(theta)
        rc_local = Vector((major_rx * ct, major_ry * st, 0.0))
        rad_local = Vector((ct / max(major_rx, 1e-5), st / max(major_ry, 1e-5), 0.0)).normalized()
        up_local = Vector((0.0, 0.0, 1.0))

        ring_centers.append(c + rot @ rc_local)
        verts_i: list[bmesh.types.BMVert] = []
        for j in range(minor_segs):
            phi = 2.0 * math.pi * j / minor_segs
            cp, sp = math.cos(phi), math.sin(phi)
            pt_local = rc_local + rad_local * (tube_r * cp) + up_local * (rz * sp)
            verts_i.append(bm.verts.new(c + rot @ pt_local))
        ring_verts.append(verts_i)

    for i in range(major_segs):
        ni = (i + 1) % major_segs
        ca = ring_centers[i]
        cb = ring_centers[ni]
        mid_c = (ca + cb) * 0.5
        for j in range(minor_segs):
            nj = (j + 1) % minor_segs
            quad = [ring_verts[i][j], ring_verts[ni][j], ring_verts[ni][nj], ring_verts[i][nj]]
            q_mid = (quad[0].co + quad[1].co + quad[2].co + quad[3].co) * 0.25
            base._add_face_outward(bm, uv_layer, col_layer, quad, q_mid - mid_c, color_fn, smooth=smooth)


def add_waist_hem(
    bm: bmesh.types.BMesh,
    pivot_z: float,
    stations: list[tuple[float, float, float, float]],
    color_fn,
    n_sides: int = 22,
    front_flat: float = 0.05,
    back_flat: float = 0.06,
    smooth: bool = True,
) -> None:
    """Watertight smooth lofted jacket/parka/cardigan hem overlapping the waist cleanly."""
    rx_u, ry_u = Vector((1, 0, 0)), Vector((0, 1, 0))
    rings = [
        base.make_ellipse_ring(
            Vector((0.0, y, wz - pivot_z)),
            rx_u,
            ry_u,
            rx,
            ry,
            n_sides,
            front_flat=front_flat,
            back_flat=back_flat,
            phase=math.pi / n_sides,
        )
        for wz, y, rx, ry in stations
    ]
    base.add_faceted_loft(bm, rings, color_fn, start_tip=None, end_tip=None, smooth=smooth)


def add_curved_cap_brim(
    bm: bmesh.types.BMesh,
    origin: Vector,
    rot_m: Matrix,
    hs: float,
    color_fn,
) -> None:
    """Watertight smooth curved crescent cycling casquette peak (+Y) using add_open_grid_shell."""
    n_c = 15
    n_r = 5
    outer_g: list[list[Vector]] = []
    inner_g: list[list[Vector]] = []
    for r in range(n_r):
        vr = r / (n_r - 1)
        ro: list[Vector] = []
        ri: list[Vector] = []
        for c in range(n_c):
            ut = -1.0 + 2.0 * (c / (n_c - 1))
            ang = ut * 1.08
            base_rx = 0.095 * hs
            base_ry = 0.104 * hs
            proj = (0.058 * hs) * vr * (max(0.0, math.cos(ut * math.pi * 0.5)) ** 0.72)
            x = math.sin(ang) * base_rx * (1.0 - 0.08 * vr)
            y = math.cos(ang) * base_ry + proj
            arch = 0.012 * hs * (1.0 - ut * ut) * vr
            dip = -0.009 * hs * (vr**1.2)
            z_top = 0.005 * hs + dip + arch
            thick = (0.007 - 0.0022 * vr) * hs
            ro.append(origin + rot_m @ Vector((x, y, z_top)))
            ri.append(origin + rot_m @ Vector((x, y, z_top - thick)))
        outer_g.append(ro)
        inner_g.append(ri)
    base.add_open_grid_shell(bm, outer_g, inner_g, color_fn, smooth=True)


def add_cap_center_stripe(
    bm: bmesh.types.BMesh,
    origin: Vector,
    rot_m: Matrix,
    hs: float,
    color_fn,
) -> None:
    """Flush continuous curved center racing-stripe ribbon hugging the cycling cap crown."""
    prof = [
        (0.002 * hs, 0.097 * hs, 0.109 * hs),
        (0.032 * hs, 0.096 * hs, 0.108 * hs),
        (0.064 * hs, 0.086 * hs, 0.096 * hs),
        (0.090 * hs, 0.064 * hs, 0.072 * hs),
        (0.106 * hs, 0.032 * hs, 0.036 * hs),
        (0.114 * hs, 0.004 * hs, 0.004 * hs),
    ]
    pts_along: list[tuple[float, float]] = [(ry, z) for z, _rx, ry in prof] + [
        (-ry, z) for z, _rx, ry in reversed(prof[:-1])
    ]
    half_w = 0.017 * hs
    outer_g: list[list[Vector]] = []
    inner_g: list[list[Vector]] = []
    n_c = 5
    for idx, (y_val, z_val) in enumerate(pts_along):
        if idx == 0:
            dy, dz = pts_along[1][0] - y_val, pts_along[1][1] - z_val
        elif idx == len(pts_along) - 1:
            dy, dz = y_val - pts_along[idx - 1][0], z_val - pts_along[idx - 1][1]
        else:
            dy, dz = pts_along[idx + 1][0] - pts_along[idx - 1][0], pts_along[idx + 1][1] - pts_along[idx - 1][1]
        ny, nz = dz, -dy
        nlen = max(1e-6, math.hypot(ny, nz))
        ny, nz = ny / nlen, nz / nlen
        ro: list[Vector] = []
        ri: list[Vector] = []
        for c in range(n_c):
            ut = -1.0 + 2.0 * (c / (n_c - 1))
            x_val = ut * half_w
            drop = -0.0020 * hs * (ut * ut)
            ro.append(origin + rot_m @ Vector((x_val, y_val + ny * (0.0022 * hs + drop), z_val + nz * (0.0022 * hs + drop))))
            ri.append(origin + rot_m @ Vector((x_val, y_val - ny * (0.0030 * hs), z_val - nz * (0.0030 * hs))))
        outer_g.append(ro)
        inner_g.append(ri)
    base.add_open_grid_shell(bm, outer_g, inner_g, color_fn, smooth=True)


def add_curved_sun_hat_brim(
    bm: bmesh.types.BMesh,
    origin: Vector,
    rot_m: Matrix,
    hs: float,
    color_fn,
    outer_rx: float = 0.214,
    outer_ry: float = 0.226,
    drop_z: float = 0.010,
    wave_amp: float = 0.007,
) -> None:
    """Watertight smooth gently undulating hat brim (used for wide sun hat & bucket hat)."""
    uv_layer, col_layer = base._ensure_layers(bm)
    n_c = 28
    n_r = 5
    r_inner_x, r_inner_y = 0.094 * hs, 0.105 * hs
    r_outer_x, r_outer_y = outer_rx * hs, outer_ry * hs

    top_rings: list[list[bmesh.types.BMVert]] = []
    bot_rings: list[list[bmesh.types.BMVert]] = []
    for r in range(n_r):
        vr = r / (n_r - 1)
        tr: list[bmesh.types.BMVert] = []
        br: list[bmesh.types.BMVert] = []
        rx = r_inner_x + (r_outer_x - r_inner_x) * vr
        ry = r_inner_y + (r_outer_y - r_inner_y) * vr
        base_z = 0.009 * hs * (1.0 - vr) - drop_z * hs * (vr**1.6)
        thick = (0.010 - 0.004 * vr) * hs
        for i in range(n_c):
            ang = 2.0 * math.pi * i / n_c
            ca, sa = math.cos(ang), math.sin(ang)
            wave = wave_amp * hs * (vr**1.5) * math.cos(2.0 * ang)
            tr.append(bm.verts.new(origin + rot_m @ Vector((rx * ca, ry * sa, base_z + wave))))
            br.append(bm.verts.new(origin + rot_m @ Vector((rx * ca, ry * sa, base_z + wave - thick))))
        top_rings.append(tr)
        bot_rings.append(br)

    up_dir = (rot_m @ Vector((0, 0, 1))).normalized()
    for r in range(n_r - 1):
        for i in range(n_c):
            ni = (i + 1) % n_c
            base._add_face_outward(
                bm, uv_layer, col_layer,
                [top_rings[r][i], top_rings[r + 1][i], top_rings[r + 1][ni], top_rings[r][ni]],
                up_dir, color_fn, smooth=True,
            )
            base._add_face_outward(
                bm, uv_layer, col_layer,
                [bot_rings[r][i], bot_rings[r][ni], bot_rings[r + 1][ni], bot_rings[r + 1][i]],
                -up_dir, color_fn, smooth=True,
            )
    for i in range(n_c):
        ni = (i + 1) % n_c
        out_quad = [top_rings[-1][i], bot_rings[-1][i], bot_rings[-1][ni], top_rings[-1][ni]]
        out_cen = (out_quad[0].co + out_quad[1].co + out_quad[2].co + out_quad[3].co) * 0.25
        base._add_face_outward(bm, uv_layer, col_layer, out_quad, out_cen - origin, color_fn, smooth=True)

        in_quad = [top_rings[0][i], top_rings[0][ni], bot_rings[0][ni], bot_rings[0][i]]
        in_cen = (in_quad[0].co + in_quad[1].co + in_quad[2].co + in_quad[3].co) * 0.25
        base._add_face_outward(bm, uv_layer, col_layer, in_quad, origin - in_cen, color_fn, smooth=True)


def add_ponytail(bm: bmesh.types.BMesh, hs: float, hair_fn, tie_fn, z_anchor: float = 0.195) -> None:
    """Silky smooth curved ponytail with soft scrunchie."""
    add_torus_ring(
        bm,
        (0.0, -0.100 * hs, z_anchor * hs),
        0.028 * hs,
        0.028 * hs,
        0.013 * hs,
        tie_fn,
        major_segs=18,
        minor_segs=10,
        rot_euler=(math.radians(72.0), 0.0, 0.0),
    )
    pt_stations = [
        (Vector((0.0, -0.100 * hs, z_anchor * hs)), 0.025 * hs, 0.025 * hs),
        (Vector((0.0, -0.144 * hs, (z_anchor + 0.002) * hs)), 0.038 * hs, 0.035 * hs),
        (Vector((0.0, -0.182 * hs, (z_anchor - 0.028) * hs)), 0.044 * hs, 0.040 * hs),
        (Vector((0.0, -0.200 * hs, (z_anchor - 0.078) * hs)), 0.042 * hs, 0.038 * hs),
        (Vector((0.0, -0.202 * hs, (z_anchor - 0.128) * hs)), 0.032 * hs, 0.030 * hs),
        (Vector((0.0, -0.192 * hs, (z_anchor - 0.168) * hs)), 0.019 * hs, 0.018 * hs),
        (Vector((0.0, -0.182 * hs, (z_anchor - 0.194) * hs)), 0.009 * hs, 0.009 * hs),
    ]
    pt_rings: list[list[Vector]] = []
    for idx, (pt, rx, ry) in enumerate(pt_stations):
        if idx == 0:
            fwd = (pt_stations[1][0] - pt).normalized()
        elif idx == len(pt_stations) - 1:
            fwd = (pt - pt_stations[idx - 1][0]).normalized()
        else:
            fwd = (pt_stations[idx + 1][0] - pt_stations[idx - 1][0]).normalized()
        u = Vector((1.0, 0.0, 0.0))
        v = fwd.cross(u).normalized()
        pt_rings.append(base.make_ellipse_ring(pt, u, v, rx, ry, 16))
    base.add_faceted_loft(
        bm,
        pt_rings,
        hair_fn,
        end_tip=Vector((0.0, -0.176 * hs, (z_anchor - 0.206) * hs)),
        smooth=True,
    )


# ---------------------------------------------------------------------------
# 1. pp_fan_alpine (puffer vest over cream sweater, scarf, beard, beanie, cowbell)
# ---------------------------------------------------------------------------


def build_fan_alpine(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.74,
        shoulder_w=0.45,
        hip_w=0.24,
        torso_depth=0.24,
        waist_taper=0.96,
        stance_spread=1.32,
        toe_out_deg=12.0,
        head_scale=1.07,
        jacket_flare=1.04,
        sleeve_style="long",
        sleeve_color=base.hex_srgb(0xE8E2D4),  # Warm cream knit sweater sleeves under pine puffer vest!
        hair_style="hat_tuck",
        beard=True,
        skin=base.hex_srgb(0xDDA986),
        pants=base.hex_srgb(0x3B404A),
        shoes=base.hex_srgb(0x6E4E37),
        socks=base.hex_srgb(0xE8E2D4),
        shirt_main=base.hex_srgb(0x365F43),
        shirt_trim=base.hex_srgb(0x2B4E37),
        eyes=base.hex_srgb(0x2A2D34),
        hair=base.hex_srgb(0x523B2B),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    jacket_fn = _color_const(base.hex_srgb(0x365F43), ao=0.98)
    jacket_dark_fn = _color_const(base.hex_srgb(0x2B4E37), ao=0.95)
    scarf_fn = _color_const(base.hex_srgb(0xE8E2D4), ao=0.99)
    scarf_stripe_fn = _color_const(base.hex_srgb(0xC9533B), ao=0.98)
    beanie_fn = _color_const(base.hex_srgb(0xE8B84B), ao=0.98)
    beanie_cuff_fn = _color_const(base.hex_srgb(0xD8A73B), ao=0.96)
    brass_fn = _color_const(base.hex_srgb(0xD6A542), ao=1.00)
    clapper_fn = _color_const(base.hex_srgb(0x3B332C), ao=0.90)
    leather_fn = _color_const(base.hex_srgb(0x6B472E), ao=0.94)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.820 * s, -0.004 * s, spec.hip_w * 0.77 * 1.04, spec.torso_depth * 0.54 * 1.04),
            (0.880 * s, -0.003 * s, spec.hip_w * 0.80 * 1.04, spec.torso_depth * 0.56 * 1.04),
            (0.950 * s, -0.002 * s, spec.hip_w * 0.74 * 1.04, spec.torso_depth * 0.52 * 1.04),
        ],
        jacket_fn,
    )
    for wz_q, y_q, rx_q, ry_q in [
        (0.975 * s, 0.000 * s, spec.hip_w * 0.75, spec.torso_depth * 0.50),
        (1.095 * s, 0.006 * s, spec.shoulder_w * 0.420, spec.torso_depth * 0.525),
        (1.215 * s, 0.011 * s, spec.shoulder_w * 0.450, spec.torso_depth * 0.530),
    ]:
        add_torus_ring(bm_torso, (0.0, y_q, wz_q - tz), rx_q, ry_q, 0.021 * s, jacket_fn, major_segs=22, minor_segs=10, tube_rz=0.025 * s)
    add_oriented_box(bm_torso, (0.0, spec.torso_depth * 0.53, 1.10 * s - tz), (0.022 * s, 0.018 * s, 0.45 * s), jacket_dark_fn, bevel=0.004 * s, smooth=True)
    # Plush cream knit scarf
    add_torus_ring(bm_torso, (0.0, 0.005 * s, 1.388 * s - tz), 0.104 * s, 0.100 * s, 0.036 * s, scarf_fn, major_segs=24, minor_segs=12, rot_euler=(math.radians(5.0), 0.0, 0.0), tube_rz=0.040 * s)

    def scarf_tail_color(p: Vector, n: Vector):
        wz = p.z + tz
        return scarf_stripe_fn(p, n) if 1.160 * s <= wz <= 1.195 * s else scarf_fn(p, n)

    tail_rings = [
        base.make_ellipse_ring(Vector((-0.052 * s, 0.118 * s, 1.375 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.036 * s, 0.017 * s, 14),
        base.make_ellipse_ring(Vector((-0.064 * s, 0.138 * s, 1.300 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.038 * s, 0.016 * s, 14),
        base.make_ellipse_ring(Vector((-0.070 * s, 0.142 * s, 1.230 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.038 * s, 0.015 * s, 14),
        base.make_ellipse_ring(Vector((-0.071 * s, 0.138 * s, 1.195 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.037 * s, 0.015 * s, 14),
        base.make_ellipse_ring(Vector((-0.072 * s, 0.134 * s, 1.160 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.036 * s, 0.014 * s, 14),
        base.make_ellipse_ring(Vector((-0.071 * s, 0.128 * s, 1.125 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.034 * s, 0.012 * s, 14),
    ]
    base.add_faceted_loft(bm_torso, tail_rings, scarf_tail_color, smooth=True)

    # Head: sun-gold knit beanie seated snugly over brow
    bm_head, _ = parts["Head"]
    tilt = math.radians(-12.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * hs, 0.204 * hs))
    add_torus_ring(bm_head, h_origin, 0.095 * hs, 0.106 * hs, 0.021 * hs, beanie_cuff_fn, major_segs=24, minor_segs=10, rot_euler=(tilt, 0.0, 0.0), tube_rz=0.025 * hs)
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))
    b_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.004 * hs), rx_u, ry_u, 0.098 * hs, 0.109 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.042 * hs), rx_u, ry_u, 0.096 * hs, 0.106 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.082 * hs), rx_u, ry_u, 0.084 * hs, 0.092 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.116 * hs), rx_u, ry_u, 0.060 * hs, 0.066 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.138 * hs), rx_u, ry_u, 0.028 * hs, 0.030 * hs, 24),
    ]
    base.add_faceted_loft(bm_head, b_rings, beanie_fn, end_tip=h_origin + uz * (0.148 * hs), smooth=True)

    # ArmR: brass Swiss cowbell
    bm_armr, _ = parts["ForearmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    add_oriented_box(bm_armr, grip + Vector((0.0, 0.005 * s, -0.025 * s)), (0.022 * s, 0.056 * s, 0.086 * s), leather_fn, bevel=0.005 * s, smooth=True)
    bell_top = grip + Vector((0.0, 0.015 * s, -0.065 * s))
    bell_dir = Vector((0.0, 0.18, -0.983)).normalized()
    bell_right = Vector((1.0, 0.0, 0.0))
    bell_fwd = bell_right.cross(bell_dir).normalized()

    def _bell_ring(dist: float, hx: float, hy: float) -> list[Vector]:
        cen = bell_top + bell_dir * dist
        return [
            cen + bell_right * (math.copysign(abs(math.cos(2 * math.pi * i / 16)) ** 0.72, math.cos(2 * math.pi * i / 16)) * hx)
            + bell_fwd * (math.copysign(abs(math.sin(2 * math.pi * i / 16)) ** 0.72, math.sin(2 * math.pi * i / 16)) * hy)
            for i in range(16)
        ]

    bell_rings = [
        _bell_ring(0.000, 0.032 * s, 0.021 * s),
        _bell_ring(0.022 * s, 0.043 * s, 0.029 * s),
        _bell_ring(0.080 * s, 0.056 * s, 0.039 * s),
        _bell_ring(0.132 * s, 0.066 * s, 0.045 * s),
        _bell_ring(0.152 * s, 0.072 * s, 0.049 * s),
    ]
    base.add_faceted_loft(bm_armr, bell_rings, brass_fn, smooth=True)
    base.add_faceted_sphere(bm_armr, bell_top + bell_dir * (0.140 * s), 0.048 * s, 0.030 * s, 0.018 * s, clapper_fn, subdivisions=2, smooth=True)
    base.add_faceted_sphere(bm_armr, bell_top + bell_dir * (0.162 * s), 0.019 * s, 0.019 * s, 0.019 * s, clapper_fn, subdivisions=2, smooth=True)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_alpine")
    notes = (
        "Naturally proportioned 5-part rigid cheering alpine fan (~1.74 m, facing glTF -Z, soles at Y = 0.0). "
        "Forest-pine quilted puffer vest over cream knit sweater, cream & red alpine scarf, trimmed beard, "
        "sun-gold knit beanie, charcoal trousers, tan boots, and brass Swiss cowbell in right hand. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 2. pp_fan_jersey (ember jersey, shorts, sunglasses, cycling cap, pennant)
# ---------------------------------------------------------------------------


def build_fan_jersey(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.77,
        shoulder_w=0.43,
        hip_w=0.22,
        torso_depth=0.215,
        waist_taper=0.84,
        stance_spread=1.34,
        toe_out_deg=11.0,
        head_scale=1.06,
        jacket_flare=0.96,
        shorts=True,
        sleeve_style="short",
        hair_style="hat_tuck",
        sunglasses=True,
        chest_stripe=True,
        skin=base.hex_srgb(0xCFA07E),
        pants=base.hex_srgb(0x2B3A54),
        shoes=base.hex_srgb(0x3B4352),
        socks=base.hex_srgb(0xEFEAE0),
        shirt_main=base.hex_srgb(0xDF6E38),
        shirt_trim=base.hex_srgb(0xEFEAE0),
        eyes=base.hex_srgb(0x2A2D34),
        hair=base.hex_srgb(0x3D2E26),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    ember_fn = _color_const(base.hex_srgb(0xDF6E38), ao=0.98)
    navy_fn = _color_const(base.hex_srgb(0x2B3A54), ao=0.96)
    wood_fn = _color_const(base.hex_srgb(0x8F6540), ao=0.96)
    gold_fn = _color_const(base.hex_srgb(0xFFD166), ao=1.00)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.840 * s, -0.004 * s, spec.hip_w * 0.69, spec.torso_depth * 0.47),
            (0.880 * s, -0.004 * s, spec.hip_w * 0.69, spec.torso_depth * 0.47),
            (0.930 * s, -0.003 * s, spec.hip_w * 0.62, spec.torso_depth * 0.44),
        ],
        ember_fn,
    )

    bm_head, _ = parts["Head"]
    cap_tilt = math.radians(-10.0)
    rot_m = Euler((cap_tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * hs, 0.194 * hs))
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))
    cap_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.000), rx_u, ry_u, 0.097 * hs, 0.109 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.032 * hs), rx_u, ry_u, 0.096 * hs, 0.108 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.064 * hs), rx_u, ry_u, 0.086 * hs, 0.096 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.090 * hs), rx_u, ry_u, 0.064 * hs, 0.072 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.106 * hs), rx_u, ry_u, 0.032 * hs, 0.036 * hs, 24),
    ]
    base.add_faceted_loft(bm_head, cap_rings, navy_fn, end_tip=h_origin + uz * (0.114 * hs), smooth=True)
    add_cap_center_stripe(bm_head, h_origin, rot_m, hs, ember_fn)
    base.add_faceted_sphere(bm_head, h_origin + uz * (0.116 * hs), 0.011 * hs, 0.011 * hs, 0.006 * hs, ember_fn, subdivisions=2, smooth=True)
    add_curved_cap_brim(bm_head, h_origin, rot_m, hs, navy_fn)

    bm_armr, _ = parts["ForearmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    p_butt = grip + Vector((0.0, 0.008 * s, 0.038 * s))
    p_tip = grip + Vector((0.0, 0.008 * s, -0.580 * s))
    base.add_capsule(bm_armr, p_butt, p_tip, 0.011 * s, 0.009 * s, segs=12, color_fn=wood_fn, smooth=True)
    base.add_faceted_sphere(bm_armr, p_tip + Vector((0.0, 0.0, -0.014 * s)), 0.015 * s, 0.015 * s, 0.015 * s, wood_fn, subdivisions=2, smooth=True)

    z_mid = grip.z - 0.420 * s

    def _pennant_color(p: Vector, n: Vector):
        return ember_fn(p, n) if abs(p.z - z_mid) < 0.030 * s else gold_fn(p, n)

    p_rings: list[list[Vector]] = []
    for i in range(9):
        t = i / 8.0
        dx = (0.005 + 0.390 * t) * s
        dy = (0.008 + 0.020 * math.sin(t * math.pi * 2.2)) * s
        hz = (0.136 * (1.0 - 0.94 * t)) * s
        hy = (0.0085 - 0.0045 * t) * s
        cen = Vector((grip.x + dx, grip.y + dy, z_mid))
        p_rings.append([
            cen + Vector((0.0, -hy, -hz)),
            cen + Vector((0.0, hy, -hz)),
            cen + Vector((0.0, hy * 1.05, -0.030 * s * (1.0 - 0.8 * t))),
            cen + Vector((0.0, hy * 1.05, 0.030 * s * (1.0 - 0.8 * t))),
            cen + Vector((0.0, hy, hz)),
            cen + Vector((0.0, -hy, hz)),
            cen + Vector((0.0, -hy * 1.05, 0.030 * s * (1.0 - 0.8 * t))),
            cen + Vector((0.0, -hy * 1.05, -0.030 * s * (1.0 - 0.8 * t))),
        ])
    base.add_faceted_loft(bm_armr, p_rings, _pennant_color, smooth=True)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_jersey")
    notes = (
        "Naturally proportioned 5-part rigid cheering cycling super-fan (~1.77 m, facing glTF -Z, soles at Y = 0.0). "
        "Athletic V-taper ember-orange cycling jersey with cream chest stripe, navy shorts, panoramic sunglasses, "
        "curved-brim navy & ember cycling cap, and waving sun-gold/ember pennant flag. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 3. pp_fan_hiker (glacier-teal windbreaker, ergonomic daypack, ponytail)
# ---------------------------------------------------------------------------


def build_fan_hiker(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.65,
        shoulder_w=0.37,
        hip_w=0.22,
        torso_depth=0.20,
        waist_taper=0.79,
        stance_spread=1.24,
        toe_out_deg=10.0,
        head_scale=1.08,
        jacket_flare=1.00,
        hair_style="ponytail_base",
        skin=base.hex_srgb(0xB47B58),
        pants=base.hex_srgb(0x646B4C),
        shoes=base.hex_srgb(0x38363B),
        socks=base.hex_srgb(0xE8E2D4),
        shirt_main=base.hex_srgb(0x347C8C),
        shirt_trim=base.hex_srgb(0x235663),
        eyes=base.hex_srgb(0x2A2D34),
        hair=base.hex_srgb(0x4C342A),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    teal_fn = _color_const(base.hex_srgb(0x347C8C), ao=0.98)
    dark_teal_fn = _color_const(base.hex_srgb(0x235663), ao=0.95)
    pack_fn = _color_const(base.hex_srgb(0xB87E42), ao=0.97)
    pack_flap_fn = _color_const(base.hex_srgb(0xA46E36), ao=0.96)
    strap_fn = _color_const(base.hex_srgb(0x4D3F35), ao=0.93)
    hair_fn = _color_const(base.hex_srgb(0x4C342A), ao=0.96)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.825 * s, -0.004 * s, spec.hip_w * 0.74, spec.torso_depth * 0.52),
            (0.875 * s, -0.004 * s, spec.hip_w * 0.75, spec.torso_depth * 0.53),
            (0.920 * s, -0.003 * s, spec.hip_w * 0.67, spec.torso_depth * 0.48),
        ],
        dark_teal_fn,
    )
    add_waist_hem(
        bm_torso,
        tz,
        [
            (1.365 * s, 0.004 * s, 0.095 * s, 0.092 * s),
            (1.408 * s, 0.004 * s, 0.085 * s, 0.084 * s),
            (1.442 * s, 0.002 * s, 0.074 * s, 0.074 * s),
        ],
        teal_fn,
        n_sides=20,
    )
    add_oriented_box(bm_torso, (0.0, spec.torso_depth * 0.54, 1.14 * s - tz), (0.020 * s, 0.016 * s, 0.46 * s), dark_teal_fn, bevel=0.004 * s, smooth=True)

    def _pack_ring(z_off: float, y_c: float, hx: float, hy: float, n: int = 18) -> list[Vector]:
        return [
            Vector((
                math.copysign(abs(math.cos(2 * math.pi * i / n)) ** 0.65, math.cos(2 * math.pi * i / n)) * hx,
                y_c + math.copysign(abs(math.sin(2 * math.pi * i / n)) ** 0.65, math.sin(2 * math.pi * i / n)) * hy,
                z_off,
            ))
            for i in range(n)
        ]

    pack_y = -(spec.torso_depth * 0.48 + 0.064 * s)
    pack_z = 1.140 * s - tz
    pack_rings = [
        _pack_ring(pack_z - 0.175 * s, pack_y + 0.006 * s, 0.095 * s, 0.048 * s),
        _pack_ring(pack_z - 0.140 * s, pack_y + 0.002 * s, 0.126 * s, 0.068 * s),
        _pack_ring(pack_z - 0.040 * s, pack_y - 0.004 * s, 0.130 * s, 0.072 * s),
        _pack_ring(pack_z + 0.080 * s, pack_y - 0.002 * s, 0.122 * s, 0.068 * s),
        _pack_ring(pack_z + 0.155 * s, pack_y + 0.006 * s, 0.104 * s, 0.055 * s),
    ]
    base.add_faceted_loft(bm_torso, pack_rings, pack_fn, start_tip=Vector((0, pack_y + 0.008 * s, pack_z - 0.190 * s)), end_tip=Vector((0, pack_y + 0.008 * s, pack_z + 0.175 * s)), smooth=True)
    lid_rings = [
        _pack_ring(pack_z + 0.115 * s, pack_y - 0.008 * s, 0.134 * s, 0.076 * s),
        _pack_ring(pack_z + 0.155 * s, pack_y - 0.005 * s, 0.130 * s, 0.074 * s),
        _pack_ring(pack_z + 0.188 * s, pack_y + 0.002 * s, 0.104 * s, 0.058 * s),
        _pack_ring(pack_z + 0.205 * s, pack_y + 0.006 * s, 0.064 * s, 0.036 * s),
    ]
    base.add_faceted_loft(bm_torso, lid_rings, pack_flap_fn, end_tip=Vector((0, pack_y + 0.006 * s, pack_z + 0.214 * s)), smooth=True)
    pouch_rings = [
        _pack_ring(pack_z - 0.135 * s, pack_y - 0.064 * s, 0.086 * s, 0.022 * s, n=16),
        _pack_ring(pack_z - 0.080 * s, pack_y - 0.072 * s, 0.100 * s, 0.028 * s, n=16),
        _pack_ring(pack_z - 0.025 * s, pack_y - 0.064 * s, 0.086 * s, 0.022 * s, n=16),
    ]
    base.add_faceted_loft(bm_torso, pouch_rings, pack_flap_fn, start_tip=Vector((0, pack_y - 0.062 * s, pack_z - 0.148 * s)), end_tip=Vector((0, pack_y - 0.062 * s, pack_z - 0.012 * s)), smooth=True)
    for side in (-1.0, 1.0):
        base.add_capsule(bm_torso, Vector((side * 0.055 * s, pack_y - 0.074 * s, pack_z + 0.145 * s)), Vector((side * 0.055 * s, pack_y - 0.076 * s, pack_z + 0.045 * s)), 0.011 * s, 0.010 * s, segs=8, color_fn=strap_fn, smooth=True)
        sx = side * 0.098 * s
        strap_pts = [
            Vector((sx, pack_y + 0.020 * s, 1.300 * s - tz)),
            Vector((sx, -0.040 * s, 1.350 * s - tz)),
            Vector((sx, 0.030 * s, 1.348 * s - tz)),
            Vector((sx * 1.02, spec.torso_depth * 0.50, 1.285 * s - tz)),
            Vector((sx * 1.03, spec.torso_depth * 0.55, 1.175 * s - tz)),
            Vector((sx * 1.01, spec.torso_depth * 0.50, 1.035 * s - tz)),
            Vector((sx * 0.98, 0.030 * s, 0.985 * s - tz)),
        ]
        st_rings: list[list[Vector]] = []
        for idx, pt in enumerate(strap_pts):
            fwd = (strap_pts[1] - pt).normalized() if idx == 0 else ((pt - strap_pts[idx - 1]).normalized() if idx == len(strap_pts) - 1 else (strap_pts[idx + 1] - strap_pts[idx - 1]).normalized())
            u = Vector((1.0, 0.0, 0.0))
            v = fwd.cross(u).normalized()
            st_rings.append(base.make_ellipse_ring(pt, u, v, 0.017 * s, 0.009 * s, 10))
        base.add_faceted_loft(bm_torso, st_rings, strap_fn, smooth=True)

    bm_head, _ = parts["Head"]
    add_ponytail(bm_head, hs, hair_fn, teal_fn, z_anchor=0.194)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_hiker")
    notes = (
        "Naturally proportioned 5-part rigid cheering alpine hiker spectator (~1.65 m, facing glTF -Z, soles at Y = 0.0). "
        "Slender glacier-teal windbreaker with high storm collar, contoured warm-ochre daypack with curved straps, "
        "olive trekking pants, hiking boots, and silky flowing ponytail. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 4. pp_fan_winter (crimson parka, shearling collar, bobble hat, cheer sign)
# ---------------------------------------------------------------------------


def build_fan_winter(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.79,
        shoulder_w=0.45,
        hip_w=0.245,
        torso_depth=0.245,
        waist_taper=0.98,
        stance_spread=1.32,
        toe_out_deg=11.0,
        head_scale=1.06,
        jacket_flare=1.10,
        hair_style="hat_tuck",
        skin=base.hex_srgb(0xE3B696),
        pants=base.hex_srgb(0x333A48),
        shoes=base.hex_srgb(0x4B3930),
        socks=base.hex_srgb(0xEAE4D6),
        shirt_main=base.hex_srgb(0xA94246),
        shirt_trim=base.hex_srgb(0x8B3438),
        eyes=base.hex_srgb(0x2A2D34),
        hair=base.hex_srgb(0x6B503B),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    parka_fn = _color_const(base.hex_srgb(0xA94246), ao=0.97)
    parka_dark_fn = _color_const(base.hex_srgb(0x8B3438), ao=0.95)
    fleece_fn = _color_const(base.hex_srgb(0xEAE4D6), ao=0.99)
    navy_rgb, cream_rgb, crimson_rgb = base.hex_srgb(0x2D4260), base.hex_srgb(0xEAE4D6), base.hex_srgb(0xA94246)
    navy_fn = _color_const(navy_rgb, ao=0.96)
    navy_cuff_fn = _color_const(base.hex_srgb(0x243650), ao=0.95)
    pom_fn = _color_const(base.hex_srgb(0xEDE7DB), ao=1.00)
    wood_fn = _color_const(base.hex_srgb(0x8F6540), ao=0.96)
    board_fn = _color_const(base.hex_srgb(0xEDE6D6), ao=0.99)
    gold_fn = _color_const(base.hex_srgb(0xE8B84B), ao=1.00)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.725 * s, -0.004 * s, spec.hip_w * 0.90 * 1.07, spec.torso_depth * 0.59 * 1.07),
            (0.805 * s, -0.004 * s, spec.hip_w * 0.85 * 1.07, spec.torso_depth * 0.57 * 1.07),
            (0.895 * s, -0.003 * s, spec.hip_w * 0.79 * 1.07, spec.torso_depth * 0.54 * 1.07),
            (0.975 * s, -0.001 * s, spec.hip_w * 0.72 * 1.07, spec.torso_depth * 0.50 * 1.07),
        ],
        parka_fn,
    )
    add_oriented_box(bm_torso, (0.0, spec.torso_depth * 0.56, 1.03 * s - tz), (0.036 * s, 0.020 * s, 0.56 * s), parka_dark_fn, bevel=0.006 * s, smooth=True)
    add_torus_ring(bm_torso, (0.0, 0.004 * s, 1.396 * s - tz), 0.112 * s, 0.106 * s, 0.041 * s, fleece_fn, major_segs=24, minor_segs=12, rot_euler=(math.radians(4.0), 0.0, 0.0), tube_rz=0.044 * s)

    bm_head, _ = parts["Head"]
    tilt = math.radians(-11.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * hs, 0.205 * hs))
    add_torus_ring(bm_head, h_origin, 0.097 * hs, 0.108 * hs, 0.023 * hs, navy_cuff_fn, major_segs=24, minor_segs=10, rot_euler=(tilt, 0.0, 0.0), tube_rz=0.027 * hs)
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))

    def bobble_color(p: Vector, n: Vector):
        dz = (p - h_origin).dot(uz)
        if 0.040 * hs <= dz <= 0.062 * hs:
            return base.shade_travel_poster(cream_rgb, n, ao=0.99)
        if 0.062 * hs < dz <= 0.080 * hs:
            return base.shade_travel_poster(crimson_rgb, n, ao=0.97)
        return base.shade_travel_poster(navy_rgb, n, ao=0.96)

    b_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.005 * hs), rx_u, ry_u, 0.098 * hs, 0.109 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.038 * hs), rx_u, ry_u, 0.096 * hs, 0.106 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.062 * hs), rx_u, ry_u, 0.092 * hs, 0.101 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.082 * hs), rx_u, ry_u, 0.084 * hs, 0.092 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.114 * hs), rx_u, ry_u, 0.062 * hs, 0.068 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.138 * hs), rx_u, ry_u, 0.028 * hs, 0.030 * hs, 24),
    ]
    base.add_faceted_loft(bm_head, b_rings, bobble_color, end_tip=h_origin + uz * (0.150 * hs), smooth=True)
    pom_c = h_origin + uz * (0.174 * hs)
    base.add_faceted_sphere(bm_head, pom_c, 0.036 * hs, 0.036 * hs, 0.036 * hs, pom_fn, subdivisions=2, smooth=True)
    for idx in range(7):
        ang = 2.0 * math.pi * idx / 7.0
        off = (rx_u * math.cos(ang) + ry_u * math.sin(ang)) * (0.016 * hs) + uz * (0.008 * hs * (1 if idx % 2 == 0 else -1))
        base.add_faceted_sphere(bm_head, pom_c + off, 0.023 * hs, 0.023 * hs, 0.023 * hs, pom_fn, subdivisions=1, smooth=True)
    base.add_faceted_sphere(bm_head, pom_c + uz * (0.017 * hs), 0.023 * hs, 0.023 * hs, 0.021 * hs, pom_fn, subdivisions=1, smooth=True)

    bm_armr, _ = parts["ForearmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    base.add_capsule(bm_armr, grip + Vector((0.0, 0.008 * s, 0.035 * s)), grip + Vector((0.0, 0.008 * s, -0.235 * s)), 0.013 * s, 0.012 * s, segs=12, color_fn=wood_fn, smooth=True)
    sign_c = grip + Vector((0.0, 0.008 * s, -0.355 * s))
    sign_w, sign_t, sign_h = 0.42 * s, 0.022 * s, 0.27 * s
    add_oriented_box(bm_armr, sign_c, (sign_w, sign_t, sign_h), board_fn, bevel=0.008 * s, smooth=False)
    for face_sgn in (-1.0, 1.0):
        fy = sign_c.y + face_sgn * (sign_t * 0.5 + 0.003 * s)
        add_oriented_box(bm_armr, (sign_c.x, fy, sign_c.z - sign_h * 0.34), (sign_w * 0.84, 0.008 * s, 0.032 * s), navy_fn, smooth=False)
        add_oriented_box(bm_armr, (sign_c.x, fy, sign_c.z + sign_h * 0.34), (sign_w * 0.84, 0.008 * s, 0.032 * s), navy_fn, smooth=False)
        for arm_sgn in (-1.0, 1.0):
            add_oriented_box(bm_armr, (sign_c.x + arm_sgn * 0.058 * s, fy, sign_c.z - 0.005 * s), (0.145 * s, 0.009 * s, 0.034 * s), gold_fn, rot_euler=(0.0, arm_sgn * math.radians(-24.0), 0.0), smooth=False)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_winter")
    notes = (
        "Naturally proportioned 5-part rigid cheering mountain-pass winter fan (~1.79 m, facing glTF -Z, soles at Y = 0.0). "
        "Crimson-berry mid-hip winter parka with plush cream shearling collar, alpine-stripe navy bobble hat, "
        "and crisp cardboard cheer sign with gold chevron. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 5. pp_fan_casual (ochre cardigan, cream collar, dark bob, wide-brim sun hat)
# ---------------------------------------------------------------------------


def build_fan_casual(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.67,
        shoulder_w=0.39,
        hip_w=0.23,
        torso_depth=0.21,
        waist_taper=0.83,
        stance_spread=1.22,
        toe_out_deg=10.0,
        head_scale=1.08,
        jacket_flare=1.02,
        hair_style="bob",
        skin=base.hex_srgb(0x7A503C),
        pants=base.hex_srgb(0x445C78),
        shoes=base.hex_srgb(0x5E4534),
        socks=base.hex_srgb(0xEFEAE0),
        shirt_main=base.hex_srgb(0xC98C36),
        shirt_trim=base.hex_srgb(0xA87228),
        eyes=base.hex_srgb(0x282422),
        hair=base.hex_srgb(0x322620),
        lips=base.hex_srgb(0x6E3E34),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    cardigan_fn = _color_const(base.hex_srgb(0xC98C36), ao=0.98)
    cardigan_trim_fn = _color_const(base.hex_srgb(0xA87228), ao=0.96)
    cream_fn = _color_const(base.hex_srgb(0xEFEAE0), ao=0.99)
    straw_fn = _color_const(base.hex_srgb(0xD8BC7A), ao=0.99)
    ribbon_fn = _color_const(base.hex_srgb(0x2D4260), ao=0.96)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.825 * s, -0.004 * s, spec.hip_w * 0.76 * 1.02, spec.torso_depth * 0.53 * 1.02),
            (0.880 * s, -0.004 * s, spec.hip_w * 0.77 * 1.02, spec.torso_depth * 0.54 * 1.02),
            (0.940 * s, -0.002 * s, spec.hip_w * 0.70 * 1.02, spec.torso_depth * 0.49 * 1.02),
        ],
        cardigan_fn,
    )
    add_oriented_box(bm_torso, (0.0, spec.torso_depth * 0.54, 1.06 * s - tz), (0.025 * s, 0.016 * s, 0.42 * s), cardigan_trim_fn, bevel=0.004 * s, smooth=True)
    add_torus_ring(bm_torso, (0.0, 0.005 * s, 1.388 * s - tz), 0.092 * s, 0.088 * s, 0.022 * s, cream_fn, major_segs=24, minor_segs=10, rot_euler=(math.radians(6.0), 0.0, 0.0), tube_rz=0.026 * s)
    v_rings = [
        base.make_ellipse_ring(Vector((0.0, spec.torso_depth * 0.535, 1.245 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.015 * s, 0.013 * s, 14),
        base.make_ellipse_ring(Vector((0.0, spec.torso_depth * 0.525, 1.325 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.044 * s, 0.017 * s, 14),
        base.make_ellipse_ring(Vector((0.0, spec.torso_depth * 0.470, 1.382 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.058 * s, 0.019 * s, 14),
    ]
    base.add_faceted_loft(bm_torso, v_rings, cream_fn, smooth=True)

    bm_head, _ = parts["Head"]
    tilt = math.radians(-12.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.010 * hs, 0.214 * hs))
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))
    add_curved_sun_hat_brim(bm_head, h_origin, rot_m, hs, straw_fn)
    crown_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.002 * hs), rx_u, ry_u, 0.102 * hs, 0.114 * hs, 28),
        base.make_ellipse_ring(h_origin + uz * (0.040 * hs), rx_u, ry_u, 0.098 * hs, 0.109 * hs, 28),
        base.make_ellipse_ring(h_origin + uz * (0.075 * hs), rx_u, ry_u, 0.088 * hs, 0.098 * hs, 28),
        base.make_ellipse_ring(h_origin + uz * (0.100 * hs), rx_u, ry_u, 0.068 * hs, 0.076 * hs, 28),
        base.make_ellipse_ring(h_origin + uz * (0.114 * hs), rx_u, ry_u, 0.036 * hs, 0.040 * hs, 28),
    ]
    base.add_faceted_loft(bm_head, crown_rings, straw_fn, end_tip=h_origin + uz * (0.120 * hs), smooth=True)
    add_torus_ring(bm_head, h_origin + uz * (0.020 * hs), 0.101 * hs, 0.112 * hs, 0.011 * hs, ribbon_fn, major_segs=28, minor_segs=10, rot_euler=(tilt, 0.0, 0.0), tube_rz=0.015 * hs)
    bow_c = h_origin + rx_u * (0.105 * hs) + ry_u * (-0.018 * hs) + uz * (0.020 * hs)
    base.add_faceted_sphere(bm_head, bow_c, 0.012 * hs, 0.015 * hs, 0.013 * hs, ribbon_fn, subdivisions=2, smooth=True)
    for dy_s in (-1.0, 1.0):
        base.add_faceted_sphere(bm_head, bow_c + ry_u * (dy_s * 0.022 * hs) + rx_u * (0.005 * hs), 0.009 * hs, 0.019 * hs, 0.013 * hs, ribbon_fn, subdivisions=2, rot_euler=(tilt, 0.0, dy_s * math.radians(16.0)), smooth=True)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_casual")
    notes = (
        "Naturally proportioned 5-part rigid cheering valley spectator (~1.67 m, facing glTF -Z, soles at Y = 0.0). "
        "Ochre-mustard cardigan with cream collar & V-neck, slate-denim jeans, dark curved bob, and "
        "gracefully waving wide-brim woven sun hat with navy ribbon & bow. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 6. pp_fan_photographer (NEW: olive field vest, rolled Henley, auburn fringe, DSLR)
# ---------------------------------------------------------------------------


def build_fan_photographer(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.75,
        shoulder_w=0.41,
        hip_w=0.22,
        torso_depth=0.21,
        waist_taper=0.86,
        stance_spread=1.35,
        toe_out_deg=12.0,
        head_scale=1.07,
        jacket_flare=1.02,
        sleeve_style="rolled",
        sleeve_color=base.hex_srgb(0x4E6478),  # Slate Henley sleeves rolled to forearm under olive vest
        hair_style="fringe",
        glasses=True,
        skin=base.hex_srgb(0xE6B99B),
        pants=base.hex_srgb(0x9E8B6E),
        shoes=base.hex_srgb(0x484440),
        socks=base.hex_srgb(0xE6E0D2),
        shirt_main=base.hex_srgb(0x5E6B47),  # Olive-sage utility vest
        shirt_trim=base.hex_srgb(0x4B5738),
        eyes=base.hex_srgb(0x2A2D34),
        hair=base.hex_srgb(0x8C472B),  # Warm auburn fringe
    )
    s = spec.height_m / 1.72
    parts = base.build_base_person(spec, mat)

    vest_fn = _color_const(base.hex_srgb(0x5E6B47), ao=0.97)
    vest_dark_fn = _color_const(base.hex_srgb(0x4B5738), ao=0.95)
    henley_fn = _color_const(base.hex_srgb(0x4E6478), ao=0.98)
    cam_body_fn = _color_const(base.hex_srgb(0x2A2D33), ao=0.93, min_lum=0.14)
    cam_metal_fn = _color_const(base.hex_srgb(0x6D7580), ao=0.98)
    lens_glass_fn = _color_const(base.hex_srgb(0x264866), ao=0.96, min_lum=0.16)
    strap_fn = _color_const(base.hex_srgb(0x3B342E), ao=0.94)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    # Utility field vest hem & pockets
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.835 * s, -0.004 * s, spec.hip_w * 0.77, spec.torso_depth * 0.54),
            (0.885 * s, -0.003 * s, spec.hip_w * 0.78, spec.torso_depth * 0.55),
            (0.945 * s, -0.001 * s, spec.hip_w * 0.72, spec.torso_depth * 0.51),
        ],
        vest_fn,
    )
    # Henley crew neck collar
    add_torus_ring(bm_torso, (0.0, 0.005 * s, 1.388 * s - tz), 0.082 * s, 0.080 * s, 0.018 * s, henley_fn, major_segs=22, minor_segs=10)
    # Two utility chest pockets
    for side in (-1.0, 1.0):
        add_oriented_box(
            bm_torso,
            (side * 0.088 * s, spec.torso_depth * 0.53, 1.01 * s - tz),
            (0.072 * s, 0.024 * s, 0.082 * s),
            vest_dark_fn,
            bevel=0.006 * s,
            smooth=True,
        )

    # Chunky telephoto DSLR camera slung on woven neck strap across chest (+Y)
    cam_c = Vector((0.0, spec.torso_depth * 0.58 + 0.040 * s, 1.135 * s - tz))
    # Camera body + pentaprism hump
    add_oriented_box(bm_torso, cam_c, (0.140 * s, 0.068 * s, 0.086 * s), cam_body_fn, bevel=0.010 * s, smooth=False)
    add_oriented_box(bm_torso, cam_c + Vector((0.0, 0.004 * s, 0.050 * s)), (0.056 * s, 0.054 * s, 0.032 * s), cam_body_fn, bevel=0.006 * s, smooth=False)
    # Telephoto lens barrel sticking forward (+Y) with silver zoom ring & blue-tinted glass front
    lens_rings = [
        base.make_ellipse_ring(cam_c + Vector((0.0, 0.030 * s, -0.004 * s)), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.035 * s, 0.035 * s, 18),
        base.make_ellipse_ring(cam_c + Vector((0.0, 0.085 * s, -0.004 * s)), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.037 * s, 0.037 * s, 18),
        base.make_ellipse_ring(cam_c + Vector((0.0, 0.132 * s, -0.004 * s)), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.040 * s, 0.040 * s, 18),
    ]
    base.add_faceted_loft(bm_torso, lens_rings, cam_body_fn, smooth=True)
    # Metallic focus ring & glossy blue lens element
    ring_rings = [
        base.make_ellipse_ring(cam_c + Vector((0.0, 0.088 * s, -0.004 * s)), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.041 * s, 0.041 * s, 18),
        base.make_ellipse_ring(cam_c + Vector((0.0, 0.104 * s, -0.004 * s)), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.041 * s, 0.041 * s, 18),
    ]
    base.add_faceted_loft(bm_torso, ring_rings, cam_metal_fn, smooth=True)
    base.add_faceted_sphere(bm_torso, cam_c + Vector((0.0, 0.130 * s, -0.004 * s)), 0.032 * s, 0.010 * s, 0.032 * s, lens_glass_fn, subdivisions=2, smooth=True)
    # Neck strap looping smoothly from camera lugs up around collar
    for side in (-1.0, 1.0):
        base.add_capsule(
            bm_torso,
            cam_c + Vector((side * 0.068 * s, -0.010 * s, 0.035 * s)),
            Vector((side * 0.072 * s, 0.058 * s, 1.375 * s - tz)),
            0.009 * s,
            0.008 * s,
            segs=8,
            color_fn=strap_fn,
            smooth=True,
        )

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_photographer")
    notes = (
        "Naturally proportioned 5-part rigid cheering roadside race photographer (~1.75 m, facing glTF -Z, soles at Y = 0.0). "
        "Olive-sage utility vest over rolled slate Henley sleeves, khaki chinos, auburn swept fringe, round spectacles, "
        "and telephoto DSLR camera slung across chest. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 7. pp_fan_villager (NEW: burgundy cardigan, navy midi skirt, silver bun, glasses)
# ---------------------------------------------------------------------------


def build_fan_villager(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.60,
        shoulder_w=0.38,
        hip_w=0.23,
        torso_depth=0.215,
        waist_taper=0.84,
        stance_spread=1.16,
        toe_out_deg=9.0,
        head_scale=1.10,
        jacket_flare=1.03,
        skirt=True,
        hair_style="bun",
        glasses=True,
        skin=base.hex_srgb(0xE2B598),
        pants=base.hex_srgb(0x2D3F5C),  # Flowing navy midi skirt
        shoes=base.hex_srgb(0x4E3830),
        socks=base.hex_srgb(0x3B404C),  # Dark warm tights below skirt
        shirt_main=base.hex_srgb(0x883848),  # Warm burgundy wool cardigan
        shirt_trim=base.hex_srgb(0x6E2B39),
        eyes=base.hex_srgb(0x2A2D34),
        hair=base.hex_srgb(0xB8B5B0),  # Warm silver-grey hair & cozy bun
    )
    s = spec.height_m / 1.72
    parts = base.build_base_person(spec, mat)

    cardigan_fn = _color_const(base.hex_srgb(0x883848), ao=0.98)
    shawl_fn = _color_const(base.hex_srgb(0xE8DFCE), ao=0.99)
    shawl_trim_fn = _color_const(base.hex_srgb(0xB86E42), ao=0.97)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.835 * s, -0.004 * s, spec.hip_w * 0.73, spec.torso_depth * 0.51),
            (0.885 * s, -0.004 * s, spec.hip_w * 0.72, spec.torso_depth * 0.50),
            (0.945 * s, -0.003 * s, spec.hip_w * 0.63, spec.torso_depth * 0.45),
        ],
        cardigan_fn,
    )
    # Cozy draped cream alpine wool shawl across shoulders & chest
    shawl_stations = [
        (1.240 * s, 0.012 * s, spec.shoulder_w * 0.50, spec.torso_depth * 0.56),
        (1.305 * s, 0.009 * s, spec.shoulder_w * 0.49, spec.torso_depth * 0.52),
        (1.365 * s, 0.005 * s, spec.shoulder_w * 0.41, spec.torso_depth * 0.43),
        (1.402 * s, 0.004 * s, 0.092 * s, 0.090 * s),
    ]

    def shawl_color(p: Vector, n: Vector):
        wz = p.z + tz
        return shawl_trim_fn(p, n) if wz < 1.268 * s else shawl_fn(p, n)

    add_waist_hem(bm_torso, tz, shawl_stations, shawl_color, n_sides=24)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_villager")
    notes = (
        "Naturally proportioned 5-part rigid cheering alpine villager (~1.60 m, facing glTF -Z, soles at Y = 0.0). "
        "Burgundy knit cardigan with draped cream & rust alpine wool shawl, navy midi skirt with dark tights, "
        "silver-grey hair in a cozy bun, and round wire-rim spectacles. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 8. pp_fan_kid (NEW: energetic youth in sky-blue hoodie, curls, #1 foam hand)
# ---------------------------------------------------------------------------


def build_fan_kid(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.44,
        shoulder_w=0.35,
        hip_w=0.20,
        torso_depth=0.185,
        waist_taper=0.92,
        stance_spread=1.36,
        toe_out_deg=13.0,
        head_scale=1.18,  # Natural youthful head-to-body ratio!
        jacket_flare=1.02,
        shorts=True,
        sleeve_style="short",
        hair_style="hat_tuck",
        chest_stripe=True,
        skin=base.hex_srgb(0xC58C68),
        pants=base.hex_srgb(0xD29B3C),  # Warm mustard shorts
        shoes=base.hex_srgb(0xD94E3B),  # Bright coral sneakers
        socks=base.hex_srgb(0xF0ECE2),
        shirt_main=base.hex_srgb(0x3D85B8),  # Bright sky-blue summer graphic tee
        shirt_trim=base.hex_srgb(0xF0E6CC),
        eyes=base.hex_srgb(0x282422),
        hair=base.hex_srgb(0x32241C),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    tee_fn = _color_const(base.hex_srgb(0x3D85B8), ao=0.98)
    cap_fn = _color_const(base.hex_srgb(0xD94E3B), ao=0.98)
    cap_brim_fn = _color_const(base.hex_srgb(0x2A3F5F), ao=0.96)
    foam_fn = _color_const(base.hex_srgb(0xF0B840), ao=1.00)
    foam_stripe_fn = _color_const(base.hex_srgb(0x2A3F5F), ao=0.96)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.840 * s, -0.004 * s, spec.hip_w * 0.76, spec.torso_depth * 0.52),
            (0.895 * s, -0.003 * s, spec.hip_w * 0.77, spec.torso_depth * 0.53),
            (0.955 * s, -0.001 * s, spec.hip_w * 0.71, spec.torso_depth * 0.49),
        ],
        tee_fn,
    )

    # Head: cheerful red & navy baseball cap with curved visor + curly hair tufts peeking out back
    bm_head, _ = parts["Head"]
    tilt = math.radians(-10.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.006 * hs, 0.200 * hs))
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))
    cap_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.000 * hs), rx_u, ry_u, 0.097 * hs, 0.106 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.036 * hs), rx_u, ry_u, 0.095 * hs, 0.104 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.070 * hs), rx_u, ry_u, 0.082 * hs, 0.089 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.094 * hs), rx_u, ry_u, 0.052 * hs, 0.056 * hs, 24),
    ]
    base.add_faceted_loft(bm_head, cap_rings, cap_fn, end_tip=h_origin + uz * (0.104 * hs), smooth=True)
    add_curved_cap_brim(bm_head, h_origin + uz * (0.005 * hs), rot_m, hs * 1.06, cap_brim_fn)
    base.add_faceted_sphere(bm_head, h_origin + uz * (0.106 * hs), 0.011 * hs, 0.011 * hs, 0.008 * hs, cap_brim_fn, subdivisions=1, smooth=True)

    # ForearmR: oversized cheerful sun-gold #1 foam cheer hand worn right over the fist!
    bm_armr, _ = parts["ForearmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    palm_c = grip + Vector((0.0, 0.006 * s, -0.095 * s))
    add_oriented_box(bm_armr, palm_c, (0.155 * s, 0.036 * s, 0.185 * s), foam_fn, bevel=0.016 * s, smooth=True)
    base.add_capsule(bm_armr, palm_c + Vector((-0.040 * s, 0.0, -0.080 * s)), palm_c + Vector((-0.040 * s, 0.0, -0.255 * s)), 0.025 * s, 0.021 * s, segs=12, color_fn=foam_fn, smooth=True)
    base.add_capsule(bm_armr, palm_c + Vector((-0.068 * s, 0.0, 0.025 * s)), palm_c + Vector((-0.115 * s, 0.0, -0.035 * s)), 0.022 * s, 0.019 * s, segs=10, color_fn=foam_fn, smooth=True)
    for face_sgn in (-1.0, 1.0):
        add_oriented_box(bm_armr, palm_c + Vector((0.010 * s, face_sgn * 0.020 * s, 0.005 * s)), (0.024 * s, 0.008 * s, 0.095 * s), foam_stripe_fn, smooth=False)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_kid")
    notes = (
        "Naturally proportioned 7-part articulated cheering youth fan (~1.44 m, facing glTF -Z, soles at Y = 0.0). "
        "Sky-blue graphic short-sleeve tee, red & navy baseball cap, mustard shorts, bright coral sneakers, "
        "and oversized sun-gold #1 foam cheer hand. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 9. pp_fan_cyclist_offbike (NEW: mint club gilet, helmet, blonde ponytail, bidon)
# ---------------------------------------------------------------------------


def build_fan_cyclist_offbike(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.69,
        shoulder_w=0.39,
        hip_w=0.22,
        torso_depth=0.205,
        waist_taper=0.80,
        stance_spread=1.30,
        toe_out_deg=11.0,
        head_scale=1.07,
        jacket_flare=0.98,
        sleeve_style="short",
        sleeve_color=base.hex_srgb(0xF0ECE2),  # Crisp white jersey sleeves under mint gilet
        hair_style="ponytail_base",
        skin=base.hex_srgb(0xE8BE9E),
        pants=base.hex_srgb(0x283244),  # Dark cycling bib tights
        shoes=base.hex_srgb(0xECE8DE),  # White cycling shoes
        socks=base.hex_srgb(0xF0ECE2),
        shirt_main=base.hex_srgb(0x4DA38F),  # Fresh alpine-mint club gilet
        shirt_trim=base.hex_srgb(0x283D58),
        eyes=base.hex_srgb(0x2A2D34),
        hair=base.hex_srgb(0xD4B06A),  # Warm blonde ponytail
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    mint_fn = _color_const(base.hex_srgb(0x4DA38F), ao=0.98)
    navy_fn = _color_const(base.hex_srgb(0x283D58), ao=0.96)
    white_fn = _color_const(base.hex_srgb(0xEFECE4), ao=0.99)
    helmet_fn = _color_const(base.hex_srgb(0xECE8E0), ao=0.99)
    hair_fn = _color_const(base.hex_srgb(0xD4B06A), ao=0.98)
    bidon_fn = _color_const(base.hex_srgb(0x3B82B8), ao=0.98)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.840 * s, -0.004 * s, spec.hip_w * 0.68, spec.torso_depth * 0.47),
            (0.885 * s, -0.003 * s, spec.hip_w * 0.68, spec.torso_depth * 0.47),
            (0.935 * s, -0.002 * s, spec.hip_w * 0.61, spec.torso_depth * 0.44),
        ],
        navy_fn,
    )
    # Crisp navy vertical zip down front of mint gilet
    add_oriented_box(bm_torso, (0.0, spec.torso_depth * 0.54, 1.13 * s - tz), (0.016 * s, 0.014 * s, 0.48 * s), navy_fn, bevel=0.003 * s, smooth=True)

    # Head: sleek road cycling helmet + blonde ponytail peeking out the rear retention cradle
    bm_head, _ = parts["Head"]
    tilt = math.radians(-8.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.006 * hs, 0.194 * hs))
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))
    helm_rings = [
        base.make_ellipse_ring(h_origin + uz * (-0.002 * hs) + ry_u * (0.006 * hs), rx_u, ry_u, 0.104 * hs, 0.122 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.030 * hs) + ry_u * (0.004 * hs), rx_u, ry_u, 0.108 * hs, 0.128 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.068 * hs) + ry_u * (-0.004 * hs), rx_u, ry_u, 0.096 * hs, 0.118 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.096 * hs) + ry_u * (-0.010 * hs), rx_u, ry_u, 0.070 * hs, 0.088 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.112 * hs) + ry_u * (-0.012 * hs), rx_u, ry_u, 0.034 * hs, 0.044 * hs, 24),
    ]
    base.add_faceted_loft(bm_head, helm_rings, helmet_fn, end_tip=h_origin + uz * (0.120 * hs) + ry_u * (-0.012 * hs), smooth=True)
    # Mint aero racing stripe along helmet crown
    add_cap_center_stripe(bm_head, h_origin + uz * (0.004 * hs), rot_m, hs * 1.07, mint_fn)
    # Blonde ponytail sweeping cleanly out the back below the helmet
    add_ponytail(bm_head, hs, hair_fn, mint_fn, z_anchor=0.168)

    # ArmR: team cycling bidon (water bottle) held up to cheer / offer hand-up!
    bm_armr, _ = parts["ForearmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    b_rings = [
        base.make_ellipse_ring(grip + Vector((0.0, 0.008 * s, 0.070 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.037 * s, 0.037 * s, 18),
        base.make_ellipse_ring(grip + Vector((0.0, 0.008 * s, -0.045 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.038 * s, 0.038 * s, 18),
        base.make_ellipse_ring(grip + Vector((0.0, 0.008 * s, -0.075 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.032 * s, 0.032 * s, 18),
        base.make_ellipse_ring(grip + Vector((0.0, 0.008 * s, -0.105 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.036 * s, 0.036 * s, 18),
        base.make_ellipse_ring(grip + Vector((0.0, 0.008 * s, -0.135 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.035 * s, 0.035 * s, 18),
    ]

    def bidon_color(p: Vector, n: Vector):
        if p.z < grip.z - 0.102 * s:
            return white_fn(p, n)
        if grip.z - 0.025 * s < p.z < grip.z + 0.015 * s:
            return white_fn(p, n)
        return bidon_fn(p, n)

    base.add_faceted_loft(bm_armr, b_rings, bidon_color, smooth=True)
    # Drink nozzle tip
    base.add_capsule(bm_armr, grip + Vector((0.0, 0.008 * s, -0.135 * s)), grip + Vector((0.0, 0.008 * s, -0.165 * s)), 0.011 * s, 0.009 * s, segs=10, color_fn=navy_fn, smooth=True)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_cyclist_offbike")
    notes = (
        "Naturally proportioned 5-part rigid cheering off-bike club cyclist (~1.69 m, facing glTF -Z, soles at Y = 0.0). "
        "Alpine-mint club gilet over white jersey, dark cycling tights, road helmet with mint crown stripe, "
        "blonde ponytail, and team cycling bidon held in right hand. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 10. pp_fan_tourist (NEW: terracotta shirt, bucket hat, crossbody bag, wooden rattle)
# ---------------------------------------------------------------------------


def build_fan_tourist(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.73,
        shoulder_w=0.44,
        hip_w=0.24,
        torso_depth=0.235,
        waist_taper=0.95,
        stance_spread=1.34,
        toe_out_deg=13.0,
        head_scale=1.08,
        jacket_flare=1.04,
        shorts=True,
        sleeve_style="short",
        hair_style="hat_tuck",
        skin=base.hex_srgb(0x966348),
        pants=base.hex_srgb(0xC9B48A),  # Warm sand shorts
        shoes=base.hex_srgb(0x7A5C44),
        socks=base.hex_srgb(0xEFEAE0),
        shirt_main=base.hex_srgb(0xC96244),  # Warm terracotta resort shirt
        shirt_trim=base.hex_srgb(0xE8D8B8),
        eyes=base.hex_srgb(0x241E1C),
        hair=base.hex_srgb(0x2B211D),
        lips=base.hex_srgb(0x7A473C),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    shirt_fn = _color_const(base.hex_srgb(0xC96244), ao=0.98)
    cream_fn = _color_const(base.hex_srgb(0xEFE7D6), ao=0.99)
    bucket_fn = _color_const(base.hex_srgb(0xE6C260), ao=0.99)
    navy_fn = _color_const(base.hex_srgb(0x2C415E), ao=0.96)
    bag_fn = _color_const(base.hex_srgb(0x6D4A32), ao=0.95)
    wood_fn = _color_const(base.hex_srgb(0xC49456), ao=0.98)
    wood_dark_fn = _color_const(base.hex_srgb(0x8C5E34), ao=0.96)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.835 * s, -0.004 * s, spec.hip_w * 0.75, spec.torso_depth * 0.52),
            (0.890 * s, -0.003 * s, spec.hip_w * 0.76, spec.torso_depth * 0.53),
            (0.950 * s, -0.001 * s, spec.hip_w * 0.70, spec.torso_depth * 0.49),
        ],
        shirt_fn,
    )
    # Relaxed open summer shirt collar
    add_torus_ring(bm_torso, (0.0, 0.005 * s, 1.388 * s - tz), 0.095 * s, 0.090 * s, 0.020 * s, cream_fn, major_segs=22, minor_segs=10, rot_euler=(math.radians(8.0), 0.0, 0.0))
    # Tailored body-hugging leather crossbody sling strap (curves cleanly over right shoulder -> front chest -> left hip pouch -> back)
    sling_pts = [
        Vector((-0.175 * s, 0.025 * s, 0.945 * s - tz)),
        Vector((-0.105 * s, spec.torso_depth * 0.52, 1.035 * s - tz)),
        Vector((-0.015 * s, spec.torso_depth * 0.58, 1.165 * s - tz)),
        Vector((0.068 * s, spec.torso_depth * 0.54, 1.290 * s - tz)),
        Vector((0.108 * s, 0.020 * s, 1.360 * s - tz)),
        Vector((0.095 * s, -0.065 * s, 1.340 * s - tz)),
        Vector((0.025 * s, -spec.torso_depth * 0.52, 1.185 * s - tz)),
        Vector((-0.085 * s, -spec.torso_depth * 0.50, 1.035 * s - tz)),
        Vector((-0.175 * s, -0.015 * s, 0.945 * s - tz)),
    ]
    sl_rings: list[list[Vector]] = []
    for idx, pt in enumerate(sling_pts):
        fwd = (sling_pts[1] - pt).normalized() if idx == 0 else ((pt - sling_pts[idx - 1]).normalized() if idx == len(sling_pts) - 1 else (sling_pts[idx + 1] - sling_pts[idx - 1]).normalized())
        rad_out = Vector((pt.x, pt.y, 0.0))
        rad_out = rad_out.normalized() if rad_out.length > 1e-4 else Vector((0.0, 1.0, 0.0))
        u = fwd.cross(rad_out).normalized()
        v = u.cross(fwd).normalized()
        sl_rings.append(base.make_ellipse_ring(pt, u, v, 0.016 * s, 0.008 * s, 10))
    base.add_faceted_loft(bm_torso, sl_rings, bag_fn, smooth=True)
    add_oriented_box(bm_torso, (-0.185 * s, 0.010 * s, 0.905 * s - tz), (0.072 * s, 0.140 * s, 0.130 * s), bag_fn, rot_euler=(0.0, math.radians(-10.0), 0.0), bevel=0.016 * s, smooth=True)

    # Head: cheerful sun-gold & navy bucket hat with downward-sloped soft brim
    bm_head, _ = parts["Head"]
    tilt = math.radians(-10.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * hs, 0.204 * hs))
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))
    add_curved_sun_hat_brim(bm_head, h_origin, rot_m, hs, bucket_fn, outer_rx=0.148, outer_ry=0.158, drop_z=0.028, wave_amp=0.004)
    crown_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.002 * hs), rx_u, ry_u, 0.100 * hs, 0.112 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.044 * hs), rx_u, ry_u, 0.094 * hs, 0.104 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.084 * hs), rx_u, ry_u, 0.082 * hs, 0.090 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.096 * hs), rx_u, ry_u, 0.056 * hs, 0.062 * hs, 24),
    ]
    base.add_faceted_loft(bm_head, crown_rings, bucket_fn, end_tip=h_origin + uz * (0.102 * hs), smooth=True)
    add_torus_ring(bm_head, h_origin + uz * (0.022 * hs), 0.099 * hs, 0.110 * hs, 0.011 * hs, navy_fn, major_segs=24, minor_segs=10, rot_euler=(tilt, 0.0, 0.0), tube_rz=0.015 * hs)

    # ArmR: traditional wooden alpine ratchet / clapper noisemaker!
    bm_armr, _ = parts["ForearmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    base.add_capsule(bm_armr, grip + Vector((0.0, 0.008 * s, 0.030 * s)), grip + Vector((0.0, 0.008 * s, -0.155 * s)), 0.013 * s, 0.012 * s, segs=10, color_fn=wood_dark_fn, smooth=True)
    # Ratchet wheel hub + flat wooden soundboard paddle sticking out sideways (+X)
    base.add_faceted_sphere(bm_armr, grip + Vector((0.0, 0.008 * s, -0.165 * s)), 0.026 * s, 0.026 * s, 0.024 * s, wood_dark_fn, subdivisions=2, smooth=True)
    add_oriented_box(bm_armr, grip + Vector((0.085 * s, 0.008 * s, -0.165 * s)), (0.195 * s, 0.024 * s, 0.072 * s), wood_fn, bevel=0.006 * s, smooth=False)
    add_oriented_box(bm_armr, grip + Vector((0.125 * s, 0.008 * s, -0.165 * s)), (0.026 * s, 0.032 * s, 0.056 * s), navy_fn, smooth=False)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_tourist")
    notes = (
        "Naturally proportioned 5-part rigid cheering roadside tourist fan (~1.73 m, facing glTF -Z, soles at Y = 0.0). "
        "Terracotta summer shirt, sand shorts, leather crossbody sling bag, sun-gold & navy bucket hat, "
        "and wooden alpine ratchet noisemaker in right hand. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 11. pp_fan_nordic (Cold/Alpine: Fair-Isle wool sweater, earflap hat, camp mug)
# ---------------------------------------------------------------------------


def build_fan_nordic(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.76,
        shoulder_w=0.44,
        hip_w=0.24,
        torso_depth=0.23,
        waist_taper=0.92,
        stance_spread=1.32,
        toe_out_deg=12.0,
        head_scale=1.07,
        jacket_flare=1.04,
        sleeve_style="long",
        hair_style="hat_tuck",
        chest_stripe=True,
        skin=base.hex_srgb(0xE8C0A2),
        pants=base.hex_srgb(0x8C643C),  # Warm caramel corduroy trousers
        shoes=base.hex_srgb(0x4A3428),
        socks=base.hex_srgb(0xEFEAE0),
        shirt_main=base.hex_srgb(0x2B4464),  # Deep Nordic navy wool sweater
        shirt_trim=base.hex_srgb(0xEFE8D8),  # Cream Fair-Isle band & cuffs
        eyes=base.hex_srgb(0x2A3240),
        hair=base.hex_srgb(0xB88B54),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    navy_fn = _color_const(base.hex_srgb(0x2B4464), ao=0.98)
    cream_fn = _color_const(base.hex_srgb(0xEFE8D8), ao=0.99)
    rust_fn = _color_const(base.hex_srgb(0xC8523A), ao=0.98)
    mug_fn = _color_const(base.hex_srgb(0xD84C38), ao=0.99)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.835 * s, -0.004 * s, spec.hip_w * 0.77, spec.torso_depth * 0.53),
            (0.895 * s, -0.003 * s, spec.hip_w * 0.78, spec.torso_depth * 0.54),
            (0.955 * s, -0.001 * s, spec.hip_w * 0.72, spec.torso_depth * 0.50),
        ],
        navy_fn,
    )
    # Chunky turtleneck knit collar + rust Nordic accent stripe around upper chest
    add_torus_ring(bm_torso, (0.0, 0.004 * s, 1.392 * s - tz), 0.082 * s, 0.080 * s, 0.026 * s, cream_fn, major_segs=22, minor_segs=10, tube_rz=0.032 * s)
    add_torus_ring(bm_torso, (0.0, 0.011 * s, 1.245 * s - tz), spec.shoulder_w * 0.46, spec.torso_depth * 0.53, 0.012 * s, rust_fn, major_segs=24, minor_segs=8)

    # Head: cozy knit Nordic beanie with side earflaps and cream pom-pom
    bm_head, _ = parts["Head"]
    tilt = math.radians(-10.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * hs, 0.194 * hs))
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))
    add_torus_ring(bm_head, h_origin + uz * (0.008 * hs), 0.097 * hs, 0.106 * hs, 0.018 * hs, cream_fn, major_segs=24, minor_segs=10, rot_euler=(tilt, 0.0, 0.0))
    hat_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.012 * hs), rx_u, ry_u, 0.098 * hs, 0.107 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.056 * hs), rx_u, ry_u, 0.090 * hs, 0.099 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.098 * hs), rx_u, ry_u, 0.068 * hs, 0.074 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.128 * hs), rx_u, ry_u, 0.030 * hs, 0.033 * hs, 24),
    ]
    base.add_faceted_loft(bm_head, hat_rings, rust_fn, end_tip=h_origin + uz * (0.138 * hs), smooth=True)
    base.add_faceted_sphere(bm_head, h_origin + uz * (0.152 * hs), 0.030 * hs, 0.030 * hs, 0.028 * hs, cream_fn, subdivisions=2, smooth=True)
    for side in (-1.0, 1.0):
        base.add_capsule(
            bm_head,
            h_origin + rx_u * (side * 0.095 * hs) + uz * (0.002 * hs),
            h_origin + rx_u * (side * 0.092 * hs) + uz * (-0.075 * hs),
            0.022 * hs,
            0.015 * hs,
            segs=10,
            color_fn=rust_fn,
            smooth=True,
        )

    # ForearmR: warm red enameled alpine camp mug held upright in hand
    bm_armr, _ = parts["ForearmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    m_rings = [
        base.make_ellipse_ring(grip + Vector((0.0, 0.012 * s, 0.052 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.042 * s, 0.042 * s, 16),
        base.make_ellipse_ring(grip + Vector((0.0, 0.012 * s, -0.048 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.044 * s, 0.044 * s, 16),
    ]
    base.add_faceted_loft(bm_armr, m_rings, mug_fn, smooth=True)
    add_torus_ring(bm_armr, grip + Vector((0.0, 0.012 * s, -0.048 * s)), 0.044 * s, 0.044 * s, 0.006 * s, cream_fn, major_segs=18, minor_segs=8)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_nordic")
    notes = (
        "Naturally proportioned 7-part articulated cold-weather Nordic alpine fan (~1.76 m, facing glTF -Z, soles at Y = 0.0). "
        "Navy & cream wool sweater with rust Nordic chest band, caramel corduroys, earflap pom-pom beanie, and "
        "enameled camp mug. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 12. pp_fan_desert_local (Hot/Desert: linen camp shirt, bandana, straw canyon hat, cowbell)
# ---------------------------------------------------------------------------


def build_fan_desert_local(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.78,
        shoulder_w=0.44,
        hip_w=0.235,
        torso_depth=0.22,
        waist_taper=0.89,
        stance_spread=1.34,
        toe_out_deg=13.0,
        head_scale=1.07,
        jacket_flare=1.02,
        sleeve_style="rolled",
        hair_style="hat_tuck",
        beard=True,
        skin=base.hex_srgb(0xC2865E),
        pants=base.hex_srgb(0x4D6682),  # Sun-faded desert denim
        shoes=base.hex_srgb(0x7A4F30),  # Tan desert leather boots
        socks=base.hex_srgb(0xEFEAE0),
        shirt_main=base.hex_srgb(0xEFE4CC),  # Breezy cream sun-bleached linen camp shirt
        shirt_trim=base.hex_srgb(0xD8C6A4),
        eyes=base.hex_srgb(0x28221E),
        hair=base.hex_srgb(0x362820),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    linen_fn = _color_const(base.hex_srgb(0xEFE4CC), ao=0.98)
    bandana_fn = _color_const(base.hex_srgb(0xC85234), ao=0.98)
    leather_fn = _color_const(base.hex_srgb(0x6D4528), ao=0.95)
    straw_fn = _color_const(base.hex_srgb(0xDFC27D), ao=0.99)
    brass_fn = _color_const(base.hex_srgb(0xD8AC3C), ao=1.00)
    clapper_fn = _color_const(base.hex_srgb(0x4E4234), ao=0.90)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    # Leather belt & brass buckle at waist + terracotta bandana kerchief around collar
    add_torus_ring(bm_torso, (0.0, -0.002 * s, 0.875 * s - tz), spec.hip_w * 0.72, spec.torso_depth * 0.49, 0.015 * s, leather_fn, major_segs=24, minor_segs=8, tube_rz=0.022 * s)
    add_oriented_box(bm_torso, (0.0, spec.torso_depth * 0.51, 0.875 * s - tz), (0.048 * s, 0.018 * s, 0.036 * s), brass_fn, bevel=0.004 * s, smooth=False)
    add_torus_ring(bm_torso, (0.0, 0.006 * s, 1.385 * s - tz), 0.090 * s, 0.088 * s, 0.020 * s, bandana_fn, major_segs=24, minor_segs=10, rot_euler=(math.radians(10.0), 0.0, 0.0))
    # Triangular bandana knot hanging over chest
    b_rings = [
        base.make_ellipse_ring(Vector((0.0, spec.torso_depth * 0.50, 1.355 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.068 * s, 0.020 * s, 14),
        base.make_ellipse_ring(Vector((0.0, spec.torso_depth * 0.54, 1.295 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.044 * s, 0.018 * s, 14),
        base.make_ellipse_ring(Vector((0.0, spec.torso_depth * 0.54, 1.235 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.014 * s, 0.012 * s, 14),
    ]
    base.add_faceted_loft(bm_torso, b_rings, bandana_fn, end_tip=Vector((0.0, spec.torso_depth * 0.53, 1.215 * s - tz)), smooth=True)
    # Shirt chest pockets
    for side in (-1.0, 1.0):
        add_oriented_box(bm_torso, (side * 0.075 * s, spec.torso_depth * 0.53, 1.195 * s - tz), (0.068 * s, 0.016 * s, 0.074 * s), linen_fn, bevel=0.004 * s, smooth=True)

    # Head: wide-brim woven straw desert ranch / canyon hat with turned-up side curl & leather band
    bm_head, _ = parts["Head"]
    tilt = math.radians(-8.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * hs, 0.206 * hs))
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))
    add_curved_sun_hat_brim(bm_head, h_origin, rot_m, hs, straw_fn, outer_rx=0.195, outer_ry=0.205, drop_z=-0.016, wave_amp=0.014)
    crown_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.000 * hs), rx_u, ry_u, 0.100 * hs, 0.114 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.050 * hs), rx_u, ry_u, 0.092 * hs, 0.106 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.095 * hs), rx_u, ry_u, 0.076 * hs, 0.090 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.112 * hs), rx_u, ry_u, 0.048 * hs, 0.062 * hs, 24),
    ]
    base.add_faceted_loft(bm_head, crown_rings, straw_fn, end_tip=h_origin + uz * (0.116 * hs), smooth=True)
    add_torus_ring(bm_head, h_origin + uz * (0.018 * hs), 0.100 * hs, 0.112 * hs, 0.011 * hs, leather_fn, major_segs=24, minor_segs=8, rot_euler=(tilt, 0.0, 0.0), tube_rz=0.015 * hs)

    # ForearmR: brass roadside race cowbell!
    bm_armr, _ = parts["ForearmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    add_oriented_box(bm_armr, grip + Vector((0.0, 0.005 * s, -0.025 * s)), (0.022 * s, 0.056 * s, 0.086 * s), leather_fn, bevel=0.005 * s, smooth=True)
    bell_top = grip + Vector((0.0, 0.015 * s, -0.065 * s))
    bell_dir = Vector((0.0, 0.18, -0.983)).normalized()
    bell_right = Vector((1.0, 0.0, 0.0))
    bell_fwd = bell_right.cross(bell_dir).normalized()

    def _bell_ring(dist: float, hx: float, hy: float) -> list[Vector]:
        cen = bell_top + bell_dir * dist
        return [
            cen + bell_right * (math.copysign(abs(math.cos(2 * math.pi * i / 16)) ** 0.72, math.cos(2 * math.pi * i / 16)) * hx)
            + bell_fwd * (math.copysign(abs(math.sin(2 * math.pi * i / 16)) ** 0.72, math.sin(2 * math.pi * i / 16)) * hy)
            for i in range(16)
        ]

    bell_rings = [
        _bell_ring(0.000, 0.032 * s, 0.021 * s),
        _bell_ring(0.022 * s, 0.043 * s, 0.029 * s),
        _bell_ring(0.080 * s, 0.056 * s, 0.039 * s),
        _bell_ring(0.132 * s, 0.066 * s, 0.045 * s),
        _bell_ring(0.152 * s, 0.072 * s, 0.049 * s),
    ]
    base.add_faceted_loft(bm_armr, bell_rings, brass_fn, smooth=True)
    base.add_faceted_sphere(bm_armr, bell_top + bell_dir * (0.140 * s), 0.048 * s, 0.030 * s, 0.018 * s, clapper_fn, subdivisions=2, smooth=True)
    base.add_faceted_sphere(bm_armr, bell_top + bell_dir * (0.162 * s), 0.019 * s, 0.019 * s, 0.019 * s, clapper_fn, subdivisions=2, smooth=True)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_desert_local")
    notes = (
        "Naturally proportioned 7-part articulated desert local fan (~1.78 m, facing glTF -Z, soles at Y = 0.0). "
        "Rolled-sleeve cream linen camp shirt, terracotta bandana kerchief, leather belt, faded jeans, wide-brim "
        "woven straw canyon hat, and brass cowbell. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 13. pp_fan_summer_dress (Hot/Desert & Warm: turquoise sundress, sandals, sun hat)
# ---------------------------------------------------------------------------


def build_fan_summer_dress(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.66,
        shoulder_w=0.38,
        hip_w=0.23,
        torso_depth=0.20,
        waist_taper=0.79,
        stance_spread=1.22,
        toe_out_deg=11.0,
        head_scale=1.08,
        jacket_flare=1.00,
        skirt=True,
        sandals=True,
        sleeve_style="sleeveless",
        hair_style="bob",
        skin=base.hex_srgb(0xB87A56),
        pants=base.hex_srgb(0x2E8C8E),  # Flowing turquoise summer sundress skirt
        shoes=base.hex_srgb(0x7E5236),  # Warm tan leather summer sandals
        socks=base.hex_srgb(0xB87A56),
        shirt_main=base.hex_srgb(0x2E8C8E),  # Matching turquoise sleeveless sundress bodice
        shirt_trim=base.hex_srgb(0xE8B244),  # Warm saffron waist sash & neckline trim
        eyes=base.hex_srgb(0x241E1C),
        hair=base.hex_srgb(0x2B201B),
        lips=base.hex_srgb(0x8C483E),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    saffron_fn = _color_const(base.hex_srgb(0xE8B244), ao=0.99)
    coral_fn = _color_const(base.hex_srgb(0xD95A42), ao=0.98)
    straw_fn = _color_const(base.hex_srgb(0xE4CA86), ao=0.99)

    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    # Bright woven saffron waist sash + tie bow on side
    add_torus_ring(bm_torso, (0.0, -0.002 * s, 0.905 * s - tz), spec.hip_w * 0.72, spec.torso_depth * 0.49, 0.018 * s, saffron_fn, major_segs=24, minor_segs=10, tube_rz=0.026 * s)
    base.add_faceted_sphere(bm_torso, Vector((-spec.hip_w * 0.72, 0.025 * s, 0.905 * s - tz)), 0.024 * s, 0.022 * s, 0.020 * s, coral_fn, subdivisions=2, smooth=True)

    # Head: breezy wide-brim woven sun hat with coral ribbon
    bm_head, _ = parts["Head"]
    tilt = math.radians(-13.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.010 * hs, 0.214 * hs))
    rx_u, ry_u, uz = rot_m @ Vector((1, 0, 0)), rot_m @ Vector((0, 1, 0)), rot_m @ Vector((0, 0, 1))
    add_curved_sun_hat_brim(bm_head, h_origin, rot_m, hs, straw_fn, outer_rx=0.188, outer_ry=0.192, drop_z=0.018, wave_amp=0.012)
    crown_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.002 * hs), rx_u, ry_u, 0.100 * hs, 0.112 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.044 * hs), rx_u, ry_u, 0.094 * hs, 0.105 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.082 * hs), rx_u, ry_u, 0.078 * hs, 0.086 * hs, 24),
        base.make_ellipse_ring(h_origin + uz * (0.106 * hs), rx_u, ry_u, 0.042 * hs, 0.048 * hs, 24),
    ]
    base.add_faceted_loft(bm_head, crown_rings, straw_fn, end_tip=h_origin + uz * (0.112 * hs), smooth=True)
    add_torus_ring(bm_head, h_origin + uz * (0.020 * hs), 0.100 * hs, 0.110 * hs, 0.011 * hs, coral_fn, major_segs=24, minor_segs=10, rot_euler=(tilt, 0.0, 0.0), tube_rz=0.016 * hs)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_summer_dress")
    notes = (
        "Naturally proportioned 7-part articulated warm-weather sundress spectator (~1.66 m, facing glTF -Z, soles at Y = 0.0). "
        "Sleeveless turquoise sundress with saffron waist sash, leather sandals, dark wavy bob, and wide woven "
        "straw sun hat with coral ribbon. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# 14. pp_fan_summer_runner (Hot/Desert & Warm: sleeveless tank, shorts, visor, bottle)
# ---------------------------------------------------------------------------


def build_fan_summer_runner(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.74,
        shoulder_w=0.42,
        hip_w=0.22,
        torso_depth=0.21,
        waist_taper=0.84,
        stance_spread=1.34,
        toe_out_deg=11.0,
        head_scale=1.07,
        jacket_flare=0.98,
        shorts=True,
        sleeve_style="sleeveless",
        hair_style="ponytail_base",
        sunglasses=True,
        chest_stripe=True,
        skin=base.hex_srgb(0x88563E),
        pants=base.hex_srgb(0x2F3846),  # Charcoal athletic running shorts
        shoes=base.hex_srgb(0x3CA39E),  # Bright turquoise running sneakers
        socks=base.hex_srgb(0xF2EFE6),
        shirt_main=base.hex_srgb(0xE26442),  # Vibrant coral athletic racing singlet/tank
        shirt_trim=base.hex_srgb(0xF4EFE4),  # Crisp white athletic stripe
        eyes=base.hex_srgb(0x241E1C),
        hair=base.hex_srgb(0x241C18),
        lips=base.hex_srgb(0x6E3E34),
    )
    s = spec.height_m / 1.72
    hs = s * spec.head_scale
    parts = base.build_base_person(spec, mat)

    visor_fn = _color_const(base.hex_srgb(0xF4EFE4), ao=0.99)
    coral_fn = _color_const(base.hex_srgb(0xE26442), ao=0.98)
    hair_fn = _color_const(base.hex_srgb(0x241C18), ao=0.96)
    bottle_fn = _color_const(base.hex_srgb(0x3CA39E), ao=0.99)
    cap_fn = _color_const(base.hex_srgb(0x2F3846), ao=0.95)

    # Head: open-top athletic sun visor + dark ponytail out the back
    bm_head, _ = parts["Head"]
    tilt = math.radians(-8.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.004 * hs, 0.194 * hs))
    add_torus_ring(bm_head, h_origin + Vector((0.0, 0.0, 0.004 * hs)), 0.095 * hs, 0.104 * hs, 0.015 * hs, visor_fn, major_segs=24, minor_segs=8, rot_euler=(tilt, 0.0, 0.0), tube_rz=0.020 * hs)
    add_curved_cap_brim(bm_head, h_origin + Vector((0.0, 0.0, 0.002 * hs)), rot_m, hs * 1.06, visor_fn)
    add_ponytail(bm_head, hs, hair_fn, coral_fn, z_anchor=0.175)

    # ForearmR: bright teal sports water bottle held in hand
    bm_armr, _ = parts["ForearmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    b_rings = [
        base.make_ellipse_ring(grip + Vector((0.0, 0.008 * s, 0.068 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.036 * s, 0.036 * s, 16),
        base.make_ellipse_ring(grip + Vector((0.0, 0.008 * s, -0.048 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.037 * s, 0.037 * s, 16),
        base.make_ellipse_ring(grip + Vector((0.0, 0.008 * s, -0.088 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.031 * s, 0.031 * s, 16),
        base.make_ellipse_ring(grip + Vector((0.0, 0.008 * s, -0.125 * s)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.034 * s, 0.034 * s, 16),
    ]
    base.add_faceted_loft(bm_armr, b_rings, bottle_fn, smooth=True)
    base.add_capsule(bm_armr, grip + Vector((0.0, 0.008 * s, -0.125 * s)), grip + Vector((0.0, 0.008 * s, -0.158 * s)), 0.012 * s, 0.009 * s, segs=10, color_fn=cap_fn, smooth=True)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_summer_runner")
    notes = (
        "Naturally proportioned 7-part articulated warm-weather athletic spectator (~1.74 m, facing glTF -Z, soles at Y = 0.0). "
        "Sleeveless coral racing tank, charcoal shorts, white sport sun visor, cycling sunglasses, ponytail, "
        "turquoise sneakers, and sport water bottle. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# Main build, export, verify, manifest upsert, and studio preview renders
# ---------------------------------------------------------------------------


def main() -> int:
    base.clear_scene()
    tex_path = base.ensure_texture(force=False)
    mat = base.make_fan_material(tex_path)

    builders = [
        ("pp_fan_alpine", build_fan_alpine),
        ("pp_fan_jersey", build_fan_jersey),
        ("pp_fan_hiker", build_fan_hiker),
        ("pp_fan_winter", build_fan_winter),
        ("pp_fan_casual", build_fan_casual),
        ("pp_fan_photographer", build_fan_photographer),
        ("pp_fan_villager", build_fan_villager),
        ("pp_fan_kid", build_fan_kid),
        ("pp_fan_cyclist_offbike", build_fan_cyclist_offbike),
        ("pp_fan_tourist", build_fan_tourist),
        ("pp_fan_nordic", build_fan_nordic),
        ("pp_fan_desert_local", build_fan_desert_local),
        ("pp_fan_summer_dress", build_fan_summer_dress),
        ("pp_fan_summer_runner", build_fan_summer_runner),
    ]

    fan_objs: dict[str, list[bpy.types.Object]] = {}
    manifest_entries: list[dict] = []

    for asset_id, builder in builders:
        objs, notes = builder(mat)
        gltf_path = base.export_fan_gltf(objs, asset_id)
        info = base.verify_fan_gltf(gltf_path, asset_id, tri_range=(2500, 12500))
        fan_objs[asset_id] = objs

        manifest_entries.append(
            dict(
                id=asset_id,
                pack="penguin-pass",
                kind="crowd",
                path=f"res://assets/penguin-pass/models/{asset_id}.gltf",
                license="CC0-1.0",
                triangles=info["triangles"],
                height_m=info["height_m"],
                footprint_radius_m=info["footprint_radius_m"],
                origin_at_base=True,
                lift_m=0.0,
                up_axis="Y",
                scale="1 unit = 1 metre. 7 articulated rigid part nodes preserve joint pivot translations in glTF Y-up space.",
                material_count=info["material_count"],
                mesh_count=info["mesh_count"],
                alpha_cutout=False,
                vertex_color=True,
                vertex_color_use_as_albedo=False,
                aabb_min_m=info["aabb_min_m"],
                aabb_size_m=info["aabb_size_m"],
                surfaces=info["surfaces"],
                notes=notes,
            )
        )
        print(
            f"VERIFIED {asset_id}: tris={info['triangles']} h={info['height_m']:.3f}m "
            f"aabb={info['aabb_size_m']} c0=[{info['c0_min']:.3f}, {info['c0_max']:.3f}]"
        )
        for o in objs:
            o.hide_render = True

    base.upsert_manifest(manifest_entries)
    print(f"updated {base.MANIFEST_PATH} with {len(manifest_entries)} crowd entries")

    # 1. Hot/Desert vs Cold/Alpine climate showcase with natural bent-elbow cheering poses!
    cold_crew = [
        ("pp_fan_alpine", (-2.65, -0.30, 0.0), 160.0, {"Torso": (-4, 3, 6), "Head": (4, 0, -14), "UpperArmL": (28, -14, 0), "ForearmL": (78, 0, -12), "UpperArmR": (118, 20, 0), "ForearmR": (56, 0, 10)}),
        ("pp_fan_winter", (-1.75, -0.30, 0.0), 162.0, {"Torso": (-3, -2, 0), "Head": (3, 0, -8), "UpperArmL": (32, -16, 0), "ForearmL": (70, 0, -10), "UpperArmR": (128, 14, 0), "ForearmR": (36, 0, 8)}),
        ("pp_fan_nordic", (-0.85, -0.30, 0.0), 164.0, {"Torso": (-4, 2, -4), "Head": (4, 0, 10), "UpperArmL": (112, -22, 0), "ForearmL": (42, 0, -12), "UpperArmR": (52, 12, 0), "ForearmR": (64, 0, 10)}),
        ("pp_fan_villager", (-2.20, 0.65, 0.0), 165.0, {"Torso": (-3, 0, 0), "Head": (4, 0, -10), "UpperArmL": (34, -10, -12), "ForearmL": (92, 0, -28), "UpperArmR": (34, 10, 12), "ForearmR": (92, 0, 28)}),
        ("pp_fan_hiker", (-1.25, 0.65, 0.0), 160.0, {"Torso": (-5, 3, 4), "Head": (5, 0, 14), "UpperArmL": (126, -24, 0), "ForearmL": (38, 0, -14), "UpperArmR": (126, 24, 0), "ForearmR": (38, 0, 14)}),
    ]
    hot_crew = [
        ("pp_fan_desert_local", (0.55, -0.30, 0.0), 162.0, {"Torso": (-5, 3, 6), "Head": (4, 0, -12), "UpperArmL": (24, -12, 0), "ForearmL": (68, 0, -10), "UpperArmR": (120, 22, 0), "ForearmR": (58, 0, 10)}),
        ("pp_fan_summer_dress", (1.45, -0.30, 0.0), 166.0, {"Torso": (-4, -3, 0), "Head": (4, 0, 10), "UpperArmL": (36, -10, -12), "ForearmL": (94, 0, -30), "UpperArmR": (36, 10, 12), "ForearmR": (94, 0, 30)}),
        ("pp_fan_summer_runner", (2.35, -0.30, 0.0), 162.0, {"Torso": (-5, 4, -6), "Head": (5, 0, -14), "UpperArmL": (118, -22, 0), "ForearmL": (46, 0, -14), "UpperArmR": (124, 18, 0), "ForearmR": (42, 0, 12)}),
        ("pp_fan_kid", (1.00, 0.65, 0.0), 164.0, {"Torso": (-6, 3, 0), "Head": (6, 0, -8), "UpperArmL": (122, -20, 0), "ForearmL": (36, 0, -10), "UpperArmR": (134, 16, 0), "ForearmR": (30, 0, 8)}),
        ("pp_fan_tourist", (1.95, 0.65, 0.0), 162.0, {"Torso": (-4, -2, 5), "Head": (5, 0, 12), "UpperArmL": (28, -14, 0), "ForearmL": (76, 0, -10), "UpperArmR": (122, 20, 0), "ForearmR": (52, 0, 10)}),
    ]
    base.render_studio_scene(
        instances=[
            (fan_objs[aid], f"hc_{aid}", pos, yaw, pose)
            for aid, pos, yaw, pose in cold_crew + hot_crew
        ],
        out_path=os.path.join(base.PREVIEW_DIR, "pp_fans_poses.png"),
        cam_loc=(0.0, -9.20, 1.65),
        cam_target=(0.0, 0.0, 1.02),
        width=1680,
        height=780,
        samples=32,
        scale_post_x=None,
    )

    # 2. Full 14-fan lineup in 2 rows (neutral relaxed elbow bend)
    relaxed = {"ForearmL": (14.0, 0.0, 0.0), "ForearmR": (14.0, 0.0, 0.0)}
    front_xs = [-2.70, -1.80, -0.90, 0.00, 0.90, 1.80, 2.70]
    back_xs = [-2.25, -1.35, -0.45, 0.45, 1.35, 2.25, 3.15]
    lineup_instances = [
        (fan_objs[aid], f"lin_{aid}", (x, -0.55, 0.0), 162.0, relaxed)
        for (aid, _), x in zip(builders[:7], front_xs)
    ] + [
        (fan_objs[aid], f"lin_{aid}", (x, 0.65, 0.0), 166.0, relaxed)
        for (aid, _), x in zip(builders[7:], back_xs)
    ]
    base.render_studio_scene(
        instances=lineup_instances,
        out_path=os.path.join(base.PREVIEW_DIR, "pp_fans_lineup.png"),
        cam_loc=(0.20, -10.50, 1.70),
        cam_target=(0.20, 0.0, 0.96),
        width=1720,
        height=780,
        samples=32,
        scale_post_x=3.85,
    )

    print("PP_FANS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
