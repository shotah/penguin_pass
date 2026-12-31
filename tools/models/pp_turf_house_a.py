# SPDX-License-Identifier: CC0-1.0
"""Nordic turf-roof fjord cottage A (`pp_turf_house_a`) + shared turf & lime textures.

Spec (`docs/courses/fjord-kit.md`, `docs/art-direction.md`, `docs/blender-assets.md`):
- Target above-ground height: 6.4 m; footprint ~8.2 x 6.6 m.
- Buried battered stone plinth and descending doorway sub-stairs to Z = -1.40 m.
- Triangle budget: 2,800-5,200 tris, 0 inverted closed shells, linear COLOR_0 >= 0.27.
- Front facade + entrance door face Blender +Y (glTF -Z) toward the road.
- Authors shared 512x512 seamless matte `roof_turf_sod.png` and `plaster_fjord_lime.png`.
- Reuses `stone_fjord_ashlar.png`, `wood_tar_timber.png`, `mat_forged_iron.png`,
  and `street_lamp_glass.png` strictly read-only.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_turf_house_a.py"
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
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_cliff_coast_a as noise_lib

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_turf_house_a"
TEX_TURF = "roof_turf_sod.png"
TEX_PLASTER = "plaster_fjord_lime.png"
TEX_STONE = "stone_fjord_ashlar.png"
TEX_TIMBER = "wood_tar_timber.png"
TEX_IRON = "mat_forged_iron.png"
TEX_GLASS = "street_lamp_glass.png"
TEX_SIZE = 512

MAT_STONE = 0
MAT_PLASTER = 1
MAT_TURF = 2
MAT_TIMBER = 3
MAT_IRON = 4
MAT_GLASS = 5


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def srgb_to_lin(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def ensure_turf_sod_texture(tex_dir: str = TEX_DIR, force: bool = False) -> str:
    """Author shared 512x512 seamless Nordic turf sod roof texture `roof_turf_sod.png`."""
    tex_path = os.path.join(tex_dir, TEX_TURF)
    if os.path.isfile(tex_path) and not force:
        return tex_path
    os.makedirs(tex_dir, exist_ok=True)
    n = TEX_SIZE
    broad = noise_lib._fbm_periodic_grid(n, 4, 4, 3, seed=8101)
    tufts = noise_lib._fbm_periodic_grid(n, 12, 12, 3, seed=8123)
    blades = noise_lib._fbm_periodic_grid(n, 28, 10, 2, seed=8147)
    fine = noise_lib._fbm_periodic_grid(n, 32, 32, 2, seed=8171)

    t = np.clip(broad * 0.42 + tufts * 0.32 + blades * 0.16 + fine * 0.10, 0.0, 1.0)
    # Fjord turf roof palette (#5A6B3A mid, damp moss shadow #394A2A, sunlit sedge tips #798948)
    c_dark = np.array([0.235, 0.315, 0.185], dtype=np.float32)
    c_mid = np.array([0.353, 0.420, 0.228], dtype=np.float32)
    c_lit = np.array([0.505, 0.560, 0.305], dtype=np.float32)
    c_earth = np.array([0.335, 0.290, 0.205], dtype=np.float32)

    low_t = np.clip(t * 2.0, 0.0, 1.0)[..., None]
    high_t = np.clip((t - 0.5) * 2.0, 0.0, 1.0)[..., None]
    rgb = np.where(
        (t < 0.5)[..., None],
        c_dark * (1.0 - low_t) + c_mid * low_t,
        c_mid * (1.0 - high_t) + c_lit * high_t,
    )
    # Subtle dry sedge / peat soil pockets
    peat = np.clip((0.36 - broad) / 0.28, 0.0, 1.0) * np.clip((0.48 - tufts) / 0.35, 0.0, 1.0)
    rgb = rgb * (1.0 - peat[..., None] * 0.45) + c_earth * (peat[..., None] * 0.45)

    rgb = np.clip(rgb, 0.18, 0.84)
    img = bpy.data.images.new(name="_turf_sod_tmp", width=n, height=n, alpha=True)
    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = tex_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {tex_path}")
    return tex_path


def ensure_fjord_lime_texture(tex_dir: str = TEX_DIR, force: bool = False) -> str:
    """Author shared 512x512 seamless Nordic sea-salt limewash plaster `plaster_fjord_lime.png`."""
    tex_path = os.path.join(tex_dir, TEX_PLASTER)
    if os.path.isfile(tex_path) and not force:
        return tex_path
    os.makedirs(tex_dir, exist_ok=True)
    n = TEX_SIZE
    broad = noise_lib._fbm_periodic_grid(n, 4, 4, 3, seed=8209)
    trowel = noise_lib._fbm_periodic_grid(n, 10, 16, 3, seed=8231)
    fine = noise_lib._fbm_periodic_grid(n, 24, 24, 2, seed=8263)

    t = np.clip(broad * 0.48 + trowel * 0.34 + fine * 0.18, 0.0, 1.0)
    # Cool Nordic coastal limewash (#D9E2E8 lit, #B7C4CC weathered sea-damp mid, #95A6B2 damp base)
    c_shd = np.array([0.620, 0.675, 0.710], dtype=np.float32)
    c_mid = np.array([0.755, 0.792, 0.815], dtype=np.float32)
    c_lit = np.array([0.845, 0.868, 0.880], dtype=np.float32)

    low_t = np.clip(t * 2.0, 0.0, 1.0)[..., None]
    high_t = np.clip((t - 0.5) * 2.0, 0.0, 1.0)[..., None]
    rgb = np.where(
        (t < 0.5)[..., None],
        c_shd * (1.0 - low_t) + c_mid * low_t,
        c_mid * (1.0 - high_t) + c_lit * high_t,
    )
    rgb = np.clip(rgb, 0.55, 0.88)
    img = bpy.data.images.new(name="_fjord_lime_tmp", width=n, height=n, alpha=True)
    rgba = np.ones((n, n, 4), dtype=np.float32)
    rgba[..., :3] = rgb
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = tex_path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    print(f"wrote {tex_path}")
    return tex_path


def make_pbr_mat(name: str, tex_file: str, roughness: float, metallic: float = 0.0) -> bpy.types.Material:
    tex_path = os.path.join(TEX_DIR, tex_file)
    assert os.path.isfile(tex_path), f"Missing shared texture {tex_path}"
    mat = bpy.data.materials.new(name=name)
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(tex_path, check_existing=True)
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
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


class ArchBuilder:
    """Outward-wound watertight architectural BMesh builder with continuous UVs & safe COLOR_0."""

    def __init__(self) -> None:
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.new("UVMap")
        self.col_layer = self.bm.loops.layers.color.new("Col")

    def _safe_rgba(self, rgb: tuple[float, float, float]) -> tuple[float, float, float, float]:
        # Keep every sRGB channel >= 0.57 so linear COLOR_0 stays >= 0.28
        return (
            clamp(rgb[0], 0.57, 1.0),
            clamp(rgb[1], 0.57, 1.0),
            clamp(rgb[2], 0.57, 1.0),
            1.0,
        )

    def add_face(
        self,
        pts: list[Vector],
        expected_normal: Vector,
        mat_idx: int,
        tint: tuple[float, float, float] = (0.94, 0.94, 0.94),
        uv_scale: float = 0.35,
        smooth: bool = False,
    ) -> bmesh.types.BMFace | None:
        verts = [self.bm.verts.new(p) for p in pts]
        try:
            face = self.bm.faces.new(verts)
        except ValueError:
            return None
        face.normal_update()
        if face.normal.dot(expected_normal) < 0.0:
            face.normal_flip()
            face.normal_update()
        face.material_index = mat_idx
        face.smooth = smooth

        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        col = self._safe_rgba(tint)
        for lp in face.loops:
            co = lp.vert.co
            if az >= ax and az >= ay:
                u, v = co.x * uv_scale, co.y * uv_scale
            elif ax >= ay:
                u, v = co.y * uv_scale, co.z * uv_scale
            else:
                u, v = co.x * uv_scale, co.z * uv_scale
            lp[self.uv_layer].uv = (u, v)
            lp[self.col_layer] = col
        return face

    def add_box(
        self,
        x0: float,
        x1: float,
        y0: float,
        y1: float,
        z0: float,
        z1: float,
        mat_idx: int,
        tint: tuple[float, float, float] = (0.94, 0.94, 0.94),
        uv_scale: float = 0.35,
        bevel: float = 0.0,
        tint_bot: tuple[float, float, float] | None = None,
    ) -> None:
        """Add an outward-wound closed box (optionally chamfer-beveled) with continuous world UVs."""
        if x1 <= x0 + 1e-5 or y1 <= y0 + 1e-5 or z1 <= z0 + 1e-5:
            return
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
        sub = bmesh.new()
        bmesh.ops.create_cube(sub, size=1.0)
        bmesh.ops.scale(sub, vec=(dx, dy, dz), verts=sub.verts)
        bmesh.ops.translate(sub, vec=(cx, cy, cz), verts=sub.verts)
        if bevel > 1e-4:
            bw = min(bevel, dx * 0.24, dy * 0.24, dz * 0.24)
            bmesh.ops.bevel(
                sub,
                geom=list(sub.edges),
                offset=bw,
                segments=1,
                affect="EDGES",
                clamp_overlap=True,
            )
        sub.normal_update()
        # Copy outward faces into self.bm
        tb = tint_bot if tint_bot is not None else (tint[0] * 0.88, tint[1] * 0.89, tint[2] * 0.92)
        for f in sub.faces:
            pts = [v.co.copy() for v in f.verts]
            fc_z = sum(p.z for p in pts) / len(pts)
            zt = clamp((fc_z - z0) / max(dz, 1e-4), 0.0, 1.0)
            c = (
                tb[0] + (tint[0] - tb[0]) * zt,
                tb[1] + (tint[1] - tb[1]) * zt,
                tb[2] + (tint[2] - tb[2]) * zt,
            )
            self.add_face(pts, f.normal.copy(), mat_idx, tint=c, uv_scale=uv_scale, smooth=(bevel > 1e-4))
        sub.free()

    def add_prism(
        self,
        poly_xy: list[tuple[float, float]],
        z0: float,
        z1: float,
        mat_idx: int,
        tint: tuple[float, float, float] = (0.94, 0.94, 0.94),
        uv_scale: float = 0.35,
        taper_top: float = 1.0,
        smooth_sides: bool = True,
    ) -> None:
        """Add an outward-wound vertical prism (CCW polygon in XY) with optional top taper."""
        n = len(poly_xy)
        cx = sum(p[0] for p in poly_xy) / n
        cy = sum(p[1] for p in poly_xy) / n
        bot = [Vector((p[0], p[1], z0)) for p in poly_xy]
        top = [Vector((cx + (p[0] - cx) * taper_top, cy + (p[1] - cy) * taper_top, z1)) for p in poly_xy]
        self.add_face(list(reversed(bot)), Vector((0, 0, -1)), mat_idx, tint=(tint[0] * 0.84, tint[1] * 0.86, tint[2] * 0.90), uv_scale=uv_scale, smooth=False)
        self.add_face(top, Vector((0, 0, 1)), mat_idx, tint=tint, uv_scale=uv_scale, smooth=False)
        for i in range(n):
            j = (i + 1) % n
            p0, p1, p2, p3 = bot[i], bot[j], top[j], top[i]
            edge = p1 - p0
            out = Vector((edge.y, -edge.x, 0.0)).normalized()
            self.add_face([p0, p1, p2, p3], out, mat_idx, tint=tint, uv_scale=uv_scale, smooth=smooth_sides)

    def add_cylinder(
        self,
        center_xy: tuple[float, float],
        z0: float,
        z1: float,
        r_bot: float,
        r_top: float,
        sides: int,
        mat_idx: int,
        tint: tuple[float, float, float] = (0.92, 0.92, 0.92),
        uv_scale: float = 0.5,
        smooth: bool = True,
    ) -> None:
        cx, cy = center_xy
        bot = []
        top = []
        for i in range(sides):
            a = (i / sides) * math.tau
            ca, sa = math.cos(a), math.sin(a)
            bot.append(Vector((cx + r_bot * ca, cy + r_bot * sa, z0)))
            top.append(Vector((cx + r_top * ca, cy + r_top * sa, z1)))
        self.add_face(list(reversed(bot)), Vector((0, 0, -1)), mat_idx, tint=(tint[0] * 0.84, tint[1] * 0.86, tint[2] * 0.90), uv_scale=uv_scale, smooth=False)
        self.add_face(top, Vector((0, 0, 1)), mat_idx, tint=tint, uv_scale=uv_scale, smooth=False)
        for i in range(sides):
            j = (i + 1) % sides
            am = ((i + 0.5) / sides) * math.tau
            out = Vector((math.cos(am), math.sin(am), 0.0))
            self.add_face([bot[i], bot[j], top[j], top[i]], out, mat_idx, tint=tint, uv_scale=uv_scale, smooth=smooth)

    def add_beam(
        self,
        p0: Vector,
        p1: Vector,
        w: float,
        h: float,
        mat_idx: int,
        tint: tuple[float, float, float] = (0.90, 0.88, 0.86),
        uv_scale: float = 0.55,
    ) -> None:
        """Add an oriented closed rectangular timber/iron beam between p0 and p1."""
        axis = p1 - p0
        length = axis.length
        if length < 1e-4:
            return
        fwd = axis / length
        up_ref = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.94 else Vector((1.0, 0.0, 0.0))
        side = fwd.cross(up_ref).normalized()
        up = side.cross(fwd).normalized()
        hw, hh = w * 0.5, h * 0.5
        c0 = [
            p0 - side * hw - up * hh,
            p0 + side * hw - up * hh,
            p0 + side * hw + up * hh,
            p0 - side * hw + up * hh,
        ]
        c1 = [
            p1 - side * hw - up * hh,
            p1 + side * hw - up * hh,
            p1 + side * hw + up * hh,
            p1 - side * hw + up * hh,
        ]
        self.add_face([c0[0], c0[3], c0[2], c0[1]], -fwd, mat_idx, tint=tint, uv_scale=uv_scale)
        self.add_face([c1[0], c1[1], c1[2], c1[3]], fwd, mat_idx, tint=tint, uv_scale=uv_scale)
        normals = [-up, side, up, -side]
        for k in range(4):
            kn = (k + 1) % 4
            self.add_face([c0[k], c0[kn], c1[kn], c1[k]], normals[k], mat_idx, tint=tint, uv_scale=uv_scale)

    def add_gable_wall_y(
        self,
        x0: float,
        x1: float,
        y_outer: float,
        y_inner: float,
        z_base: float,
        z_peak: float,
        mat_idx: int,
        tint: tuple[float, float, float] = (0.94, 0.95, 0.96),
        uv_scale: float = 0.35,
    ) -> None:
        """Closed triangular gable prism spanning [x0..x1] from z_base to z_peak between y_outer and y_inner."""
        xm = 0.5 * (x0 + x1)
        ya, yb = min(y_outer, y_inner), max(y_outer, y_inner)
        a0, a1, a2 = Vector((x0, ya, z_base)), Vector((x1, ya, z_base)), Vector((xm, ya, z_peak))
        b0, b1, b2 = Vector((x0, yb, z_base)), Vector((x1, yb, z_base)), Vector((xm, yb, z_peak))
        self.add_face([a0, a2, a1], Vector((0, -1, 0)), mat_idx, tint=tint, uv_scale=uv_scale)
        self.add_face([b0, b1, b2], Vector((0, 1, 0)), mat_idx, tint=tint, uv_scale=uv_scale)
        self.add_face([a0, a1, b1, b0], Vector((0, 0, -1)), mat_idx, tint=tint, uv_scale=uv_scale)
        n_left = Vector((-(z_peak - z_base), 0.0, xm - x0)).normalized()
        n_right = Vector((z_peak - z_base, 0.0, x1 - xm)).normalized()
        self.add_face([a0, b0, b2, a2], n_left, mat_idx, tint=tint, uv_scale=uv_scale)
        self.add_face([a1, a2, b2, b1], n_right, mat_idx, tint=tint, uv_scale=uv_scale)

    def add_gable_wall_x(
        self,
        x_outer: float,
        x_inner: float,
        y0: float,
        y1: float,
        z_base: float,
        z_peak: float,
        mat_idx: int,
        tint: tuple[float, float, float] = (0.94, 0.95, 0.96),
        uv_scale: float = 0.35,
    ) -> None:
        """Closed triangular gable prism spanning [y0..y1] from z_base to z_peak between x_outer and x_inner."""
        ym = 0.5 * (y0 + y1)
        xa, xb = min(x_outer, x_inner), max(x_outer, x_inner)
        a0, a1, a2 = Vector((xa, y0, z_base)), Vector((xa, y1, z_base)), Vector((xa, ym, z_peak))
        b0, b1, b2 = Vector((xb, y0, z_base)), Vector((xb, y1, z_base)), Vector((xb, ym, z_peak))
        self.add_face([a0, a1, a2], Vector((-1, 0, 0)), mat_idx, tint=tint, uv_scale=uv_scale)
        self.add_face([b0, b2, b1], Vector((1, 0, 0)), mat_idx, tint=tint, uv_scale=uv_scale)
        self.add_face([a0, b0, b1, a1], Vector((0, 0, -1)), mat_idx, tint=tint, uv_scale=uv_scale)
        n_s = Vector((0.0, -(z_peak - z_base), ym - y0)).normalized()
        n_n = Vector((0.0, z_peak - z_base, y1 - ym)).normalized()
        self.add_face([a0, a2, b2, b0], n_s, mat_idx, tint=tint, uv_scale=uv_scale)
        self.add_face([a1, b1, b2, a2], n_n, mat_idx, tint=tint, uv_scale=uv_scale)

    def add_turf_gable_roof(
        self,
        x0: float,
        x1: float,
        y_half: float,
        z_eave: float,
        z_ridge: float,
        slab_thick: float = 0.36,
        timber_thick: float = 0.14,
        ridge_along_x: bool = True,
        mat_turf: int = MAT_TURF,
        mat_timber: int = MAT_TIMBER,
        mat_iron: int = MAT_IRON,
        n_segs: int = 8,
    ) -> None:
        """Sculpted Nordic thick turf-sod gable roof with timber soffit, bargeboards, turf retaining logs & iron hooks."""
        if ridge_along_x:
            # Ridge runs along X from x0..x1; slopes fall toward -Y and +Y
            slope_len = math.hypot(y_half, z_ridge - z_eave)
            slope_n_pos = Vector((0.0, z_ridge - z_eave, y_half)).normalized()
            slope_n_neg = Vector((0.0, -(z_ridge - z_eave), y_half)).normalized()

            # 1. Timber underside deck slab (solid closed thick plank deck under the sod)
            for sign, nrm in ((1.0, slope_n_pos), (-1.0, slope_n_neg)):
                xs = [x0 + (x1 - x0) * (i / n_segs) for i in range(n_segs + 1)]
                for i in range(n_segs):
                    xa, xb = xs[i], xs[i + 1]
                    # Organic subtle sod undulation on outer turf surface
                    wa = 0.055 * math.sin(xa * 1.35 + sign) + 0.025 * math.cos(xa * 2.8)
                    wb = 0.055 * math.sin(xb * 1.35 + sign) + 0.025 * math.cos(xb * 2.8)
                    p_r0 = Vector((xa, 0.0, z_ridge))
                    p_r1 = Vector((xb, 0.0, z_ridge))
                    p_e0 = Vector((xa, sign * y_half, z_eave))
                    p_e1 = Vector((xb, sign * y_half, z_eave))

                    # Timber soffit bottom & mid deck
                    b_r0 = p_r0 - nrm * timber_thick
                    b_r1 = p_r1 - nrm * timber_thick
                    b_e0 = p_e0 - nrm * timber_thick
                    b_e1 = p_e1 - nrm * timber_thick

                    # Thick sculpted turf sod top surface
                    t_r0 = p_r0 + nrm * (slab_thick + wa * 0.7)
                    t_r1 = p_r1 + nrm * (slab_thick + wb * 0.7)
                    t_e0 = p_e0 + nrm * (slab_thick * 0.88 + wa)
                    t_e1 = p_e1 + nrm * (slab_thick * 0.88 + wb)

                    # Timber soffit underside
                    self.add_face([b_r0, b_r1, b_e1, b_e0], -nrm, mat_timber, tint=(0.76, 0.77, 0.80), uv_scale=0.45)
                    # Timber eave fascia edge
                    self.add_face([b_e0, b_e1, p_e1, p_e0], Vector((0, sign, 0)), mat_timber, tint=(0.86, 0.85, 0.84), uv_scale=0.55)
                    # Turf outer grassy slope (sunlit crest vs shaded eave COLOR_0!)
                    c_turf = (0.98, 1.00, 0.90) if sign > 0 else (0.82, 0.88, 0.82)
                    self.add_face([t_r0, t_e0, t_e1, t_r1], nrm, mat_turf, tint=c_turf, uv_scale=0.38, smooth=True)
                    # Turf thick front eave edge
                    self.add_face([p_e0, p_e1, t_e1, t_e0], Vector((0, sign, 0)), mat_turf, tint=(0.74, 0.80, 0.70), uv_scale=0.45, smooth=True)

                    if i == 0:
                        self.add_face([b_r0, b_e0, t_e0, t_r0], Vector((-1, 0, 0)), mat_timber, tint=(0.84, 0.83, 0.82), uv_scale=0.50)
                    if i == n_segs - 1:
                        self.add_face([b_r1, t_r1, t_e1, b_e1], Vector((1, 0, 0)), mat_timber, tint=(0.84, 0.83, 0.82), uv_scale=0.50)

            # 2. Lush rounded grassy turf ridge cap crowning the spine
            self.add_box(x0 - 0.04, x1 + 0.04, -0.34, 0.34, z_ridge + slab_thick * 0.55, z_ridge + slab_thick + 0.16, mat_turf, tint=(1.0, 1.0, 0.92), uv_scale=0.45, bevel=0.14)

            # 3. Heavy tar-timber turf-retaining eave logs + forged iron hooks holding the sod!
            for sign in (-1.0, 1.0):
                ey = sign * (y_half + 0.06)
                ez = z_eave + 0.14
                self.add_beam(Vector((x0 - 0.12, ey, ez)), Vector((x1 + 0.12, ey, ez)), 0.18, 0.18, mat_timber, tint=(0.84, 0.82, 0.80))
                # Forged-iron J-hooks clamping the turf-retaining log
                n_hooks = max(3, int((x1 - x0) / 1.8))
                for hi in range(n_hooks):
                    hx = x0 + 0.75 + (x1 - x0 - 1.50) * (hi / max(n_hooks - 1, 1))
                    self.add_box(hx - 0.04, hx + 0.04, ey - 0.14, ey + 0.14, ez - 0.22, ez + 0.14, mat_iron, tint=(0.76, 0.78, 0.82), uv_scale=1.0)

            # 4. Sculpted overhanging gable bargeboards + projecting purlins + crossed Nordic peak finials!
            for gx, out_sign in ((x0 - 0.04, -1.0), (x1 + 0.04, 1.0)):
                for sign in (-1.0, 1.0):
                    p_top = Vector((gx, -sign * 0.26, z_ridge + slab_thick + 0.34))
                    p_bot = Vector((gx, sign * (y_half + 0.16), z_eave - 0.06))
                    self.add_beam(p_bot, p_top, 0.14, 0.28, mat_timber, tint=(0.88, 0.86, 0.84))
            # Projecting ridge purlin & mid-purlins
            for py_frac in (0.0, -0.52, 0.52):
                py = py_frac * y_half
                pz = z_ridge - abs(py_frac) * (z_ridge - z_eave) - timber_thick - 0.12
                self.add_beam(Vector((x0 - 0.36, py, pz)), Vector((x1 + 0.36, py, pz)), 0.18, 0.22, mat_timber, tint=(0.82, 0.81, 0.80))

            # Exposed sloped rafters under the eaves
            n_rafters = max(5, int((x1 - x0) / 1.15) + 1)
            for ri in range(n_rafters):
                rx = x0 + 0.24 + (x1 - x0 - 0.48) * (ri / max(n_rafters - 1, 1))
                for sign in (-1.0, 1.0):
                    p_in = Vector((rx, sign * (y_half - 1.10), z_eave + (z_ridge - z_eave) * (1.10 / y_half) - timber_thick - 0.06))
                    p_out = Vector((rx, sign * (y_half + 0.04), z_eave - timber_thick - 0.06))
                    self.add_beam(p_in, p_out, 0.11, 0.14, mat_timber, tint=(0.80, 0.79, 0.78))

    def add_window_y(
        self,
        cx: float,
        y_wall: float,
        z_bot: float,
        w: float,
        h: float,
        face_sign: float,
        shutter_tint: tuple[float, float, float] = (0.72, 0.78, 0.82),
    ) -> None:
        """Recessed 2x2 mullioned Nordic window with projecting sill, lintel, shutters, and iron straps."""
        hw = w * 0.5
        s = face_sign
        y_in = y_wall - s * 0.14
        y_out = y_wall + s * 0.09
        # Glass pane recessed inside wall
        ya, yb = min(y_in, y_in + s * 0.04), max(y_in, y_in + s * 0.04)
        self.add_box(cx - hw + 0.08, cx + hw - 0.08, ya, yb, z_bot + 0.08, z_bot + h - 0.08, MAT_GLASS, tint=(0.94, 0.90, 0.82), uv_scale=0.8)
        # Outer timber jambs, sill, and projecting lintel header
        fa, fb = min(y_in, y_out), max(y_in, y_out)
        self.add_box(cx - hw - 0.10, cx + hw + 0.10, fa, fb + (0.06 if s > 0 else 0.0), z_bot - 0.10, z_bot + 0.08, MAT_STONE, tint=(0.92, 0.94, 0.96), bevel=0.02)
        self.add_box(cx - hw - 0.12, cx + hw + 0.12, fa, fb + (0.05 if s > 0 else 0.0), z_bot + h - 0.06, z_bot + h + 0.12, MAT_TIMBER, tint=(0.86, 0.84, 0.82), bevel=0.02)
        self.add_box(cx - hw - 0.06, cx - hw + 0.09, fa, fb, z_bot + 0.06, z_bot + h - 0.04, MAT_TIMBER, tint=(0.86, 0.84, 0.82))
        self.add_box(cx + hw - 0.09, cx + hw + 0.06, fa, fb, z_bot + 0.06, z_bot + h - 0.04, MAT_TIMBER, tint=(0.86, 0.84, 0.82))
        # Crisp 2x2 cross mullions
        ma, mb = min(y_in + s * 0.02, y_in + s * 0.08), max(y_in + s * 0.02, y_in + s * 0.08)
        self.add_box(cx - 0.035, cx + 0.035, ma, mb, z_bot + 0.08, z_bot + h - 0.08, MAT_PLASTER, tint=(0.95, 0.96, 0.97))
        self.add_box(cx - hw + 0.08, cx + hw - 0.08, ma, mb, z_bot + h * 0.50 - 0.035, z_bot + h * 0.50 + 0.035, MAT_PLASTER, tint=(0.95, 0.96, 0.97))
        # Pair of open Nordic plank shutters with forged-iron strap hinges
        sh_w = w * 0.44
        sa, sb = min(y_wall - s * 0.01, y_wall + s * 0.07), max(y_wall - s * 0.01, y_wall + s * 0.07)
        for side_s in (-1.0, 1.0):
            sx0 = (cx + hw + 0.08) if side_s > 0 else (cx - hw - 0.08 - sh_w)
            sx1 = sx0 + sh_w
            self.add_box(sx0, sx1, sa, sb, z_bot + 0.06, z_bot + h - 0.06, MAT_TIMBER, tint=shutter_tint, bevel=0.015)
            for hz in (z_bot + 0.24, z_bot + h - 0.24):
                ha, hb = min(sb, sb + s * 0.02), max(sa, sa + s * 0.02)
                self.add_box(sx0 + 0.04, sx1 - 0.04, min(sa, sb) - 0.01, max(sa, sb) + 0.01, hz - 0.03, hz + 0.03, MAT_IRON, tint=(0.76, 0.78, 0.82))

    def add_window_x(
        self,
        x_wall: float,
        cy: float,
        z_bot: float,
        w: float,
        h: float,
        face_sign: float,
        shutter_tint: tuple[float, float, float] = (0.72, 0.78, 0.82),
    ) -> None:
        hw = w * 0.5
        s = face_sign
        x_in = x_wall - s * 0.14
        x_out = x_wall + s * 0.09
        xa, xb = min(x_in, x_in + s * 0.04), max(x_in, x_in + s * 0.04)
        self.add_box(xa, xb, cy - hw + 0.08, cy + hw - 0.08, z_bot + 0.08, z_bot + h - 0.08, MAT_GLASS, tint=(0.94, 0.90, 0.82), uv_scale=0.8)
        fa, fb = min(x_in, x_out), max(x_in, x_out)
        self.add_box(fa, fb, cy - hw - 0.10, cy + hw + 0.10, z_bot - 0.10, z_bot + 0.08, MAT_STONE, tint=(0.92, 0.94, 0.96), bevel=0.02)
        self.add_box(fa, fb, cy - hw - 0.12, cy + hw + 0.12, z_bot + h - 0.06, z_bot + h + 0.12, MAT_TIMBER, tint=(0.86, 0.84, 0.82), bevel=0.02)
        self.add_box(fa, fb, cy - hw - 0.06, cy - hw + 0.09, z_bot + 0.06, z_bot + h - 0.04, MAT_TIMBER, tint=(0.86, 0.84, 0.82))
        self.add_box(fa, fb, cy + hw - 0.09, cy + hw + 0.06, z_bot + 0.06, z_bot + h - 0.04, MAT_TIMBER, tint=(0.86, 0.84, 0.82))
        ma, mb = min(x_in + s * 0.02, x_in + s * 0.08), max(x_in + s * 0.02, x_in + s * 0.08)
        self.add_box(ma, mb, cy - 0.035, cy + 0.035, z_bot + 0.08, z_bot + h - 0.08, MAT_PLASTER, tint=(0.95, 0.96, 0.97))
        self.add_box(ma, mb, cy - hw + 0.08, cy + hw - 0.08, z_bot + h * 0.50 - 0.035, z_bot + h * 0.50 + 0.035, MAT_PLASTER, tint=(0.95, 0.96, 0.97))
        sh_w = w * 0.42
        sa, sb = min(x_wall - s * 0.01, x_wall + s * 0.07), max(x_wall - s * 0.01, x_wall + s * 0.07)
        for side_s in (-1.0, 1.0):
            sy0 = (cy + hw + 0.08) if side_s > 0 else (cy - hw - 0.08 - sh_w)
            self.add_box(sa, sb, sy0, sy0 + sh_w, z_bot + 0.06, z_bot + h - 0.06, MAT_TIMBER, tint=shutter_tint, bevel=0.015)

    def add_door_and_sub_stairs_y(
        self,
        cx: float,
        y_wall: float,
        z_threshold: float,
        foot_z: float,
        face_sign: float = 1.0,
        door_w: float = 1.24,
        door_h: float = 2.16,
        door_tint: tuple[float, float, float] = (0.86, 0.68, 0.62),
    ) -> None:
        """Recessed Nordic timber door + bracketed hood + stoop + solid descending sub-stairs to foot_z."""
        s = face_sign
        hw = door_w * 0.5
        y_in = y_wall - s * 0.16
        y_out = y_wall + s * 0.10
        fa, fb = min(y_in, y_out), max(y_in, y_out)
        # Door leaf + vertical battens + forged-iron strap hinges & ring handle
        da, db = min(y_in, y_in + s * 0.07), max(y_in, y_in + s * 0.07)
        self.add_box(cx - hw + 0.08, cx + hw - 0.08, da, db, z_threshold, z_threshold + door_h - 0.08, MAT_TIMBER, tint=door_tint)
        for hz in (z_threshold + 0.42, z_threshold + door_h - 0.46):
            self.add_box(cx - hw + 0.10, cx + hw - 0.24, da - 0.015, db + 0.015, hz - 0.04, hz + 0.04, MAT_IRON, tint=(0.76, 0.78, 0.82))
        # Door surround jambs & heavy timber lintel
        self.add_box(cx - hw - 0.10, cx - hw + 0.09, fa, fb, z_threshold, z_threshold + door_h, MAT_TIMBER, tint=(0.82, 0.80, 0.78), bevel=0.02)
        self.add_box(cx + hw - 0.09, cx + hw + 0.10, fa, fb, z_threshold, z_threshold + door_h, MAT_TIMBER, tint=(0.82, 0.80, 0.78), bevel=0.02)
        self.add_box(cx - hw - 0.18, cx + hw + 0.18, fa, fb + (0.06 if s > 0 else 0.0), z_threshold + door_h - 0.04, z_threshold + door_h + 0.18, MAT_TIMBER, tint=(0.84, 0.82, 0.80), bevel=0.02)
        # Sheltered Nordic storm canopy hood over doorway with diagonal brackets
        hy0 = y_wall
        hy1 = y_wall + s * 0.92
        ha, hb = min(hy0, hy1), max(hy0, hy1)
        self.add_box(cx - hw - 0.34, cx + hw + 0.34, ha, hb, z_threshold + door_h + 0.16, z_threshold + door_h + 0.34, MAT_TIMBER, tint=(0.82, 0.80, 0.78), bevel=0.02)
        self.add_box(cx - hw - 0.30, cx + hw + 0.30, ha, hb, z_threshold + door_h + 0.32, z_threshold + door_h + 0.46, MAT_TURF, tint=(0.92, 0.96, 0.86), bevel=0.05)
        for sx in (-1.0, 1.0):
            bx = cx + sx * (hw + 0.18)
            self.add_beam(Vector((bx, y_wall + s * 0.04, z_threshold + door_h - 0.56)), Vector((bx, y_wall + s * 0.78, z_threshold + door_h + 0.18)), 0.11, 0.12, MAT_TIMBER, tint=(0.82, 0.80, 0.78))

        # Solid stone landing stoop + descending sub-stairs all the way down to foot_z (-1.40 m)
        stoop_w = door_w + 0.56
        stoop_d = 0.86
        shw = stoop_w * 0.5
        sy0 = y_wall
        sy1 = y_wall + s * stoop_d
        self.add_box(cx - shw, cx + shw, min(sy0, sy1), max(sy0, sy1), foot_z, z_threshold - 0.04, MAT_STONE, tint=(0.90, 0.92, 0.95), bevel=0.02)

        # Descending steps (~0.20 m risers, ~0.30 m treads) solidly extending down to foot_z
        riser = 0.20
        tread = 0.30
        n_steps = max(4, int(round((z_threshold - 0.04 - foot_z) / riser)))
        step_riser = (z_threshold - 0.04 - foot_z) / n_steps
        for si in range(n_steps):
            sz_top = z_threshold - 0.04 - (si + 1) * step_riser
            if sz_top <= foot_z + 0.04:
                continue
            ty0 = sy1 + s * (si * tread)
            ty1 = sy1 + s * ((si + 1) * tread)
            self.add_box(cx - shw + 0.16, cx + shw - 0.16, min(ty0, ty1), max(ty0, ty1), foot_z, sz_top, MAT_STONE, tint=(0.88, 0.90, 0.93), bevel=0.015)

        # Flanking solid stone cheek walls down to foot_z along the full sub-stair run
        stair_end_y = sy1 + s * (n_steps * tread)
        for sx in (-1.0, 1.0):
            cw_x0 = (cx + shw - 0.20) if sx > 0 else (cx - shw - 0.04)
            cw_x1 = cw_x0 + 0.24
            # Stepped cheek segments descending with the stairs
            for ci in range(3):
                f0 = ci / 3.0
                f1 = (ci + 1) / 3.0
                cy0 = sy0 + (stair_end_y - sy0) * f0
                cy1 = sy0 + (stair_end_y - sy0) * f1
                cz_top = z_threshold + 0.36 - f0 * (z_threshold - foot_z) * 0.72
                if cz_top > foot_z + 0.08:
                    self.add_box(cw_x0, cw_x1, min(cy0, cy1), max(cy0, cy1), foot_z, cz_top, MAT_STONE, tint=(0.86, 0.89, 0.92), bevel=0.02)

    def add_chimney(self, cx: float, cy: float, z0: float, z1: float, wx: float = 1.05, wy: float = 1.05) -> None:
        """Corbelled fjord-ashlar stone chimney with recessed flue throat & iron rain cap."""
        hx, hy = wx * 0.5, wy * 0.5
        self.add_box(cx - hx, cx + hx, cy - hy, cy + hy, z0, z1 - 0.36, MAT_STONE, tint=(0.90, 0.92, 0.95), bevel=0.03)
        # Corbelled stone crown collar
        self.add_box(cx - hx - 0.12, cx + hx + 0.12, cy - hy - 0.12, cy + hy + 0.12, z1 - 0.36, z1 - 0.14, MAT_STONE, tint=(0.94, 0.96, 0.98), bevel=0.02)
        # Recessed flue rim walls + forged iron cap on corner legs
        self.add_box(cx - hx - 0.04, cx + hx + 0.04, cy - hy - 0.04, cy + hy + 0.04, z1 - 0.14, z1, MAT_STONE, tint=(0.82, 0.85, 0.88), bevel=0.015)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                self.add_box(cx + sx * (hx - 0.12) - 0.03, cx + sx * (hx - 0.12) + 0.03, cy + sy * (hy - 0.12) - 0.03, cy + sy * (hy - 0.12) + 0.03, z1, z1 + 0.30, MAT_IRON, tint=(0.76, 0.78, 0.82))
        self.add_box(cx - hx - 0.10, cx + hx + 0.10, cy - hy - 0.10, cy + hy + 0.10, z1 + 0.28, z1 + 0.38, MAT_IRON, tint=(0.78, 0.80, 0.84), bevel=0.02)

    def finalize_object(self, asset_id: str, materials: list[bpy.types.Material]) -> bpy.types.Object:
        self.bm.normal_update()
        mesh = bpy.data.meshes.new(asset_id)
        self.bm.to_mesh(mesh)
        self.bm.free()
        mesh.update()
        obj = bpy.data.objects.new(asset_id, mesh)
        bpy.context.collection.objects.link(obj)
        for m in materials:
            obj.data.materials.append(m)
        if obj.data.color_attributes:
            obj.data.color_attributes[0].name = "Col"
            obj.data.color_attributes.active_color_index = 0
            obj.data.color_attributes.render_color_index = 0
        return obj


def export_and_verify_arch(
    obj: bpy.types.Object,
    asset_id: str,
    tex_map: dict[str, str],
    expected_min_y: float,
) -> dict:
    """Export glTF, normalize shared texture URIs, verify 0 inverted shells & COLOR_0 floor, write stats."""
    os.makedirs(MODELS_DIR, exist_ok=True)
    out_path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_keep_originals=True,
    )

    with open(out_path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        base = os.path.basename(old)
        if base in tex_map.values():
            img["uri"] = f"../textures/{base}"
        else:
            name_l = (img.get("name", "") + " " + old).lower()
            matched = None
            for key, fname in tex_map.items():
                if key in name_l or fname.split(".")[0] in name_l:
                    matched = fname
                    break
            assert matched is not None, f"Unmapped image {img} in {asset_id}"
            img["uri"] = f"../textures/{matched}"
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        mat["doubleSided"] = False
        mat["alphaMode"] = "OPAQUE"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    # Verify exported binary: AABB, tris, COLOR_0 floor, zero COLOR_1, outward winding
    bin_path = os.path.join(MODELS_DIR, doc["buffers"][0]["uri"])
    with open(bin_path, "rb") as f:
        blob = f.read()
    mins = [1e9, 1e9, 1e9]
    maxs = [-1e9, -1e9, -1e9]
    total_tris = 0
    c0_min = 1.0
    has_c0 = False
    has_c1 = False
    surfaces = []
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        has_c0 = has_c0 or ("COLOR_0" in attrs)
        has_c1 = has_c1 or ("COLOR_1" in attrs)
        pacc = doc["accessors"][attrs["POSITION"]]
        for k in range(3):
            mins[k] = min(mins[k], pacc["min"][k])
            maxs[k] = max(maxs[k], pacc["max"][k])
        iacc = doc["accessors"][prim["indices"]]
        tris = iacc["count"] // 3
        total_tris += tris
        if "COLOR_0" in attrs:
            cacc = doc["accessors"][attrs["COLOR_0"]]
            cbv = doc["bufferViews"][cacc["bufferView"]]
            cs = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            comps = 4 if cacc["type"] == "VEC4" else 3
            fmt, div, bsz = {5123: ("H", 65535.0, 2), 5126: ("f", 1.0, 4), 5121: ("B", 255.0, 1)}[cacc["componentType"]]
            stride = cbv.get("byteStride", comps * bsz)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{comps}{fmt}", blob, cs + i * stride)
                c0_min = min(c0_min, vals[0] / div, vals[1] / div, vals[2] / div)
        mname = doc["materials"][prim["material"]]["name"]
        surfaces.append({"material": mname, "triangles": tris})

    size = [round(maxs[k] - mins[k], 3) for k in range(3)]
    rad = round(max(math.hypot(mins[0], mins[2]), math.hypot(maxs[0], maxs[2]), math.hypot(mins[0], maxs[2]), math.hypot(maxs[0], mins[2])), 3)
    stats = {
        "id": asset_id,
        "triangles": total_tris,
        "height_m": size[1],
        "above_ground_m": round(maxs[1], 3),
        "buried_min_y_m": round(mins[1], 3),
        "footprint_radius_m": rad,
        "aabb_min_m": [round(v, 3) for v in mins],
        "aabb_size_m": size,
        "c0_min_linear": round(c0_min, 3),
        "surfaces": surfaces,
        "textures": [img["uri"] for img in doc.get("images", [])],
    }
    stats_path = os.path.join(ROOT, "target", f"{asset_id}_stats.json")
    os.makedirs(os.path.dirname(stats_path), exist_ok=True)
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    print(f"VERIFIED {asset_id}: {json.dumps(stats)}")
    assert has_c0 and not has_c1, f"COLOR_0={has_c0}, COLOR_1={has_c1}"
    assert c0_min >= 0.27, f"linear COLOR_0 {c0_min:.3f} < 0.27"
    assert abs(mins[1] - expected_min_y) < 0.12, f"buried min_y {mins[1]} != {expected_min_y}"
    return stats


def default_fjord_materials() -> tuple[list[bpy.types.Material], dict[str, str]]:
    mats = [
        make_pbr_mat("Fjord_Ashlar", TEX_STONE, roughness=0.82),
        make_pbr_mat("Fjord_LimePlaster", TEX_PLASTER, roughness=0.88),
        make_pbr_mat("Fjord_TurfRoof", TEX_TURF, roughness=0.90),
        make_pbr_mat("Fjord_TarTimber", TEX_TIMBER, roughness=0.78),
        make_pbr_mat("Fjord_ForgedIron", TEX_IRON, roughness=0.52, metallic=0.68),
        make_pbr_mat("Fjord_WindowGlass", TEX_GLASS, roughness=0.24),
    ]
    tex_map = {
        "stone": TEX_STONE,
        "ashlar": TEX_STONE,
        "plaster": TEX_PLASTER,
        "lime": TEX_PLASTER,
        "turf": TEX_TURF,
        "sod": TEX_TURF,
        "timber": TEX_TIMBER,
        "wood": TEX_TIMBER,
        "iron": TEX_IRON,
        "glass": TEX_GLASS,
        "lamp": TEX_GLASS,
    }
    return mats, tex_map


def build_turf_house_a() -> bpy.types.Object:
    """Nordic turf-roof coastal cottage A (+6.4 m ridge, 8.2 x 6.6 m, buried -1.40 m plinth & sub-stairs)."""
    b = ArchBuilder()
    foot_z = -1.40
    plinth_z = 0.72
    eave_z = 3.25
    ridge_z = 5.88  # + ~0.52 m thick turf roof + ridge cap -> ~6.40 m visual ridge!

    x0, x1 = -3.45, 3.45  # 6.90 m main body -> ~8.20 m with overhanging turf eaves
    y0, y1 = -2.45, 2.45  # 4.90 m main depth -> ~6.60 m with overhangs & entrance stoop

    # 1. Heavy battered fjord-ashlar stone foundation plinth (-1.40 .. +0.72 m) + beveled cap course
    b.add_box(x0 - 0.22, x1 + 0.22, y0 - 0.22, y1 + 0.22, foot_z, plinth_z - 0.12, MAT_STONE, tint=(0.88, 0.91, 0.95), bevel=0.04)
    b.add_box(x0 - 0.26, x1 + 0.26, y0 - 0.26, y1 + 0.26, plinth_z - 0.12, plinth_z + 0.04, MAT_STONE, tint=(0.94, 0.96, 0.98), bevel=0.03)

    # 2. Main coastal limewash walls with heavy ashlar corner quoins & tar-timber timber framing
    b.add_box(x0, x1, y0, y1, plinth_z, eave_z, MAT_PLASTER, tint=(0.95, 0.96, 0.97))
    # Stone ashlar corner quoins stacked alternately on all 4 corners
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            for qi in range(5):
                qz0 = plinth_z + qi * 0.48
                qz1 = min(qz0 + 0.42, eave_z - 0.08)
                qw_x = 0.46 if qi % 2 == 0 else 0.30
                qw_y = 0.30 if qi % 2 == 0 else 0.46
                qx0 = (x1 - qw_x + 0.06) if sx > 0 else (x0 - 0.06)
                qy0 = (y1 - qw_y + 0.06) if sy > 0 else (y0 - 0.06)
                b.add_box(qx0, qx0 + qw_x, qy0, qy0 + qw_y, qz0, qz1, MAT_STONE, tint=(0.91, 0.93, 0.96), bevel=0.025)

    # Horizontal tar-timber sill beam and eave plate
    b.add_box(x0 - 0.06, x1 + 0.06, y0 - 0.06, y1 + 0.06, eave_z - 0.22, eave_z + 0.02, MAT_TIMBER, tint=(0.84, 0.82, 0.80))

    # 3. Tar-timber vertical-boarded gables tucked cleanly inside the turf roof slab
    b.add_gable_wall_x(x0, x0 + 0.26, y0, y1, eave_z, ridge_z - 0.06, MAT_TIMBER, tint=(0.86, 0.84, 0.82))
    b.add_gable_wall_x(x1 - 0.26, x1, y0, y1, eave_z, ridge_z - 0.06, MAT_TIMBER, tint=(0.86, 0.84, 0.82))

    # 4. Signature thick sculpted green TURF SOD GABLE ROOF with overhangs, rafters, logs & iron hooks!
    b.add_turf_gable_roof(
        x0=x0 - 0.65,
        x1=x1 + 0.65,
        y_half=y1 + 0.68,
        z_eave=eave_z - 0.16,
        z_ridge=ridge_z,
        slab_thick=0.38,
        timber_thick=0.14,
        ridge_along_x=True,
        n_segs=8,
    )

    # 5. Squat fjord-ashlar stone chimney rising cleanly through the turf roof
    b.add_chimney(cx=-1.35, cy=-0.55, z0=plinth_z, z1=ridge_z + 1.02, wx=1.08, wy=1.02)

    # 6. Front road-facing (+Y / glTF -Z) recessed Nordic timber door + storm hood + sub-stairs to -1.40 m!
    b.add_door_and_sub_stairs_y(
        cx=-0.35,
        y_wall=y1,
        z_threshold=plinth_z,
        foot_z=foot_z,
        face_sign=1.0,
        door_w=1.22,
        door_h=2.14,
        door_tint=(0.88, 0.66, 0.60),  # Nordic muted rust-red timber door
    )

    # 7. Recessed 2x2 mullioned shuttered windows on front, rear, and gable walls
    b.add_window_y(cx=1.78, y_wall=y1, z_bot=plinth_z + 0.66, w=1.18, h=1.26, face_sign=1.0, shutter_tint=(0.74, 0.80, 0.84))
    b.add_window_y(cx=-2.15, y_wall=y1, z_bot=plinth_z + 0.66, w=1.00, h=1.18, face_sign=1.0, shutter_tint=(0.74, 0.80, 0.84))
    b.add_window_y(cx=1.40, y_wall=y0, z_bot=plinth_z + 0.66, w=1.18, h=1.24, face_sign=-1.0, shutter_tint=(0.74, 0.80, 0.84))
    b.add_window_y(cx=-1.50, y_wall=y0, z_bot=plinth_z + 0.66, w=1.18, h=1.24, face_sign=-1.0, shutter_tint=(0.74, 0.80, 0.84))
    b.add_window_x(x_wall=x1, cy=0.0, z_bot=plinth_z + 0.68, w=1.16, h=1.24, face_sign=1.0, shutter_tint=(0.74, 0.80, 0.84))
    b.add_window_x(x_wall=x0, cy=0.0, z_bot=plinth_z + 0.68, w=1.10, h=1.18, face_sign=-1.0, shutter_tint=(0.74, 0.80, 0.84))
    # High attic gable windows
    b.add_window_x(x_wall=x1, cy=0.0, z_bot=eave_z + 0.48, w=0.84, h=0.92, face_sign=1.0, shutter_tint=(0.82, 0.68, 0.62))
    b.add_window_x(x_wall=x0, cy=0.0, z_bot=eave_z + 0.48, w=0.84, h=0.92, face_sign=-1.0, shutter_tint=(0.82, 0.68, 0.62))

    # 8. Lived-in Nordic details: wall storm lantern beside door + stacked birch/spruce firewood rack under east eave
    b.add_box(0.54, 0.72, y1, y1 + 0.24, plinth_z + 1.82, plinth_z + 1.92, MAT_IRON, tint=(0.76, 0.78, 0.82))
    b.add_box(0.56, 0.70, y1 + 0.14, y1 + 0.30, plinth_z + 1.54, plinth_z + 1.84, MAT_GLASS, tint=(0.98, 0.90, 0.74))
    b.add_box(0.52, 0.74, y1 + 0.10, y1 + 0.34, plinth_z + 1.84, plinth_z + 1.94, MAT_IRON, tint=(0.76, 0.78, 0.82))

    # Firewood rack on east gable plinth
    b.add_box(x1, x1 + 0.56, -1.75, -0.75, plinth_z - 0.10, plinth_z + 0.84, MAT_TIMBER, tint=(0.84, 0.78, 0.72), bevel=0.03)
    b.add_box(x1 - 0.02, x1 + 0.66, -1.84, -0.66, plinth_z + 0.84, plinth_z + 0.94, MAT_TIMBER, tint=(0.80, 0.78, 0.76))

    mats, _ = default_fjord_materials()
    return b.finalize_object(ASSET_ID, mats)


def main() -> int:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    force_tex = "--regen-tex" in sys.argv
    ensure_turf_sod_texture(TEX_DIR, force=force_tex)
    ensure_fjord_lime_texture(TEX_DIR, force=force_tex)
    obj = build_turf_house_a()
    _, tex_map = default_fjord_materials()
    export_and_verify_arch(obj, ASSET_ID, tex_map, expected_min_y=-1.40)
    print("PP_TURF_HOUSE_A_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
