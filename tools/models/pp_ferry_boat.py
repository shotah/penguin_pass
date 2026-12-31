# SPDX-License-Identifier: CC0-1.0
"""Working Nordic fjord ferry (`pp_ferry_boat`) + shared `paint_hull_coastal.png`.

Spec (`docs/courses/fjord-kit.md`):
- Role: Classic working coastal fjord ferry moored at the pier (replaces lake `pp_dock_boat`).
- Footprint: 12.8 x 4.2 m; height ~5.4 m above waterline; keel buried to Z = -1.80 m.
- Triangle budget: 2,400-5,600 tris, 0 inverted shells, linear COLOR_0 >= 0.27.
- Silhouette: flared deep-navy painted steel fjord hull, heavy hinged bow ramp with
  A-frame hoist posts & chains, planked vehicle/passenger deck, raised whitewashed
  wheelhouse bridge with recessed panoramic windows, tilted Nordic funnel stack,
  signal mast, and bright safety lifebuoys.
- Authors shared 512x512 `paint_hull_coastal.png`. Reuses `wood_tar_timber.png`,
  `plaster_fjord_lime.png`, `mat_forged_iron.png`, `street_lamp_glass.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_ferry_boat.py"
"""

from __future__ import annotations

import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as noise_lib
import pp_turf_house_a as arch

ASSET_ID = "pp_ferry_boat"
TEX_HULL = "paint_hull_coastal.png"

MAT_HULL = 0
MAT_TIMBER = 1
MAT_CABIN = 2
MAT_IRON = 3
MAT_GLASS = 4


def ensure_coastal_hull_texture(tex_dir: str = arch.TEX_DIR, force: bool = False) -> str:
    """Author shared 512x512 painted coastal steel hull texture `paint_hull_coastal.png`."""
    tex_path = os.path.join(tex_dir, TEX_HULL)
    if os.path.isfile(tex_path) and not force:
        return tex_path
    os.makedirs(tex_dir, exist_ok=True)
    n = 512
    broad = noise_lib._fbm_periodic_grid(n, 4, 4, 3, seed=8419)
    plates = noise_lib._fbm_periodic_grid(n, 8, 16, 2, seed=8443)
    salt = noise_lib._fbm_periodic_grid(n, 20, 8, 3, seed=8467)

    # Welded steel plate panel seams
    yy = np.linspace(0.0, 1.0, n, endpoint=False)[:, None]
    xx = np.linspace(0.0, 1.0, n, endpoint=False)[None, :]
    seam_h = np.exp(-((np.abs((yy * 6.0) % 1.0 - 0.5) - 0.485).clip(0.0) * 180.0) ** 2)
    seam_v = np.exp(-((np.abs((xx * 4.0) % 1.0 - 0.5) - 0.488).clip(0.0) * 200.0) ** 2)
    seam = np.maximum(seam_h, seam_v * 0.6)

    # Classic Nordic working ferry deep slate-navy steel (#264359 mid, sunlit #3A5E78, shaded #1D3547)
    t = np.clip(broad * 0.52 + plates * 0.34 + salt * 0.14, 0.0, 1.0)
    c_shd = np.array([0.165, 0.275, 0.365], dtype=np.float32)
    c_mid = np.array([0.215, 0.345, 0.445], dtype=np.float32)
    c_lit = np.array([0.310, 0.445, 0.545], dtype=np.float32)

    low_t = np.clip(t * 2.0, 0.0, 1.0)[..., None]
    high_t = np.clip((t - 0.5) * 2.0, 0.0, 1.0)[..., None]
    rgb = np.where(
        (t < 0.5)[..., None],
        c_shd * (1.0 - low_t) + c_mid * low_t,
        c_mid * (1.0 - high_t) + c_lit * high_t,
    )
    # Subtle salt-spray patina & weld seam contrast
    spray = np.clip((salt - 0.64) / 0.32, 0.0, 1.0)[..., None]
    rgb = rgb * (1.0 - spray * 0.22) + np.array([0.62, 0.68, 0.72], dtype=np.float32) * (spray * 0.22)
    rgb *= 1.0 - seam[..., None] * 0.12

    rgb = np.clip(rgb, 0.18, 0.82)
    img = bpy.data.images.new(name="_coastal_hull_tmp", width=n, height=n, alpha=True)
    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = tex_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {tex_path}")
    return tex_path


def build_ferry_boat() -> bpy.types.Object:
    """12.8 x 4.2 m working Norwegian coastal fjord ferry (keel -1.80 m, masthead +5.40 m)."""
    b = arch.ArchBuilder()

    # Boat runs lengthwise along Blender Y (-6.40 stern .. +6.40 bow = 12.8 m), beam along X (-2.10..+2.10 = 4.2 m)
    # Multi-station watertight flared steel hull loft (11 stations)
    stations = [
        # (y, half_beam_top, half_beam_water, half_beam_keel, z_sheer, z_keel)
        (-6.20, 1.35, 1.10, 0.22, 1.56, -0.75),
        (-5.20, 1.78, 1.52, 0.45, 1.48, -1.45),
        (-3.60, 2.04, 1.82, 0.68, 1.40, -1.78),
        (-1.60, 2.10, 1.92, 0.76, 1.36, -1.80),
        (0.60, 2.10, 1.92, 0.76, 1.36, -1.80),
        (2.60, 2.02, 1.80, 0.65, 1.42, -1.72),
        (4.30, 1.82, 1.52, 0.42, 1.52, -1.38),
        (5.55, 1.48, 1.12, 0.20, 1.66, -0.78),
        (6.25, 1.24, 0.88, 0.14, 1.74, -0.25),
    ]

    def ring_pts(st: tuple[float, float, float, float, float, float]) -> list[Vector]:
        y, hb_t, hb_w, hb_k, zs, zk = st
        # Closed 8-vertex symmetric hull cross-section (CCW viewed from +Y bow)
        return [
            Vector((0.0, y, zk)),               # 0: keel bottom
            Vector((hb_k, y, zk + 0.22)),       # 1: starboard bilge
            Vector((hb_w, y, -0.10)),           # 2: starboard waterline
            Vector((hb_t, y, zs)),              # 3: starboard gunwale
            Vector((0.0, y, zs - 0.06)),        # 4: deck crown center
            Vector((-hb_t, y, zs)),             # 5: port gunwale
            Vector((-hb_w, y, -0.10)),          # 6: port waterline
            Vector((-hb_k, y, zk + 0.22)),      # 7: port bilge
        ]

    rings = [ring_pts(st) for st in stations]
    for si in range(len(rings) - 1):
        r0, r1 = rings[si], rings[si + 1]
        for k in range(8):
            kn = (k + 1) % 8
            p0, p1, p2, p3 = r0[k], r0[kn], r1[kn], r1[k]
            mid = (p0 + p1 + p2 + p3) * 0.25
            ym = mid.y
            out = Vector((mid.x, 0.0, mid.z - 0.10))
            if k in (3, 4):
                # Main timber deck crown
                b.add_face([p0, p1, p2, p3], Vector((0, 0, 1)), MAT_TIMBER, tint=(0.86, 0.84, 0.80), uv_scale=0.45, smooth=False)
            else:
                # Below-waterline rust-oxide anti-fouling boot vs deep navy topsides!
                if mid.z < -0.25:
                    tint = (0.94, 0.64, 0.58)  # warm red-oxide boot stripe under waterline
                else:
                    tint = (0.94, 0.96, 1.00)  # deep coastal slate-navy painted steel
                b.add_face([p0, p1, p2, p3], out.normalized(), MAT_HULL, tint=tint, uv_scale=0.35, smooth=True)

    # Stern transom & bow transom caps
    b.add_face(list(reversed(rings[0])), Vector((0, -1, 0)), MAT_HULL, tint=(0.90, 0.92, 0.96), uv_scale=0.35)
    b.add_face(rings[-1], Vector((0, 1, 0)), MAT_HULL, tint=(0.90, 0.92, 0.96), uv_scale=0.35)

    # 2. Bulwark safety walls & heavy timber rub-rails along both sides
    for sx in (-1.0, 1.0):
        # Heavy rub-rail strake
        b.add_beam(Vector((sx * 2.12, -4.4, 1.24)), Vector((sx * 2.12, 3.4, 1.26)), 0.16, 0.18, MAT_TIMBER, tint=(0.82, 0.80, 0.78))
        # White-capped steel bulwark walls
        b.add_box(sx * 1.96 - 0.10, sx * 1.96 + 0.10, -5.0, 4.4, 1.32, 2.18, MAT_CABIN, tint=(0.94, 0.96, 0.98), bevel=0.02)
        b.add_box(sx * 1.96 - 0.13, sx * 1.96 + 0.13, -5.05, 4.45, 2.16, 2.28, MAT_TIMBER, tint=(0.86, 0.82, 0.76), bevel=0.02)

    # 3. Hinged Bow Vehicle Loading Ramp (+Y bow) with twin iron A-frame hoist posts & diagonal chains!
    b.add_box(-1.32, 1.32, 5.75, 6.45, 1.48, 3.12, MAT_IRON, tint=(0.76, 0.78, 0.82), bevel=0.03)
    # Yellow/white safety hazard stripe plates on bow ramp
    b.add_box(-1.26, 1.26, 6.42, 6.48, 2.74, 3.02, MAT_CABIN, tint=(0.98, 0.94, 0.78))
    for sx in (-1.0, 1.0):
        b.add_box(sx * 1.44 - 0.10, sx * 1.44 + 0.10, 4.95, 5.20, 1.40, 3.55, MAT_IRON, tint=(0.76, 0.78, 0.82), bevel=0.02)
        b.add_beam(Vector((sx * 1.44, 5.08, 3.45)), Vector((sx * 1.30, 6.18, 2.95)), 0.06, 0.06, MAT_IRON, tint=(0.80, 0.82, 0.86))
    b.add_box(-1.54, 1.54, 4.95, 5.20, 3.46, 3.64, MAT_IRON, tint=(0.76, 0.78, 0.82), bevel=0.02)

    # 4. Planked car/passenger deck & timber side benches
    b.add_box(-1.82, 1.82, -5.0, 5.6, 1.32, 1.44, MAT_TIMBER, tint=(0.88, 0.84, 0.78))
    for sx in (-1.0, 1.0):
        b.add_box(sx * 1.62 - 0.22, sx * 1.62 + 0.22, 0.6, 3.6, 1.78, 1.90, MAT_TIMBER, tint=(0.86, 0.80, 0.74), bevel=0.015)

    # 5. Raised Nordic White-and-Navy Passenger Saloon & Wheelhouse Bridge (aft half, y = -4.6 .. -0.3)
    # Lower passenger cabin
    b.add_box(-1.66, 1.66, -4.55, -0.45, 1.40, 3.22, MAT_CABIN, tint=(0.95, 0.96, 0.98), bevel=0.04)
    # Navy coastal belt stripe around saloon
    b.add_box(-1.70, 1.70, -4.58, -0.42, 1.72, 2.02, MAT_HULL, tint=(0.92, 0.95, 1.00))
    # Saloon side windows
    for wy in (-3.65, -2.50, -1.35):
        b.add_box(-1.71, 1.71, wy - 0.36, wy + 0.36, 2.22, 2.86, MAT_GLASS, tint=(0.90, 0.92, 0.95))
        b.add_box(-1.73, 1.73, wy - 0.40, wy + 0.40, 2.18, 2.24, MAT_IRON)
        b.add_box(-1.73, 1.73, wy - 0.40, wy + 0.40, 2.84, 2.90, MAT_IRON)

    # Upper Wheelhouse Bridge (+3.22 .. +4.55 m) with overhanging visor roof & panoramic glass!
    b.add_box(-1.42, 1.42, -3.55, -0.78, 3.20, 4.46, MAT_CABIN, tint=(0.96, 0.97, 0.99), bevel=0.03)
    # Wrap-around wheelhouse bridge windows
    b.add_box(-1.46, 1.46, -3.10, -0.74, 3.68, 4.22, MAT_GLASS, tint=(0.88, 0.92, 0.96))
    # Window mullions
    for mx in (-0.85, 0.0, 0.85):
        b.add_box(mx - 0.05, mx + 0.05, -0.82, -0.70, 3.66, 4.26, MAT_CABIN, tint=(0.94, 0.95, 0.97))
    # Overhanging bridge roof visor
    b.add_box(-1.62, 1.62, -3.72, -0.52, 4.44, 4.62, MAT_HULL, tint=(0.92, 0.95, 1.00), bevel=0.03)

    # 6. Iconic Angled Coastal Ferry Funnel Stack + Signal Mast (+5.40 m)!
    b.add_cylinder((0.0, -3.95), 3.15, 4.88, 0.38, 0.32, 10, MAT_CABIN, tint=(0.96, 0.72, 0.60))  # Warm coastal ochre-red funnel
    b.add_cylinder((0.0, -3.95), 4.62, 4.98, 0.34, 0.33, 10, MAT_IRON, tint=(0.74, 0.76, 0.80))
    # Mast & cross-yardarm with navigation lamp
    b.add_cylinder((0.0, -1.55), 4.55, 5.42, 0.06, 0.035, 8, MAT_IRON, tint=(0.80, 0.82, 0.86))
    b.add_box(-0.78, 0.78, -1.59, -1.51, 5.04, 5.10, MAT_IRON, tint=(0.80, 0.82, 0.86))
    b.add_box(-0.10, 0.10, -1.65, -1.45, 5.26, 5.44, MAT_GLASS, tint=(0.98, 0.92, 0.74))

    # 7. Bright safety lifebuoys mounted on bridge flanks, foredeck winch, bollards, upper-deck railings & radar dome
    for sx in (-1.0, 1.0):
        b.add_box(sx * 1.48 - 0.06, sx * 1.48 + 0.06, -2.15, -1.55, 3.28, 3.88, MAT_CABIN, tint=(0.98, 0.66, 0.56), bevel=0.08)
        # Mooring bollards along bulwark deck
        for by in (-4.4, -1.2, 1.8, 4.2):
            b.add_cylinder((sx * 1.82, by), 1.42, 1.88, 0.09, 0.08, 8, MAT_IRON, tint=(0.76, 0.78, 0.82))
            b.add_cylinder((sx * 1.82, by), 1.86, 1.94, 0.12, 0.11, 8, MAT_IRON, tint=(0.80, 0.82, 0.86))
        # Black/iron vertical rubber hull fenders along waterline topsides
        for fy in (-3.8, -1.8, 0.2, 2.2, 4.0):
            b.add_box(sx * 2.08 - 0.07, sx * 2.08 + 0.07, fy - 0.14, fy + 0.14, 0.15, 1.24, MAT_IRON, tint=(0.68, 0.70, 0.74), bevel=0.03)
        # Upper saloon deck perimeter guardrail stanchions & top rail
        for ry in (-4.4, -3.7, -3.0, -2.3, -1.6, -0.9):
            b.add_cylinder((sx * 1.56, ry), 3.20, 4.02, 0.03, 0.028, 6, MAT_IRON, tint=(0.78, 0.80, 0.84))
        b.add_beam(Vector((sx * 1.56, -4.45, 3.98)), Vector((sx * 1.56, -0.85, 3.98)), 0.045, 0.045, MAT_IRON, tint=(0.82, 0.84, 0.88))
        b.add_beam(Vector((sx * 1.56, -4.45, 3.60)), Vector((sx * 1.56, -0.85, 3.60)), 0.035, 0.035, MAT_IRON, tint=(0.78, 0.80, 0.84))
        # Bridge wing navigation pods
        b.add_box(sx * 1.55 - 0.16, sx * 1.55 + 0.16, -1.55, -0.95, 3.90, 4.38, MAT_CABIN, tint=(0.95, 0.96, 0.98), bevel=0.02)

    # Aft deck stairway with handrail + roof radar dome + ship's anchor on port bow
    for si in range(6):
        sz = 1.48 + si * 0.28
        sy = -0.35 - si * 0.18
        b.add_box(-1.58, -1.10, sy - 0.16, sy + 0.06, sz, sz + 0.08, MAT_IRON, tint=(0.76, 0.78, 0.82))
    b.add_cylinder((0.0, -2.55), 4.60, 4.92, 0.34, 0.30, 12, MAT_CABIN, tint=(0.96, 0.97, 0.99))
    b.add_cylinder((0.0, -2.55), 4.90, 5.06, 0.30, 0.12, 12, MAT_CABIN, tint=(0.96, 0.97, 0.99))
    # Aft stern rescue dinghy cradle on upper roof
    b.add_box(-0.95, 0.95, -4.48, -3.55, 3.22, 3.66, MAT_CABIN, tint=(0.96, 0.76, 0.62), bevel=0.06)

    mats = [
        arch.make_pbr_mat("Fjord_FerryHull", TEX_HULL, roughness=0.52, metallic=0.15),
        arch.make_pbr_mat("Fjord_FerryTimber", arch.TEX_TIMBER, roughness=0.78),
        arch.make_pbr_mat("Fjord_FerryCabin", arch.TEX_PLASTER, roughness=0.62),
        arch.make_pbr_mat("Fjord_FerryIron", arch.TEX_IRON, roughness=0.48, metallic=0.72),
        arch.make_pbr_mat("Fjord_FerryGlass", arch.TEX_GLASS, roughness=0.20),
    ]
    return b.finalize_object(ASSET_ID, mats)


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    force_tex = "--regen-tex" in sys.argv
    ensure_coastal_hull_texture(arch.TEX_DIR, force=force_tex)
    obj = build_ferry_boat()
    tex_map = {
        "hull": TEX_HULL,
        "paint": TEX_HULL,
        "timber": arch.TEX_TIMBER,
        "wood": arch.TEX_TIMBER,
        "cabin": arch.TEX_PLASTER,
        "plaster": arch.TEX_PLASTER,
        "lime": arch.TEX_PLASTER,
        "iron": arch.TEX_IRON,
        "glass": arch.TEX_GLASS,
        "lamp": arch.TEX_GLASS,
    }
    arch.export_and_verify_arch(obj, ASSET_ID, tex_map, expected_min_y=-1.80)
    print("PP_FERRY_BOAT_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
