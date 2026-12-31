# SPDX-License-Identifier: CC0-1.0
"""Nordic fjord harbour light beacon (`pp_harbour_light`) + shared `glass_harbour_lamp.png`.

Spec (`docs/courses/fjord-kit.md`, `docs/courses/fjord-shelf.md`):
- Role: Start-cone fjord quay beacon light (replaces desert `pp_lookout_tower`).
- Target above-ground height: 14.8 m finial; footprint ~4.6 x 4.6 m.
- Buried battered ashlar stone plinth & descending doorway sub-stairs to Z = -1.60 m.
- Triangle budget: 2,000-4,000 tris, 0 inverted shells, linear COLOR_0 >= 0.27.
- Silhouette: battered fjord-ashlar octagonal plinth, crisp sea-whitewashed tapered
  tower shaft with a bold red-ochre coastal daymark band, cantilevered forged-iron
  gallery deck & railing balustrade, glowing Fresnel lantern glass room, bell-cast
  dark iron cupola dome, and weathervane spire.
- Authors shared 512x512 `glass_harbour_lamp.png`. Reuses `stone_fjord_ashlar.png`,
  `plaster_fjord_lime.png`, `wood_tar_timber.png`, `mat_forged_iron.png` read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_harbour_light.py"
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

ASSET_ID = "pp_harbour_light"
TEX_LAMP = "glass_harbour_lamp.png"

MAT_STONE = 0
MAT_PLASTER = 1
MAT_TIMBER = 2
MAT_IRON = 3
MAT_LAMP = 4


def ensure_harbour_lamp_texture(tex_dir: str = arch.TEX_DIR, force: bool = False) -> str:
    """Author shared 512x512 warm luminous Fresnel beacon glass `glass_harbour_lamp.png`."""
    tex_path = os.path.join(tex_dir, TEX_LAMP)
    if os.path.isfile(tex_path) and not force:
        return tex_path
    os.makedirs(tex_dir, exist_ok=True)
    n = 512
    yy = np.linspace(0.0, 1.0, n, endpoint=False)[:, None]
    xx = np.linspace(0.0, 1.0, n, endpoint=False)[None, :]
    glow = noise_lib._fbm_periodic_grid(n, 6, 6, 2, seed=8521)

    # Horizontal Fresnel prism lens rings + warm golden lantern core glow
    rings = 0.5 + 0.5 * np.sin(yy * math.tau * 9.0)
    core_v = np.exp(-((yy - 0.50) / 0.34) ** 2)
    c_edge = np.array([0.52, 0.62, 0.66], dtype=np.float32)  # cool reflected fjord sky rim
    c_warm = np.array([0.94, 0.80, 0.44], dtype=np.float32)  # warm beacon lamp glow
    c_core = np.array([0.98, 0.92, 0.72], dtype=np.float32)

    rgb = c_edge * (1.0 - core_v[..., None]) + c_warm * core_v[..., None]
    rgb = rgb * (0.86 + 0.14 * rings[..., None]) + c_core * (core_v[..., None] * 0.22 * glow[..., None])

    # Crisp brass/iron glazing mullion grid
    bar_v = (np.abs(((xx * 4.0) % 1.0) - 0.5) > 0.455).astype(np.float32)
    bar_h = (np.abs(((yy * 3.0) % 1.0) - 0.5) > 0.465).astype(np.float32)
    bar = np.maximum(bar_v, bar_h)[..., None]
    rgb = rgb * (1.0 - bar * 0.62) + np.array([0.28, 0.31, 0.34], dtype=np.float32) * (bar * 0.62)

    rgb = np.clip(rgb, 0.24, 0.92)
    img = bpy.data.images.new(name="_harbour_lamp_tmp", width=n, height=n, alpha=True)
    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = tex_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {tex_path}")
    return tex_path


def octagon_xy(radius: float, rot_rad: float = math.pi / 8.0) -> list[tuple[float, float]]:
    return [
        (radius * math.cos(rot_rad + i * math.tau / 8.0), radius * math.sin(rot_rad + i * math.tau / 8.0))
        for i in range(8)
    ]


def build_harbour_light() -> bpy.types.Object:
    """14.8 m Nordic fjord harbour beacon light with battered plinth (-1.60 m) & sub-stairs."""
    b = arch.ArchBuilder()
    foot_z = -1.60
    plinth_top = 2.10
    shaft_top = 10.60
    gallery_z = 10.85
    lantern_top = 12.95
    dome_top = 14.05

    # 1. Heavy battered octagonal fjord-ashlar stone foundation plinth (-1.60 .. +2.10 m)
    b.add_prism(octagon_xy(2.38), foot_z, 0.20, MAT_STONE, tint=(0.86, 0.90, 0.94), taper_top=0.96, smooth_sides=False)
    b.add_prism(octagon_xy(2.28), 0.18, plinth_top - 0.18, MAT_STONE, tint=(0.90, 0.93, 0.96), taper_top=0.90, smooth_sides=False)
    # Beveled ashlar cap collar
    b.add_prism(octagon_xy(2.14), plinth_top - 0.20, plinth_top + 0.08, MAT_STONE, tint=(0.95, 0.97, 0.99), taper_top=0.97, smooth_sides=False)

    # 2. Tapered octagonal Nordic whitewashed lighthouse shaft with bold coastal daymark band!
    # Lower white band (2.06 .. 6.20 m)
    b.add_prism(octagon_xy(1.94), plinth_top + 0.04, 6.20, MAT_PLASTER, tint=(0.96, 0.97, 0.99), taper_top=0.86, smooth_sides=False)
    # Bold Nordic rust-red coastal daymark band (6.18 .. 8.35 m) — reads from 2 km across the fjord!
    b.add_prism(octagon_xy(1.68), 6.18, 8.35, MAT_PLASTER, tint=(0.96, 0.62, 0.58), taper_top=0.92, smooth_sides=False)
    # Upper white band (8.33 .. 10.35 m)
    b.add_prism(octagon_xy(1.55), 8.33, 10.35, MAT_PLASTER, tint=(0.96, 0.97, 0.99), taper_top=0.92, smooth_sides=False)

    # Recessed slit stairwell windows up the shaft
    for wz, ang in ((4.2, 0.0), (7.0, math.pi * 0.5), (9.1, math.pi)):
        wx = math.cos(ang) * 1.62
        wy = math.sin(ang) * 1.62
        b.add_box(wx - 0.22, wx + 0.22, wy - 0.22, wy + 0.22, wz, wz + 0.88, MAT_IRON, tint=(0.76, 0.78, 0.82))
        b.add_box(wx - 0.14, wx + 0.14, wy - 0.24, wy + 0.24, wz + 0.08, wz + 0.80, MAT_LAMP, tint=(0.94, 0.88, 0.76))

    # 3. Corbelled stone cornice, 8 forged-iron gallery brackets & cantilevered gallery deck (10.32 .. 10.95 m)
    b.add_prism(octagon_xy(1.48), 10.32, 10.64, MAT_STONE, tint=(0.92, 0.94, 0.97), taper_top=1.22, smooth_sides=False)
    b.add_prism(octagon_xy(1.86), 10.62, gallery_z + 0.12, MAT_STONE, tint=(0.94, 0.96, 0.98), taper_top=1.08, smooth_sides=False)
    for i in range(8):
        a = (i / 8.0) * math.tau
        ca, sa = math.cos(a), math.sin(a)
        b.add_beam(Vector((ca * 1.44, sa * 1.44, 9.88)), Vector((ca * 1.94, sa * 1.94, 10.66)), 0.10, 0.12, MAT_IRON, tint=(0.76, 0.78, 0.82))
        # Stone plinth buttress ribs at base
        b.add_box(ca * 2.15 - 0.18, ca * 2.15 + 0.18, sa * 2.15 - 0.18, sa * 2.15 + 0.18, foot_z, 1.92, MAT_STONE, tint=(0.88, 0.91, 0.94), bevel=0.03)

    # 16 forged-iron gallery stanchions + twin horizontal balustrade rails
    n_posts = 16
    rail_r = 1.94
    for i in range(n_posts):
        a0 = (i / n_posts) * math.tau
        a1 = ((i + 1) / n_posts) * math.tau
        p0 = Vector((math.cos(a0) * rail_r, math.sin(a0) * rail_r, gallery_z + 0.10))
        p1 = Vector((math.cos(a1) * rail_r, math.sin(a1) * rail_r, gallery_z + 0.10))
        b.add_cylinder((p0.x, p0.y), gallery_z + 0.08, gallery_z + 1.12, 0.035, 0.032, 6, MAT_IRON, tint=(0.76, 0.78, 0.82))
        b.add_beam(p0 + Vector((0, 0, 0.52)), p1 + Vector((0, 0, 0.52)), 0.04, 0.04, MAT_IRON, tint=(0.76, 0.78, 0.82))
        b.add_beam(p0 + Vector((0, 0, 1.00)), p1 + Vector((0, 0, 1.00)), 0.055, 0.055, MAT_IRON, tint=(0.80, 0.82, 0.86))

    # 4. Iron lantern murette base + glowing octagonal Fresnel lantern room (10.95 .. 12.95 m)!
    b.add_prism(octagon_xy(1.36), gallery_z + 0.08, 11.48, MAT_IRON, tint=(0.78, 0.80, 0.84), taper_top=0.98, smooth_sides=False)
    b.add_prism(octagon_xy(1.24), 11.46, lantern_top, MAT_LAMP, tint=(1.0, 0.98, 0.90), taper_top=1.0, smooth_sides=False)
    # 8 forged-iron lantern corner mullions
    for i in range(8):
        a = math.pi / 8.0 + i * math.tau / 8.0
        b.add_cylinder((math.cos(a) * 1.28, math.sin(a) * 1.28), 11.46, lantern_top + 0.06, 0.055, 0.055, 6, MAT_IRON, tint=(0.76, 0.78, 0.82))

    # 5. Bell-cast dark iron cupola dome + finial spire (+14.80 m!)
    b.add_prism(octagon_xy(1.44), lantern_top - 0.04, lantern_top + 0.14, MAT_IRON, tint=(0.76, 0.78, 0.82), taper_top=1.04, smooth_sides=False)
    b.add_cylinder((0.0, 0.0), lantern_top + 0.12, lantern_top + 0.62, 1.38, 0.94, 12, MAT_IRON, tint=(0.82, 0.64, 0.60))  # Classic coastal red-iron dome
    b.add_cylinder((0.0, 0.0), lantern_top + 0.60, dome_top, 0.94, 0.24, 12, MAT_IRON, tint=(0.82, 0.64, 0.60))
    # Copper/iron ventilator ball & finial spire to exact +14.80 m
    b.add_cylinder((0.0, 0.0), dome_top - 0.04, dome_top + 0.26, 0.26, 0.20, 10, MAT_IRON, tint=(0.88, 0.82, 0.70))
    b.add_cylinder((0.0, 0.0), dome_top + 0.24, 14.80, 0.045, 0.015, 6, MAT_IRON, tint=(0.80, 0.82, 0.86))
    b.add_box(-0.42, 0.42, -0.025, 0.025, 14.44, 14.52, MAT_IRON, tint=(0.82, 0.84, 0.88))

    # 6. Storm-proof recessed entrance door + stone surround + solid descending sub-stairs to -1.60 m!
    # Door faces +Y (glTF -Z)
    y_door = 2.02
    b.add_box(-0.68, 0.68, y_door - 0.36, y_door + 0.20, foot_z, 2.75, MAT_STONE, tint=(0.90, 0.93, 0.96), bevel=0.03)
    b.add_box(-0.50, 0.50, y_door + 0.14, y_door + 0.24, 0.55, 2.48, MAT_TIMBER, tint=(0.88, 0.66, 0.58))
    for hz in (0.95, 2.05):
        b.add_box(-0.46, 0.40, y_door + 0.22, y_door + 0.27, hz - 0.04, hz + 0.04, MAT_IRON)
    # Stone stoop + descending sub-stairs from threshold (+0.52 m) all the way down to -1.60 m
    b.add_box(-0.84, 0.84, y_door + 0.14, y_door + 0.94, foot_z, 0.52, MAT_STONE, tint=(0.90, 0.93, 0.96), bevel=0.02)
    n_steps = 10
    for si in range(n_steps):
        sz = 0.52 - (si + 1) * ((0.52 - foot_z) / n_steps)
        if sz <= foot_z + 0.04:
            continue
        sy0 = y_door + 0.94 + si * 0.28
        b.add_box(-0.68, 0.68, sy0, sy0 + 0.28, foot_z, sz, MAT_STONE, tint=(0.88, 0.91, 0.94), bevel=0.015)

    mats = [
        arch.make_pbr_mat("Fjord_LightStone", arch.TEX_STONE, roughness=0.82),
        arch.make_pbr_mat("Fjord_LightPlaster", arch.TEX_PLASTER, roughness=0.86),
        arch.make_pbr_mat("Fjord_LightTimber", arch.TEX_TIMBER, roughness=0.78),
        arch.make_pbr_mat("Fjord_LightIron", arch.TEX_IRON, roughness=0.46, metallic=0.72),
        arch.make_pbr_mat("Fjord_HarbourLamp", TEX_LAMP, roughness=0.18),
    ]
    return b.finalize_object(ASSET_ID, mats)


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    force_tex = "--regen-tex" in sys.argv
    ensure_harbour_lamp_texture(arch.TEX_DIR, force=force_tex)
    obj = build_harbour_light()
    tex_map = {
        "stone": arch.TEX_STONE,
        "ashlar": arch.TEX_STONE,
        "plaster": arch.TEX_PLASTER,
        "lime": arch.TEX_PLASTER,
        "timber": arch.TEX_TIMBER,
        "wood": arch.TEX_TIMBER,
        "iron": arch.TEX_IRON,
        "lamp": TEX_LAMP,
        "glass": TEX_LAMP,
    }
    arch.export_and_verify_arch(obj, ASSET_ID, tex_map, expected_min_y=-1.60)
    print("PP_HARBOUR_LIGHT_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
