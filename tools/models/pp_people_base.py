# SPDX-License-Identifier: CC0-1.0
"""Shared sculpting, rig, loops, export, and previews for organic people (Blender 5.3).

`Person` is one adult whose attributes and methods a fan script overrides: body
and face knobs, hair, outfit, and moves. Look and contract: `docs/people-style.md`.
The body is sculpted as smoothly blended distance fields, meshed with OpenVDB,
decimated, and skinned to one armature, so joints stay one continuous surface.

- 1 unit = 1 metre, Blender Z-up, faces `+Y` (glTF `-Z`), soles at `Z = 0`.
- Arms rest in an A-pose, `ARM_REST_DEG` away from the body.
- The hero picture is the only preview by default. `--only hero,face` picks others.
- `--draft` keeps the glTF and the manifest row out of the game.
"""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
import openvdb
from mathutils import Euler, Matrix, Quaternion, Vector

import pp_fans_base as base

ARM_REST_DEG = 40.0
FPS = 24
MAX_TRIS = 12000
SIDES = {"L": -1.0, "R": 1.0}


def v3(*c) -> np.ndarray:
    return np.array(c, dtype=np.float64)


def unit(a: np.ndarray) -> np.ndarray:
    return a / np.linalg.norm(a)


def norm(a: np.ndarray) -> np.ndarray:
    return np.sqrt(np.einsum("ij,ij->i", a, a))


def smoothstep(lo: float, hi: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def bell(x: np.ndarray, centre: float, width: float) -> np.ndarray:
    return np.exp(-(((x - centre) / width) ** 2))


def smin(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return b + (a - b) * h - k * h * (1.0 - h)


def smax(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    return -smin(-a, -b, k)


def cone(P, a, b, ra: float, rb: float) -> np.ndarray:
    a, ab = np.asarray(a), np.asarray(b) - np.asarray(a)
    t = np.clip(((P - a) @ ab) / (ab @ ab), 0.0, 1.0)
    return norm(P - a - t[:, None] * ab) - (ra + (rb - ra) * t)


def ell(P, c, r, rot: tuple[float, float, float] | None = None) -> np.ndarray:
    q = P - np.asarray(c) + 1e-7
    if rot is not None:
        q = q @ np.array(Euler([math.radians(d) for d in rot], "XYZ").to_matrix())
    r = np.asarray(r)
    k0 = norm(q / r)
    return k0 * (k0 - 1.0) / np.maximum(norm(q / (r * r)), 1e-9)


def tube(P, pts, radii) -> np.ndarray:
    d = np.full(len(P), 1e3)
    for i in range(len(pts) - 1):
        d = np.minimum(d, cone(P, pts[i], pts[i + 1], radii[i], radii[i + 1]))
    return d


def catmull(ctrl, n: int) -> np.ndarray:
    c = np.asarray(ctrl, dtype=np.float64)
    c = np.vstack([2 * c[0] - c[1], c, 2 * c[-1] - c[-2]])
    out = []
    for u in np.linspace(0.0, len(c) - 3 - 1e-9, n):
        i, t = int(u), u - int(u)
        p0, p1, p2, p3 = c[i : i + 4]
        out.append(
            0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (3 * p1 - p0 - 3 * p2 + p3) * t**3)
        )
    return np.array(out)


def side_of(P) -> tuple:
    return (("L", P[:, 0] < 0.0), ("R", P[:, 0] >= 0.0))


BONES = (
    "Root", "Legs", "ThighL", "ShinL", "FootL", "ThighR", "ShinR", "FootR", "Torso", "Chest", "Head",
    "ClavicleL", "UpperArmL", "ForearmL", "HandL", "ClavicleR", "UpperArmR", "ForearmR", "HandR",
)

BI = {n: i for i, n in enumerate(BONES)}

def rigid(bone: str):
    def fn(P):
        w = np.zeros((len(P), len(BONES)))
        w[:, BI[bone]] = 1.0
        return w

    return fn


def eval_field(fn, P: np.ndarray, chunk: int = 150_000) -> np.ndarray:
    parts = [P[i : i + chunk] for i in range(0, len(P), chunk)]
    with ThreadPoolExecutor(max_workers=min(20, os.cpu_count() or 4)) as pool:
        return np.concatenate(list(pool.map(fn, parts)))


def gradient(fn, P: np.ndarray, h: float) -> np.ndarray:
    g = np.column_stack([eval_field(fn, P + e) - eval_field(fn, P - e) for e in np.eye(3) * h])
    return g / np.maximum(norm(g), 1e-9)[:, None]


def mesh_field(fn, lo, hi, voxel: float, tris: int, density=None, h: float = 0.0012) -> tuple:
    """Polygonize `fn`, snap to the true surface, and decimate to about `tris`."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    n = np.ceil((hi - lo) / voxel).astype(int) + 1
    axes = [lo[i] + voxel * np.arange(n[i]) for i in range(3)]
    P = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
    grid = openvdb.FloatGrid(1.0)
    grid.copyFromArray(eval_field(fn, P).reshape(n).astype(np.float32))
    pts, tri, quad = grid.convertToPolygons(isovalue=0.0, adaptivity=0.0)
    pts = lo + np.asarray(pts, float) * voxel
    faces = [tuple(int(i) for i in f) for f in tri] + [tuple(int(i) for i in f) for f in quad]
    for _ in range(2):
        pts -= np.clip(eval_field(fn, pts), -voxel, voxel)[:, None] * gradient(fn, pts, h)

    me = bpy.data.meshes.new("field")
    me.from_pydata(pts.tolist(), [], faces)
    obj = bpy.data.objects.new("field", me)
    bpy.context.collection.objects.link(obj)
    total = sum(len(f) - 2 for f in faces)
    mod = obj.modifiers.new("dec", "DECIMATE")
    mod.ratio = min(1.0, tris / total)
    mod.use_collapse_triangulate = True
    if density is not None:
        group = obj.vertex_groups.new(name="keep")
        keep = np.clip(density(pts), 0, 1)
        for level in range(11):
            idx = np.flatnonzero(np.round(keep * 10) == level)
            if len(idx):
                # A weight of 0 pins a vertex outright, so stay clear of both ends.
                group.add(idx.tolist(), 0.95 - 0.09 * level, "REPLACE")
        mod.vertex_group = "keep"
        mod.vertex_group_factor = 1.0
    done = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    done.calc_loop_triangles()
    V = np.empty(len(done.vertices) * 3)
    done.vertices.foreach_get("co", V)
    T = np.empty(len(done.loop_triangles) * 3, dtype=int)
    done.loop_triangles.foreach_get("vertices", T)
    bpy.data.objects.remove(obj, do_unlink=True)
    V, T = V.reshape(-1, 3), T.reshape(-1, 3)
    N = gradient(fn, V, h)
    face_n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    if np.einsum("ij,ij->i", face_n, N[T].mean(1)).sum() < 0:
        T = T[:, ::-1]
    return V, T, N


def mix(a, b, t: np.ndarray) -> np.ndarray:
    return np.asarray(a) * (1 - t[:, None]) + np.asarray(b) * t[:, None]


def flat(rgb):
    return lambda V, N: np.tile(np.asarray(rgb), (len(V), 1))


def axis_rot(axis, deg: float) -> Matrix:
    return Quaternion(Vector(axis), math.radians(deg)).to_matrix()


def eased(phase: float) -> float:
    """A sine with a little hang at each end and a quicker pass through the middle."""
    s = math.sin(phase)
    return s * (1.22 - 0.22 * s * s)


def import_fan(path: str, mat: bpy.types.Material) -> bpy.types.Object:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    rig = next(o for o in new if o.type == "ARMATURE")
    for o in new:
        if o.type == "MESH" and o.parent == rig:
            o.data.attributes[o.data.color_attributes[0].name].name = "Col"
            o.data.materials.clear()
            o.data.materials.append(mat)
        elif o is not rig:
            o.hide_render = True
    for track in rig.animation_data.nla_tracks:
        track.mute = True
    return rig


def copy_fan(rig, pos, yaw: float, clip: str, frame: float) -> list[bpy.types.Object]:
    dup = rig.copy()
    dup.animation_data_clear()
    bpy.context.collection.objects.link(dup)
    out = [dup]
    for child in rig.children:
        if child.type == "MESH":
            c = child.copy()
            c.parent = dup
            next(m for m in c.modifiers if m.type == "ARMATURE").object = dup
            bpy.context.collection.objects.link(c)
            c.hide_render = False
            out.append(c)
    dup.rotation_mode = "XYZ"
    dup.location, dup.rotation_euler = pos, (0, 0, math.radians(yaw))
    strip = next(t for t in rig.animation_data.nla_tracks if t.name.startswith(clip)).strips[0]
    ad = dup.animation_data_create()
    ad.action = strip.action
    ad.action_slot = strip.action_slot
    dup["clip_frame"] = frame
    return out


def bake_frame(copies: list[list[bpy.types.Object]]) -> None:
    """Freeze each copy on its own frame so one still can show several poses."""
    scene = bpy.context.scene
    for group in copies:
        rig = group[0]
        scene.frame_set(int(rig["clip_frame"]))
        bpy.context.view_layer.update()
        basis = {pb.name: pb.matrix_basis.copy() for pb in rig.pose.bones}
        rig.animation_data_clear()
        for pb in rig.pose.bones:
            pb.matrix_basis = basis[pb.name]



class Person:
    """One spectator. Offsets on the head are relative to `HEAD_C`."""

    ASSET_ID = ""
    SCALE = 1.0
    MOUTH = base.hex_srgb(0x7A2E30)
    TEETH = base.hex_srgb(0xF6F1E8)
    TONGUE = base.hex_srgb(0xD0706C)
    LASH = base.hex_srgb(0x3A2A26)
    SCLERA = base.hex_srgb(0xF7F4EE)
    PUPIL = base.hex_srgb(0x1E1B1C)
    # Weight sits on the right leg (+X); the left leg is relaxed.
    HIP = {"R": v3(0.080, 0.000, 0.865), "L": v3(-0.080, 0.002, 0.858)}
    KNEE = {"R": v3(0.088, 0.014, 0.478), "L": v3(-0.108, 0.046, 0.468)}
    ANKLE = {"R": v3(0.088, -0.014, 0.092), "L": v3(-0.140, 0.020, 0.092)}
    TOE_OUT = {"R": 9.0, "L": 27.0}
    HEAD_C = v3(0.0, 0.012, 1.560)
    EYE_R = 0.0245
    MOUTH_W = 0.0345
    EYE_AT = (0.0355, 0.0635, 0.0010)
    SKULL_C, SKULL_R = v3(0.0, -0.014, 0.030), v3(0.0900, 0.1060, 0.0940)
    BROW_AT = ((0.0165, 0.0365), (0.0260, 0.0412), (0.0375, 0.0418), (0.0485, 0.0372), (0.0565, 0.0300))
    # Body knobs.
    SHOULDER_X, BAR_X = 0.150, 0.112
    CHEST, BUST, WAIST, HIPS = 1.0, 1.0, 1.0, 1.0
    BELLY = 0.0
    # Face knobs.
    FACE_W, JAW_W, CHIN_W, CHEEK, NOSE = 1.0, 1.0, 1.0, 1.0, 1.0
    # Eye opening size, and how far the chin is raised for a shorter face.
    EYE_SIZE, CHIN_UP = 1.0, 0.0
    # Extra finger curl in degrees; about 72 closes the hand into a fist.
    GRIP = {"L": 0.0, "R": 0.0}
    WAVE_ARM, WAVE_BEND = "R", 47.0
    # Child proportions: head size against the body, and leg length between hip and ankle.
    HEAD_SIZE, LEG = 1.0, 1.0
    LONG_SLEEVES, BARE_ARMS = False, False
    HEM_Z, SKIRT_Z, POCKETS = 0.850, 0.345, ()
    SKIN_TRIS, HAIR_TRIS, ARM_TRIS = 2500, 1500, 1000
    COMBED = 0

    def __init__(self):
        _a = math.radians(ARM_REST_DEG)
        self.ARM_DIR = {k: v3(s * math.sin(_a), 0.0, -math.cos(_a)) for k, s in SIDES.items()}
        _f = math.radians(14.0)
        self.FORE_DIR = {k: unit(d * math.cos(_f) + v3(0, 1, 0) * math.sin(_f)) for k, d in self.ARM_DIR.items()}
        self.SHOULDER = {k: v3(s * self.SHOULDER_X, -0.008, 1.335) for k, s in SIDES.items()}
        self.ELBOW = {k: self.SHOULDER[k] + 0.258 * self.ARM_DIR[k] for k in SIDES}
        self.WRIST = {k: self.ELBOW[k] + 0.226 * self.FORE_DIR[k] for k in SIDES}
        self.HANDS = {k: self.hand_points(k) for k in SIDES}
        self.EYE = {k: v3(s * self.EYE_AT[0], *self.EYE_AT[1:]) for k, s in SIDES.items()}
        self.BROW_PTS = {
            k: [v3(s * x, self.face_y(s * x, z) + 0.0012, z) for x, z in self.BROW_AT]
            for k, s in SIDES.items()
        }
        self.LOCKS = self._build_locks()

    def _build_locks(self) -> list:
        return []

    def warp(self, V, head) -> np.ndarray:
        """Move rest points to this person's proportions. `head` is the head weight of each point."""
        V = np.array(V, dtype=np.float64).reshape(-1, 3)
        if self.HEAD_SIZE != 1.0:
            pivot = v3(0.0, -0.006, 1.440)
            V = pivot + (V - pivot) * (1.0 + (self.HEAD_SIZE - 1.0) * np.reshape(head, (-1, 1)))
        if self.LEG != 1.0:
            V[:, 2] -= (1.0 - self.LEG) * (np.clip(V[:, 2], 0.12, 0.87) - 0.12)
        return V

    def warped(self, point, head: float = 0.0) -> np.ndarray:
        return self.warp(point, [head])[0]

    def outfit(self, add) -> None:
        raise NotImplementedError

    def occluders(self) -> list:
        return [self.tee, self.pants, self.head_skin, self.hair, self.shoes_upper, lambda P: self.arm_skin(P, "L"), lambda P: self.arm_skin(P, "R")]

    def loops(self) -> dict:
        return {"Idle": (96, self.idle_pose), "Wave": (48, self.wave_pose), "Cheer": (36, self.cheer_pose)}

    def torso_core(self, P) -> np.ndarray:
        """Clothed torso without sleeves: ribcage, bust, waist, hips, and trapezius."""
        d = ell(P, (-0.003, -0.004, 1.215), (0.136 * self.CHEST, 0.094 * self.CHEST, 0.165))
        d = smin(d, cone(P, (-self.BAR_X, -0.012, 1.326), (self.BAR_X, -0.012, 1.326), 0.050, 0.050), 0.06)
        for s in (-1.0, 1.0):
            d = smin(d, cone(P, (s * 0.020, -0.022, 1.425), (s * 0.118, -0.014, 1.345), 0.036, 0.042), 0.045)
            if self.BUST > 0:
                d = smin(d, ell(P, (s * 0.050, 0.052, 1.222), (0.064, 0.044 * self.BUST, 0.060)), 0.07)
            d = smin(d, ell(P, (s * 0.070, -0.058, 1.270), (0.060, 0.034, 0.080)), 0.05)
        d = smin(d, ell(P, (0.002, 0.000, 1.060), (0.132 * self.WAIST, 0.096 * self.WAIST, 0.120)), 0.08)
        if self.BELLY > 0:
            d = smin(d, ell(P, (0.0, 0.030, 1.050), (0.110, 0.068 + self.BELLY, 0.120)), 0.07)
        return smin(d, ell(P, (0.004, -0.004, 0.925), (0.151 * self.HIPS, 0.116 * self.HIPS, 0.105)), 0.06)

    def neck_cut(self, P) -> np.ndarray:
        """Scoop neckline: a tilted funnel that is lower at the throat than the nape."""
        return ell(P, (0.0, 0.016, 1.432), (0.078, 0.090, 0.066), rot=(-22.0, 0.0, 0.0))

    def tee(self, P) -> np.ndarray:
        x, y, z = P.T
        d = self.torso_core(P)
        for k in SIDES:
            end = self.SHOULDER[k] + 0.170 * self.ARM_DIR[k]
            d = smin(d, cone(P, self.SHOULDER[k], end, 0.053, 0.060), 0.035)
        # Broad cloth folds: slanted rolls at the waist, drags out of the armpits, hem ripple.
        ang = np.arctan2(y, x)
        waist = bell(z, 1.020, 0.065)
        roll = np.sin(88.0 * (z + 0.030 * np.sin(2.0 * ang + 0.7)) + 1.6 * np.cos(ang - 0.6))
        d -= 0.0030 * waist * roll * (0.6 + 0.4 * np.sin(3.0 * ang + 1.0))
        for k, s in SIDES.items():
            pit = P - v3(s * 0.145, 0.0, 1.235)
            r = norm(pit)
            fan = np.arctan2(pit[:, 2], -s * pit[:, 0])
            d -= 0.0022 * bell(r, 0.080, 0.045) * np.sin(6.0 * fan + 0.8 * s)
            along = (P - self.SHOULDER[k]) @ self.ARM_DIR[k]
            d -= 0.0024 * bell(along, 0.090, 0.024) * np.sin(95.0 * along + 2.0 * np.arctan2(y, z - 1.25)) * (np.abs(x) > 0.16)
        hem = 0.892 + 0.005 * np.sin(2.0 * ang + 0.5)
        # Keep the hem clear of the jeans all the way round, or the shell tears.
        d = smin(d, np.maximum(self.pants_body(P) - 0.0135, z - 0.965), 0.030)
        d -= 0.0035 * bell(z, 0.900, 0.045) * np.sin(4.0 * ang + 0.9)
        d = smax(d, hem - z, 0.006)
        # Hollow hem and sleeve openings so cloth reads as cloth, not a solid block.
        d = smax(d, -np.maximum(self.pants_body(P) - 0.007, z - (hem + 0.030)), 0.004)
        for k, s in SIDES.items():
            rel = P - self.SHOULDER[k]
            along = rel @ self.ARM_DIR[k]
            arm_side = np.where((s * x > 0.13) & (z > 1.05), 1.0, 0.0)
            d = np.where(arm_side > 0, smax(d, along - 0.152, 0.006), d)
            bore = np.maximum(cone(P, self.SHOULDER[k], self.ELBOW[k], 0.047, 0.050), 0.130 - along)
            d = smax(d, -bore, 0.004)
        return smax(d, -self.neck_cut(P), 0.005)

    def tee_density(self, P) -> np.ndarray:
        sleeve = np.maximum(*((P - self.SHOULDER[k]) @ self.ARM_DIR[k] * (s * P[:, 0] > 0.13) for k, s in SIDES.items()))
        return np.clip(0.30 + 0.7 * smoothstep(0.945, 0.905, P[:, 2]) + 0.5 * smoothstep(0.10, 0.14, sleeve) + 0.4 * (P[:, 2] > 1.34), 0, 1)

    def neckband(self, P) -> np.ndarray:
        """Rolled rib: a tube around the curve where the scoop meets the shirt."""
        ring = np.hypot((self.neck_cut(P) - 0.003) / 1.35, self.torso_core(P) + 0.001 - (0.006 if self.LONG_SLEEVES else 0.0)) - 0.0072
        # Scoop and shirt run nearly parallel at the nape; trim the rib there.
        return smax(ring, P[:, 2] - 1.418 - 0.9 * (P[:, 1] + 0.060), 0.005)

    def sleeve_bands(self, P) -> np.ndarray:
        d = np.full(len(P), 1e3)
        for k in SIDES:
            along = (P - self.SHOULDER[k]) @ self.ARM_DIR[k]
            sleeve = cone(P, self.SHOULDER[k], self.SHOULDER[k] + 0.170 * self.ARM_DIR[k], 0.0530, 0.0600)
            d = np.minimum(d, np.hypot((along - 0.147) / 1.9, sleeve + 0.0005) - 0.0052)
        return d

    def long_sleeved(self, P, hem_z: float = 0.850) -> np.ndarray:
        """Loose long-sleeved top: jacket, cardigan, or shirt."""
        x, y, z = P.T
        d = self.torso_core(P) - 0.007
        for k in SIDES:
            sh, el, wr = self.SHOULDER[k], self.ELBOW[k], self.WRIST[k]
            arm = smin(cone(P, sh, el, 0.060, 0.050), cone(P, el, wr + 0.010 * self.FORE_DIR[k], 0.050, 0.038), 0.030)
            along = (P - el) @ self.FORE_DIR[k]
            arm -= 0.0035 * bell(along, 0.0, 0.045) * np.sin(85.0 * along + 1.4 * np.arctan2(y, z - 1.2))
            arm -= 0.0030 * bell(along, 0.175, 0.035) * np.sin(110.0 * along)
            arm = smax(arm, (P - wr) @ self.FORE_DIR[k] + 0.004, 0.005)
            d = smin(d, arm, 0.040)
        ang = np.arctan2(y, x)
        d -= 0.0035 * bell(z, 0.985, 0.070) * np.sin(80.0 * (z + 0.025 * np.sin(2.0 * ang + 0.7)) + 1.5 * np.cos(ang - 0.6))
        body = np.maximum(self.pants_body(P) - 0.0165, z - 0.950)
        d = np.where(np.abs(x) < 0.24, smin(d, body, 0.035), d)
        hem = hem_z + 0.004 * np.sin(2.0 * ang + 0.5)
        d = smax(d, np.where(np.abs(x) < 0.21, hem - z, -1.0), 0.006)
        return smax(d, -np.maximum(self.pants_body(P) - 0.008, z - (hem + 0.030)), 0.004)

    def bands(self, P) -> np.ndarray:
        d = np.full(len(P), 1e3)
        for k in SIDES:
            along = (P - self.WRIST[k]) @ self.FORE_DIR[k]
            sleeve = cone(P, self.ELBOW[k], self.WRIST[k] + 0.010 * self.FORE_DIR[k], 0.050, 0.038)
            d = np.minimum(d, np.hypot(np.maximum(np.abs(along + 0.012) - 0.009, 0), sleeve) - 0.0050)
        return d

    def glasses(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        d = np.full(len(H), 1e3)
        for k, s in SIDES.items():
            c = self.EYE[k] + v3(s * 0.0015, self.EYE_R + 0.0065, -0.0010)
            rim = np.hypot((H[:, 0] - c[0]) / 1.08, H[:, 2] - c[2]) - 0.0235
            d = np.minimum(d, np.hypot(rim, H[:, 1] - c[1] + 3.0 * (H[:, 0] - c[0]) ** 2) - 0.0021)
            d = np.minimum(d, tube(H, [c + v3(s * 0.0250, -0.001, 0.004), v3(s * 0.0800, 0.050, 0.008), v3(s * 0.0960, -0.006, 0.006)], [0.0021] * 3))
        c = self.EYE["R"] + v3(0, self.EYE_R + 0.0065, 0)
        return np.minimum(d, tube(H, catmull([(-0.0125, c[1], 0.006), (0, c[1] + 0.009, 0.012), (0.0125, c[1], 0.006)], 5), [0.0021] * 5))

    def leg_skin(self, P) -> np.ndarray:
        d = np.full(len(P), 1e3)
        for k, s in SIDES.items():
            kn, an = self.KNEE[k], self.ANKLE[k]
            leg = cone(P, self.HIP[k] * 0.45 + kn * 0.55, kn, 0.064, 0.047)
            leg = smin(leg, cone(P, kn, an, 0.045, 0.031), 0.03)
            leg = smin(leg, ell(P, kn * 0.68 + an * 0.32 + v3(s * 0.002, -0.018, 0), (0.044, 0.046, 0.090)), 0.035)
            d = np.minimum(d, smin(leg, ell(P, kn + v3(0, 0.030, 0.004), (0.026, 0.020, 0.030)), 0.020))
        return smax(d, 0.085 - P[:, 2], 0.003)

    def shorts(self, P) -> np.ndarray:
        x, y, z = P.T
        d = self.pants_body(P) - 0.010 - 0.016 * smoothstep(0.72, 0.54, z)
        d -= 0.0030 * bell(z, 0.62, 0.060) * np.sin(70.0 * z + 2.0 * np.arctan2(y, np.abs(x) - 0.095))
        return smax(d, 0.545 - z, 0.007)

    def socks(self, P) -> np.ndarray:
        d = np.min([cone(P, self.KNEE[k], self.ANKLE[k], 0.053, 0.037) for k in SIDES], axis=0)
        return smax(d, np.abs(P[:, 2] - 0.155) - 0.060, 0.006)

    def front_line(self, surface, z0: float, z1: float, n: int) -> list:
        """Points down the centre front of `surface`, for zips and buttons."""
        pts = []
        for z in np.linspace(z0, z1, n):
            y = 0.30
            for _ in range(60):
                y -= 0.8 * float(surface(np.array([[0.0, y, z]]))[0])
            pts.append(v3(0, y, z))
        return pts

    def side_hair(self, P) -> np.ndarray:
        """Short sides and nape showing below a hat."""
        H = P - self.HEAD_C
        cap = ell(H, self.SKULL_C, self.SKULL_R * 1.045)
        line = H[:, 2] - np.interp(H[:, 1], [-0.12, -0.06, -0.015, 0.020, 0.045], [-0.052, -0.050, -0.004, -0.012, 0.050])
        return smax(smax(cap, -line, 0.006), H[:, 2] - 0.060, 0.004)

    def beanie(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        d = smin(ell(H, self.SKULL_C + v3(0, -0.004, 0.006), self.SKULL_R * 1.085), ell(H, (0, -0.040, 0.105), (0.060, 0.058, 0.040)), 0.05)
        d -= 0.0022 * np.cos(22.0 * np.arctan2(H[:, 0], H[:, 1] + 0.014)) * smoothstep(0.150, 0.090, H[:, 2])
        return smax(d, 0.052 + 0.28 * H[:, 1] * (H[:, 1] < 0) - H[:, 2], 0.005)

    def beanie_cuff(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        shell = ell(H, self.SKULL_C + v3(0, -0.004, 0.006), self.SKULL_R * 1.085)
        height = H[:, 2] - 0.064 - 0.28 * H[:, 1] * (H[:, 1] < 0)
        return np.hypot(np.maximum(np.abs(height) - 0.010, 0), shell) - 0.0075

    def beard(self, P) -> np.ndarray:
        """A full beard hugging the jaw, with a moustache over the lip."""
        H = P - self.HEAD_C
        x, y, z = H.T
        face = self.face_form(H)
        strand = 0.0016 * np.sin(260.0 * x + 9.0 * np.sin(60.0 * z))
        low = smoothstep(-0.045, -0.105, z)
        d = face - 0.0060 - 0.0110 * low - strand
        cheek = np.interp(np.abs(x), [0.0, 0.020, 0.036, 0.055, 0.075], [-0.034, -0.038, -0.050, -0.038, 0.004])
        d = smax(d, z - cheek, 0.006)
        d = smax(d, 0.000 - y, 0.006)
        mouth = np.maximum(np.maximum(z - self.mouth_top(x) - 0.0025, self.mouth_bottom(x) - 0.0060 - z), np.abs(x) - self.MOUTH_W - 0.002)
        return smax(d, -np.maximum(mouth, 0.045 - y), 0.003)

    def collar(self, P) -> np.ndarray:
        q = P - v3(0, 0.002, 0)
        lean = 0.16 * (P[:, 2] - 1.40)
        ring = np.hypot(q[:, 0], (q[:, 1] - lean) * 0.96) - 0.071 - 0.12 * np.maximum(1.42 - P[:, 2], 0)
        top = P[:, 2] - 1.446 + 0.16 * q[:, 1]
        return smax(smax(np.abs(ring) - 0.0065, top, 0.006), 1.375 - P[:, 2], 0.004)

    def curly_hair(self, P, size: float = 1.0, freq: float = 120.0, amp: float = 1.0) -> np.ndarray:
        """Soft round curls with a clear hairline."""
        H = P - self.HEAD_C
        line = H[:, 2] - np.interp(H[:, 1], [-0.12, -0.06, -0.015, 0.020, 0.050, 0.075, 0.10], [-0.046, -0.042, 0.004, 0.024, 0.058, 0.076, 0.096])
        cap = smin(ell(H, self.SKULL_C + v3(0, -0.006, 0.010), self.SKULL_R * v3(1.17, 1.13, 1.19) * size), ell(H, (0, 0.050, 0.108), (0.060, 0.042, 0.030)), 0.03)
        x, y, z = (H * freq).T
        curls = np.sin(x + 0.8 * np.sin(z)) * np.sin(y + 0.9 * np.sin(x)) + np.sin(z + 0.7 * np.sin(y)) * np.sin(x * 0.9 + 1.3)
        return smax(cap - 0.0050 * amp * curls, -line + 0.0040 * amp * curls, 0.014)

    def short_hair(self, P) -> np.ndarray:
        """Short sides, longer top swept up and across."""
        H = P - self.HEAD_C
        x, y, z = H.T
        line = z - np.interp(y, [-0.12, -0.06, -0.015, 0.020, 0.045, 0.070, 0.10], [-0.046, -0.042, -0.002, -0.006, 0.050, 0.076, 0.094])
        sides = smax(ell(H, self.SKULL_C, self.SKULL_R * 1.05), -line, 0.008)
        top = ell(H, (0.004, 0.006, 0.086), (0.080, 0.096, 0.050))
        top = smin(top, ell(H, (-0.014, 0.068, 0.108), (0.056, 0.034, 0.026), rot=(18.0, -14.0, 0.0)), 0.025)
        top -= 0.0042 * np.sin(150.0 * (x + 0.45 * y) + 1.2 * np.sin(40.0 * y)) * smoothstep(0.055, 0.090, z)
        return smin(sides, smax(top, 0.060 - z - 0.25 * (y - 0.05), 0.010), 0.010)

    def vest(self, P) -> np.ndarray:
        x, y, z = P.T
        d = self.long_sleeved(P, self.HEM_Z) - 0.0095
        for lo, hi in self.POCKETS:
            flap = smoothstep(lo - 0.006, lo + 0.004, z) * smoothstep(hi + 0.006, hi - 0.004, z)
            flap *= smoothstep(0.048, 0.056, np.abs(x)) * smoothstep(0.122, 0.114, np.abs(x)) * (y > 0.02)
            d -= 0.0085 * flap
        d = smax(d, 0.882 - z, 0.006)
        opening = np.maximum(np.abs(x) - 0.018 - 0.30 * np.maximum(z - 1.16, 0), -y)
        d = smax(d, -opening, 0.006)
        return smax(smax(d, np.abs(x) - 0.134 - 0.034 * smoothstep(1.270, 1.180, z), 0.006), -(self.neck_cut(P) - 0.016), 0.006)

    def skirt_solid(self, P) -> np.ndarray:
        """The skirt as a solid, so the cardigan hem drapes over it."""
        x, y, z = P.T
        drop = np.clip((1.000 - z) / 0.62, 0.0, 1.0)
        rx, ry = 0.128 + 0.085 * drop**0.75, 0.104 + 0.078 * drop**0.75
        r = np.hypot(x / rx, (y + 0.002) / ry)
        return np.maximum((r - 1.0) * np.minimum(rx, ry) * 0.92, z - 1.000)

    def skirt(self, P) -> np.ndarray:
        x, y, z = P.T
        drop = np.clip((0.90 - z) / 0.50, 0.0, 1.0)
        pleat = np.cos(11.0 * np.arctan2(y, x) + 0.5)
        d = self.skirt_solid(P) - 0.0075 * drop * pleat
        d = smax(d, self.SKIRT_Z + 0.004 * pleat - z, 0.006)
        return smax(d, -np.maximum(self.skirt_solid(P) + 0.020, z - self.SKIRT_Z - 0.075), 0.004)

    def skirt_density(self, P) -> np.ndarray:
        return 0.25 + 0.75 * smoothstep(self.SKIRT_Z + 0.085, self.SKIRT_Z + 0.045, P[:, 2])

    def skirt_weights(self, P) -> np.ndarray:
        w = np.zeros((len(P), len(BI)))
        up = smoothstep(0.885, 1.020, P[:, 2])
        w[:, BI["Torso"]], w[:, BI["Legs"]] = up, 1.0 - up
        return w

    # Hats and eyewear.
    def brim_hat(self, P, radius: float, lift: float = 0.0, tall: float = 1.14) -> np.ndarray:
        """Sun hat or bucket hat. `lift` curls the sides of the brim up."""
        H = P - self.HEAD_C
        rim = 0.060 + lift * H[:, 0] ** 2 - 0.10 * np.maximum(np.hypot(H[:, 0], H[:, 1]) - 0.10, 0) * (lift == 0.0) + 0.06 * H[:, 1]
        crown = smax(ell(H, self.SKULL_C + v3(0, -0.002, 0.008), self.SKULL_R * v3(1.11, 1.11, tall)), rim - 0.004 - H[:, 2], 0.004)
        brim = smax(np.hypot(H[:, 0], H[:, 1] + 0.012) - radius, np.abs(H[:, 2] - rim) - 0.0045, 0.004)
        return smin(crown, brim, 0.014)

    def cap(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        dome = ell(H, self.SKULL_C + v3(0, -0.002, 0.008), self.SKULL_R * v3(1.095, 1.095, 1.10))
        return smin(smax(dome, 0.054 + 0.20 * np.minimum(H[:, 1], 0) - H[:, 2], 0.005), ell(H, (0, -0.012, 0.136), (0.008, 0.008, 0.005)), 0.003)

    def bill(self, P, tilt: float = -0.30) -> np.ndarray:
        """Cap peak. A positive `tilt` flips it up like a cycling cap."""
        H = P - self.HEAD_C
        sheet = H[:, 2] - 0.063 - tilt * (H[:, 1] - 0.085) + 2.2 * H[:, 0] ** 2
        d = smax(np.hypot(H[:, 0] / 1.05, H[:, 1] - 0.080) - (0.068 if tilt < 0 else 0.056), np.abs(sheet) - 0.0038, 0.003)
        return smax(d, 0.070 - H[:, 1], 0.004)

    def helmet(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        d = ell(H, self.SKULL_C + v3(0, -0.006, 0.020), self.SKULL_R * v3(1.19, 1.26, 1.18)) + 0.011 * self.helmet_vents(H)
        return smax(d, 0.056 + 0.16 * np.minimum(H[:, 1], 0) - H[:, 2], 0.008)

    def helmet_vents(self, H) -> np.ndarray:
        groove = smoothstep(0.35, 0.85, np.cos(2.0 * math.pi * H[:, 0] / 0.046))
        return groove * smoothstep(0.070, 0.092, H[:, 2]) * smoothstep(-0.110, -0.080, H[:, 1]) * smoothstep(0.100, 0.075, H[:, 1])

    def shades(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        return np.min([ell(H, self.EYE[k] + v3(s * 0.0015, self.EYE_R + 0.0050, -0.0010), (0.0265, 0.0050, 0.0215)) for k, s in SIDES.items()], axis=0)

    def moustache(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        x, z = np.abs(H[:, 0]), H[:, 2]
        d = self.face_form(H) - 0.0095 * np.clip(1.0 - (x / 0.050) ** 2, 0, 1) - 0.0010 * np.sin(300.0 * H[:, 0])
        d = smax(d, z + 0.0365 + 0.30 * x, 0.004)
        return smax(smax(d, self.mouth_top(H[:, 0]) - 0.0005 - z, 0.003), x - 0.041, 0.004)

    # Garment pieces.
    def tank(self, P) -> np.ndarray:
        """Sleeveless top. Pair it with `BARE_ARMS`."""
        x, y, z = P.T
        ang = np.arctan2(y, x)
        d = self.torso_core(P) - 0.0030
        d -= 0.0028 * bell(z, 1.010, 0.065) * np.sin(85.0 * (z + 0.030 * np.sin(2.0 * ang + 0.7)) + 1.6 * np.cos(ang - 0.6))
        d = smin(d, np.maximum(self.pants_body(P) - 0.0135, z - 0.965), 0.030)
        d = smax(d, self.HEM_Z + 0.004 * np.sin(2.0 * ang + 0.5) - z, 0.006)
        d = smax(d, np.abs(x) - 0.118 - 0.060 * smoothstep(1.290, 1.190, z), 0.006)
        return smax(d, -self.neck_cut(P), 0.005)

    def hoop(self, P, surface, z: float, half: float, proud: float = 0.0032, width: float = 9.0) -> np.ndarray:
        """A raised stripe around `surface` at height `z`."""
        d = np.hypot(np.maximum(np.abs(P[:, 2] - z) - half, 0), surface(P)) - proud
        return smax(d, np.abs(P[:, 0]) - width, 0.003)

    def project(self, pts, surface) -> np.ndarray:
        pts = np.asarray(pts, float)
        for _ in range(8):
            pts = pts - surface(pts)[:, None] * gradient(surface, pts, 0.002)
        return pts

    def torso_spots(self, surface, rows) -> np.ndarray:
        """Surface points from `(height, angles)` rows. 0 degrees is the chest, 180 the back."""
        return self.project([(0.15 * math.sin(math.radians(a)), 0.13 * math.cos(math.radians(a)), z) for z, angles in rows for a in angles], surface)

    def spots(self, P, surface, pts, r: float) -> np.ndarray:
        """Flat round patches: polka dots, flowers, badges."""
        near = np.min([norm(P - p) for p in pts], axis=0) - r
        return smax(near, np.abs(surface(P)) - 0.0028, 0.0015)

    def hood(self, P, fur: float = 0.0) -> np.ndarray:
        """A hood lying on the shoulders, or a fur ruff when `fur` is set."""
        q = P - v3(0, -0.018, 1.388)
        c, s = math.cos(math.radians(24.0)), math.sin(math.radians(24.0))
        y, z = q[:, 1] * c + q[:, 2] * s, -q[:, 1] * s + q[:, 2] * c
        back = smoothstep(0.06, -0.08, y)
        d = np.hypot(np.hypot(q[:, 0], y * 0.94) - 0.088, z) - 0.020 - 0.012 * back
        d = smin(d, ell(P, (0, -0.128, 1.330), (0.082, 0.036, 0.078)), 0.035)
        u, v, w = (P * 150.0).T
        return d - fur * np.sin(u + np.sin(w)) * np.sin(v + np.sin(u)) * np.sin(w)

    def boot_shafts(self, P, top: float = 0.250) -> np.ndarray:
        d = np.min([cone(P, self.KNEE[k], self.ANKLE[k], 0.066, 0.055) for k in SIDES], axis=0)
        return smax(d, np.maximum(P[:, 2] - top, 0.075 - P[:, 2]), 0.010)

    def mitten(self, P, k: str) -> np.ndarray:
        lat, n, f = self.hand_frame(k)
        q = (P - self.WRIST[k]) @ np.column_stack([lat, n, f])
        d = smin(ell(q, (0, 0.006, 0.084), (0.045, 0.026, 0.062)), cone(q, (0, 0, -0.02), (0, 0.002, 0.050), 0.029, 0.031), 0.03)
        d = smin(d, cone(q, (0.024, 0.008, 0.040), (0.056, 0.014, 0.082), 0.019, 0.015), 0.012)
        return smax(d, -0.030 - q[:, 2], 0.003)

    # Common sets of parts.
    def wear_shoes(self, add, upper: int = 420, sole: int = 320, trim: int = 0) -> None:
        add("shoes", self.shoes_upper, (-0.28, -0.13, 0.0), (0.19, 0.22, 0.13), 0.0028, upper, flat(self.SHOE), self.foot_weights)
        add("soles", self.shoes_sole, (-0.28, -0.13, -0.01), (0.19, 0.23, 0.06), 0.0028, sole, flat(self.SOLE), self.foot_weights, shade=0.5)
        if trim:
            add("shoe_trim", self.shoe_trim, (-0.28, -0.13, 0.03), (0.19, 0.22, 0.13), 0.0018, trim, self.trim_shoe_colour, self.foot_weights, shade=0.0)

    def wear_top(self, add, tris: int, colour, low: float = 0.80) -> None:
        reach = 0.62 if self.LONG_SLEEVES else 0.34
        add("top", self.tee, (-reach, -0.19, low), (reach, 0.24, 1.47), 0.0035, tris, colour, self.body_weights, None if self.LONG_SLEEVES else self.tee_density)

    def wear_neckband(self, add, colour, tris: int = 240) -> None:
        add("neckband", self.neckband, (-0.13, -0.13, 1.30), (0.13, 0.16, 1.47), 0.0022, tris, flat(colour), self.body_weights)

    def wear_cuffs(self, add, colour, tris: int = 220) -> None:
        if self.LONG_SLEEVES:
            add("bands", self.bands, (-0.62, -0.08, 0.85), (0.62, 0.20, 1.10), 0.0030, tris, flat(colour), self.body_weights)
        else:
            add("bands", self.sleeve_bands, (-0.36, -0.09, 1.12), (0.36, 0.08, 1.32), 0.0026, tris, flat(colour), self.body_weights)

    def wear_pants(self, add, tris: int = 900) -> None:
        add("pants", self.pants, (-0.24, -0.16, 0.10), (0.22, 0.17, 1.02), 0.0040, tris, self.denim_colour, self.body_weights)

    def wear_shorts(self, add, tris: int = 700, legs: int = 600) -> None:
        add("shorts", self.pants, (-0.24, -0.16, 0.48), (0.22, 0.17, 1.02), 0.0040, tris, flat(self.DENIM), self.body_weights)
        add("legs", self.leg_skin, (-0.24, -0.12, 0.07), (0.20, 0.14, 0.72), 0.0035, legs, flat(self.SKIN), self.body_weights)

    def wear_on_head(self, add, name: str, fn, tris: int, colour, reach: float = 0.14, low: float = 0.0, shade: float = 1.0) -> None:
        hc = self.HEAD_C
        add(name, fn, hc + v3(-reach, -reach - 0.02, low), hc + v3(reach, reach + 0.02, 0.19), 0.0025, tris, colour if callable(colour) else flat(colour), rigid("Head"), shade=shade)

    def pants_body(self, P) -> np.ndarray:
        d = ell(P, (0.002, -0.004, 0.905), (0.132, 0.098, 0.098))
        for s in (-1.0, 1.0):
            d = smin(d, ell(P, (s * 0.064, -0.048, 0.872), (0.074, 0.064, 0.082)), 0.04)
        legs = []
        for k, s in SIDES.items():
            h, kn, an = self.HIP[k], self.KNEE[k], self.ANKLE[k]
            leg = cone(P, h + v3(s * 0.004, 0, -0.020), kn, 0.084, 0.056)
            leg = smin(leg, ell(P, h * 0.6 + kn * 0.4 + v3(0, 0.014, 0), (0.066, 0.070, 0.150)), 0.05)
            leg = smin(leg, cone(P, kn, an + v3(0, 0, 0.030), 0.053, 0.047), 0.03)
            leg = smin(leg, ell(P, kn * 0.62 + an * 0.38 + v3(s * 0.003, -0.020, 0), (0.049, 0.050, 0.105)), 0.04)
            legs.append(leg)
        return smin(d, smin(legs[0], legs[1], 0.012), 0.045)

    def pants(self, P) -> np.ndarray:
        x, y, z = P.T
        d = self.pants_body(P)
        for k, s in SIDES.items():
            on = np.where(s * x > 0.0, 1.0, 0.0)
            kn, an = self.KNEE[k], self.ANKLE[k]
            a = np.arctan2(y - kn[1], s * (x - kn[0]))
            d -= on * 0.0020 * bell(z, kn[2] - 0.020, 0.045) * np.sin(92.0 * z + 1.9 * np.cos(a + 0.9))
            a = np.arctan2(y - an[1], s * (x - an[0]))
            d -= on * 0.0040 * bell(z, 0.205, 0.050) * np.sin(105.0 * z + 2.2 * np.sin(a) + s)
            # Whiskers dragging from the crotch across the hip.
            u = z - 0.845 - 0.55 * np.abs(x)
            d -= on * 0.0036 * bell(u, 0.0, 0.045) * smoothstep(0.0, 0.05, y) * np.sin(120.0 * u)
        return smax(d, 0.118 - z, 0.005)

    def cuffs(self, P) -> np.ndarray:
        d = np.full(len(P), 1e3)
        for k in SIDES:
            c = self.KNEE[k] * 0.06 + self.ANKLE[k] * 0.94
            q = P - c
            ring = np.hypot(q[:, 0], q[:, 1]) - 0.0555 - 0.0015 * np.sin(4.0 * np.arctan2(q[:, 1], q[:, 0]))
            d = np.minimum(d, smax(ring, np.abs(P[:, 2] - 0.138) - 0.021, 0.011))
        return d

    def foot_local(self, P, k: str) -> np.ndarray:
        a = -SIDES[k] * math.radians(self.TOE_OUT[k])
        q = P - v3(self.ANKLE[k][0], self.ANKLE[k][1], 0.0)
        c, s = math.cos(a), math.sin(a)
        return np.column_stack([q[:, 0] * c + q[:, 1] * s, -q[:, 0] * s + q[:, 1] * c, q[:, 2]])

    def outsole(self, Q, grow: float, side: float) -> np.ndarray:
        """Plan-view sneaker outline: round heel, waisted arch, wide ball."""
        plan = np.column_stack([Q[:, 0], Q[:, 1], np.zeros(len(Q))])
        d = cone(plan, (0, -0.035, 0), (side * 0.004, 0.060, 0), 0.032, 0.036)
        return smin(d, cone(plan, (side * 0.003, 0.085, 0), (-side * 0.005, 0.122, 0), 0.043, 0.036), 0.05) - grow

    def shoes_upper(self, P) -> np.ndarray:
        d = np.full(len(P), 1e3)
        for k, s in SIDES.items():
            q = self.foot_local(P, k)
            u = cone(q, (0, -0.030, 0.048), (0, 0.004, 0.088), 0.038, 0.040)
            u = smin(u, cone(q, (0, 0.020, 0.060), (-s * 0.002, 0.110, 0.036), 0.038, 0.032), 0.04)
            u = smin(u, ell(q, (-s * 0.003, 0.108, 0.034), (0.044, 0.052, 0.030)), 0.02)
            u = smax(u, self.outsole(q, 0.001, s), 0.012)
            u = smax(u, 0.016 - q[:, 2], 0.004)
            d = np.minimum(d, smax(u, q[:, 2] - 0.112, 0.008))
        return d

    def shoes_sole(self, P) -> np.ndarray:
        d = np.full(len(P), 1e3)
        for k, s in SIDES.items():
            q = self.foot_local(P, k)
            toe = 0.030 + 0.010 * smoothstep(0.09, 0.15, q[:, 1])
            d = np.minimum(d, smax(smax(self.outsole(q, 0.0055, s), q[:, 2] - toe, 0.007), -q[:, 2], 0.004))
        return d

    def shoe_trim(self, P) -> np.ndarray:
        d = np.full(len(P), 1e3)
        for k in SIDES:
            q = self.foot_local(P, k)
            for y, z in ((0.040, 0.0945), (0.058, 0.0865), (0.076, 0.0775)):
                lace = catmull([(-0.022, y + 0.004, z - 0.010), (0, y, z), (0.022, y + 0.004, z - 0.010)], 5)
                d = np.minimum(d, tube(q, lace, [0.0040] * 5))
            d = np.minimum(d, ell(q, (0, -0.066, 0.066), (0.016, 0.010, 0.022)))
        return d

    def hand_frame(self, k: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(thumb side, palm normal, finger direction). The palm faces the thigh at rest."""
        f = self.FORE_DIR[k]
        lat = unit(v3(0, 1, 0) - f * f[1])
        n = np.cross(f, lat)
        return lat, (n if n[0] * SIDES[k] < 0.0 else -n), f

    def hand_points(self, k: str) -> tuple[list, list]:
        lat, n, f = self.hand_frame(k)

        def w(x, y, z):
            return self.WRIST[k] + lat * x + n * y + f * z

        fingers = []
        spec = [(0.0255, 0.086, 0.070, 13.0, 7.0), (0.0085, 0.091, 0.078, 3.5, 5.0), (-0.0090, 0.087, 0.072, -6.0, 8.0), (-0.0255, 0.078, 0.057, -17.0, 11.0)]
        for x, z, ln, splay, curl in spec:
            pts, p = [(x * 0.52, 0.0, 0.016), (x, -0.001, z)], np.array([x, -0.001, z])
            bend = 0.0
            for part in (0.44, 0.31, 0.25):
                bend += math.radians(curl + self.GRIP[k])
                sp = math.radians(splay * (1.0 - self.GRIP[k] / 90.0))
                p = p + ln * part * np.array([math.sin(sp) * math.cos(bend), math.sin(bend), math.cos(sp) * math.cos(bend)])
                pts.append(tuple(p))
            fingers.append([w(*q) for q in pts])
        thumb = [w(0.016, 0.006, 0.020), w(0.038, 0.013, 0.046), w(0.055, 0.016, 0.071), w(0.063, 0.015, 0.093)]
        if self.GRIP[k] > 30:
            thumb = [w(0.016, 0.006, 0.020), w(0.036, 0.020, 0.046), w(0.028, 0.038, 0.066), w(0.008, 0.045, 0.074)]
        return fingers, thumb

    def arm_skin(self, P, k: str) -> np.ndarray:
        lat, n, f = self.hand_frame(k)
        sh, el, wr = self.SHOULDER[k], self.ELBOW[k], self.WRIST[k]
        d = cone(P, sh + 0.060 * self.ARM_DIR[k], el, 0.0385, 0.0325)
        d = smin(d, ell(P, sh * 0.45 + el * 0.55 + v3(0, 0.008, 0), (0.0345, 0.0375, 0.070), rot=(0, -SIDES[k] * ARM_REST_DEG, 0)), 0.03)
        d = smin(d, cone(P, el, el * 0.62 + wr * 0.38 + n * -0.002, 0.0320, 0.0325), 0.030)
        d = smin(d, cone(P, el * 0.62 + wr * 0.38, wr, 0.0315, 0.0210), 0.03)
        d = smin(d, ell(P, el + v3(0, -0.026, 0), (0.015, 0.013, 0.018)), 0.020)
        fingers, thumb = self.HANDS[k]
        palm = np.full(len(P), 1e3)
        for pts in fingers:
            palm = smin(palm, cone(P, pts[0], pts[1], 0.0130, 0.0112), 0.010)
        palm = smin(palm, cone(P, thumb[0], thumb[1], 0.0150, 0.0135), 0.014)
        palm = smin(palm, cone(P, wr, wr + f * 0.030, 0.0205, 0.0165), 0.016)
        d = smin(d, palm, 0.016)
        for i, pts in enumerate(fingers):
            r = (0.0098, 0.0101, 0.0097, 0.0084)[i]
            d = smin(d, tube(P, pts[1:], (r * 1.05, r, r * 0.95, r * 0.78)), 0.0055)
        d = smin(d, tube(P, thumb[1:], (0.0128, 0.0112, 0.0088)), 0.008)
        if self.LONG_SLEEVES:
            d = smax(d, -0.030 - (P - wr) @ f, 0.003)
        if self.BARE_ARMS:
            return smin(d, cone(P, sh, el, 0.0455, 0.0330), 0.020)
        # Nothing inside the sleeve: hidden skin would push through when the arm lifts.
        return smax(d, 0.126 - (P - sh) @ self.ARM_DIR[k], 0.003)

    def mouth_top(self, x) -> np.ndarray:
        u = np.clip(np.abs(x) / self.MOUTH_W, 0, 1)
        return -0.0570 + 0.0100 * u**2

    def mouth_bottom(self, x) -> np.ndarray:
        u = np.clip(np.abs(x) / self.MOUTH_W, 0, 1)
        return self.mouth_top(x) - 0.0205 * (1.0 - u**3.0)

    def eye_open(self, H, k: str) -> np.ndarray:
        """Almond opening in the front view, tilted up at the outer corner. Negative inside."""
        x = (H[:, 0] - self.EYE[k][0]) * SIDES[k]
        z = H[:, 2] - self.EYE[k][2] - 0.10 * x
        x, z = x / self.EYE_SIZE, z / self.EYE_SIZE
        u = np.clip(x / 0.0220, -1.4, 1.4)
        return self.EYE_SIZE * np.maximum(z - 0.0126 * (1.0 - np.abs(u) ** 2.3), -0.0100 * (1.0 - u * u) - z)

    def face_form(self, H) -> np.ndarray:
        d = ell(H, self.SKULL_C, self.SKULL_R)
        d = smin(d, ell(H, (0, 0.022, -0.034), (0.0585 * self.FACE_W, 0.0720, 0.0890 - self.CHIN_UP)), 0.035)
        for s in (-1.0, 1.0):
            d = smin(d, cone(H, (s * 0.044 * self.JAW_W, -0.004, -0.055), (s * 0.009 * self.CHIN_W, 0.056, -0.104 + self.CHIN_UP), 0.0190, 0.0160), 0.025)
            d = smin(d, ell(H, (s * 0.0220, 0.0420, -0.0550), (0.0325 * self.FACE_W, 0.0390, 0.0390)), 0.022)
            d = smin(d, ell(H, (s * 0.0415, 0.0550, -0.0250), (0.0235 * self.CHEEK, 0.0220 * self.CHEEK, 0.0175)), 0.022)
            d = smin(d, ell(H, (s * 0.0330, 0.0790, 0.0330), (0.0260, 0.0130, 0.0100)), 0.018)
        d = smin(d, ell(H, (0, 0.0690, -0.1040 + self.CHIN_UP), (0.0165 * self.CHIN_W, 0.0155, 0.0150)), 0.020)
        for k in SIDES:
            d = smax(d, -ell(H, self.EYE[k] + v3(0, 0.0370, 0.0010), (0.0240, 0.0160, 0.0170)), 0.018)
            d = smin(d, norm(H - self.EYE[k]) - self.EYE_R * 1.10, 0.008)
        nose = tube(H, [v3(0, 0.0850, 0.0120), v3(0, 0.0945, -0.0100), v3(0, 0.1045, -0.0245)], [0.0070 * self.NOSE, 0.0078 * self.NOSE, 0.0104 * self.NOSE])
        for s in (-1.0, 1.0):
            nose = smin(nose, ell(H, (s * 0.0105, 0.0960, -0.0305), (0.0078, 0.0095, 0.0072)), 0.007)
        return smin(d, nose, 0.014)

    def face_y(self, x: float, z: float) -> float:
        """Front surface of the uncut face at (x, z), by sphere tracing along -Y."""
        y = 0.20
        for _ in range(60):
            y -= 0.8 * float(self.face_form(np.array([[x, y, z]]))[0])
        return y

    def mouth_region(self, H) -> np.ndarray:
        x, z = H[:, 0], H[:, 2]
        return np.maximum(np.maximum(z - self.mouth_top(x), self.mouth_bottom(x) - z), np.abs(x) - self.MOUTH_W)

    def ears(self, H) -> np.ndarray:
        d = np.full(len(H), 1e3)
        for s in (-1.0, 1.0):
            rot = (-10.0, 0.0, s * 24.0)
            e = ell(H, (s * 0.0905, -0.0100, -0.0100), (0.0085, 0.0195, 0.0290), rot=rot)
            e = smax(e, -ell(H, (s * 0.1010, -0.0060, -0.0060), (0.0085, 0.0105, 0.0170), rot=rot), 0.005)
            d = np.minimum(d, smin(e, ell(H, (s * 0.0850, 0.0000, -0.0310), (0.0070, 0.0080, 0.0090)), 0.008))
        return d

    def head_skin(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        d = smin(self.face_form(H), self.ears(H), 0.008)
        for k in SIDES:
            d = smax(d, -np.maximum(self.eye_open(H, k), self.EYE[k][1] - H[:, 1]), 0.0022)
        d = smax(d, -np.maximum(self.mouth_region(H), 0.056 - H[:, 1]), 0.0030)
        neck = cone(P, (0, -0.018, 1.345), (0, -0.006, 1.480), 0.0500, 0.0450)
        for s in (-1.0, 1.0):
            neck = smin(neck, cone(P, (s * 0.014, 0.034, 1.372), (s * 0.050, -0.006, 1.492), 0.0085, 0.0120), 0.022)
            neck = smin(neck, cone(P, (s * 0.018, 0.040, 1.362), (s * 0.105, 0.016, 1.362), 0.0080, 0.0080), 0.016)
        chest = np.maximum(self.torso_core(P) + 0.0085, 1.300 - P[:, 2])
        body = smin(neck, chest, 0.030)
        # Outside the scoop the skin must stay under the shirt.
        body = smax(body, np.minimum(np.minimum(self.torso_core(P) + 0.0075, self.neck_cut(P) - 0.001), 1.440 - P[:, 2]), 0.002)
        return smin(d, body, 0.016)

    def lips(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        d = np.full(len(H), 1e3)
        for curve, r, lift in ((self.mouth_top, 0.0022, 0.0006), (self.mouth_bottom, 0.0031, -0.0006)):
            xs = np.linspace(-self.MOUTH_W, self.MOUTH_W, 13)
            pts = [v3(x, self.face_y(x, float(curve(x)) + lift) - 0.0010, float(curve(x)) + lift) for x in xs]
            bow = 1.0 - 0.18 * np.exp(-((xs / 0.0035) ** 2)) * (lift > 0)
            d = smin(d, tube(H, pts, r * bow * (0.30 + 0.70 * np.sqrt(np.clip(1 - (xs / self.MOUTH_W) ** 2, 0, 1)))), 0.002)
        return d

    def teeth(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        arc = np.hypot(H[:, 0], (H[:, 1] - 0.044) * 1.02) - 0.0375
        edge = np.maximum(H[:, 2] - self.mouth_top(H[:, 0]) - 0.004, self.mouth_top(H[:, 0]) - 0.0100 - H[:, 2])
        return smax(smax(np.abs(arc) - 0.0030, edge, 0.002), 0.050 - H[:, 1], 0.002)

    def tongue(self, P) -> np.ndarray:
        return ell(P - self.HEAD_C, (0, 0.0630, -0.0800), (0.0190, 0.0170, 0.0085), rot=(-12, 0, 0))

    def brows(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        return np.minimum(*(tube(H, catmull(self.BROW_PTS[k], 9), np.interp(np.linspace(0, 1, 9), [0, 0.3, 1], [0.0024, 0.0034, 0.0012])) for k in SIDES))

    def lashes(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        d = np.full(len(H), 1e3)
        for k, s in SIDES.items():
            pts = []
            for u in np.linspace(-0.94, 1.10, 11):
                x = 0.0220 * u * self.EYE_SIZE
                z = 0.0126 * self.EYE_SIZE * (1.0 - min(abs(u), 1.0) ** 2.3) + 0.10 * x + (0.0016 if u > 1 else 0.0)
                y = math.sqrt(max((self.EYE_R * 1.10) ** 2 - x * x - z * z, 1e-6))
                pts.append(self.EYE[k] + v3(s * x, y + 0.0004, z))
            d = np.minimum(d, tube(H, pts, np.interp(np.linspace(0, 1, 11), [0, 0.6, 1], [0.0009, 0.0021, 0.0011])))
        return d

    def hair(self, P) -> np.ndarray:
        H = P - self.HEAD_C
        cap = ell(H, self.SKULL_C, self.SKULL_R * 1.075)
        # Hairline: forehead, temple, over the ear, and down to the nape.
        line = H[:, 2] - np.interp(H[:, 1], [-0.12, -0.06, -0.01, 0.02, 0.05, 0.075, 0.10], [-0.050, -0.046, 0.012, 0.034, 0.062, 0.088, 0.110])
        d = smax(cap, -line, 0.010)
        for i, (pts, radii) in enumerate(self.LOCKS):
            lo, hi = pts.min(0) - 0.05, pts.max(0) + 0.05
            near = np.all((H > lo) & (H < hi), axis=1)
            if near.any():
                d[near] = smin(d[near], tube(H[near], pts, radii), 0.016 if i < self.COMBED else 0.0050)
        return d

    def body_weights(self, P) -> np.ndarray:
        x, _, z = P.T
        w = np.zeros((len(P), len(BONES)))
        up = smoothstep(0.885, 1.020, z)
        chest = smoothstep(1.030, 1.190, z)
        head = smoothstep(1.395, 1.462, z + 0.25 * (P[:, 1] + 0.01))
        torso_d = self.torso_core(P)
        arm_total = np.zeros(len(P))
        for k, s in SIDES.items():
            arm_d = cone(P, self.SHOULDER[k], self.ELBOW[k], 0.050, 0.040)
            arm_d = np.minimum(arm_d, cone(P, self.ELBOW[k], self.WRIST[k] + 0.18 * self.FORE_DIR[k], 0.040, 0.040))
            arm = smoothstep(-0.040, 0.046, torso_d - arm_d) * (s * x > 0.04)
            mid = unit(self.ARM_DIR[k] + self.FORE_DIR[k])
            fore = smoothstep(-0.050, 0.050, (P - self.ELBOW[k]) @ mid)
            hand = smoothstep(-0.022, 0.018, (P - self.WRIST[k]) @ self.FORE_DIR[k])
            w[:, BI["UpperArm" + k]] = arm * (1 - fore)
            w[:, BI["Forearm" + k]] = arm * fore * (1 - hand)
            w[:, BI["Hand" + k]] = arm * fore * hand
            arm_total += arm
            clav = 0.75 * smoothstep(0.035, 0.125, s * x) * smoothstep(1.235, 1.330, z)
            w[:, BI["Clavicle" + k]] = (1 - arm) * clav * (1 - head)
        rest = np.clip(1.0 - arm_total - w[:, BI["ClavicleL"]] - w[:, BI["ClavicleR"]], 0, 1)
        w[:, BI["Head"]] = rest * head
        w[:, BI["Chest"]] = rest * (1 - head) * chest
        w[:, BI["Torso"]] = rest * (1 - head) * (1 - chest) * up
        low = rest * (1 - head) * (1 - chest) * (1 - up)
        right = smoothstep(-0.022, 0.022, x)
        for k, share in (("L", 1 - right), ("R", right)):
            thigh = smoothstep(self.HIP[k][2] + 0.030, self.HIP[k][2] - 0.085, z)
            shin = smoothstep(self.KNEE[k][2] + 0.050, self.KNEE[k][2] - 0.050, z)
            foot = smoothstep(0.112, 0.086, z)
            w[:, BI["Legs"]] += low * share * (1 - thigh)
            w[:, BI["Thigh" + k]] = low * share * thigh * (1 - shin)
            w[:, BI["Shin" + k]] = low * share * thigh * shin * (1 - foot)
            w[:, BI["Foot" + k]] = low * share * thigh * shin * foot
        return w

    def foot_weights(self, P) -> np.ndarray:
        w = np.zeros((len(P), len(BONES)))
        w[:, BI["FootL"]] = P[:, 0] < 0
        w[:, BI["FootR"]] = P[:, 0] >= 0
        return w

    def occlusion(self, V: np.ndarray, N: np.ndarray) -> np.ndarray:
        """Soft painted contact shade: how much room the body leaves along the normal."""
        total = np.zeros(len(V))
        for h, weight in ((0.012, 0.35), (0.030, 0.35), (0.065, 0.30)):
            d = np.min([eval_field(f, V + N * h) for f in self.occluders()], axis=0)
            total += weight * np.clip(d / h, 0, 1)
        return total

    def skin_colour(self, V, N) -> np.ndarray:
        H = V - self.HEAD_C
        t = np.zeros(len(V))
        for s in (-1.0, 1.0):
            t = np.maximum(t, 0.55 * np.exp(-((norm((H - v3(s * 0.050, 0.070, -0.030)) / v3(0.024, 0.030, 0.018))) ** 2)))
            t = np.maximum(t, 0.35 * smoothstep(0.084, 0.096, s * H[:, 0]) * (H[:, 2] < 0.03) * (H[:, 2] > -0.05))
        t = np.maximum(t, 0.38 * np.exp(-((norm(H - v3(0, 0.110, -0.028)) / 0.014) ** 2)))
        for k in SIDES:
            for pts in self.HANDS[k][0]:
                t = np.maximum(t, 0.22 * np.exp(-((norm(V - pts[-1]) / 0.016) ** 2)))
            t = np.maximum(t, 0.16 * np.exp(-((norm(V - self.ELBOW[k] + v3(0, 0.03, 0)) / 0.026) ** 2)))
        rgb = mix(self.SKIN, self.SKIN_BLUSH, t)
        inside = (self.mouth_region(H) < 0.0012) & (H[:, 1] > 0.045) & (self.face_form(H) < -0.0022)
        rgb[inside] = self.MOUTH
        return rgb

    def hair_colour(self, V, N) -> np.ndarray:
        H = V - self.HEAD_C
        sheen = np.exp(-(((H[:, 2] - 0.088 + 0.25 * H[:, 1]) / 0.022) ** 2)) * 0.45
        tips = smoothstep(0.02, -0.11, H[:, 2]) * 0.55
        return mix(self.HAIR, self.HAIR_LIGHT, np.clip(np.maximum(sheen, tips), 0, 1))

    def denim_colour(self, V, N) -> np.ndarray:
        t = np.zeros(len(V))
        for k in SIDES:
            t = np.maximum(t, 0.50 * np.exp(-((norm((V - self.KNEE[k] - v3(0, 0.045, 0.01)) / v3(0.045, 0.04, 0.085))) ** 2)))
            mid = self.HIP[k] * 0.55 + self.KNEE[k] * 0.45 + v3(0, 0.07, 0)
            t = np.maximum(t, 0.40 * np.exp(-((norm((V - mid) / v3(0.045, 0.05, 0.15))) ** 2)))
        return mix(self.DENIM, self.DENIM_FADE, t)

    def trim_shoe_colour(self, V, N) -> np.ndarray:
        heel = np.zeros(len(V), bool)
        for k, m in side_of(V):
            heel |= m & (self.foot_local(V, k)[:, 1] < -0.03)
        return np.where(heel[:, None], np.asarray(self.SHOE_ACCENT), np.asarray(self.SHOE_ACCENT) * 0.97)

    def disc(self, k: str, r0: float, r1: float, lift: float, rgb, n: int = 16, off=(0.0, 0.0)) -> tuple:
        """Concentric iris ring that hugs the eyeball, slightly proud of it."""
        gaze = unit(v3(-SIDES[k] * 0.035, 1.0, 0.01))
        right = unit(np.cross(gaze, v3(0, 0, 1)))
        up = np.cross(right, gaze)
        c = self.HEAD_C + self.EYE[k]
        V, R = [], self.EYE_R * lift
        for r in (r0, r1):
            for i in range(n):
                a = 2 * math.pi * i / n
                p = right * (r * math.cos(a) + off[0]) + up * (r * math.sin(a) + off[1])
                V.append(c + p + gaze * math.sqrt(R * R - p @ p))
        V = np.array(V)
        T = [(i, (i + 1) % n, n + (i + 1) % n) for i in range(n)] + [(i, n + (i + 1) % n, n + i) for i in range(n)]
        T = [t for t in T if r0 > 0 or len({tuple(np.round(V[j], 6)) for j in t}) == 3]
        T = np.array(T)
        N = (V - c) / norm(V - c)[:, None]
        fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
        flip = np.einsum("ij,ij->i", fn, N[T[:, 0]]) < 0
        T[flip] = T[flip][:, ::-1]
        return V, T, N, np.tile(np.asarray(rgb), (len(V), 1))

    def build_parts(self) -> list[tuple]:
        hc = self.HEAD_C
        parts = []

        # Outfits that ask for too much are thinned evenly to stay under MAX_TRIS.
        asked = []
        self.outfit(lambda *a, **_: asked.append(a[5]))
        room = MAX_TRIS - 1130 - self.SKIN_TRIS - self.HAIR_TRIS - 2 * self.ARM_TRIS
        fit = min(1.0, room / sum(asked))

        def add(name, fn, lo, hi, voxel, tris, colour, weights, density=None, shade=1.0, h=0.0012):
            V, T, N = mesh_field(fn, lo, hi, voxel, tris, density, h)
            ao = self.occlusion(V, N) if shade > 0 else np.ones(len(V))
            rgb = colour(V, N) * (1.0 - shade * 0.34 * (1.0 - ao))[:, None]
            rgb[:, 2] *= 1.0 + 0.05 * shade * (1 - ao)
            parts.append((V, T, N, rgb, weights(V)))
            print(f"  {name}: {len(T)} tris")

        def face_density(P):
            H = P - hc
            front = smoothstep(0.020, 0.060, H[:, 1]) * (np.abs(H[:, 0]) < 0.065) * (H[:, 2] > -0.095) * (H[:, 2] < 0.05)
            hidden = smoothstep(0.05, 0.09, H[:, 2]) + (H[:, 1] < -0.03) * (H[:, 2] > -0.03)
            return np.clip(0.45 + 0.55 * front - 0.40 * hidden, 0.02, 1.0)

        def hand_density(P):
            d = np.minimum(norm(P - self.WRIST["L"]), norm(P - self.WRIST["R"]))
            past = np.maximum((P - self.WRIST["L"]) @ self.FORE_DIR["L"] * (P[:, 0] < 0), (P - self.WRIST["R"]) @ self.FORE_DIR["R"] * (P[:, 0] > 0))
            return 0.35 + 0.65 * smoothstep(0.0, 0.03, past) * (d < 0.25)

        add("head", self.head_skin, hc + v3(-0.125, -0.135, -0.270), hc + v3(0.125, 0.135, 0.140), 0.0015, self.SKIN_TRIS, self.skin_colour, self.body_weights, face_density, shade=0.55, h=0.0009)
        for k, s in SIDES.items():
            pts = np.array([self.SHOULDER[k] + 0.05 * self.ARM_DIR[k], self.ELBOW[k], self.WRIST[k], *(p for f in self.HANDS[k][0] for p in f), *self.HANDS[k][1], *([self.SHOULDER[k]] if self.BARE_ARMS else [])])
            add(f"arm{k}", lambda P, k=k: self.arm_skin(P, k), pts.min(0) - 0.05, pts.max(0) + 0.05, 0.0018, self.ARM_TRIS, self.skin_colour, self.body_weights, hand_density)
        add("hair", self.hair, hc + v3(-0.125, -0.235, -0.155), hc + v3(0.125, 0.125, 0.150), 0.0020, self.HAIR_TRIS, self.hair_colour, rigid("Head"))
        self.outfit(lambda *a, **kw: add(*a[:5], int(a[5] * fit), *a[6:], **kw))
        lo, hi = hc + v3(-0.07, 0.03, -0.10), hc + v3(0.07, 0.12, 0.06)
        add("lips", self.lips, lo, hi, 0.0012, 320, flat(self.LIPS), rigid("Head"), shade=0.0, h=0.0006)
        add("teeth", self.teeth, lo, hi, 0.0012, 110, flat(self.TEETH), rigid("Head"), shade=0.0, h=0.0006)
        add("tongue", self.tongue, lo, hi, 0.0016, 60, flat(self.TONGUE), rigid("Head"), shade=0.0)
        add("brows", self.brows, lo, hi, 0.0013, 150, flat(self.BROW), rigid("Head"), shade=0.0, h=0.0006)
        add("lashes", self.lashes, lo, hi, 0.0009, 170, flat(self.LASH), rigid("Head"), shade=0.0, h=0.0005)

        head_w = rigid("Head")
        for k in SIDES:
            V, T, N = mesh_field(lambda P, k=k: norm(P - self.HEAD_C - self.EYE[k]) - self.EYE_R, hc + self.EYE[k] - 0.029, hc + self.EYE[k] + 0.029, 0.0026, 170)
            front = (V[T] - hc - self.EYE[k])[:, :, 1].min(1) > 0.004
            used, inv = np.unique(T[front], return_inverse=True)
            V, N, T = V[used], N[used], inv.reshape(-1, 3)
            H = V - hc - self.EYE[k]
            lid = smoothstep(0.003, 0.012, H[:, 2])
            parts.append((V, T, N, mix(self.SCLERA, np.asarray(self.SCLERA) * 0.80, lid), head_w(V)))
            for r0, r1, lift, rgb in ((0.0112, 0.0134, 1.020, self.IRIS_RIM), (0.0060, 0.0112, 1.022, self.IRIS), (0.0, 0.0060, 1.022, self.PUPIL)):
                V, T, N, C = self.disc(k, r0, r1, lift, rgb)
                parts.append((V, T, N, C, head_w(V)))
            V, T, N, C = self.disc(k, 0.0, 0.0024, 1.040, (1.0, 1.0, 1.0), n=8, off=(0.0040, 0.0044))
            parts.append((V, T, N, C, head_w(V)))
        return parts

    def build_armature(self) -> bpy.types.Object:
        arm = bpy.data.armatures.new(f"{self.ASSET_ID}_rig")
        rig = bpy.data.objects.new(f"{self.ASSET_ID}_rig", arm)
        bpy.context.collection.objects.link(rig)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")

        def bone(name, head, tail, parent=None):
            b = arm.edit_bones.new(name)
            b.head, b.tail = Vector(self.warped(head)) * self.SCALE, Vector(self.warped(tail)) * self.SCALE
            b.parent = arm.edit_bones[parent] if parent else None
            b.use_deform = name != "Root"

        bone("Root", (0, 0, 0), (0, 0, 0.2))
        bone("Legs", (0, 0, 0.890), (0, 0, 0.790), "Root")
        bone("Torso", (0, 0, 0.890), (0, 0, 1.080), "Root")
        bone("Chest", (0, 0, 1.100), (0, 0, 1.330), "Torso")
        bone("Head", (0, -0.010, 1.420), (0, -0.010, 1.620), "Chest")
        for k, s in SIDES.items():
            bone(f"Thigh{k}", self.HIP[k], self.KNEE[k], "Legs")
            bone(f"Shin{k}", self.KNEE[k], self.ANKLE[k], f"Thigh{k}")
            bone(f"Foot{k}", self.ANKLE[k], self.ANKLE[k] + v3(0, 0.10, 0), f"Shin{k}")
            bone(f"Clavicle{k}", (s * 0.020, 0, 1.360), self.SHOULDER[k], "Chest")
            bone(f"UpperArm{k}", self.SHOULDER[k], self.ELBOW[k], f"Clavicle{k}")
            bone(f"Forearm{k}", self.ELBOW[k], self.WRIST[k], f"UpperArm{k}")
            bone(f"Hand{k}", self.WRIST[k], self.WRIST[k] + 0.09 * self.FORE_DIR[k], f"Forearm{k}")
        bpy.ops.object.mode_set(mode="OBJECT")
        for pb in rig.pose.bones:
            pb.rotation_mode = "QUATERNION"
        return rig

    def build_object(self, parts: list[tuple], rig: bpy.types.Object, mat: bpy.types.Material) -> bpy.types.Object:
        off, Vs, Ts = 0, [], []
        for V, T, *_ in parts:
            Vs.append(V)
            Ts.append(T + off)
            off += len(V)
        V, T = np.vstack(Vs), np.vstack(Ts)
        N, C, W = (np.vstack([p[i] for p in parts]) for i in (2, 3, 4))
        V = self.warp(V, W[:, BI["Head"]]) * self.SCALE
        area = norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]))
        T = T[area > 1e-10]

        me = bpy.data.meshes.new(self.ASSET_ID)
        me.from_pydata(V.tolist(), [], T.tolist())
        loops = np.empty(len(me.loops), dtype=int)
        me.loops.foreach_get("vertex_index", loops)
        uv = np.array([base._uv_from_pos(Vector(p)) for p in V])
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv[loops].ravel())
        col = me.color_attributes.new("Col", "BYTE_COLOR", "CORNER")
        rgba = np.ones((len(loops), 4))
        rgba[:, :3] = np.clip(C / base.TEX_MEAN_SRGB, 0.0, 1.0)[loops]
        col.data.foreach_set("color_srgb", rgba.ravel())
        me.color_attributes.active_color = col
        me.color_attributes.render_color_index = 0
        me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), dtype=bool))
        me.normals_split_custom_set_from_vertices(N.tolist())
        me.materials.append(mat)

        obj = bpy.data.objects.new(self.ASSET_ID, me)
        bpy.context.collection.objects.link(obj)
        keep = np.argsort(-W, axis=1)[:, :4]
        top = np.take_along_axis(W, keep, 1)
        top[top < 0.01] = 0.0
        top /= top.sum(1, keepdims=True)
        groups = [obj.vertex_groups.new(name=b) for b in BONES]
        for vi in range(len(V)):
            for bi, w in zip(keep[vi], top[vi]):
                if w > 0:
                    groups[bi].add([vi], float(w), "REPLACE")
        obj.parent = rig
        obj.modifiers.new("rig", "ARMATURE").object = rig
        return obj

    def arm_pose(self, k: str, aim, bend, flex: float, sway: float = 0.0, nod: float = 0.0) -> dict[str, Matrix]:
        """Aim the upper arm along `aim`, folding the elbow by `flex` degrees toward `bend`."""
        a0 = unit(self.ARM_DIR[k])
        b0 = v3(0, 1, 0)
        a1 = unit(np.asarray(aim, float))
        b1 = np.asarray(bend, float)
        b1 = unit(b1 - a1 * (a1 @ b1))
        m0 = np.column_stack([a0, b0, np.cross(a0, b0)])
        m1 = np.column_stack([a1, b1, np.cross(a1, b1)])
        lat, n, _ = self.hand_frame(k)
        return {
            f"UpperArm{k}": Matrix((m1 @ m0.T).tolist()),
            f"Forearm{k}": axis_rot(np.cross(a0, b0), flex),
            f"Hand{k}": axis_rot(n, sway) @ axis_rot(lat, nod),
        }

    def reach(self, k: str, wrist, pole, nod: float = 0.0) -> dict:
        """Put the wrist at a rest-space point, with the elbow toward `pole`."""
        l1, l2 = (np.linalg.norm(b[k] - a[k]) for a, b in ((self.SHOULDER, self.ELBOW), (self.ELBOW, self.WRIST)))
        to = np.asarray(wrist, float) - self.SHOULDER[k]
        dist = min(np.linalg.norm(to), (l1 + l2) * 0.999)
        u, pole = unit(to), np.asarray(pole, float)
        c = (l1 * l1 + dist * dist - l2 * l2) / (2 * l1 * dist)
        aim = u * c + unit(pole - u * (pole @ u)) * math.sqrt(max(0.0, 1 - c * c))
        fore = unit(u * dist - aim * l1)
        return self.arm_pose(k, aim, fore, math.degrees(math.acos(np.clip(aim @ fore, -1, 1))) - 14.0, 0.0, nod)

    def idle_pose(self, t: float) -> dict:
        p = 2 * math.pi * t
        breath, sway = math.sin(2 * p), math.sin(p)
        pose = {"Torso": axis_rot((0, 1, 0), 1.2 * sway), "Chest": axis_rot((1, 0, 0), 0.8 * breath), "Head": axis_rot((0, 0, 1), 5 * sway) @ axis_rot((0, 1, 0), 2.5)}
        for k, s in SIDES.items():
            pose |= self.arm_pose(k, (s * 0.20, -0.03 + 0.02 * sway, -1.0), (-s * 0.25, 1, 0), 8 + 2 * breath, 0, 4)
            pose[f"Clavicle{k}"] = axis_rot((0, 1, 0), s * (3.0 - 0.8 * breath))
        return {"rot": pose, "drop": 0.002 * (1 - breath), "shift": 0.004 * sway}

    def wave_pose(self, t: float) -> dict:
        p = 2 * math.pi * t
        beat = 2 * p
        k, o = self.WAVE_ARM, "L" if self.WAVE_ARM == "R" else "R"
        m = SIDES[k]
        swing, lag, body = eased(beat), eased(beat - 0.75), math.sin(p - 0.3)
        pose = {
            "Torso": axis_rot((0, m, 0), -3.5 + 2.0 * body) @ axis_rot((0, 0, m), -4.0),
            "Chest": axis_rot((0, m, 0), -3.0 + 1.5 * body) @ axis_rot((1, 0, 0), 2.0),
            "Head": axis_rot((0, m, 0), 9.0 - 3.0 * body) @ axis_rot((1, 0, 0), 2.0 + 1.5 * math.sin(beat + 0.6)),
            f"Clavicle{k}": axis_rot((0, m, 0), -15.0 - 2.0 * lag),
            f"Clavicle{o}": axis_rot((0, m, 0), -3.0),
        }
        pose |= self.arm_pose(k, (m * 0.90, 0.24, 0.22 + 0.05 * lag), (-m * 0.18, 0.10, 1.0), self.WAVE_BEND + 20 * swing, -15 * m * lag, -7 * m)
        pose |= self.arm_pose(o, (-m * 0.26, -0.05 + 0.03 * body, -1.0), (m * 0.35, 1.0, 0.0), 22 + 4 * body, 0, 6 * m)
        return {"rot": pose, "drop": 0.006 + 0.005 * math.sin(beat), "shift": m * (0.014 + 0.008 * body)}

    def cheer_pose(self, t: float) -> dict:
        p = 2 * math.pi * t
        beat = 2 * p
        drive = 0.5 - 0.5 * math.cos(beat + 0.35 * math.sin(beat))
        late = 0.5 - 0.5 * math.cos(beat - 0.55)
        body = math.sin(p)
        pose = {
            "Torso": axis_rot((1, 0, 0), -5.0 + 7.0 * late) @ axis_rot((0, 1, 0), 2.5 * body),
            "Chest": axis_rot((1, 0, 0), 1.0 + 4.0 * drive) @ axis_rot((0, 0, 1), 4.0 * body),
            "Head": axis_rot((1, 0, 0), 2.0 + 4.0 * late) @ axis_rot((0, 1, 0), 5.0 * math.sin(p + 0.8)),
        }
        for k, s in SIDES.items():
            own = drive if k == "R" else 0.5 - 0.5 * math.cos(beat - 0.45 + 0.35 * math.sin(beat))
            pose[f"Clavicle{k}"] = axis_rot((0, 1, 0), -s * (14.0 + 9.0 * own))
            pose |= self.arm_pose(k, (s * (0.84 - 0.26 * own), 0.30, 0.34 + 0.58 * own), (-s * 0.25, 0.12, 1.0), 74 - 50 * own, -s * 6.0 * (1 - late), 8 - 16 * late)
        return {"rot": pose, "drop": 0.052 * (1.0 - drive), "shift": 0.006 * body}

    def solve_leg(self, k: str, move: np.ndarray, lift: float) -> tuple[Matrix, Matrix, Matrix]:
        """Two-bone IK that keeps the foot planted while the hips move."""
        h0, k0, a0 = (self.warped(j[k]) for j in (self.HIP, self.KNEE, self.ANKLE))
        hip, planted = h0 + move, a0 + v3(0, 0, lift)
        l1, l2 = np.linalg.norm(k0 - h0), np.linalg.norm(a0 - k0)
        to = planted - hip
        dist = min(np.linalg.norm(to), (l1 + l2) * 0.9995)
        u = unit(to)
        pole = unit(k0 - h0 - unit(a0 - h0) * ((k0 - h0) @ unit(a0 - h0)))
        pole = unit(pole - u * (pole @ u))
        c = (l1 * l1 + dist * dist - l2 * l2) / (2 * l1 * dist)
        knee = hip + l1 * (u * c + pole * math.sqrt(max(0.0, 1 - c * c)))
        r1 = Vector(k0 - h0).rotation_difference(Vector(knee - hip)).to_matrix()
        want = Vector(planted - knee)
        r2 = Vector(r1 @ Vector(a0 - k0)).rotation_difference(want).to_matrix() @ r1
        return r1, r1.inverted() @ r2, r2.inverted()

    def key_loops(self, rig: bpy.types.Object) -> None:
        rig.animation_data_create()
        for name, (frames, fn) in self.loops().items():
            action = bpy.data.actions.new(name)
            rig.animation_data.action = action
            for f in range(frames + 1):
                pose = fn((f % frames) / frames)
                move = Vector((pose["shift"], 0.0, -pose["drop"]))
                rots = dict(pose["rot"])
                for k in SIDES:
                    rots[f"Thigh{k}"], rots[f"Shin{k}"], rots[f"Foot{k}"] = self.solve_leg(k, np.array(move), pose.get("lift", 0.0))
                for pb in rig.pose.bones:
                    rest = pb.bone.matrix_local.to_3x3()
                    pb.rotation_quaternion = (rest.inverted() @ rots.get(pb.name, Matrix.Identity(3)) @ rest).to_quaternion()
                    pb.keyframe_insert("rotation_quaternion", frame=f)
                    if pb.name == "Root":
                        pb.location = rest.inverted() @ (move * self.SCALE)
                        pb.keyframe_insert("location", frame=f)
            track = rig.animation_data.nla_tracks.new()
            track.name = name
            track.strips.new(name, 0, action)
            rig.animation_data.action = None
        for pb in rig.pose.bones:
            pb.matrix_basis = Matrix.Identity(4)

    def export_gltf(self, rig, obj, folder: str) -> str:
        path = os.path.join(folder, f"{self.ASSET_ID}.gltf")
        bpy.context.scene.render.fps = FPS
        bpy.ops.object.select_all(action="DESELECT")
        for o in (rig, obj):
            o.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.export_scene.gltf(
            filepath=path, export_format="GLTF_SEPARATE", use_selection=True, export_yup=True, export_apply=False,
            export_texcoords=True, export_normals=True, export_materials="EXPORT", export_image_format="AUTO",
            export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_skins=True, export_all_influences=False,
            export_def_bones=False, export_rest_position_armature=True, export_animations=True,
            export_animation_mode="NLA_TRACKS", export_force_sampling=True, export_optimize_animation_size=True,
        )
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        for img in doc.get("images", []):
            stray = os.path.join(folder, img.get("uri", ""))
            if not img.get("uri", "").startswith("../") and os.path.isfile(stray):
                os.remove(stray)
            img["uri"], img["name"] = f"../textures/{base.TEX_NAME}", base.TEX_NAME
            img.pop("mimeType", None)
        for m in doc["materials"]:
            m["alphaMode"], m["doubleSided"] = "OPAQUE", False
            m["pbrMetallicRoughness"].update(metallicFactor=0.0, roughnessFactor=base.ROUGHNESS_MATTE, baseColorFactor=[1, 1, 1, 1])
            m.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}
        doc["extensionsUsed"] = sorted({*doc.get("extensionsUsed", []), "KHR_materials_specular"})
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
            f.write("\n")
        return path

    def verify_gltf(self, path: str) -> dict:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        prims = [p for m in doc["meshes"] for p in m["primitives"]]
        attrs = prims[0]["attributes"]
        tris = sum(doc["accessors"][p["indices"]]["count"] // 3 for p in prims)
        pos = doc["accessors"][attrs["POSITION"]]
        names = {n.get("name") for n in doc["nodes"]}
        assert tris <= MAX_TRIS, f"{tris} triangles over {MAX_TRIS}"
        assert len(prims) == 1 and len(doc["materials"]) == 1 and len(doc["skins"]) == 1
        assert "COLOR_0" in attrs and "COLOR_1" not in attrs and "JOINTS_0" in attrs and "JOINTS_1" not in attrs
        assert {"Legs", "Torso", "Head", "UpperArmL", "ForearmL", "UpperArmR", "ForearmR"} <= names
        assert abs(pos["min"][1]) < 0.01, f"soles at {pos['min'][1]:.4f}"
        clips = {a["name"]: round(max(doc["accessors"][s["input"]]["max"][0] for s in a["samplers"]), 3) for a in doc["animations"]}
        assert set(clips) == set(self.loops()), clips
        size = [round(b - a, 3) for a, b in zip(pos["min"], pos["max"])]
        print(f"VERIFIED {self.ASSET_ID}: tris={tris} verts={pos['count']} joints={len(doc['skins'][0]['joints'])} size={size} clips={clips}")
        # `footprint_radius_m` is the standing body; the A-pose arms would double it.
        return {
            "id": self.ASSET_ID, "pack": "penguin-pass", "kind": "crowd",
            "path": f"res://assets/penguin-pass/models/{self.ASSET_ID}.gltf", "license": "CC0-1.0",
            "triangles": tris, "height_m": round(pos["max"][1], 3), "footprint_radius_m": round((self.SHOULDER_X + 0.12) * self.SCALE, 3),
            "origin_at_base": True, "lift_m": 0.0, "up_axis": "Y", "scale": "1 unit = 1 metre.",
            "material_count": 1, "mesh_count": 1, "alpha_cutout": False, "vertex_color": True, "vertex_color_use_as_albedo": False,
            "aabb_min_m": [round(v, 3) for v in pos["min"]], "aabb_size_m": size,
            "surfaces": [{"material": "FanFabric", "triangles": tris, "transparency": "none", "alpha_scissor_threshold": None, "cull_disabled": False, "vertex_color": True}],
            "notes": f"Skinned spectator, one mesh on one armature, loops {', '.join(self.loops())}, faces glTF -Z. tools/models/{self.ASSET_ID}.py.",
        }

    def render_previews(self, path: str, mat: bpy.types.Material, only: set[str]) -> None:
        rig = import_fan(path, mat)
        for c in [rig, *rig.children]:
            c.hide_render = True

        def still(name, placements, cam, target, size, samples=48):
            copies = [copy_fan(rig, *p) for p in placements]
            bake_frame(copies)
            base.render_studio_scene(os.path.join(base.PREVIEW_DIR, f"{self.ASSET_ID}{name}.png"), cam, target, *size, samples=samples)
            for o in (o for g in copies for o in g):
                bpy.data.objects.remove(o, do_unlink=True)

        if "hero" in only:
            still("", [((0, 0, 0), 158, "Wave", 33)], (0.10, -3.55, 1.25), (0.07, 0, 0.98), (1000, 1250))
        up = float(self.warped(self.HEAD_C, 1.0)[2]) * self.SCALE - 1.560
        if "face" in only:
            still("_face", [((0, 0, 0), 164, "Wave", 33)], (0.02, -1.12, 1.60 + up), (0.02, 0, 1.52 + up), (1100, 1000), 64)
        if "turn" in only:
            spots = [((-1.35 + 0.90 * i, 0, 0), yaw, "Idle", 0) for i, yaw in enumerate((180, 140, 90, 0))]
            still("_turnaround", spots, (0, -6.2, 1.15), (0, 0, 0.90), (1700, 950))
        if "hands" in only:
            still("_hand", [((0, 0, 0), 170, "Wave", 33)], (-0.20, -1.15, 1.62), (-0.36, 0, 1.62), (900, 900))
        if "motion" in only:
            rows = [((-2.5 + 1.0 * i, 0, 1.0 * 0), 160, "Wave", 4 * i) for i in range(6)]
            still("_motion_wave", rows, (0, -8.6, 1.25), (0, 0, 1.02), (1800, 720))
            rows = [((-2.5 + 1.0 * i, 0, 0), 160, "Cheer", 3 * i) for i in range(6)]
            still("_motion_cheer", rows, (0, -8.6, 1.25), (0, 0, 1.05), (1800, 720))
        for clip in ("Wave", "Cheer"):
            if "gif" not in only:
                continue
            frames = self.loops()[clip][0]
            with tempfile.TemporaryDirectory() as tmp:
                for i, f in enumerate(range(0, frames, 2)):
                    copies = [copy_fan(rig, (0, 0, 0), 160, clip, f)]
                    bake_frame(copies)
                    base.render_studio_scene(os.path.join(tmp, f"{i:03d}.png"), (0.05, -4.1, 1.30), (0.05, 0, 1.04), 440, 560, samples=16)
                    for o in copies[0]:
                        bpy.data.objects.remove(o, do_unlink=True)
                out = os.path.join(base.PREVIEW_DIR, f"{self.ASSET_ID}_{clip.lower()}_frames")
                os.makedirs(out, exist_ok=True)
                for name in os.listdir(tmp):
                    with open(os.path.join(tmp, name), "rb") as src, open(os.path.join(out, name), "wb") as dst:
                        dst.write(src.read())

    def main(self) -> int:
        args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
        only = {"hero"}  # Review extras: face, turn, hands, motion, gif. Delete those pictures after the review.
        if "--only" in args:
            only = set(args[args.index("--only") + 1].split(","))
        base.clear_scene()
        mat = base.make_fan_material(base.ensure_texture(force=False))
        rig = self.build_armature()
        obj = self.build_object(self.build_parts(), rig, mat)
        self.key_loops(rig)
        path = self.export_gltf(rig, obj, tempfile.mkdtemp() if "--draft" in args else base.MODELS_DIR)
        row = self.verify_gltf(path)
        if "--draft" not in args:
            base.upsert_manifest([row])
        base.clear_scene()
        self.render_previews(path, mat, only)
        print(f"{self.ASSET_ID.upper()}_OK")
        return 0
