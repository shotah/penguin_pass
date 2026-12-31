# SPDX-License-Identifier: CC0-1.0
"""Wind-sculpted coastal pine A (`pp_coast_pine_a`) + shared `bark_coast_pine.png` & `foliage_coast_pine.png`.

Spec (`docs/courses/coast-kit.md`):
- Target height: 13.8 m above Z = 0; footprint ~7.2 m (asymmetric wind flag).
- Buried skirt: -2.20 m fluted trunk & root buttresses, closed cap.
- Triangle budget: 600-1,200 tris (top of alpine-conifer band).
- Silhouette: bare windward trunk, crown flagged inland (+X), windward dead stubs,
  scalloped opaque layered needle shelves (zero alpha cards, distinct from alpine
  Christmas-tree pines).
- Authors shared 512x512 matte `bark_coast_pine.png` and `foliage_coast_pine.png`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_coast_pine_a.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_coast_pine_a"
BARK_TEX = "bark_coast_pine.png"
FOLIAGE_TEX = "foliage_coast_pine.png"
TEX_SIZE = 512

HEIGHT_M = 13.80
ROOT_DEPTH_M = 2.20
TRI_MIN = 600
TRI_MAX = 1200


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def hash1(x: float, seed: float = 0.0) -> float:
    v = math.sin(x * 127.1 + seed * 311.7) * 43758.5453123
    return v - math.floor(v)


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
    return acc / max(norm, 1e-6)


def _write_png_atomic(path: str, rgb: np.ndarray) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb.shape
    rgb = np.clip(rgb, 0.0, 1.0).astype(np.float32)
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lmin, lmax = float(luma.min()), float(luma.max())
    assert 0.18 <= lmin and lmax <= 0.88, f"{path}: luma [{lmin:.3f}..{lmax:.3f}]"
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    tmp = path + f".{os.getpid()}.tmp.png"
    img = bpy.data.images.new(os.path.basename(path), w, h, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp, path)
    print(f"wrote {path} (sRGB luma [{lmin:.3f}..{lmax:.3f}])")


def ensure_coast_pine_textures(out_dir: str, force: bool = False) -> tuple[str, str]:
    """Author shared warm-silvered coastal pine bark & maritime olive-pine foliage."""
    bark_path = os.path.join(out_dir, BARK_TEX)
    fol_path = os.path.join(out_dir, FOLIAGE_TEX)
    n = TEX_SIZE

    if force or not os.path.isfile(bark_path):
        plates = _fbm_grid(n, 6, 3, 3, seed=4101)
        ridges = _fbm_grid(n, 10, 2, 2, seed=4111)
        salt = _fbm_grid(n, 4, 4, 2, seed=4127)
        furrow = np.clip(1.0 - np.abs(ridges - 0.5) * 2.8, 0.0, 1.0)
        t = np.clip(0.38 * plates + 0.42 * (1.0 - furrow) + 0.20 * salt, 0.0, 1.0)
        groove = np.array([0.27, 0.23, 0.20], dtype=np.float32)
        mid = np.array([0.46, 0.36, 0.28], dtype=np.float32)  # warm maritime pine-red-brown
        ridge = np.array([0.62, 0.53, 0.44], dtype=np.float32) # salt-silvered bark ridges
        bark = np.where(
            t[..., None] < 0.45,
            groove + (mid - groove) * (t[..., None] / 0.45),
            mid + (ridge - mid) * ((t[..., None] - 0.45) / 0.55),
        )
        _write_png_atomic(bark_path, bark)

    if force or not os.path.isfile(fol_path):
        macro = _fbm_grid(n, 4, 5, 3, seed=4201)
        tuft = _fbm_grid(n, 12, 8, 2, seed=4217)
        v = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float32)
        _, vv = np.meshgrid(v, v)
        t = np.clip(0.24 + 0.26 * vv + (macro - 0.5) * 0.34 + (tuft - 0.5) * 0.22, 0.0, 1.0)
        # Coastal maritime Monterey/Scots pine: warm salt-misted sage-olive green (distinct from alpine spruce!)
        deep = np.array([0.20, 0.33, 0.24], dtype=np.float32)
        mid_g = np.array([0.30, 0.45, 0.28], dtype=np.float32)
        sun = np.array([0.45, 0.56, 0.31], dtype=np.float32)
        fol = np.where(
            t[..., None] < 0.5,
            deep + (mid_g - deep) * (t[..., None] * 2.0),
            mid_g + (sun - mid_g) * ((t[..., None] - 0.5) * 2.0),
        )
        _write_png_atomic(fol_path, fol)

    return bark_path, fol_path


def _frame(tangent: Vector) -> tuple[Vector, Vector]:
    n = tangent.normalized()
    ref = Vector((0.0, 1.0, 0.0)) if abs(n.y) < 0.9 else Vector((1.0, 0.0, 0.0))
    u = n.cross(ref).normalized()
    v = n.cross(u).normalized()
    return u, v


def _add_face_outward(
    bm: bmesh.types.BMesh,
    verts: tuple[bmesh.types.BMVert, ...],
    expected_out: Vector,
    mat_idx: int,
    uv_layer,
    col_layer,
    uvs: tuple[tuple[float, float], ...],
    cols: tuple[tuple[float, float, float, float], ...],
    smooth: bool = True,
) -> None:
    vl, ul, cl = list(verts), list(uvs), list(cols)
    e1, e2 = vl[1].co - vl[0].co, vl[2].co - vl[0].co
    if e1.cross(e2).dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    f = bm.faces.new(vl)
    f.material_index = mat_idx
    f.smooth = smooth
    for lp, uv, col in zip(f.loops, ul, cl):
        lp[uv_layer].uv = uv
        lp[col_layer] = col


def safe_lin_vcol(r: float, g: float, b: float) -> tuple[float, float, float, float]:
    """bmesh color layer is sRGB; clamp every channel >= 0.59 sRGB (linear >= 0.30 > 0.27)."""
    return (clamp01(max(0.59, r)), clamp01(max(0.59, g)), clamp01(max(0.59, b)), 1.0)


def add_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    mat_idx: int = 0,
    root_lobes: int = 0,
    flatten_bottom_z: float | None = None,
    cap_bottom: bool = True,
    cap_top: bool = True,
    seed: float = 1.0,
) -> None:
    rings: list[list[bmesh.types.BMVert]] = []
    t0 = (points[1] - points[0]).normalized()
    u_ax, v_ax = _frame(t0)
    prev_t = t0

    for idx, (pt, rad) in enumerate(zip(points, radii)):
        if idx == 0:
            tang = (points[1] - pt).normalized()
        elif idx == len(points) - 1:
            tang = (pt - points[idx - 1]).normalized()
        else:
            tang = (points[idx + 1] - points[idx - 1]).normalized()
        if idx > 0:
            q = prev_t.rotation_difference(tang)
            u_ax = (q @ u_ax).normalized()
            v_ax = tang.cross(u_ax).normalized()
            prev_t = tang

        flare, flute_amp = 1.0, 0.0
        if root_lobes > 0:
            if pt.z >= 0.0:
                collar = 1.0 - smoothstep(0.0, 1.8, pt.z)
                flare, flute_amp = 1.0 + 0.26 * collar, 0.24 * collar
            else:
                deep = smoothstep(0.0, -ROOT_DEPTH_M, pt.z)
                flare, flute_amp = lerp(1.26, 1.15, deep), lerp(0.24, 0.14, deep)

        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            r = rad * flare
            if root_lobes > 0 and flute_amp > 1e-4:
                r *= 1.0 + flute_amp * (0.5 + 0.5 * math.cos(ang * root_lobes + seed))
            p = pt + u_ax * (math.cos(ang) * r) + v_ax * (math.sin(ang) * r)
            if flatten_bottom_z is not None and idx == 0:
                p.z = flatten_bottom_z
            ring.append(bm.verts.new(p))
        rings.append(ring)

    dist = 0.0
    for idx in range(len(rings) - 1):
        v0 = dist * 0.45
        dist += (points[idx + 1] - points[idx]).length
        v1 = dist * 0.45
        mid = (points[idx] + points[idx + 1]) * 0.5
        z0, z1 = points[idx].z, points[idx + 1].z
        b0 = lerp(0.44, 0.86, smoothstep(-ROOT_DEPTH_M, 4.5, z0))
        b1 = lerp(0.44, 0.86, smoothstep(-ROOT_DEPTH_M, 4.5, z1))
        c0 = safe_lin_vcol(b0, b0 * 0.96, b0 * 0.92)
        c1 = safe_lin_vcol(b1, b1 * 0.96, b1 * 0.92)
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb = rings[idx][si], rings[idx][sj]
            vc, vd = rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm, (va, vb, vc, vd), fc - mid, mat_idx, uv_layer, col_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                (c0, c0, c1, c1), smooth=True,
            )

    if cap_bottom:
        cz = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
        cb = bm.verts.new(Vector((points[0].x, points[0].y, cz)))
        c_b = safe_lin_vcol(0.40, 0.40, 0.42)
        bout = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -(points[1] - points[0]).normalized()
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm, (rings[0][sj], rings[0][si], cb), bout, mat_idx, uv_layer, col_layer,
                ((sj / sides, 0.0), (si / sides, 0.0), (0.5, 0.1)), (c_b, c_b, c_b), smooth=False,
            )
    if cap_top:
        edir = (points[-1] - points[-2]).normalized()
        ct = bm.verts.new(points[-1] + edir * (radii[-1] * 0.35))
        c_t = safe_lin_vcol(0.80, 0.78, 0.74)
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm, (rings[-1][si], rings[-1][sj], ct), edir, mat_idx, uv_layer, col_layer,
                ((si / sides, 0.9), (sj / sides, 0.9), (0.5, 1.0)), (c_t, c_t, c_t), smooth=True,
            )


def add_pine_roots(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    root_depth_m: float,
    base_r: float = 0.36,
    seed: float = 1.0,
) -> None:
    """Five flared gripping coastal root buttresses extending solidly to -root_depth_m."""
    n_roots = 5
    for ri in range(n_roots):
        ang = (ri / n_roots) * math.tau + seed * 0.7 + (hash1(seed + ri * 7.3, 4.1) - 0.5) * 0.22
        dx, dy = math.cos(ang), math.sin(ang)
        reach = base_r * lerp(2.15, 2.75, hash1(seed + ri * 11.7, 5.9))
        top_z = lerp(0.75, 1.15, hash1(seed + ri * 13.1, 6.3))
        pts = [
            Vector((dx * reach * 0.92, dy * reach * 0.92, -root_depth_m)),
            Vector((dx * reach, dy * reach, -root_depth_m * 0.42)),
            Vector((dx * reach * 0.96, dy * reach * 0.96, 0.08)),
            Vector((dx * base_r * 0.32, dy * base_r * 0.32, top_z)),
        ]
        r0 = base_r * 0.42
        add_tube(
            bm, uv_layer, col_layer, pts,
            [r0 * 0.85, r0 * 1.02, r0 * 0.95, r0 * 0.42],
            sides=5, mat_idx=0, flatten_bottom_z=-root_depth_m, seed=seed + ri * 3.1,
        )


def add_needle_shelf(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    rx: float,
    ry: float,
    thick: float,
    flag_x: float,
    sides: int = 12,
    seed: float = 1.0,
    height_norm: float = 0.7,
) -> None:
    """Closed sculpted multi-lobe coastal-pine foliage pad (wind-flagged toward +X)."""
    n = max(sides, 11)
    ring_rim: list[bmesh.types.BMVert] = []
    ring_mid: list[bmesh.types.BMVert] = []
    for i in range(n):
        a = (i / n) * math.tau + seed * 0.37
        ca, sa = math.cos(a), math.sin(a)
        lobe = (
            1.0
            + 0.20 * math.cos(a * 3.0 + seed)
            + 0.11 * math.sin(a * 5.0 - seed * 1.3)
            + 0.07 * math.cos(a * 2.0 + seed * 1.7)
        )
        wind_scale = (1.0 + 0.40 * ca) if ca > 0 else max(0.50, 1.0 + 0.36 * ca)
        px = ca * rx * lobe * wind_scale + flag_x
        py = sa * ry * lobe
        # Organic drooping coastal bough scallops along the outer rim
        droop_scallop = 0.16 * max(0.0, math.cos(a * 3.0 + seed))
        rim_z = center.z - thick * (0.26 + 0.22 * (0.5 - 0.5 * ca) + droop_scallop)
        mid_z = center.z + thick * (0.52 + 0.14 * math.sin(a * 3.0 + seed))
        ring_rim.append(bm.verts.new(Vector((center.x + px, center.y + py, rim_z))))
        ring_mid.append(bm.verts.new(Vector((center.x + px * 0.56 + flag_x * 0.18, center.y + py * 0.56, mid_z))))

    v_top = bm.verts.new(Vector((center.x + flag_x * 0.36, center.y, center.z + thick * 0.92)))
    v_bot = bm.verts.new(Vector((center.x + flag_x * 0.12, center.y, center.z - thick * 0.54)))

    c_top = safe_lin_vcol(0.86 + 0.12 * height_norm, 0.92 + 0.08 * height_norm, 0.72 + 0.10 * height_norm)
    c_mid = safe_lin_vcol(0.72 + 0.12 * height_norm, 0.82 + 0.10 * height_norm, 0.64 + 0.08 * height_norm)
    c_rim = safe_lin_vcol(0.60 + 0.08 * height_norm, 0.70 + 0.08 * height_norm, 0.60 + 0.08 * height_norm)
    c_bot = safe_lin_vcol(0.59, 0.62, 0.64)

    for i in range(n):
        j = (i + 1) % n
        u0, u1 = i / n, (i + 1) / n
        fc = (ring_mid[i].co + ring_mid[j].co + v_top.co) / 3.0
        _add_face_outward(
            bm, (ring_mid[i], ring_mid[j], v_top), fc - center + Vector((0, 0, 0.4)),
            1, uv_layer, col_layer, ((u0, 0.62), (u1, 0.62), (0.5, 0.98)),
            (c_mid, c_mid, c_top), smooth=True,
        )
        fc2 = (ring_rim[i].co + ring_rim[j].co + ring_mid[j].co + ring_mid[i].co) * 0.25
        _add_face_outward(
            bm, (ring_rim[i], ring_rim[j], ring_mid[j], ring_mid[i]), fc2 - center + Vector((0, 0, 0.18)),
            1, uv_layer, col_layer, ((u0, 0.28), (u1, 0.28), (u1, 0.62), (u0, 0.62)),
            (c_rim, c_rim, c_mid, c_mid), smooth=True,
        )
        _add_face_outward(
            bm, (ring_rim[j], ring_rim[i], v_bot), Vector((0.0, 0.0, -1.0)),
            1, uv_layer, col_layer, ((u1, 0.28), (u0, 0.28), (0.5, 0.04)),
            (c_rim, c_rim, c_bot), smooth=True,
        )


def make_pine_materials(bark_path: str, foliage_path: str) -> tuple[bpy.types.Material, bpy.types.Material]:
    def _opaque(name: str, path: str, rough: float) -> bpy.types.Material:
        mat = bpy.data.materials.new(name=name)
        mat.use_backface_culling = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(path, check_existing=True)
        img.colorspace_settings.name = "sRGB"
        img.reload()
        tex.image = img
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Col"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix.inputs["A"])
        nt.links.new(vc.outputs["Color"], mix.inputs["B"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    return _opaque("Bark_Coast_Pine", bark_path, 0.86), _opaque("Foliage_Coast_Pine", foliage_path, 0.90)


def _reverse_inverted_shells(bm: bmesh.types.BMesh) -> None:
    bm.faces.ensure_lookup_table()
    seen: set[int] = set()
    for start in bm.faces:
        if start.index in seen:
            continue
        stack = [start]
        island = []
        seen.add(start.index)
        while stack:
            f = stack.pop()
            island.append(f)
            for e in f.edges:
                for lf in e.link_faces:
                    if lf.index not in seen:
                        seen.add(lf.index)
                        stack.append(lf)
        vol = 0.0
        for f in island:
            vs = f.verts
            a = vs[0].co
            for i in range(1, len(vs) - 1):
                vol += a.dot(vs[i].co.cross(vs[i + 1].co))
        if vol < 0.0:
            bmesh.ops.reverse_faces(bm, faces=island)


def build_coast_pine_a(bark_mat: bpy.types.Material, fol_mat: bpy.types.Material) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # Leaning wind-sculpted coastal pine trunk (bare lower windward side, flagged +X)
    trunk_pts = [
        Vector((0.0, 0.0, -ROOT_DEPTH_M)),
        Vector((0.0, 0.0, -0.80)),
        Vector((0.0, 0.0, 0.0)),
        Vector((-0.18, 0.06, 2.20)),
        Vector((0.15, -0.05, 4.80)),
        Vector((0.78, 0.08, 7.60)),
        Vector((1.36, -0.04, 10.20)),
        Vector((1.72, 0.04, 12.20)),
        Vector((1.90, 0.0, 12.95)),
    ]
    trunk_rads = [0.46, 0.42, 0.36, 0.30, 0.25, 0.20, 0.14, 0.09, 0.05]
    add_tube(
        bm, uv_layer, col_layer, trunk_pts, trunk_rads, sides=9,
        mat_idx=0, root_lobes=5, flatten_bottom_z=-ROOT_DEPTH_M, seed=1.3,
    )
    add_pine_roots(bm, uv_layer, col_layer, ROOT_DEPTH_M, base_r=0.36, seed=1.3)

    # 3 short windward deadwood stubs on the bare lower-mid trunk
    stubs = [
        (Vector((-0.05, 0.02, 3.8)), Vector((-1.15, 0.32, 3.55)), 0.085),
        (Vector((0.36, -0.02, 5.8)), Vector((-0.78, -0.45, 5.45)), 0.075),
        (Vector((0.88, 0.06, 7.9)), Vector((-0.30, 0.58, 7.65)), 0.065),
    ]
    for a, b, r0 in stubs:
        mid = (a + b) * 0.5 + Vector((0.0, 0.0, 0.12))
        add_tube(bm, uv_layer, col_layer, [a, mid, b], [r0, r0 * 0.65, r0 * 0.32], sides=5, mat_idx=0)

    # 4 sturdy leeward primary boughs reaching out into the flagged needle shelves
    boughs = [
        (Vector((0.68, 0.04, 7.10)), Vector((2.65, -0.95, 7.45)), 0.10),
        (Vector((0.92, 0.06, 8.20)), Vector((2.95, 1.05, 8.70)), 0.095),
        (Vector((1.28, -0.02, 9.70)), Vector((3.10, -0.45, 10.35)), 0.085),
        (Vector((1.55, 0.03, 11.10)), Vector((2.75, 0.55, 11.75)), 0.072),
    ]
    for a, b, r0 in boughs:
        mid = (a + b) * 0.5 + Vector((0.0, 0.0, -0.18))
        add_tube(bm, uv_layer, col_layer, [a, mid, b], [r0, r0 * 0.68, r0 * 0.36], sides=5, mat_idx=0)

    # 8 overlapping scalloped wind-flagged needle shelves (reaching HEIGHT_M = 13.80 m)
    shelves = [
        # (cx, cy, cz, rx, ry, thick, flag_x, sides, seed, h_norm)
        (2.45, -1.05, 7.55, 1.55, 1.30, 0.88, 0.45, 9, 1.1, 0.35),
        (2.65, 1.15, 8.65, 1.65, 1.35, 0.92, 0.52, 9, 2.3, 0.48),
        (1.05, 0.15, 8.95, 1.45, 1.40, 0.90, 0.32, 9, 3.7, 0.52),
        (2.90, -0.35, 10.35, 1.75, 1.45, 0.98, 0.55, 10, 4.9, 0.68),
        (1.45, -1.10, 10.65, 1.38, 1.20, 0.85, 0.35, 8, 5.5, 0.72),
        (2.55, 0.65, 11.65, 1.62, 1.32, 0.95, 0.48, 9, 6.8, 0.84),
        (1.25, 0.10, 12.15, 1.40, 1.25, 0.88, 0.36, 9, 7.9, 0.90),
        (2.10, -0.05, 13.00, 1.38, 1.15, 0.94, 0.35, 9, 9.1, 1.00),
    ]
    for cx, cy, cz, rx, ry, thick, fx, sides, sd, hn in shelves:
        add_needle_shelf(bm, uv_layer, col_layer, Vector((cx, cy, cz)), rx, ry, thick, fx, sides, sd, hn)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    _reverse_inverted_shells(bm)

    # Exact crown peak calibration to HEIGHT_M
    z_max = max(v.co.z for v in bm.verts)
    if z_max > 0.1:
        scale_z = HEIGHT_M / z_max
        for v in bm.verts:
            if v.co.z > 0.0:
                v.co.z *= scale_z

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bark_mat)
    obj.data.materials.append(fol_mat)
    return obj


def export_and_verify_pine(
    obj: bpy.types.Object,
    asset_id: str,
    target_height_m: float,
    root_depth_m: float,
    tri_min: int = TRI_MIN,
    tri_max: int = TRI_MAX,
) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        export_texture_dir="../textures",
        export_keep_originals=True,
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = ((img.get("name") or "") + " " + old).lower()
        fname = BARK_TEX if "bark" in raw else FOLIAGE_TEX
        img["uri"] = f"../textures/{fname}"
        img["name"] = fname
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.86 if "Bark" in mat.get("name", "") else 0.90
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    mn = [math.inf] * 3
    mx = [-math.inf] * 3
    tris = 0
    min_c0 = math.inf
    max_r = 0.0
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs and "COLOR_1" not in attrs
        p_acc = doc["accessors"][attrs["POSITION"]]
        p_bv = doc["bufferViews"][p_acc["bufferView"]]
        st = p_bv.get("byteOffset", 0) + p_acc.get("byteOffset", 0)
        stride = p_bv.get("byteStride") or 12
        for i in range(p_acc["count"]):
            x, y, z = struct.unpack_from("<3f", blob, st + i * stride)
            mn = [min(mn[k], v) for k, v in enumerate((x, y, z))]
            mx = [max(mx[k], v) for k, v in enumerate((x, y, z))]
            max_r = max(max_r, math.hypot(x, z))
        c_acc = doc["accessors"][attrs["COLOR_0"]]
        c_bv = doc["bufferViews"][c_acc["bufferView"]]
        cs = c_bv.get("byteOffset", 0) + c_acc.get("byteOffset", 0)
        comps = 4 if c_acc["type"] == "VEC4" else 3
        ctype = c_acc["componentType"]
        fmt, div, bsz = {5123: ("H", 65535.0, 2), 5126: ("f", 1.0, 4), 5121: ("B", 255.0, 1)}[ctype]
        cstride = c_bv.get("byteStride") or (comps * bsz)
        for i in range(c_acc["count"]):
            vals = struct.unpack_from(f"<{comps}{fmt}", blob, cs + i * cstride)
            min_c0 = min(min_c0, vals[0] / div, vals[1] / div, vals[2] / div)
        tris += doc["accessors"][prim["indices"]]["count"] // 3

    assert tri_min <= tris <= tri_max, f"{asset_id}: tris={tris} outside [{tri_min}..{tri_max}]"
    assert min_c0 >= 0.27, f"{asset_id}: COLOR_0 linear min {min_c0:.4f} < 0.27"
    assert abs(mn[1] - (-root_depth_m)) <= 0.05, f"{asset_id}: min_y={mn[1]:.3f}"
    assert abs(mx[1] - target_height_m) <= 0.08, f"{asset_id}: max_y={mx[1]:.3f}"
    stats = {
        "id": asset_id,
        "triangles": tris,
        "height_m": round(mx[1] - mn[1], 3),
        "above_ground_m": round(mx[1], 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(v, 3) for v in mn],
        "aabb_size_m": [round(mx[k] - mn[k], 3) for k in range(3)],
        "min_color0_lin": round(min_c0, 3),
    }
    print(f"VERIFIED {asset_id}: {json.dumps(stats)}")
    return stats


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bark_path, fol_path = ensure_coast_pine_textures(TEX_DIR, force="--regen-tex" in sys.argv)
    bark_mat, fol_mat = make_pine_materials(bark_path, fol_path)
    obj = build_coast_pine_a(bark_mat, fol_mat)
    export_and_verify_pine(obj, ASSET_ID, HEIGHT_M, ROOT_DEPTH_M)
    print("PP_COAST_PINE_A_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
