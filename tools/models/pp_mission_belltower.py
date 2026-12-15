# SPDX-License-Identifier: CC0-1.0
"""Desert Mission Church & Hero Belltower (`pp_mission_belltower`) for Redrock Caldera.

Stylized Graphic Travel-Poster aesthetic (`docs/art-direction.md`,
`docs/blender-assets.md`, `docs/course-lessons.md`).

Structural contract (Blender Z-up, 1 unit = 1 m):
- Front facade faces Blender `-Y` (glTF `+Z`).
- Footprint: ~11.0 m wide (X) x ~9.8 m deep (Y), ~16.5 m tall hero belltower spire.
- Buried battered sandstone plinth: Z = +0.65 m down to Z = -2.00 m (closed bottom
  cap) for clean grounding on 35 deg slopes (`origin_at_base: false`, `lift_m: 0.0`).
- Reuses existing desert matte textures in `godot/assets/penguin-pass/textures/`
  (zero duplicate stone/wood/tile textures!).
- Per-shell signed-volume outward winding verified (`0` inverted closed shells),
  linear `COLOR_0 >= 0.27`, opaque matte PBR (`roughness = 0.96`, `metallic = 0.0`,
  `specularFactor = 0.0`, `doubleSided = false`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_mission_belltower.py"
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

ASSET_ID = "pp_mission_belltower"
FOOT_Z0 = -2.00
PLINTH_Z1 = 0.65

# Reuses existing shared desert textures (zero redundant PNG copies!)
TEX_FILES = {
    "plaster": "mat_desert_adobe.png",
    "sandstone": "mat_desert_sandstone.png",
    "tile": "mat_desert_terracotta.png",
    "wood": "mat_desert_wood.png",
}

MATERIAL_DEFS = [
    ("MissionAdobeCream", "plaster", 0xEAD6B7),
    ("MissionAdobeWarm", "plaster", 0xDEC09A),
    ("MissionSandstone", "sandstone", None),
    ("MissionTerracotta", "tile", 0xC96745),
    ("MissionCedar", "wood", 0x6F4A32),
    ("MissionTurquoise", "wood", 0x3D9096),
    ("MissionBronze", "sandstone", 0x7A6848),
    ("MissionIron", "sandstone", 0x43484E),
    ("MissionGlass", "plaster", 0x4F6D88),
]


def hex_srgb(h: int) -> tuple[float, float, float]:
    return (
        ((h >> 16) & 0xFF) / 255.0,
        ((h >> 8) & 0xFF) / 255.0,
        (h & 0xFF) / 255.0,
    )


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def srgb_to_lin(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    r, g, b = hex_srgb(h)
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), 1.0)


def ao_col(v: float, cool: float = 0.0, warm: float = 0.0) -> tuple[float, float, float, float]:
    v = max(0.65, min(1.0, v))
    return (
        clamp01(v - cool * 0.03 + warm * 0.025),
        clamp01(v - cool * 0.015 + warm * 0.012),
        clamp01(v + cool * 0.03 - warm * 0.018),
        1.0,
    )


def make_materials() -> tuple[list[bpy.types.Material], dict[str, int]]:
    mats = []
    idx_by_name = {}
    images = {}
    for key, fname in TEX_FILES.items():
        path = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(path), f"Required desert texture missing: {path}"
        img = bpy.data.images.load(path, check_existing=True)
        img.name = fname
        images[key] = img

    for i, (mname, tkey, tint_hex) in enumerate(MATERIAL_DEFS):
        mat = bpy.data.materials.new(mname)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0

        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = images[tkey]

        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "COLOR_0"

        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0

        if tint_hex is not None:
            mix_tint = nt.nodes.new("ShaderNodeMix")
            mix_tint.data_type = "RGBA"
            mix_tint.blend_type = "MULTIPLY"
            mix_tint.inputs["Factor"].default_value = 1.0
            mix_tint.inputs["B"].default_value = hex_lin_rgba(tint_hex)
            nt.links.new(tex.outputs["Color"], mix_tint.inputs["A"])
            nt.links.new(mix_tint.outputs["Result"], mix_ao.inputs["A"])
        else:
            nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])

        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        mats.append(mat)
        idx_by_name[mname] = i
    return mats, idx_by_name


# ---------------------------------------------------------------------------
# BMesh closed-solid primitive builders (strictly outward-wound per shell!)
# ---------------------------------------------------------------------------


def _ensure_shell_outward(faces: list[bmesh.types.BMFace]) -> None:
    """Compute signed volume of a closed face shell and flip ONLY if negative."""
    vol6 = 0.0
    for f in faces:
        verts = f.verts
        if len(verts) < 3:
            continue
        p0 = verts[0].co
        for k in range(1, len(verts) - 1):
            p1 = verts[k].co
            p2 = verts[k + 1].co
            vol6 += p0.dot(p1.cross(p2))
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()


def _tag_faces(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    uv_scale: float = 0.35,
    ao_min: float = 0.72,
    ao_max: float = 0.98,
    z_lo: float = 0.0,
    z_hi: float = 10.0,
    cool: float = 0.0,
    warm: float = 0.0,
) -> None:
    _ensure_shell_outward(faces)
    span = max(0.01, z_hi - z_lo)
    for f in faces:
        f.material_index = mat_idx
        f.smooth = True
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            p = loop.vert.co
            if az >= ax and az >= ay:
                u, v = p.x * uv_scale, p.y * uv_scale
            elif ax >= ay:
                u, v = p.y * uv_scale, p.z * uv_scale
            else:
                u, v = p.x * uv_scale, p.z * uv_scale
            loop[uv_layer].uv = (u, v)
            t = clamp01((p.z - z_lo) / span)
            shade = ao_min + (ao_max - ao_min) * (0.35 + 0.65 * t)
            if n.z < -0.35:
                shade = max(0.66, shade - 0.10)
            loop[col_layer] = ao_col(shade, cool=cool, warm=warm)


def add_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    rot_z: float = 0.0,
    uv_scale: float = 0.35,
    ao_min: float = 0.74,
    ao_max: float = 0.98,
) -> None:
    mat = (
        Matrix.Translation((cx, cy, cz))
        @ Matrix.Rotation(rot_z, 4, "Z")
        @ Matrix.Diagonal((sx, sy, sz, 1.0))
    )
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    faces = list({f for v in verts for f in v.link_faces})
    _tag_faces(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_min, ao_max, cz - sz * 0.5, cz + sz * 0.5)


def add_tapered_box(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    bx0: float,
    by0: float,
    bx1: float,
    by1: float,
    uv_scale: float = 0.32,
    ao_min: float = 0.72,
    ao_max: float = 0.97,
) -> None:
    hx0, hy0 = bx0 * 0.5, by0 * 0.5
    hx1, hy1 = bx1 * 0.5, by1 * 0.5
    v0 = bm.verts.new((cx - hx0, cy - hy0, z0))
    v1 = bm.verts.new((cx + hx0, cy - hy0, z0))
    v2 = bm.verts.new((cx + hx0, cy + hy0, z0))
    v3 = bm.verts.new((cx - hx0, cy + hy0, z0))
    v4 = bm.verts.new((cx - hx1, cy - hy1, z1))
    v5 = bm.verts.new((cx + hx1, cy - hy1, z1))
    v6 = bm.verts.new((cx + hx1, cy + hy1, z1))
    v7 = bm.verts.new((cx - hx1, cy + hy1, z1))
    faces = [
        bm.faces.new((v0, v3, v2, v1)),  # bottom
        bm.faces.new((v4, v5, v6, v7)),  # top
        bm.faces.new((v0, v1, v5, v4)),  # -Y front
        bm.faces.new((v1, v2, v6, v5)),  # +X right
        bm.faces.new((v2, v3, v7, v6)),  # +Y back
        bm.faces.new((v3, v0, v4, v7)),  # -X left
    ]
    _tag_faces(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_min, ao_max, z0, z1)


def add_cylinder(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    p0: Vector,
    p1: Vector,
    r0: float,
    r1: float,
    segs: int = 12,
    uv_scale: float = 0.50,
    ao_min: float = 0.74,
    ao_max: float = 0.96,
) -> None:
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    z_dir = axis.normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.95 else Vector((1.0, 0.0, 0.0))
    x_dir = up.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()
    ring0 = []
    ring1 = []
    for k in range(segs):
        ang = 2.0 * math.pi * k / segs
        ca, sa = math.cos(ang), math.sin(ang)
        d = x_dir * ca + y_dir * sa
        ring0.append(bm.verts.new(p0 + d * r0))
        ring1.append(bm.verts.new(p1 + d * r1))
    faces = []
    for k in range(segs):
        kn = (k + 1) % segs
        faces.append(bm.faces.new((ring0[k], ring0[kn], ring1[kn], ring1[k])))
    faces.append(bm.faces.new(tuple(reversed(ring0))))
    faces.append(bm.faces.new(tuple(ring1)))
    _tag_faces(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_min, ao_max, min(p0.z, p1.z), max(p0.z, p1.z))


def add_extruded_poly_y(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_xz: list[tuple[float, float]],
    y0: float,
    y1: float,
    uv_scale: float = 0.30,
    ao_min: float = 0.75,
    ao_max: float = 0.98,
) -> None:
    """Extrude a 2D polygon in (X, Z) along Y from y0 to y1 as a closed shell."""
    n = len(pts_xz)
    front = [bm.verts.new((x, y0, z)) for x, z in pts_xz]
    back = [bm.verts.new((x, y1, z)) for x, z in pts_xz]
    faces = [
        bm.faces.new(tuple(front)),
        bm.faces.new(tuple(reversed(back))),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((front[i], back[i], back[j], front[j])))
    zs = [z for _, z in pts_xz]
    _tag_faces(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_min, ao_max, min(zs), max(zs))


def add_extruded_poly_x(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    pts_yz: list[tuple[float, float]],
    x0: float,
    x1: float,
    uv_scale: float = 0.30,
    ao_min: float = 0.75,
    ao_max: float = 0.98,
) -> None:
    """Extrude a 2D polygon in (Y, Z) along X from x0 to x1 as a closed shell."""
    n = len(pts_yz)
    left = [bm.verts.new((x0, y, z)) for y, z in pts_yz]
    right = [bm.verts.new((x1, y, z)) for y, z in pts_yz]
    faces = [
        bm.faces.new(tuple(reversed(left))),
        bm.faces.new(tuple(right)),
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append(bm.faces.new((left[i], left[j], right[j], right[i])))
    zs = [z for _, z in pts_yz]
    _tag_faces(faces, uv_layer, col_layer, mat_idx, uv_scale, ao_min, ao_max, min(zs), max(zs))


def add_dome(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    z0: float,
    radius: float,
    height: float,
    segs: int = 12,
    rings: int = 6,
) -> None:
    """Closed solid mission terracotta domelet (flat bottom cap + curved rings + apex)."""
    ring_verts = []
    for r_i in range(rings):
        t = r_i / rings
        phi = t * (math.pi * 0.48)
        rr = radius * math.cos(phi)
        zz = z0 + height * math.sin(phi)
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            ring.append(bm.verts.new((cx + rr * math.cos(a), cy + rr * math.sin(a), zz)))
        ring_verts.append(ring)
    apex = bm.verts.new((cx, cy, z0 + height))
    faces = [bm.faces.new(tuple(reversed(ring_verts[0])))]
    for r_i in range(rings - 1):
        ra = ring_verts[r_i]
        rb = ring_verts[r_i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            faces.append(bm.faces.new((ra[s], ra[sn], rb[sn], rb[s])))
    top_ring = ring_verts[-1]
    for s in range(segs):
        sn = (s + 1) % segs
        faces.append(bm.faces.new((top_ring[s], top_ring[sn], apex)))
    _tag_faces(faces, uv_layer, col_layer, mat_idx, 0.55, 0.78, 0.99, z0, z0 + height)


def add_bell(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    mat_idx: int,
    cx: float,
    cy: float,
    z_top: float,
    height: float = 0.88,
    segs: int = 12,
) -> None:
    """Sculpted closed-solid bronze mission bell hanging from z_top downward."""
    profile = [
        (0.00, 0.16),
        (0.18, 0.23),
        (0.55, 0.30),
        (0.82, 0.44),
        (1.00, 0.50),
    ]
    ring_verts = []
    for frac, rad in profile:
        zz = z_top - frac * height
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            ring.append(bm.verts.new((cx + rad * math.cos(a), cy + rad * math.sin(a), zz)))
        ring_verts.append(ring)
    faces = [
        bm.faces.new(tuple(ring_verts[0])),
        bm.faces.new(tuple(reversed(ring_verts[-1]))),
    ]
    for i in range(len(ring_verts) - 1):
        ra, rb = ring_verts[i], ring_verts[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            faces.append(bm.faces.new((ra[s], rb[s], rb[sn], ra[sn])))
    _tag_faces(faces, uv_layer, col_layer, mat_idx, 0.80, 0.72, 0.94, z_top - height, z_top)


def build_mission_belltower(mats: list[bpy.types.Material], m: dict[str, int]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("COLOR_0")

    cream = m["MissionAdobeCream"]
    warm = m["MissionAdobeWarm"]
    stone = m["MissionSandstone"]
    tile = m["MissionTerracotta"]
    cedar = m["MissionCedar"]
    turq = m["MissionTurquoise"]
    bronze = m["MissionBronze"]
    iron = m["MissionIron"]
    glass = m["MissionGlass"]

    # 1. Buried battered sandstone plinth (nave + belltower footprint, Z = -2.00 .. +0.65)
    add_tapered_box(bm, uv_layer, col_layer, stone, -0.60, 0.10, FOOT_Z0, PLINTH_Z1, 9.60, 9.50, 9.10, 9.00)
    add_tapered_box(bm, uv_layer, col_layer, stone, 3.60, -2.60, FOOT_Z0, PLINTH_Z1 + 0.10, 4.10, 4.10, 3.80, 3.80)

    # Stepped sandstone entry staircase on front (-Y)
    for step_i in range(3):
        depth = 1.45 - step_i * 0.38
        z_top = 0.22 + step_i * 0.16
        add_box(bm, uv_layer, col_layer, stone, -0.80, -4.35 - depth * 0.5, (FOOT_Z0 + z_top) * 0.5, 3.40 - step_i * 0.16, depth, z_top - FOOT_Z0)

    # 2. Main adobe church nave (gently battered warm cream plaster, X in [-4.95, +3.45], Y in [-4.25, +4.45])
    add_tapered_box(bm, uv_layer, col_layer, cream, -0.75, 0.10, PLINTH_Z1 - 0.05, 7.80, 8.40, 8.70, 8.10, 8.45)

    # Sloped mission buttresses on left (-X) and back (+Y) walls
    for by in (-2.6, 0.2, 2.8):
        add_tapered_box(bm, uv_layer, col_layer, warm, -5.05, by, PLINTH_Z1 - 0.05, 5.10, 0.95, 0.88, 0.42, 0.66)
        add_box(bm, uv_layer, col_layer, tile, -5.00, by, 5.18, 0.58, 0.76, 0.18)

    # 3. Curved stepped Spanish-Mission Baroque front gable parapet (-Y facade, X in [-4.95, +3.45])
    gable_pts = [
        (-4.15, 7.60),
        (-4.15, 8.45),
        (-3.25, 8.65),
        (-2.55, 9.25),
        (-1.85, 9.95),
        (-1.20, 10.42),
        (-0.80, 10.58),
        (-0.40, 10.42),
        (0.25, 9.95),
        (0.95, 9.25),
        (1.65, 8.65),
        (2.55, 8.45),
        (2.55, 7.60),
    ]
    add_extruded_poly_y(bm, uv_layer, col_layer, cream, gable_pts, -4.32, -3.72)

    # Terracotta coping ridge along mission gable crest + nave roof cornice
    for i in range(1, len(gable_pts) - 2):
        x0, z0 = gable_pts[i]
        x1, z1 = gable_pts[i + 1]
        mx, mz = (x0 + x1) * 0.5, (z0 + z1) * 0.5 + 0.08
        seg_len = math.hypot(x1 - x0, z1 - z0) + 0.12
        ang = math.atan2(z1 - z0, x1 - x0)
        p0 = Vector((x0, -4.02, z0 + 0.06))
        p1 = Vector((x1, -4.02, z1 + 0.06))
        add_cylinder(bm, uv_layer, col_layer, tile, p0, p1, 0.24, 0.24, segs=8)
        _ = (mx, mz, seg_len, ang)

    # Wrought-iron gable finial cross atop mission crest
    add_box(bm, uv_layer, col_layer, iron, -0.80, -4.02, 11.35, 0.12, 0.12, 1.35)
    add_box(bm, uv_layer, col_layer, iron, -0.80, -4.02, 11.62, 0.78, 0.11, 0.12)

    # 4. Pitched terracotta barrel-tile nave roof behind front parapet (Y in [-3.75, +4.65])
    roof_pts = [
        (-4.35, 7.55),
        (-0.80, 9.75),
        (2.75, 7.55),
        (2.75, 7.15),
        (-0.80, 9.30),
        (-4.35, 7.15),
    ]
    add_extruded_poly_y(bm, uv_layer, col_layer, tile, roof_pts, -3.78, 4.72)
    # Terracotta ridge beam
    add_cylinder(bm, uv_layer, col_layer, tile, Vector((-0.80, -3.82, 9.75)), Vector((-0.80, 4.76, 9.75)), 0.24, 0.24, segs=8)

    # Projecting cedar vigas along left side wall
    for vy in (-3.2, -2.0, -0.8, 0.4, 1.6, 2.8, 3.8):
        add_cylinder(bm, uv_layer, col_layer, cedar, Vector((-5.32, vy, 7.18)), Vector((-4.65, vy, 7.18)), 0.11, 0.11, segs=8)

    # 5. Grand recessed arched cedar entrance portal (-Y facade, centered X = -0.80)
    # Carved sandstone portal surround & pilasters
    add_box(bm, uv_layer, col_layer, stone, -2.28, -4.32, 2.35, 0.56, 0.46, 3.55)
    add_box(bm, uv_layer, col_layer, stone, 0.68, -4.32, 2.35, 0.56, 0.46, 3.55)
    add_box(bm, uv_layer, col_layer, stone, -0.80, -4.36, 4.22, 3.65, 0.52, 0.42)
    # Recessed stone inner jambs & arched tympanum
    add_box(bm, uv_layer, col_layer, warm, -0.80, -4.10, 2.40, 2.40, 0.24, 3.50)
    # Heavy double cedar doors with recessed panels & iron straps
    add_box(bm, uv_layer, col_layer, cedar, -1.38, -4.18, 2.15, 1.12, 0.18, 3.00)
    add_box(bm, uv_layer, col_layer, cedar, -0.22, -4.18, 2.15, 1.12, 0.18, 3.00)
    for hz in (1.25, 2.15, 3.05):
        add_box(bm, uv_layer, col_layer, iron, -1.48, -4.28, hz, 0.85, 0.06, 0.10)
        add_box(bm, uv_layer, col_layer, iron, -0.12, -4.28, hz, 0.85, 0.06, 0.10)
    # Arch header moulding
    for k in range(7):
        a0 = math.pi * k / 7.0
        a1 = math.pi * (k + 1) / 7.0
        r = 1.25
        p0 = Vector((-0.80 + r * math.cos(a0), -4.38, 3.15 + r * 0.72 * math.sin(a0)))
        p1 = Vector((-0.80 + r * math.cos(a1), -4.38, 3.15 + r * 0.72 * math.sin(a1)))
        add_cylinder(bm, uv_layer, col_layer, stone, p0, p1, 0.20, 0.20, segs=8)

    # 6. Recessed circular rose window above entry (X = -0.80, Z = 6.35)
    add_cylinder(bm, uv_layer, col_layer, stone, Vector((-0.80, -4.36, 6.35)), Vector((-0.80, -4.10, 6.35)), 1.05, 1.05, segs=16)
    add_cylinder(bm, uv_layer, col_layer, glass, Vector((-0.80, -4.40, 6.35)), Vector((-0.80, -4.14, 6.35)), 0.78, 0.78, segs=16)
    add_box(bm, uv_layer, col_layer, turq, -0.80, -4.42, 6.35, 1.56, 0.10, 0.14)
    add_box(bm, uv_layer, col_layer, turq, -0.80, -4.42, 6.35, 0.14, 0.10, 1.56)

    # Nave side windows (left -X wall)
    for wy in (-1.2, 1.5):
        add_box(bm, uv_layer, col_layer, stone, -4.85, wy, 3.15, 0.34, 1.32, 0.22)
        add_box(bm, uv_layer, col_layer, turq, -4.80, wy, 4.30, 0.28, 1.18, 2.15)
        add_box(bm, uv_layer, col_layer, glass, -4.84, wy, 4.30, 0.16, 0.88, 1.82)
        add_box(bm, uv_layer, col_layer, cedar, -4.88, wy, 4.30, 0.14, 0.92, 0.10)
        add_box(bm, uv_layer, col_layer, cedar, -4.88, wy, 4.30, 0.14, 0.10, 1.85)

    # 7. STEPPED CORNER HERO BELLTOWER (centered X = +3.60, Y = -2.60, rising to Z = 16.50 m!)
    tx, ty = 3.60, -2.60
    # Lower tower shaft (Z = 0.65 .. 9.10)
    add_tapered_box(bm, uv_layer, col_layer, warm, tx, ty, PLINTH_Z1 - 0.05, 9.10, 3.70, 3.70, 3.36, 3.36)
    # Stone stringcourse & terracotta cornice belt at Z = 9.10
    add_box(bm, uv_layer, col_layer, stone, tx, ty, 9.22, 3.74, 3.74, 0.30)
    add_box(bm, uv_layer, col_layer, tile, tx, ty, 9.44, 3.92, 3.92, 0.20)
    # Narrow tower lancet windows on -Y and +X faces
    add_box(bm, uv_layer, col_layer, turq, tx, ty - 1.72, 5.20, 0.72, 0.24, 1.85)
    add_box(bm, uv_layer, col_layer, glass, tx, ty - 1.76, 5.20, 0.46, 0.16, 1.56)
    add_box(bm, uv_layer, col_layer, stone, tx, ty - 1.82, 4.24, 0.86, 0.30, 0.18)

    add_box(bm, uv_layer, col_layer, turq, tx + 1.72, ty, 5.20, 0.24, 0.72, 1.85)
    add_box(bm, uv_layer, col_layer, glass, tx + 1.76, ty, 5.20, 0.16, 0.46, 1.56)

    # Open Belfry Stage (Z = 9.50 .. 13.10): 4 corner piers + arched spandrel cap + open sky silhouette!
    pier_off = 1.24
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_tapered_box(
                bm, uv_layer, col_layer, cream,
                tx + sx * pier_off, ty + sy * pier_off,
                9.48, 12.85,
                0.86, 0.86, 0.78, 0.78,
            )
    # Low belfry parapet sill between piers
    add_box(bm, uv_layer, col_layer, cream, tx, ty - 1.32, 9.88, 1.85, 0.42, 0.74)
    add_box(bm, uv_layer, col_layer, cream, tx, ty + 1.32, 9.88, 1.85, 0.42, 0.74)
    add_box(bm, uv_layer, col_layer, cream, tx - 1.32, ty, 9.88, 0.42, 1.85, 0.74)
    add_box(bm, uv_layer, col_layer, cream, tx + 1.32, ty, 9.88, 0.42, 1.85, 0.74)

    # Belfry entablature cap & terracotta overhang cornice (Z = 12.80 .. 13.48)
    add_box(bm, uv_layer, col_layer, cream, tx, ty, 13.05, 3.38, 3.38, 0.56)
    add_box(bm, uv_layer, col_layer, stone, tx, ty, 13.38, 3.66, 3.66, 0.22)
    add_box(bm, uv_layer, col_layer, tile, tx, ty, 13.56, 3.84, 3.84, 0.20)
    # Corner terracotta pinnacles on belfry corners
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_tapered_box(bm, uv_layer, col_layer, cream, tx + sx * 1.48, ty + sy * 1.48, 13.62, 14.32, 0.48, 0.48, 0.26, 0.26)
            add_dome(bm, uv_layer, col_layer, tile, tx + sx * 1.48, ty + sy * 1.48, 14.32, 0.19, 0.28, segs=8, rings=3)

    # Heavy cedar bell yoke beam + TWO sculpted matte bronze mission bells!
    add_box(bm, uv_layer, col_layer, cedar, tx, ty, 12.38, 2.75, 0.26, 0.26)
    add_box(bm, uv_layer, col_layer, cedar, tx, ty, 12.38, 0.26, 2.75, 0.26)
    add_bell(bm, uv_layer, col_layer, bronze, tx - 0.56, ty, 12.26, height=0.92)
    add_bell(bm, uv_layer, col_layer, bronze, tx + 0.56, ty, 12.26, height=0.78)

    # 8. Octagonal drum + terracotta mission domelet + iron spire cross reaching Z = 16.50 m!
    add_cylinder(bm, uv_layer, col_layer, cream, Vector((tx, ty, 13.62)), Vector((tx, ty, 14.22)), 1.38, 1.34, segs=8)
    add_dome(bm, uv_layer, col_layer, tile, tx, ty, 14.20, 1.36, 1.35, segs=12, rings=6)
    # Lantern finial & wrought-iron cross to Z = 16.50 m
    add_cylinder(bm, uv_layer, col_layer, stone, Vector((tx, ty, 15.46)), Vector((tx, ty, 15.72)), 0.28, 0.18, segs=8)
    add_box(bm, uv_layer, col_layer, iron, tx, ty, 16.08, 0.10, 0.10, 0.84)
    add_box(bm, uv_layer, col_layer, iron, tx, ty, 16.22, 0.58, 0.10, 0.10)

    # Finalize mesh with selective sharp creases (EDGE_SPLIT at 45 deg)
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    for mat in mats:
        obj.data.materials.append(mat)

    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.split_angle = math.radians(45.0)
    mod.use_edge_angle = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    ret = bpy.ops.export_scene.gltf(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_normals=True,
        export_texcoords=True,
        export_attributes=True,
        export_materials="EXPORT",
    )
    if ret != {"FINISHED"}:
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    # Point every image URI directly to the existing shared desert textures (zero stray copies)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = TEX_FILES["plaster"]
        for fname in TEX_FILES.values():
            stem = os.path.splitext(fname)[0].lower()
            if stem in raw:
                chosen = fname
                break
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    def_by_name = {name: (tkey, thex) for name, tkey, thex in MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mname = mat.get("name", "")
        if mname in def_by_name:
            _, thex = def_by_name[mname]
            pbr["baseColorFactor"] = list(hex_lin_rgba(thex)) if thex is not None else [1.0, 1.0, 1.0, 1.0]
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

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
        return [struct.unpack_from(f"<{comps}f", blob, start + i * stride) for i in range(acc["count"])]
    raise RuntimeError(f"Unsupported accessor {atype}/{ctype}")


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    all_tris = []
    normal_mismatches = 0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs and "COLOR_0" in attrs
            pos = _read_accessor(doc, blob, attrs["POSITION"])
            nrm = _read_accessor(doc, blob, attrs["NORMAL"])
            idx = _read_accessor(doc, blob, prim["indices"])
            total_tris += len(idx) // 3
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
                if fn[0] * navg[0] + fn[1] * navg[1] + fn[2] * navg[2] < 0.0:
                    normal_mismatches += 1
                all_tris.append((p0, p1, p2))
            for p in pos:
                for k in range(3):
                    mn[k] = min(mn[k], p[k])
                    mx[k] = max(mx[k], p[k])
            for c in _read_accessor(doc, blob, attrs["COLOR_0"]):
                min_c0 = min(min_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"normal mismatches: {normal_mismatches}"

    def _vk(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2) in enumerate(all_tris):
        k0, k1, k2 = _vk(p0), _vk(p1), _vk(p2)
        tri_keys.append((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            edge_to_tris[(a, b) if a < b else (b, a)].append(ti)

    visited = [False] * len(all_tris)
    closed_shells = 0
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
        edge_counts: dict = defaultdict(int)
        for ci in comp:
            k0, k1, k2 = tri_keys[ci]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                edge_counts[(a, b) if a < b else (b, a)] += 1
        if all(c == 2 for c in edge_counts.values()):
            closed_shells += 1
            vol6 = 0.0
            for ci in comp:
                p0, p1, p2 = all_tris[ci]
                vol6 += (
                    p0[0] * (p1[1] * p2[2] - p1[2] * p2[1])
                    + p0[1] * (p1[2] * p2[0] - p1[0] * p2[2])
                    + p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])
                )
            if vol6 < 0.0:
                inverted_shells += 1

    assert inverted_shells == 0, f"INVERTED CLOSED SHELLS: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 below floor: {min_c0}"
    return {
        "tris": total_tris,
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "min_color0_lin": min_c0,
    }


def _aim_camera(cam, loc: Vector, target: Vector) -> None:
    cam.location = loc
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()


def render_preview(obj: bpy.types.Object) -> str:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)
        elif o != obj:
            o.hide_render = True

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.0))
    gplane = bpy.context.active_object
    gplane.scale = (44.0, 44.0, 1.0)
    gmat = bpy.data.materials.new("PreviewSand")
    gmat.use_nodes = True
    bsdf = gmat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = hex_lin_rgba(0xC99B6E)
    bsdf.inputs["Roughness"].default_value = 0.96
    gplane.data.materials.append(gmat)

    scene = bpy.context.scene
    scene.render.resolution_x = 800
    scene.render.resolution_y = 600
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("DesertPreviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0x9BB8CE)
        bg.inputs[1].default_value = 0.90

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.85
    sun.data.color = (1.0, 0.94, 0.84)
    sun.rotation_euler = (math.radians(44), 0.0, math.radians(-32))

    bpy.ops.object.light_add(type="AREA", location=(18.0, -24.0, 12.0))
    fill = bpy.context.active_object
    fill.data.energy = 1100.0
    fill.data.size = 22.0
    fill.data.color = (0.82, 0.90, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(30))

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 36.0
    _aim_camera(cam, Vector((-14.5, -24.5, 9.2)), Vector((0.3, -0.5, 6.8)))
    scene.camera = cam

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(gplane, do_unlink=True)
    return out_path


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    mats, idx_by_name = make_materials()
    obj = build_mission_belltower(mats, idx_by_name)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_preview(obj)
    mn, mx, sz = stats["aabb_min"], stats["aabb_max"], stats["size"]
    print(f"=== {ASSET_ID} Summary ===")
    print(f"glTF:          {gltf_path}")
    print(f"Preview:       {preview_path}")
    print(f"AABB min:      X={mn[0]:.3f} Y={mn[1]:.3f} Z={mn[2]:.3f}")
    print(f"AABB max:      X={mx[0]:.3f} Y={mx[1]:.3f} Z={mx[2]:.3f}")
    print(f"Size:          W={sz[0]:.3f} H={sz[1]:.3f} (above={mx[1]:.3f}) D={sz[2]:.3f}")
    print(f"Triangles:     {stats['tris']}")
    print(f"Closed shells: {stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"Min COLOR_0:   {stats['min_color0_lin']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
