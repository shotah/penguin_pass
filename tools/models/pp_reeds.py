# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (Details, Seamless Textures & Final Polish) for `pp_reeds`.

Sculpted Riverbank Cattails & Reed Clump lining Millbrook's riverbanks,
watermill race, and timber dock.

Outputs:
- glTF:     godot/assets/penguin-pass/models/pp_reeds.gltf (+ .bin)
- Textures: godot/assets/penguin-pass/textures/reeds_foliage.png (512x512 seamless)
            godot/assets/penguin-pass/textures/reeds_cattail.png (512x512 seamless)
- Preview:  tools/models/previews/pp_reeds.png (3-panel: front 3/4 + side 3/4 + 30 deg slope test)

Structural contract (Blender Z-up, 1 unit = 1 m):
- Footprint: ~1.7 m x 1.7 m organic clump.
- Total height: ~1.50-1.80 m above Z = 0.00 m (~1.73 m to tallest cattail tip).
- Buried root mat: solid tapered mud-root stem cluster extending cleanly down
  to Z = -0.45 m with a closed bottom cap, top tucked flush at Z = +0.02..+0.03 m
  (origin_at_base = false, lift_m = 0.0).
- 100% solid opaque 3D geometry (ZERO alpha cards, ~450-780 tris):
  - 16 tall curved 3D V-ribbed reed blades (0.056-0.074 m wide) + 6 shorter
    fanning basal marsh leaves blending naturally into grassy riverbanks.
  - 6 upright cattail stalks crowned with smooth rounded 6-sided velvety
    chocolate-brown cattail spikes + pointed dried top tips.
  - Matte travel-poster PBR (OPAQUE, doubleSided=false, metallic=0.0,
    roughness=0.96, specularFactor=0.0), smooth shading by default, safe
    continuous linear COLOR_0 >= 0.27, zero node transforms, no COLOR_1.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_reeds.py"
"""

from __future__ import annotations

from collections import defaultdict, deque
import json
import math
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_reeds"
BURIED_Z0 = -0.45
TEX_SIZE = 512

FOLIAGE_TEX = "reeds_foliage.png"
CATTAIL_TEX = "reeds_cattail.png"

MAT_FOLIAGE = 0
MAT_CATTAIL = 1


# ---------------------------------------------------------------------------
# Deterministic hash & colour helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(i: float, seed: float = 0.0) -> float:
    return _fract(math.sin(i * 127.1 + seed * 311.7) * 43758.5453123)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ao_col(
    v: float,
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex AO colour (clamped >= 0.65 sRGB -> linear >= 0.38 >= 0.27)."""
    r = max(0.65, min(1.0, v * tint[0]))
    g = max(0.65, min(1.0, v * tint[1]))
    b = max(0.65, min(1.0, v * tint[2]))
    return (r, g, b, 1.0)


# ---------------------------------------------------------------------------
# Procedural 512x512 seamless textures (reeds_foliage.png, reeds_cattail.png)
# ---------------------------------------------------------------------------


def _fbm_grid(n: int, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)
    acc = np.zeros((n, n), dtype=np.float32)
    amp, norm = 0.5, 0.0
    cx, cy = fx, fy
    for _ in range(octaves):
        grid = rng.random((cy, cx), dtype=np.float32)
        gx, gy = uu * cx, vv * cy
        x0 = np.floor(gx).astype(np.int32) % cx
        y0 = np.floor(gy).astype(np.int32) % cy
        x1, y1 = (x0 + 1) % cx, (y0 + 1) % cy
        tx, ty = gx - np.floor(gx), gy - np.floor(gy)
        sx = tx * tx * (3.0 - 2.0 * tx)
        sy = ty * ty * (3.0 - 2.0 * ty)
        a, b = grid[y0, x0], grid[y0, x1]
        c, d = grid[y1, x0], grid[y1, x1]
        val = (a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy
        acc += amp * val
        norm += amp
        amp *= 0.5
        cx *= 2
        cy *= 2
    return acc / norm


def _write_png_atomic(path: str, rgb: np.ndarray) -> tuple[float, float]:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb.shape
    rgb_c = np.clip(rgb, 0.0, 1.0).astype(np.float32)
    luma = 0.2126 * rgb_c[..., 0] + 0.7152 * rgb_c[..., 1] + 0.0722 * rgb_c[..., 2]
    lmin, lmax = float(luma.min()), float(luma.max())
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[..., :3] = rgb_c
    tmp_path = path + ".tmp.png"
    img = bpy.data.images.new(os.path.basename(path), w, h, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)
    print(f"wrote {path} ({w}x{h}, sRGB luma [{lmin:.3f}..{lmax:.3f}])")
    return lmin, lmax


def generate_textures(out_dir: str) -> tuple[str, str]:
    """Generate two 512x512 seamless matte travel-poster textures for pp_reeds."""
    n = TEX_SIZE
    u = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    # 1) reeds_foliage.png: vertical-ribbed marsh reed leaf & warm ochre-olive base gradient
    # Broad low-frequency parallel ribs along U (reads crisply at 1280x800 without shimmer)
    warp_u = (_fbm_grid(n, 4, 4, 2, seed=701) - 0.5) * 0.018
    ribs_main = 0.5 + 0.5 * np.sin((uu + warp_u) * math.tau * 9.0)
    ribs_sub = 0.5 + 0.5 * np.sin((uu - warp_u * 0.7) * math.tau * 18.0 + 1.2)
    gouache = _fbm_grid(n, 6, 6, 3, seed=719)
    fiber = _fbm_grid(n, 16, 4, 2, seed=733)

    # Vertical gradient along V:
    # V=0.00..0.22: warm ochre-olive marsh base (also sampled for dried cattail top tips)
    # V=0.22..0.68: rich layered olive-reed green (#4B7A42)
    # V=0.68..1.00: sunlit marsh green tips (#6C9852 -> #7FAA5C)
    ochre_base = np.array([0.52, 0.45, 0.25], dtype=np.float32)   # warm ochre-olive base
    olive_mid = np.array([0.30, 0.48, 0.26], dtype=np.float32)    # #4B7A42 olive-reed
    marsh_hi = np.array([0.45, 0.62, 0.33], dtype=np.float32)     # #739E54 sunlit marsh
    tip_sun = np.array([0.56, 0.70, 0.38], dtype=np.float32)      # sunlit golden-marsh tip

    # Smooth vertical progression with organic wobble
    v_wobble = np.clip(vv + (gouache - 0.5) * 0.08, 0.0, 1.0)
    t_lo = np.clip(v_wobble / 0.24, 0.0, 1.0)
    t_lo = t_lo * t_lo * (3.0 - 2.0 * t_lo)
    t_mid = np.clip((v_wobble - 0.22) / 0.48, 0.0, 1.0)
    t_mid = t_mid * t_mid * (3.0 - 2.0 * t_mid)
    t_hi = np.clip((v_wobble - 0.68) / 0.32, 0.0, 1.0)
    t_hi = t_hi * t_hi * (3.0 - 2.0 * t_hi)

    base_col = ochre_base * (1.0 - t_lo[..., None]) + olive_mid * t_lo[..., None]
    base_col = base_col * (1.0 - t_mid[..., None]) + marsh_hi * t_mid[..., None]
    base_col = base_col * (1.0 - t_hi[..., None]) + tip_sun * t_hi[..., None]

    # Rib relief & painterly travel-poster modulation
    rib_mod = 0.89 + 0.14 * ribs_main + 0.04 * ribs_sub + (gouache - 0.5) * 0.10 + (fiber - 0.5) * 0.06
    foliage_rgb = base_col * rib_mod[..., None]
    # Gentle sunlit vein highlight
    vein_hi = np.clip((ribs_main - 0.78) * 3.0, 0.0, 1.0)
    foliage_rgb = foliage_rgb + vein_hi[..., None] * np.array([0.05, 0.07, 0.03], dtype=np.float32)

    foliage_path = os.path.join(out_dir, FOLIAGE_TEX)
    fmin, fmax = _write_png_atomic(foliage_path, foliage_rgb)
    assert 0.18 <= fmin and fmax <= 0.88, f"reeds_foliage luma [{fmin:.3f}..{fmax:.3f}] out of bounds"

    # 2) reeds_cattail.png: velvety dark chocolate-brown cattail head & damp root felt
    # Seamless both horizontally and vertically, matte gouache velvet grain
    velvet_macro = _fbm_grid(n, 6, 8, 3, seed=809)
    velvet_grain = _fbm_grid(n, 20, 16, 3, seed=821)
    fuzz_rings = 0.5 + 0.5 * np.sin((vv + (velvet_macro - 0.5) * 0.06) * math.tau * 12.0)

    choc_dark = np.array([0.31, 0.20, 0.14], dtype=np.float32)    # deep velvety chocolate
    choc_mid = np.array([0.40, 0.26, 0.18], dtype=np.float32)     # #66422E warm cattail brown
    choc_warm = np.array([0.50, 0.35, 0.24], dtype=np.float32)    # sunlit cinnamon-brown velvet

    t_c = np.clip(0.50 * velvet_macro + 0.34 * velvet_grain + 0.16 * fuzz_rings, 0.0, 1.0)
    cattail_rgb = np.where(
        t_c[..., None] < 0.5,
        choc_dark + (choc_mid - choc_dark) * (t_c[..., None] * 2.0),
        choc_mid + (choc_warm - choc_mid) * ((t_c[..., None] - 0.5) * 2.0),
    )

    cattail_path = os.path.join(out_dir, CATTAIL_TEX)
    cmin, cmax = _write_png_atomic(cattail_path, cattail_rgb)
    assert 0.18 <= cmin and cmax <= 0.88, f"reeds_cattail luma [{cmin:.3f}..{cmax:.3f}] out of bounds"

    return foliage_path, cattail_path


def make_textured_matte_materials(foliage_path: str, cattail_path: str) -> list[bpy.types.Material]:
    specs = [
        ("ReedsFoliage", foliage_path),
        ("ReedsCattail", cattail_path),
    ]
    mats: list[bpy.types.Material] = []
    for name, tex_path in specs:
        mat = bpy.data.materials.new(name=name)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0

        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(tex_path, check_existing=True)
        tex.image = img

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"

        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0

        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# BMesh geometry helpers (outward normals, clean UVs, safe vertex AO)
# ---------------------------------------------------------------------------


def _add_face_uv_col(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts: list[bmesh.types.BMVert],
    uvs: list[tuple[float, float]],
    cols: list[tuple[float, float, float, float]],
    mat_idx: int,
    expected_normal: Vector,
    smooth: bool = True,
) -> bmesh.types.BMFace | None:
    if len(verts) < 3:
        return None
    try:
        face = bm.faces.new(verts)
    except ValueError:
        return None
    face.normal_update()
    if expected_normal.length > 1e-6 and face.normal.dot(expected_normal) < 0.0:
        face.normal_flip()
        face.normal_update()
    face.material_index = mat_idx
    face.smooth = smooth

    v_map = {v: (uv, col) for v, uv, col in zip(verts, uvs, cols)}
    for loop in face.loops:
        uv, col = v_map[loop.vert]
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return face


def _ortho_frame(tangent: Vector, fallback_right: Vector) -> tuple[Vector, Vector]:
    """Return (right, back) orthonormal vectors perpendicular to tangent."""
    t = tangent.normalized()
    r = fallback_right - t * fallback_right.dot(t)
    if r.length < 1e-5:
        alt = Vector((1.0, 0.0, 0.0)) if abs(t.x) < 0.8 else Vector((0.0, 1.0, 0.0))
        r = alt - t * alt.dot(t)
    r.normalize()
    b = t.cross(r).normalized()
    return r, b


# ---------------------------------------------------------------------------
# 1. Buried mud-root anchor (Z = -0.45 m closed bottom, flush top at Z ~ +0.02 m)
# ---------------------------------------------------------------------------


def add_root_mat(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Solid tapered mud-root cluster tucked cleanly below Z = 0.0 down to -0.45 m.

    Top sits flush at Z = +0.015..+0.028 m so it never reads like a flowerpot,
    while grounding solidly on 30 deg sloped riverbanks.
    """
    sides = 8
    # (z, base_radius, ao_val)
    rings_spec = [
        (BURIED_Z0, 0.19, 0.70),   # closed bottom cap at Z = -0.45 m
        (-0.14, 0.31, 0.76),       # buried riverbank root mass well below datum
        (0.015, 0.25, 0.82),       # flush mud-peat collar hidden inside basal leaves
    ]

    ring_verts: list[list[bmesh.types.BMVert]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []
    mud_tint = (0.94, 0.96, 0.90)  # earthy riverbank mud-peat cast

    for r_idx, (z_base, rad_base, ao_v) in enumerate(rings_spec):
        verts_r: list[bmesh.types.BMVert] = []
        cols_r: list[tuple[float, float, float, float]] = []
        for s in range(sides):
            ang = (s / sides) * math.tau + 0.18
            lobe = 1.0 + 0.14 * math.sin(ang * 3.0 + 0.7) + 0.08 * math.cos(ang * 2.0 - 0.5)
            r = rad_base * lobe
            z = z_base if r_idx == 0 else z_base + 0.008 * math.sin(ang * 3.0 + r_idx)
            v = bm.verts.new(Vector((math.cos(ang) * r, math.sin(ang) * r, z)))
            verts_r.append(v)
            cols_r.append(ao_col(ao_v, mud_tint))
        ring_verts.append(verts_r)
        ring_cols.append(cols_r)

    # Side quads
    for r_idx in range(len(ring_verts) - 1):
        r0, r1 = ring_verts[r_idx], ring_verts[r_idx + 1]
        c0, c1 = ring_cols[r_idx], ring_cols[r_idx + 1]
        v0 = r_idx / (len(ring_verts) - 1)
        v1 = (r_idx + 1) / (len(ring_verts) - 1)
        for s in range(sides):
            sn = (s + 1) % sides
            u0 = s / sides
            u1 = (s + 1) / sides
            quad = [r0[s], r0[sn], r1[sn], r1[s]]
            center = (r0[s].co + r0[sn].co + r1[sn].co + r1[s].co) * 0.25
            out_n = Vector((center.x, center.y, 0.12)).normalized()
            _add_face_uv_col(
                bm,
                uv_layer,
                col_layer,
                quad,
                [(u0, v0), (u1, v0), (u1, v1), (u0, v1)],
                [c0[s], c0[sn], c1[sn], c1[s]],
                MAT_CATTAIL,
                out_n,
                smooth=True,
            )

    # Closed bottom cap at Z = -0.45 m (outward normal -Z)
    bot_center = bm.verts.new(Vector((0.0, 0.0, BURIED_Z0)))
    bot_c = ao_col(0.68, mud_tint)
    for s in range(sides):
        sn = (s + 1) % sides
        ang0 = (s / sides) * math.tau
        ang1 = (sn / sides) * math.tau
        _add_face_uv_col(
            bm,
            uv_layer,
            col_layer,
            [bot_center, ring_verts[0][sn], ring_verts[0][s]],
            [
                (0.5, 0.5),
                (0.5 + 0.35 * math.cos(ang1), 0.5 + 0.35 * math.sin(ang1)),
                (0.5 + 0.35 * math.cos(ang0), 0.5 + 0.35 * math.sin(ang0)),
            ],
            [bot_c, ring_cols[0][sn], ring_cols[0][s]],
            MAT_CATTAIL,
            Vector((0.0, 0.0, -1.0)),
            smooth=False,
        )

    # Closed flush top cap at Z = +0.028 m (outward normal +Z)
    top_center = bm.verts.new(Vector((0.0, 0.0, 0.028)))
    top_c = ao_col(0.84, mud_tint)
    for s in range(sides):
        sn = (s + 1) % sides
        ang0 = (s / sides) * math.tau
        ang1 = (sn / sides) * math.tau
        _add_face_uv_col(
            bm,
            uv_layer,
            col_layer,
            [top_center, ring_verts[-1][s], ring_verts[-1][sn]],
            [
                (0.5, 0.5),
                (0.5 + 0.35 * math.cos(ang0), 0.5 + 0.35 * math.sin(ang0)),
                (0.5 + 0.35 * math.cos(ang1), 0.5 + 0.35 * math.sin(ang1)),
            ],
            [top_c, ring_cols[-1][s], ring_cols[-1][sn]],
            MAT_CATTAIL,
            Vector((0.0, 0.0, 1.0)),
            smooth=True,
        )


# ---------------------------------------------------------------------------
# 2. Curved 3D V-ribbed reed blades & basal marsh leaves (ZERO alpha cards!)
# ---------------------------------------------------------------------------


def add_reed_blade(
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
    tint: tuple[float, float, float],
    u_offset: float = 0.0,
    base_z: float = -0.04,
) -> None:
    """Build a solid closed 3D V-ribbed triangular reed blade curving outward."""
    out_dir = Vector((math.cos(azimuth), math.sin(azimuth), 0.0))
    lat_dir = Vector((-math.sin(azimuth), math.cos(azimuth), 0.0))
    base_pos = Vector((base_xy[0], base_xy[1], base_z))

    n_pts = segments + 2  # rings 0..segments + apex
    pts: list[Vector] = []
    for k in range(n_pts):
        t = k / (n_pts - 1)
        r_out = reach * (t ** 1.46)
        z_up = height * (t ** 0.88) - droop * (t ** 2.55)
        sway = math.sin(t * math.pi) * twist * 0.085
        p = base_pos + out_dir * r_out + lat_dir * sway + Vector((0.0, 0.0, z_up))
        pts.append(p)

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
        tw = twist * t * 0.44
        ct, st = math.cos(tw), math.sin(tw)
        r_vec = right * ct + back * st
        b_vec = -right * st + back * ct

        w_scale = math.sin((1.0 - t * 0.82) * math.pi * 0.5) * (0.92 + 0.18 * math.sin(t * math.pi))
        half_w = max(0.014, 0.5 * base_width * w_scale)
        keel_d = max(0.008, half_w * 0.56)

        v_l = bm.verts.new(pts[k] - r_vec * half_w)
        v_r = bm.verts.new(pts[k] + r_vec * half_w)
        v_k = bm.verts.new(pts[k] + b_vec * keel_d)
        rings.append([v_l, v_r, v_k])
        ring_centers.append((v_l.co + v_r.co + v_k.co) / 3.0)

        # Smooth continuous AO: damp marsh base (0.72) -> sunlit olive-green tips (1.00)
        ao_v = 0.72 + 0.28 * (t ** 0.72)
        ring_cols.append(ao_col(ao_v, tint))

    apex = bm.verts.new(pts[-1])
    apex_col = ao_col(1.0, tint)
    blade_faces: list[bmesh.types.BMFace] = []

    # Connect rings with outward-wound quads; V runs 0.06..0.98 along blade length
    for k in range(segments):
        r0, r1 = rings[k], rings[k + 1]
        c0, c1 = ring_cols[k], ring_cols[k + 1]
        v0 = 0.06 + 0.92 * (k / (n_pts - 1))
        v1 = 0.06 + 0.92 * ((k + 1) / (n_pts - 1))
        ring_center = (ring_centers[k] + ring_centers[k + 1]) * 0.5
        for side in range(3):
            sn = (side + 1) % 3
            u0 = u_offset + side * 0.22
            u1 = u_offset + (side + 1) * 0.22
            quad = [r0[side], r0[sn], r1[sn], r1[side]]
            fc = (r0[side].co + r0[sn].co + r1[sn].co + r1[side].co) * 0.25
            face = _add_face_uv_col(
                bm,
                uv_layer,
                col_layer,
                quad,
                [(u0, v0), (u1, v0), (u1, v1), (u0, v1)],
                [c0, c0, c1, c1],
                MAT_FOLIAGE,
                (fc - ring_center).normalized(),
                smooth=True,
            )
            if face is not None:
                blade_faces.append(face)

    # Pointed 3-face pyramid tip (tetrahedron centroid guarantees strictly outward normals)
    last_r = rings[-1]
    last_c = ring_cols[-1]
    v_last = 0.06 + 0.92 * (segments / (n_pts - 1))
    tip_ref = (last_r[0].co + last_r[1].co + last_r[2].co + apex.co) * 0.25
    for side in range(3):
        sn = (side + 1) % 3
        u0 = u_offset + side * 0.22
        u1 = u_offset + (side + 1) * 0.22
        tri = [last_r[side], last_r[sn], apex]
        fc = (last_r[side].co + last_r[sn].co + apex.co) / 3.0
        face = _add_face_uv_col(
            bm,
            uv_layer,
            col_layer,
            tri,
            [(u0, v_last), (u1, v_last), (0.5 * (u0 + u1), 0.99)],
            [last_c, last_c, apex_col],
            MAT_FOLIAGE,
            (fc - tip_ref).normalized(),
            smooth=True,
        )
        if face is not None:
            blade_faces.append(face)

    # Closed base cap (tucked cleanly inside buried root mat)
    b_tri = [rings[0][0], rings[0][2], rings[0][1]]
    base_out = (pts[0] - pts[1]).normalized()
    face = _add_face_uv_col(
        bm,
        uv_layer,
        col_layer,
        b_tri,
        [(0.1, 0.06), (0.3, 0.10), (0.5, 0.06)],
        [ring_cols[0]] * 3,
        MAT_FOLIAGE,
        base_out,
        smooth=False,
    )
    if face is not None:
        blade_faces.append(face)

    # Guarantee closed reed blade shell has strictly positive signed volume (outward winding)
    vol6 = 0.0
    for f in blade_faces:
        fv = f.verts
        p0 = fv[0].co
        for idx_v in range(1, len(fv) - 1):
            vol6 += p0.dot(fv[idx_v].co.cross(fv[idx_v + 1].co))
    if vol6 < 0.0:
        for f in blade_faces:
            f.normal_flip()
            f.normal_update()


# ---------------------------------------------------------------------------
# 3. Upright cattail stalks + smooth rounded velvety spikes + pointed tips
# ---------------------------------------------------------------------------


def add_cattail(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    base_xy: tuple[float, float],
    lean_azimuth: float,
    lean_dist: float,
    spike_base_z: float,
    spike_len: float,
    spike_radius: float,
    tip_len: float,
) -> None:
    """Build one upright cattail: 3-sided smooth stalk, 6-sided bulged cigar spike, pointed tip."""
    out_dir = Vector((math.cos(lean_azimuth), math.sin(lean_azimuth), 0.0))
    lat_dir = Vector((-math.sin(lean_azimuth), math.cos(lean_azimuth), 0.0))

    # --- A. Stalk (3-sided smooth-shaded stem, 2 segments, Z = -0.04 -> spike_base_z + 0.02) ---
    stalk_sides = 3
    stalk_zs = [-0.04, spike_base_z * 0.50, spike_base_z + 0.02]
    stalk_rads = [0.017, 0.015, 0.013]
    stalk_aos = [0.73, 0.87, 0.96]
    stalk_tint = (1.00, 1.00, 0.94)

    stalk_pts: list[Vector] = []
    for k, z in enumerate(stalk_zs):
        t = k / 2.0
        p = Vector((base_xy[0], base_xy[1], z)) + out_dir * (lean_dist * (t ** 1.3))
        stalk_pts.append(p)

    stalk_rings: list[list[bmesh.types.BMVert]] = []
    stalk_cols: list[tuple[float, float, float, float]] = []
    for k in range(3):
        tan = (stalk_pts[min(2, k + 1)] - stalk_pts[max(0, k - 1)]).normalized()
        right, back = _ortho_frame(tan, lat_dir)
        r = stalk_rads[k]
        ring: list[bmesh.types.BMVert] = []
        for s in range(stalk_sides):
            ang = (s / stalk_sides) * math.tau + lean_azimuth
            pos = stalk_pts[k] + (right * math.cos(ang) + back * math.sin(ang)) * r
            ring.append(bm.verts.new(pos))
        stalk_rings.append(ring)
        stalk_cols.append(ao_col(stalk_aos[k], stalk_tint))

    for k in range(2):
        r0, r1 = stalk_rings[k], stalk_rings[k + 1]
        c0, c1 = stalk_cols[k], stalk_cols[k + 1]
        v0 = 0.14 + 0.36 * k
        v1 = 0.14 + 0.36 * (k + 1)
        center = (stalk_pts[k] + stalk_pts[k + 1]) * 0.5
        for s in range(stalk_sides):
            sn = (s + 1) % stalk_sides
            quad = [r0[s], r0[sn], r1[sn], r1[s]]
            fc = (r0[s].co + r0[sn].co + r1[sn].co + r1[s].co) * 0.25
            _add_face_uv_col(
                bm,
                uv_layer,
                col_layer,
                quad,
                [(s / stalk_sides, v0), ((s + 1) / stalk_sides, v0),
                 ((s + 1) / stalk_sides, v1), (s / stalk_sides, v1)],
                [c0, c0, c1, c1],
                MAT_FOLIAGE,
                (fc - center).normalized(),
                smooth=True,
            )

    # --- B. Smooth rounded velvety chocolate-brown cattail spike (6-sided 3-ring cigar) ---
    spike_sides = 6
    axis = (stalk_pts[2] - stalk_pts[1]).normalized()
    right, back = _ortho_frame(axis, lat_dir)
    spike_start = stalk_pts[2] - axis * 0.02

    # 5 stations along axis: bottom pole, lower shoulder, slight belly bulge, upper shoulder, top pole
    s_bot = spike_start
    s_lo = spike_start + axis * (spike_len * 0.13)
    s_mid = spike_start + axis * (spike_len * 0.52)
    s_hi = spike_start + axis * (spike_len * 0.87)
    s_top = spike_start + axis * spike_len

    v_sbot = bm.verts.new(s_bot)
    v_stop = bm.verts.new(s_top)
    c_sbot = ao_col(0.80)
    c_slo = ao_col(0.88)
    c_smid = ao_col(0.96)
    c_shi = ao_col(1.00)
    c_stop = ao_col(1.00)

    ring_stations = [
        (s_lo, spike_radius * 0.96, c_slo, 0.15),
        (s_mid, spike_radius * 1.04, c_smid, 0.52),
        (s_hi, spike_radius * 0.93, c_shi, 0.86),
    ]
    spike_rings: list[list[bmesh.types.BMVert]] = []
    for pos_st, rad_st, _, _ in ring_stations:
        ring: list[bmesh.types.BMVert] = []
        for s in range(spike_sides):
            ang = (s / spike_sides) * math.tau + 0.25
            radial = right * math.cos(ang) + back * math.sin(ang)
            ring.append(bm.verts.new(pos_st + radial * rad_st))
        spike_rings.append(ring)

    # Bottom tapered shoulder (6 tris)
    lo_ring = spike_rings[0]
    for s in range(spike_sides):
        sn = (s + 1) % spike_sides
        fc = (v_sbot.co + lo_ring[s].co + lo_ring[sn].co) / 3.0
        out_n = (fc - (s_lo + axis * 0.04)).normalized()
        _add_face_uv_col(
            bm,
            uv_layer,
            col_layer,
            [v_sbot, lo_ring[sn], lo_ring[s]],
            [(0.5, 0.0), ((s + 1) / spike_sides, 0.15), (s / spike_sides, 0.15)],
            [c_sbot, c_slo, c_slo],
            MAT_CATTAIL,
            out_n,
            smooth=True,
        )

    # Smooth rounded 2-tier barrel (12 quads = 24 tris)
    for r_i in range(2):
        r0, r1 = spike_rings[r_i], spike_rings[r_i + 1]
        p0, _, c0, v0 = ring_stations[r_i]
        p1, _, c1, v1 = ring_stations[r_i + 1]
        bc = (p0 + p1) * 0.5
        for s in range(spike_sides):
            sn = (s + 1) % spike_sides
            quad = [r0[s], r0[sn], r1[sn], r1[s]]
            fc = (r0[s].co + r0[sn].co + r1[sn].co + r1[s].co) * 0.25
            _add_face_uv_col(
                bm,
                uv_layer,
                col_layer,
                quad,
                [(s / spike_sides, v0), ((s + 1) / spike_sides, v0),
                 ((s + 1) / spike_sides, v1), (s / spike_sides, v1)],
                [c0, c0, c1, c1],
                MAT_CATTAIL,
                (fc - bc).normalized(),
                smooth=True,
            )

    # Top tapered shoulder (6 tris)
    hi_ring = spike_rings[2]
    for s in range(spike_sides):
        sn = (s + 1) % spike_sides
        fc = (v_stop.co + hi_ring[s].co + hi_ring[sn].co) / 3.0
        out_n = (fc - (s_hi - axis * 0.04)).normalized()
        _add_face_uv_col(
            bm,
            uv_layer,
            col_layer,
            [hi_ring[s], hi_ring[sn], v_stop],
            [(s / spike_sides, 0.86), ((s + 1) / spike_sides, 0.86), (0.5, 1.0)],
            [c_shi, c_shi, c_stop],
            MAT_CATTAIL,
            out_n,
            smooth=True,
        )

    # --- C. Pointed dried top tip / cattail awn (3-sided pyramid, samples ochre V=0.02..0.10) ---
    tip_base = s_top - axis * 0.014
    tip_apex_p = s_top + axis * tip_len
    tip_r = 0.009
    tip_ring: list[bmesh.types.BMVert] = []
    for s in range(3):
        ang = (s / 3.0) * math.tau + lean_azimuth
        radial = right * math.cos(ang) + back * math.sin(ang)
        tip_ring.append(bm.verts.new(tip_base + radial * tip_r))
    v_tip = bm.verts.new(tip_apex_p)
    c_tb = ao_col(0.92, (1.00, 0.96, 0.84))
    c_ta = ao_col(1.00, (1.00, 0.98, 0.88))
    tip_ref = (tip_base + tip_apex_p) * 0.5
    for s in range(3):
        sn = (s + 1) % 3
        fc = (tip_ring[s].co + tip_ring[sn].co + v_tip.co) / 3.0
        _add_face_uv_col(
            bm,
            uv_layer,
            col_layer,
            [tip_ring[s], tip_ring[sn], v_tip],
            [(0.15 + s * 0.25, 0.02), (0.15 + (s + 1) * 0.25, 0.02), (0.5, 0.09)],
            [c_tb, c_tb, c_ta],
            MAT_FOLIAGE,
            (fc - tip_ref).normalized(),
            smooth=True,
        )


# ---------------------------------------------------------------------------
# Assemble full `pp_reeds` clump
# ---------------------------------------------------------------------------


def build_reeds(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # 1. Buried mud-root anchor (Z = -0.45 m closed bottom, flush top at Z ~ +0.02 m)
    add_root_mat(bm, uv_layer, col_layer)

    # Subtle colour variation tints (all safe, multiplied with reeds_foliage.png)
    tint_olive = (0.88, 0.93, 0.86)
    tint_marsh = (1.00, 1.00, 0.94)
    tint_basal = (0.95, 0.98, 0.88)

    # 2a. 10 outer tall arching reed blades (3 segments + tip = 22 tris each -> 220 tris)
    n_outer = 10
    for i in range(n_outer):
        az = (i / n_outer) * math.tau + (hash1(i, 1.1) - 0.5) * 0.30
        r_base = 0.13 + hash1(i, 2.3) * 0.10
        bx = math.cos(az) * r_base
        by = math.sin(az) * r_base
        reach = 0.55 + hash1(i, 3.7) * 0.11
        height = 1.00 + hash1(i, 5.1) * 0.36
        width = 0.062 + hash1(i, 6.4) * 0.012
        twist = (hash1(i, 7.9) - 0.5) * 1.4
        droop = 0.18 + hash1(i, 9.2) * 0.14
        tint = tint_olive if (i % 3 != 1) else tint_marsh
        add_reed_blade(
            bm, uv_layer, col_layer,
            base_xy=(bx, by),
            azimuth=az,
            height=height,
            reach=reach,
            base_width=width,
            twist=twist,
            droop=droop,
            segments=3,
            tint=tint,
            u_offset=hash1(i, 41.3) * 0.5,
            base_z=-0.04,
        )

    # 2b. 6 inner taller upright reed blades framing the cattails (2 segments + tip = 16 tris -> 96 tris)
    n_inner = 6
    for i in range(n_inner):
        az = (i / n_inner) * math.tau + 0.31 + (hash1(i, 11.3) - 0.5) * 0.38
        r_base = 0.04 + hash1(i, 12.7) * 0.08
        bx = math.cos(az) * r_base
        by = math.sin(az) * r_base
        reach = 0.28 + hash1(i, 14.1) * 0.13
        height = 1.22 + hash1(i, 15.5) * 0.28
        width = 0.056 + hash1(i, 16.9) * 0.012
        twist = (hash1(i, 18.2) - 0.5) * 1.2
        droop = 0.08 + hash1(i, 19.6) * 0.08
        tint = tint_marsh if (i % 3 != 0) else tint_olive
        add_reed_blade(
            bm, uv_layer, col_layer,
            base_xy=(bx, by),
            azimuth=az,
            height=height,
            reach=reach,
            base_width=width,
            twist=twist,
            droop=droop,
            segments=2,
            tint=tint,
            u_offset=hash1(i, 53.7) * 0.5,
            base_z=-0.04,
        )

    # 2c. 6 shorter fanning basal marsh leaves around the base (2 segments + tip = 16 tris -> 96 tris)
    # Blends the clump naturally into grassy riverbanks & conceals the flush mud collar
    n_basal = 6
    for i in range(n_basal):
        az = (i / n_basal) * math.tau + 0.52 + (hash1(i, 21.7) - 0.5) * 0.34
        r_base = 0.16 + hash1(i, 23.1) * 0.07
        bx = math.cos(az) * r_base
        by = math.sin(az) * r_base
        reach = 0.44 + hash1(i, 24.5) * 0.14
        height = 0.38 + hash1(i, 25.9) * 0.18
        width = 0.064 + hash1(i, 27.3) * 0.012
        twist = (hash1(i, 28.7) - 0.5) * 1.1
        droop = 0.16 + hash1(i, 29.4) * 0.10
        add_reed_blade(
            bm, uv_layer, col_layer,
            base_xy=(bx, by),
            azimuth=az,
            height=height,
            reach=reach,
            base_width=width,
            twist=twist,
            droop=droop,
            segments=2,
            tint=tint_basal,
            u_offset=hash1(i, 67.1) * 0.5,
            base_z=-0.03,
        )

    # 3. 6 taller upright cattail stalks with smooth rounded chocolate-brown spikes
    cattail_specs = [
        # (bx, by, lean_az_deg, lean_dist, spike_base_z, spike_len, spike_rad, tip_len)
        (0.02, -0.02, 22.0, 0.10, 1.34, 0.27, 0.0265, 0.12),   # hero center-tall (~1.73 m)
        (-0.10, 0.07, 148.0, 0.18, 1.24, 0.26, 0.0255, 0.11),  # back-left (~1.61 m)
        (0.11, 0.06, 42.0, 0.21, 1.16, 0.26, 0.0250, 0.10),    # right-mid (~1.52 m)
        (-0.07, -0.11, 228.0, 0.19, 1.28, 0.26, 0.0260, 0.11), # front-left (~1.65 m)
        (0.09, -0.10, 312.0, 0.22, 1.09, 0.25, 0.0245, 0.10),  # front-right (~1.44 m)
        (-0.02, 0.12, 96.0, 0.17, 1.20, 0.26, 0.0250, 0.11),   # rear-center (~1.57 m)
    ]
    for bx, by, deg, lean_d, sbz, slen, srad, tlen in cattail_specs:
        add_cattail(
            bm, uv_layer, col_layer,
            base_xy=(bx, by),
            lean_azimuth=math.radians(deg),
            lean_dist=lean_d,
            spike_base_z=sbz,
            spike_len=slen,
            spike_radius=srad,
            tip_len=tlen,
        )

    bm.normal_update()

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for m in mats:
        obj.data.materials.append(m)

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Selective Edge Split (~55 deg) keeps curved blades & rounded spikes velvety smooth
    # while preserving crisp blade keel edges and closed flat bottom cap
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(55.0)
    mod.use_edge_sharp = True
    bpy.ops.object.modifier_apply(modifier=mod.name)

    if obj.data.color_attributes:
        obj.data.color_attributes.active_color = obj.data.color_attributes[0]
        obj.data.color_attributes.render_color_index = 0

    return obj


# ---------------------------------------------------------------------------
# glTF export & verification
# ---------------------------------------------------------------------------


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
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    # Point external images cleanly to ../textures/reeds_*.png and remove any stray copies
    for img in doc.get("images", []):
        old = img.get("uri", "")
        fname = os.path.basename(old) if old else img.get("name", "")
        if not fname.endswith(".png"):
            fname = fname + ".png"
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        exts = mat.setdefault("extensions", {})
        exts["KHR_materials_specular"] = {"specularFactor": 0.0}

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


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    image_uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(image_uris) == 2, f"expected 2 external textures, got {image_uris}"
    for uri in image_uris:
        assert uri.startswith("../textures/reeds_") and uri.endswith(".png"), f"bad URI: {uri}"
        abs_tex = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(abs_tex), f"missing texture on disk: {abs_tex}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert pbr["baseColorFactor"] == [1.0, 1.0, 1.0, 1.0]
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    closed_inverted_shells = 0
    inconsistent_interior_edges = 0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            idx = _read_accessor(doc, blob, prim["indices"])
            ntris = len(idx) // 3
            total_tris += ntris
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])

            # Weld vertices by quantized position to audit closed-shell winding
            key_to_vid: dict[tuple[float, float, float], int] = {}
            wpts: list[tuple[float, float, float]] = []
            tris: list[tuple[int, int, int]] = []
            for t in range(ntris):
                tri_v: list[int] = []
                for k in range(3):
                    p = pos[idx[3 * t + k]]
                    qk = (round(p[0], 5), round(p[1], 5), round(p[2], 5))
                    vid = key_to_vid.get(qk)
                    if vid is None:
                        vid = len(wpts)
                        key_to_vid[qk] = vid
                        wpts.append(p)
                    tri_v.append(vid)
                tris.append((tri_v[0], tri_v[1], tri_v[2]))

            edge_to_tris: dict[tuple[int, int], list[int]] = defaultdict(list)
            for ti, (a, b, c) in enumerate(tris):
                for u, v in ((a, b), (b, c), (c, a)):
                    edge_to_tris[(u, v) if u < v else (v, u)].append(ti)

            visited = [False] * ntris
            for i in range(ntris):
                if visited[i]:
                    continue
                comp: list[int] = []
                q: deque[int] = deque([i])
                visited[i] = True
                while q:
                    cur = q.popleft()
                    comp.append(cur)
                    a, b, c = tris[cur]
                    for u, v in ((a, b), (b, c), (c, a)):
                        for nb in edge_to_tris[(u, v) if u < v else (v, u)]:
                            if not visited[nb]:
                                visited[nb] = True
                                q.append(nb)
                ecount: dict[tuple[int, int], int] = defaultdict(int)
                de: dict[tuple[int, int], int] = defaultdict(int)
                vol6 = 0.0
                for ti in comp:
                    a, b, c = tris[ti]
                    ax, ay, az = wpts[a]
                    bx, by, bz = wpts[b]
                    cx, cy, cz = wpts[c]
                    vol6 += ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)
                    for u, v in ((a, b), (b, c), (c, a)):
                        ecount[(u, v) if u < v else (v, u)] += 1
                        de[(u, v)] += 1
                is_closed = all(cnt == 2 for cnt in ecount.values())
                inconsistent_interior_edges += (
                    sum(
                        1
                        for (u, v) in de
                        if ecount[(u, v) if u < v else (v, u)] == 2 and de.get((v, u), 0) != 1
                    )
                    // 2
                )
                if is_closed and vol6 < 0.0:
                    closed_inverted_shells += 1

    assert closed_inverted_shells == 0, f"found {closed_inverted_shells} closed inverted shells"
    assert inconsistent_interior_edges == 0, f"found {inconsistent_interior_edges} inconsistent interior edges"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"
    assert abs(mn[1] - BURIED_Z0) < 1e-3, f"expected buried depth {BURIED_Z0:.3f} m, got {mn[1]:.4f}"
    assert 1.50 <= mx[1] <= 1.85, f"expected height 1.50..1.80 m, got {mx[1]:.4f}"
    assert 450 <= total_tris <= 780, f"expected 450..780 tris, got {total_tris}"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "textures": image_uris,
        "closed_inverted_shells": closed_inverted_shells,
    }


# ---------------------------------------------------------------------------
# 3-panel final preview sheet:
#   Panel 1: Front 3/4 + translucent Z=0 datum showing flush collar & -0.45 m buried root
#   Panel 2: Side 3/4 elevated view on grassy riverbank showing full organic clump
#   Panel 3: 30 deg sloped riverbank grounding test (zero downhill hover)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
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


def _render_panel(scene: bpy.types.Scene, path: str) -> None:
    scene.render.filepath = path
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 28
            bpy.ops.render.render(write_still=True)
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"Failed to render {path}")


def _stitch_horizontal(panel_paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in panel_paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    arrs = [np.array(im.pixels[:], dtype=np.float32).reshape((h, w, 4)) for im in imgs]

    gap = 4
    out_w = w * len(arrs) + gap * (len(arrs) - 1)
    canvas = np.ones((h, out_w, 4), dtype=np.float32)
    canvas[:, :, :3] = 0.85
    for idx, arr in enumerate(arrs):
        x0 = idx * (w + gap)
        canvas[:, x0 : x0 + w, :] = arr

    out_img = bpy.data.images.new("FinalComposite", width=out_w, height=h, alpha=True)
    out_img.pixels.foreach_set(canvas.ravel())
    out_img.filepath_raw = out_path
    out_img.file_format = "PNG"
    out_img.save()

    for im in imgs:
        bpy.data.images.remove(im)
    bpy.data.images.remove(out_img)
    for tmp in panel_paths:
        if os.path.exists(tmp):
            os.remove(tmp)


def render_final_preview(obj: bpy.types.Object) -> str:
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    p1 = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p1.png")
    p2 = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p2.png")
    p3 = os.path.join(PREVIEW_DIR, f"_{ASSET_ID}_p3.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        else:
            o.hide_render = True

    dup = obj.copy()
    dup.name = "PreviewReeds"
    dup.location = (0.0, 0.0, 0.0)
    dup.rotation_euler = (0.0, 0.0, math.radians(-18.0))
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)

    # Translucent Z = 0.0 datum plane (Panel 1)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    datum_plane = bpy.context.active_object
    datum_plane.scale = (2.4, 2.4, 1.0)
    datum_plane.data.materials.append(_make_simple_mat("DatumGlass", (0.34, 0.46, 0.32, 1.0), alpha=0.35))

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -1.18, 0.0))
    datum_line = bpy.context.active_object
    datum_line.scale = (2.4, 0.02, 0.02)
    datum_line.data.materials.append(_make_simple_mat("DatumLine", (0.95, 0.97, 1.0, 1.0), alpha=0.95))

    # Flat grassy riverbank plane (Panel 2)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    grass_plane = bpy.context.active_object
    grass_plane.scale = (4.5, 4.5, 1.0)
    grass_plane.data.materials.append(_make_simple_mat("RiverbankGrass", (0.28, 0.42, 0.22, 1.0), alpha=1.0))
    grass_plane.hide_render = True

    # 30 deg sloped riverbank slab passing through (0, 0, 0) (Panel 3)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope_slab = bpy.context.active_object
    slope_slab.scale = (4.0, 3.2, 0.40)
    # Shift along local -Z by 0.20 so top face passes cleanly through world (0, 0, 0) when pitched 30 deg
    pitch = math.radians(30.0)
    slope_slab.rotation_euler = (0.0, pitch, 0.0)
    slope_slab.location = (math.sin(pitch) * 0.20, 0.0, -math.cos(pitch) * 0.20)
    slope_slab.data.materials.append(_make_simple_mat("RiverbankSlope", (0.34, 0.38, 0.24, 1.0), alpha=1.0))
    slope_slab.hide_render = True

    # Subtle water strip at the foot of the 30 deg slope (Panel 3)
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(1.35, 0.0, -0.58))
    water_plane = bpy.context.active_object
    water_plane.scale = (2.6, 3.6, 1.0)
    water_plane.data.materials.append(_make_simple_mat("RiverWater", (0.20, 0.44, 0.56, 1.0), alpha=1.0))
    water_plane.hide_render = True

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 560
    scene.render.resolution_y = 620
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("PreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.52, 0.66, 0.78, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.6
    sun.data.color = (1.0, 0.96, 0.88)
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(-30))

    bpy.ops.object.light_add(type="AREA", location=(4.0, -6.0, 4.0))
    fill = bpy.context.active_object
    fill.data.energy = 220.0
    fill.data.size = 5.0
    fill.data.color = (0.86, 0.94, 1.0)
    fill.rotation_euler = (math.radians(60), 0.0, math.radians(32))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.sensor_fit = "VERTICAL"
    cam.data.clip_start = 0.1
    cam.data.clip_end = 50.0
    scene.camera = cam

    # Panel 1: Front 3/4 + translucent Z=0 datum showing flush collar & -0.45 m buried root
    cam.data.ortho_scale = 2.60
    _aim_camera(cam, Vector((0.0, -5.5, 1.05)), Vector((0.0, 0.0, 0.62)))
    _render_panel(scene, p1)

    # Panel 2: Side 3/4 elevated view on flat grassy riverbank (hides buried root, shows basal leaves)
    datum_plane.hide_render = True
    datum_line.hide_render = True
    grass_plane.hide_render = False
    dup.rotation_euler = (0.0, 0.0, math.radians(96.0))
    bpy.context.view_layer.update()
    cam.data.ortho_scale = 2.40
    _aim_camera(cam, Vector((0.0, -5.2, 2.35)), Vector((0.0, 0.0, 0.72)))
    _render_panel(scene, p2)

    # Panel 3: 30 deg riverbank slope-grounding test (upright clump seated on pitched bank)
    grass_plane.hide_render = True
    slope_slab.hide_render = False
    water_plane.hide_render = False
    dup.rotation_euler = (0.0, 0.0, math.radians(-12.0))
    bpy.context.view_layer.update()
    cam.data.ortho_scale = 2.55
    _aim_camera(cam, Vector((0.15, -5.5, 1.25)), Vector((0.05, 0.0, 0.62)))
    _render_panel(scene, p3)

    _stitch_horizontal([p1, p2, p3], out_path)
    print(f"rendered {out_path}")

    for o in (dup, datum_plane, datum_line, grass_plane, slope_slab, water_plane):
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    foliage_path, cattail_path = generate_textures(TEX_DIR)
    mats = make_textured_matte_materials(foliage_path, cattail_path)
    obj = build_reeds(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_reeds Pass 2 Final Summary ===")
    print(f"glTF:        {gltf_path}")
    print(f"Textures:    {', '.join(stats['textures'])}")
    print(f"Preview:     {preview_path}")
    print(f"AABB min:    X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m (glTF Y-up)")
    print(f"AABB max:    X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m (glTF Y-up)")
    print(f"Size:        W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried:      glTF Y = {mn[1]:.3f} m (target {BURIED_Z0:.3f} m)")
    print(f"Triangles:   {stats['tris']}")
    print(f"Materials:   {stats['materials']} (OPAQUE, doubleSided=false, rough=0.96, metal=0.0, spec=0.0)")
    print(f"Min COLOR_0 linear: {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
