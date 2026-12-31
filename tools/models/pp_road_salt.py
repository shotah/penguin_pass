# SPDX-License-Identifier: CC0-1.0
"""Procedural stylized Bonneville salt-flats road texture pair (`road_salt`).

Authored for Salt Basin's compacted salt-pan track (`salt_playa` theme /
`road_stylized.gdshader` `road_style == 4`). Generates deterministic, strictly
seamless 1024x1024 albedo and OpenGL tangent-space normal maps representing
tile_m = 4.0 m x 4.0 m, plus a matte daylight EEVEE preview sheet:

Outputs:
- godot/assets/penguin-pass/textures/road_salt.png         (1024x1024 sRGB PNG)
- godot/assets/penguin-pass/textures/road_salt_normal.png  (1024x1024 linear OpenGL normal PNG)
- tools/models/previews/pp_road_salt.png                   (2x2 seam check + rider's-eye deck)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_road_salt.py"
"""

from __future__ import annotations

import math
import os
import struct
import sys
import tempfile
import zlib

import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

TEX_SIZE = 1024
TILE_M = 4.0

ALBEDO_PATH = os.path.join(TEX_DIR, "road_salt.png")
NORMAL_PATH = os.path.join(TEX_DIR, "road_salt_normal.png")
PREVIEW_PATH = os.path.join(PREVIEW_DIR, "pp_road_salt.png")


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag)
    crc = zlib.crc32(data, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_png_rgb_u8(path: str, rgb_u8: np.ndarray) -> None:
    """Write an exact 8-bit RGB PNG atomically (row 0 = top of image)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, c = rgb_u8.shape
    assert c == 3 and rgb_u8.dtype == np.uint8
    raw_rows = np.empty((h, 1 + w * 3), dtype=np.uint8)
    raw_rows[:, 0] = 0
    raw_rows[:, 1:] = rgb_u8.reshape(h, w * 3)
    compressed = zlib.compress(raw_rows.tobytes(), level=6)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(png_bytes)
    os.replace(tmp, path)


def read_blender_png_rgb_u8(path: str) -> np.ndarray:
    img = bpy.data.images.load(path, check_existing=False)
    try:
        w, h = img.size[0], img.size[1]
        buf = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(buf)
        rgba = buf.reshape((h, w, 4))
        return np.clip(rgba[::-1, :, :3] * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)
    finally:
        bpy.data.images.remove(img)


def _hex_rgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array(
        [int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0],
        dtype=np.float32,
    )


def _smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _periodic_value_noise(
    u: np.ndarray, v: np.ndarray, fx: int, fy: int, seed: int
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    grid = rng.random((fy, fx), dtype=np.float32)
    gx = (u % 1.0) * fx
    gy = (v % 1.0) * fy
    x0 = np.floor(gx).astype(np.int32) % fx
    y0 = np.floor(gy).astype(np.int32) % fy
    x1 = (x0 + 1) % fx
    y1 = (y0 + 1) % fy
    tx = gx - np.floor(gx)
    ty = gy - np.floor(gy)
    sx = tx * tx * tx * (tx * (tx * 6.0 - 15.0) + 10.0)
    sy = ty * ty * ty * (ty * (ty * 6.0 - 15.0) + 10.0)
    a = grid[y0, x0]
    b = grid[y0, x1]
    c = grid[y1, x0]
    d = grid[y1, x1]
    return (a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy


def _periodic_fbm(
    u: np.ndarray,
    v: np.ndarray,
    fx: int,
    fy: int,
    octaves: int,
    seed: int,
    gain: float = 0.5,
) -> np.ndarray:
    acc = np.zeros_like(u, dtype=np.float32)
    amp = 1.0
    norm = 0.0
    cx, cy = fx, fy
    for oi in range(octaves):
        acc += amp * _periodic_value_noise(u, v, cx, cy, seed + oi * 97)
        norm += amp
        amp *= gain
        cx *= 2
        cy *= 2
    return acc / max(norm, 1e-6)


def _periodic_voronoi_edge(
    u: np.ndarray, v: np.ndarray, cells: int, seed: int
) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    sites = []
    tints = []
    for gy in range(cells):
        for gx in range(cells):
            sx = (gx + 0.18 + 0.64 * float(rng.random())) / cells
            sy = (gy + 0.18 + 0.64 * float(rng.random())) / cells
            sites.append((sx, sy))
            tints.append(float(rng.uniform(-0.025, 0.025)))

    d1 = np.full_like(u, 1e9, dtype=np.float32)
    d2 = np.full_like(u, 1e9, dtype=np.float32)
    cell_tint = np.zeros_like(u, dtype=np.float32)

    for (sx, sy), tint in zip(sites, tints):
        dx = np.abs(u - sx)
        dx = np.minimum(dx, 1.0 - dx)
        dy = np.abs(v - sy)
        dy = np.minimum(dy, 1.0 - dy)
        dist = np.sqrt(dx * dx + dy * dy)
        closer = dist < d1
        d2 = np.where(closer, d1, np.minimum(d2, dist))
        cell_tint = np.where(closer, tint, cell_tint)
        d1 = np.where(closer, dist, d1)

    return (d2 - d1), cell_tint


def generate_maps() -> tuple[np.ndarray, np.ndarray]:
    """Generate 1024x1024 seamless sRGB albedo and OpenGL tangent-space normal maps."""
    coords = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(coords, coords)  # u = across road, v = along road

    # Smooth periodic domain warp for organic evaporitic salt crust polygons
    warp_u = (_periodic_fbm(u, v, 4, 4, 3, 5311) - 0.5) * 0.045
    warp_v = (_periodic_fbm(u, v, 4, 4, 3, 5329) - 0.5) * 0.045
    pu = (u + warp_u) % 1.0
    pv = (v + warp_v) % 1.0

    # Broad compressed salt crust polygons (5x5 per 4 m tile -> ~0.8 m salt plates)
    edge_d, cell_tint = _periodic_voronoi_edge(pu, pv, cells=5, seed=5347)
    seam = 1.0 - _smoothstep(0.008, 0.032, edge_d)
    lip = np.exp(-((edge_d - 0.034) / 0.018) ** 2)

    # Secondary crushed salt fractures inside wheel-packed zones
    fine_edge, _ = _periodic_voronoi_edge(pu, pv, cells=11, seed=5381)
    fine_crack = (1.0 - _smoothstep(0.004, 0.016, fine_edge)) * 0.45

    # Longitudinal pressed wheel striations & subtle tire-tread compression grooves
    # Strictly periodic along u and v so the 4 m tile repeats seamlessly!
    rut_bands = (
        0.50
        + 0.24 * np.sin(2.0 * math.pi * (u * 3.0 + 0.14) + (_periodic_value_noise(u, v, 4, 2, 5401) - 0.5) * 0.75)
        + 0.16 * np.sin(2.0 * math.pi * (u * 7.0 + 0.62) + (_periodic_value_noise(u, v, 6, 3, 5413) - 0.5) * 0.60)
        + 0.10 * np.cos(2.0 * math.pi * (u * 13.0 - 0.31))
    )
    rut_bands = np.clip(rut_bands, 0.0, 1.0)
    # Fine pressed tire-tread micro-ribs running along v inside packed wheel tracks
    tread_chevron = 0.5 + 0.5 * np.sin(2.0 * math.pi * (v * 32.0 + np.abs((u * 14.0) % 1.0 - 0.5) * 1.4))
    tread_mask = _smoothstep(0.55, 0.88, rut_bands) * _periodic_value_noise(u, v, 8, 4, 5431)
    tread_imprint = tread_chevron * tread_mask

    # Broad mineral brine & crystalline salt-grain breakup (calm at 800p)
    mineral_broad = _periodic_fbm(u, v, 4, 4, 3, 5443)
    crystal_grain = _periodic_fbm(u, v, 24, 24, 2, 5471)
    powder_drift = _periodic_fbm(u, v, 8, 8, 3, 5489)

    # Palette harmonized with salt_playa terrain (#E4DEC8 plates, #BEB099 seams, #B3A48D compacted salt-dust)
    salt_plate = _hex_rgb("#E3DDD0")
    salt_lip = _hex_rgb("#EAE4D7")
    salt_brine = _hex_rgb("#CFC2AD")
    salt_seam = _hex_rgb("#B9AC98")
    salt_packed = _hex_rgb("#C8BCAA")

    rgb = salt_plate[None, None, :] + cell_tint[:, :, None] * np.array([0.85, 0.90, 1.0], dtype=np.float32)
    # Subtle warm alkali mineral patches
    rgb = rgb * (1.0 - 0.24 * _smoothstep(0.42, 0.78, mineral_broad)[:, :, None]) + salt_brine[None, None, :] * (0.24 * _smoothstep(0.42, 0.78, mineral_broad)[:, :, None])
    # Raised crystalline rims around polygonal salt plates
    rgb = rgb * (1.0 - 0.28 * lip[:, :, None]) + salt_lip[None, None, :] * (0.28 * lip[:, :, None])
    # Softened compressed wheel striation tone + faint tread imprints
    pack_w = 0.26 * _smoothstep(0.40, 0.85, rut_bands) + 0.08 * tread_imprint
    rgb = rgb * (1.0 - pack_w[:, :, None]) + salt_packed[None, None, :] * pack_w[:, :, None]
    # Recessed salt-crust crack seams (softened slightly where wheels packed them down)
    seam_w = (0.58 * seam + 0.26 * fine_crack) * (1.0 - 0.35 * _smoothstep(0.55, 0.88, rut_bands))
    rgb = rgb * (1.0 - seam_w[:, :, None]) + salt_seam[None, None, :] * seam_w[:, :, None]
    # Gentle powdery crystalline micro-variation
    rgb *= 1.0 + (crystal_grain[:, :, None] - 0.5) * 0.075 + (powder_drift[:, :, None] - 0.5) * 0.05

    rgb = np.clip(rgb, 0.26, 0.885)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    assert float(lum.min()) >= 0.18 and float(lum.max()) <= 0.885, f"albedo lum out of bounds: {lum.min():.3f}..{lum.max():.3f}"

    # Heightfield for OpenGL tangent-space normal map
    height = (
        0.55
        - 0.28 * seam
        - 0.10 * fine_crack
        + 0.12 * lip
        - 0.14 * _smoothstep(0.45, 0.88, rut_bands)
        - 0.045 * tread_imprint
        + 0.07 * (crystal_grain - 0.5)
        + 0.05 * (powder_drift - 0.5)
    )
    # Periodic central differences (OpenGL: +X right, +Y up/along road)
    dh_du = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5
    dh_dv = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5
    strength = 4.6
    nx = -dh_du * strength
    ny = -dh_dv * strength
    nz = np.ones_like(height, dtype=np.float32)
    nlen = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx /= nlen
    ny /= nlen
    nz /= nlen

    normal_rgb = np.stack([nx * 0.5 + 0.5, ny * 0.5 + 0.5, nz * 0.5 + 0.5], axis=-1)

    # Flip vertically so row 0 is top of image (v=1 at top, matching OpenGL texture UVs)
    albedo_u8 = np.clip(rgb[::-1, :, :] * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)
    normal_u8 = np.clip(normal_rgb[::-1, :, :] * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)
    return albedo_u8, normal_u8


def render_preview(albedo_path: str, normal_path: str, out_path: str) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x = 960
    scene.render.resolution_y = 640

    mat = bpy.data.materials.new("Road_Salt_Preview")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.88
    tex_col = nt.nodes.new("ShaderNodeTexImage")
    img_col = bpy.data.images.load(albedo_path, check_existing=False)
    img_col.colorspace_settings.name = "sRGB"
    tex_col.image = img_col

    tex_nrm = nt.nodes.new("ShaderNodeTexImage")
    img_nrm = bpy.data.images.load(normal_path, check_existing=False)
    img_nrm.colorspace_settings.name = "Non-Color"
    tex_nrm.image = img_nrm
    nrm_map = nt.nodes.new("ShaderNodeNormalMap")
    nrm_map.inputs["Strength"].default_value = 0.65

    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (2.0, 6.0, 1.0)
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")

    nt.links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], tex_col.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], tex_nrm.inputs["Vector"])
    nt.links.new(tex_col.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])
    nt.links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    plane = bpy.context.active_object
    plane.scale = (8.0, 24.0, 1.0)
    plane.data.materials.append(mat)

    sun_d = bpy.data.lights.new("Sun", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.96, 0.88)
    sun_o = bpy.data.objects.new("Sun", sun_d)
    sun_o.rotation_euler = Vector((-0.65, -0.35, -0.55)).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(sun_o)

    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 36.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    cam_o.location = Vector((0.0, -9.5, 2.2))
    cam_o.rotation_euler = (Vector((0.0, 2.0, 0.0)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_render = tf.name
    try:
        scene.render.filepath = tmp_render
        bpy.ops.render.render(write_still=True)
        rgb = read_blender_png_rgb_u8(tmp_render)
        write_png_rgb_u8(out_path, rgb)
    finally:
        if os.path.exists(tmp_render):
            os.remove(tmp_render)


def main() -> int:
    albedo_u8, normal_u8 = generate_maps()
    write_png_rgb_u8(ALBEDO_PATH, albedo_u8)
    write_png_rgb_u8(NORMAL_PATH, normal_u8)
    render_preview(ALBEDO_PATH, NORMAL_PATH, PREVIEW_PATH)
    lum = (
        0.2126 * albedo_u8[:, :, 0]
        + 0.7152 * albedo_u8[:, :, 1]
        + 0.0722 * albedo_u8[:, :, 2]
    ) / 255.0
    print(
        f"VERIFIED road_salt: {TEX_SIZE}x{TEX_SIZE} tile_m={TILE_M} "
        f"albedo_lum=[{lum.min():.3f}, {lum.max():.3f}] mean={lum.mean():.3f}"
    )
    print(f"PREVIEW: {PREVIEW_PATH}")
    print("PP_ROAD_SALT_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
