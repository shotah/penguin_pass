# SPDX-License-Identifier: CC0-1.0
"""Procedural Stylized Graphic Travel-Poster desert flora & arch kit for Penguin Pass.

Outputs 3 opaque flat-shaded matte glTF meshes (+ .bin) under
godot/assets/penguin-pass/models/, 2 seamless 512x512 matte painterly textures
under godot/assets/penguin-pass/textures/, and a Cycles studio lineup preview
at tools/models/previews/pp_desert_flora.png:

1. pp_saguaro_1   (~4.8 m tall classic 2-arm fluted saguaro cactus, 220-420 tris)
2. pp_saguaro_2   (~3.4 m tall 1-arm saguaro + barrel & prickly-pear cluster, 220-420 tris)
3. pp_desert_arch (~14.0 m wide x 9.5 m above-ground stratified sandstone arch,
                   buried rock feet to glTF Y = -1.5 m, 300-650 tris)

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_desert_flora.py"
"""

from __future__ import annotations

import json
import math
import os
import struct

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

TEX_SIZE = 512
CACTUS_TEX = "desert_flora_cactus.png"
ARCH_TEX = "desert_flora_arch.png"


# ---------------------------------------------------------------------------
# Deterministic noise, colour, and math helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(seed: float) -> float:
    return _fract(math.sin(seed * 127.1 + 311.7) * 43758.5453123)


def hash2(x: float, y: float, salt: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + salt * 74.7) * 43758.5453123)


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else (hi if x > hi else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def mix3(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    t = clamp(t)
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def hex_rgb(code: str) -> tuple[float, float, float]:
    s = code.lstrip("#")
    return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)


def srgb_luma(c: tuple[float, float, float]) -> float:
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def noise_periodic(u: float, v: float, px: int, py: int, salt: float) -> float:
    fx, fy = (u * px) % px, (v * py) % py
    ix, iy = int(math.floor(fx)), int(math.floor(fy))
    tx, ty = fx - ix, fy - iy
    sx, sy = tx * tx * (3.0 - 2.0 * tx), ty * ty * (3.0 - 2.0 * ty)
    x0, x1, y0, y1 = ix % px, (ix + 1) % px, iy % py, (iy + 1) % py
    a = lerp(hash2(x0, y0, salt), hash2(x1, y0, salt), sx)
    b = lerp(hash2(x0, y1, salt), hash2(x1, y1, salt), sx)
    return lerp(a, b, sy)


def fbm_periodic(u: float, v: float, px: int, py: int, octaves: int, salt: float) -> float:
    val, amp, norm = 0.0, 0.5, 0.0
    for o in range(octaves):
        val += amp * noise_periodic(u, v, px << o, py << o, salt + o * 19.3)
        norm += amp
        amp *= 0.5
    return val / norm


def _orthonormal_frame(tangent: Vector) -> tuple[Vector, Vector]:
    n = tangent.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = n.cross(ref).normalized()
    return u, n.cross(u).normalized()


# ---------------------------------------------------------------------------
# 512x512 seamless matte painterly textures (sRGB luma strictly in 0.18..0.88)
# ---------------------------------------------------------------------------


def _write_texture(path: str, name: str, painter) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    n = TEX_SIZE
    buf = [0.0] * (n * n * 4)
    lum_min, lum_max = 1.0, 0.0
    for py in range(n):
        v, row = py / n, py * n
        for px in range(n):
            r, g, b = painter(px / n, v)
            lum = srgb_luma((r, g, b))
            lum_min, lum_max = min(lum_min, lum), max(lum_max, lum)
            i = (row + px) * 4
            buf[i], buf[i + 1], buf[i + 2], buf[i + 3] = r, g, b, 1.0
    assert 0.18 <= lum_min and lum_max <= 0.88, f"{name} luma [{lum_min:.3f}..{lum_max:.3f}] outside 0.18..0.88"
    img = bpy.data.images.new(name, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = path
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {path} (sRGB luma [{lum_min:.3f}..{lum_max:.3f}])")


def generate_textures(tex_dir: str) -> dict[str, str]:
    c_dark, c_mid, c_sun, c_dust = hex_rgb("#55784B"), hex_rgb("#658A57"), hex_rgb("#7DA16C"), hex_rgb("#A6B88D")

    def cactus_px(u: float, v: float) -> tuple[float, float, float]:
        rib = 0.5 + 0.5 * math.cos(u * math.tau * 6.0)
        broad = fbm_periodic(u, v, 3, 4, 2, 17.3)
        dab = fbm_periodic(u, v, 8, 12, 2, 43.1)
        t = clamp(0.16 + 0.68 * (rib ** 0.85) + (broad - 0.5) * 0.22 + (dab - 0.5) * 0.10)
        base = mix3(c_dark, c_mid, t * 2.0) if t < 0.5 else mix3(c_mid, c_sun, (t - 0.5) * 2.0)
        crest = max(0.0, (rib - 0.91) / 0.09)
        dash = 0.5 + 0.5 * math.cos(v * math.tau * 16.0)
        if crest > 0.0 and dash > 0.76:
            base = mix3(base, c_dust, crest * ((dash - 0.76) / 0.24) * 0.34)
        s = 0.96 + 0.07 * (dab - 0.5)
        return (clamp(base[0] * s, 0.22, 0.84), clamp(base[1] * s, 0.25, 0.86), clamp(base[2] * s, 0.20, 0.80))

    strata = (
        (0.00, 0.16, hex_rgb("#C46C3E")), (0.16, 0.26, hex_rgb("#8C4B32")),
        (0.26, 0.45, hex_rgb("#D68D57")), (0.45, 0.54, hex_rgb("#9E5637")),
        (0.54, 0.73, hex_rgb("#C87444")), (0.73, 0.82, hex_rgb("#8C4B32")),
        (0.82, 0.94, hex_rgb("#D68D57")), (0.94, 1.00, hex_rgb("#A85B39")),
    )

    def arch_px(u: float, v: float) -> tuple[float, float, float]:
        vw = (v + 0.012 * math.sin(u * math.tau * 2.0 + 0.4) + 0.005 * math.sin(u * math.tau * 4.0 - 1.2)) % 1.0
        col, seam, n_s = strata[0][2], 0.0, len(strata)
        for idx, (v0, v1, c) in enumerate(strata):
            if v0 <= vw < v1:
                col, bw = c, 0.026
                if vw - v0 < bw:
                    col = mix3(strata[(idx - 1) % n_s][2], c, 0.5 + 0.5 * (vw - v0) / bw)
                elif v1 - vw < bw:
                    col = mix3(c, strata[(idx + 1) % n_s][2], 0.5 - 0.5 * (v1 - vw) / bw)
                d_edge = min(vw - v0, v1 - vw)
                if d_edge < 0.008:
                    seam = (1.0 - d_edge / 0.008) ** 2
                break
        broad = fbm_periodic(u, v, 4, 3, 2, 71.7)
        fine = noise_periodic(u, v, 24, 24, 97.1)
        s = (0.955 + 0.095 * (broad - 0.5) + 0.045 * (fine - 0.5)) * (1.0 - 0.11 * seam)
        return (clamp(col[0] * s, 0.24, 0.88), clamp(col[1] * s, 0.18, 0.72), clamp(col[2] * s, 0.14, 0.52))

    paths = {CACTUS_TEX: os.path.join(tex_dir, CACTUS_TEX), ARCH_TEX: os.path.join(tex_dir, ARCH_TEX)}
    _write_texture(paths[CACTUS_TEX], CACTUS_TEX, cactus_px)
    _write_texture(paths[ARCH_TEX], ARCH_TEX, arch_px)
    return paths


# ---------------------------------------------------------------------------
# Cactus geometry helpers & builders (pp_saguaro_1, pp_saguaro_2)
# ---------------------------------------------------------------------------


def _add_face_outward(bm, verts, expected_out, uv_layer, col_layer, uvs, cols) -> None:
    vl, ul, cl = list(verts), list(uvs), list(cols)
    if len(set(vl)) < 3:
        return
    cross = (vl[1].co - vl[0].co).cross(vl[2].co - vl[0].co)
    if cross.length < 1e-9:
        return
    if cross.dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    try:
        face = bm.faces.new(vl)
    except ValueError:
        return
    face.material_index = 0
    face.smooth = False
    for loop, uv, col in zip(face.loops, ul, cl):
        loop[uv_layer].uv = uv
        loop[col_layer] = col


def _ao_tint(ao: float, tint: tuple[float, float, float] = (1.0, 1.0, 1.0)) -> tuple[float, float, float, float]:
    return (clamp(tint[0] * ao, 0.64, 1.0), clamp(tint[1] * ao, 0.64, 1.0), clamp(tint[2] * ao, 0.64, 1.0), 1.0)


def _add_fluted_limb(
    bm, uv_layer, col_layer, centers: list[Vector], radii: list[float], ribs: int, rib_depth: float,
    yaw_offset: float, v_scale: float, cap_bottom: bool,
    base_tint=(1.0, 1.0, 1.0), crown_tint=(1.04, 1.03, 0.95), dome_h: float = 0.62,
) -> None:
    """Vertically-ribbed cactus trunk, arm, or barrel with blunt faceted dome cap."""
    n_ring, n_pts = ribs * 2, len(centers)
    tangents = [
        ((centers[1] - centers[0]) if i == 0 else ((centers[-1] - centers[-2]) if i == n_pts - 1 else (centers[i + 1] - centers[i - 1]))).normalized()
        for i in range(n_pts)
    ]
    u_ax, v_ax = _orthonormal_frame(tangents[0])
    cu, su = math.cos(yaw_offset), math.sin(yaw_offset)
    u_ax, v_ax = u_ax * cu + v_ax * su, -u_ax * su + v_ax * cu
    frames = [(u_ax, v_ax)]
    for i in range(1, n_pts):
        axis = tangents[i - 1].cross(tangents[i])
        if axis.length > 1e-6:
            ang = math.acos(clamp(tangents[i - 1].dot(tangents[i]), -1.0, 1.0))
            u_ax = (Matrix.Rotation(ang, 3, axis.normalized()) @ u_ax).normalized()
            v_ax = tangents[i].cross(u_ax).normalized()
        frames.append((u_ax, v_ax))

    rings, ring_cols, ring_vs, arc = [], [], [], 0.0
    for i, (pt, rad) in enumerate(zip(centers, radii)):
        if i > 0:
            arc += (pt - centers[i - 1]).length
        ring_vs.append(arc * v_scale)
        u_vec, v_vec = frames[i]
        tf = i / max(n_pts - 1, 1)
        tint = mix3(base_tint, crown_tint, tf)
        ring, cols = [], []
        for k in range(n_ring):
            ang = (k / n_ring) * math.tau
            crest = (k % 2) == 0
            r_eff = rad * (1.0 + rib_depth if crest else 1.0 - rib_depth)
            p = pt + (u_vec * math.cos(ang) + v_vec * math.sin(ang)) * r_eff
            if i == 0 and cap_bottom:
                p.z = 0.0
            ring.append(bm.verts.new(p))
            ao = (1.00 if crest else 0.78) * lerp(0.76, 1.00, clamp(p.z / 0.85)) * lerp(0.95, 1.03, tf)
            cols.append(_ao_tint(ao, tint))
        rings.append(ring)
        ring_cols.append(cols)

    u_span = ribs / 6.0
    for i in range(n_pts - 1):
        mid_c = (centers[i] + centers[i + 1]) * 0.5
        for k in range(n_ring):
            kn = (k + 1) % n_ring
            va, vb, vc, vd = rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]
            u0, u1 = (k / n_ring) * u_span, ((k + 1) / n_ring) * u_span
            _add_face_outward(
                bm, (va, vb, vc, vd), (va.co + vb.co + vc.co + vd.co) * 0.25 - mid_c, uv_layer, col_layer,
                ((u0, ring_vs[i]), (u1, ring_vs[i]), (u1, ring_vs[i + 1]), (u0, ring_vs[i + 1])),
                (ring_cols[i][k], ring_cols[i][kn], ring_cols[i + 1][kn], ring_cols[i + 1][k]),
            )

    # Blunt rounded-faceted dome crown (shoulder bevel ring -> crown apex)
    end_dir, (u_top, v_top_ax) = tangents[-1], frames[-1]
    sh_c, sh_r, v_sh = centers[-1] + end_dir * (radii[-1] * dome_h * 0.55), radii[-1] * 0.62, ring_vs[-1] + radii[-1] * v_scale * 0.45
    sh_ring, sh_cols = [], []
    for k in range(n_ring):
        ang, crest = (k / n_ring) * math.tau, (k % 2) == 0
        r_eff = sh_r * (1.0 + rib_depth * 0.65 if crest else 1.0 - rib_depth * 0.65)
        sh_ring.append(bm.verts.new(sh_c + (u_top * math.cos(ang) + v_top_ax * math.sin(ang)) * r_eff))
        sh_cols.append(_ao_tint(1.00 if crest else 0.88, crown_tint))
    apex = bm.verts.new(centers[-1] + end_dir * (radii[-1] * dome_h))
    c_apex, v_top, mid_cap = _ao_tint(1.00, crown_tint), v_sh + radii[-1] * v_scale * 0.40, (centers[-1] + sh_c) * 0.5
    for k in range(n_ring):
        kn = (k + 1) % n_ring
        u0, u1 = (k / n_ring) * u_span, ((k + 1) / n_ring) * u_span
        va, vb, vc, vd = rings[-1][k], rings[-1][kn], sh_ring[kn], sh_ring[k]
        _add_face_outward(
            bm, (va, vb, vc, vd), ((va.co + vb.co + vc.co + vd.co) * 0.25 - mid_cap) + end_dir * 0.35, uv_layer, col_layer,
            ((u0, ring_vs[-1]), (u1, ring_vs[-1]), (u1, v_sh), (u0, v_sh)),
            (ring_cols[-1][k], ring_cols[-1][kn], sh_cols[kn], sh_cols[k]),
        )
        _add_face_outward(
            bm, (sh_ring[k], sh_ring[kn], apex), end_dir, uv_layer, col_layer,
            ((u0, v_sh), (u1, v_sh), ((u0 + u1) * 0.5, v_top)),
            (sh_cols[k], sh_cols[kn], c_apex),
        )

    # Closed flat base cap for watertight signed-volume verification
    v_base = bm.verts.new(Vector((centers[0].x, centers[0].y, 0.0)) if cap_bottom else centers[0])
    c_base, base_out = _ao_tint(0.74, base_tint), (Vector((0.0, 0.0, -1.0)) if cap_bottom else -tangents[0])
    for k in range(n_ring):
        kn = (k + 1) % n_ring
        _add_face_outward(
            bm, (rings[0][kn], rings[0][k], v_base), base_out, uv_layer, col_layer,
            ((0.25, 0.05), (0.75, 0.05), (0.50, 0.15)), (ring_cols[0][kn], ring_cols[0][k], c_base),
        )


def _add_prickly_pear_pad(bm, uv_layer, col_layer, center: Vector, w: float, h: float, th: float, rot_deg, tint) -> None:
    """Solid faceted 3D opuntia prickly-pear paddle (12 tris, zero thin cards)."""
    rot = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix()
    profile = [(0.0, -0.50), (0.46, -0.18), (0.50, 0.24), (0.0, 0.52), (-0.50, 0.24), (-0.46, -0.18)]
    rim, rim_cols = [], []
    for px, pz in profile:
        p = center + rot @ Vector((px * w, 0.0, pz * h))
        p.z = max(0.0, p.z)
        rim.append(bm.verts.new(p))
        rim_cols.append(_ao_tint(lerp(0.76, 1.00, clamp((pz + 0.50) / 1.02)), tint))
    v_f = bm.verts.new(center + rot @ Vector((0.0, -th * 0.5, 0.02 * h)))
    v_b = bm.verts.new(center + rot @ Vector((0.0, th * 0.5, 0.02 * h)))
    c_mid, f_dir = _ao_tint(0.96, tint), rot @ Vector((0.0, -1.0, 0.0))
    n = len(rim)
    for k in range(n):
        kn = (k + 1) % n
        u0, u1 = 0.08 + 0.14 * (k / n), 0.08 + 0.14 * ((k + 1) / n)
        _add_face_outward(bm, (rim[k], rim[kn], v_f), f_dir, uv_layer, col_layer, ((u0, 0.25), (u1, 0.25), (0.16, 0.65)), (rim_cols[k], rim_cols[kn], c_mid))
        _add_face_outward(bm, (rim[kn], rim[k], v_b), -f_dir, uv_layer, col_layer, ((u1, 0.25), (u0, 0.25), (0.16, 0.65)), (rim_cols[kn], rim_cols[k], c_mid))


def _finalize_mesh(name: str, bm: bmesh.types.BMesh, mat: bpy.types.Material, z_min_target: float = 0.0) -> bpy.types.Object:
    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY", ngon_method="BEAUTY")
    z_min = min(v.co.z for v in bm.verts)
    if abs(z_min - z_min_target) > 1e-5:
        bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, z_min_target - z_min)))
    mesh = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


def build_saguaro_1(mat: bpy.types.Material) -> bpy.types.Object:
    """1. pp_saguaro_1: ~4.8 m tall classic 2-arm faceted saguaro cactus."""
    bm = bmesh.new()
    uv, col = bm.loops.layers.uv.new("UVMap"), bm.loops.layers.color.new("Col")
    _add_fluted_limb(
        bm, uv, col,
        [Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.58)), Vector((0.02, -0.01, 2.05)), Vector((0.03, 0.01, 3.50)), Vector((0.01, 0.02, 4.62))],
        [0.34, 0.30, 0.35, 0.33, 0.29], ribs=6, rib_depth=0.115, yaw_offset=0.25, v_scale=0.30, cap_bottom=True,
    )
    _add_fluted_limb(
        bm, uv, col,
        [Vector((-0.12, -0.02, 1.92)), Vector((-0.78, -0.06, 2.02)), Vector((-1.15, -0.09, 2.46)), Vector((-1.18, -0.08, 3.18)), Vector((-1.14, -0.06, 3.80))],
        [0.19, 0.22, 0.24, 0.23, 0.21], ribs=5, rib_depth=0.11, yaw_offset=0.10, v_scale=0.34, cap_bottom=False,
    )
    _add_fluted_limb(
        bm, uv, col,
        [Vector((0.12, 0.03, 2.42)), Vector((0.72, 0.14, 2.52)), Vector((1.04, 0.20, 2.94)), Vector((1.06, 0.21, 3.58)), Vector((1.02, 0.19, 4.16))],
        [0.18, 0.21, 0.23, 0.22, 0.20], ribs=5, rib_depth=0.11, yaw_offset=0.45, v_scale=0.34, cap_bottom=False,
    )
    return _finalize_mesh("pp_saguaro_1", bm, mat, z_min_target=0.0)


def build_saguaro_2(mat: bpy.types.Material) -> bpy.types.Object:
    """2. pp_saguaro_2: ~3.4 m asymmetric 1-arm saguaro + barrel & prickly-pear cluster."""
    bm = bmesh.new()
    uv, col = bm.loops.layers.uv.new("UVMap"), bm.loops.layers.color.new("Col")
    _add_fluted_limb(
        bm, uv, col,
        [Vector((-0.16, 0.0, 0.0)), Vector((-0.14, 0.0, 0.78)), Vector((-0.08, 0.02, 2.02)), Vector((-0.04, 0.04, 3.24))],
        [0.30, 0.27, 0.30, 0.26], ribs=6, rib_depth=0.115, yaw_offset=0.15, v_scale=0.32, cap_bottom=True,
    )
    _add_fluted_limb(
        bm, uv, col,
        [Vector((-0.22, -0.02, 1.26)), Vector((-0.78, -0.08, 1.38)), Vector((-1.08, -0.10, 1.78)), Vector((-1.10, -0.09, 2.34)), Vector((-1.05, -0.07, 2.78))],
        [0.17, 0.20, 0.22, 0.21, 0.19], ribs=5, rib_depth=0.11, yaw_offset=0.35, v_scale=0.35, cap_bottom=False,
    )
    _add_fluted_limb(
        bm, uv, col,
        [Vector((0.56, -0.34, 0.0)), Vector((0.56, -0.34, 0.30)), Vector((0.56, -0.34, 0.56))],
        [0.32, 0.40, 0.33], ribs=6, rib_depth=0.125, yaw_offset=0.40, v_scale=0.45, cap_bottom=True,
        base_tint=(1.00, 1.01, 0.90), crown_tint=(1.12, 1.06, 0.80), dome_h=0.48,
    )
    for ctr, w, h, th, rdeg, tint in (
        (Vector((0.68, 0.22, 0.34)), 0.58, 0.68, 0.15, (6.0, 8.0, 22.0), (0.94, 1.02, 0.96)),
        (Vector((0.96, 0.30, 0.78)), 0.50, 0.60, 0.13, (-5.0, 16.0, 34.0), (1.04, 1.04, 0.90)),
        (Vector((0.40, 0.32, 0.84)), 0.46, 0.56, 0.12, (8.0, -14.0, -14.0), (1.04, 1.04, 0.90)),
        (Vector((-0.66, -0.32, 0.30)), 0.54, 0.62, 0.14, (-6.0, -10.0, -28.0), (0.94, 1.02, 0.96)),
    ):
        _add_prickly_pear_pad(bm, uv, col, ctr, w, h, th, rdeg, tint)
    return _finalize_mesh("pp_saguaro_2", bm, mat, z_min_target=0.0)


# ---------------------------------------------------------------------------
# Natural stratified sandstone arch builder (pp_desert_arch)
# ---------------------------------------------------------------------------


def _bisect_solid(bm: bmesh.types.BMesh, plane_co: Vector, plane_no: Vector) -> None:
    ret = bmesh.ops.bisect_plane(
        bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
        plane_co=plane_co, plane_no=plane_no, clear_outer=True, clear_inner=False,
    )
    cut_edges = [e for e in ret["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
    if len(cut_edges) >= 3:
        try:
            bmesh.ops.contextual_create(bm, geom=cut_edges)
        except Exception:
            pass


def _build_sandstone_lobe(seed: int, radii, side_cuts: int, top_cuts: int, offset, rot_deg=(0.0, 0.0, 0.0), bevel_w: float = 0.085) -> bmesh.types.BMesh:
    """Stepped flat-topped sandstone cleavage lobe in pp_cliff_sandstone_a grammar."""
    rx, ry, rz = radii
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=max(rx, ry, rz) * 4.0)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0.0, 0.0, rz * 0.45)))
    _bisect_solid(bm, Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, -1.0)))

    for i in range(side_cuts):
        ang = (i / side_cuts) * math.tau + (hash1(seed * 17.3 + i * 5.1) - 0.5) * (math.tau / side_cuts) * 0.55
        tilt = 0.05 + 0.14 * hash1(seed * 23.1 + i * 7.7)
        n = Vector((math.cos(ang) * math.cos(tilt), math.sin(ang) * math.cos(tilt), math.sin(tilt))).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        _bisect_solid(bm, n * (r_dir * (0.80 + 0.24 * hash1(seed * 31.7 + i * 11.3))) + Vector((0.0, 0.0, rz * 0.20)), n)

    top_n = Vector(((hash1(seed * 41.2) - 0.5) * 0.14, (hash1(seed * 43.8) - 0.5) * 0.14, 1.0)).normalized()
    _bisect_solid(bm, Vector((0.0, 0.0, rz)), top_n)
    for i in range(top_cuts):
        ang, elev = hash1(seed * 53.9 + i * 13.7) * math.tau, 0.65 + 0.45 * hash1(seed * 59.1 + i * 17.3)
        n = Vector((math.cos(ang) * math.cos(elev), math.sin(ang) * math.cos(elev), math.sin(elev))).normalized()
        r_dir = 1.0 / math.hypot(math.cos(ang) / rx, math.sin(ang) / ry)
        _bisect_solid(bm, n * ((r_dir * math.cos(elev) + rz * math.sin(elev)) * (0.78 + 0.18 * hash1(seed * 67.3 + i * 19.1))), n)

    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.04)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    sharp = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(26.0) and e.calc_length() > bevel_w * 2.5]
    if sharp:
        bmesh.ops.bevel(bm, geom=sharp, offset=bevel_w, offset_type="OFFSET", segments=1, profile=0.5, affect="EDGES", clamp_overlap=True)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    xform = Matrix.Translation(Vector(offset)) @ Euler(tuple(math.radians(a) for a in rot_deg), "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=xform, verts=bm.verts[:])
    return bm


def _build_arch_spine() -> bmesh.types.BMesh:
    """Continuous faceted red-rock sandstone arch vault from Z=-1.5 over Z=9.45 crown to Z=-1.5."""
    bm = bmesh.new()
    stations = [
        (-5.65, 0.10, -1.50, 1.55, 1.95), (-5.45, 0.05, 1.20, 1.45, 1.85),
        (-4.95, 0.00, 3.85, 1.32, 1.72),  (-4.05, -0.06, 6.25, 1.24, 1.60),
        (-2.50, -0.10, 7.95, 1.26, 1.52), (-0.30, -0.05, 8.65, 1.08, 1.42),
        (2.05, 0.04, 8.40, 1.20, 1.50),   (3.95, 0.10, 6.80, 1.32, 1.66),
        (5.00, 0.12, 4.30, 1.44, 1.82),   (5.50, 0.08, 1.40, 1.56, 1.96),
        (5.75, 0.05, -1.50, 1.68, 2.08),
    ]
    profile = [(0.95, -0.78), (0.92, 0.78), (0.18, 1.00), (-0.88, 0.76), (-0.90, -0.76), (0.18, -1.00)]
    centers = [Vector((s[0], s[1], s[2])) for s in stations]
    n_st, rings = len(stations), []
    for i, (cx, _cy, cz, rad_p, dep_y) in enumerate(stations):
        tang = ((centers[1] - centers[0]) if i == 0 else ((centers[-1] - centers[-2]) if i == n_st - 1 else (centers[i + 1] - centers[i - 1]))).normalized()
        n_xz = Vector((-tang.z, 0.0, tang.x)).normalized()
        if n_xz.dot(Vector((cx, 0.0, cz - 2.2))) < 0.0:
            n_xz = -n_xz
        ring = []
        for k, (op, dy) in enumerate(profile):
            j = 1.0 + 0.04 * (hash2(i * 3.1, k * 7.7, 13.0) - 0.5)
            p = centers[i] + n_xz * (op * rad_p * j) + Vector((0.0, dy * dep_y * j, 0.0))
            if i in (0, n_st - 1):
                p.z = -1.50
            ring.append(bm.verts.new(p))
        rings.append(ring)

    m = len(profile)
    for i in range(n_st - 1):
        for k in range(m):
            kn = (k + 1) % m
            bm.faces.new((rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm


def build_desert_arch(mat: bpy.types.Material) -> bpy.types.Object:
    """3. pp_desert_arch: ~14.0 m wide x 9.5 m above-ground stratified sandstone arch."""
    parts = [
        _build_arch_spine(),
        _build_sandstone_lobe(311, (2.35, 2.25, 4.40), 5, 1, (-5.55, -0.15, -1.55), (0.8, -1.2, 12.0), 0.09),
        _build_sandstone_lobe(337, (1.80, 1.85, 5.20), 5, 1, (-4.65, 0.28, 0.65), (-1.0, 2.5, -14.0), 0.085),
        _build_sandstone_lobe(353, (2.55, 2.35, 5.10), 5, 1, (5.65, 0.18, -1.55), (-0.8, 1.2, -16.0), 0.09),
        _build_sandstone_lobe(379, (1.85, 1.95, 5.80), 5, 1, (4.85, -0.24, 1.55), (1.0, -2.0, 18.0), 0.085),
        # Flush stepped mesa caprock sitting cleanly atop the upper arch crest (no underside poke)
        _build_sandstone_lobe(401, (2.70, 1.04, 1.48), 5, 1, (0.95, 0.02, 8.48), (0.4, -1.2, 4.0), 0.08),
    ]
    combined = bmesh.new()
    for part in parts:
        tmp = bpy.data.meshes.new("_tmp_arch_part")
        part.to_mesh(tmp)
        part.free()
        combined.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)

    _bisect_solid(combined, Vector((0.0, 0.0, -1.50)), Vector((0.0, 0.0, -1.0)))
    bmesh.ops.triangulate(combined, faces=combined.faces[:])
    bmesh.ops.recalc_face_normals(combined, faces=combined.faces[:])

    xs, ys, zs = [v.co.x for v in combined.verts], [v.co.y for v in combined.verts], [v.co.z for v in combined.verts]
    bmesh.ops.translate(combined, verts=combined.verts[:], vec=Vector((-0.5 * (min(xs) + max(xs)), -0.5 * (min(ys) + max(ys)), 0.0)))
    sx, sz_above = 14.0 / (max(xs) - min(xs)), 9.5 / max(max(zs), 1e-4)
    for v in combined.verts:
        v.co.x *= sx
        v.co.y *= sx
        v.co.z = v.co.z * sz_above if v.co.z > 0.0 else max(-1.50, v.co.z)
    for f in combined.faces:
        f.smooth = False

    mesh = bpy.data.meshes.new("pp_desert_arch")
    obj = bpy.data.objects.new("pp_desert_arch", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    combined.to_mesh(mesh)
    combined.free()
    mesh.update()

    # Horizontal sedimentary strata UVs matching pp_cliff_sandstone_a
    uv_data = mesh.uv_layers.new(name="UVMap").data
    for poly in mesh.polygons:
        ax, ay = abs(poly.normal.x), abs(poly.normal.y)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            uv_data[li].uv = ((co.x if ay >= ax else co.y) * 0.14, (co.z + 1.50) * 0.22)

    col_attr = mesh.color_attributes.new(name="Col", type="BYTE_COLOR", domain="CORNER")
    mesh.color_attributes.active_color = col_attr
    mesh.color_attributes.render_color_index = 0
    areas = sorted(p.area for p in mesh.polygons)
    bevel_thresh = areas[len(areas) // 3] if areas else 0.0
    for poly in mesh.polygons:
        fn = poly.normal
        sky_lift = 0.94 + (0.05 if (poly.area <= bevel_thresh and fn.z > -0.1) else 0.0) + 0.06 * max(0.0, fn.z - 0.25) - 0.20 * max(0.0, -fn.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            r = g = b = sky_lift
            if co.z < 1.6:
                u = clamp((1.6 - co.z) / 3.1) ** 1.25
                r, g, b = r * (1.0 - 0.14 * u), g * (1.0 - 0.20 * u), b * (1.0 - 0.22 * u)
            if fn.z < -0.25 and abs(co.x) < 4.5 and co.z > 2.5:
                r, g, b = r * 0.90, g * 0.84, b * 0.82
            col_attr.data[li].color = (clamp(r, 0.62, 1.0), clamp(g, 0.60, 1.0), clamp(b, 0.60, 1.0), 1.0)
    return obj


# ---------------------------------------------------------------------------
# Material, glTF export, and strict programmatic verification
# ---------------------------------------------------------------------------


def _make_opaque_mat(name: str, tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out, bsdf = nodes.new("ShaderNodeOutputMaterial"), nodes.new("ShaderNodeBsdfPrincipled")
    tex, vc = nodes.new("ShaderNodeTexImage"), nodes.new("ShaderNodeVertexColor")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)
    tex.image.reload()
    vc.layer_name = "Col"
    mix = nodes.new("ShaderNodeMix")
    mix.data_type, mix.blend_type, mix.inputs["Factor"].default_value = "RGBA", "MULTIPLY", 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _read_accessor(doc: dict, blob: bytes, idx: int):
    acc, bv = doc["accessors"][idx], doc["bufferViews"][doc["accessors"][idx]["bufferView"]]
    start, atype, ctype = bv.get("byteOffset", 0) + acc.get("byteOffset", 0), acc["type"], acc["componentType"]
    if atype == "VEC3" and ctype == 5126:
        st = bv.get("byteStride") or 12
        return [struct.unpack_from("<3f", blob, start + i * st) for i in range(acc["count"])]
    if atype == "SCALAR" and ctype in (5121, 5123, 5125):
        fmt, step = {5121: ("<B", 1), 5123: ("<H", 2), 5125: ("<I", 4)}[ctype]
        st = bv.get("byteStride") or step
        return [struct.unpack_from(fmt, blob, start + i * st)[0] for i in range(acc["count"])]
    if atype in ("VEC3", "VEC4") and ctype in (5121, 5123, 5126):
        comps = 4 if atype == "VEC4" else 3
        fc, step, sc = {5121: ("B", 1, 1.0 / 255.0), 5123: ("H", 2, 1.0 / 65535.0), 5126: ("f", 4, 1.0)}[ctype]
        st = bv.get("byteStride") or (comps * step)
        return [tuple(v * sc for v in struct.unpack_from(f"<{comps}{fc}", blob, start + i * st)) for i in range(acc["count"])]
    raise RuntimeError(f"Unsupported accessor {atype}/{ctype}")


def export_and_verify(obj, asset_id: str, kind: str, tex_name: str, budget: tuple[int, int], orig_base: bool, exp_ymin: float, notes: str) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_viewport = obj.hide_render = False
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    kw = dict(
        filepath=path, export_format="GLTF_SEPARATE", use_selection=True, export_apply=True,
        export_yup=True, export_texcoords=True, export_normals=True, export_materials="EXPORT",
        export_image_format="AUTO", export_vertex_color="ACTIVE", export_all_vertex_colors=False,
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
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/") and os.path.isfile(os.path.join(MODELS_DIR, old)):
            os.remove(os.path.join(MODELS_DIR, old))
        img["uri"], img["name"] = f"../textures/{tex_name}", tex_name
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"], pbr["roughnessFactor"], pbr["baseColorFactor"] = 0.0, 0.96, [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"], mat["doubleSided"] = "OPAQUE", False
        mat.pop("alphaCutoff", None)
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    for node in doc.get("nodes", []):
        assert not any(k in node for k in ("translation", "rotation", "scale", "matrix")), f"{asset_id}: node transform found"
    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE" and mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0 and pbr["roughnessFactor"] == 0.96
        assert mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor") == 0.0

    mins, maxs, max_r, total_tris = [math.inf] * 3, [-math.inf] * 3, 0.0, 0
    luma_min, luma_max, outward_ok, outward_total, signed_vol6 = 1.0, 0.0, 0, 0, 0.0
    surfaces = []
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs and "COLOR_1" not in attrs, f"{asset_id}: COLOR_0/COLOR_1 violation"
        pos = _read_accessor(doc, blob, attrs["POSITION"])
        nrm = _read_accessor(doc, blob, attrs["NORMAL"])
        idx = _read_accessor(doc, blob, prim["indices"])
        col = _read_accessor(doc, blob, attrs["COLOR_0"])
        for x, y, z in pos:
            mins = [min(mins[0], x), min(mins[1], y), min(mins[2], z)]
            maxs = [max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)]
            max_r = max(max_r, math.hypot(x, z))
        for c in col:
            luma = srgb_luma((c[0] ** (1.0 / 2.2), c[1] ** (1.0 / 2.2), c[2] ** (1.0 / 2.2)))
            luma_min, luma_max = min(luma_min, luma), max(luma_max, luma)
        for t in range(0, len(idx), 3):
            ia, ib, ic = idx[t], idx[t + 1], idx[t + 2]
            pa, pb, pc = Vector(pos[ia]), Vector(pos[ib]), Vector(pos[ic])
            gn = (pb - pa).cross(pc - pa)
            signed_vol6 += pa.dot(pb.cross(pc))
            if gn.length >= 1e-8:
                outward_total += 1
                if gn.dot(Vector(nrm[ia]) + Vector(nrm[ib]) + Vector(nrm[ic])) > 0.0:
                    outward_ok += 1
        tris = len(idx) // 3
        total_tris += tris
        surfaces.append(dict(material=doc["materials"][prim["material"]]["name"], triangles=tris, cull_disabled=False, vertex_color=True, transparency="disabled", alpha_scissor_threshold=0.0))

    assert budget[0] <= total_tris <= budget[1], f"{asset_id}: tris={total_tris} outside {budget}"
    assert outward_ok == outward_total > 0 and signed_vol6 > 0.0, f"{asset_id}: normals={outward_ok}/{outward_total} vol={signed_vol6:.2f}"
    assert abs(mins[1] - exp_ymin) < 0.015, f"{asset_id}: y_min={mins[1]:.3f} != {exp_ymin:.3f}"
    assert 0.55 <= luma_min and (luma_max - luma_min) >= 0.04, f"{asset_id}: COLOR_0 sRGB [{luma_min:.3f}..{luma_max:.3f}]"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    entry = dict(
        id=asset_id, pack="penguin-pass", kind=kind, path=f"res://assets/penguin-pass/models/{asset_id}.gltf",
        license="CC0-1.0", triangles=total_tris, height_m=round(size[1], 3), footprint_radius_m=round(max_r, 3),
        aabb_min_m=[round(v, 3) for v in mins], aabb_size_m=size, material_count=len(surfaces), mesh_count=1,
        alpha_cutout=False, vertex_color=True, vertex_color_use_as_albedo=False, surfaces=surfaces,
        origin_at_base=orig_base, lift_m=0.0, up_axis="Y",
        scale="1 unit = 1 metre. The glTF node has no translation, rotation, or scale.", notes=notes,
    )
    print(f"  OK {asset_id:15s}: tris={total_tris:3d} size={size} ymin={entry['aabb_min_m'][1]:.3f} r={entry['footprint_radius_m']:.3f}m c0_srgb=[{luma_min:.3f}..{luma_max:.3f}] normals={outward_ok}/{outward_total} vol={signed_vol6/6.0:.2f}m3")
    return entry


# ---------------------------------------------------------------------------
# Cycles studio lineup preview on warm desert sand ground
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat


def render_preview(objs: dict[str, bpy.types.Object]) -> None:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for ob in objs.values():
        ob.hide_render = True

    sand_lin = tuple(c ** 2.2 for c in hex_rgb("#C99B6E")) + (1.0,)
    bpy.ops.mesh.primitive_plane_add(size=220.0, location=(0.0, 0.0, 0.0))
    bpy.context.active_object.data.materials.append(_make_flat_mat("_prev_sand", sand_lin))

    for z, h, rgba in ((0.5, 1.0, (0.85, 0.22, 0.06, 1.0)), (1.4, 0.8, (0.88, 0.85, 0.78, 1.0))):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.06, depth=h, location=(-9.4, -2.2, z))
        bpy.context.active_object.data.materials.append(_make_flat_mat(f"_prev_post_{z}", rgba))

    for idx, (aid, loc, yaw) in enumerate((
        ("pp_saguaro_1", (-6.9, -2.0, 0.0), -18.0),
        ("pp_saguaro_2", (-3.5, -2.6, 0.0), 16.0),
        ("pp_desert_arch", (4.5, 1.8, 0.0), -14.0),
    )):
        dup = objs[aid].copy()
        dup.data = objs[aid].data
        dup.name, dup.location, dup.rotation_euler, dup.hide_render = f"_prev_{idx}_{aid}", loc, (0.0, 0.0, math.radians(yaw)), False
        bpy.context.collection.objects.link(dup)

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy, sun.data.color = 3.1, (1.0, 0.94, 0.83)
    sun.rotation_euler = (math.radians(52.0), math.radians(12.0), math.radians(-38.0))

    scene = bpy.context.scene
    scene.render.engine, scene.cycles.device, scene.cycles.samples, scene.cycles.use_denoising = "CYCLES", "CPU", 36, True
    scene.render.image_settings.file_format, scene.render.film_transparent = "PNG", False
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x, scene.render.resolution_y = 1600, 760

    world = scene.world or bpy.data.worlds.new("DesertPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = tuple(c ** 2.2 for c in hex_rgb("#C9D6DF")) + (1.0,)
        bg.inputs[1].default_value = 0.78

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type, cam.data.lens, cam.data.clip_end = "PERSP", 40.0, 300.0
    target, dist, elev = Vector((0.35, -0.3, 4.15)), 27.5, math.radians(14.5)
    cam.location = target + Vector((0.0, -dist * math.cos(elev), dist * math.sin(elev)))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    out_path = os.path.join(PREVIEW_DIR, "pp_desert_flora.png")
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"wrote {out_path}")


def main() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    tex_paths = generate_textures(TEX_DIR)
    mat_cactus = _make_opaque_mat("Cactus_Desert", tex_paths[CACTUS_TEX])
    mat_arch = _make_opaque_mat("Rock_Sandstone_Arch", tex_paths[ARCH_TEX])

    specs = (
        ("pp_saguaro_1", "cactus", mat_cactus, CACTUS_TEX, build_saguaro_1, (220, 420), True, 0.0,
         "Classic 2-arm faceted saguaro cactus with vertical ribs. tools/models/pp_desert_flora.py."),
        ("pp_saguaro_2", "cactus", mat_cactus, CACTUS_TEX, build_saguaro_2, (220, 420), True, 0.0,
         "Asymmetric 1-arm saguaro with barrel and prickly-pear companion cluster. tools/models/pp_desert_flora.py."),
        ("pp_desert_arch", "rock", mat_arch, ARCH_TEX, build_desert_arch, (300, 650), False, -1.50,
         "Natural red-rock stratified sandstone desert arch with buried rock feet (-1.5 m). tools/models/pp_desert_flora.py."),
    )
    objs, manifest_entries = {}, []
    for asset_id, kind, mat, tex_name, builder, budget, orig_base, ymin, notes in specs:
        objs[asset_id] = builder(mat)
        manifest_entries.append(export_and_verify(objs[asset_id], asset_id, kind, tex_name, budget, orig_base, ymin, notes))

    stats_path = os.path.join(ROOT, "target", "pp_desert_flora_manifest.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(manifest_entries, f, indent=2)
        f.write("\n")
    render_preview(objs)


if __name__ == "__main__":
    main()
