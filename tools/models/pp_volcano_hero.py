# SPDX-License-Identifier: CC0-1.0
"""Monumental sculpted stratovolcano horizon hero massifs (`pp_volcano_hero` & `pp_volcano_desert`).

Horizon-layer-6 art direction: bold jagged volcanic silhouettes paired with
calm, broad, atmospheric geological strata (zero busy cobblestone/brick grids,
zero neon lava highlights; deep carbon-blackened scorched crater interior).

Uses the uniform equilateral hex-disk + Power-Voronoi cleavage + radial arête
pipeline (`HEX_RINGS = 44`, ~13,992 tris, 1 closed shell, 0 inverted shells,
`-100.0 m` buried concave skirt, `origin_at_base: false`, `lift_m: 0.0`).

Exports two biome-matched stratovolcano hero skins (each 1 clean unified surface,
zero harsh material-boundary seams):
1. `pp_volcano_hero` (for `volcanic.json`: Crater Bore & Cinder Corkscrew):
   - Shared `../textures/rock_volcano_strata.png` (calm dark volcanic ash &
     subtle weathered scoria strata bands, zero cobble grid).
   - Smooth vertex-colour grading: charcoal-slate flanks, warm weathered scoria
     ridges, and a deep carbon-blackened scorched inner crater & breach chute.
2. `pp_volcano_desert` (for `desert.json`: Redrock Caldera & Salt Basin):
   - Shared `../textures/rock_desert_strata.png` (clean horizontal sandstone &
     terracotta mesa striping, zero small crack-grid clutter).
   - Smooth vertex-colour grading: warm horizontal desert sandstone flanks
     blending seamlessly into a dark carbon-scorched caldera interior.

Front hero portrait (breached front caldera notch) faces Blender `+Y` (`glTF -Z`),
matching `plan_catalog_horizon_hero` inward-aiming placement (`hero_scale = 3.4`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_volcano_hero.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pp_massifs import (
    _build_hex_disk_topology,
    _outer_concave_ground,
    dist_to_segment_2d,
    smax_np,
)
from pp_mount_penguin import (
    _angular_arete_np,
    _power_voronoi_planes_np,
    fbm3_np,
    sstep_np,
)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

VOLCANO_STRATA_TEX = "rock_volcano_strata.png"
DESERT_STRATA_TEX = "rock_desert_strata.png"

HEX_RINGS = 44
Z_MIN = -100.0
PRIMARY_PEAK_Z = 276.0
SHARP_ANGLE_DEG = 36.0


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for img in list(bpy.data.images):
        bpy.data.images.remove(img)


# ---------------------------------------------------------------------------
# Calm atmospheric horizon strata textures (512x512 seamless, zero cobble grid)
# ---------------------------------------------------------------------------


def _periodic_noise_2d(n: int, fx: int, fy: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    grid = rng.random((fy, fx), dtype=np.float32)
    u = np.linspace(0.0, float(fx), n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, float(fy), n, endpoint=False, dtype=np.float32)
    x0 = np.floor(u).astype(np.int32) % fx
    y0 = np.floor(v).astype(np.int32) % fy
    x1 = (x0 + 1) % fx
    y1 = (y0 + 1) % fy
    tx = u - np.floor(u)
    ty = v - np.floor(v)
    sx = tx * tx * (3.0 - 2.0 * tx)
    sy = ty * ty * (3.0 - 2.0 * ty)
    g00 = grid[np.ix_(y0, x0)]
    g10 = grid[np.ix_(y0, x1)]
    g01 = grid[np.ix_(y1, x0)]
    g11 = grid[np.ix_(y1, x1)]
    return (g00 * (1.0 - sx[None, :]) + g10 * sx[None, :]) * (1.0 - sy[:, None]) + (
        g01 * (1.0 - sx[None, :]) + g11 * sx[None, :]
    ) * sy[:, None]


def _save_srgb_png(rgb: np.ndarray, path: str) -> None:
    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(rgb, 0.0, 1.0)
    tmp_path = path + ".tmp.png"
    img = bpy.data.images.new(os.path.basename(path), width=w, height=h, alpha=False)
    img.colorspace_settings.name = "sRGB"
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = tmp_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)


def generate_horizon_strata_textures() -> None:
    """Author calm horizontal strata textures with U-encoded smooth carbon-soot crater transition.

    Just like `pp_mount_penguin`'s `rock_snowline.png`:
    - `U` in `[0.0 .. 0.55]`: calm horizontal geological strata (flanks)
    - `U` in `[0.55 .. 1.0]`: smooth transition into deep carbon-blackened volcanic soot (crater interior)
    - `V`: vertical elevation (horizontal geological striping, zero cobble grid).
    """
    n = 512
    u_axis = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)[None, :]
    soot_warp = (_periodic_noise_2d(n, 4, 8, 733) - 0.5) * 0.10
    soot_t = np.clip((u_axis + soot_warp - 0.48) / 0.34, 0.0, 1.0)
    soot_t = soot_t * soot_t * (3.0 - 2.0 * soot_t)

    # Shared carbon-blackened scorched basalt/soot interior (luminance ~0.19..0.24 sRGB, never dead black)
    soot_grain = _periodic_noise_2d(n, 8, 12, 743)
    soot_r = 0.195 + 0.045 * soot_grain
    soot_g = 0.192 + 0.042 * soot_grain
    soot_b = 0.205 + 0.048 * soot_grain

    # 1. `rock_volcano_strata.png`: calm dark volcanic ash & weathered scoria horizontal strata
    bed_a = _periodic_noise_2d(n, 1, 14, 701)
    bed_b = _periodic_noise_2d(n, 2, 26, 709)
    wash = _periodic_noise_2d(n, 4, 6, 719)
    soft_grain = _periodic_noise_2d(n, 12, 12, 727)

    strata = bed_a * 0.58 + bed_b * 0.28 + wash * 0.14
    val = 0.31 + 0.22 * strata + 0.04 * (soft_grain - 0.5)
    scoria_band = np.clip((bed_a - 0.52) / 0.38, 0.0, 1.0)
    vr = val * (0.97 + 0.16 * scoria_band)
    vg = val * (0.96 + 0.03 * scoria_band)
    vb = val * (1.04 - 0.08 * scoria_band)

    vr = vr * (1.0 - soot_t) + soot_r * soot_t
    vg = vg * (1.0 - soot_t) + soot_g * soot_t
    vb = vb * (1.0 - soot_t) + soot_b * soot_t
    _save_srgb_png(np.clip(np.stack([vr, vg, vb], axis=-1), 0.18, 0.76), os.path.join(TEX_DIR, VOLCANO_STRATA_TEX))

    # 2. `rock_desert_strata.png`: clean horizontal desert sandstone & terracotta mesa striping
    #    blending smoothly along U into deep carbon-blackened crater soot.
    d_bed_wide = _periodic_noise_2d(n, 1, 12, 809)
    d_bed_thin = _periodic_noise_2d(n, 1, 28, 811)
    d_bed_accent = _periodic_noise_2d(n, 2, 18, 821)
    d_wash = _periodic_noise_2d(n, 4, 4, 823)
    d_grain = _periodic_noise_2d(n, 10, 16, 827)

    band = d_bed_wide * 0.52 + d_bed_thin * 0.30 + d_bed_accent * 0.18
    deep_clay = np.clip((0.36 - d_bed_wide) / 0.26, 0.0, 1.0)
    pale_sand = np.clip((band - 0.60) / 0.30, 0.0, 1.0)

    dr = 0.76 - 0.16 * deep_clay + 0.11 * pale_sand + 0.04 * (d_wash - 0.5) + 0.025 * (d_grain - 0.5)
    dg = 0.55 - 0.19 * deep_clay + 0.14 * pale_sand + 0.03 * (d_wash - 0.5) + 0.020 * (d_grain - 0.5)
    db = 0.36 - 0.13 * deep_clay + 0.13 * pale_sand + 0.02 * (d_wash - 0.5) + 0.015 * (d_grain - 0.5)

    dr = dr * (1.0 - soot_t) + soot_r * soot_t
    dg = dg * (1.0 - soot_t) + soot_g * soot_t
    db = db * (1.0 - soot_t) + soot_b * soot_t
    _save_srgb_png(np.clip(np.stack([dr, dg, db], axis=-1), 0.18, 0.88), os.path.join(TEX_DIR, DESERT_STRATA_TEX))


# ---------------------------------------------------------------------------
# Monumental Stratovolcano Elevation & Sculpting Field
# ---------------------------------------------------------------------------


def _volcano_buttress_rib(
    px: np.ndarray,
    py: np.ndarray,
    ax: float,
    ay: float,
    za: float,
    bx: float,
    by: float,
    zb: float,
    width_a: float,
    width_b: float,
    curve_bow: float = 0.0,
    power: float = 1.28,
) -> np.ndarray:
    """Sweeping radial volcanic lava arête radiating from rim into foothills."""
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow = curve_bow * np.sin(t * math.pi)
    eff_perp = np.abs(signed - bow)
    vx, vy = bx - ax, by - ay
    seg_len = math.hypot(vx, vy) + 1e-6
    along_raw = ((px - ax) * vx + (py - ay) * vy) / (seg_len * seg_len)
    end_over = np.maximum(0.0, np.maximum(-along_raw, along_raw - 1.0)) * seg_len
    d_eff = np.sqrt(eff_perp * eff_perp + end_over * end_over + 4.5 * 4.5) - 4.5
    w = width_a + (width_b - width_a) * (t ** 0.85)
    z_crest = zb + (za - zb) * ((1.0 - t) ** 1.15)
    return z_crest * np.exp(-((np.maximum(0.0, d_eff) / w) ** power))


def _carve_barranca(
    px: np.ndarray,
    py: np.ndarray,
    ax: float,
    ay: float,
    bx: float,
    by: float,
    width_a: float,
    width_b: float,
    curve_bow: float = 0.0,
) -> np.ndarray:
    """Deep eroded volcanic lahar canyon / gully mask [0..1]."""
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow = curve_bow * np.sin(t * math.pi)
    w = width_a + (width_b - width_a) * t
    along_env = np.sin(np.clip(t, 0.0, 1.0) * math.pi) ** 0.55
    return np.exp(-(((signed - bow) / w) ** 2)) * along_env


def _apply_terraces(z: np.ndarray, benches: list[tuple[float, float, float]], mask: np.ndarray) -> np.ndarray:
    z_out = z.copy()
    for bz, half_band, strength in benches:
        d = (z_out - bz) / half_band
        bell = np.exp(-(d * d))
        z_out = z_out - strength * half_band * np.tanh(d) * bell * mask
    return z_out


def build_volcano_geometry(desert_variant: bool) -> tuple[
    np.ndarray,
    np.ndarray,
    np.ndarray,
    list[tuple[int, int, int]],
    np.ndarray,
    np.ndarray,
]:
    """Return (x, y, z, faces, carbon_mask, gully_mask) for a closed hero volcano."""
    ux, uy, ur, disk_faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    # Organic asymmetric stratovolcano footprint (~700 m wide x ~620 m deep)
    plan_mod = (
        1.0
        + 0.080 * np.cos(2.0 * (ang - 0.22))
        + 0.050 * np.sin(3.0 * ang + 0.65)
        + 0.028 * np.cos(5.0 * ang - 0.45)
    )
    r_warp = ur * (0.86 + 0.14 * (ur ** 1.6))
    scale_r = np.where(ur > 1e-6, r_warp / np.maximum(ur, 1e-6), 0.86)
    x = ux * scale_r * 340.0 * plan_mod
    y = uy * scale_r * 295.0 * plan_mod

    # 1. Sweeping concave stratovolcano main edifice
    rc = np.hypot((x + 6.0) / 295.0, (y - 4.0) / 255.0)
    ac = np.arctan2(y - 4.0, x + 6.0)

    # Jagged caldera rim with 3 soaring volcanic rim horns & dramatic front V-breach (+Y / glTF -Z)
    front_breach = np.exp(-((np.arctan2(np.sin(ac - math.pi * 0.50), np.cos(ac - math.pi * 0.50))) ** 2) / 0.14)
    horn_l = _angular_arete_np(ac, 0.25, 0.46, 0.028)
    horn_r = _angular_arete_np(ac, 2.55, 0.48, 0.028)
    horn_b = _angular_arete_np(ac, -1.45, 0.52, 0.032)
    rim_profile = 218.0 + 62.0 * horn_l + 46.0 * horn_r + 34.0 * horn_b - 60.0 * front_breach

    rim_r = 0.24
    t_out = np.clip((rc - rim_r) / (1.0 - rim_r), 0.0, 1.0)
    outer_cone = rim_profile * ((1.0 - t_out) ** 1.48)

    t_in = np.clip(rc / rim_r, 0.0, 1.0)
    crater_floor = 138.0 + 10.0 * np.sin(ac * 3.0 + 0.5) * t_in - 16.0 * front_breach * (t_in ** 1.4)
    bowl_curve = sstep_np(0.0, 1.0, t_in) ** 1.65
    inner_bowl = crater_floor + (rim_profile - crater_floor) * bowl_curve
    z_cone = np.where(rc >= rim_r, outer_cone, inner_bowl)

    # 2. 9 sweeping radial volcanic arête ribs radiating down the flanks
    rib_specs = [
        (68.0, 26.0, 260.0, 285.0, 128.0, 14.0, 32.0, 76.0, 18.0),
        (-62.0, 34.0, 246.0, -278.0, 118.0, 12.0, 30.0, 74.0, -16.0),
        (36.0, 58.0, 214.0, 138.0, 255.0, 8.0, 26.0, 62.0, 12.0),
        (-34.0, 56.0, 206.0, -128.0, 248.0, 8.0, 26.0, 60.0, -14.0),
        (72.0, -24.0, 254.0, 292.0, -96.0, 14.0, 32.0, 76.0, -14.0),
        (-70.0, -22.0, 240.0, -284.0, -104.0, 12.0, 30.0, 72.0, 15.0),
        (18.0, -68.0, 242.0, 84.0, -256.0, 12.0, 34.0, 78.0, 10.0),
        (-28.0, -66.0, 234.0, -112.0, -252.0, 10.0, 32.0, 74.0, -12.0),
        (158.0, 58.0, 152.0, 305.0, 18.0, 12.0, 38.0, 74.0, -8.0),
    ]
    z_ribs = np.zeros_like(z_cone)
    for spec in rib_specs:
        z_ribs = smax_np(z_ribs, _volcano_buttress_rib(x, y, *spec), k=18.0)
    z = smax_np(z_cone, z_ribs, k=20.0)

    # 3. Broad, grounded flank shoulders (no tiny sharp side fin!)
    pd = np.hypot((x - 182.0) / 130.0, (y - 56.0) / 112.0)
    east_shoulder = 148.0 * np.exp(-1.55 * (pd ** 1.75))
    sd = np.hypot((x + 190.0) / 130.0, (y - 38.0) / 112.0)
    west_shoulder = 134.0 * np.exp(-1.50 * (sd ** 1.75))
    z = smax_np(z, east_shoulder, k=22.0)
    z = smax_np(z, west_shoulder, k=22.0)

    # 4. Eroded radial lahar barrancas / canyons between the ribs
    gully_specs = [
        (0.0, 48.0, 6.0, 265.0, 24.0, 56.0, 10.0),
        (64.0, 42.0, 224.0, 210.0, 18.0, 48.0, -12.0),
        (-62.0, 44.0, -216.0, 206.0, 18.0, 46.0, 14.0),
        (82.0, -6.0, 285.0, -18.0, 20.0, 52.0, 10.0),
        (-82.0, -8.0, -278.0, -22.0, 20.0, 50.0, -10.0),
        (46.0, -62.0, 178.0, -238.0, 20.0, 50.0, -10.0),
        (-48.0, -60.0, -188.0, -234.0, 20.0, 50.0, 10.0),
    ]
    gully_mask = np.zeros_like(z)
    for gspec in gully_specs:
        gully_mask = np.maximum(gully_mask, _carve_barranca(x, y, *gspec))
    z = z - gully_mask * (24.0 + 16.0 * sstep_np(0.20, 0.72, rc))

    # 5. Broad Power-Voronoi geological rock planes (monumental mountain planes, not noisy spikes)
    rock_env = sstep_np(0.08, 0.24, rc) * (1.0 - sstep_np(0.76, 0.96, ur))
    pv_big = _power_voronoi_planes_np(x, y, z, cell_size=118.0, z_stretch=0.48, shear_x=0.22, shear_y=-0.16, salt=41.7)
    pv_med = _power_voronoi_planes_np(x, y, z, cell_size=64.0, z_stretch=0.54, shear_x=-0.18, shear_y=0.24, salt=83.2)
    macro_noise = fbm3_np(x * 0.0080, y * 0.0080, z * 0.010, salt=19.4) - 0.5
    z = z + (pv_big * 15.0 + pv_med * 7.5 + macro_noise * 12.0) * rock_env

    if desert_variant:
        mesa_mask = sstep_np(0.32, 0.85, ur) * (1.0 - sstep_np(115.0, 180.0, z))
        z = _apply_terraces(
            z,
            [(36.0, 12.0, 0.42), (72.0, 14.0, 0.38), (108.0, 14.0, 0.32)],
            mesa_mask,
        )

    # 6. Concave outer ground sweep & peak normalization
    z = np.maximum(0.0, z) * _outer_concave_ground(ur, start_u=0.54, power=1.52)
    peak_now = float(np.max(z))
    if peak_now > 1.0:
        z = z * (PRIMARY_PEAK_Z / peak_now)

    # Smooth carbon-blackened scorched crater bowl & upper front breach throat mask [0..1]
    front_chute = _carve_barranca(x, y, 0.0, 22.0, 4.0, 160.0, 28.0, 44.0, 6.0)
    inner_bowl_mask = 1.0 - sstep_np(rim_r * 0.78, rim_r * 1.32, rc)
    carbon_mask = np.clip(
        inner_bowl_mask + front_chute * sstep_np(82.0, 175.0, z) * 0.85,
        0.0,
        1.0,
    )

    # 7. Append 4 flared concave buried apron skirt rings to Z = -100.0 m + flat closed bottom cap
    x_list = list(x)
    y_list = list(y)
    z_list = list(z)
    carb_list = list(carbon_mask)
    gul_list = list(gully_mask)
    faces = list(disk_faces)

    prev_ring = list(outer_ids)
    for rad_mul, z_val in [(1.055, -22.0), (1.115, -48.0), (1.180, -76.0), (1.240, Z_MIN)]:
        new_ring: list[int] = []
        for oid in outer_ids:
            idx_new = len(x_list)
            x_list.append(float(x[oid]) * rad_mul)
            y_list.append(float(y[oid]) * rad_mul)
            z_list.append(z_val)
            carb_list.append(0.0)
            gul_list.append(0.0)
            new_ring.append(idx_new)
        m = len(prev_ring)
        for i in range(m):
            j = (i + 1) % m
            faces.append((prev_ring[i], new_ring[i], new_ring[j]))
            faces.append((prev_ring[i], new_ring[j], prev_ring[j]))
        prev_ring = new_ring

    bot_center = len(x_list)
    x_list.append(0.0)
    y_list.append(0.0)
    z_list.append(Z_MIN)
    carb_list.append(0.0)
    gul_list.append(0.0)
    m = len(prev_ring)
    for i in range(m):
        j = (i + 1) % m
        faces.append((bot_center, prev_ring[j], prev_ring[i]))

    return (
        np.array(x_list, dtype=np.float64),
        np.array(y_list, dtype=np.float64),
        np.array(z_list, dtype=np.float64),
        faces,
        np.array(carb_list, dtype=np.float64),
        np.array(gul_list, dtype=np.float64),
    )


def make_material(name: str, tex_name: str) -> bpy.types.Material:
    tex_path = os.path.join(TEX_DIR, tex_name)
    if not os.path.isfile(tex_path):
        raise RuntimeError(f"Missing shared texture {tex_path}")
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Metallic"].default_value = 0.0

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)

    vcol = nt.nodes.new("ShaderNodeVertexColor")
    vcol.layer_name = "Col"

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0

    nt.links.new(tex.outputs["Color"], mix.inputs[6])
    nt.links.new(vcol.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def build_volcano_object(asset_id: str, desert_variant: bool) -> bpy.types.Object:
    xs, ys, zs, faces, carb_mask, gully_mask = build_volcano_geometry(desert_variant)
    tex_name = DESERT_STRATA_TEX if desert_variant else VOLCANO_STRATA_TEX
    mat_name = "Desert_Volcano_Strata" if desert_variant else "Volcano_Ash_Strata"
    mat = make_material(mat_name, tex_name)

    bm = bmesh.new()
    verts = [bm.verts.new((float(xs[i]), float(ys[i]), float(zs[i]))) for i in range(len(xs))]
    bm.verts.ensure_lookup_table()
    for a, b, c in faces:
        try:
            f = bm.faces.new((verts[a], verts[b], verts[c]))
            f.smooth = True
        except ValueError:
            pass

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()

    sharp_rad = math.radians(SHARP_ANGLE_DEG)
    for e in bm.edges:
        if len(e.link_faces) == 2:
            e.smooth = e.calc_face_angle(0.0) < sharp_rad
        else:
            e.smooth = False

    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.new("Col")

    # Broad horizontal-strata V + U-encoded smooth carbon-soot crater transition
    uv_scale_v = 1.0 / 230.0

    for f in bm.faces:
        for loop in f.loops:
            v = loop.vert
            vi = v.index
            p = v.co
            n = v.normal

            h_t = clamp((p.z + 25.0) / (PRIMARY_PEAK_Z + 25.0), 0.0, 1.0)
            sun_t = clamp((n.z * 0.52 + n.x * 0.36 + n.y * 0.30 + 0.42) / 1.38, 0.0, 1.0)
            gul = float(gully_mask[vi])
            carb = float(carb_mask[vi])

            # U encodes smooth flank-strata -> carbon-blackened crater transition (no harsh seam!)
            u_c = clamp(0.14 + 0.78 * carb, 0.08, 0.94)
            wave = 0.014 * math.sin(p.x * 0.011 + p.y * 0.009)
            v_c = p.z * uv_scale_v + wave + 0.5
            loop[uv_layer].uv = (u_c, v_c)

            if desert_variant:
                # Warm sunlit sandstone flanks + subtle canyon gully shading (linear COLOR_0 >= 0.30)
                flank_r = 0.90 + 0.08 * sun_t - 0.11 * gul
                flank_g = 0.86 + 0.08 * sun_t - 0.13 * gul
                flank_b = 0.82 + 0.08 * sun_t - 0.10 * gul
                # Quiet dark soot shading inside the carbon-blackened crater (no highlights!)
                soot_r, soot_g, soot_b = 0.60, 0.60, 0.63
                r = flank_r * (1.0 - carb) + soot_r * carb
                g = flank_g * (1.0 - carb) + soot_g * carb
                b = flank_b * (1.0 - carb) + soot_b * carb
            else:
                flank_v = 0.76 + 0.18 * sun_t + 0.05 * h_t - 0.11 * gul
                scoria = clamp((h_t - 0.28) / 0.55, 0.0, 1.0) * (1.0 - carb)
                flank_r = flank_v * (0.98 + 0.09 * scoria)
                flank_g = flank_v * (0.97 + 0.02 * scoria)
                flank_b = flank_v * (1.03 - 0.05 * scoria)
                soot_r, soot_g, soot_b = 0.59, 0.59, 0.62
                r = flank_r * (1.0 - carb) + soot_r * carb
                g = flank_g * (1.0 - carb) + soot_g * carb
                b = flank_b * (1.0 - carb) + soot_b * carb

            loop[col_layer] = (clamp(r, 0.58, 0.96), clamp(g, 0.58, 0.94), clamp(b, 0.58, 0.94), 1.0)

    mesh = bpy.data.meshes.new(asset_id)
    bm.to_mesh(mesh)
    bm.free()
    if len(mesh.color_attributes) > 0:
        mesh.color_attributes.active_color_index = 0
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(asset_id, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    mod = obj.modifiers.new("SharpCreases", "EDGE_SPLIT")
    mod.use_edge_angle = False
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.select_set(False)
    return obj


def _read_accessor(doc: dict, blob: bytes, acc_idx: int) -> np.ndarray:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    count = acc["count"]
    comp_map = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    ncomp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    dtype = comp_map[acc["componentType"]]
    ncomp = ncomp_map[acc["type"]]
    itemsize = np.dtype(dtype).itemsize
    stride = bv.get("byteStride", ncomp * itemsize)
    if stride == ncomp * itemsize:
        arr = np.frombuffer(blob, dtype=dtype, count=count * ncomp, offset=offset).reshape(count, ncomp)
    else:
        arr = np.zeros((count, ncomp), dtype=dtype)
        for i in range(count):
            arr[i] = np.frombuffer(blob, dtype=dtype, count=ncomp, offset=offset + i * stride)
    if acc.get("normalized", False) and np.issubdtype(dtype, np.integer):
        arr = arr.astype(np.float32) / float(np.iinfo(dtype).max)
    return arr if ncomp > 1 else arr[:, 0]


def export_and_verify(obj: bpy.types.Object, tex_name: str, mat_name: str) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{obj.name}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
        filepath=path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
    )

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    uri = f"../textures/{tex_name}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
    doc["images"] = [{"name": tex_name, "uri": uri}]
    if doc.get("textures"):
        doc["textures"] = [{**doc["textures"][0], "source": 0}]

    for mat in doc.get("materials", []):
        mat["name"] = mat_name
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.92

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    if "COLOR_0" not in attrs or "COLOR_1" in attrs:
        raise RuntimeError(f"{obj.name}: bad color attrs {list(attrs.keys())}")
    pos = _read_accessor(doc, blob, attrs["POSITION"])
    col = _read_accessor(doc, blob, attrs["COLOR_0"])[:, :3]
    idx = _read_accessor(doc, blob, prim["indices"]).astype(np.int32).reshape(-1, 3)

    tris = int(idx.shape[0])
    v0, v1, v2 = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    vol6 = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))))
    c0_min, c0_max = float(col.min()), float(col.max())

    if vol6 <= 0.0:
        raise RuntimeError(f"{obj.name}: inverted shell signed volume {vol6}")
    if c0_min < 0.27:
        raise RuntimeError(f"{obj.name}: linear COLOR_0 min {c0_min:.3f} < 0.27")

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    size = maxs - mins
    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))

    return {
        "id": obj.name,
        "triangles": tris,
        "height_m": round(float(size[1]), 3),
        "above_ground_m": round(float(maxs[1]), 3),
        "buried_depth_m": round(float(-mins[1]), 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_size_m": [round(float(v), 3) for v in size],
        "c0_linear": [round(c0_min, 3), round(c0_max, 3)],
        "signed_volume_positive": vol6 > 0.0,
        "material": mat_name,
        "uri": uri,
    }


def render_preview(obj: bpy.types.Object, out_path: str, desert_variant: bool) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    bpy.ops.mesh.primitive_plane_add(size=3200.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("PreviewFloor")
    bsdf = fmat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (
            (0.45, 0.28, 0.16, 1.0) if desert_variant else (0.10, 0.09, 0.095, 1.0)
        )
        bsdf.inputs["Roughness"].default_value = 0.96
    floor.data.materials.append(fmat)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 680
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.view_settings.view_transform = "Standard"

    world = scene.world or bpy.data.worlds.new("VolcanoPreview")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.64, 0.72, 0.80, 1.0) if desert_variant else (0.56, 0.64, 0.72, 1.0)
        bg.inputs[1].default_value = 0.92

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.2
    sun.data.color = (1.0, 0.92, 0.78)
    sun.rotation_euler = (math.radians(56), 0.0, math.radians(128))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 920.0
    cam.location = Vector((-120.0, 1250.0, 265.0))
    centre = Vector((0.0, 0.0, 118.0))
    fwd = (centre - cam.location).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.clip_start = 1.0
    cam.data.clip_end = 5000.0
    scene.camera = cam
    bpy.ops.render.render(write_still=True)


def main() -> None:
    clear_scene()
    generate_horizon_strata_textures()

    stats = []
    volc_obj = build_volcano_object("pp_volcano_hero", desert_variant=False)
    stats.append(export_and_verify(volc_obj, VOLCANO_STRATA_TEX, "Volcano_Ash_Strata"))
    render_preview(volc_obj, os.path.join(PREVIEW_DIR, "pp_volcano_hero.png"), desert_variant=False)

    clear_scene()
    desert_obj = build_volcano_object("pp_volcano_desert", desert_variant=True)
    stats.append(export_and_verify(desert_obj, DESERT_STRATA_TEX, "Desert_Volcano_Strata"))
    render_preview(desert_obj, os.path.join(PREVIEW_DIR, "pp_volcano_desert.png"), desert_variant=True)

    stats_path = os.path.join(ROOT, "target", "pp_volcano_hero_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")

    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
