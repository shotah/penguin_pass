# SPDX-License-Identifier: CC0-1.0
"""Final pass for `pp_harbour_crane` — cargo crane weenie on the East Mole.

Harbour kit (`docs/courses/harbour-kit.md`) owns this mesh. The draft blocked
the weenie silhouette with five masses. This final pass keeps that silhouette
and adds lattice, trim, cab, rails, sheaves, trolley, and weathering so the
mesh reads as a cargo crane from the Inner Quay start.

Structural contract (Blender Z-up, 1 unit = 1 m):
- Jib reaches Blender `+Y` (glTF `-Z`), over the harbour water.
- Counterweight sits on Blender `-Y`.
- Height 28.50 m to the jib head above Z = 0.
- Base pad about 6.4 m square. Plan radius stays inside 8.40 m.
- Buried pad and footings close at Z = -2.00 m
  (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses `mat_forged_iron.png`, `stone_harbour_quay.png`, and
  `wood_harbour_timber.png` read-only. Authors no new textures.
- Smooth shading, COLOR_0 floors, CC0.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_harbour_crane.py"
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
import os
import struct
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_harbour_crane"
FOOT_Z0 = -2.00
HEIGHT_M = 28.50
FOOTPRINT_R = 8.40
PAD_HALF = 3.20  # 6.4 m square pad
PAD_TOP = 0.78
SLEW_Z0 = 0.70
SLEW_Z1 = 1.62
MAST_Z0 = 1.48
MAST_Z1 = 23.85
MAST_R0 = 1.38
MAST_R1 = 1.08
MAST_HALF0 = 1.26
MAST_HALF1 = 0.94
JIB_HEAD_Z = HEIGHT_M
JIB_ROOT = (0.0, 0.55, 23.55)
JIB_HEAD = (0.0, 7.42, 27.72)
FINAL_TRIS = (5200, 7400)

SHARED_TEXTURES = {
    "quay": "stone_harbour_quay.png",
    "timber": "wood_harbour_timber.png",
    "iron": "mat_forged_iron.png",
}

MATERIAL_DEFS = [
    ("Harbour_Quay", "quay", 0.80, 0.0),
    ("Harbour_Timber", "timber", 0.78, 0.0),
    ("Harbour_Iron", "iron", 0.48, 0.78),
]

MAT_QUAY = 0
MAT_TIMBER = 1
MAT_IRON = 2


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(
    v: float, cool: float = 0.0, warm: float = 0.0
) -> tuple[float, float, float, float]:
    """Safe sRGB vertex colour kept >= 0.62 (linear well above 0.27)."""
    v = max(0.62, min(1.0, v))
    return (
        clamp01(v - cool * 0.040 + warm * 0.028),
        clamp01(v - cool * 0.012 + warm * 0.014),
        clamp01(v + cool * 0.034 - warm * 0.022),
        1.0,
    )


def load_shared_textures() -> None:
    for fname in SHARED_TEXTURES.values():
        path = os.path.join(TEX_DIR, fname)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"missing reused texture {path}")
        print(f"reuse read-only {path}")


def make_materials() -> list[bpy.types.Material]:
    images: dict[str, bpy.types.Image] = {}
    for key, fname in SHARED_TEXTURES.items():
        path = os.path.join(TEX_DIR, fname)
        img = bpy.data.images.load(path, check_existing=True)
        img.name = fname
        images[key] = img

    mats: list[bpy.types.Material] = []
    for mname, tkey, rough, metal in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = images[tkey]
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"
        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    vol6 = 0.0
    for f in faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        p0 = verts[0].co
        for k in range(1, len(verts) - 1):
            vol6 += p0.dot(verts[k].co.cross(verts[k + 1].co))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()
    for f in faces:
        f.normal_update()


def _world_uv(p: Vector, n: Vector, mat_idx: int, grain: str = "z") -> tuple[float, float]:
    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
    if mat_idx == MAT_QUAY:
        if az >= ax and az >= ay:
            return (p.x / 2.20, p.y / 2.20)
        horiz = p.x if ay >= ax else p.y
        return (horiz / 2.20, p.z / 1.92)
    scale_u, scale_v = (0.95, 1.55) if mat_idx == MAT_TIMBER else (1.10, 1.10)
    if grain == "x":
        if az >= ay:
            return (p.y / scale_u, p.x / scale_v)
        return (p.z / scale_u, p.x / scale_v)
    if grain == "y":
        if az >= ax:
            return (p.x / scale_u, p.y / scale_v)
        return (p.z / scale_u, p.y / scale_v)
    if az >= ax and az >= ay:
        return (p.x / scale_u, p.y / scale_v)
    if mat_idx == MAT_IRON and ax < 0.72 and ay < 0.72:
        ang = math.atan2(p.y, p.x)
        return ((ang / math.tau) * 4.0, p.z / 1.10)
    horiz = p.x if ay >= ax else p.y
    return (horiz / scale_u, p.z / scale_v)


def _shade_col(
    p: Vector,
    n: Vector,
    z_lo: float,
    z_hi: float,
    ao_min: float,
    ao_max: float,
    cool: float = 0.0,
    warm: float = 0.0,
) -> tuple[float, float, float, float]:
    span = max(0.05, z_hi - z_lo)
    t = clamp01((p.z - z_lo) / span)
    v = ao_min + (ao_max - ao_min) * (0.30 + 0.70 * t)
    if p.z < 0.15:
        v = max(0.64, v - 0.08)
        cool += 0.28
    if n.z < -0.35:
        v = max(0.66, v - 0.08)
        cool += 0.40
    elif n.z > 0.45:
        v = min(1.0, v + 0.03)
    return ao_col(v, cool=cool, warm=warm)


def _build_closed_shell(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    verts_co: list[Vector],
    face_specs: list[tuple[list[int], int]],
    ao_min: float = 0.76,
    ao_max: float = 0.99,
    z_lo: float = 0.0,
    z_hi: float = 13.4,
    cool: float = 0.0,
    warm: float = 0.0,
    grain: str = "z",
) -> list[bmesh.types.BMFace]:
    bverts = [bm.verts.new(co) for co in verts_co]
    faces: list[bmesh.types.BMFace] = []
    face_meta = []
    for idxs, mat_idx in face_specs:
        f = bm.faces.new([bverts[i] for i in idxs])
        f.material_index = mat_idx
        f.smooth = True
        faces.append(f)
        face_meta.append((mat_idx, idxs))
    _ensure_shell_outward(faces)
    for f, (mat_idx, _idxs) in zip(faces, face_meta):
        n = f.normal
        for loop in f.loops:
            p = loop.vert.co
            loop[uv_layer].uv = _world_uv(p, n, mat_idx, grain=grain)
            loop[col_layer] = _shade_col(
                p, n, z_lo, z_hi, ao_min, ao_max, cool=cool, warm=warm
            )
    return faces


def _guess_grain(dx: float, dy: float, dz: float) -> str:
    if dx >= dy and dx >= dz:
        return "x"
    if dy >= dx and dy >= dz:
        return "y"
    return "z"


def add_box(
    bm,
    uv_layer,
    col_layer,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int,
    ao_min: float = 0.78,
    ao_max: float = 0.99,
    cool: float = 0.0,
    warm: float = 0.0,
    grain: str | None = None,
    div: tuple[int, int, int] = (1, 1, 1),
) -> None:
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if z1 < z0:
        z0, z1 = z1, z0
    if (x1 - x0) < 1e-4 or (y1 - y0) < 1e-4 or (z1 - z0) < 1e-4:
        return
    nx, ny, nz = (max(1, div[0]), max(1, div[1]), max(1, div[2]))
    grain_use = grain or _guess_grain(x1 - x0, y1 - y0, z1 - z0)

    def grid(n_u: int, n_v: int, corner) -> tuple[list[Vector], list[list[int]]]:
        pts: list[Vector] = []
        ids: list[list[int]] = []
        for iv in range(n_v + 1):
            row = []
            tv = iv / n_v
            for iu in range(n_u + 1):
                tu = iu / n_u
                row.append(len(pts))
                pts.append(corner(tu, tv))
            ids.append(row)
        return pts, ids

    faces_pts: list[Vector] = []
    specs: list[tuple[list[int], int]] = []

    def emit(n_u: int, n_v: int, corner, flip: bool) -> None:
        pts, ids = grid(n_u, n_v, corner)
        base = len(faces_pts)
        faces_pts.extend(pts)
        for iv in range(n_v):
            for iu in range(n_u):
                a = base + ids[iv][iu]
                b = base + ids[iv][iu + 1]
                c = base + ids[iv + 1][iu + 1]
                d = base + ids[iv + 1][iu]
                specs.append(([a, d, c, b] if flip else [a, b, c, d], mat_idx))

    emit(nx, ny, lambda u, v: Vector((x0 + (x1 - x0) * u, y0 + (y1 - y0) * v, z0)), True)
    emit(nx, ny, lambda u, v: Vector((x0 + (x1 - x0) * u, y0 + (y1 - y0) * v, z1)), False)
    emit(nx, nz, lambda u, v: Vector((x0 + (x1 - x0) * u, y0, z0 + (z1 - z0) * v)), False)
    emit(nx, nz, lambda u, v: Vector((x0 + (x1 - x0) * u, y1, z0 + (z1 - z0) * v)), True)
    emit(ny, nz, lambda u, v: Vector((x0, y0 + (y1 - y0) * u, z0 + (z1 - z0) * v)), True)
    emit(ny, nz, lambda u, v: Vector((x1, y0 + (y1 - y0) * u, z0 + (z1 - z0) * v)), False)
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        faces_pts,
        specs,
        ao_min=ao_min,
        ao_max=ao_max,
        z_lo=z0,
        z_hi=z1,
        cool=cool,
        warm=warm,
        grain=grain_use,
    )


def add_frustum_z(
    bm,
    uv_layer,
    col_layer,
    x0_top: float,
    x1_top: float,
    y0_top: float,
    y1_top: float,
    x0_bot: float,
    x1_bot: float,
    y0_bot: float,
    y1_bot: float,
    z_bot: float,
    z_top: float,
    mat_idx: int,
    ao_min: float = 0.70,
    ao_max: float = 0.92,
    cool: float = 0.35,
    div: tuple[int, int, int] = (1, 1, 1),
) -> None:
    nx, ny, nz = (max(1, div[0]), max(1, div[1]), max(1, div[2]))

    def lerp_rect(t: float) -> tuple[float, float, float, float]:
        return (
            x0_bot + (x0_top - x0_bot) * t,
            x1_bot + (x1_top - x1_bot) * t,
            y0_bot + (y0_top - y0_bot) * t,
            y1_bot + (y1_top - y1_bot) * t,
        )

    pts: list[Vector] = []
    specs: list[tuple[list[int], int]] = []

    def add_pt(p: Vector) -> int:
        pts.append(p)
        return len(pts) - 1

    # Side walls, stacked in Z and subdivided around the plan.
    ring_ids: list[list[int]] = []
    for iz in range(nz + 1):
        t = iz / nz
        z = z_bot + (z_top - z_bot) * t
        xa, xb, ya, yb = lerp_rect(t)
        ring: list[int] = []
        for i in range(nx):
            u = i / nx
            ring.append(add_pt(Vector((xa + (xb - xa) * u, ya, z))))
        for i in range(ny):
            u = i / ny
            ring.append(add_pt(Vector((xb, ya + (yb - ya) * u, z))))
        for i in range(nx):
            u = i / nx
            ring.append(add_pt(Vector((xb - (xb - xa) * u, yb, z))))
        for i in range(ny):
            u = i / ny
            ring.append(add_pt(Vector((xa, yb - (yb - ya) * u, z))))
        ring_ids.append(ring)
    nring = len(ring_ids[0])
    for iz in range(nz):
        for i in range(nring):
            j = (i + 1) % nring
            specs.append(
                (
                    [ring_ids[iz][i], ring_ids[iz][j], ring_ids[iz + 1][j], ring_ids[iz + 1][i]],
                    mat_idx,
                )
            )

    def cap(z: float, xa: float, xb: float, ya: float, yb: float, up: bool) -> None:
        ids = []
        for iv in range(ny + 1):
            row = []
            v = iv / ny
            for iu in range(nx + 1):
                u = iu / nx
                row.append(add_pt(Vector((xa + (xb - xa) * u, ya + (yb - ya) * v, z))))
            ids.append(row)
        for iv in range(ny):
            for iu in range(nx):
                a, b = ids[iv][iu], ids[iv][iu + 1]
                c, d = ids[iv + 1][iu + 1], ids[iv + 1][iu]
                specs.append(([a, b, c, d] if up else [a, d, c, b], mat_idx))

    xa, xb, ya, yb = lerp_rect(0.0)
    cap(z_bot, xa, xb, ya, yb, False)
    xa, xb, ya, yb = lerp_rect(1.0)
    cap(z_top, xa, xb, ya, yb, True)
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        pts,
        specs,
        ao_min=ao_min,
        ao_max=ao_max,
        z_lo=z_bot,
        z_hi=z_top,
        cool=cool,
    )


def _prism_ring(z: float, radius: float, segs: int, rot: float = 0.0) -> list[Vector]:
    return [
        Vector(
            (
                radius * math.cos(rot + i * math.tau / segs),
                radius * math.sin(rot + i * math.tau / segs),
                z,
            )
        )
        for i in range(segs)
    ]


def add_tapered_prism(
    bm,
    uv_layer,
    col_layer,
    z0: float,
    z1: float,
    r0: float,
    r1: float,
    segs: int,
    mat_idx: int,
    rings_z: int = 1,
    rot: float = 0.0,
    ao_min: float = 0.74,
    ao_max: float = 0.98,
    cool: float = 0.18,
    cap_bot: bool = True,
    cap_top: bool = True,
) -> None:
    rings_z = max(1, rings_z)
    pts: list[Vector] = []
    specs: list[tuple[list[int], int]] = []
    ring_ids: list[list[int]] = []
    for iz in range(rings_z + 1):
        t = iz / rings_z
        z = z0 + (z1 - z0) * t
        r = r0 + (r1 - r0) * t
        ids = []
        for p in _prism_ring(z, r, segs, rot):
            pts.append(p)
            ids.append(len(pts) - 1)
        ring_ids.append(ids)
    for iz in range(rings_z):
        for i in range(segs):
            j = (i + 1) % segs
            specs.append(
                (
                    [ring_ids[iz][i], ring_ids[iz][j], ring_ids[iz + 1][j], ring_ids[iz + 1][i]],
                    mat_idx,
                )
            )
    if cap_top:
        specs.append((list(ring_ids[-1]), mat_idx))
    if cap_bot:
        specs.append((list(reversed(ring_ids[0])), mat_idx))
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        pts,
        specs,
        ao_min=ao_min,
        ao_max=ao_max,
        z_lo=z0,
        z_hi=z1,
        cool=cool,
    )


def add_oriented_beam(
    bm,
    uv_layer,
    col_layer,
    a: Vector,
    b: Vector,
    half_w: float,
    half_h: float,
    mat_idx: int,
    ao_min: float = 0.76,
    ao_max: float = 0.98,
    cool: float = 0.16,
    grain: str = "y",
    div_len: int = 1,
    div_w: int = 1,
    div_h: int = 1,
) -> None:
    axis = b - a
    if axis.length < 1e-6:
        return
    fwd = axis.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    right = fwd.cross(ref).normalized()
    up = right.cross(fwd).normalized()
    nlen, nw, nh = max(1, div_len), max(1, div_w), max(1, div_h)

    def point(t: float, sw: float, sh: float) -> Vector:
        p = a.lerp(b, t)
        return p + right * (sw * half_w) + up * (sh * half_h)

    pts: list[Vector] = []
    specs: list[tuple[list[int], int]] = []

    def add_pt(p: Vector) -> int:
        pts.append(p)
        return len(pts) - 1

    def grid(nu: int, nv: int, corner) -> list[list[int]]:
        ids = []
        for iv in range(nv + 1):
            row = []
            tv = iv / nv
            for iu in range(nu + 1):
                tu = iu / nu
                row.append(add_pt(corner(tu, tv)))
            ids.append(row)
        return ids

    def emit(ids: list[list[int]], flip: bool) -> None:
        for iv in range(len(ids) - 1):
            for iu in range(len(ids[0]) - 1):
                q = [ids[iv][iu], ids[iv][iu + 1], ids[iv + 1][iu + 1], ids[iv + 1][iu]]
                specs.append((list(reversed(q)) if flip else q, mat_idx))

    emit(grid(nlen, nw, lambda t, u: point(t, u * 2.0 - 1.0, -1.0)), True)
    emit(grid(nlen, nw, lambda t, u: point(t, u * 2.0 - 1.0, 1.0)), False)
    emit(grid(nlen, nh, lambda t, v: point(t, 1.0, v * 2.0 - 1.0)), False)
    emit(grid(nlen, nh, lambda t, v: point(t, -1.0, v * 2.0 - 1.0)), True)
    emit(grid(nw, nh, lambda u, v: point(0.0, u * 2.0 - 1.0, v * 2.0 - 1.0)), True)
    emit(grid(nw, nh, lambda u, v: point(1.0, u * 2.0 - 1.0, v * 2.0 - 1.0)), False)
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        pts,
        specs,
        ao_min=ao_min,
        ao_max=ao_max,
        z_lo=min(a.z, b.z) - half_h,
        z_hi=max(a.z, b.z) + half_h,
        cool=cool,
        grain=grain,
    )


def add_tube_path(
    bm,
    uv_layer,
    col_layer,
    path: list[Vector],
    radius: float,
    segs: int,
    mat_idx: int,
    ao_min: float = 0.74,
    ao_max: float = 0.96,
    cool: float = 0.22,
) -> None:
    if len(path) < 2 or radius <= 0.0:
        return
    segs = max(6, segs)
    frames: list[tuple[Vector, Vector, Vector]] = []
    for i, p in enumerate(path):
        if i == 0:
            fwd = (path[1] - path[0]).normalized()
        elif i == len(path) - 1:
            fwd = (path[-1] - path[-2]).normalized()
        else:
            fwd = (path[i + 1] - path[i - 1]).normalized()
        ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.92 else Vector((1.0, 0.0, 0.0))
        right = fwd.cross(ref).normalized()
        up = right.cross(fwd).normalized()
        frames.append((right, up, fwd))

    pts: list[Vector] = []
    specs: list[tuple[list[int], int]] = []
    ring_ids: list[list[int]] = []
    for p, (right, up, _fwd) in zip(path, frames):
        ids = []
        for i in range(segs):
            ang = i * math.tau / segs
            pts.append(p + right * (radius * math.cos(ang)) + up * (radius * math.sin(ang)))
            ids.append(len(pts) - 1)
        ring_ids.append(ids)
    for iz in range(len(path) - 1):
        for i in range(segs):
            j = (i + 1) % segs
            specs.append(
                (
                    [ring_ids[iz][i], ring_ids[iz][j], ring_ids[iz + 1][j], ring_ids[iz + 1][i]],
                    mat_idx,
                )
            )
    specs.append((list(reversed(ring_ids[0])), mat_idx))
    specs.append((list(ring_ids[-1]), mat_idx))
    zs = [p.z for p in path]
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        pts,
        specs,
        ao_min=ao_min,
        ao_max=ao_max,
        z_lo=min(zs) - radius,
        z_hi=max(zs) + radius,
        cool=cool,
    )


def mast_half_at(z: float) -> float:
    t = clamp01((z - MAST_Z0) / max(0.05, MAST_Z1 - MAST_Z0))
    return MAST_HALF0 + (MAST_HALF1 - MAST_HALF0) * t


def jib_point(t: float) -> Vector:
    a = Vector(JIB_ROOT)
    b = Vector(JIB_HEAD)
    return a.lerp(b, clamp01(t))


def jib_section(t: float) -> tuple[float, float]:
    t = clamp01(t)
    half_w = 0.92 + (0.58 - 0.92) * t
    half_h = 0.70 + (0.46 - 0.70) * t
    return half_w, half_h


def add_sheave_x(
    bm,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    cz: float,
    radius: float,
    half_thick: float,
    segs: int = 10,
    mat_idx: int = MAT_IRON,
) -> None:
    """Chunky forged-iron sheave with axle along X. Readable at 800p."""
    segs = max(8, segs)
    pts: list[Vector] = []
    for x in (cx - half_thick, cx + half_thick):
        for i in range(segs):
            th = (i + 0.5) * math.tau / segs
            pts.append(Vector((x, cy + radius * math.cos(th), cz + radius * math.sin(th))))
    specs: list[tuple[list[int], int]] = [
        (list(range(segs - 1, -1, -1)), mat_idx),
        (list(range(segs, 2 * segs)), mat_idx),
    ]
    for i in range(segs):
        j = (i + 1) % segs
        specs.append(([i, j, segs + j, segs + i], mat_idx))
    _build_closed_shell(
        bm,
        uv_layer,
        col_layer,
        pts,
        specs,
        ao_min=0.78,
        ao_max=0.99,
        z_lo=cz - radius,
        z_hi=cz + radius,
        cool=0.18,
    )
    add_box(
        bm,
        uv_layer,
        col_layer,
        cx - (half_thick + 0.06),
        cx + (half_thick + 0.06),
        cy - 0.09,
        cy + 0.09,
        cz - 0.09,
        cz + 0.09,
        mat_idx,
        ao_min=0.74,
        ao_max=0.96,
        cool=0.22,
    )


def add_ladder_face(
    bm,
    uv_layer,
    col_layer,
    face: str,
    z0: float,
    z1: float,
    n_rungs: int,
) -> None:
    """Access ladder on one mast face. `face` is '+x', '-x', '+y', or '-y'."""
    n_rungs = max(4, n_rungs)
    half_w = 0.28
    out = 0.22
    sign = 1.0 if face[0] == "+" else -1.0
    axis = face[1]

    def point(across: float, z: float) -> Vector:
        h = mast_half_at(z) + out
        if axis == "x":
            return Vector((sign * h, across, z))
        return Vector((across, sign * h, z))

    for across in (-half_w, half_w):
        add_oriented_beam(
            bm,
            uv_layer,
            col_layer,
            point(across, z0),
            point(across, z1),
            0.055,
            0.055,
            MAT_IRON,
            cool=0.20,
            grain="z",
        )
    for i in range(n_rungs):
        t = i / (n_rungs - 1)
        z = z0 + 0.28 + t * (z1 - z0 - 0.42)
        a = point(-half_w - 0.02, z)
        b = point(half_w + 0.02, z)
        add_oriented_beam(
            bm,
            uv_layer,
            col_layer,
            a,
            b,
            0.045,
            0.045,
            MAT_IRON,
            cool=0.18,
            grain="x" if axis == "x" else "y",
        )


def add_platform_ring(
    bm,
    uv_layer,
    col_layer,
    z: float,
    half: float,
    deck: float = 0.10,
) -> None:
    """Mast platform deck with a simple iron rail."""
    add_box(
        bm,
        uv_layer,
        col_layer,
        -half,
        half,
        -half,
        half,
        z - deck,
        z + 0.04,
        MAT_IRON,
        cool=0.20,
        div=(3, 3, 1),
    )
    rail_z0 = z + 0.04
    rail_z1 = z + 0.92
    post = 0.055
    for sx, sy in ((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0)):
        add_box(
            bm,
            uv_layer,
            col_layer,
            sx * half - post,
            sx * half + post,
            sy * half - post,
            sy * half + post,
            rail_z0,
            rail_z1,
            MAT_IRON,
            cool=0.18,
        )
    for z_rail in (rail_z0 + 0.42, rail_z1 - 0.05):
        add_box(
            bm, uv_layer, col_layer,
            -half, half, -half - 0.04, -half + 0.04, z_rail - 0.035, z_rail + 0.035,
            MAT_IRON, cool=0.16,
        )
        add_box(
            bm, uv_layer, col_layer,
            -half, half, half - 0.04, half + 0.04, z_rail - 0.035, z_rail + 0.035,
            MAT_IRON, cool=0.16,
        )
        add_box(
            bm, uv_layer, col_layer,
            -half - 0.04, -half + 0.04, -half, half, z_rail - 0.035, z_rail + 0.035,
            MAT_IRON, cool=0.16,
        )
        add_box(
            bm, uv_layer, col_layer,
            half - 0.04, half + 0.04, -half, half, z_rail - 0.035, z_rail + 0.035,
            MAT_IRON, cool=0.16,
        )


def build_crane(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    # Buried battered quay-stone pad, closed at FOOT_Z0.
    add_frustum_z(
        bm, uv, col,
        -PAD_HALF, PAD_HALF, -PAD_HALF, PAD_HALF,
        -PAD_HALF - 0.18, PAD_HALF + 0.18, -PAD_HALF - 0.18, PAD_HALF + 0.18,
        FOOT_Z0, 0.0, MAT_QUAY,
        div=(5, 5, 4),
    )
    # Four buried corner footings so a 35° mole slope still finds stone.
    for sx, sy in ((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0)):
        cx, cy = sx * 2.42, sy * 2.42
        add_frustum_z(
            bm, uv, col,
            cx - 0.62, cx + 0.62, cy - 0.62, cy + 0.62,
            cx - 0.78, cx + 0.78, cy - 0.78, cy + 0.78,
            FOOT_Z0, 0.04, MAT_QUAY,
            ao_min=0.68, ao_max=0.88, cool=0.40,
            div=(2, 2, 4),
        )

    # Chamfered quay-stone pad: body plus a cut top lip.
    add_box(
        bm, uv, col,
        -PAD_HALF, PAD_HALF, -PAD_HALF, PAD_HALF, 0.0, PAD_TOP - 0.16,
        MAT_QUAY, cool=0.22, div=(6, 6, 2),
    )
    add_frustum_z(
        bm, uv, col,
        -PAD_HALF + 0.18, PAD_HALF - 0.18, -PAD_HALF + 0.18, PAD_HALF - 0.18,
        -PAD_HALF, PAD_HALF, -PAD_HALF, PAD_HALF,
        PAD_TOP - 0.16, PAD_TOP, MAT_QUAY,
        ao_min=0.74, ao_max=0.96, cool=0.18,
        div=(5, 5, 1),
    )
    add_box(
        bm, uv, col,
        -2.18, 2.18, -2.18, 2.18, PAD_TOP - 0.04, PAD_TOP + 0.10,
        MAT_IRON, cool=0.16, div=(4, 4, 1),
    )

    # Rail stubs on the pad: short travel rails so the base reads as crane gear.
    for sy in (-2.48, 2.48):
        add_box(
            bm, uv, col,
            -2.72, 2.72, sy - 0.14, sy + 0.14, PAD_TOP - 0.02, PAD_TOP + 0.20,
            MAT_IRON, cool=0.20, grain="x",
        )
        add_box(
            bm, uv, col,
            -2.78, 2.78, sy - 0.22, sy + 0.22, PAD_TOP + 0.18, PAD_TOP + 0.30,
            MAT_IRON, cool=0.18, grain="x",
        )
    for sx, sy in ((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0)):
        add_box(
            bm, uv, col,
            sx * 2.72 - 0.20, sx * 2.72 + 0.20,
            sy * 2.48 - 0.20, sy * 2.48 + 0.20,
            PAD_TOP + 0.10, PAD_TOP + 0.46,
            MAT_IRON, cool=0.22,
        )

    # Slew pedestal and mast shoe.
    add_tapered_prism(
        bm, uv, col, SLEW_Z0, SLEW_Z1, 1.58, 1.46, 16, MAT_IRON,
        rings_z=2, rot=math.pi / 16.0, cool=0.20,
    )
    add_tapered_prism(
        bm, uv, col, SLEW_Z1 - 0.04, MAST_Z0 + 0.22, 1.52, 1.44, 8, MAT_IRON,
        rings_z=2, rot=math.pi / 8.0, cool=0.18,
    )

    # Operator cab on the slew deck, timber floor, iron walls and roof.
    cab_x0, cab_x1 = 1.46, 3.18
    cab_y0, cab_y1 = -0.92, 1.42
    cab_z0, cab_z1 = SLEW_Z1 + 0.02, SLEW_Z1 + 2.78
    add_box(
        bm, uv, col,
        cab_x0, cab_x1, cab_y0, cab_y1, SLEW_Z1 - 0.02, SLEW_Z1 + 0.12,
        MAT_TIMBER, warm=0.16, grain="x", div=(4, 3, 1),
    )
    add_box(
        bm, uv, col,
        cab_x0, cab_x1, cab_y0, cab_y1, cab_z0, cab_z1,
        MAT_IRON, cool=0.18, div=(3, 3, 3),
    )
    add_box(
        bm, uv, col,
        cab_x0 - 0.12, cab_x1 + 0.14, cab_y0 - 0.12, cab_y1 + 0.12,
        cab_z1 - 0.04, cab_z1 + 0.18,
        MAT_IRON, cool=0.14, div=(3, 3, 1),
    )
    # Recessed cab windows as darker iron insets, no new glass map.
    add_box(
        bm, uv, col,
        cab_x1 - 0.05, cab_x1 + 0.04, cab_y0 + 0.24, cab_y1 - 0.24,
        cab_z0 + 0.82, cab_z1 - 0.42,
        MAT_IRON, ao_min=0.66, ao_max=0.78, cool=0.42,
    )
    add_box(
        bm, uv, col,
        cab_x0 + 0.30, cab_x1 - 0.30, cab_y1 - 0.04, cab_y1 + 0.05,
        cab_z0 + 0.88, cab_z1 - 0.46,
        MAT_IRON, ao_min=0.66, ao_max=0.78, cool=0.40,
    )
    add_box(
        bm, uv, col,
        cab_x0 + 0.30, cab_x1 - 0.30, cab_y0 - 0.05, cab_y0 + 0.04,
        cab_z0 + 0.88, cab_z1 - 0.46,
        MAT_IRON, ao_min=0.66, ao_max=0.78, cool=0.40,
    )
    add_box(
        bm, uv, col,
        cab_x0 - 0.04, cab_x0 + 0.05, cab_y0 + 0.22, cab_y0 + 0.92,
        cab_z0 + 0.08, cab_z0 + 1.92,
        MAT_TIMBER, warm=0.12, grain="z",
    )

    # Four-leg lattice mast, readable width at 300 m.
    corners = ((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))
    for sx, sy in corners:
        add_oriented_beam(
            bm, uv, col,
            Vector((sx * MAST_HALF0, sy * MAST_HALF0, MAST_Z0)),
            Vector((sx * MAST_HALF1, sy * MAST_HALF1, MAST_Z1)),
            0.17, 0.17, MAT_IRON, grain="z", div_len=6, cool=0.16,
        )
    n_bays = 6
    bay_zs = [
        MAST_Z0 + 0.42 + i * ((MAST_Z1 - 0.38) - (MAST_Z0 + 0.42)) / n_bays
        for i in range(n_bays + 1)
    ]
    faces = (
        ((-1.0, -1.0), (1.0, -1.0)),
        ((1.0, -1.0), (1.0, 1.0)),
        ((1.0, 1.0), (-1.0, 1.0)),
        ((-1.0, 1.0), (-1.0, -1.0)),
    )
    for zb in bay_zs[1:]:
        h = mast_half_at(zb)
        add_oriented_beam(
            bm, uv, col,
            Vector((-h, -h, zb)), Vector((h, -h, zb)),
            0.09, 0.09, MAT_IRON, grain="x", cool=0.18,
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((-h, h, zb)), Vector((h, h, zb)),
            0.09, 0.09, MAT_IRON, grain="x", cool=0.18,
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((-h, -h, zb)), Vector((-h, h, zb)),
            0.09, 0.09, MAT_IRON, grain="y", cool=0.18,
        )
        add_oriented_beam(
            bm, uv, col,
            Vector((h, -h, zb)), Vector((h, h, zb)),
            0.09, 0.09, MAT_IRON, grain="y", cool=0.18,
        )
    for bi in range(n_bays):
        za, zb = bay_zs[bi], bay_zs[bi + 1]
        ha, hb = mast_half_at(za), mast_half_at(zb)
        for (sx0, sy0), (sx1, sy1) in faces:
            add_oriented_beam(
                bm, uv, col,
                Vector((sx0 * ha, sy0 * ha, za)),
                Vector((sx1 * hb, sy1 * hb, zb)),
                0.075, 0.075, MAT_IRON, cool=0.20,
            )
            add_oriented_beam(
                bm, uv, col,
                Vector((sx1 * ha, sy1 * ha, za)),
                Vector((sx0 * hb, sy0 * hb, zb)),
                0.075, 0.075, MAT_IRON, cool=0.20,
            )
            if bi in (0, 2, 5):
                mid = Vector((
                    0.5 * (sx0 * ha + sx1 * hb),
                    0.5 * (sy0 * ha + sy1 * hb),
                    0.5 * (za + zb),
                ))
                add_box(
                    bm, uv, col,
                    mid.x - 0.14, mid.x + 0.14,
                    mid.y - 0.14, mid.y + 0.14,
                    mid.z - 0.14, mid.z + 0.14,
                    MAT_IRON, cool=0.22,
                )

    # Mast head collar and short king-post seat.
    add_tapered_prism(
        bm, uv, col, MAST_Z1 - 0.10, MAST_Z1 + 0.42, 1.18, 1.08, 8, MAT_IRON,
        rings_z=2, rot=math.pi / 8.0, cool=0.14,
    )

    # Platforms and access ladder.
    add_platform_ring(bm, uv, col, 8.55, mast_half_at(8.55) + 0.42)
    add_platform_ring(bm, uv, col, 16.35, mast_half_at(16.35) + 0.38)
    add_ladder_face(bm, uv, col, "-x", PAD_TOP + 0.18, 8.62, 12)
    add_ladder_face(bm, uv, col, "-x", 8.70, 16.42, 11)

    # Lattice jib over the harbour (+Y), rising to the 28.50 m head.
    n_jib = 5
    for sx, sz_sign, hh_scale in (
        (-1.0, 1.0, 1.0),
        (1.0, 1.0, 1.0),
        (-1.0, -1.0, 1.0),
        (1.0, -1.0, 1.0),
    ):
        pts = []
        for i in range(n_jib + 1):
            t = i / n_jib
            p = jib_point(t)
            hw, hh = jib_section(t)
            pts.append(Vector((sx * hw, p.y, p.z + sz_sign * hh * hh_scale)))
        for i in range(n_jib):
            add_oriented_beam(
                bm, uv, col, pts[i], pts[i + 1],
                0.13, 0.13, MAT_IRON, grain="y", cool=0.18,
            )
    for i in range(n_jib + 1):
        t = i / n_jib
        p = jib_point(t)
        hw, hh = jib_section(t)
        corners_j = (
            Vector((-hw, p.y, p.z + hh)),
            Vector((hw, p.y, p.z + hh)),
            Vector((hw, p.y, p.z - hh)),
            Vector((-hw, p.y, p.z - hh)),
        )
        for a, b in (
            (corners_j[0], corners_j[1]),
            (corners_j[1], corners_j[2]),
            (corners_j[2], corners_j[3]),
            (corners_j[3], corners_j[0]),
        ):
            add_oriented_beam(
                bm, uv, col, a, b, 0.10, 0.10, MAT_IRON, cool=0.18,
            )
        if i < n_jib:
            t2 = (i + 1) / n_jib
            p2 = jib_point(t2)
            hw2, hh2 = jib_section(t2)
            add_oriented_beam(
                bm, uv, col,
                Vector((-hw, p.y, p.z - hh)),
                Vector((-hw2, p2.y, p2.z + hh2)),
                0.09, 0.09, MAT_IRON, cool=0.20,
            )
            add_oriented_beam(
                bm, uv, col,
                Vector((hw, p.y, p.z - hh)),
                Vector((hw2, p2.y, p2.z + hh2)),
                0.09, 0.09, MAT_IRON, cool=0.20,
            )
            add_oriented_beam(
                bm, uv, col,
                Vector((-hw, p.y, p.z + hh)),
                Vector((hw2, p2.y, p2.z - hh2)),
                0.085, 0.085, MAT_IRON, cool=0.20,
            )

    # Jib head housing stays the 28.50 m peak.
    add_box(
        bm, uv, col,
        -1.08, 1.08, 7.12, 8.02, 27.05, JIB_HEAD_Z,
        MAT_IRON, cool=0.18, div=(3, 2, 2),
    )
    add_sheave_x(bm, uv, col, -0.32, 7.58, 27.28, 0.40, 0.12, segs=10)
    add_sheave_x(bm, uv, col, 0.32, 7.58, 27.28, 0.40, 0.12, segs=10)

    # King post and jib stays: chunky members, no hair-thin wire.
    add_oriented_beam(
        bm, uv, col,
        Vector((0.0, 0.10, 24.20)),
        Vector((0.0, 2.35, 26.55)),
        0.20, 0.20, MAT_IRON, grain="y", div_len=3, cool=0.16,
    )
    add_oriented_beam(
        bm, uv, col,
        Vector((0.0, 0.18, 24.55)),
        Vector((0.0, 6.55, 27.55)),
        0.11, 0.11, MAT_IRON, grain="y", cool=0.18,
    )

    # Trolley on the boom with its own sheave.
    trolley = jib_point(0.72)
    tw, th = jib_section(0.72)
    add_box(
        bm, uv, col,
        -0.64, 0.64, trolley.y - 0.52, trolley.y + 0.52,
        trolley.z - th - 0.52, trolley.z - th + 0.10,
        MAT_IRON, cool=0.20, div=(2, 2, 2),
    )
    add_sheave_x(
        bm, uv, col, 0.0, trolley.y, trolley.z - th - 0.24, 0.28, 0.11, segs=10,
    )

    # Rear counterweight arm, iron box, ribs, and walkway.
    add_oriented_beam(
        bm, uv, col,
        Vector((0.0, -0.70, 22.55)),
        Vector((0.0, -5.55, 21.85)),
        0.58, 0.44, MAT_IRON, grain="y", div_len=5, cool=0.22,
    )
    add_box(
        bm, uv, col,
        -1.78, 1.78, -8.02, -5.28, 19.15, 23.05,
        MAT_IRON, cool=0.24, div=(4, 4, 3),
    )
    add_box(
        bm, uv, col,
        -1.92, 1.92, -8.08, -5.18, 18.98, 19.22,
        MAT_IRON, cool=0.28, div=(4, 4, 1),
    )
    for i, yy in enumerate((-7.78, -7.22, -6.66, -6.10, -5.54)):
        add_box(
            bm, uv, col,
            -2.06, 2.06, yy - 0.12, yy + 0.12, 19.26, 22.96,
            MAT_IRON, cool=0.28 + 0.01 * i,
        )
    for zz in (19.72, 20.68, 21.64, 22.58):
        add_box(
            bm, uv, col,
            -1.90, 1.90, -8.10, -5.20, zz - 0.07, zz + 0.07,
            MAT_IRON, cool=0.26,
        )
    add_box(
        bm, uv, col,
        -1.74, 1.74, -7.96, -5.34, 23.05, 23.22,
        MAT_TIMBER, warm=0.12, grain="y", div=(4, 3, 1),
    )
    for sx in (-1.66, 1.66):
        add_box(
            bm, uv, col,
            sx - 0.06, sx + 0.06, -7.96, -5.34, 23.22, 24.08,
            MAT_IRON, cool=0.18, grain="y",
        )
        add_box(
            bm, uv, col,
            sx - 0.05, sx + 0.05, -8.00, -5.30, 23.98, 24.12,
            MAT_IRON, cool=0.16, grain="y",
        )
    for yy in (-7.92, -6.65, -5.38):
        add_box(
            bm, uv, col,
            -1.72, -1.56, yy - 0.06, yy + 0.06, 23.22, 24.08,
            MAT_IRON, cool=0.18,
        )
        add_box(
            bm, uv, col,
            1.56, 1.72, yy - 0.06, yy + 0.06, 23.22, 24.08,
            MAT_IRON, cool=0.18,
        )

    # Finished hook / block / cable: trolley drop, chunky falls, sheaved block.
    cable_top_z = trolley.z - th - 0.54
    block_top = 12.55
    hook_y = trolley.y
    for sx in (-0.18, 0.18):
        add_tube_path(
            bm, uv, col,
            [
                Vector((sx, hook_y, cable_top_z)),
                Vector((sx, hook_y, 20.40)),
                Vector((sx, hook_y, 16.20)),
                Vector((sx, hook_y, block_top)),
            ],
            0.15, 8, MAT_IRON, cool=0.26,
        )
    add_box(
        bm, uv, col,
        -0.68, 0.68, hook_y - 0.56, hook_y + 0.56, 11.28, block_top,
        MAT_IRON, cool=0.22, div=(3, 3, 2),
    )
    add_sheave_x(bm, uv, col, 0.0, hook_y, 11.96, 0.34, 0.14, segs=10)
    # Short cable coil on the block cheek so the gear reads without thin wire.
    coil = []
    for i in range(10):
        ang = i * 0.72
        coil.append(
            Vector((
                0.62 + 0.10 * math.cos(ang),
                hook_y + 0.22 * math.sin(ang),
                11.72 + 0.08 * math.sin(ang * 0.5),
            ))
        )
    add_tube_path(bm, uv, col, coil, 0.09, 8, MAT_IRON, cool=0.24)
    hook_pts = []
    for i in range(14):
        t = i / 13.0
        ang = math.radians(220.0) * t
        hook_pts.append(
            Vector(
                (
                    0.0,
                    hook_y + 0.64 * math.sin(ang),
                    11.38 - 0.22 - 1.32 * (1.0 - math.cos(ang)),
                )
            )
        )
    add_tube_path(bm, uv, col, hook_pts, 0.17, 10, MAT_IRON, cool=0.24)
    add_box(
        bm, uv, col,
        -0.12, 0.12, hook_y - 0.12, hook_y + 0.12, 11.18, 11.52,
        MAT_IRON, cool=0.22,
    )

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for mat in mats:
        mesh.materials.append(mat)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for poly in mesh.polygons:
        poly.use_smooth = True
    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    print(f"triangles={tris}")
    return obj


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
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
        raise RuntimeError(f"glTF export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    allowed = list(SHARED_TEXTURES.values())
    old_images = doc.get("images", [])
    dedup: list[dict] = []
    uri_to_idx: dict[str, int] = {}
    old_to_new: dict[int, int] = {}
    for old_i, img in enumerate(old_images):
        old_uri = img.get("uri", "")
        if old_uri and not old_uri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old_uri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old_uri).lower()
        chosen = None
        for fname in allowed:
            if os.path.splitext(fname)[0].lower() in raw:
                chosen = fname
                break
        if chosen is None:
            raise RuntimeError(f"Unexpected exported image: {img}")
        target = f"../textures/{chosen}"
        if target not in uri_to_idx:
            uri_to_idx[target] = len(dedup)
            dedup.append({"name": chosen, "uri": target})
        old_to_new[old_i] = uri_to_idx[target]
    doc["images"] = dedup
    for tex in doc.get("textures", []):
        if "source" in tex:
            tex["source"] = old_to_new[tex["source"]]

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")
    by_name = {name: (rough, metal) for name, _t, rough, metal in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        rough, metal = by_name.get(mat.get("name", ""), (0.84, 0.0))
        pbr["metallicFactor"] = metal
        pbr["roughnessFactor"] = rough
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {
            "specularFactor": 0.0 if metal < 0.1 else 0.45
        }
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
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
        return [struct.unpack_from("<H", blob, start + i * 2)[0] for i in range(acc["count"])]
    if atype == "SCALAR" and ctype == 5125:
        return [struct.unpack_from("<I", blob, start + i * 4)[0] for i in range(acc["count"])]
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
    uris = [img.get("uri", "") for img in doc.get("images", [])]
    for u in uris:
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"
    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    max_r = 0.0
    tris = 0
    min_c0 = math.inf
    max_c0 = -math.inf
    all_tris = []
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "TEXCOORD_0" in attrs
        assert "COLOR_0" in attrs
        assert "COLOR_1" not in attrs
        pos = _read_accessor(doc, blob, attrs["POSITION"])
        nrm = _read_accessor(doc, blob, attrs["NORMAL"])
        idx = _read_accessor(doc, blob, prim["indices"])
        tris += len(idx) // 3
        for i in range(0, len(idx), 3):
            p0, p1, p2 = pos[idx[i]], pos[idx[i + 1]], pos[idx[i + 2]]
            n0, n1, n2 = nrm[idx[i]], nrm[idx[i + 1]], nrm[idx[i + 2]]
            e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
            fn = (
                e1[1] * e2[2] - e1[2] * e2[1],
                e1[2] * e2[0] - e1[0] * e2[2],
                e1[0] * e2[1] - e1[1] * e2[0],
            )
            navg = (n0[0] + n1[0] + n2[0], n0[1] + n1[1] + n2[1], n0[2] + n1[2] + n2[2])
            all_tris.append((p0, p1, p2, fn, navg))
        for p in pos:
            for k in range(3):
                mn[k] = min(mn[k], p[k])
                mx[k] = max(mx[k], p[k])
            max_r = max(max_r, math.hypot(p[0], p[2]))
        for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
            min_c0 = min(min_c0, c[0], c[1], c[2])
            max_c0 = max(max_c0, c[0], c[1], c[2])
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f}"
    assert mn[1] <= -1.99, f"buried depth miss: glTF Y min {mn[1]:.3f}"
    assert 28.35 <= mx[1] <= 28.65, f"jib-head height miss: {mx[1]:.3f}"
    assert max_r <= FOOTPRINT_R + 0.02, f"footprint radius {max_r:.3f} exceeds {FOOTPRINT_R}"
    lo, hi = FINAL_TRIS
    assert lo <= tris <= hi, f"final tris {tris} outside {lo}-{hi}"

    def _vkey(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2, _fn, _n) in enumerate(all_tris):
        k0, k1, k2 = _vkey(p0), _vkey(p1), _vkey(p2)
        tri_keys.append((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            edge_to_tris[(a, b) if a < b else (b, a)].append(ti)
    visited = [False] * len(all_tris)
    inverted_shells = 0
    for ti in range(len(all_tris)):
        if visited[ti]:
            continue
        stack = [ti]
        visited[ti] = True
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            k0, k1, k2 = tri_keys[cur]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                for nb in edge_to_tris[(a, b) if a < b else (b, a)]:
                    if not visited[nb]:
                        visited[nb] = True
                        stack.append(nb)
        undir: dict = defaultdict(int)
        vol6 = 0.0
        for cti in comp:
            p0, p1, p2, _fn, _n = all_tris[cti]
            k0, k1, k2 = tri_keys[cti]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                undir[(a, b) if a < b else (b, a)] += 1
            cx = p1[1] * p2[2] - p1[2] * p2[1]
            cy = p1[2] * p2[0] - p1[0] * p2[2]
            cz = p1[0] * p2[1] - p1[1] * p2[0]
            vol6 += p0[0] * cx + p0[1] * cy + p0[2] * cz
        if all(c == 2 for c in undir.values()) and vol6 < -1e-9:
            inverted_shells += 1
    assert inverted_shells == 0, f"closed inverted shells: {inverted_shells}"
    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "footprint_radius": max_r,
        "tris": tris,
        "min_color0_lin": min_c0,
        "max_color0_lin": max_c0,
        "textures": sorted(uris),
        "inverted_shells": inverted_shells,
    }


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_camera(cam, loc, target, lens) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(target) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens = lens
    cam.data.clip_start = 0.1
    cam.data.clip_end = 420.0


def _stitch_2x2(paths: list[str], out_path: str) -> None:
    imgs = [bpy.data.images.load(p) for p in paths]
    w, h = imgs[0].size[0], imgs[0].size[1]
    cw, ch = w * 2, h * 2
    canvas = [0.0] * (cw * ch * 4)
    placements = [(0, h), (w, h), (0, 0), (w, 0)]
    for im, (ox, oy) in zip(imgs, placements):
        px = list(im.pixels)
        for row in range(h):
            src = row * w * 4
            dst = ((oy + row) * cw + ox) * 4
            canvas[dst : dst + w * 4] = px[src : src + w * 4]
        bpy.data.images.remove(im)
    for x in range(cw):
        for dy in range(-2, 2):
            i = ((h + dy) * cw + x) * 4
            canvas[i : i + 3] = [0.08, 0.08, 0.08]
    for y in range(ch):
        for dx in range(-2, 2):
            i = (y * cw + (w + dx)) * 4
            canvas[i : i + 3] = [0.08, 0.08, 0.08]
    out_img = bpy.data.images.new("_crane_sheet", cw, ch, alpha=False)
    out_img.pixels.foreach_set(canvas)
    out_img.file_format = "PNG"
    out_img.filepath_raw = out_path
    out_img.save()
    bpy.data.images.remove(out_img)
    print(f"stitched {out_path} ({cw}x{ch})")


def _setup_preview_world(scene) -> None:
    world = scene.world or bpy.data.worlds.new("HarbourDraftWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs[0].default_value = (0.55, 0.64, 0.72, 1.0)
    bg.inputs[1].default_value = 0.92
    links.new(bg.outputs["Background"], out.inputs["Surface"])
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"


def render_previews(obj: bpy.types.Object) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    _setup_preview_world(scene)

    engines = ("BLENDER_EEVEE", "CYCLES")
    chosen = None
    for eng in engines:
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 16
            chosen = eng
            break
        except Exception:
            continue
    if chosen is None:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 16

    sun_d = bpy.data.lights.new("HarbourSun", type="SUN")
    sun_d.energy = 3.0
    sun_d.color = (1.0, 0.96, 0.88)
    sun_o = bpy.data.objects.new("HarbourSun", sun_d)
    bpy.context.collection.objects.link(sun_o)
    fill_d = bpy.data.lights.new("HarbourFill", type="SUN")
    fill_d.energy = 1.05
    fill_d.color = (0.70, 0.80, 0.90)
    fill_o = bpy.data.objects.new("HarbourFill", fill_d)
    bpy.context.collection.objects.link(fill_o)

    ground_mat = _make_flat_mat("_HarbourGround", hex_lin_rgba(0x6A6E62))
    bpy.ops.mesh.primitive_plane_add(size=140.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(ground_mat)

    bpy.ops.mesh.primitive_plane_add(size=140.0, location=(0.0, 0.0, 0.0))
    slope35 = bpy.context.active_object
    slope35.rotation_euler = (math.radians(-35.0), 0.0, 0.0)
    slope35.data.materials.append(ground_mat)
    slope35.hide_render = True

    cam_d = bpy.data.cameras.new("DraftCam")
    cam_o = bpy.data.objects.new("DraftCam", cam_d)
    bpy.context.collection.objects.link(cam_o)
    scene.camera = cam_o

    views = [
        ((+34.0, +44.0, 20.4), (0.0, 1.6, 14.6), 30.0, False),
        ((-34.0, +44.0, 20.4), (0.0, 1.6, 14.6), 30.0, False),
        ((-32.0, -38.0, 19.0), (0.0, -0.8, 14.0), 30.0, False),
        ((-16.4, +20.2, 5.8), (0.2, 1.4, 0.2), 30.0, True),
    ]
    tmps = [os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{i}.png") for i in range(4)]
    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render = is_slope
        slope35.hide_render = not is_slope
        if idx == 2:
            sun_o.rotation_euler = Vector((+0.48, +0.62, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.56, +0.54, -0.62)).normalized().to_track_quat("-Z", "Y").to_euler()
        else:
            sun_o.rotation_euler = Vector((+0.46, -0.60, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
            fill_o.rotation_euler = Vector((-0.62, -0.46, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_camera(cam_o, loc, tgt, lens)
        scene.render.filepath = tmps[idx]
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        print(f"rendered {tmps[idx]} with {scene.render.engine}")

    sheet = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final.png")
    _stitch_2x2(tmps, sheet)

    # Closer three-quarter of cab, trolley, hook, and lattice.
    scene.render.resolution_x = 960
    scene.render.resolution_y = 640
    cam_o.data.type = "PERSP"
    ground.hide_render = False
    slope35.hide_render = True
    sun_o.rotation_euler = Vector((+0.46, -0.60, -0.65)).normalized().to_track_quat("-Z", "Y").to_euler()
    fill_o.rotation_euler = Vector((-0.62, -0.46, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()
    _aim_camera(cam_o, (34.0, 36.0, 14.0), (0.0, 0.6, 14.4), 30.0)
    hero_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_hero.png")
    scene.render.filepath = hero_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"rendered {hero_path} with {scene.render.engine}")

    scene.render.resolution_x = 960
    scene.render.resolution_y = 540
    _aim_camera(cam_o, (82.0, 28.0, 8.0), (0.0, 0.2, 14.0), 46.0)
    vista_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_vista.png")
    scene.render.filepath = vista_path
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    print(f"rendered {vista_path} with {scene.render.engine}")

    obj.hide_render = True
    copies = []
    pitch = 22.0
    for index, degrees in enumerate((142.0, 222.0, 312.0, 42.0)):
        dup = obj.copy()
        dup.data = obj.data
        dup.name = f"{ASSET_ID}_turn_{index}"
        bpy.context.collection.objects.link(dup)
        dup.location.x = (index - 1.5) * pitch
        dup.rotation_euler.z = math.radians(degrees)
        dup.hide_render = False
        copies.append(dup)
    ground.hide_render = False
    slope35.hide_render = True
    bpy.context.view_layer.update()
    mn = Vector((math.inf, math.inf, math.inf))
    mx = Vector((-math.inf, -math.inf, -math.inf))
    for dup in copies:
        for vert in dup.data.vertices:
            world = dup.matrix_world @ vert.co
            mn.x, mn.y, mn.z = min(mn.x, world.x), min(mn.y, world.y), min(mn.z, world.z)
            mx.x, mx.y, mx.z = max(mx.x, world.x), max(mx.y, world.y), max(mx.z, world.z)
    centre = (mn + mx) * 0.5
    span = mx - mn
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 720
    cam_o.data.type = "ORTHO"
    cam_o.data.sensor_fit = "HORIZONTAL"
    width = span.x * 1.08
    height = span.z * 1.38
    visible_h = width * scene.render.resolution_y / scene.render.resolution_x
    if visible_h < height:
        width = height * scene.render.resolution_x / scene.render.resolution_y
    cam_o.data.ortho_scale = width
    cam_o.location = centre + Vector((0.0, -(span.y * 0.5 + 28.0), span.z * 0.22))
    forward = (centre - cam_o.location).normalized()
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam_o.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()
    turn_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_turntable.png")
    scene.render.filepath = turn_path
    bpy.ops.render.render(write_still=True)
    print(f"rendered {turn_path} with {scene.render.engine}")

    for p in tmps:
        if os.path.isfile(p):
            os.remove(p)
    for dup in copies:
        bpy.data.objects.remove(dup, do_unlink=True)
    obj.hide_render = False
    for o in (ground, slope35, cam_o, sun_o, fill_o):
        bpy.data.objects.remove(o, do_unlink=True)
    return [sheet, hero_path, vista_path, turn_path]


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    load_shared_textures()
    mats = make_materials()
    obj = build_crane(mats)
    gltf_path = export_gltf(obj)
    stats = verify_gltf(gltf_path)
    previews = render_previews(obj)
    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} FINAL summary ===")
    print(f"glTF:            {gltf_path}")
    print(f"Previews:        {', '.join(previews)}")
    print(f"Textures:        {', '.join(stats['textures'])}")
    print(f"AABB min (glTF): X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f}")
    print(f"AABB max (glTF): X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(f"Size:            {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f}  height_above={mx[1]:.3f}")
    print(f"Buried depth:    {mn[1]:.3f} m")
    print(f"Footprint rad:   {stats['footprint_radius']:.3f} m")
    print(f"Triangles:       {stats['tris']} (final target {FINAL_TRIS[0]}-{FINAL_TRIS[1]})")
    print(f"COLOR_0 lin:     [{stats['min_color0_lin']:.4f}, {stats['max_color0_lin']:.4f}]")
    print("PP_HARBOUR_CRANE_FINAL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
