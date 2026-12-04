# SPDX-License-Identifier: CC0-1.0
"""Stage 2 stylized roadside cheering fans for Penguin Pass (Blender 5.3).

Imports `tools/models/pp_fans_base.py` and builds 5 distinct dressed,
accessorized cheering roadside fan glTF assets in
`godot/assets/penguin-pass/models/`:
  - `pp_fan_alpine`  (~1.72 m) puffy pine jacket, cream scarf, gold beanie, brass cowbell
  - `pp_fan_jersey`  (~1.76 m) ember cycling jersey, shorts, cycling cap, race pennant flag
  - `pp_fan_hiker`   (~1.66 m) glacier-teal windbreaker, ochre daypack, ponytail
  - `pp_fan_winter`  (~1.78 m) crimson parka, fleece collar, bobble hat, cheer sign
  - `pp_fan_casual`  (~1.68 m) ochre cardigan, cream collar, wide-brim sun hat

Also updates `godot/assets/manifest.json` (`kind: "crowd"`, 5 rigid parts) and
renders 3 studio verification sheets under `tools/models/previews/`:
  - `pp_fans_lineup.png`
  - `pp_fans_detail.png`
  - `pp_fans_poses.png`

Run via:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_fans.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

import pp_fans_base as base

# ---------------------------------------------------------------------------
# Watertight flat-shaded accessory geometry helpers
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
) -> None:
    """Watertight outward-wound flat-shaded box (optionally chamfered along Z)."""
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

    base.add_faceted_loft(bm, rings, color_fn, start_tip=None, end_tip=None)


def add_torus_ring(
    bm: bmesh.types.BMesh,
    center: Vector | tuple[float, float, float],
    major_rx: float,
    major_ry: float,
    tube_r: float,
    color_fn,
    major_segs: int = 12,
    minor_segs: int = 6,
    rot_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    tube_rz: float | None = None,
) -> None:
    """Watertight outward-wound closed faceted torus ring (for hat cuffs, scarves, belts)."""
    uv_layer, col_layer = base._ensure_layers(bm)
    c = Vector(center)
    rot = Euler(rot_euler, "XYZ").to_matrix()
    rz = tube_rz if tube_rz is not None else tube_r

    ring_verts: list[list[bmesh.types.BMVert]] = []
    ring_centers: list[Vector] = []
    for i in range(major_segs):
        theta = 2.0 * math.pi * i / major_segs
        ct, st = math.cos(theta), math.sin(theta)
        # Center of tube cross-section on ellipse
        rc_local = Vector((major_rx * ct, major_ry * st, 0.0))
        # Outward radial direction in XY plane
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
            base._add_face_outward(bm, uv_layer, col_layer, quad, q_mid - mid_c, color_fn)


def add_waist_hem(
    bm: bmesh.types.BMesh,
    pivot_z: float,
    stations: list[tuple[float, float, float, float]],
    color_fn,
    n_sides: int = 10,
    front_flat: float = 0.07,
    back_flat: float = 0.11,
) -> None:
    """Watertight lofted jacket/parka/cardigan hem overlapping the waist cleanly.
    `stations` is a list of `(world_z, y_offset, rx, ry)`."""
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
    base.add_faceted_loft(bm, rings, color_fn, start_tip=None, end_tip=None)


# ---------------------------------------------------------------------------
# Fan 1: pp_fan_alpine (puffy jacket, scarf, gold beanie, brass cowbell)
# ---------------------------------------------------------------------------


def build_fan_alpine(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.72,
        shoulder_w=0.43,
        hip_w=0.22,
        torso_depth=0.23,
        jacket_flare=1.04,
        shorts=False,
        skin=base.hex_srgb(0xDDA986),
        pants=base.hex_srgb(0x373D47),
        shoes=base.hex_srgb(0x6E4E37),
        socks=base.hex_srgb(0xE8E2D4),
        shirt_main=base.hex_srgb(0x365F43),
        shirt_trim=base.hex_srgb(0x2B4E37),
        eyes=base.hex_srgb(0x2A2D34),
        hair=base.hex_srgb(0x523B2B),
    )
    s = spec.height_m / 1.72
    parts = base.build_base_person(spec, mat)

    jacket_fn = _color_const(base.hex_srgb(0x365F43), ao=0.97)
    jacket_dark_fn = _color_const(base.hex_srgb(0x2B4E37), ao=0.95)
    scarf_fn = _color_const(base.hex_srgb(0xE8E2D4), ao=0.98)
    beanie_fn = _color_const(base.hex_srgb(0xE8B84B), ao=0.98)
    beanie_cuff_fn = _color_const(base.hex_srgb(0xD8A73B), ao=0.96)
    brass_fn = _color_const(base.hex_srgb(0xD6A542), ao=1.00)
    clapper_fn = _color_const(base.hex_srgb(0x3B332C), ao=0.90)
    leather_fn = _color_const(base.hex_srgb(0x6B472E), ao=0.94)

    # --- Torso: quilted puffer baffles, overlapping waist hem, cream knit scarf ---
    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    # Overlapping cozy jacket hem down to 0.82*s (covers waist seam cleanly)
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.825 * s, 0.0, spec.hip_w * 0.77 * 1.04, spec.torso_depth * 0.54 * 1.04),
            (0.885 * s, 0.0, spec.hip_w * 0.80 * 1.04, spec.torso_depth * 0.57 * 1.04),
            (0.955 * s, 0.0, spec.hip_w * 0.74 * 1.04, spec.torso_depth * 0.53 * 1.04),
        ],
        jacket_fn,
    )
    # Subtle horizontal quilted puffer ribs
    for wz_q, rx_q, ry_q in [
        (0.99 * s, spec.hip_w * 0.71, spec.torso_depth * 0.50),
        (1.11 * s, spec.shoulder_w * 0.42, spec.torso_depth * 0.52),
        (1.23 * s, spec.shoulder_w * 0.46, spec.torso_depth * 0.53),
    ]:
        add_torus_ring(
            bm_torso,
            (0.0, 0.005 * s, wz_q - tz),
            rx_q,
            ry_q,
            0.022 * s,
            jacket_fn,
            major_segs=10,
            minor_segs=6,
            tube_rz=0.026 * s,
        )
    # Dark zip placket down front center
    add_oriented_box(
        bm_torso,
        (0.0, spec.torso_depth * 0.52, 1.11 * s - tz),
        (0.024 * s, 0.020 * s, 0.46 * s),
        jacket_dark_fn,
    )
    # Warm cream knit scarf looped around collar
    add_torus_ring(
        bm_torso,
        (0.0, 0.004 * s, 1.405 * s - tz),
        0.105 * s,
        0.102 * s,
        0.036 * s,
        scarf_fn,
        major_segs=12,
        minor_segs=6,
        rot_euler=(math.radians(5.0), 0.0, 0.0),
        tube_rz=0.042 * s,
    )
    # Short scarf tail draped down front-left chest (+Y, -X)
    tail_rings = [
        base.make_ellipse_ring(Vector((-0.055 * s, 0.118 * s, 1.38 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.036 * s, 0.018 * s, 6),
        base.make_ellipse_ring(Vector((-0.068 * s, 0.132 * s, 1.27 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.038 * s, 0.016 * s, 6),
        base.make_ellipse_ring(Vector((-0.072 * s, 0.126 * s, 1.15 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.035 * s, 0.014 * s, 6),
    ]
    base.add_faceted_loft(bm_torso, tail_rings, scarf_fn)

    # --- Head: warm sun-gold ribbed knit beanie with folded cuff brim ---
    bm_head, _ = parts["Head"]
    tilt = math.radians(-11.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * s, 0.212 * s))
    # Folded cuff brim sitting snugly above eyes (eye top is ~0.176*s, cuff bottom ~0.195*s)
    add_torus_ring(
        bm_head,
        h_origin,
        0.095 * s,
        0.106 * s,
        0.022 * s,
        beanie_cuff_fn,
        major_segs=12,
        minor_segs=6,
        rot_euler=(tilt, 0.0, 0.0),
        tube_rz=0.026 * s,
    )
    # Tapered knit beanie crown dome
    rx_u = rot_m @ Vector((1, 0, 0))
    ry_u = rot_m @ Vector((0, 1, 0))
    uz = rot_m @ Vector((0, 0, 1))
    b_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.005 * s), rx_u, ry_u, 0.098 * s, 0.109 * s, 10),
        base.make_ellipse_ring(h_origin + uz * (0.055 * s), rx_u, ry_u, 0.094 * s, 0.103 * s, 10),
        base.make_ellipse_ring(h_origin + uz * (0.105 * s), rx_u, ry_u, 0.072 * s, 0.078 * s, 10),
        base.make_ellipse_ring(h_origin + uz * (0.140 * s), rx_u, ry_u, 0.038 * s, 0.040 * s, 10),
    ]
    base.add_faceted_loft(bm_head, b_rings, beanie_fn, end_tip=h_origin + uz * (0.158 * s))

    # --- ArmR: sculpted brass alpine cowbell gripped at hand_grip_local ---
    bm_armr, _ = parts["ArmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    # Brown leather strap loop passing cleanly through the fist
    add_oriented_box(
        bm_armr,
        grip + Vector((0.0, 0.005 * s, -0.025 * s)),
        (0.022 * s, 0.058 * s, 0.088 * s),
        leather_fn,
        bevel=0.004 * s,
    )
    # Brass trapezoid cowbell extending along -Z (pointing straight up overhead when ArmR pitches +150 deg!)
    # Top narrow shoulder near fist (z = -0.065*s), flaring out to wide rectangular mouth (z = -0.215*s)
    bell_top = grip + Vector((0.0, 0.015 * s, -0.065 * s))
    bell_dir = Vector((0.0, 0.18, -0.983)).normalized()
    bell_right = Vector((1.0, 0.0, 0.0))
    bell_fwd = bell_right.cross(bell_dir).normalized()

    def _bell_rect(dist: float, hx: float, hy: float) -> list[Vector]:
        cen = bell_top + bell_dir * dist
        # 8-point chamfered rectangle for a crisp faceted alpine cowbell cross-section
        cx, cy = hx * 0.72, hy * 0.72
        pts_2d = [
            (-cx, -hy), (cx, -hy), (hx, -cy), (hx, cy),
            (cx, hy), (-cx, hy), (-hx, cy), (-hx, -cy),
        ]
        return [cen + bell_right * px + bell_fwd * py for px, py in pts_2d]

    bell_rings = [
        _bell_rect(0.000, 0.034 * s, 0.022 * s),
        _bell_rect(0.028 * s, 0.044 * s, 0.030 * s),
        _bell_rect(0.115 * s, 0.064 * s, 0.044 * s),
        _bell_rect(0.150 * s, 0.070 * s, 0.048 * s),
    ]
    base.add_faceted_loft(bm_armr, bell_rings, brass_fn)
    # Dark interior recess plate + clapper ball peeking out at the mouth
    add_faceted_sphere_pos = bell_top + bell_dir * (0.148 * s)
    base.add_faceted_sphere(
        bm_armr,
        bell_top + bell_dir * (0.140 * s),
        0.048 * s,
        0.030 * s,
        0.018 * s,
        clapper_fn,
        subdivisions=1,
    )
    base.add_faceted_sphere(
        bm_armr,
        add_faceted_sphere_pos + bell_dir * (0.014 * s),
        0.019 * s,
        0.019 * s,
        0.019 * s,
        clapper_fn,
        subdivisions=1,
    )

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_alpine")
    notes = (
        "Sculpted 5-part rigid cheering alpine cycling fan (~1.72 m, facing glTF -Z, soles at Y = 0.0). "
        "Forest-pine quilted puffy jacket with overlapping waist hem, warm cream knit scarf, "
        "sun-gold ribbed knit beanie, charcoal trousers, tan boots, and brass alpine cowbell in right hand. "
        "tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# Fan 2: pp_fan_jersey (ember mountain jersey, shorts, cycling cap, pennant)
# ---------------------------------------------------------------------------


def build_fan_jersey(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.76,
        shoulder_w=0.43,
        hip_w=0.215,
        torso_depth=0.215,
        jacket_flare=0.96,
        shorts=True,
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
    parts = base.build_base_person(spec, mat)

    ember_fn = _color_const(base.hex_srgb(0xDF6E38), ao=0.98)
    navy_fn = _color_const(base.hex_srgb(0x2B3A54), ao=0.96)
    wood_fn = _color_const(base.hex_srgb(0x8F6540), ao=0.96)
    gold_rgb = base.hex_srgb(0xFFD166)
    ember_rgb = base.hex_srgb(0xDF6E38)

    # --- Torso: fitted ember-orange jersey waist gripper (cleanly hides pale base trim at waist) ---
    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.845 * s, 0.0, spec.hip_w * 0.74, spec.torso_depth * 0.51),
            (0.885 * s, 0.0, spec.hip_w * 0.76, spec.torso_depth * 0.52),
            (0.935 * s, 0.0, spec.hip_w * 0.69, spec.torso_depth * 0.49),
        ],
        ember_fn,
    )

    # --- Head: classic cycling cap (navy crown + ember center racing stripe + forward peak) ---
    bm_head, _ = parts["Head"]
    cap_tilt = math.radians(-10.0)
    rot_m = Euler((cap_tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * s, 0.208 * s))
    rx_u = rot_m @ Vector((1, 0, 0))
    ry_u = rot_m @ Vector((0, 1, 0))
    uz = rot_m @ Vector((0, 0, 1))

    def cap_color(p: Vector, n: Vector) -> tuple[float, float, float, float]:
        # Bold ember-orange center racing stripe along the crown ridge
        if abs(p.x) < 0.024 * s and p.z > 0.215 * s:
            return base.shade_travel_poster(ember_rgb, n, ao=0.99)
        return base.shade_travel_poster(base.hex_srgb(0x2B3A54), n, ao=0.96)

    cap_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.000), rx_u, ry_u, 0.097 * s, 0.109 * s, 12),
        base.make_ellipse_ring(h_origin + uz * (0.042 * s), rx_u, ry_u, 0.095 * s, 0.106 * s, 12),
        base.make_ellipse_ring(h_origin + uz * (0.082 * s), rx_u, ry_u, 0.072 * s, 0.080 * s, 12),
        base.make_ellipse_ring(h_origin + uz * (0.104 * s), rx_u, ry_u, 0.036 * s, 0.040 * s, 12),
    ]
    base.add_faceted_loft(bm_head, cap_rings, cap_color, end_tip=h_origin + uz * (0.114 * s))

    # Crisp forward-tilted cycling cap peak/brim (+Y, sitting cleanly above the eyes)
    brim_rings = [
        base.make_ellipse_ring(Vector((0.0, 0.072 * s, 0.205 * s)), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.086 * s, 0.011 * s, 8),
        base.make_ellipse_ring(Vector((0.0, 0.132 * s, 0.194 * s)), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.074 * s, 0.009 * s, 8),
        base.make_ellipse_ring(Vector((0.0, 0.172 * s, 0.184 * s)), Vector((1, 0, 0)), Vector((0, 0, 1)), 0.048 * s, 0.006 * s, 8),
    ]
    base.add_faceted_loft(bm_head, brim_rings, navy_fn)

    # --- ArmR: wooden-pole triangular race pennant flag along local -Z ---
    bm_armr, _ = parts["ArmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    # Wooden dowel extending along local -Z so when ArmR pitches +148 deg it shoots straight up!
    p_butt = grip + Vector((0.0, 0.008 * s, 0.038 * s))
    p_tip = grip + Vector((0.0, 0.008 * s, -0.585 * s))
    base.add_capsule(bm_armr, p_butt, p_tip, 0.011 * s, 0.009 * s, segs=6, color_fn=wood_fn)
    # Small wooden finial knob at tip
    base.add_faceted_sphere(bm_armr, p_tip + Vector((0.0, 0.0, -0.014 * s)), 0.016 * s, 0.016 * s, 0.016 * s, wood_fn, subdivisions=1)

    # Sculpted 3D sun-gold triangular pennant attached near upper pole (-0.28*s .. -0.56*s), flying outward (+X)
    # Slight wave in Y so it reads with crisp travel-poster facets from both front and side!
    z_top = grip.z - 0.560 * s
    z_bot = grip.z - 0.285 * s
    z_mid = 0.5 * (z_top + z_bot)
    gold_fn = _color_const(gold_rgb, ao=1.00)

    pennant_stations = [
        (0.004 * s, 0.008 * s, 0.138 * s, 0.009 * s),  # Pole attachment
        (0.110 * s, 0.024 * s, 0.100 * s, 0.008 * s),  # Wave crest
        (0.220 * s, -0.004 * s, 0.062 * s, 0.007 * s), # Wave trough
        (0.330 * s, 0.018 * s, 0.026 * s, 0.006 * s),  # Near tip
        (0.395 * s, 0.012 * s, 0.006 * s, 0.004 * s),  # Sharp pennant point
    ]
    p_rings = []
    for dx, dy, hz, hy in pennant_stations:
        cen = Vector((grip.x + dx, grip.y + dy, z_mid))
        pts = [
            cen + Vector((0.0, -hy, -hz)),
            cen + Vector((0.0, hy, -hz)),
            cen + Vector((0.0, hy, hz)),
            cen + Vector((0.0, -hy, hz)),
        ]
        p_rings.append(pts)
    base.add_faceted_loft(bm_armr, p_rings, gold_fn)

    # Bold ember-orange center racing stripe lofted cleanly proud of both faces of the sun-gold pennant
    stripe_stations = [
        (0.006 * s, 0.008 * s, 0.034 * s, 0.012 * s),
        (0.110 * s, 0.024 * s, 0.028 * s, 0.011 * s),
        (0.220 * s, -0.004 * s, 0.020 * s, 0.010 * s),
        (0.305 * s, 0.014 * s, 0.011 * s, 0.009 * s),
    ]
    s_rings = []
    for dx, dy, hz, hy in stripe_stations:
        cen = Vector((grip.x + dx, grip.y + dy, z_mid))
        pts = [
            cen + Vector((0.0, -hy, -hz)),
            cen + Vector((0.0, hy, -hz)),
            cen + Vector((0.0, hy, hz)),
            cen + Vector((0.0, -hy, hz)),
        ]
        s_rings.append(pts)
    base.add_faceted_loft(bm_armr, s_rings, ember_fn)

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_jersey")
    notes = (
        "Sculpted 5-part rigid cheering cycling super-fan (~1.76 m, facing glTF -Z, soles at Y = 0.0). "
        "Fitted ember-orange mountain jersey with cream chest stripe, navy shorts, cream cycling socks, "
        "slate sneakers, navy & ember cycling cap, and sun-gold/ember triangular race pennant flag on wooden pole. "
        "tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# Fan 3: pp_fan_hiker (glacier-teal windbreaker, ochre daypack, ponytail)
# ---------------------------------------------------------------------------


def build_fan_hiker(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.66,
        shoulder_w=0.37,
        hip_w=0.21,
        torso_depth=0.205,
        jacket_flare=1.00,
        shorts=False,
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
    parts = base.build_base_person(spec, mat)

    teal_fn = _color_const(base.hex_srgb(0x347C8C), ao=0.98)
    dark_teal_fn = _color_const(base.hex_srgb(0x235663), ao=0.95)
    pack_fn = _color_const(base.hex_srgb(0xB87E42), ao=0.97)
    pack_flap_fn = _color_const(base.hex_srgb(0xA46E36), ao=0.96)
    strap_fn = _color_const(base.hex_srgb(0x4D3F35), ao=0.93)
    hair_fn = _color_const(base.hex_srgb(0x4C342A), ao=0.96)

    # --- Torso: high collar, dark-teal waist hem/zip accent, warm-ochre alpine daypack ---
    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    # Dark-teal waist hem overlapping cleanly down to 0.83*s
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.830 * s, 0.0, spec.hip_w * 0.77, spec.torso_depth * 0.54),
            (0.880 * s, 0.0, spec.hip_w * 0.78, spec.torso_depth * 0.55),
            (0.925 * s, 0.0, spec.hip_w * 0.71, spec.torso_depth * 0.50),
        ],
        dark_teal_fn,
    )
    # High windbreaker collar
    add_waist_hem(
        bm_torso,
        tz,
        [
            (1.385 * s, 0.002 * s, 0.098 * s, 0.094 * s),
            (1.430 * s, 0.002 * s, 0.088 * s, 0.086 * s),
            (1.468 * s, 0.000 * s, 0.078 * s, 0.078 * s),
        ],
        teal_fn,
        n_sides=10,
    )
    # Vertical dark-teal zip placket down front (+Y)
    add_oriented_box(
        bm_torso,
        (0.0, spec.torso_depth * 0.525, 1.15 * s - tz),
        (0.022 * s, 0.018 * s, 0.48 * s),
        dark_teal_fn,
    )

    # Sculpted warm-ochre alpine daypack on back of Torso (-Y)
    pack_y = -(spec.torso_depth * 0.52 + 0.072 * s)
    pack_z = 1.155 * s - tz
    # Main beveled pack body
    add_oriented_box(
        bm_torso,
        (0.0, pack_y, pack_z),
        (0.265 * s, 0.145 * s, 0.365 * s),
        pack_fn,
        rot_euler=(math.radians(-4.0), 0.0, 0.0),
        bevel=0.024 * s,
    )
    # Top lid flap overhanging slightly
    add_oriented_box(
        bm_torso,
        (0.0, pack_y - 0.006 * s, pack_z + 0.168 * s),
        (0.278 * s, 0.158 * s, 0.082 * s),
        pack_flap_fn,
        rot_euler=(math.radians(-6.0), 0.0, 0.0),
        bevel=0.018 * s,
    )
    # Lower rear pocket pouch
    add_oriented_box(
        bm_torso,
        (0.0, pack_y - 0.074 * s, pack_z - 0.075 * s),
        (0.205 * s, 0.048 * s, 0.145 * s),
        pack_flap_fn,
        rot_euler=(math.radians(-4.0), 0.0, 0.0),
        bevel=0.012 * s,
    )
    # Two dark-brown shoulder straps wrapping over shoulders and down chest (+Y)
    for side in (-1.0, 1.0):
        sx = side * 0.108 * s
        # Top shoulder arch
        add_oriented_box(
            bm_torso,
            (sx, -0.005 * s, 1.375 * s - tz),
            (0.036 * s, 0.185 * s, 0.028 * s),
            strap_fn,
            bevel=0.005 * s,
        )
        # Front chest strap
        add_oriented_box(
            bm_torso,
            (sx * 1.02, spec.torso_depth * 0.51, 1.18 * s - tz),
            (0.034 * s, 0.024 * s, 0.36 * s),
            strap_fn,
            bevel=0.005 * s,
        )

    # --- Head: sculpted dark-chestnut hair with charming faceted ponytail (-Y) ---
    bm_head, _ = parts["Head"]
    # Hair tie scrunchie in glacier-teal at back of head
    add_torus_ring(
        bm_head,
        (0.0, -0.104 * s, 0.212 * s),
        0.028 * s,
        0.028 * s,
        0.013 * s,
        teal_fn,
        major_segs=8,
        minor_segs=5,
        rot_euler=(math.radians(72.0), 0.0, 0.0),
    )
    # Curved tapered faceted ponytail protruding cleanly at the back (-Y)
    pt_stations = [
        (Vector((0.0, -0.105 * s, 0.212 * s)), 0.026 * s, 0.026 * s),
        (Vector((0.0, -0.158 * s, 0.204 * s)), 0.042 * s, 0.038 * s),
        (Vector((0.0, -0.194 * s, 0.155 * s)), 0.044 * s, 0.040 * s),
        (Vector((0.0, -0.205 * s, 0.095 * s)), 0.034 * s, 0.032 * s),
        (Vector((0.0, -0.192 * s, 0.045 * s)), 0.018 * s, 0.018 * s),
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
        pt_rings.append(base.make_ellipse_ring(pt, u, v, rx, ry, 8))
    base.add_faceted_loft(
        bm_head,
        pt_rings,
        hair_fn,
        end_tip=Vector((0.0, -0.184 * s, 0.022 * s)),
    )

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_hiker")
    notes = (
        "Sculpted 5-part rigid cheering alpine hiker spectator (~1.66 m, facing glTF -Z, soles at Y = 0.0). "
        "Glacier-teal windbreaker with high collar and dark-teal waist hem/zip, sculpted warm-ochre alpine daypack "
        "with shoulder straps, olive-khaki trekking pants, dark hiking boots, dark-chestnut hair with faceted ponytail, "
        "and empty clapping/waving hands. tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# Fan 4: pp_fan_winter (crimson parka, fleece collar, bobble hat, cheer sign)
# ---------------------------------------------------------------------------


def build_fan_winter(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.78,
        shoulder_w=0.45,
        hip_w=0.235,
        torso_depth=0.24,
        jacket_flare=1.10,
        shorts=False,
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
    parts = base.build_base_person(spec, mat)

    parka_fn = _color_const(base.hex_srgb(0xA94246), ao=0.97)
    parka_dark_fn = _color_const(base.hex_srgb(0x8B3438), ao=0.95)
    fleece_fn = _color_const(base.hex_srgb(0xEAE4D6), ao=0.99)
    navy_fn = _color_const(base.hex_srgb(0x2D4260), ao=0.96)
    navy_cuff_fn = _color_const(base.hex_srgb(0x243650), ao=0.95)
    pom_fn = _color_const(base.hex_srgb(0xEDE7DB), ao=1.00)
    wood_fn = _color_const(base.hex_srgb(0x8F6540), ao=0.96)
    board_fn = _color_const(base.hex_srgb(0xEDE6D6), ao=0.99)
    gold_fn = _color_const(base.hex_srgb(0xE8B84B), ao=1.00)

    # --- Torso: longer mid-hip parka coat skirt + plump cream fleece collar trim ---
    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    # Longer mid-hip parka skirt overlapping cleanly down to 0.73*s
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.735 * s, 0.0, spec.hip_w * 0.90 * 1.08, spec.torso_depth * 0.60 * 1.08),
            (0.815 * s, 0.0, spec.hip_w * 0.86 * 1.08, spec.torso_depth * 0.58 * 1.08),
            (0.905 * s, 0.0, spec.hip_w * 0.80 * 1.08, spec.torso_depth * 0.55 * 1.08),
            (0.985 * s, 0.0, spec.hip_w * 0.72 * 1.08, spec.torso_depth * 0.51 * 1.08),
        ],
        parka_fn,
    )
    # Front storm flap down the parka
    add_oriented_box(
        bm_torso,
        (0.0, spec.torso_depth * 0.555, 1.04 * s - tz),
        (0.038 * s, 0.022 * s, 0.58 * s),
        parka_dark_fn,
        bevel=0.005 * s,
    )
    # Warm cream fleece collar trim encircling the neck
    add_torus_ring(
        bm_torso,
        (0.0, 0.002 * s, 1.418 * s - tz),
        0.112 * s,
        0.106 * s,
        0.042 * s,
        fleece_fn,
        major_segs=12,
        minor_segs=6,
        rot_euler=(math.radians(4.0), 0.0, 0.0),
        tube_rz=0.046 * s,
    )

    # --- Head: navy knit bobble hat with folded brim + plump cream pom-pom ---
    bm_head, _ = parts["Head"]
    tilt = math.radians(-10.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * s, 0.212 * s))
    add_torus_ring(
        bm_head,
        h_origin,
        0.097 * s,
        0.108 * s,
        0.024 * s,
        navy_cuff_fn,
        major_segs=12,
        minor_segs=6,
        rot_euler=(tilt, 0.0, 0.0),
        tube_rz=0.028 * s,
    )
    rx_u = rot_m @ Vector((1, 0, 0))
    ry_u = rot_m @ Vector((0, 1, 0))
    uz = rot_m @ Vector((0, 0, 1))
    b_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.006 * s), rx_u, ry_u, 0.098 * s, 0.109 * s, 10),
        base.make_ellipse_ring(h_origin + uz * (0.056 * s), rx_u, ry_u, 0.093 * s, 0.102 * s, 10),
        base.make_ellipse_ring(h_origin + uz * (0.108 * s), rx_u, ry_u, 0.068 * s, 0.074 * s, 10),
        base.make_ellipse_ring(h_origin + uz * (0.142 * s), rx_u, ry_u, 0.032 * s, 0.036 * s, 10),
    ]
    base.add_faceted_loft(bm_head, b_rings, navy_fn, end_tip=h_origin + uz * (0.156 * s))
    # Plump faceted cream pom-pom on top
    base.add_faceted_sphere(
        bm_head,
        h_origin + uz * (0.180 * s),
        0.044 * s,
        0.044 * s,
        0.044 * s,
        pom_fn,
        subdivisions=2,
    )

    # --- ArmR: hand-held cardboard cheer sign on short wooden handle ---
    bm_armr, _ = parts["ArmR"]
    grip = Vector(base.hand_grip_local(spec, side=1))
    # Short wooden handle gripped in fist along local -Z (kept cleanly below forearm)
    base.add_capsule(
        bm_armr,
        grip + Vector((0.0, 0.008 * s, 0.035 * s)),
        grip + Vector((0.0, 0.008 * s, -0.235 * s)),
        0.013 * s,
        0.012 * s,
        segs=6,
        color_fn=wood_fn,
    )
    # Thick beveled cream cardboard sign board (facing forward when ArmR is raised +145 deg)
    sign_c = grip + Vector((0.0, 0.008 * s, -0.355 * s))
    sign_w, sign_t, sign_h = 0.42 * s, 0.022 * s, 0.27 * s
    add_oriented_box(
        bm_armr,
        sign_c,
        (sign_w, sign_t, sign_h),
        board_fn,
        bevel=0.008 * s,
    )
    # Bold raised graphic stripes & chevron on BOTH faces (-Y faces forward when raised +145 deg; +Y faces forward at rest!)
    for face_sgn in (-1.0, 1.0):
        fy = sign_c.y + face_sgn * (sign_t * 0.5 + 0.003 * s)
        # Top & bottom navy framing stripes (remember local -Z is UP when raised overhead!)
        add_oriented_box(
            bm_armr,
            (sign_c.x, fy, sign_c.z - sign_h * 0.34),
            (sign_w * 0.84, 0.008 * s, 0.032 * s),
            navy_fn,
        )
        add_oriented_box(
            bm_armr,
            (sign_c.x, fy, sign_c.z + sign_h * 0.34),
            (sign_w * 0.84, 0.008 * s, 0.032 * s),
            navy_fn,
        )
        # Bold sun-gold center chevron pointing UP (toward -Z in local ArmR space when raised overhead!)
        for arm_sgn in (-1.0, 1.0):
            add_oriented_box(
                bm_armr,
                (sign_c.x + arm_sgn * 0.058 * s, fy, sign_c.z - 0.005 * s),
                (0.145 * s, 0.009 * s, 0.034 * s),
                gold_fn,
                rot_euler=(0.0, arm_sgn * math.radians(-24.0), 0.0),
            )

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_winter")
    notes = (
        "Sculpted 5-part rigid cheering mountain-pass winter fan (~1.78 m, facing glTF -Z, soles at Y = 0.0). "
        "Crimson-berry mid-hip winter parka with warm cream fleece collar trim, dark slate trousers, dark brown boots, "
        "navy knit bobble hat with cream pom-pom, and hand-held cream cardboard cheer sign with navy & sun-gold chevron. "
        "tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# Fan 5: pp_fan_casual (ochre cardigan, cream collar, wide-brim sun hat)
# ---------------------------------------------------------------------------


def build_fan_casual(mat: bpy.types.Material) -> tuple[list[bpy.types.Object], str]:
    spec = base.PersonSpec(
        height_m=1.68,
        shoulder_w=0.40,
        hip_w=0.22,
        torso_depth=0.215,
        jacket_flare=1.02,
        shorts=False,
        skin=base.hex_srgb(0x7A503C),
        pants=base.hex_srgb(0x445C78),
        shoes=base.hex_srgb(0x5E4534),
        socks=base.hex_srgb(0xEFEAE0),
        shirt_main=base.hex_srgb(0xC98C36),
        shirt_trim=base.hex_srgb(0xA87228),
        eyes=base.hex_srgb(0x282422),
        hair=base.hex_srgb(0x322620),
    )
    s = spec.height_m / 1.72
    parts = base.build_base_person(spec, mat)

    cardigan_fn = _color_const(base.hex_srgb(0xC98C36), ao=0.98)
    cardigan_trim_fn = _color_const(base.hex_srgb(0xA87228), ao=0.96)
    cream_fn = _color_const(base.hex_srgb(0xEFEAE0), ao=0.99)
    straw_fn = _color_const(base.hex_srgb(0xD8BC7A), ao=0.99)
    ribbon_fn = _color_const(base.hex_srgb(0x2D4260), ao=0.96)

    # --- Torso: cardigan hem overlapping waist + neat cream shirt collar & V-neck insert ---
    bm_torso, t_piv = parts["Torso"]
    tz = t_piv[2]
    # Neat cardigan hem overlapping waist down to 0.83*s
    add_waist_hem(
        bm_torso,
        tz,
        [
            (0.830 * s, 0.0, spec.hip_w * 0.77 * 1.02, spec.torso_depth * 0.54 * 1.02),
            (0.885 * s, 0.0, spec.hip_w * 0.79 * 1.02, spec.torso_depth * 0.55 * 1.02),
            (0.945 * s, 0.0, spec.hip_w * 0.72 * 1.02, spec.torso_depth * 0.51 * 1.02),
        ],
        cardigan_fn,
    )
    # Subtle cardigan button placket down front center (+Y)
    add_oriented_box(
        bm_torso,
        (0.0, spec.torso_depth * 0.535, 1.07 * s - tz),
        (0.028 * s, 0.018 * s, 0.42 * s),
        cardigan_trim_fn,
        bevel=0.004 * s,
    )
    # Neat cream shirt collar encircling neck + small V-neck chest insert
    add_torus_ring(
        bm_torso,
        (0.0, 0.004 * s, 1.405 * s - tz),
        0.096 * s,
        0.092 * s,
        0.024 * s,
        cream_fn,
        major_segs=12,
        minor_segs=6,
        rot_euler=(math.radians(6.0), 0.0, 0.0),
        tube_rz=0.028 * s,
    )
    # Small cream V-neck shirt panel visible at upper chest
    v_rings = [
        base.make_ellipse_ring(Vector((0.0, spec.torso_depth * 0.525, 1.255 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.016 * s, 0.014 * s, 6),
        base.make_ellipse_ring(Vector((0.0, spec.torso_depth * 0.515, 1.335 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.046 * s, 0.018 * s, 6),
        base.make_ellipse_ring(Vector((0.0, spec.torso_depth * 0.460, 1.395 * s - tz)), Vector((1, 0, 0)), Vector((0, 1, 0)), 0.062 * s, 0.020 * s, 6),
    ]
    base.add_faceted_loft(bm_torso, v_rings, cream_fn)

    # --- Head: wide-brim woven alpine/sun hat with crisp navy hatband ribbon ---
    bm_head, _ = parts["Head"]
    tilt = math.radians(-8.0)
    rot_m = Euler((tilt, 0.0, 0.0), "XYZ").to_matrix()
    h_origin = Vector((0.0, -0.008 * s, 0.218 * s))
    rx_u = rot_m @ Vector((1, 0, 0))
    ry_u = rot_m @ Vector((0, 1, 0))
    uz = rot_m @ Vector((0, 0, 1))

    # Wide woven brim (watertight 3-ring disc with gentle downward outer lip, well above eyes)
    brim_rings = [
        base.make_ellipse_ring(h_origin + uz * (-0.008 * s), rx_u, ry_u, 0.198 * s, 0.212 * s, 14),
        base.make_ellipse_ring(h_origin + uz * (0.004 * s), rx_u, ry_u, 0.202 * s, 0.216 * s, 14),
        base.make_ellipse_ring(h_origin + uz * (0.014 * s), rx_u, ry_u, 0.145 * s, 0.156 * s, 14),
    ]
    base.add_faceted_loft(bm_head, brim_rings, straw_fn)
    # Domed woven hat crown
    crown_rings = [
        base.make_ellipse_ring(h_origin + uz * (0.004 * s), rx_u, ry_u, 0.102 * s, 0.114 * s, 12),
        base.make_ellipse_ring(h_origin + uz * (0.058 * s), rx_u, ry_u, 0.096 * s, 0.106 * s, 12),
        base.make_ellipse_ring(h_origin + uz * (0.102 * s), rx_u, ry_u, 0.080 * s, 0.088 * s, 12),
        base.make_ellipse_ring(h_origin + uz * (0.116 * s), rx_u, ry_u, 0.056 * s, 0.062 * s, 12),
    ]
    base.add_faceted_loft(bm_head, crown_rings, straw_fn)
    # Crisp navy hatband ribbon circling base of crown
    add_torus_ring(
        bm_head,
        h_origin + uz * (0.026 * s),
        0.102 * s,
        0.113 * s,
        0.011 * s,
        ribbon_fn,
        major_segs=12,
        minor_segs=6,
        rot_euler=(tilt, 0.0, 0.0),
        tube_rz=0.017 * s,
    )

    objs = base.finalize_parts_to_objects(parts, mat, name_prefix="pp_fan_casual")
    notes = (
        "Sculpted 5-part rigid cheering sunny valley villager fan (~1.68 m, facing glTF -Z, soles at Y = 0.0). "
        "Ochre-mustard cardigan with cream shirt collar & V-neck insert, slate-denim trousers, brown shoes, "
        "wide-brim woven sun hat with navy hatband ribbon, and empty clapping/waving hands. "
        "tools/models/pp_fans.py."
    )
    return objs, notes


# ---------------------------------------------------------------------------
# Main build, export, verify, manifest upsert, and 3 studio preview renders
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
    ]

    fan_objs: dict[str, list[bpy.types.Object]] = {}
    manifest_entries: list[dict] = []
    stats_rows: list[dict] = []

    for asset_id, builder in builders:
        objs, notes = builder(mat)
        gltf_path = base.export_fan_gltf(objs, asset_id)
        info = base.verify_fan_gltf(gltf_path, asset_id, tri_range=(500, 2800))
        fan_objs[asset_id] = objs
        stats_rows.append(info)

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
                scale="1 unit = 1 metre. 5 rigid part nodes preserve joint pivot translations in glTF Y-up space.",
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

    # 1. Lineup preview: all 5 fans side-by-side at rest next to 1.8m scale post
    xs = [-2.05, -1.05, -0.05, 0.95, 1.95]
    lineup_instances = [
        (fan_objs[aid], f"lineup_{aid}", (x, 0.0, 0.0), 162.0, None)
        for (aid, _), x in zip(builders, xs)
    ]
    base.render_studio_scene(
        instances=lineup_instances,
        out_path=os.path.join(base.PREVIEW_DIR, "pp_fans_lineup.png"),
        cam_loc=(0.25, -8.20, 1.50),
        cam_target=(0.22, 0.0, 0.96),
        width=1440,
        height=760,
        samples=36,
        scale_post_x=2.72,
    )

    # 2. Detail preview: closer 3/4 staggered 2-row studio shot showing faces, hats, scarf,
    #    backpack (with hiker rear-3/4 cleanly visible in the gap!), cowbell, flag, and cheer sign
    detail_instances = [
        (fan_objs["pp_fan_alpine"], "det_alpine", (-1.30, -0.45, 0.0), 150.0, None),
        (fan_objs["pp_fan_jersey"], "det_jersey", (0.00, -0.50, 0.0), 160.0, None),
        (fan_objs["pp_fan_winter"], "det_winter", (1.30, -0.45, 0.0), 192.0, None),
        # Back row cleanly centered in the gaps: hiker turned 3/4 rear to show daypack & ponytail, casual sun hat
        (fan_objs["pp_fan_hiker"], "det_hiker_back", (-0.68, 0.55, 0.0), 42.0, None),
        (fan_objs["pp_fan_casual"], "det_casual", (0.68, 0.55, 0.0), 165.0, None),
    ]
    base.render_studio_scene(
        instances=detail_instances,
        out_path=os.path.join(base.PREVIEW_DIR, "pp_fans_detail.png"),
        cam_loc=(0.00, -5.20, 1.54),
        cam_target=(0.00, -0.05, 1.05),
        width=1440,
        height=820,
        samples=36,
        scale_post_x=None,
    )

    # 3. Poses preview: all 5 fans actively cheering using the 5 rigid part rotations!
    pose_configs = [
        (
            "pp_fan_alpine",
            (-2.05, 0.0, 0.0),
            162.0,
            {
                "Torso": (4.0, 0.0, 0.0),
                "Head": (5.0, 0.0, -14.0),
                "ArmL": (32.0, -16.0, 0.0),
                "ArmR": (152.0, 14.0, 0.0),  # Shaking cowbell proudly overhead!
            },
        ),
        (
            "pp_fan_jersey",
            (-1.02, 0.0, 0.0),
            165.0,
            {
                "Torso": (5.0, 0.0, 0.0),
                "Head": (6.0, 0.0, 12.0),
                "ArmL": (128.0, -22.0, 0.0),
                "ArmR": (148.0, 12.0, 0.0),  # Waving pennant flag high overhead!
            },
        ),
        (
            "pp_fan_hiker",
            (0.00, 0.0, 0.0),
            160.0,
            {
                "Torso": (-5.0, 0.0, 0.0),
                "Head": (2.0, 0.0, 32.0),    # Turning head left to watch rider
                "ArmL": (68.0, 22.0, -16.0), # Clapping forward!
                "ArmR": (68.0, -22.0, 16.0),
            },
        ),
        (
            "pp_fan_winter",
            (1.02, 0.0, 0.0),
            166.0,
            {
                "Torso": (4.0, 0.0, 0.0),
                "Head": (4.0, 0.0, -10.0),
                "ArmL": (120.0, -18.0, 0.0),
                "ArmR": (145.0, 10.0, 0.0),  # Holding cheer sign high overhead!
            },
        ),
        (
            "pp_fan_casual",
            (2.05, 0.0, 0.0),
            162.0,
            {
                "Torso": (6.0, 0.0, 0.0),
                "Head": (8.0, 0.0, 16.0),
                "ArmL": (150.0, -18.0, 0.0), # Double-arm overhead wave!
                "ArmR": (150.0, 18.0, 0.0),
            },
        ),
    ]
    poses_instances = [
        (fan_objs[aid], f"pose_{aid}", pos, yaw, rots)
        for aid, pos, yaw, rots in pose_configs
    ]
    base.render_studio_scene(
        instances=poses_instances,
        out_path=os.path.join(base.PREVIEW_DIR, "pp_fans_poses.png"),
        cam_loc=(0.00, -8.40, 1.56),
        cam_target=(0.00, 0.0, 1.20),
        width=1440,
        height=760,
        samples=36,
        scale_post_x=None,
    )

    print("PP_FANS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
