# SPDX-License-Identifier: CC0-1.0
"""Pass 2 Focused Polish: Columned Gallery Sanctuary (`pp_jungle_ruin_sanctuary`).

Wide-horizontal Mayan/Angkor Hall-of-Columns sanctuary variant to contrast with
`pp_jungle_ruin_temple`'s tall stepped pyramid on Temple Run.
Blender Z-up (1 u = 1 m); front colonnade & grand stairs face +Y (glTF -Z).
Footprint ~14.4 x 9.6 m, crest height ~9.2 m, buried plinth & stairs to Z=-2.0 m.
Strictly read-only textures: `stone_ruin_carved.png`, `jungle_foliage.png`,
`jungle_bark.png`, `undergrowth_matte.png`.
"""

from __future__ import annotations

from collections import defaultdict
import json, math, os, struct
import bmesh, bpy
from mathutils import Matrix, Vector
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
STATS_PATH = os.path.join(ROOT, "target", "pp_jungle_ruin_sanctuary_stats.json")

ASSET_ID = "pp_jungle_ruin_sanctuary"
STONE_TEX, MOSS_TEX = "stone_ruin_carved.png", "jungle_foliage.png"
BARK_TEX, BLOOM_TEX = "jungle_bark.png", "undergrowth_matte.png"
ALL_TEXTURES = (STONE_TEX, MOSS_TEX, BARK_TEX, BLOOM_TEX)
PLINTH_Z0, SHARP_ANGLE_DEG, UV_SCALE = -2.00, 46.0, 0.34


def srgb_to_lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin_rgba(h: int) -> tuple[float, float, float, float]:
    return tuple(srgb_to_lin(((h >> s) & 0xFF) / 255.0) for s in (16, 8, 0)) + (1.0,)


def ao_col(v: float, warm: float = 0.0, cool: float = 0.0) -> tuple[float, float, float, float]:
    """sRGB vertex colour >= 0.64 so exported linear COLOR_0 stays >= 0.35 (>= 0.30)."""
    v = max(0.64, min(0.99, v))
    r = max(0.63, min(1.0, v + warm * 0.028 - cool * 0.036))
    g = max(0.63, min(1.0, v + warm * 0.012 - cool * 0.008))
    b = max(0.63, min(1.0, v - warm * 0.024 + cool * 0.030))
    return (r, g, b, 1.0)


MATERIAL_DEFS = [
    ("RuinStone", STONE_TEX, None),
    ("RuinStoneSun", STONE_TEX, hex_lin_rgba(0xF5EFE0)),
    ("RuinStoneDeep", STONE_TEX, hex_lin_rgba(0xC8C0AA)),
    ("RuinSanctum", STONE_TEX, hex_lin_rgba(0x5E5B4F)),
    ("RuinMoss", MOSS_TEX, hex_lin_rgba(0xB8CC8A)),
    ("RuinRootBark", BARK_TEX, None),
    ("RuinBloomTerracotta", BLOOM_TEX, (0.9350, 0.3810, 0.1070, 1.0)),
]
MAT_STONE, MAT_SUN, MAT_DEEP, MAT_SANCTUM, MAT_MOSS, MAT_BARK, MAT_BLOOM = 0, 1, 2, 3, 4, 5, 6


def make_materials() -> list[bpy.types.Material]:
    imgs = {}
    for fname in ALL_TEXTURES:
        fpath = os.path.join(TEX_DIR, fname)
        assert os.path.isfile(fpath), f"Missing read-only shared texture: {fpath}"
        im = bpy.data.images.load(fpath, check_existing=True)
        im.name, im.colorspace_settings.name = fname, "sRGB"
        imgs[fname] = im
    mats = []
    for mname, tname, tint in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out, bsdf = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value, bsdf.inputs["Metallic"].default_value = 0.96, 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        tex, vcol = nt.nodes.new("ShaderNodeTexImage"), nt.nodes.new("ShaderNodeVertexColor")
        tex.image, vcol.layer_name = imgs[tname], "COLOR_0"
        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type, mix_ao.blend_type, mix_ao.inputs["Factor"].default_value = "RGBA", "MULTIPLY", 1.0
        if tint is not None:
            mix_t = nt.nodes.new("ShaderNodeMix")
            mix_t.data_type, mix_t.blend_type, mix_t.inputs["Factor"].default_value = "RGBA", "MULTIPLY", 1.0
            mix_t.inputs["B"].default_value = tint
            nt.links.new(tex.outputs["Color"], mix_t.inputs["A"])
            nt.links.new(mix_t.outputs["Result"], mix_ao.inputs["A"])
        else:
            nt.links.new(tex.outputs["Color"], mix_ao.inputs["A"])
        nt.links.new(vcol.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


def _commit_sub(
    bm, uv, col, sub, mat: int, z0: float, z1: float, ao0: float, ao1: float,
    warm: float = 0.14, cool: float = 0.0, preserve_uvs: bool = False,
) -> None:
    bmesh.ops.recalc_face_normals(sub, faces=sub.faces[:])
    vol = sum(f.verts[0].co.dot(f.verts[i].co.cross(f.verts[i + 1].co)) / 6.0
              for f in sub.faces for i in range(1, len(f.verts) - 1))
    if vol < 0.0:
        bmesh.ops.reverse_faces(sub, faces=sub.faces[:])
    dz = max(1e-4, z1 - z0)
    sub_uv = sub.loops.layers.uv.active if preserve_uvs else None
    vmap = {v: bm.verts.new(v.co) for v in sub.verts}
    for f in sub.faces:
        nf = bm.faces.new([vmap[v] for v in f.verts])
        nf.material_index, nf.smooth = mat, True
        n = f.normal
        an = (abs(n.x), abs(n.y), abs(n.z))
        for lp, slp in zip(nf.loops, f.loops):
            p = lp.vert.co
            if preserve_uvs and sub_uv is not None:
                lp[uv].uv = slp[sub_uv].uv
            elif mat == MAT_MOSS:
                lp[uv].uv = (0.5 + 0.30 * math.sin(p.x * 1.3 + p.y * 0.9),
                             0.5 + 0.30 * math.cos(p.y * 1.1 - p.z * 1.4))
            elif mat == MAT_BLOOM:
                lp[uv].uv = (0.5 + 0.24 * math.sin(p.x * 2.1 + p.y * 1.7),
                             0.5 + 0.24 * math.cos(p.z * 2.3 - p.x * 1.3))
            else:
                u_v = ((p.x, p.y) if an[2] >= an[0] and an[2] >= an[1]
                       else (p.y, p.z) if an[0] >= an[1] else (p.x, p.z))
                lp[uv].uv = (u_v[0] * UV_SCALE + 0.5, u_v[1] * UV_SCALE + 0.5)
            t = max(0.0, min(1.0, (p.z - z0) / dz))
            if mat == MAT_MOSS:
                up = max(0.0, min(1.0, (n.z + 0.35) / 1.35))
                lp[col] = ao_col(ao0 + (ao1 - ao0) * (0.35 + 0.65 * up), warm=0.65 * up, cool=0.55 * (1.0 - up))
            elif mat == MAT_BLOOM:
                up = max(0.0, min(1.0, (n.z + 0.30) / 1.30))
                lp[col] = ao_col(ao0 + (ao1 - ao0) * (0.40 + 0.60 * up), warm=0.55 * up, cool=0.18 * (1.0 - up))
            else:
                gz = max(0.0, min(1.0, (p.z - PLINTH_Z0) / 11.2))
                val = ao0 + (ao1 - ao0) * t + 0.045 * max(0.0, n.z) - 0.075 * max(0.0, -n.z)
                w_amt = warm + 0.48 * max(0.0, n.z) * (0.35 + 0.65 * gz) + 0.16 * max(0.0, n.y)
                c_amt = cool + 0.48 * max(0.0, 1.0 - gz * 1.15) + 0.45 * max(0.0, -n.z)
                if mat == MAT_SANCTUM:
                    c_amt += 0.35
                lp[col] = ao_col(val, warm=w_amt, cool=c_amt)
    sub.free()


def _hex(bm, uv, col, pts, mat: int, z0: float, z1: float, ch: float, ao0: float, ao1: float, warm: float = 0.14) -> None:
    sub = bmesh.new()
    vs = [sub.verts.new(p) for p in pts]
    for q in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        sub.faces.new([vs[i] for i in q])
    if ch > 0.0:
        bmesh.ops.bevel(sub, geom=sub.edges[:], offset=ch, segments=1, affect="EDGES", clamp_overlap=True)
    _commit_sub(bm, uv, col, sub, mat, z0, z1, ao0, ao1, warm)


def add_frustum(bm, uv, col, x0, x1, y0, y1, z0, z1, mat, ix=0.0, iy=0.0, ch=0.04, ao0=0.72, ao1=0.94) -> None:
    pts = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0 + ix, y0 + iy, z1), (x1 - ix, y0 + iy, z1), (x1 - ix, y1 - iy, z1), (x0 + ix, y1 - iy, z1),
    ]
    _hex(bm, uv, col, pts, mat, z0, z1, ch, ao0, ao1)


def add_ramp(bm, uv, col, x0, x1, yb, yf, zb, zbt, zft, mat, ch=0.03, ao0=0.68, ao1=0.92) -> None:
    pts = [
        (x0, yb, zb), (x1, yb, zb), (x1, yf, zb), (x0, yf, zb),
        (x0, yb, zbt), (x1, yb, zbt), (x1, yf, zft), (x0, yf, zft),
    ]
    _hex(bm, uv, col, pts, mat, zb, max(zbt, zft), ch, ao0, ao1)


def add_glyph_medallion(bm, uv, col, axis: str, sign: float, u_c: float, z_c: float,
                        w: float, h: float, face_d: float, mat_frame: int = MAT_SUN, compact: bool = False) -> None:
    """Carved Mayan step-fret medallion: dark recessed backing + stepped outer & center glyph boss."""
    def _box(u0, u1, d0, d1, z0, z1, mat, ao0, ao1):
        if axis == "Y":
            add_frustum(bm, uv, col, u0, u1, min(d0, d1), max(d0, d1), z0, z1, mat, ch=0.0, ao0=ao0, ao1=ao1)
        else:
            add_frustum(bm, uv, col, min(d0, d1), max(d0, d1), u0, u1, z0, z1, mat, ch=0.0, ao0=ao0, ao1=ao1)
    hw, hh = w * 0.5, h * 0.5
    # Recessed sanctum shadow backing
    _box(u_c - hw, u_c + hw, face_d - sign * 0.05, face_d + sign * 0.035, z_c - hh, z_c + hh, MAT_SANCTUM, 0.65, 0.74)
    # Raised stepped horizontal lintel bar + optional inner carved step-fret glyph boss
    _box(u_c - hw * 0.84, u_c + hw * 0.84, face_d - sign * 0.02, face_d + sign * 0.095,
         z_c - hh * 0.54, z_c + hh * 0.54, mat_frame, 0.80, 0.96)
    if not compact:
        _box(u_c - hw * 0.42, u_c + hw * 0.42, face_d + sign * 0.02, face_d + sign * 0.14,
             z_c - hh * 0.78, z_c + hh * 0.78, MAT_DEEP if mat_frame == MAT_SUN else MAT_SUN, 0.78, 0.95)


def add_moss(bm, uv, col, cx, cy, z0, rx, ry, rz, seed: int = 1, yaw: float = 0.0) -> None:
    """Smooth-shaded organic matte moss pillow (closed 9-seg dome, flat tucked bottom)."""
    sub = bmesh.new()
    segs = 9
    ca, sa = math.cos(yaw), math.sin(yaw)
    def _w(lx, ly, lz):
        return Vector((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca, z0 + lz))
    rings = []
    for rf, zf in ((1.0, -0.18), (0.91, 0.36), (0.54, 0.82)):
        ring = []
        for s in range(segs):
            ang = (s / segs) * math.tau
            lobe = 1.0 + 0.14 * math.sin(ang * 3.0 + seed * 1.7) + 0.08 * math.cos(ang * 5.0 - seed * 2.1)
            bump = 1.0 + 0.11 * math.sin(ang * 2.0 + seed) * math.cos(ang * 3.0 - seed * 0.7)
            lz = zf * rz if zf < 0.0 else zf * rz * bump
            ring.append(sub.verts.new(_w(math.cos(ang) * rx * rf * lobe, math.sin(ang) * ry * rf * lobe, lz)))
        rings.append(ring)
    apex = sub.verts.new(_w(0.0, 0.0, rz * (1.03 + 0.05 * math.sin(seed * 1.3))))
    sub.faces.new(list(reversed(rings[0])))
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            sub.faces.new([r0[s], r0[sn], r1[sn], r1[s]])
    for s in range(segs):
        sn = (s + 1) % segs
        sub.faces.new([rings[-1][s], rings[-1][sn], apex])
    _commit_sub(bm, uv, col, sub, MAT_MOSS, z0 - rz * 0.20, z0 + rz, 0.72, 0.98)


def add_strangler_root(bm, uv, col, points: list[tuple[float, float, float, float]], sides: int = 8, seed: int = 1) -> None:
    """Closed smooth-shaded fluted strangler-fig root clasping masonry with continuous bark UVs."""
    sub = bmesh.new()
    sub_uv = sub.loops.layers.uv.verify()
    pts = [Vector((p[0], p[1], p[2])) for p in points]
    rads = [p[3] for p in points]
    n_pts = len(pts)
    tangents = []
    for i in range(n_pts):
        t = (pts[1] - pts[0]) if i == 0 else ((pts[-1] - pts[-2]) if i == n_pts - 1 else (pts[i + 1] - pts[i - 1]))
        tangents.append(t.normalized())
    ref = Vector((0.0, 0.0, 1.0)) if abs(tangents[0].z) < 0.85 else Vector((1.0, 0.0, 0.0))
    u_vec = tangents[0].cross(ref).normalized()
    frames = [(u_vec, tangents[0].cross(u_vec).normalized())]
    for i in range(1, n_pts):
        t = tangents[i]
        u_next = u_vec - t * u_vec.dot(t)
        if u_next.length < 1e-5:
            u_next = t.cross(Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.85 else Vector((1.0, 0.0, 0.0)))
        u_vec = u_next.normalized()
        frames.append((u_vec, t.cross(u_vec).normalized()))
    arc = [0.0]
    for i in range(1, n_pts):
        arc.append(arc[-1] + (pts[i] - pts[i - 1]).length)
    rings, v_uv = [], {}
    for i in range(n_pts):
        c, r, (fu, fv) = pts[i], rads[i], frames[i]
        ring = []
        for s in range(sides):
            ang = (s / sides) * math.tau
            flute = 1.0 + 0.13 * math.sin(ang * 3.0 + arc[i] * 1.4 + seed * 1.3)
            v = sub.verts.new(c + fu * (math.cos(ang) * r * flute * 1.12) + fv * (math.sin(ang) * r * flute * 0.88))
            v_uv[v] = (s / sides, arc[i] * 0.72)
            ring.append(v)
        rings.append(ring)
    tip0 = sub.verts.new(pts[0] - tangents[0] * (rads[0] * 0.50))
    tip1 = sub.verts.new(pts[-1] + tangents[-1] * (rads[-1] * 0.50))
    v_uv[tip0], v_uv[tip1] = (0.5, -0.05), (0.5, arc[-1] * 0.72 + 0.05)
    for s in range(sides):
        sn = (s + 1) % sides
        sub.faces.new([tip0, rings[0][sn], rings[0][s]])
        sub.faces.new([tip1, rings[-1][s], rings[-1][sn]])
    for i in range(n_pts - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(sides):
            sn = (s + 1) % sides
            sub.faces.new([r0[s], r0[sn], r1[sn], r1[s]])
    for f in sub.faces:
        for lp in f.loops:
            lp[sub_uv].uv = v_uv[lp.vert]
    zs = [p[2] for p in points]
    _commit_sub(bm, uv, col, sub, MAT_BARK, min(zs), max(zs), 0.68, 0.94, warm=0.06, cool=0.12, preserve_uvs=True)


def add_tropical_rosette(bm, uv, col, cx, cy, cz, n_blades=5, blade_len=0.58, blade_w=0.15,
                         pitch_deg=38.0, seed=1, mat=MAT_MOSS) -> None:
    """Compact opaque 3D tropical palm/bromeliad rosette (zero alpha cards)."""
    for bi in range(n_blades):
        sub = bmesh.new()
        yaw = (bi / n_blades) * math.tau + seed * 0.73 + 0.20 * math.sin(bi * 2.1 + seed)
        bl = blade_len * (0.85 + 0.26 * ((bi * 7 + seed * 3) % 5) / 4.0)
        bw = blade_w * (0.88 + 0.20 * ((bi * 5 + seed) % 3) / 2.0)
        pitch = math.radians(pitch_deg + 12.0 * math.sin(bi * 1.7 + seed))
        dxy, sxy, uz = Vector((math.cos(yaw), math.sin(yaw), 0.0)), Vector((-math.sin(yaw), math.cos(yaw), 0.0)), Vector((0.0, 0.0, 1.0))
        sec = ((0.0, 0.48 * bw, 0.028), (0.48, 1.00 * bw, 0.024))
        def _sp(t):
            dist = t * bl
            return Vector((cx, cy, cz)) + dxy * (math.cos(pitch) * dist + 0.12 * bl * (t ** 1.6)) + uz * (math.sin(pitch) * dist - 0.34 * bl * (t ** 2.1))
        rings = [[sub.verts.new(c - sxy * w + uz * (th * 0.25)), sub.verts.new(c + uz * th),
                  sub.verts.new(c + sxy * w + uz * (th * 0.25)), sub.verts.new(c - uz * th)]
                 for t, w, th in sec for c in (_sp(t),)]
        base_c, tip_c = sub.verts.new(_sp(0.0) - dxy * 0.025 - uz * 0.025), sub.verts.new(_sp(1.0))
        for s in range(4):
            sn = (s + 1) % 4
            sub.faces.new([base_c, rings[0][sn], rings[0][s]])
            sub.faces.new([tip_c, rings[-1][s], rings[-1][sn]])
        for ri in range(len(rings) - 1):
            for s in range(4):
                sn = (s + 1) % 4
                sub.faces.new([rings[ri][s], rings[ri][sn], rings[ri + 1][sn], rings[ri + 1][s]])
        _commit_sub(bm, uv, col, sub, mat, cz - 0.05, cz + bl, 0.74 if mat == MAT_MOSS else 0.80, 0.99)


def add_terracotta_urn(bm, uv, col, cx, cy, z0, r_scale: float = 1.0) -> None:
    """Sculpted Mayan terracotta brazier/bromeliad bowl urn (9-sided lathe, opaque solid shell)."""
    sub = bmesh.new()
    segs = 9
    profile = [
        (0.24 * r_scale, 0.00), (0.22 * r_scale, 0.18), (0.43 * r_scale, 0.44),
        (0.48 * r_scale, 0.58), (0.37 * r_scale, 0.60), (0.28 * r_scale, 0.44),
    ]
    rings = [[sub.verts.new((cx + math.cos((s / segs) * math.tau) * r,
                             cy + math.sin((s / segs) * math.tau) * r, z0 + dz))
              for s in range(segs)] for r, dz in profile]
    sub.faces.new(list(reversed(rings[0])))
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            sub.faces.new([r0[s], r0[sn], r1[sn], r1[s]])
    sub.faces.new(rings[-1])
    _commit_sub(bm, uv, col, sub, MAT_BLOOM, z0, z0 + 0.62, 0.76, 0.98)


def build_sanctuary(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv, col = bm.loops.layers.uv.verify(), bm.loops.layers.color.new("COLOR_0")

    # 1. BURIED 2-TIER BATTERED MEGALITHIC PLATFORM (Z = -2.00 .. +1.80 m, footprint 14.4 x 9.6 m w/ stairs)
    add_frustum(bm, uv, col, -7.20, +7.20, -4.80, +2.98, PLINTH_Z0, 0.92, MAT_STONE, ix=0.38, iy=0.32, ch=0.06, ao0=0.66, ao1=0.88)
    add_frustum(bm, uv, col, -6.92, +6.92, -4.56, +2.74, 0.86, 1.06, MAT_SUN, ch=0.035, ao0=0.80, ao1=0.95)
    add_frustum(bm, uv, col, -6.48, +6.48, -4.18, +2.44, 1.02, 1.64, MAT_DEEP, ix=0.14, iy=0.12, ch=0.04, ao0=0.72, ao1=0.88)
    add_frustum(bm, uv, col, -6.62, +6.62, -4.30, +2.54, 1.60, 1.80, MAT_SUN, ix=-0.06, iy=-0.06, ch=0.035, ao0=0.82, ao1=0.96)

    # 2. CONTINUOUS FRONT CEREMONIAL STAIRCASE + SLOPED ALFARDAS (Y = +2.50..+4.80, Z = -2.00..+1.80)
    add_ramp(bm, uv, col, -2.28, +2.28, 2.38, 4.78, PLINTH_Z0, 1.74, -1.65, MAT_STONE, ch=0.0, ao0=0.66, ao1=0.86)
    n_steps = 11
    for i in range(n_steps):
        t0, t1 = i / n_steps, (i + 1) / n_steps
        sz0, sz1 = 1.80 - t1 * (1.80 - PLINTH_Z0), 1.80 - t0 * (1.80 - PLINTH_Z0)
        sy0, sy1 = 2.48 + t0 * (4.76 - 2.48), 2.48 + t1 * (4.76 - 2.48) + 0.04
        add_frustum(bm, uv, col, -2.24, +2.24, sy0, min(4.80, sy1), max(PLINTH_Z0, sz0 - 0.14), sz1,
                    MAT_SUN if i == 0 else MAT_STONE, ch=0.0, ao0=0.70, ao1=0.92)
    for sx in (-1.0, +1.0):
        ax0, ax1 = (2.22, 2.98) if sx > 0 else (-2.98, -2.22)
        cx_a = sx * 2.60
        add_ramp(bm, uv, col, ax0, ax1, 2.25, 4.80, PLINTH_Z0, 2.32, -1.20, MAT_STONE, ch=0.04, ao0=0.68, ao1=0.92)
        add_frustum(bm, uv, col, ax0 - 0.04, ax1 + 0.04, 2.18, 2.74, 1.76, 2.42, MAT_SUN, ch=0.03, ao0=0.80, ao1=0.96)
        add_glyph_medallion(bm, uv, col, "Y", +1.0, cx_a, 2.10, 0.56, 0.42, 2.73, mat_frame=MAT_STONE, compact=True)
        # Twin carved Mayan serpent-head totem plinths flanking base of front stairs
        add_frustum(bm, uv, col, ax0 - 0.10, ax1 + 0.10, 3.60, 4.38, PLINTH_Z0, 0.78, MAT_STONE, ch=0.03, ao0=0.68, ao1=0.92)
        add_frustum(bm, uv, col, ax0 - 0.14, ax1 + 0.14, 3.56, 4.44, 0.76, 0.94, MAT_SUN, ch=0.025, ao0=0.82, ao1=0.97)
        # Carved serpent snout, recessed maw, twin fangs, brow & eye sockets facing +Y
        add_frustum(bm, uv, col, cx_a - 0.36, cx_a + 0.36, 4.28, 4.68, 0.32, 0.76, MAT_SUN, ch=0.0, ao0=0.78, ao1=0.96)
        add_frustum(bm, uv, col, cx_a - 0.28, cx_a + 0.28, 4.30, 4.60, 0.04, 0.34, MAT_SANCTUM, ch=0.0, ao0=0.64, ao1=0.72)
        for fx in (-0.17, +0.17):
            add_frustum(bm, uv, col, cx_a + fx - 0.05, cx_a + fx + 0.05, 4.50, 4.65, 0.16, 0.34, MAT_SUN, ch=0.0, ao0=0.82, ao1=0.96)
            add_frustum(bm, uv, col, cx_a + fx - 0.07, cx_a + fx + 0.07, 4.62, 4.71, 0.50, 0.64, MAT_SANCTUM, ch=0.0, ao0=0.65, ao1=0.74)
        add_frustum(bm, uv, col, cx_a - 0.42, cx_a + 0.42, 4.30, 4.72, 0.68, 0.80, MAT_DEEP, ch=0.0, ao0=0.76, ao1=0.92)
        # Warm terracotta bowl brazier / bromeliad urn crowning each totem plinth
        add_terracotta_urn(bm, uv, col, cx_a, 4.00, 0.93, r_scale=0.90)
        add_tropical_rosette(bm, uv, col, cx_a, 4.00, 1.38, n_blades=4, blade_len=0.48, blade_w=0.13, pitch_deg=44.0, seed=11 if sx < 0 else 19, mat=MAT_MOSS)
        add_tropical_rosette(bm, uv, col, cx_a, 4.00, 1.44, n_blades=4, blade_len=0.30, blade_w=0.09, pitch_deg=56.0, seed=31 if sx < 0 else 41, mat=MAT_BLOOM)

    # 3. FRONT COLONNADE: 6 TAPERED CARVED COLUMNS WITH STEPPED PLINTHS & BEVELED CAPITALS
    for cx in (-5.55, -3.55, -1.55, +1.55, +3.55, +5.55):
        add_frustum(bm, uv, col, cx - 0.52, cx + 0.52, 1.43, 2.47, 1.78, 1.96, MAT_DEEP, ch=0.0, ao0=0.72, ao1=0.90)
        add_frustum(bm, uv, col, cx - 0.44, cx + 0.44, 1.51, 2.39, 1.94, 2.18, MAT_SUN, ix=0.04, iy=0.04, ch=0.025, ao0=0.78, ao1=0.95)
        add_frustum(bm, uv, col, cx - 0.35, cx + 0.35, 1.60, 2.30, 2.14, 4.86, MAT_STONE, ix=0.06, iy=0.06, ch=0.04, ao0=0.74, ao1=0.92)
        add_frustum(bm, uv, col, cx - 0.34, cx + 0.34, 1.61, 2.29, 4.82, 4.98, MAT_DEEP, ch=0.0, ao0=0.74, ao1=0.90)
        add_frustum(bm, uv, col, cx - 0.34, cx + 0.34, 1.61, 2.29, 4.96, 5.22, MAT_STONE, ix=-0.09, iy=-0.09, ch=0.0, ao0=0.78, ao1=0.94)
        add_frustum(bm, uv, col, cx - 0.47, cx + 0.47, 1.48, 2.42, 5.20, 5.42, MAT_SUN, ch=0.025, ao0=0.82, ao1=0.97)

    # 4. RECESSED SHADOWED INNER SANCTUM CHAMBER + CORBELLED DOORWAY + REAR CARVED RELIEF BAY
    add_frustum(bm, uv, col, -5.85, -1.12, -3.78, +0.35, 1.78, 5.42, MAT_STONE, ix=0.10, iy=0.12, ch=0.04, ao0=0.70, ao1=0.88)
    add_frustum(bm, uv, col, +1.12, +5.85, -3.78, +0.35, 1.78, 5.42, MAT_STONE, ix=0.10, iy=0.12, ch=0.04, ao0=0.70, ao1=0.88)
    add_frustum(bm, uv, col, -1.30, +1.30, -3.78, -0.58, 1.78, 5.42, MAT_STONE, iy=0.10, ch=0.03, ao0=0.68, ao1=0.86)
    add_frustum(bm, uv, col, -1.14, +1.14, -0.62, -0.36, 1.80, 4.72, MAT_SANCTUM, ch=0.0, ao0=0.64, ao1=0.70)
    add_frustum(bm, uv, col, -1.32, +1.32, -0.50, +0.42, 4.54, 5.42, MAT_STONE, ch=0.03, ao0=0.74, ao1=0.90)
    for sx in (-1.0, +1.0):
        jx0, jx1 = (1.02, 1.56) if sx > 0 else (-1.56, -1.02)
        add_frustum(bm, uv, col, jx0, jx1, 0.22, 0.60, 1.78, 4.20, MAT_SUN, ch=0.025, ao0=0.78, ao1=0.92)
        cx0, cx1 = (0.82, 1.48) if sx > 0 else (-1.48, -0.82)
        add_frustum(bm, uv, col, cx0, cx1, 0.24, 0.64, 3.88, 4.22, MAT_SUN, ch=0.02, ao0=0.80, ao1=0.94)
        px0, px1 = (5.16, 5.92) if sx > 0 else (-5.92, -5.16)
        add_frustum(bm, uv, col, px0, px1, 0.20, 1.18, 1.78, 5.40, MAT_STONE, ix=0.05, ch=0.04, ao0=0.72, ao1=0.90)
        nx = sx * 3.55
        add_frustum(bm, uv, col, nx - 0.58, nx + 0.58, 0.20, 0.42, 2.38, 4.18, MAT_SANCTUM, ch=0.0, ao0=0.65, ao1=0.74)
        add_frustum(bm, uv, col, nx - 0.72, nx + 0.72, 0.22, 0.54, 4.14, 4.44, MAT_SUN, ch=0.02, ao0=0.80, ao1=0.94)
    add_frustum(bm, uv, col, -1.70, +1.70, 0.22, 0.66, 4.18, 4.48, MAT_SUN, ch=0.025, ao0=0.80, ao1=0.94)
    add_frustum(bm, uv, col, -1.48, +1.48, 0.26, 0.72, 4.46, 4.76, MAT_SUN, ch=0.025, ao0=0.82, ao1=0.95)
    # Rear (-Y) wall recessed relief bay framed with pilasters, sill, lintel & 3 carved glyph medallions
    add_frustum(bm, uv, col, -4.85, +4.85, -3.86, -3.52, 2.40, 4.75, MAT_DEEP, ch=0.0, ao0=0.70, ao1=0.86)
    add_frustum(bm, uv, col, -5.05, +5.05, -3.96, -3.56, 2.26, 2.46, MAT_SUN, ch=0.0, ao0=0.76, ao1=0.93)
    add_frustum(bm, uv, col, -5.05, +5.05, -3.98, -3.56, 4.68, 4.92, MAT_SUN, ch=0.0, ao0=0.80, ao1=0.95)
    for rx in (-4.78, -1.65, +1.65, +4.78):
        add_frustum(bm, uv, col, rx - 0.24, rx + 0.24, -3.96, -3.60, 2.44, 4.72, MAT_STONE, ch=0.0, ao0=0.74, ao1=0.90)
    for rx in (-3.22, 0.0, +3.22):
        add_glyph_medallion(bm, uv, col, "Y", -1.0, rx, 3.58, 1.48, 1.06, -3.86, mat_frame=MAT_SUN)

    # 5. DEEP OVERHANGING STEPPED ENTABLATURE + CARVED GLYPH FRIEZE + CORNICE DENTILS (Z = 5.38 .. 6.82 m)
    add_frustum(bm, uv, col, -6.58, +6.58, -4.24, +2.66, 5.38, 5.68, MAT_SUN, ix=-0.08, iy=-0.08, ch=0.04, ao0=0.82, ao1=0.96)
    add_frustum(bm, uv, col, -6.26, +6.26, -3.96, +2.38, 5.64, 6.48, MAT_DEEP, ix=0.22, iy=0.20, ch=0.04, ao0=0.74, ao1=0.90)
    # Carved Mayan frieze divider piers & recessed step-fret glyph medallions (front +Y, rear -Y, sides +-X)
    for px in (-5.76, -3.46, -1.15, +1.15, +3.46, +5.76):
        add_frustum(bm, uv, col, px - 0.22, px + 0.22, 2.18, 2.42, 5.66, 6.44, MAT_STONE, ch=0.0, ao0=0.78, ao1=0.93)
        add_frustum(bm, uv, col, px - 0.22, px + 0.22, -4.00, -3.76, 5.66, 6.44, MAT_STONE, ch=0.0, ao0=0.76, ao1=0.91)
    for fx in (-4.60, -2.30, 0.0, +2.30, +4.60):
        add_glyph_medallion(bm, uv, col, "Y", +1.0, fx, 6.02, 1.44, 0.56, 2.26, mat_frame=MAT_SUN)
        add_glyph_medallion(bm, uv, col, "Y", -1.0, fx, 6.02, 1.44, 0.56, -3.84, mat_frame=MAT_SUN)
    for sx in (-1.0, +1.0):
        for fy in (-2.05, +0.48):
            add_glyph_medallion(bm, uv, col, "X", sx, fy, 6.02, 1.56, 0.54, sx * 6.13, mat_frame=MAT_SUN, compact=True)
    # Stepped cornice dentils tucked directly beneath main frieze overhang (Z = 6.32 .. 6.47 m)
    for i in range(11):
        dx = -5.50 + i * 1.10
        add_frustum(bm, uv, col, dx - 0.14, dx + 0.14, 2.28, 2.52, 6.31, 6.46, MAT_SUN, ch=0.0, ao0=0.76, ao1=0.95)
        add_frustum(bm, uv, col, dx - 0.14, dx + 0.14, -4.10, -3.86, 6.31, 6.46, MAT_SUN, ch=0.0, ao0=0.76, ao1=0.95)
    for i in range(5):
        dy = -3.32 + i * 1.28
        for sx in (-1.0, +1.0):
            x0, x1 = (6.08, 6.34) if sx > 0 else (-6.34, -6.08)
            add_frustum(bm, uv, col, x0, x1, dy - 0.14, dy + 0.14, 6.31, 6.46, MAT_SUN, ch=0.0, ao0=0.76, ao1=0.95)
    add_frustum(bm, uv, col, -6.34, +6.34, -4.04, +2.44, 6.44, 6.82, MAT_SUN, ix=-0.46, iy=-0.38, ch=0.045, ao0=0.84, ao1=0.97)

    # 6. ICONIC PERFORATED / STEPPED MAYAN ROOF-COMB CREST (`CRESTERIA`, Z = 6.80 .. 9.20 m)
    add_frustum(bm, uv, col, -4.90, +4.90, -1.12, +0.38, 6.78, 7.26, MAT_STONE, ix=0.14, iy=0.08, ch=0.04, ao0=0.78, ao1=0.93)
    for rx in (-4.05, -2.02, 0.0, +2.02, +4.05):
        add_frustum(bm, uv, col, rx - 0.48, rx + 0.48, -0.98, +0.24, 7.22, 8.22, MAT_STONE, ix=0.07, iy=0.08, ch=0.03, ao0=0.80, ao1=0.94)
        if abs(rx) < 3.0:
            add_glyph_medallion(bm, uv, col, "Y", +1.0, rx, 7.72, 0.56, 0.52, 0.18, mat_frame=MAT_SUN, compact=True)
            add_glyph_medallion(bm, uv, col, "Y", -1.0, rx, 7.72, 0.56, 0.52, -0.92, mat_frame=MAT_SUN, compact=True)
    add_frustum(bm, uv, col, -4.55, +4.55, -1.02, +0.28, 8.16, 8.48, MAT_SUN, ix=0.16, iy=0.08, ch=0.03, ao0=0.84, ao1=0.97)
    for rx in (-2.20, 0.0, +2.20):
        add_frustum(bm, uv, col, rx - 0.46, rx + 0.46, -0.88, +0.14, 8.44, 8.94, MAT_STONE, ix=0.06, iy=0.06, ch=0.025, ao0=0.82, ao1=0.95)
    add_glyph_medallion(bm, uv, col, "Y", +1.0, 0.0, 8.68, 0.52, 0.34, 0.10, mat_frame=MAT_SUN, compact=True)
    add_glyph_medallion(bm, uv, col, "Y", -1.0, 0.0, 8.68, 0.52, 0.34, -0.84, mat_frame=MAT_SUN, compact=True)
    add_frustum(bm, uv, col, -2.65, +2.65, -0.90, +0.16, 8.88, 9.20, MAT_SUN, ix=0.45, iy=0.12, ch=0.03, ao0=0.86, ao1=0.98)

    # 7. GNARLED STRANGLER-FIG ROOTS CLASPING -X CORNER & DRAPING TO BURIED TOES (-1.65 m)
    add_strangler_root(bm, uv, col, [
        (-4.08, +0.14, 8.18, 0.14), (-4.75, +0.62, 6.94, 0.17), (-5.88, +2.15, 6.86, 0.19),
        (-6.06, +2.72, 6.62, 0.18), (-5.84, +2.38, 5.25, 0.17), (-5.50, +2.24, 3.30, 0.16),
        (-6.04, +2.56, 1.74, 0.17), (-6.26, +2.74, 0.65, 0.18), (-6.48, +2.90, -1.65, 0.19),
    ], sides=8, seed=11)
    add_strangler_root(bm, uv, col, [
        (-5.90, +2.16, 6.86, 0.14), (-6.62, +1.58, 6.56, 0.13), (-5.94, +0.86, 4.70, 0.12),
        (-5.92, +0.34, 2.55, 0.12), (-6.54, +0.20, 1.72, 0.13), (-6.86, +0.12, 0.55, 0.14),
        (-7.04, +0.04, -1.65, 0.15),
    ], sides=8, seed=23)
    add_strangler_root(bm, uv, col, [
        (-5.42, +2.42, 6.72, 0.11), (-4.38, +2.44, 6.14, 0.10), (-3.76, +2.32, 5.05, 0.095),
        (-3.46, +2.24, 3.25, 0.09), (-3.76, +2.54, 1.72, 0.10), (-3.90, +2.74, 0.65, 0.11),
        (-4.04, +2.92, -1.62, 0.12),
    ], sides=8, seed=37)
    add_strangler_root(bm, uv, col, [
        (-3.98, -0.94, 8.12, 0.12), (-5.18, -2.72, 6.88, 0.14), (-6.06, -4.22, 6.56, 0.13),
        (-5.82, -3.78, 4.10, 0.12), (-5.86, -3.78, 2.15, 0.12), (-6.34, -4.24, 1.68, 0.13),
        (-6.62, -4.52, 0.55, 0.13), (-6.78, -4.70, -1.65, 0.14),
    ], sides=8, seed=53)

    # 8. SCULPTED ORGANIC MOSS CUSHIONS & COMPACT 3D TROPICAL ROSETTES / BROMELIADS
    for idx, (mx, my, mz, rx, ry, rz, yaw) in enumerate((
        (-2.32, +0.04, 8.48, 0.68, 0.42, 0.22, 0.25),
        (+2.34, -0.44, 8.48, 0.64, 0.44, 0.21, -0.30),
        (-4.48, +0.34, 7.26, 0.78, 0.48, 0.25, 0.40),
        (-5.76, +2.06, 6.82, 1.05, 0.68, 0.30, 0.20),
        (+5.82, +2.08, 6.82, 0.92, 0.60, 0.26, -0.35),
        (+5.72, -3.62, 6.82, 1.02, 0.68, 0.29, -0.45),
        (-6.04, +2.10, 1.80, 0.92, 0.56, 0.26, 0.18),
        (+6.02, +2.08, 1.80, 0.86, 0.54, 0.24, -0.22),
        (-2.64, +3.14, 1.48, 0.54, 0.46, 0.20, 0.15),
    )):
        add_moss(bm, uv, col, mx, my, mz, rx, ry, rz, seed=13 + idx * 7, yaw=yaw)

    for idx, (bx, by, bz) in enumerate((
        (-6.06, +2.12, 1.88), (+6.02, +2.08, 1.86), (-5.72, +2.02, 6.94),
    )):
        add_tropical_rosette(bm, uv, col, bx, by, bz, n_blades=5, blade_len=0.60, blade_w=0.15, pitch_deg=38.0, seed=17 + idx * 11, mat=MAT_MOSS)
        add_tropical_rosette(bm, uv, col, bx, by, bz + 0.06, n_blades=4, blade_len=0.35, blade_w=0.095, pitch_deg=54.0, seed=29 + idx * 13, mat=MAT_BLOOM)

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0
    for m in mats:
        mesh.materials.append(m)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.split_angle, mod.use_edge_angle, mod.use_edge_sharp = math.radians(SHARP_ANGLE_DEG), True, True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def export_gltf(obj: bpy.types.Object) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    kw = dict(filepath=path, export_format="GLTF_SEPARATE", use_selection=True, export_apply=True,
              export_yup=True, export_normals=True, export_texcoords=True, export_materials="EXPORT",
              export_image_format="AUTO", export_vertex_color="ACTIVE", export_all_vertex_colors=False)
    try:
        ret = bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        ret = bpy.ops.export_scene.gltf(**kw)
    assert ret == {"FINISHED"}, f"glTF export failed: {ret}"

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    dedup, uri_to_new, old_to_new = [], {}, {}
    for oi, img in enumerate(doc.get("images", [])):
        ouri = img.get("uri", "")
        if ouri and not ouri.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, ouri)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + ouri).lower()
        chosen = next((fn for fn in ALL_TEXTURES if os.path.splitext(fn)[0].lower() in raw), None)
        assert chosen is not None, f"Unexpected exported image: {img}"
        turi = f"../textures/{chosen}"
        if turi not in uri_to_new:
            uri_to_new[turi] = len(dedup)
            dedup.append({"name": chosen, "uri": turi})
        old_to_new[oi] = uri_to_new[turi]
    doc["images"] = dedup
    for tx in doc.get("textures", []):
        if "source" in tx:
            tx["source"] = old_to_new[tx["source"]]
    ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in ext:
        ext.append("KHR_materials_specular")
    def_map = {n: t for n, _, t in MATERIAL_DEFS}
    for m in doc.get("materials", []):
        m["alphaMode"], m["doubleSided"] = "OPAQUE", False
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"], pbr["roughnessFactor"] = 0.0, 0.96
        if m.get("name") in def_map:
            t = def_map[m["name"]]
            pbr["baseColorFactor"] = list(t) if t is not None else [1.0, 1.0, 1.0, 1.0]
        m.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")
    return path


def _read_acc(doc: dict, blob: bytes, idx: int) -> list:
    acc, bv = doc["accessors"][idx], doc["bufferViews"][doc["accessors"][idx]["bufferView"]]
    off, stride = bv.get("byteOffset", 0) + acc.get("byteOffset", 0), bv.get("byteStride", 0)
    nc = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    fmt, bsz = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}[acc["componentType"]]
    step = stride or (nc * bsz)
    div = 65535.0 if acc["componentType"] == 5123 else (255.0 if acc["componentType"] == 5121 else 1.0)
    norm = acc.get("normalized", False) or (acc["componentType"] in (5121, 5123) and nc == 4)
    out = []
    for i in range(acc["count"]):
        vals = struct.unpack_from(f"<{nc}{fmt}", blob, off + i * step)
        if norm and div > 1.0:
            vals = tuple(v / div for v in vals)
        out.append(vals[0] if nc == 1 else vals)
    return out


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    mn, mx = [1e9] * 3, [-1e9] * 3
    min_c0, max_c0, total_tris, nm = 1e9, -1e9, 0, 0
    all_tris = []
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs and "COLOR_0" in attrs and "COLOR_1" not in attrs
            pos, nrm, idx = _read_acc(doc, blob, attrs["POSITION"]), _read_acc(doc, blob, attrs["NORMAL"]), _read_acc(doc, blob, prim["indices"])
            total_tris += len(idx) // 3
            for i in range(0, len(idx), 3):
                p0, p1, p2 = pos[idx[i]], pos[idx[i + 1]], pos[idx[i + 2]]
                n0, n1, n2 = nrm[idx[i]], nrm[idx[i + 1]], nrm[idx[i + 2]]
                e1, e2 = (p1[0]-p0[0], p1[1]-p0[1], p1[2]-p0[2]), (p2[0]-p0[0], p2[1]-p0[1], p2[2]-p0[2])
                fn = (e1[1]*e2[2]-e1[2]*e2[1], e1[2]*e2[0]-e1[0]*e2[2], e1[0]*e2[1]-e1[1]*e2[0])
                if fn[0]*(n0[0]+n1[0]+n2[0]) + fn[1]*(n0[1]+n1[1]+n2[1]) + fn[2]*(n0[2]+n1[2]+n2[2]) < 0.0:
                    nm += 1
                all_tris.append((p0, p1, p2))
            for p in pos:
                for k in range(3):
                    mn[k], mx[k] = min(mn[k], p[k]), max(mx[k], p[k])
            for c in _read_acc(doc, blob, attrs["COLOR_0"]):
                min_c0, max_c0 = min(min_c0, c[0], c[1], c[2]), max(max_c0, c[0], c[1], c[2])

    vkey = lambda v: (round(v[0], 4), round(v[1], 4), round(v[2], 4))
    e2t: dict = defaultdict(list)
    for ti, (p0, p1, p2) in enumerate(all_tris):
        ks = (vkey(p0), vkey(p1), vkey(p2))
        for a, b in ((ks[0], ks[1]), (ks[1], ks[2]), (ks[2], ks[0])):
            e2t[(a, b) if a < b else (b, a)].append(ti)
    seen, closed, inv, open_s = [False] * len(all_tris), 0, 0, 0
    for i in range(len(all_tris)):
        if seen[i]:
            continue
        comp, stack, seen[i] = [], [i], True
        while stack:
            cur = stack.pop()
            comp.append(cur)
            ks = (vkey(all_tris[cur][0]), vkey(all_tris[cur][1]), vkey(all_tris[cur][2]))
            for a, b in ((ks[0], ks[1]), (ks[1], ks[2]), (ks[2], ks[0])):
                for nb in e2t[(a, b) if a < b else (b, a)]:
                    if not seen[nb]:
                        seen[nb] = True
                        stack.append(nb)
        ce, vol = defaultdict(int), 0.0
        for ti in comp:
            p0, p1, p2 = all_tris[ti]
            vol += (p0[0]*(p1[1]*p2[2]-p1[2]*p2[1]) + p0[1]*(p1[2]*p2[0]-p1[0]*p2[2]) + p0[2]*(p1[0]*p2[1]-p1[1]*p2[0])) / 6.0
            ks = (vkey(p0), vkey(p1), vkey(p2))
            for a, b in ((ks[0], ks[1]), (ks[1], ks[2]), (ks[2], ks[0])):
                ce[(a, b) if a < b else (b, a)] += 1
        if all(c == 2 for c in ce.values()):
            closed += 1
            if vol <= 0.0:
                inv += 1
        else:
            open_s += 1

    assert 4800 <= total_tris <= 7200, f"Pass 2 tri budget violated: {total_tris} not in [4800, 7200]"
    assert nm == 0 and inv == 0 and open_s == 0, f"Mesh error: nm={nm} inv={inv} open={open_s}"
    assert min_c0 >= 0.30, f"COLOR_0 linear floor violated: {min_c0:.4f}"
    stats = {
        "asset_id": ASSET_ID, "pass": 2, "tris": total_tris,
        "aabb_min": [round(x, 4) for x in mn], "aabb_max": [round(x, 4) for x in mx],
        "size": [round(mx[k] - mn[k], 4) for k in range(3)],
        "height_above_zero_m": round(mx[1], 4), "buried_depth_m": round(mn[1], 4),
        "min_color0_lin": round(min_c0, 4), "max_color0_lin": round(max_c0, 4),
        "closed_shells": closed, "inverted_closed_shells": inv,
        "open_shells": open_s, "normal_mismatches": nm,
        "materials": [m.get("name", "") for m in doc.get("materials", [])],
        "textures": [im["uri"] for im in doc.get("images", [])],
    }
    os.makedirs(os.path.dirname(STATS_PATH), exist_ok=True)
    with open(STATS_PATH, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
        f.write("\n")
    return stats


def _flat_mat(name: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()
    out, bsdf = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value, bsdf.inputs["Roughness"].default_value = rgba, 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_cam(cam: bpy.types.Object, loc: tuple[float, float, float], tgt: tuple[float, float, float], lens: float) -> None:
    cam.location = Vector(loc)
    fwd = (Vector(tgt) - Vector(loc)).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    cam.data.lens, cam.data.clip_start, cam.data.clip_end = lens, 0.1, 250.0


def render_final_preview() -> tuple[str, list[float]]:
    """4-panel Cycles verification sheet (1280x800):
    TL: Front-Left 3/4 (+Y colonnade, roots, stairs, terracotta urns)
    TR: Hero close-up (carved glyph frieze, dentils, column capitals, roots, serpent urns)
    BL: Rear-Right 3/4 (-Y carved relief bay, roof-comb, moss cushions)
    BR: Downhill slope grounding check (+Y stairs & -1.65 m root toes plunging into laterite slope)
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device, scene.cycles.samples, scene.cycles.use_denoising = "CPU", 24, True
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 640, 400, 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform, scene.view_settings.look, scene.view_settings.exposure = "Standard", "None", -0.04

    world = bpy.data.worlds.new("JungleSanctuaryWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out, bg = nodes.new("ShaderNodeOutputWorld"), nodes.new("ShaderNodeBackground")
    ramp, sep, tc = nodes.new("ShaderNodeValToRGB"), nodes.new("ShaderNodeSeparateXYZ"), nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = 0.0, hex_lin_rgba(0xB4DCCB)
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = 0.55, hex_lin_rgba(0x2B748C)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.90
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_d = bpy.data.lights.new("JungleSun", type="SUN")
    sun_d.energy, sun_d.color, sun_d.angle = 3.2, (1.0, 0.96, 0.88), math.radians(1.5)
    sun_o = bpy.data.objects.new("JungleSun", sun_d)
    bpy.context.collection.objects.link(sun_o)

    fill_d = bpy.data.lights.new("JungleFill", type="SUN")
    fill_d.energy, fill_d.color = 0.95, (0.70, 0.88, 0.86)
    fill_o = bpy.data.objects.new("JungleFill", fill_d)
    bpy.context.collection.objects.link(fill_o)
    fill_o.rotation_euler = Vector((0.55, 0.50, -0.60)).normalized().to_track_quat("-Z", "Y").to_euler()

    bpy.ops.mesh.primitive_plane_add(size=100.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(_flat_mat("_JungleLoam", hex_lin_rgba(0x2F5934)))

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.0))
    slope = bpy.context.active_object
    ang_s, thick = math.radians(-16.0), 12.0
    slope.scale, slope.rotation_euler = (52.0, 52.0, thick), (ang_s, 0.0, 0.0)
    slope.location = (0.0, 1.5 - math.sin(ang_s) * thick * 0.5, -0.55 - math.cos(ang_s) * thick * 0.5)
    slope.data.materials.append(_flat_mat("_JungleLaterite", hex_lin_rgba(0x8A6044)))
    slope.hide_render = True

    cam_d = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_d)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    views = [
        ((-14.5, +19.5, 6.2), (0.0, 0.0, 4.1), 32.0, False),
        ((-10.2, +13.4, 5.6), (-2.0, +1.8, 4.4), 37.0, False),
        ((+15.0, -19.5, 6.6), (0.0, -0.6, 4.2), 32.0, False),
        ((-15.5, +19.0, 3.6), (-1.0, +0.8, 2.8), 30.0, True),
    ]
    tiles, lumas = [], []
    for idx, (loc, tgt, lens, is_slope) in enumerate(views):
        ground.hide_render, slope.hide_render = is_slope, not is_slope
        sdir = Vector((-0.52, +0.58, -0.62)) if idx == 2 else Vector((+0.52, -0.56, -0.64))
        sun_o.rotation_euler = sdir.normalized().to_track_quat("-Z", "Y").to_euler()
        _aim_cam(cam, loc, tgt, lens)
        tmp = os.path.join(PREVIEW_DIR, f"_tmp_{ASSET_ID}_{idx}.png")
        scene.render.filepath = tmp
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(tmp)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape(400, 640, 4)
        lumas.append(round(float((0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]).mean()), 4))
        tiles.append(arr)
        bpy.data.images.remove(im)
        os.remove(tmp)

    grid = np.zeros((800, 1280, 4), dtype=np.float32)
    grid[400:800, 0:640], grid[400:800, 640:1280] = tiles[0], tiles[1]
    grid[0:400, 0:640], grid[0:400, 640:1280] = tiles[2], tiles[3]
    grid[398:402, :, :3] = 0.08
    grid[:, 638:642, :3] = 0.08
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    out_img = bpy.data.images.new("Grid", width=1280, height=800, alpha=False)
    out_img.pixels.foreach_set(grid.ravel())
    out_img.filepath_raw, out_img.file_format = out_path, "PNG"
    out_img.save()
    return out_path, lumas


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = build_sanctuary(make_materials())
    stats = verify_gltf(export_gltf(obj))
    preview, lumas = render_final_preview()
    print(f"=== {ASSET_ID} PASS 2 === {json.dumps(stats)}")
    print(f"Preview: {preview} | Panel mean luminance: {lumas}")


if __name__ == "__main__":
    main()
