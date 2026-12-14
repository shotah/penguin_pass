# SPDX-License-Identifier: CC0-1.0
"""Stylized bicycle models for Penguin Pass (Blender 5.3).

Builds and exports all 5 cosmetic `BikeKind` variants as 9-part rigid `.glb`
models matching `crates/pp-rider/src/rig.rs` (`Rig::new()`):
  - pp_bike_all_rounder.glb    (modern climbing road bike)
  - pp_bike_aero.glb           (deep-rim bladed aero race bike)
  - pp_bike_gravel.glb         (42 mm tan-wall adventure gravel bike with bags)
  - pp_bike_classic_steel.glb  (slender lugged chrome classic steel road bike)
  - pp_bike_tt.glb             (rear-disc time-trial / triathlon bike)

Coordinate contract (matches `crates/pp-rider/src/rig.rs`):
- 1 unit = 1 metre. Built in Blender Z-up (`export_yup=True` maps `(x, y, z)`
  to glTF/Godot `(x, z, -y)`).
- `+X` = rider's right (drive side: chainrings, chain, cassette, derailleur).
- `+Y` = forward (bike faces Blender `+Y` -> Godot `-Z`).
- `+Z` = up (road surface is Blender `Z = 0.0` -> Godot `Y = 0.0`).
- Every exported mesh object has applied identity transform (`loc=0, rot=0,
  scale=1`) with vertices baked in its exact local pivot space.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_bikes.py"
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

os.makedirs(MODELS_DIR, exist_ok=True)
os.makedirs(PREVIEW_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Coordinate & colour helpers
# ---------------------------------------------------------------------------


def from_godot(gx: float, gy: float, gz: float) -> Vector:
    """Convert Godot (X right, Y up, -Z forward) to Blender (X right, +Y fwd, +Z up)."""
    return Vector((gx, -gz, gy))


def srgb_to_linear_channel(v: float) -> float:
    v = max(0.0, min(1.0, v))
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def srgb_to_linear_rgba(rgb: tuple[float, float, float]) -> tuple[float, float, float, float]:
    return (
        srgb_to_linear_channel(rgb[0]),
        srgb_to_linear_channel(rgb[1]),
        srgb_to_linear_channel(rgb[2]),
        1.0,
    )


def catmull_rom(pts: list[Vector], samples_per_seg: int = 3) -> list[Vector]:
    """Smooth polyline interpolation preserving endpoints."""
    if len(pts) < 3:
        return list(pts)
    out: list[Vector] = []
    n = len(pts)
    for i in range(n - 1):
        p0 = pts[max(0, i - 1)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(n - 1, i + 2)]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2 = t * t
            t3 = t2 * t
            p = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append(p)
    out.append(pts[-1])
    return out


# ---------------------------------------------------------------------------
# Exact Reference Rig (matches crates/pp-rider/src/rig.rs `Rig::new()`)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BikeRig:
    wheel_radius: float = 0.34
    tyre_radius: float = 0.015
    bb_height: float = 0.27
    crank_length: float = 0.1725
    chainstay: float = 0.410
    stack: float = 0.565
    reach: float = 0.390
    head_angle_deg: float = 73.0
    head_tube: float = 0.160
    fork_offset: float = 0.045
    seat_angle_deg: float = 73.5
    seat_tube: float = 0.500
    saddle_height: float = 0.742
    stem_length: float = 0.100
    stem_drop_deg: float = 6.0
    stem_stack: float = 0.040
    pedal_x: float = 0.127
    chainline: float = 0.0435

    @property
    def bb(self) -> Vector:
        return from_godot(0.0, self.bb_height, 0.0)

    @property
    def rear_axle(self) -> Vector:
        drop = self.wheel_radius - self.bb_height
        rear_fwd = -math.sqrt(self.chainstay**2 - drop**2)
        return from_godot(0.0, self.wheel_radius, -rear_fwd)

    @property
    def steer_axis(self) -> Vector:
        a = math.radians(self.head_angle_deg)
        return from_godot(0.0, math.sin(a), math.cos(a)).normalized()

    @property
    def steer_fwd(self) -> Vector:
        a = math.radians(self.head_angle_deg)
        return from_godot(0.0, math.cos(a), -math.sin(a)).normalized()

    @property
    def head_top(self) -> Vector:
        return from_godot(0.0, self.bb_height + self.stack, -self.reach)

    @property
    def head_bottom(self) -> Vector:
        return self.head_top - self.steer_axis * self.head_tube

    @property
    def front_axle(self) -> Vector:
        a = math.radians(self.head_angle_deg)
        head_sin, head_cos = math.sin(a), math.cos(a)
        hb_y = self.head_bottom.z  # Godot Y = Blender Z
        down = (hb_y + self.fork_offset * head_cos - self.wheel_radius) / head_sin
        return self.head_bottom - self.steer_axis * down + self.steer_fwd * self.fork_offset

    @property
    def seat_dir(self) -> Vector:
        a = math.radians(self.seat_angle_deg)
        return from_godot(0.0, math.sin(a), math.cos(a)).normalized()

    @property
    def seat_fwd(self) -> Vector:
        a = math.radians(self.seat_angle_deg)
        return from_godot(0.0, math.cos(a), -math.sin(a)).normalized()

    @property
    def seat_top(self) -> Vector:
        return self.bb + self.seat_dir * self.seat_tube

    @property
    def saddle_top(self) -> Vector:
        return self.bb + self.seat_dir * self.saddle_height

    @property
    def stem_base(self) -> Vector:
        return self.head_top + self.steer_axis * self.stem_stack

    @property
    def stem_dir(self) -> Vector:
        d = math.radians(self.stem_drop_deg)
        return (self.steer_fwd * math.cos(d) - self.steer_axis * math.sin(d)).normalized()

    @property
    def bar_clamp(self) -> Vector:
        return self.stem_base + self.stem_dir * self.stem_length

    def hood(self, side: float) -> Vector:
        return self.bar_clamp + from_godot(side * 0.200, 0.025, -0.094)

    def drop(self, side: float) -> Vector:
        return self.bar_clamp + from_godot(side * 0.2005, -0.058, -0.093)

    def aero_ext(self, side: float) -> Vector:
        return self.bar_clamp + from_godot(side * 0.056, 0.068, -0.235)


RIG = BikeRig()

# ---------------------------------------------------------------------------
# Material library (exact slot names for Godot dynamic recolouring)
# ---------------------------------------------------------------------------

MATERIAL_SPECS: dict[str, tuple[tuple[float, float, float], float, float]] = {
    # Dynamic StyleColor slots
    "mat_frame": ((0.04, 0.56, 0.86), 0.28, 0.15),
    "mat_bar_tape": ((0.09, 0.09, 0.10), 0.86, 0.0),
    "mat_tyre": ((0.06, 0.06, 0.065), 0.85, 0.0),
    "mat_tyre_wall": ((0.78, 0.62, 0.42), 0.82, 0.0),
    "mat_jersey_accent": ((1.0, 0.50, 0.08), 0.55, 0.0),
    # Fixed bike materials
    "mat_carbon": ((0.07, 0.07, 0.08), 0.35, 0.20),
    "mat_component": ((0.085, 0.085, 0.095), 0.55, 0.10),
    "mat_rubber": ((0.15, 0.15, 0.165), 0.88, 0.0),
    "mat_steel": ((0.72, 0.73, 0.76), 0.32, 0.90),
    "mat_chrome": ((0.84, 0.85, 0.88), 0.18, 0.95),
    "mat_gunmetal": ((0.26, 0.27, 0.30), 0.38, 0.80),
    "mat_alloy": ((0.46, 0.47, 0.50), 0.34, 0.90),
    "mat_chain": ((0.50, 0.50, 0.52), 0.40, 0.90),
    "mat_decal": ((0.93, 0.93, 0.92), 0.50, 0.0),
    "mat_bottle": ((0.93, 0.94, 0.95), 0.45, 0.0),
    "mat_tail_light": ((0.92, 0.07, 0.06), 0.25, 0.0),
    "mat_screen": ((0.55, 0.66, 0.62), 0.20, 0.0),
    "mat_tan_leather": ((0.52, 0.29, 0.15), 0.72, 0.0),
    "mat_bag_fabric": ((0.22, 0.25, 0.21), 0.88, 0.0),
    "mat_bag_strap": ((0.12, 0.13, 0.12), 0.75, 0.0),
}


def get_materials() -> dict[str, bpy.types.Material]:
    mats: dict[str, bpy.types.Material] = {}
    for name, (srgb, rough, metal) in MATERIAL_SPECS.items():
        mat = bpy.data.materials.get(name) or bpy.data.materials.new(name=name)
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is None:
            mat.node_tree.nodes.clear()
            bsdf = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
            out = mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
            mat.node_tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        bsdf.inputs["Base Color"].default_value = srgb_to_linear_rgba(srgb)
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        mats[name] = mat
    return mats


# ---------------------------------------------------------------------------
# Bike variant specifications
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BikeSpec:
    file_id: str
    label: str
    preview_frame_rgb: tuple[float, float, float]
    # Frame tubes
    dt_r_bb: float
    dt_r_ht: float
    dt_aspect_x: float
    tt_r_front: float
    tt_r_rear: float
    tt_aspect_x: float
    st_r_bb: float
    st_r_top: float
    st_aspect_x: float
    ht_r: float
    stay_drop_m: float  # how far below seat_top the seatstays join
    # Wheels
    tyre_r: float
    rim_depth_front: float
    rim_depth_rear: float
    rear_disc_wheel: bool
    rim_mat: str
    hub_mat: str
    crank_mat: str
    stem_mat: str
    saddle_mat: str
    # Variant-specific features
    chrome_lugs: bool = False
    gravel_bags: bool = False
    flared_drops: bool = False
    aero_cockpit: bool = False
    tt_cockpit: bool = False
    seat_cutout: bool = False
    knobby_shoulders: bool = False


BIKE_SPECS: tuple[BikeSpec, ...] = (
    BikeSpec(
        file_id="pp_bike_all_rounder",
        label="All-Rounder",
        preview_frame_rgb=(0.04, 0.56, 0.86),
        dt_r_bb=0.025,
        dt_r_ht=0.021,
        dt_aspect_x=0.78,
        tt_r_front=0.0185,
        tt_r_rear=0.014,
        tt_aspect_x=0.92,
        st_r_bb=0.0195,
        st_r_top=0.017,
        st_aspect_x=0.95,
        ht_r=0.024,
        stay_drop_m=0.048,
        tyre_r=0.015,
        rim_depth_front=0.036,
        rim_depth_rear=0.036,
        rear_disc_wheel=False,
        rim_mat="mat_carbon",
        hub_mat="mat_gunmetal",
        crank_mat="mat_carbon",
        stem_mat="mat_frame",
        saddle_mat="mat_rubber",
    ),
    BikeSpec(
        file_id="pp_bike_aero",
        label="Aero Race",
        preview_frame_rgb=(0.82, 0.16, 0.22),
        dt_r_bb=0.035,
        dt_r_ht=0.030,
        dt_aspect_x=0.46,
        tt_r_front=0.024,
        tt_r_rear=0.017,
        tt_aspect_x=0.68,
        st_r_bb=0.028,
        st_r_top=0.024,
        st_aspect_x=0.48,
        ht_r=0.028,
        stay_drop_m=0.145,
        tyre_r=0.0145,
        rim_depth_front=0.060,
        rim_depth_rear=0.060,
        rear_disc_wheel=False,
        rim_mat="mat_carbon",
        hub_mat="mat_gunmetal",
        crank_mat="mat_carbon",
        stem_mat="mat_carbon",
        saddle_mat="mat_rubber",
        aero_cockpit=True,
        seat_cutout=True,
    ),
    BikeSpec(
        file_id="pp_bike_gravel",
        label="Gravel",
        preview_frame_rgb=(0.24, 0.44, 0.30),
        dt_r_bb=0.026,
        dt_r_ht=0.023,
        dt_aspect_x=0.88,
        tt_r_front=0.019,
        tt_r_rear=0.0155,
        tt_aspect_x=0.95,
        st_r_bb=0.0195,
        st_r_top=0.0175,
        st_aspect_x=0.98,
        ht_r=0.025,
        stay_drop_m=0.068,
        tyre_r=0.021,
        rim_depth_front=0.028,
        rim_depth_rear=0.028,
        rear_disc_wheel=False,
        rim_mat="mat_carbon",
        hub_mat="mat_gunmetal",
        crank_mat="mat_component",
        stem_mat="mat_component",
        saddle_mat="mat_rubber",
        gravel_bags=True,
        flared_drops=True,
        knobby_shoulders=True,
    ),
    BikeSpec(
        file_id="pp_bike_classic_steel",
        label="Classic Steel",
        preview_frame_rgb=(0.72, 0.36, 0.18),
        dt_r_bb=0.015,
        dt_r_ht=0.0145,
        dt_aspect_x=1.0,
        tt_r_front=0.0135,
        tt_r_rear=0.0135,
        tt_aspect_x=1.0,
        st_r_bb=0.0145,
        st_r_top=0.0145,
        st_aspect_x=1.0,
        ht_r=0.0175,
        stay_drop_m=0.022,
        tyre_r=0.014,
        rim_depth_front=0.022,
        rim_depth_rear=0.022,
        rear_disc_wheel=False,
        rim_mat="mat_chrome",
        hub_mat="mat_chrome",
        crank_mat="mat_chrome",
        stem_mat="mat_chrome",
        saddle_mat="mat_tan_leather",
        chrome_lugs=True,
    ),
    BikeSpec(
        file_id="pp_bike_tt",
        label="TT / Triathlon",
        preview_frame_rgb=(0.18, 0.16, 0.36),
        dt_r_bb=0.040,
        dt_r_ht=0.034,
        dt_aspect_x=0.40,
        tt_r_front=0.028,
        tt_r_rear=0.019,
        tt_aspect_x=0.55,
        st_r_bb=0.032,
        st_r_top=0.027,
        st_aspect_x=0.42,
        ht_r=0.030,
        stay_drop_m=0.175,
        tyre_r=0.014,
        rim_depth_front=0.062,
        rim_depth_rear=0.062,
        rear_disc_wheel=True,
        rim_mat="mat_carbon",
        hub_mat="mat_gunmetal",
        crank_mat="mat_carbon",
        stem_mat="mat_carbon",
        saddle_mat="mat_rubber",
        tt_cockpit=True,
        seat_cutout=True,
    ),
)


# ---------------------------------------------------------------------------
# BMesh builder
# ---------------------------------------------------------------------------


class PartMeshBuilder:
    def __init__(self, name: str, mats: dict[str, bpy.types.Material]) -> None:
        self.name = name
        self.mats = mats
        self.bm = bmesh.new()
        self.slot_names: list[str] = []
        self.slot_map: dict[str, int] = {}

    def slot(self, mat_name: str) -> int:
        idx = self.slot_map.get(mat_name)
        if idx is None:
            idx = len(self.slot_names)
            self.slot_names.append(mat_name)
            self.slot_map[mat_name] = idx
        return idx

    def _assign_mat(self, faces: list[bmesh.types.BMFace], mat_name: str) -> None:
        s = self.slot(mat_name)
        for f in faces:
            f.material_index = s
            f.smooth = False

    def add_loft(
        self,
        rings: list[list[Vector]],
        mat_name: str,
        cap_start: bool = True,
        cap_end: bool = True,
        closed_loop: bool = False,
    ) -> None:
        n_rings = len(rings)
        if n_rings < 2:
            return
        n_seg = len(rings[0])
        bm_rings = [[self.bm.verts.new(p) for p in ring] for ring in rings]
        faces: list[bmesh.types.BMFace] = []
        ring_pairs = n_rings if closed_loop else n_rings - 1
        for i in range(ring_pairs):
            r0 = bm_rings[i]
            r1 = bm_rings[(i + 1) % n_rings]
            for j in range(n_seg):
                jn = (j + 1) % n_seg
                try:
                    faces.append(self.bm.faces.new((r0[j], r0[jn], r1[jn], r1[j])))
                except ValueError:
                    pass
        if not closed_loop:
            if cap_start:
                try:
                    faces.append(self.bm.faces.new(list(reversed(bm_rings[0]))))
                except ValueError:
                    pass
            if cap_end:
                try:
                    faces.append(self.bm.faces.new(bm_rings[-1]))
                except ValueError:
                    pass
        self._assign_mat(faces, mat_name)

    def add_tube(
        self,
        a: Vector,
        b: Vector,
        r_a: float,
        r_b: float | None = None,
        mat_name: str = "mat_frame",
        segs: int = 12,
        aspect_x: float = 1.0,
        cap_start: bool = True,
        cap_end: bool = True,
    ) -> None:
        if r_b is None:
            r_b = r_a
        axis = b - a
        length = axis.length
        if length < 1e-6:
            return
        t = axis / length
        ref = Vector((1.0, 0.0, 0.0)) if abs(t.x) < 0.85 else Vector((0.0, 0.0, 1.0))
        u = (ref - t * ref.dot(t)).normalized()
        v = t.cross(u).normalized()
        ring0: list[Vector] = []
        ring1: list[Vector] = []
        for i in range(segs):
            ang = (2.0 * math.pi * i) / segs
            ca, sa = math.cos(ang), math.sin(ang)
            ring0.append(a + u * (ca * r_a * aspect_x) + v * (sa * r_a))
            ring1.append(b + u * (ca * r_b * aspect_x) + v * (sa * r_b))
        self.add_loft([ring0, ring1], mat_name, cap_start=cap_start, cap_end=cap_end)

    def add_path_tube(
        self,
        points: list[Vector],
        radii: list[float] | float,
        mat_name: str,
        segs: int = 10,
        aspect_side: float = 1.0,
        cap_start: bool = True,
        cap_end: bool = True,
    ) -> None:
        n = len(points)
        if n < 2:
            return
        r_list = [radii] * n if isinstance(radii, (int, float)) else radii
        rings: list[list[Vector]] = []
        prev_u: Vector | None = None
        for i in range(n):
            if i == 0:
                t = (points[1] - points[0]).normalized()
            elif i == n - 1:
                t = (points[-1] - points[-2]).normalized()
            else:
                t = (points[i + 1] - points[i - 1]).normalized()
            if prev_u is None:
                ref = Vector((1.0, 0.0, 0.0)) if abs(t.x) < 0.85 else Vector((0.0, 0.0, 1.0))
                u = (ref - t * ref.dot(t)).normalized()
            else:
                u = prev_u - t * prev_u.dot(t)
                if u.length < 1e-5:
                    ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.85 else Vector((1.0, 0.0, 0.0))
                    u = (ref - t * ref.dot(t)).normalized()
                else:
                    u.normalize()
            v = t.cross(u).normalized()
            prev_u = u
            r = r_list[i]
            ring = [
                points[i]
                + u * (math.cos((2.0 * math.pi * j) / segs) * r * aspect_side)
                + v * (math.sin((2.0 * math.pi * j) / segs) * r)
                for j in range(segs)
            ]
            rings.append(ring)
        self.add_loft(rings, mat_name, cap_start=cap_start, cap_end=cap_end)

    def add_box(
        self,
        center: Vector,
        size: Vector,
        mat_name: str,
        rot: Matrix | None = None,
    ) -> None:
        hx, hy, hz = size.x * 0.5, size.y * 0.5, size.z * 0.5
        local_corners = [
            Vector((-hx, -hy, -hz)),
            Vector((hx, -hy, -hz)),
            Vector((hx, hy, -hz)),
            Vector((-hx, hy, -hz)),
            Vector((-hx, -hy, hz)),
            Vector((hx, -hy, hz)),
            Vector((hx, hy, hz)),
            Vector((-hx, hy, hz)),
        ]
        m = rot if rot is not None else Matrix.Identity(3)
        vs = [self.bm.verts.new(center + (m @ c)) for c in local_corners]
        quads = [
            (0, 3, 2, 1),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (2, 3, 7, 6),
            (0, 4, 7, 3),
            (1, 2, 6, 5),
        ]
        faces = []
        for q in quads:
            try:
                faces.append(self.bm.faces.new([vs[k] for k in q]))
            except ValueError:
                pass
        self._assign_mat(faces, mat_name)

    def add_revolved_x(
        self,
        profile_xr: list[tuple[float, float]],
        mat_name: str,
        segs: int = 36,
        offset: Vector = Vector((0.0, 0.0, 0.0)),
    ) -> None:
        rings: list[list[Vector]] = []
        for i in range(segs):
            ang = (2.0 * math.pi * i) / segs
            cy, cz = math.cos(ang), math.sin(ang)
            rings.append([offset + Vector((px, pr * cy, pr * cz)) for px, pr in profile_xr])
        self.add_loft(rings, mat_name, closed_loop=True)

    def add_rim_decals(
        self,
        r_outer: float,
        r_inner: float,
        half_w: float,
        mat_name: str = "mat_decal",
    ) -> None:
        """Two opposite crisp decal patches on each rim side so wheel spin reads clearly."""
        for base_ang in (0.35, math.pi + 0.35):
            for side in (-1.0, 1.0):
                x = side * (half_w + 0.0006)
                a0 = base_ang - 0.16
                a1 = base_ang + 0.16
                steps = 4
                for k in range(steps):
                    t0 = a0 + (a1 - a0) * (k / steps)
                    t1 = a0 + (a1 - a0) * ((k + 1) / steps)
                    p00 = Vector((x, math.cos(t0) * r_inner, math.sin(t0) * r_inner))
                    p01 = Vector((x, math.cos(t0) * r_outer, math.sin(t0) * r_outer))
                    p11 = Vector((x, math.cos(t1) * r_outer, math.sin(t1) * r_outer))
                    p10 = Vector((x, math.cos(t1) * r_inner, math.sin(t1) * r_inner))
                    vs = [self.bm.verts.new(p) for p in ((p00, p01, p11, p10) if side > 0 else (p00, p10, p11, p01))]
                    try:
                        self._assign_mat([self.bm.faces.new(vs)], mat_name)
                    except ValueError:
                        pass

    def finish(self, collection: bpy.types.Collection) -> bpy.types.Object:
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        bmesh.ops.triangulate(self.bm, faces=self.bm.faces)
        mesh = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(mesh)
        self.bm.free()
        for mat_name in self.slot_names:
            mesh.materials.append(self.mats[mat_name])
        obj = bpy.data.objects.new(self.name, mesh)
        obj.location = (0.0, 0.0, 0.0)
        obj.rotation_euler = (0.0, 0.0, 0.0)
        obj.scale = (1.0, 1.0, 1.0)
        collection.objects.link(obj)
        return obj


# ---------------------------------------------------------------------------
# Bike builders per part
# ---------------------------------------------------------------------------


def _build_bottle_and_cage(
    f: PartMeshBuilder,
    origin: Vector,
    along: Vector,
    normal_out: Vector,
) -> None:
    """Water bottle seated inside a black mounting cage on a frame tube."""
    b_base = origin + normal_out * 0.044
    b_top = b_base + along * 0.172
    # Cage spine bar + lower tab + wrap arms
    f.add_tube(origin + normal_out * 0.008, origin + along * 0.125 + normal_out * 0.008, 0.005, 0.005, "mat_component", segs=6)
    f.add_tube(origin + normal_out * 0.008, b_base - along * 0.006, 0.0045, 0.0045, "mat_component", segs=6)
    for side in (-1.0, 1.0):
        arm0 = origin + along * 0.035 + normal_out * 0.012
        arm1 = b_base + along * 0.075 + Vector((side * 0.037, 0.0, 0.0))
        arm2 = b_base + along * 0.125 + normal_out * 0.022 + Vector((side * 0.020, 0.0, 0.0))
        f.add_path_tube([arm0, arm1, arm2], 0.0035, "mat_component", segs=6)
    # Bottle body + shoulder + accent cap + nozzle
    f.add_tube(b_base, b_top, 0.0335, 0.0335, "mat_bottle", segs=12)
    f.add_tube(b_top, b_top + along * 0.022, 0.030, 0.023, "mat_jersey_accent", segs=12)
    f.add_tube(b_top + along * 0.022, b_top + along * 0.036, 0.010, 0.0085, "mat_jersey_accent", segs=8)


def _build_frame(spec: BikeSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    f = PartMeshBuilder("frame", mats)
    bb = RIG.bb
    ra = RIG.rear_axle
    ht = RIG.head_top
    hb = RIG.head_bottom
    st = RIG.seat_top
    sa = RIG.steer_axis
    sd = RIG.seat_dir

    # Head tube + headset cups
    f.add_tube(hb - sa * 0.006, ht + sa * 0.006, spec.ht_r, spec.ht_r * 0.96, "mat_frame", segs=12)
    cup_mat = "mat_chrome" if spec.chrome_lugs else "mat_component"
    f.add_tube(ht + sa * 0.004, ht + sa * 0.016, spec.ht_r * 1.04, spec.ht_r * 0.90, cup_mat, segs=12)
    f.add_tube(hb - sa * 0.014, hb - sa * 0.002, spec.ht_r * 0.96, spec.ht_r * 1.05, cup_mat, segs=12)

    # BB shell
    bb_r = 0.021 if spec.chrome_lugs else 0.026
    bb_mat = "mat_chrome" if spec.chrome_lugs else "mat_frame"
    f.add_tube(bb + Vector((-0.037, 0, 0)), bb + Vector((0.037, 0, 0)), bb_r, bb_r, bb_mat, segs=12)

    # Seat tube (aero/TT adds deep rear-wheel shroud cutout)
    if spec.seat_cutout:
        f.add_tube(bb + Vector((0, 0.012, 0.020)), st, spec.st_r_bb, spec.st_r_top, "mat_frame", segs=12, aspect_x=spec.st_aspect_x)
        # Rear-wheel aero shroud fairing hugging ahead of rear tyre
        shroud_b = bb + Vector((0.0, -0.022, 0.045))
        shroud_t = bb + sd * 0.34 - Vector((0.0, 0.016, 0.0))
        f.add_tube(shroud_b, shroud_t, 0.024, 0.020, "mat_frame", segs=10, aspect_x=0.38)
    else:
        f.add_tube(bb, st, spec.st_r_bb, spec.st_r_top, "mat_frame", segs=12, aspect_x=spec.st_aspect_x)

    # Seatpost clamp collar
    collar_mat = "mat_chrome" if spec.chrome_lugs else "mat_component"
    f.add_tube(st - sd * 0.014, st + sd * 0.008, spec.st_r_top * 1.12, spec.st_r_top * 1.12, collar_mat, segs=12, aspect_x=max(0.65, spec.st_aspect_x))

    # Down tube
    dt_start = bb + Vector((0, 0.014, 0.014))
    dt_end = hb + sa * 0.022
    f.add_tube(dt_start, dt_end, spec.dt_r_bb, spec.dt_r_ht, "mat_frame", segs=12, aspect_x=spec.dt_aspect_x)

    # Top tube (horizontal-ish on classic steel/TT, gently sloping on road/gravel)
    tt_front = ht - sa * 0.022
    tt_rear = st - sd * (0.016 if (spec.chrome_lugs or spec.tt_cockpit) else 0.044)
    f.add_tube(tt_front, tt_rear, spec.tt_r_front, spec.tt_r_rear, "mat_frame", segs=12, aspect_x=spec.tt_aspect_x)

    # Classic Steel polished chrome lugs at every tube joint!
    if spec.chrome_lugs:
        dt_dir = (dt_end - dt_start).normalized()
        tt_dir = (tt_rear - tt_front).normalized()
        # Head tube upper & lower chrome lugs
        f.add_tube(ht - sa * 0.042, ht + sa * 0.006, spec.ht_r * 1.09, spec.ht_r * 1.09, "mat_chrome", segs=12)
        f.add_tube(tt_front, tt_front + tt_dir * 0.036, spec.tt_r_front * 1.16, spec.tt_r_front * 1.08, "mat_chrome", segs=10)
        f.add_tube(hb - sa * 0.004, hb + sa * 0.044, spec.ht_r * 1.09, spec.ht_r * 1.09, "mat_chrome", segs=12)
        f.add_tube(dt_end - dt_dir * 0.038, dt_end, spec.dt_r_ht * 1.08, spec.dt_r_ht * 1.16, "mat_chrome", segs=10)
        # Seat cluster chrome lug
        f.add_tube(tt_rear - sd * 0.028, st + sd * 0.008, spec.st_r_top * 1.14, spec.st_r_top * 1.14, "mat_chrome", segs=12)
        f.add_tube(tt_rear - tt_dir * 0.034, tt_rear, spec.tt_r_rear * 1.08, spec.tt_r_rear * 1.16, "mat_chrome", segs=10)
        # BB lug collars
        f.add_tube(dt_start, dt_start + dt_dir * 0.032, spec.dt_r_bb * 1.14, spec.dt_r_bb * 1.06, "mat_chrome", segs=10)
        f.add_tube(bb, bb + sd * 0.036, spec.st_r_bb * 1.14, spec.st_r_bb * 1.06, "mat_chrome", segs=10)

    # Rear triangle (chainstays + seatstays + dropouts)
    ss_join = st - sd * spec.stay_drop_m
    for side in (-1.0, 1.0):
        drop_pt = ra + Vector((side * 0.068, 0.0, 0.0))
        bb_side = bb + Vector((side * 0.026, -0.010, -0.004))
        cs_mid = bb_side.lerp(drop_pt, 0.45) + Vector((side * 0.020, 0.0, -0.006))
        cs_r = (0.011, 0.009, 0.007) if spec.chrome_lugs else (0.015, 0.0115, 0.0085)
        f.add_path_tube([bb_side, cs_mid, drop_pt], list(cs_r), "mat_frame", segs=10)
        ss_top = ss_join + Vector((side * 0.012, -0.008, -0.006))
        ss_mid = ss_top.lerp(drop_pt, 0.45) + Vector((side * 0.018, 0.0, 0.006))
        ss_r = (0.007, 0.0065, 0.006) if spec.chrome_lugs else (0.0095, 0.0085, 0.007)
        f.add_path_tube([ss_top, ss_mid, drop_pt], list(ss_r), "mat_frame", segs=8)
        f.add_box(drop_pt, Vector((0.012, 0.032, 0.032)), "mat_chrome" if spec.chrome_lugs else "mat_component")

    # Rear disc brake caliper (left -X inside rear triangle)
    f.add_box(ra + Vector((-0.056, 0.052, 0.038)), Vector((0.022, 0.038, 0.034)), "mat_gunmetal")

    # Water bottle & cage on down tube (skip main bottle if TT uses sleek aero bottle, still fit cleanly!)
    dt_dir = (dt_end - dt_start).normalized()
    dt_up = Vector((0.0, -dt_dir.z, dt_dir.y)).normalized()
    if not spec.gravel_bags:
        _build_bottle_and_cage(f, dt_start.lerp(dt_end, 0.28), dt_dir, dt_up)
    else:
        # Gravel: compact half-frame adventure bag under top tube + bottle lower on down tube!
        _build_bottle_and_cage(f, dt_start.lerp(dt_end, 0.22), dt_dir, dt_up)
        # Sculpted main-triangle half-frame bag hanging under the top tube
        bag_f_top = tt_front.lerp(tt_rear, 0.14) - Vector((0, 0, 0.016))
        bag_r_top = tt_front.lerp(tt_rear, 0.88) - Vector((0, 0, 0.016))
        bag_f_bot = bag_f_top - Vector((0, 0.025, 0.115))
        bag_r_bot = bag_r_top - Vector((0, -0.015, 0.095))
        bag_rings = []
        for t in (0.0, 0.25, 0.55, 0.85, 1.0):
            top_p = bag_f_top.lerp(bag_r_top, t)
            bot_p = bag_f_bot.lerp(bag_r_bot, t)
            mid_p = top_p.lerp(bot_p, 0.5)
            hw = 0.028 * (0.78 + 0.22 * math.sin(t * math.pi))
            bag_rings.append([
                top_p + Vector((-hw * 0.7, 0, 0)),
                mid_p + Vector((-hw, 0, 0)),
                bot_p + Vector((-hw * 0.75, 0, 0)),
                bot_p + Vector((hw * 0.75, 0, 0)),
                mid_p + Vector((hw, 0, 0)),
                top_p + Vector((hw * 0.7, 0, 0)),
            ])
        f.add_loft(bag_rings, "mat_bag_fabric", cap_start=True, cap_end=True)
        # 3 dark webbing straps wrapping the top tube + side waterproof zipper
        for st_t in (0.24, 0.52, 0.78):
            sp = tt_front.lerp(tt_rear, st_t)
            f.add_box(sp - Vector((0, 0, 0.008)), Vector((0.056, 0.018, 0.042)), "mat_bag_strap")
        zip_a = bag_f_top.lerp(bag_f_bot, 0.35)
        zip_b = bag_r_top.lerp(bag_r_bot, 0.35)
        for side in (-1.0, 1.0):
            f.add_tube(zip_a + Vector((side * 0.027, 0, 0)), zip_b + Vector((side * 0.027, 0, 0)), 0.0035, 0.0035, "mat_bag_strap", segs=4)

    # Rear tail light on seat tube
    tl = st - sd * 0.070 - Vector((0.0, 0.024, 0.0))
    f.add_box(tl, Vector((0.018, 0.014, 0.036)), "mat_tail_light")

    # Rear derailleur with 2 distinct jockey pulleys + upper/lower chain runs
    cl = RIG.chainline
    rd_mount = ra + Vector((0.068, 0.0, -0.014))
    rd_top = ra + Vector((cl, 0.0, -0.044))
    rd_bot = ra + Vector((cl, -0.020, -0.092))
    f.add_tube(rd_mount, rd_top + Vector((0.012, 0, 0)), 0.0075, 0.008, "mat_gunmetal", segs=8)
    # Derailleur cage plates + two jockey wheels
    for side_x in (-0.007, 0.007):
        f.add_tube(rd_top + Vector((side_x, 0, 0)), rd_bot + Vector((side_x, 0, 0)), 0.007, 0.007, "mat_component", segs=6)
    for jp in (rd_top, rd_bot):
        f.add_tube(jp + Vector((-0.005, 0, 0)), jp + Vector((0.005, 0, 0)), 0.016, 0.016, "mat_gunmetal", segs=12)
    # Chain runs
    ch_front_top = bb + Vector((cl, 0.0, 0.098))
    ch_rear_top = ra + Vector((cl, 0.0, 0.042))
    ch_front_bot = bb + Vector((cl, 0.0, -0.098))
    ch_rear_bot = rd_bot + Vector((0.0, 0.0, -0.015))
    f.add_tube(ch_front_top, ch_rear_top, 0.0042, 0.0042, "mat_chain", segs=6)
    f.add_tube(ch_front_bot, ch_rear_bot, 0.0042, 0.0042, "mat_chain", segs=6)
    f.add_tube(rd_top + Vector((0, 0.014, 0)), rd_bot + Vector((0, 0.014, 0)), 0.004, 0.004, "mat_chain", segs=6)

    return f.finish(col)


def _build_saddle(spec: BikeSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    s = PartMeshBuilder("saddle", mats)
    sad = RIG.saddle_top
    sd = RIG.seat_dir
    post_mat = "mat_chrome" if spec.chrome_lugs else "mat_carbon"
    post_r = 0.0125 if spec.chrome_lugs else (0.018 if spec.seat_cutout else 0.014)
    post_ax = 0.52 if spec.seat_cutout else 1.0
    # Seatpost extending -0.24 m down into seat tube so ±9 cm rider fit adjustments never expose a gap
    s.add_tube(sad - sd * 0.24, sad - sd * 0.032, post_r, post_r, post_mat, segs=10, aspect_x=post_ax)
    s.add_box(sad - sd * 0.026, Vector((0.028, 0.042, 0.022)), "mat_chrome" if spec.chrome_lugs else "mat_component")
    # Saddle rails
    for side in (-1.0, 1.0):
        s.add_path_tube(
            [
                sad + Vector((side * 0.022, -0.088, -0.016)),
                sad + Vector((side * 0.020, -0.024, -0.026)),
                sad + Vector((side * 0.016, 0.055, -0.024)),
                sad + Vector((side * 0.010, 0.105, -0.014)),
            ],
            0.0038,
            "mat_steel",
            segs=6,
        )
    # Sculpted saddle shell + padded top
    sad_pts = [
        (sad + Vector((0, -0.125, -0.006)), 0.062, 0.013),
        (sad + Vector((0, -0.072, -0.008)), 0.072, 0.015),
        (sad + Vector((0, -0.010, -0.009)), 0.046, 0.013),
        (sad + Vector((0, 0.055, -0.008)), 0.026, 0.011),
        (sad + Vector((0, 0.120, -0.009)), 0.017, 0.009),
        (sad + Vector((0, 0.140, -0.012)), 0.011, 0.007),
    ]
    sad_rings = []
    for pt, hw, hh in sad_pts:
        ring = [
            pt + Vector((math.cos((2.0 * math.pi * k) / 10) * hw, 0.0, math.sin((2.0 * math.pi * k) / 10) * hh))
            for k in range(10)
        ]
        sad_rings.append(ring)
    s.add_loft(sad_rings, spec.saddle_mat, cap_start=True, cap_end=True)

    # Gravel adventure saddle pack tucked under saddle rails
    if spec.gravel_bags:
        pack_pts = [
            (sad + Vector((0, -0.025, -0.058)), 0.036, 0.028),
            (sad + Vector((0, -0.110, -0.052)), 0.056, 0.044),
            (sad + Vector((0, -0.215, -0.036)), 0.064, 0.052),
            (sad + Vector((0, -0.265, -0.028)), 0.044, 0.036),
        ]
        pack_rings = []
        for pt, hw, hh in pack_pts:
            pack_rings.append([
                pt + Vector((math.cos((2.0 * math.pi * k) / 8) * hw, 0.0, math.sin((2.0 * math.pi * k) / 8) * hh))
                for k in range(8)
            ])
        s.add_loft(pack_rings, "mat_bag_fabric", cap_start=True, cap_end=True)
        # Compression straps
        s.add_box(sad + Vector((0, -0.075, -0.052)), Vector((0.105, 0.018, 0.088)), "mat_bag_strap")
        s.add_box(sad + Vector((0, -0.185, -0.040)), Vector((0.132, 0.018, 0.106)), "mat_bag_strap")

    return s.finish(col)


def _build_fork(spec: BikeSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    fk = PartMeshBuilder("fork_bars", mats)
    hb = RIG.head_bottom
    fa = RIG.front_axle
    sa = RIG.steer_axis
    # Steerer & headset spacers
    fk.add_tube(hb - sa * 0.015, RIG.stem_base + sa * 0.022, 0.015, 0.0145, "mat_chrome" if spec.chrome_lugs else "mat_component", segs=10)
    # Fork crown
    crown_mat = "mat_chrome" if spec.chrome_lugs else "mat_frame"
    fk.add_tube(hb - sa * 0.024, hb + sa * 0.006, spec.ht_r * 1.05, spec.ht_r, crown_mat, segs=12)
    # Sculpted fork blades
    blade_w = 0.012 if spec.chrome_lugs else (0.024 if spec.seat_cutout else 0.018)
    blade_ax = 0.85 if spec.chrome_lugs else (0.42 if spec.seat_cutout else 0.56)
    for side in (-1.0, 1.0):
        crown_pt = hb - sa * 0.018 + Vector((side * 0.024, 0.0, 0.0))
        drop_pt = fa + Vector((side * 0.052, 0.0, 0.0))
        mid_pt = crown_pt.lerp(drop_pt, 0.48) + Vector((side * 0.026, -0.006 if not spec.chrome_lugs else -0.014, 0.0))
        pts = catmull_rom([crown_pt, mid_pt, drop_pt], 2)
        rads = [blade_w * (1.0 - 0.38 * (i / (len(pts) - 1))) for i in range(len(pts))]
        fk.add_path_tube(pts, rads, "mat_frame", segs=10, aspect_side=blade_ax)
        fk.add_box(drop_pt, Vector((0.012, 0.028, 0.028)), "mat_chrome" if spec.chrome_lugs else "mat_component")
    # Front disc caliper (left -X)
    fk.add_box(fa + Vector((-0.048, -0.040, 0.056)), Vector((0.022, 0.036, 0.042)), "mat_gunmetal")
    return fk.finish(col)


def _build_cockpit(spec: BikeSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    cp = PartMeshBuilder("cockpit", mats)
    sb = RIG.stem_base
    bc = RIG.bar_clamp
    sa = RIG.steer_axis
    sdir = RIG.stem_dir

    # Stem (extends slightly behind stem_base as rear clamp overlap for ±4 cm rider fit shifts)
    stem_r = 0.013 if spec.chrome_lugs else (0.019 if spec.aero_cockpit or spec.tt_cockpit else 0.0165)
    cp.add_tube(sb - sdir * 0.024, bc, stem_r, stem_r * 0.96, spec.stem_mat, segs=10, aspect_x=0.82)
    cp.add_tube(sb - sa * 0.020, sb + sa * 0.020, stem_r * 1.15, stem_r * 1.15, spec.stem_mat if spec.chrome_lugs else "mat_component", segs=10)
    cp.add_tube(bc + Vector((-0.024, 0, 0)), bc + Vector((0.024, 0, 0)), stem_r * 1.22, stem_r * 1.22, spec.stem_mat if spec.chrome_lugs else "mat_component", segs=10)

    # Out-front GPS head unit (sits between aero extensions on TT)
    gps = bc + Vector((0.0, 0.088 if spec.tt_cockpit else 0.068, 0.024 if spec.tt_cockpit else 0.016))
    cp.add_tube(bc + Vector((0.0, 0.010, 0.005)), gps, 0.0045, 0.0045, "mat_component", segs=6)
    cp.add_box(gps, Vector((0.048, 0.072, 0.014)), "mat_component")
    cp.add_box(gps + Vector((0.0, 0.0, 0.008)), Vector((0.038, 0.056, 0.003)), "mat_screen")

    if spec.tt_cockpit:
        # TT / Triathlon bullhorn aero basebar + twin ski-bend aero extensions + elbow pads!
        for side in (-1.0, 1.0):
            hood_pt = RIG.hood(side)
            ext_tip = RIG.aero_ext(side)
            # Flat bladed basebar wing out to bullhorn brake grips (hitting hood_pt for seated riding!)
            base_pts = catmull_rom([
                bc,
                bc + Vector((side * 0.120, 0.004, -0.004)),
                bc + Vector((side * 0.196, 0.018, 0.002)),
                hood_pt + Vector((0.0, -0.024, -0.010)),
                hood_pt + Vector((0.0, 0.032, 0.008)),
            ], 3)
            cp.add_path_tube(base_pts[:7], 0.016, "mat_carbon", segs=10, aspect_side=0.55)
            cp.add_path_tube(base_pts[6:], 0.0155, "mat_bar_tape", segs=10)
            # Bullhorn brake lever
            cp.add_tube(hood_pt + Vector((0.0, 0.026, 0.004)), hood_pt + Vector((0.0, 0.070, -0.026)), 0.005, 0.0035, "mat_alloy", segs=6)

            # Elbow armrest pad + riser post near bar clamp
            riser_base = bc + Vector((side * 0.092, 0.0, 0.0))
            pad_pos = riser_base + Vector((0.0, -0.010, 0.044))
            cp.add_tube(riser_base, pad_pos, 0.011, 0.011, "mat_component", segs=8)
            cp.add_box(pad_pos, Vector((0.068, 0.090, 0.018)), "mat_rubber")

            # Forward ski-bend aero extension hitting RIG.aero_ext(side) cleanly!
            ext_pts = catmull_rom([
                bc + Vector((side * 0.064, -0.018, 0.026)),
                bc + Vector((side * 0.060, 0.100, 0.028)),
                bc + Vector((side * 0.058, 0.185, 0.042)),
                ext_tip,
                ext_tip + Vector((-side * 0.006, 0.038, 0.022)),
            ], 3)
            cp.add_path_tube(ext_pts[:8], 0.0115, "mat_carbon", segs=8)
            cp.add_path_tube(ext_pts[7:], 0.0125, "mat_bar_tape", segs=8)
    else:
        # Smooth sculpted drop handlebars hitting HOOD_FROM_CLAMP & DROP_FROM_CLAMP
        bar_center_mat = "mat_chrome" if spec.chrome_lugs else "mat_carbon"
        flare_x = 0.044 if spec.flared_drops else 0.0
        for side in (-1.0, 1.0):
            hood_pt = RIG.hood(side)
            drop_pt = RIG.drop(side)
            raw_pts = [
                bc,
                bc + Vector((side * 0.145, 0.0, 0.0)),
                bc + Vector((side * 0.194, 0.032, 0.002)),
                hood_pt + Vector((0.0, -0.018, -0.018)),
                drop_pt + Vector((side * flare_x * 0.18, 0.024, 0.022)),
                drop_pt + Vector((side * flare_x * 0.45, 0.0, 0.0)),
                drop_pt + Vector((side * flare_x * 0.80, -0.028, -0.048)),
                drop_pt + Vector((side * flare_x, -0.108, -0.054)),
            ]
            smooth_pts = catmull_rom(raw_pts, 3)
            split = 6
            top_aspect = 0.55 if spec.aero_cockpit else 1.0
            cp.add_path_tube(smooth_pts[: split + 1], 0.0155 if spec.aero_cockpit else 0.0145, bar_center_mat, segs=10, aspect_side=top_aspect)
            cp.add_path_tube(smooth_pts[split:], 0.016, "mat_bar_tape", segs=10)
            # Ergonomic brake hood body centered at hood_pt
            cp.add_path_tube(
                catmull_rom([
                    hood_pt + Vector((0.0, -0.036, -0.012)),
                    hood_pt + Vector((0.0, 0.0, 0.002)),
                    hood_pt + Vector((0.0, 0.030, 0.028)),
                ], 2),
                [0.017, 0.019, 0.0185, 0.017, 0.0145],
                "mat_rubber",
                segs=10,
                aspect_side=0.80,
            )
            # Brake lever blade
            cp.add_path_tube(
                catmull_rom([
                    hood_pt + Vector((0.0, 0.024, 0.006)),
                    hood_pt + Vector((0.0, 0.034, -0.042)),
                    hood_pt + Vector((0.0, 0.014, -0.090)),
                ], 2),
                [0.006, 0.0055, 0.005, 0.0045, 0.0038],
                "mat_chrome" if spec.chrome_lugs else "mat_alloy",
                segs=6,
            )

    return cp.finish(col)


def _build_wheel(
    spec: BikeSpec,
    is_rear: bool,
    mats: dict[str, bpy.types.Material],
    col: bpy.types.Collection,
) -> bpy.types.Object:
    name = "rear_wheel" if is_rear else "front_wheel"
    w = PartMeshBuilder(name, mats)
    R = RIG.wheel_radius  # 0.340 exact
    tr = spec.tyre_r
    rim_outer = R - tr * 1.12
    rim_depth = spec.rim_depth_rear if is_rear else spec.rim_depth_front
    rim_inner = rim_outer - rim_depth
    rim_hw = max(0.0115, tr * 0.72)

    # Tyre tread (outermost vertices sit at exact R = 0.340)
    tyre_prof = [
        (-tr * 0.86, rim_outer + tr * 0.62),
        (-tr * 0.94, R - tr * 0.22),
        (-tr * 0.45, R),
        (tr * 0.45, R),
        (tr * 0.94, R - tr * 0.22),
        (tr * 0.86, rim_outer + tr * 0.62),
    ]
    w.add_revolved_x(tyre_prof, "mat_tyre", segs=36)

    # Subtle gravel shoulder tread knobs
    if spec.knobby_shoulders:
        for k in range(36):
            ang = (2.0 * math.pi * k) / 36
            cy, cz = math.cos(ang), math.sin(ang)
            for side in (-1.0, 1.0):
                p = Vector((side * tr * 0.74, cy * (R - tr * 0.16), cz * (R - tr * 0.16)))
                w.add_box(p, Vector((0.005, 0.008, 0.008)), "mat_tyre")

    # Sidewall band
    wall_prof = [
        (-rim_hw, rim_outer),
        (-tr * 0.92, rim_outer + tr * 0.65),
        (tr * 0.92, rim_outer + tr * 0.65),
        (rim_hw, rim_outer),
    ]
    w.add_revolved_x(wall_prof, "mat_tyre_wall", segs=36)

    if is_rear and spec.rear_disc_wheel:
        # Lenticular solid carbon rear disc wheel (TT bike!)
        disc_prof = [
            (-rim_hw, rim_outer),
            (-0.0135, rim_outer * 0.78),
            (-0.0175, 0.11),
            (-0.0160, 0.028),
            (0.0160, 0.028),
            (0.0175, 0.11),
            (0.0135, rim_outer * 0.78),
            (rim_hw, rim_outer),
        ]
        w.add_revolved_x(disc_prof, "mat_carbon", segs=36)
        w.add_rim_decals(rim_outer - 0.020, rim_outer - 0.085, 0.0145)
    else:
        # Rim
        rim_prof = [
            (-rim_hw, rim_outer),
            (-rim_hw * 1.04, rim_outer - rim_depth * 0.45),
            (-rim_hw * 0.56, rim_inner),
            (rim_hw * 0.56, rim_inner),
            (rim_hw * 1.04, rim_outer - rim_depth * 0.45),
            (rim_hw, rim_outer),
        ]
        w.add_revolved_x(rim_prof, spec.rim_mat, segs=36)
        if spec.rim_mat == "mat_carbon":
            w.add_rim_decals(rim_outer - 0.004, rim_inner + 0.005, rim_hw * 1.04)

        # 20 spokes
        n_spokes = 20
        for i in range(n_spokes):
            ang = (2.0 * math.pi * i) / n_spokes
            side = -1.0 if (i % 2 == 0) else 1.0
            fx = side * (0.030 if is_rear else 0.028)
            p0 = Vector((fx, math.cos(ang + side * 0.35) * 0.023, math.sin(ang + side * 0.35) * 0.023))
            p1 = Vector((0.0, math.cos(ang) * (rim_inner + 0.004), math.sin(ang) * (rim_inner + 0.004)))
            w.add_tube(p0, p1, 0.0014, 0.0014, "mat_steel", segs=4, cap_start=False, cap_end=False)

    # Hub + flanges
    hub_hw = 0.062 if is_rear else 0.048
    w.add_tube(Vector((-hub_hw, 0, 0)), Vector((hub_hw, 0, 0)), 0.013, 0.013, spec.hub_mat, segs=12)
    for side in (-1.0, 1.0):
        fx = side * (0.032 if is_rear else 0.030)
        w.add_tube(Vector((fx - 0.003, 0, 0)), Vector((fx + 0.003, 0, 0)), 0.025, 0.025, spec.hub_mat, segs=12)

    # Disc brake rotor (left -X)
    rx = -0.040 if is_rear else -0.036
    rotor_prof = [
        (rx - 0.0015, 0.080),
        (rx + 0.0015, 0.080),
        (rx + 0.0015, 0.052),
        (rx - 0.0015, 0.052),
    ]
    w.add_revolved_x(rotor_prof, "mat_steel", segs=24)
    for k in range(6):
        ang = (2.0 * math.pi * k) / 6
        w.add_tube(
            Vector((rx, math.cos(ang) * 0.020, math.sin(ang) * 0.020)),
            Vector((rx, math.cos(ang + 0.25) * 0.056, math.sin(ang + 0.25) * 0.056)),
            0.0045,
            0.0045,
            "mat_gunmetal",
            segs=4,
        )

    # 7-cog cassette (rear right +X)
    if is_rear:
        for c in range(7):
            cx = 0.028 + c * 0.0045
            rad = 0.058 + (0.024 - 0.058) * (c / 6.0)
            w.add_tube(Vector((cx - 0.0014, 0, 0)), Vector((cx + 0.0014, 0, 0)), rad, rad, "mat_steel", segs=18)

    return w.finish(col)


def _build_crankset(spec: BikeSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    cr = PartMeshBuilder("crankset", mats)
    cl = RIG.chainline
    L = RIG.crank_length
    px = RIG.pedal_x
    cr.add_tube(Vector((-0.072, 0, 0)), Vector((0.072, 0, 0)), 0.013, 0.013, "mat_gunmetal", segs=10)
    # Right crank (+X, pointing forward +Y = Godot -Z at crank_angle=0)
    cr.add_tube(Vector((0.068, 0.0, 0.0)), Vector((px - 0.022, L, 0.0)), 0.0165, 0.013, spec.crank_mat, segs=8, aspect_x=0.52)
    # Left crank (-X, pointing backward -Y = Godot +Z at crank_angle=0)
    cr.add_tube(Vector((-0.068, 0.0, 0.0)), Vector((-(px - 0.022), -L, 0.0)), 0.0165, 0.013, spec.crank_mat, segs=8, aspect_x=0.52)
    # Dual chainrings (TT gets larger solid aero chainring!)
    ring_mat = "mat_chrome" if spec.chrome_lugs else "mat_gunmetal"
    if spec.tt_cockpit:
        ring_prof = [
            (cl + 0.001, 0.106),
            (cl + 0.005, 0.106),
            (cl + 0.005, 0.026),
            (cl + 0.001, 0.026),
        ]
        cr.add_revolved_x(ring_prof, "mat_carbon", segs=28)
    else:
        for rx_off, outer_r, inner_r in ((0.003, 0.102, 0.076), (-0.004, 0.074, 0.056)):
            ring_prof = [
                (cl + rx_off - 0.0018, outer_r),
                (cl + rx_off + 0.0018, outer_r),
                (cl + rx_off + 0.0018, inner_r),
                (cl + rx_off - 0.0018, inner_r),
            ]
            cr.add_revolved_x(ring_prof, ring_mat, segs=28)
        n_arms = 5 if spec.chrome_lugs else 4
        for k in range(n_arms):
            ang = math.radians(18 + k * (360.0 / n_arms))
            cr.add_tube(
                Vector((cl + 0.012, 0.0, 0.0)),
                Vector((cl + 0.002, math.cos(ang) * 0.082, math.sin(ang) * 0.082)),
                0.0095,
                0.0068,
                spec.crank_mat,
                segs=6,
            )
    return cr.finish(col)


def _build_pedal(is_right: bool, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    name = "pedal_r" if is_right else "pedal_l"
    side = 1.0 if is_right else -1.0
    p = PartMeshBuilder(name, mats)
    p.add_tube(Vector((-side * 0.028, 0, 0)), Vector((0.0, 0, 0)), 0.0055, 0.0055, "mat_steel", segs=8)
    p.add_box(Vector((0.0, 0.005, 0.0)), Vector((0.056, 0.084, 0.016)), "mat_component")
    p.add_box(Vector((0.0, -0.024, 0.008)), Vector((0.036, 0.020, 0.008)), "mat_steel")
    return p.finish(col)


def build_bike(spec: BikeSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> list[bpy.types.Object]:
    return [
        _build_frame(spec, mats, col),
        _build_saddle(spec, mats, col),
        _build_fork(spec, mats, col),
        _build_cockpit(spec, mats, col),
        _build_wheel(spec, False, mats, col),
        _build_wheel(spec, True, mats, col),
        _build_crankset(spec, mats, col),
        _build_pedal(False, mats, col),
        _build_pedal(True, mats, col),
    ]


# ---------------------------------------------------------------------------
# Export & Preview Rendering
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for m in list(bpy.data.meshes):
        bpy.data.meshes.remove(m)


def export_glb(objs: list[bpy.types.Object], out_path: str) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    ret = bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=False,
        export_materials="EXPORT",
    )
    if ret != {"FINISHED"}:
        raise RuntimeError(f"GLB export failed for {out_path}: {ret}")


def assemble_preview_copy(
    objs: list[bpy.types.Object],
    offset: Vector,
    yaw_deg: float,
    frame_rgb: tuple[float, float, float] | None = None,
) -> list[bpy.types.Object]:
    root = bpy.data.objects.new("bike_preview_root", None)
    root.location = offset
    root.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    bpy.context.scene.collection.objects.link(root)

    override_mat: bpy.types.Material | None = None
    if frame_rgb is not None:
        override_mat = bpy.data.materials.new("PreviewFrameMat")
        bsdf = override_mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = srgb_to_linear_rgba(frame_rgb)
        bsdf.inputs["Roughness"].default_value = 0.28
        bsdf.inputs["Metallic"].default_value = 0.15

    part_positions = {
        "frame": Vector((0, 0, 0)),
        "saddle": Vector((0, 0, 0)),
        "fork_bars": Vector((0, 0, 0)),
        "cockpit": Vector((0, 0, 0)),
        "front_wheel": RIG.front_axle,
        "rear_wheel": RIG.rear_axle,
        "crankset": RIG.bb,
        "pedal_r": RIG.bb + Vector((RIG.pedal_x, RIG.crank_length, 0.0)),
        "pedal_l": RIG.bb + Vector((-RIG.pedal_x, -RIG.crank_length, 0.0)),
    }
    created = [root]
    for o in objs:
        base_name = o.name.split(".")[0]
        dup = o.copy()
        dup.data = o.data.copy()
        if override_mat is not None:
            for idx, m in enumerate(dup.data.materials):
                if m and m.name == "mat_frame":
                    dup.data.materials[idx] = override_mat
        dup.parent = root
        dup.location = part_positions[base_name]
        dup.hide_render = False
        bpy.context.scene.collection.objects.link(dup)
        created.append(dup)
    return created


def setup_studio(
    scene: bpy.types.Scene,
    cam_loc: Vector,
    cam_target: Vector,
    lens: float = 50.0,
) -> list[bpy.types.Object]:
    created: list[bpy.types.Object] = []
    mat_floor = bpy.data.materials.new("StudioFloor")
    bsdf = mat_floor.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = srgb_to_linear_rgba((0.26, 0.29, 0.33))
    bsdf.inputs["Roughness"].default_value = 0.96
    bpy.ops.mesh.primitive_plane_add(size=36.0, location=(0.0, 0.0, 0.0))
    fl = bpy.context.active_object
    fl.data.materials.append(mat_floor)
    created.append(fl)

    if scene.world is None:
        scene.world = bpy.data.worlds.new("StudioWorld")
    w_bg = scene.world.node_tree.nodes.get("Background")
    if w_bg:
        w_bg.inputs["Color"].default_value = srgb_to_linear_rgba((0.76, 0.83, 0.90))
        w_bg.inputs["Strength"].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.8
    sun.rotation_euler = (math.radians(48), math.radians(10), math.radians(-30))
    created.append(sun)

    bpy.ops.object.light_add(type="AREA", location=(5.0, -7.0, 4.0))
    fill = bpy.context.active_object
    fill.data.energy = 260.0
    fill.data.size = 8.0
    fill.rotation_euler = (math.radians(60), 0.0, math.radians(32))
    created.append(fill)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = lens
    cam.location = cam_loc
    cam.rotation_euler = (cam_target - cam_loc).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    created.append(cam)
    return created


def render_image(out_path: str, width: int, height: int) -> None:
    scene = bpy.context.scene
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.filepath = out_path
    bpy.context.view_layer.update()
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {eng}")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def main() -> int:
    # Step 1: Build & export each bike cleanly in an isolated scene so every GLB
    # has exact node names (frame, saddle, fork_bars, cockpit, ...) with no .001 suffixes!
    for spec in BIKE_SPECS:
        clear_scene()
        mats = get_materials()
        objs = build_bike(spec, mats, bpy.context.scene.collection)
        total_tris = sum(len(o.data.polygons) for o in objs)
        out_glb = os.path.join(MODELS_DIR, f"{spec.file_id}.glb")
        export_glb(objs, out_glb)
        print(
            f"{spec.file_id:24s}: parts={len(objs)} tris={total_tris:5d} "
            f"bytes={os.path.getsize(out_glb):6d} nodes={[o.name for o in objs]}"
        )

    # Step 2: Build studio lineup & detail previews
    clear_scene()
    mats = get_materials()
    all_bikes: list[tuple[BikeSpec, list[bpy.types.Object]]] = []
    for spec in BIKE_SPECS:
        col = bpy.data.collections.new(spec.file_id)
        bpy.context.scene.collection.children.link(col)
        objs = build_bike(spec, mats, col)
        for o in objs:
            o.hide_render = True
        all_bikes.append((spec, objs))

    # 1. Lineup preview: 5 bikes in a crisp 2-row studio layout so every bike is large & uncropped!
    # Back row (Y=+1.35): All-Rounder, Aero Race, Gravel
    # Front row (Y=-0.85): Classic Steel, TT / Triathlon
    created: list[bpy.types.Object] = []
    layout = [
        (all_bikes[0], Vector((-2.05, 1.35, 0.0))),
        (all_bikes[1], Vector((0.0, 1.35, 0.0))),
        (all_bikes[2], Vector((2.05, 1.35, 0.0))),
        (all_bikes[3], Vector((-1.05, -0.95, 0.0))),
        (all_bikes[4], Vector((1.05, -0.95, 0.0))),
    ]
    for (spec, objs), pos in layout:
        created.extend(assemble_preview_copy(objs, pos, -110.0, spec.preview_frame_rgb))
    created.extend(setup_studio(bpy.context.scene, Vector((0.0, -7.4, 2.35)), Vector((0.0, 0.35, 0.56)), lens=42.0))
    render_image(os.path.join(PREVIEW_DIR, "pp_bikes_lineup.png"), 1600, 900)
    for o in created:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)

    # 2. Detail close-up preview: TT (disc wheel + aero extensions) & Gravel (bags + flared drops)
    created = []
    created.extend(assemble_preview_copy(all_bikes[4][1], Vector((-1.08, 0.0, 0.0)), -122.0, all_bikes[4][0].preview_frame_rgb))
    created.extend(assemble_preview_copy(all_bikes[2][1], Vector((1.08, 0.0, 0.0)), -122.0, all_bikes[2][0].preview_frame_rgb))
    created.extend(setup_studio(bpy.context.scene, Vector((0.0, -5.2, 1.28)), Vector((0.0, 0.0, 0.58)), lens=46.0))
    render_image(os.path.join(PREVIEW_DIR, "pp_bikes_detail.png"), 1500, 700)
    for o in created:
        if o and o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)

    print("PP_BIKES_ALL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
