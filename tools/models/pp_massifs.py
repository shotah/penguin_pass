# SPDX-License-Identifier: CC0-1.0
"""Procedural Hero Alpine Mountain Massif Kit (`pp_massif_horn`, `ridge`, `wall`, `cirque`).

Authors 4 monumental, smooth-sculpted alpine mountain massif glTFs matching the
exact visual DNA, smooth shading, selective geological creases, and calibrated
palette of `pp_mount_penguin.py` (`docs/art-direction.md`, `docs/blender-assets.md`):

1. `pp_massif_horn` (~615-645 m span, +456 m peak, -80 m skirt, 4,836 tris):
   Iconic Matterhorn / Weisshorn sculpted pyramidal horn with 3 sweeping
   concave glacial arêtes reaching all the way into the valley apron, a proud
   asymmetric west shoulder buttress (~325 m), curving snow couloirs, and
   sculpted granite strata ribs.

2. `pp_massif_ridge` (~640-675 m span, +438 m main summit, -80 m skirt, 4,836 tris):
   Asymmetric Chamonix / Mont Blanc serrated granite massif — one unified broad
   alpine body crowned by a towering central aiguille (+438 m), two bold
   subordinate sculpted needles (+376 m west, +338 m east), curving glacial
   saddle cols, and sweeping diagonal snow gullies.

3. `pp_massif_wall` (~620-655 m span, +424 m summit, -80 m skirt, 4,836 tris):
   Monumental Eiger-style sheer cliff massif with a soaring diagonal snow
   cornice crest (+330 m West Bastion rising diagonally to +424 m Fortress Peak),
   bold projecting granite buttresses, tilted rock strata ledges, perched
   "White Spider" glacier snowfield, and sweeping snowy glacier back-slope.

4. `pp_massif_cirque` (~695-735 m span, +418 m & +376 m twin shoulders, -80 m skirt, 4,836 tris):
   Broad crescent glacial amphitheatre with twin sculpted horn shoulders
   cradling a smooth terraced alpine snow glacier bowl opening toward +Y
   (glTF -Z, facing the valley).

Technical contract:
- Smooth shading (`f.smooth = True`) across the entire mountain surface +
  gentle volume-preserving Taubin polish + selective `EdgeSplit` (`split_angle = 48°`)
  ONLY along genuine sharp glacial arêtes, cliff lips, and the flat -80 m base cap.
- Continuous per-vertex linear `COLOR_0` evaluated from slope, altitude, mesh
  curvature (concavity/convexity), strata waves, and smooth 3D FBM noise using
  the exact `pp_mount_penguin.py` alpine palette.
- Single opaque, single-sided matte material (`Rock`, roughness 0.96, metallic 0.0,
  specular 0.0) reusing `../textures/mount_penguin_rock.png` (never overwrites
  the texture and writes zero duplicate PNGs into `models/`).

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_massifs.py" -- --export
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ROCK_TEX_NAME = "mount_penguin_rock.png"
TEX_MEAN_SRGB = 0.940
SKIRT_Z = -80.0

# Uniform hexagonal-lattice circular disk:
# R = 26 -> 6*26^2 = 4,056 near-equilateral visible surface tris (~11.5 m spacing!)
# + 2 flared bedrock skirt rings (2 * 156 * 2 = 624 tris) + flat bottom cap (156 tris)
# = 4,836 triangles per massif (uniform density, zero polar pinching!)
HEX_RINGS = 26

# Exact calibrated alpine travel-poster palette from `pp_mount_penguin.py` (sRGB)
COL_SNOW_LIT = np.array([0.925, 0.948, 0.970])     # #ECF2F7 sunlit glacial snow
COL_SNOW_MID = np.array([0.825, 0.875, 0.928])     # #D2DFED clean snow midtone
COL_SNOW_SHADE = np.array([0.695, 0.770, 0.855])   # #B1C4DA cool alpine snow shadow

COL_GRANITE_HI = np.array([0.565, 0.612, 0.668])   # #909CAA sunlit granite ridge
COL_GRANITE_MID = np.array([0.455, 0.502, 0.562])  # #74808F alpine granite midtone
COL_GRANITE_DK = np.array([0.320, 0.372, 0.440])   # #525F70 cool shaded cliff face
COL_TALUS = np.array([0.275, 0.345, 0.355])        # #46585B lower pine-slate base blend


# ---------------------------------------------------------------------------
# Smooth Math & Quintic C2 3D Value Noise (matched to `pp_mount_penguin.py`)
# ---------------------------------------------------------------------------


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def sstep_np(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smax_np(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    """C1 smooth maximum for organic mountain shoulder / sub-peak fusion."""
    h = np.clip(0.5 + 0.5 * (b - a) / max(k, 1e-4), 0.0, 1.0)
    return a * (1.0 - h) + b * h + k * h * (1.0 - h)


def srgb_to_lin_np(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb_to_lin_scalar(c: float) -> float:
    c = clamp(c, 0.0, 1.0)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _hash3_np(ix: np.ndarray, iy: np.ndarray, iz: np.ndarray, salt: float) -> np.ndarray:
    v = np.sin(ix * 127.1 + iy * 311.7 + iz * 74.7 + salt * 19.19) * 43758.5453123
    return v - np.floor(v)


def fbm3_np(x: np.ndarray, y: np.ndarray, z: np.ndarray, salt: float = 0.0) -> np.ndarray:
    """Smooth low-frequency 3-octave 3D value noise with quintic C2 interpolation."""

    def _vnoise(px, py, pz, s):
        ix, iy, iz = np.floor(px), np.floor(py), np.floor(pz)
        tx, ty, tz = px - ix, py - iy, pz - iz
        sx = tx * tx * tx * (tx * (tx * 6.0 - 15.0) + 10.0)
        sy = ty * ty * ty * (ty * (ty * 6.0 - 15.0) + 10.0)
        sz = tz * tz * tz * (tz * (tz * 6.0 - 15.0) + 10.0)
        c000 = _hash3_np(ix, iy, iz, s)
        c100 = _hash3_np(ix + 1, iy, iz, s)
        c010 = _hash3_np(ix, iy + 1, iz, s)
        c110 = _hash3_np(ix + 1, iy + 1, iz, s)
        c001 = _hash3_np(ix, iy, iz + 1, s)
        c101 = _hash3_np(ix + 1, iy, iz + 1, s)
        c011 = _hash3_np(ix, iy + 1, iz + 1, s)
        c111 = _hash3_np(ix + 1, iy + 1, iz + 1, s)
        x00 = c000 + (c100 - c000) * sx
        x10 = c010 + (c110 - c010) * sx
        x01 = c001 + (c101 - c001) * sx
        x11 = c011 + (c111 - c011) * sx
        return (x00 + (x10 - x00) * sy) * (1.0 - sz) + (x01 + (x11 - x01) * sy) * sz

    return (
        0.64 * _vnoise(x, y, z, salt)
        + 0.26 * _vnoise(x * 2.03 + 3.1, y * 2.03 - 1.7, z * 2.03 + 5.3, salt + 11.7)
        + 0.10 * _vnoise(x * 4.07 - 2.3, y * 4.07 + 4.9, z * 4.07 - 3.1, salt + 29.3)
    )


def dist_to_segment_2d(
    px: np.ndarray,
    py: np.ndarray,
    ax: float,
    ay: float,
    bx: float,
    by: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (dist, t_along [0..1], signed_perp) from points (px, py) to segment A->B."""
    vx, vy = bx - ax, by - ay
    len2 = vx * vx + vy * vy + 1e-12
    t = np.clip(((px - ax) * vx + (py - ay) * vy) / len2, 0.0, 1.0)
    cx = ax + t * vx
    cy = ay + t * vy
    dx = px - cx
    dy = py - cy
    dist = np.hypot(dx, dy)
    seg_len = math.sqrt(len2)
    signed = (dx * (-vy) + dy * vx) / seg_len
    return dist, t, signed


def _outer_concave_ground(ur: np.ndarray, start_u: float = 0.50, power: float = 1.48) -> np.ndarray:
    """Preserves full peak/shoulder height inside `ur <= start_u`, then sweeps smoothly
    into the valley floor at `ur = 1.0` with a natural alpine talus slope (ZERO flat hat-brim!).

    At `t = 0`: value = 1.0, derivative = 0.0 (C1 smooth, zero shoulder shrinkage).
    At `t = 1`: value = 0.0, derivative = -power (clean grounded slope straight into -80 m skirt!).
    """
    t = np.clip((ur - start_u) / max(1.0 - start_u, 1e-4), 0.0, 1.0)
    return np.clip(1.0 - (t ** power), 0.0, 1.0)


def _alpine_pyramid_lobe(
    px: np.ndarray,
    py: np.ndarray,
    cx: float,
    cy: float,
    height: float,
    rx: float,
    ry: float,
    angle: float = 0.0,
    slope_pow: float = 1.06,
    tip_soft: float = 0.080,
) -> np.ndarray:
    """Broad, monumental concave-flanked alpine pyramid lobe (NOT a pinched needle!)."""
    ca, sa = math.cos(angle), math.sin(angle)
    dx = px - cx
    dy = py - cy
    lx = (dx * ca + dy * sa) / rx
    ly = (-dx * sa + dy * ca) / ry
    r = np.sqrt(lx * lx + ly * ly + tip_soft * tip_soft) - tip_soft
    r = np.maximum(0.0, r)
    return height * np.exp(-1.12 * (r ** slope_pow))


def _alpine_arete(
    px: np.ndarray,
    py: np.ndarray,
    ax: float,
    ay: float,
    za: float,
    bx: float,
    by: float,
    zb: float,
    width_a: float,
    width_b: float,
    curve_bow: float = 0.0,
    crest_soft: float = 6.0,
    power: float = 1.08,
) -> np.ndarray:
    """Sweeping curved alpine arête / granite buttress descending cleanly to the valley apron.

    Crisper crest (`crest_soft ~ 6 m`, `power ~ 1.08`) gives decisive sunlit-vs-shadow
    geological planes down every primary alpine ridge while staying smooth & organic!
    """
    _, t, signed = dist_to_segment_2d(px, py, ax, ay, bx, by)
    bow_shift = curve_bow * np.sin(t * math.pi)
    eff_perp = np.abs(signed - bow_shift)
    vx, vy = bx - ax, by - ay
    seg_len = math.hypot(vx, vy) + 1e-6
    along_raw = ((px - ax) * vx + (py - ay) * vy) / (seg_len * seg_len)
    end_over = np.maximum(0.0, np.maximum(-along_raw, along_raw - 1.0)) * seg_len
    d_eff = np.sqrt(eff_perp * eff_perp + end_over * end_over + crest_soft * crest_soft) - crest_soft
    w = width_a + (width_b - width_a) * (t ** 0.85)
    z_crest = zb + (za - zb) * ((1.0 - t) ** 1.15)
    profile = np.exp(-((np.maximum(0.0, d_eff) / w) ** power))
    return z_crest * profile


# ---------------------------------------------------------------------------
# Uniform Hexagonal-Lattice Circular Disk Mesh + Flared Bedrock Skirt
# ---------------------------------------------------------------------------


def _build_hex_disk_topology(
    n_rings: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[tuple[int, int, int]], list[int]]:
    """Build a 100% manifold, isotropic circular disk of `6 * n_rings^2` near-equilateral tris."""
    dirs = [(math.cos(s * math.pi / 3.0), math.sin(s * math.pi / 3.0)) for s in range(6)]

    pts_x: list[float] = [0.0]
    pts_y: list[float] = [0.0]
    pts_r: list[float] = [0.0]
    ring_indices: list[list[int]] = [[0]]

    for k in range(1, n_rings + 1):
        u_rad = k / n_rings
        cur_ring: list[int] = []
        for s in range(6):
            d0x, d0y = dirs[s]
            d1x, d1y = dirs[(s + 1) % 6]
            for i in range(k):
                hx = (k - i) * d0x + i * d1x
                hy = (k - i) * d0y + i * d1y
                hl = math.hypot(hx, hy)
                pts_x.append((hx / hl) * u_rad)
                pts_y.append((hy / hl) * u_rad)
                pts_r.append(u_rad)
                cur_ring.append(len(pts_x) - 1)
        ring_indices.append(cur_ring)

    faces: list[tuple[int, int, int]] = []
    r1 = ring_indices[1]
    for s in range(6):
        faces.append((0, r1[s], r1[(s + 1) % 6]))

    for k in range(2, n_rings + 1):
        r_in = ring_indices[k - 1]
        r_out = ring_indices[k]
        n_in = len(r_in)
        n_out = len(r_out)
        for s in range(6):
            for j in range(k):
                vi0 = r_in[(s * (k - 1) + j) % n_in]
                vo0 = r_out[(s * k + j) % n_out]
                vo1 = r_out[(s * k + j + 1) % n_out]
                faces.append((vi0, vo0, vo1))
                if j < k - 1:
                    vi1 = r_in[(s * (k - 1) + j + 1) % n_in]
                    faces.append((vi0, vo1, vi1))

    return (
        np.array(pts_x, dtype=np.float64),
        np.array(pts_y, dtype=np.float64),
        np.array(pts_r, dtype=np.float64),
        faces,
        ring_indices[n_rings],
    )


def _assemble_massif_object(
    name: str,
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    ur: np.ndarray,
    couloir_mask: np.ndarray,
    snow_bias: np.ndarray,
    rock_bias: np.ndarray,
    disk_faces: list[tuple[int, int, int]],
    outer_ids: list[int],
    mat: bpy.types.Material,
    seed: float,
    peak_z_target: float,
    snow_base_z: float = 128.0,
    split_angle_deg: float = 48.0,
    taubin_passes: int = 1,
) -> bpy.types.Object:
    """Assemble smooth-sculpted massif + flared -80 m bedrock skirt, polish, paint COLOR_0, and apply selective EdgeSplit."""
    bm = bmesh.new()
    v_couloir = bm.verts.layers.float.new("couloir")
    v_sbias = bm.verts.layers.float.new("sbias")
    v_rbias = bm.verts.layers.float.new("rbias")
    v_is_skirt = bm.verts.layers.int.new("is_skirt")

    disk_verts = []
    for i in range(len(x)):
        v = bm.verts.new(Vector((float(x[i]), float(y[i]), float(z[i]))))
        v[v_couloir] = float(couloir_mask[i])
        v[v_sbias] = float(snow_bias[i])
        v[v_rbias] = float(rock_bias[i])
        v[v_is_skirt] = 1 if ur[i] >= 0.999 else 0
        disk_verts.append(v)

    for i0, i1, i2 in disk_faces:
        f = bm.faces.new((disk_verts[i0], disk_verts[i1], disk_verts[i2]))
        f.smooth = True

    # Build 2 smooth flared bedrock skirt rings descending cleanly from Z = 0 down to Z = -80 m
    perim = [disk_verts[idx] for idx in outer_ids]
    n_p = len(perim)
    cx = sum(v.co.x for v in perim) / n_p
    cy = sum(v.co.y for v in perim) / n_p

    skirt_spec = [
        (1.030, -32.0),
        (1.064, SKIRT_Z),
    ]
    skirt_rings: list[list[bmesh.types.BMVert]] = [perim]
    for scale_xy, sz in skirt_spec:
        ring = []
        for pv in perim:
            dx = pv.co.x - cx
            dy = pv.co.y - cy
            v = bm.verts.new(Vector((cx + dx * scale_xy, cy + dy * scale_xy, sz)))
            v[v_couloir] = 0.0
            v[v_sbias] = -1.0
            v[v_rbias] = 0.0
            v[v_is_skirt] = 2
            ring.append(v)
        skirt_rings.append(ring)

    for ri in range(len(skirt_rings) - 1):
        r_up = skirt_rings[ri]
        r_dn = skirt_rings[ri + 1]
        for k in range(n_p):
            kn = (k + 1) % n_p
            v00, v10, v11, v01 = r_dn[k], r_dn[kn], r_up[kn], r_up[k]
            f1 = bm.faces.new((v00, v10, v11))
            f2 = bm.faces.new((v00, v11, v01))
            f1.smooth = True
            f2.smooth = True

    # Flat closed bottom cap at Z = -80.0 m (winding downward -Z, cap flat-shaded)
    bot_ring = skirt_rings[-1]
    v_bot = bm.verts.new(Vector((cx, cy, SKIRT_Z)))
    v_bot[v_couloir] = 0.0
    v_bot[v_sbias] = -1.0
    v_bot[v_rbias] = 0.0
    v_bot[v_is_skirt] = 2
    for k in range(n_p):
        kn = (k + 1) % n_p
        f = bm.faces.new((bot_ring[kn], bot_ring[k], v_bot))
        f.smooth = False

    # Light volume-preserving Taubin polish (keeps arêtes crisp while making couloirs & snow slopes silky)
    bm.verts.ensure_lookup_table()
    verts = list(bm.verts)
    for _ in range(taubin_passes):
        for lam in (0.28, -0.30):
            deltas = []
            for v in verts:
                if v[v_is_skirt] > 0 or v.co.z <= 0.5:
                    deltas.append(None)
                    continue
                nbrs = [e.other_vert(v).co for e in v.link_edges]
                if not nbrs:
                    deltas.append(None)
                    continue
                avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
                w = 0.30 - 0.16 * clamp((v.co.z - peak_z_target * 0.65) / (peak_z_target * 0.35 + 1.0), 0.0, 1.0)
                w = clamp(w + 0.18 * max(0.0, v[v_couloir]), 0.10, 0.45)
                deltas.append((avg - v.co) * (lam * w))
            for v, d in zip(verts, deltas):
                if d is not None:
                    v.co += d
                    if v.co.z < 0.0:
                        v.co.z = 0.0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.normal_update()

    # Discrete vertex concavity (positive = concave couloir/glacier bowl, negative = convex rock arête)
    bm.verts.ensure_lookup_table()
    curv_vals = np.zeros(len(bm.verts), dtype=np.float64)
    coul_vals = np.zeros(len(bm.verts), dtype=np.float64)
    sbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    rbias_vals = np.zeros(len(bm.verts), dtype=np.float64)
    for i, v in enumerate(bm.verts):
        coul_vals[i] = float(v[v_couloir])
        sbias_vals[i] = float(v[v_sbias])
        rbias_vals[i] = float(v[v_rbias])
        nbrs = [e.other_vert(v).co for e in v.link_edges]
        if nbrs and v[v_is_skirt] == 0:
            avg = sum(nbrs, Vector((0.0, 0.0, 0.0))) / len(nbrs)
            curv_vals[i] = float((avg - v.co).dot(v.normal))

    # Mark ONLY the flat bottom-cap perimeter sharp (EdgeSplit angle handles steep arêtes/cliff lips)
    bm.edges.ensure_lookup_table()
    for e in bm.edges:
        e.smooth = True
    for k in range(n_p):
        e = bm.edges.get((bot_ring[k], bot_ring[(k + 1) % n_p]))
        if e is not None:
            e.smooth = False

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)

    assign_smooth_uvs(obj)
    paint_massif_vertex_colors(
        obj,
        curv=curv_vals,
        couloir=coul_vals,
        snow_bias=sbias_vals,
        rock_bias=rbias_vals,
        peak_z=peak_z_target,
        snow_base_z=snow_base_z,
        seed=seed,
    )

    # Selective EdgeSplit: keeps snow couloirs, talus aprons, and sculpted flanks velvety smooth,
    # while creasing ONLY genuine sharp high-angle glacial arêtes & sheer cliff lips!
    mod = obj.modifiers.new(name="SelectiveAreteCrease", type="EDGE_SPLIT")
    mod.use_edge_sharp = True
    mod.use_edge_angle = True
    mod.split_angle = math.radians(split_angle_deg)

    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.data.update()
    return obj


# ---------------------------------------------------------------------------
# Continuous Smooth UVs & `pp_mount_penguin.py`-Calibrated Vertex Colours
# ---------------------------------------------------------------------------


def assign_smooth_uvs(obj: bpy.types.Object) -> None:
    """Continuous world-space UVs matching `pp_mount_penguin.py` (zero face-boundary seams)."""
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data
    scale = 0.0050
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            u = (co.x * 0.85 + co.y * 0.52) * scale
            v = co.z * scale
            uv_data[li].uv = (u, v)


def paint_massif_vertex_colors(
    obj: bpy.types.Object,
    curv: np.ndarray,
    couloir: np.ndarray,
    snow_bias: np.ndarray,
    rock_bias: np.ndarray,
    peak_z: float,
    snow_base_z: float,
    seed: float,
) -> None:
    """Paint smooth continuous linear `COLOR_0` matching `pp_mount_penguin.py`'s exact palette.

    Creates dramatic Swiss alpine travel-poster contrast:
    - Gleaming sunlit snowfields draping upper shoulders, summit caps & curving glacial couloirs
    - Rich sculpted dark slate-granite cliff ribs & wind-scoured arêtes
    - Smooth pine-slate talus transition (`-80..+90 m`) melting into terrain & horizon fog!
    """
    mesh = obj.data
    for layer in list(mesh.color_attributes):
        mesh.color_attributes.remove(layer)
    layer = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color_index = 0
    mesh.color_attributes.render_color_index = 0

    coords = np.array([tuple(v.co) for v in mesh.vertices], dtype=np.float64)
    vnorms = np.array([tuple(v.normal) for v in mesh.vertices], dtype=np.float64)
    vx, vy, vz = coords[:, 0], coords[:, 1], coords[:, 2]
    nx, ny, nz = vnorms[:, 0], vnorms[:, 1], vnorms[:, 2]

    # Gentle alpine morning directional cue (sun from viewer's upper-left +X/+Y/+Z)
    sun_dir = np.array([0.52, 0.34, 0.78])
    sun_dir = sun_dir / np.linalg.norm(sun_dir)
    sun_ndotl = np.clip(nx * sun_dir[0] + ny * sun_dir[1] + nz * sun_dir[2], 0.0, 1.0)

    broad_n = fbm3_np(vx * 0.0052, vy * 0.0052, vz * 0.0062, seed + 13.7) - 0.5
    detail_n = fbm3_np(vx * 0.0110, vy * 0.0110, vz * 0.0130, seed + 47.3) - 0.5
    strata_warp = (fbm3_np(vx * 0.0038, vy * 0.0038, vz * 0.0044, seed + 7.1) - 0.5) * 0.72
    strata_phase = (vz / 64.0 + vx * 0.0024 + vy * 0.0014 + strata_warp) * math.tau
    strata_w = np.sin(strata_phase) * 0.5 + 0.5

    # ------------------------------------------------------------------
    # 1. Sculpted Dark Alpine Slate-Granite & Lower Talus Apron
    # ------------------------------------------------------------------
    rock = (
        COL_GRANITE_DK[None, :] * (1.0 - 0.80 * strata_w[:, None])
        + COL_GRANITE_MID[None, :] * (0.80 * strata_w[:, None])
    )
    ridge_hi = np.clip(0.14 + 0.42 * np.clip(nz, 0.0, 1.0) + 0.36 * sun_ndotl + 0.10 * broad_n, 0.0, 1.0)[:, None]
    rock = rock * (1.0 - 0.40 * ridge_hi) + COL_GRANITE_HI[None, :] * (0.40 * ridge_hi)

    crevice_dk = sstep_np(0.4, 3.6, curv) * (1.0 - sstep_np(0.40, 0.68, nz)) * 0.44
    rock = rock * (1.0 - crevice_dk[:, None]) + COL_GRANITE_DK[None, :] * crevice_dk[:, None]

    # Smooth alpine pine-slate talus blend along the lower skirt (-80..+90 m)
    talus_blend = sstep_np(92.0 + 24.0 * broad_n, -16.0, vz)
    skirt_force = sstep_np(8.0, -24.0, vz)
    talus_w = np.clip(np.maximum(talus_blend * 0.80, skirt_force * 0.94), 0.0, 1.0)[:, None]
    rock = rock * (1.0 - talus_w) + COL_TALUS[None, :] * talus_w

    # ------------------------------------------------------------------
    # 2. Crisp, Lush Alpine Snowfields, Summit Caps & Curving Glacial Couloirs
    # ------------------------------------------------------------------
    alt_t = sstep_np(snow_base_z, peak_z * 0.86, vz)
    curv_norm = np.clip(curv / 3.4, -1.0, 1.0)

    slope_thresh = (
        0.65
        - 0.36 * alt_t
        - 0.18 * np.clip(curv_norm, 0.0, 1.0)
        + 0.20 * np.clip(-curv_norm, 0.0, 1.0)
        - 0.24 * np.clip(snow_bias, -0.8, 1.2)
        + 0.26 * np.clip(rock_bias, 0.0, 1.0)
        + 0.08 * broad_n
        + 0.04 * detail_n
    )
    general_snow = sstep_np(slope_thresh - 0.055, slope_thresh + 0.065, nz) * sstep_np(
        snow_base_z - 22.0 + 22.0 * broad_n,
        snow_base_z + 24.0 + 22.0 * broad_n,
        vz,
    )

    # High summit snow draping (gleaming white upper shoulders & faces facing sky/sun)
    summit_snow = (
        sstep_np(peak_z * 0.56 + 20.0 * broad_n, peak_z * 0.78 + 20.0 * broad_n, vz)
        * sstep_np(
            0.20 + 0.13 * np.clip(rock_bias, 0.0, 1.0) + 0.16 * np.clip(-curv_norm, 0.0, 1.0),
            0.35 + 0.13 * np.clip(rock_bias, 0.0, 1.0),
            nz + 0.16 * sun_ndotl,
        )
    )

    # Curving glacial snow couloirs: clean continuous white chutes snaking down gullies to ~95 m!
    coul_alt = sstep_np(78.0 + 18.0 * broad_n, 130.0 + 18.0 * broad_n, vz)
    coul_slope = sstep_np(0.18 + 0.05 * detail_n, 0.36 + 0.05 * detail_n, nz)
    coul_snow = sstep_np(0.22, 0.54, couloir + 0.26 * np.clip(curv_norm, 0.0, 1.0)) * coul_alt * coul_slope

    # Perched glacial snow shelves / cirque bowl / summit cornice snow
    shelf_snow = (
        sstep_np(0.22, 0.62, snow_bias)
        * sstep_np(0.18, 0.38, nz)
        * sstep_np(82.0 + 16.0 * broad_n, 130.0 + 16.0 * broad_n, vz)
    )

    # Wind-scoured granite arête exposure: keep bold convex rock ribs & sheer dark cliff faces exposed!
    arete_scour = (
        sstep_np(0.14, 0.68, -curv_norm)
        * sstep_np(0.58, 0.24, nz)
        * (0.56 + 0.40 * np.clip(rock_bias, 0.0, 1.0))
    )
    cliff_rock_guard = sstep_np(0.32, 0.14, nz) * (0.45 + 0.48 * np.clip(rock_bias, 0.0, 1.0))
    scour = np.clip(np.maximum(arete_scour, cliff_rock_guard), 0.0, 0.88)

    skirt_dry = sstep_np(56.0 + 18.0 * broad_n, 108.0 + 18.0 * broad_n, vz)
    snow_amt = np.clip(
        np.maximum.reduce([general_snow, summit_snow, coul_snow, shelf_snow]) * (1.0 - scour) * skirt_dry,
        0.0,
        1.0,
    )

    snow_lit = np.clip(0.16 + 0.44 * np.clip(nz, 0.0, 1.0) + 0.40 * sun_ndotl + 0.05 * broad_n, 0.0, 1.0)
    snow_col = np.where(
        snow_lit[:, None] < 0.48,
        COL_SNOW_SHADE[None, :] * (1.0 - snow_lit[:, None] / 0.48) + COL_SNOW_MID[None, :] * (snow_lit[:, None] / 0.48),
        COL_SNOW_MID[None, :] * (1.0 - (snow_lit[:, None] - 0.48) / 0.52) + COL_SNOW_LIT[None, :] * ((snow_lit[:, None] - 0.48) / 0.52),
    )

    srgb = rock * (1.0 - snow_amt[:, None]) + snow_col * snow_amt[:, None]

    tex_lin = srgb_to_lin_scalar(TEX_MEAN_SRGB)
    vc_lin = np.clip(srgb_to_lin_np(srgb) / tex_lin, 0.0, 1.0)

    loop_vids = np.array([lp.vertex_index for lp in mesh.loops], dtype=np.int32)
    loop_rgba = np.ones((len(mesh.loops), 4), dtype=np.float32)
    loop_rgba[:, :3] = vc_lin[loop_vids]
    layer.data.foreach_set("color", loop_rgba.ravel())


# ---------------------------------------------------------------------------
# Massif 1: `pp_massif_horn` — Iconic Matterhorn / Weisshorn Sculpted Horn
# ---------------------------------------------------------------------------


def build_massif_horn(mat: bpy.types.Material) -> bpy.types.Object:
    """Iconic Matterhorn / Weisshorn sculpted pyramidal horn (~625 m span,
    +456 m peak, -80 m flared skirt) with 3 broad sweeping concave arêtes,
    a bold asymmetric west shoulder peak (~330 m), branching rock buttresses,
    gleaming sunlit snow faces, and curving glacial couloirs.
    """
    ux, uy, ur, faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    plan_mod = (
        1.0
        + 0.10 * np.cos(3.0 * (ang - 1.12))
        + 0.04 * np.cos(2.0 * (ang + 0.42))
        + 0.03 * np.sin(5.0 * ang + 0.7)
    )
    x = ux * 282.0 * plan_mod
    y = uy * 266.0 * plan_mod

    # 1. Monumental Matterhorn horn core + bold asymmetric West Shoulder Buttress (~332 m)
    main_horn = _alpine_pyramid_lobe(x, y, -16.0, 12.0, 456.0, 186.0, 176.0, angle=-0.20, slope_pow=1.08, tip_soft=0.072)
    west_shoulder = _alpine_pyramid_lobe(x, y, -126.0, -8.0, 336.0, 132.0, 118.0, angle=0.16, slope_pow=1.14, tip_soft=0.095)
    east_spur = _alpine_pyramid_lobe(x, y, 128.0, -28.0, 276.0, 136.0, 120.0, angle=-0.30, slope_pow=1.16, tip_soft=0.105)

    # 2. Four primary sweeping concave arêtes + 2 secondary branching rock spurs reaching all the way to Z = 0!
    arete_front = _alpine_arete(x, y, -16.0, 12.0, 446.0, 115.0, 268.0, 0.0, 50.0, 115.0, curve_bow=-30.0, crest_soft=6.0, power=1.08)
    arete_west = _alpine_arete(x, y, -16.0, 12.0, 442.0, -295.0, -18.0, 0.0, 56.0, 122.0, curve_bow=26.0, crest_soft=6.5, power=1.10)
    arete_east = _alpine_arete(x, y, -16.0, 12.0, 434.0, 272.0, -145.0, 0.0, 54.0, 120.0, curve_bow=-24.0, crest_soft=6.5, power=1.10)
    arete_rear = _alpine_arete(x, y, -16.0, 12.0, 418.0, -84.0, -278.0, 0.0, 60.0, 128.0, curve_bow=20.0, crest_soft=7.5, power=1.14)
    # Secondary branching flank ribs giving authentic alpine foothills texture
    spur_sw = _alpine_arete(x, y, -126.0, -8.0, 315.0, -205.0, 185.0, 0.0, 42.0, 96.0, curve_bow=-16.0, crest_soft=6.5, power=1.12)
    spur_se = _alpine_arete(x, y, 128.0, -28.0, 258.0, 232.0, 148.0, 0.0, 42.0, 96.0, curve_bow=14.0, crest_soft=6.5, power=1.12)

    z = smax_np(main_horn, west_shoulder, 26.0)
    z = smax_np(z, east_spur, 26.0)
    z = smax_np(z, arete_front, 20.0)
    z = smax_np(z, arete_west, 20.0)
    z = smax_np(z, arete_east, 22.0)
    z = smax_np(z, arete_rear, 24.0)
    z = smax_np(z, spur_sw, 22.0)
    z = smax_np(z, spur_se, 22.0)

    # 3. Curving glacial snow couloirs carved cleanly between the arêtes
    _, t_c1, s_c1 = dist_to_segment_2d(x, y, -42.0, 32.0, -148.0, 242.0)
    c1 = np.exp(-(((s_c1 - 24.0 * np.sin(t_c1 * math.pi)) / (28.0 + 20.0 * t_c1)) ** 2)) * np.sin(t_c1 * math.pi)
    _, t_c2, s_c2 = dist_to_segment_2d(x, y, 26.0, 16.0, 225.0, 168.0)
    c2 = np.exp(-(((s_c2 + 20.0 * np.sin(t_c2 * math.pi)) / (26.0 + 18.0 * t_c2)) ** 2)) * np.sin(t_c2 * math.pi)
    _, t_c3, s_c3 = dist_to_segment_2d(x, y, -28.0, -24.0, -210.0, -198.0)
    c3 = np.exp(-(((s_c3 - 18.0 * np.sin(t_c3 * math.pi)) / (28.0 + 20.0 * t_c3)) ** 2)) * np.sin(t_c3 * math.pi)
    couloir_mask = np.clip(np.maximum.reduce([c1, c2, c3]), 0.0, 1.0)

    z = z - 30.0 * couloir_mask * sstep_np(30.0, 145.0, z) * (1.0 - sstep_np(395.0, 450.0, z))

    # 4. Natural warped granite strata ledges + broad organic alpine rock relief
    strata_warp = (fbm3_np(x * 0.0040, y * 0.0040, z * 0.0046, 103.1) - 0.5) * 0.85
    strata_phase = (z / 64.0 + x * 0.0024 + y * 0.0012 + strata_warp) * math.tau
    strata_shelf = (3.8 * np.sin(strata_phase) + 1.4 * np.sin(strata_phase * 2.0 + 0.5)) * (1.0 - 0.72 * couloir_mask)
    macro_n = (fbm3_np(x * 0.0052, y * 0.0052, z * 0.0056, 117.3) - 0.5) * 28.0

    # Preserves full height of summit + west shoulder, then sweeps cleanly to Z = 0 (zero hat-brim!)
    ground_env = _outer_concave_ground(ur, start_u=0.46, power=1.42)
    z = np.maximum(0.0, (z + (strata_shelf + macro_n) * sstep_np(16.0, 105.0, z)) * ground_env)
    z[ur >= 0.999] = 0.0

    hook = sstep_np(225.0, 455.0, z)
    x = x - 20.0 * hook
    y = y + 10.0 * hook

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= 456.0 / z_max

    snow_bias = (
        0.72 * sstep_np(-15.0, 90.0, y) * sstep_np(45.0, -95.0, x) * sstep_np(120.0, 285.0, z)
        + 0.55 * couloir_mask
    )
    rock_bias = (
        0.65 * sstep_np(18.0, 125.0, x) * sstep_np(35.0, 275.0, z) * (1.0 - 0.78 * couloir_mask)
    )

    return _assemble_massif_object(
        name="pp_massif_horn",
        x=x,
        y=y,
        z=z,
        ur=ur,
        couloir_mask=couloir_mask,
        snow_bias=snow_bias,
        rock_bias=rock_bias,
        disk_faces=faces,
        outer_ids=outer_ids,
        mat=mat,
        seed=101.0,
        peak_z_target=456.0,
        snow_base_z=128.0,
        split_angle_deg=48.0,
        taubin_passes=1,
    )


# ---------------------------------------------------------------------------
# Massif 2: `pp_massif_ridge` — Asymmetric Chamonix / Mont Blanc Serrated Ridge
# ---------------------------------------------------------------------------


def build_massif_ridge(mat: bpy.types.Material) -> bpy.types.Object:
    """Asymmetric Chamonix / Mont Blanc serrated granite massif (~660 m span,
    +438 m main summit with two bold sculpted needles at +378 m & +340 m,
    curving glacial saddle cols, and grounded diagonal rock buttresses, -80 m skirt).
    """
    ux, uy, ur, faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    plan_mod = 1.0 + 0.06 * np.cos(2.0 * (ang - 0.22)) + 0.04 * np.sin(3.0 * ang + 0.6)
    x = ux * 292.0 * plan_mod
    y = uy * 234.0 * plan_mod

    # 1. Unified diagonal massif trunk running SW -> NE
    trunk = _alpine_arete(x, y, -295.0, -58.0, 24.0, 295.0, 68.0, 20.0, 155.0, 148.0, curve_bow=16.0, crest_soft=22.0, power=1.35)

    # 2. Three bold, full-height asymmetric Chamonix needles (well inside start_u=0.62 so zero shrinkage!):
    #    - West Twin Needle (-138, -18): ~378 m
    #    - Central Hero Aiguille (-4, +10): ~438 m
    #    - East Sawtooth Pinnacle (+134, +34): ~342 m
    p_west = _alpine_pyramid_lobe(x, y, -138.0, -18.0, 382.0, 132.0, 126.0, angle=0.22, slope_pow=1.10, tip_soft=0.080)
    p_main = _alpine_pyramid_lobe(x, y, -4.0, 10.0, 438.0, 146.0, 138.0, angle=0.15, slope_pow=1.06, tip_soft=0.072)
    p_east = _alpine_pyramid_lobe(x, y, 134.0, 34.0, 348.0, 128.0, 120.0, angle=0.30, slope_pow=1.12, tip_soft=0.082)
    p_gendarme = _alpine_pyramid_lobe(x, y, 214.0, 48.0, 242.0, 98.0, 96.0, angle=0.12, slope_pow=1.18, tip_soft=0.10)

    crest_wm = _alpine_arete(x, y, -138.0, -18.0, 342.0, -4.0, 10.0, 386.0, 56.0, 62.0, curve_bow=-12.0, crest_soft=7.0, power=1.14)
    crest_me = _alpine_arete(x, y, -4.0, 10.0, 376.0, 134.0, 34.0, 318.0, 58.0, 54.0, curve_bow=12.0, crest_soft=7.0, power=1.14)

    # Bold descending rock buttresses radiating from all 3 needles to the valley floor!
    rib_w = _alpine_arete(x, y, -138.0, -18.0, 360.0, -214.0, 186.0, 0.0, 48.0, 104.0, curve_bow=-22.0, crest_soft=6.5, power=1.10)
    rib_m = _alpine_arete(x, y, -4.0, 10.0, 418.0, -34.0, 230.0, 0.0, 52.0, 110.0, curve_bow=24.0, crest_soft=6.0, power=1.08)
    rib_e = _alpine_arete(x, y, 134.0, 34.0, 330.0, 168.0, 218.0, 0.0, 46.0, 100.0, curve_bow=-18.0, crest_soft=6.5, power=1.10)
    rib_bk = _alpine_arete(x, y, -4.0, 10.0, 402.0, 32.0, -234.0, 0.0, 56.0, 114.0, curve_bow=-24.0, crest_soft=7.0, power=1.12)
    rib_bw = _alpine_arete(x, y, -138.0, -18.0, 355.0, -172.0, -206.0, 0.0, 50.0, 104.0, curve_bow=16.0, crest_soft=7.0, power=1.12)

    z = smax_np(trunk, crest_wm, 24.0)
    z = smax_np(z, crest_me, 24.0)
    z = smax_np(z, p_west, 22.0)
    z = smax_np(z, p_main, 22.0)
    z = smax_np(z, p_east, 22.0)
    z = smax_np(z, p_gendarme, 24.0)
    z = smax_np(z, rib_w, 22.0)
    z = smax_np(z, rib_m, 20.0)
    z = smax_np(z, rib_e, 22.0)
    z = smax_np(z, rib_bk, 24.0)
    z = smax_np(z, rib_bw, 24.0)

    # 3. Sculpted V-saddle cols & sweeping curving glacial snow couloirs
    col1_dip = np.exp(-(((x + 74.0) / 40.0) ** 2 + ((y + 4.0) / 50.0) ** 2))
    col2_dip = np.exp(-(((x - 66.0) / 38.0) ** 2 + ((y - 22.0) / 48.0) ** 2))
    z = z - 56.0 * col1_dip - 58.0 * col2_dip

    _, t_c1, s_c1 = dist_to_segment_2d(x, y, -74.0, 4.0, -116.0, 214.0)
    c1 = np.exp(-(((s_c1 + 24.0 * np.sin(t_c1 * math.pi)) / (24.0 + 18.0 * t_c1)) ** 2)) * np.sin(t_c1 * math.pi)
    _, t_c2, s_c2 = dist_to_segment_2d(x, y, 66.0, 24.0, 62.0, 218.0)
    c2 = np.exp(-(((s_c2 + 22.0 * np.sin(t_c2 * math.pi)) / (24.0 + 18.0 * t_c2)) ** 2)) * np.sin(t_c2 * math.pi)
    _, t_c3, s_c3 = dist_to_segment_2d(x, y, -66.0, -16.0, -96.0, -218.0)
    c3 = np.exp(-(((s_c3 - 18.0 * np.sin(t_c3 * math.pi)) / (26.0 + 18.0 * t_c3)) ** 2)) * np.sin(t_c3 * math.pi)
    couloir_mask = np.clip(np.maximum.reduce([c1, c2, c3, 0.85 * col1_dip, 0.85 * col2_dip]), 0.0, 1.0)

    z = z - 26.0 * np.maximum(c1, np.maximum(c2, c3)) * sstep_np(35.0, 150.0, z)

    # 4. Natural warped granite strata + broad organic alpine rock sculpting
    strata_warp = (fbm3_np(x * 0.0040, y * 0.0040, z * 0.0045, 209.3) - 0.5) * 0.80
    strata_phase = (z / 60.0 + x * 0.0024 - y * 0.0011 + strata_warp) * math.tau
    strata_shelf = (3.8 * np.sin(strata_phase) + 1.3 * np.sin(strata_phase * 2.0 + 0.4)) * (1.0 - 0.70 * couloir_mask)
    macro_n = (fbm3_np(x * 0.0052, y * 0.0052, z * 0.0056, 227.1) - 0.5) * 26.0

    # Start sweep at ur=0.50 so ALL 3 needles keep full height while outer flanks slope naturally!
    ground_env = _outer_concave_ground(ur, start_u=0.50, power=1.45)
    z = np.maximum(0.0, (z + (strata_shelf + macro_n) * sstep_np(18.0, 105.0, z)) * ground_env)
    z[ur >= 0.999] = 0.0

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= 438.0 / z_max

    snow_bias = (
        0.78 * couloir_mask
        + 0.48 * sstep_np(-12.0, -105.0, y) * sstep_np(135.0, 300.0, z)
    )
    rock_bias = (
        0.55 * sstep_np(0.0, 115.0, y) * (1.0 - 0.86 * couloir_mask) * sstep_np(45.0, 235.0, z)
    )

    return _assemble_massif_object(
        name="pp_massif_ridge",
        x=x,
        y=y,
        z=z,
        ur=ur,
        couloir_mask=couloir_mask,
        snow_bias=snow_bias,
        rock_bias=rock_bias,
        disk_faces=faces,
        outer_ids=outer_ids,
        mat=mat,
        seed=207.0,
        peak_z_target=438.0,
        snow_base_z=128.0,
        split_angle_deg=48.0,
        taubin_passes=1,
    )


# ---------------------------------------------------------------------------
# Massif 3: `pp_massif_wall` — Monumental Eiger-Style Sheer Cliff Massif
# ---------------------------------------------------------------------------


def build_massif_wall(mat: bpy.types.Material) -> bpy.types.Object:
    """Monumental Eiger-style sheer cliff massif (~645 m span, +424 m soaring
    diagonal snow cornice crest from +335 m West Bastion up to +424 m Fortress Peak,
    bold stepped granite buttresses, perched "White Spider" glacier shelf,
    and sweeping glacier back-slope, -80 m flared skirt).
    """
    ux, uy, ur, faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    plan_mod = 1.0 + 0.05 * np.cos(2.0 * (ang + 0.14)) + 0.04 * np.sin(3.0 * ang - 0.5)
    x = ux * 288.0 * plan_mod
    y = uy * 246.0 * plan_mod

    # 1. Sweeping diagonal Eiger cornice crest rising from West Bastion (-162, +6, ~338 m)
    #    up to towering East-Center Fortress Summit (+92, +24, ~424 m)!
    _, crest_t, crest_signed = dist_to_segment_2d(x, y, -172.0, 2.0, 118.0, 24.0)
    is_front = crest_signed > 0.0
    w_wall = np.where(is_front, 126.0, 224.0)
    p_wall = np.where(is_front, 1.38, 1.15)

    crest_z = (
        300.0
        + 128.0 * (crest_t ** 0.90)
        + 40.0 * np.exp(-(((crest_t - 0.10) / 0.17) ** 2))
        - 32.0 * np.exp(-(((crest_t - 0.36) / 0.15) ** 2))
    )
    vx_s, vy_s = 118.0 - (-172.0), 24.0 - 2.0
    seg_len = math.hypot(vx_s, vy_s)
    along_raw = ((x + 172.0) * vx_s + (y - 2.0) * vy_s) / (seg_len * seg_len)
    left_over = np.maximum(0.0, -along_raw) * seg_len
    right_over = np.maximum(0.0, along_raw - 1.0) * seg_len
    end_pen = np.hypot(left_over / 108.0, right_over / 84.0)
    d_perp = np.sqrt(crest_signed * crest_signed + 10.0 * 10.0) - 10.0
    wall_body = crest_z * np.exp(-(((np.maximum(0.0, d_perp) / w_wall) ** p_wall) + (end_pen ** 1.55)))

    east_peak = _alpine_pyramid_lobe(x, y, 92.0, 20.0, 426.0, 146.0, 138.0, angle=-0.12, slope_pow=1.10, tip_soft=0.078)
    west_bastion = _alpine_pyramid_lobe(x, y, -142.0, 10.0, 344.0, 132.0, 126.0, angle=0.18, slope_pow=1.14, tip_soft=0.090)

    # Bold projecting North Face granite buttresses descending cleanly to Z = 0!
    but_w = _alpine_arete(x, y, -142.0, 10.0, 332.0, -216.0, 198.0, 0.0, 46.0, 102.0, curve_bow=-16.0, crest_soft=6.5, power=1.12)
    but_c = _alpine_arete(x, y, 22.0, 22.0, 384.0, 12.0, 224.0, 0.0, 44.0, 98.0, curve_bow=14.0, crest_soft=6.0, power=1.10)
    but_e = _alpine_arete(x, y, 94.0, 22.0, 418.0, 188.0, 192.0, 0.0, 46.0, 102.0, curve_bow=-14.0, crest_soft=6.0, power=1.10)
    but_r = _alpine_arete(x, y, 92.0, 20.0, 398.0, 265.0, -68.0, 0.0, 52.0, 108.0, curve_bow=18.0, crest_soft=7.0, power=1.14)
    but_bk = _alpine_arete(x, y, -10.0, 14.0, 358.0, -35.0, -242.0, 0.0, 72.0, 134.0, curve_bow=-18.0, crest_soft=10.0, power=1.20)

    z = smax_np(wall_body, east_peak, 22.0)
    z = smax_np(z, west_bastion, 24.0)
    z = smax_np(z, but_w, 22.0)
    z = smax_np(z, but_c, 20.0)
    z = smax_np(z, but_e, 20.0)
    z = smax_np(z, but_r, 24.0)
    z = smax_np(z, but_bk, 26.0)

    # 2. Perched asymmetric "White Spider" high glacial snowfield shelf + diagonal ice chute
    spider_shelf = np.exp(-(((x + 54.0) / 56.0) ** 2 + ((y - 68.0) / 46.0) ** 2))
    z = z - 20.0 * spider_shelf * sstep_np(135.0, 250.0, z)
    _, t_sc, s_sc = dist_to_segment_2d(x, y, -52.0, 58.0, -88.0, 218.0)
    spider_chute = np.exp(-(((s_sc + 18.0 * np.sin(t_sc * math.pi)) / (24.0 + 18.0 * t_sc)) ** 2)) * np.sin(t_sc * math.pi)
    z = z - 20.0 * spider_chute * sstep_np(45.0, 150.0, z)

    # 3. Clean diagonal tilted rock strata ledges (organic, zero grid-waffle!)
    strata_warp = (fbm3_np(x * 0.0038, y * 0.0038, z * 0.0042, 311.7) - 0.5) * 0.72
    strata_phase = (z / 68.0 - x * 0.0028 + strata_warp) * math.tau
    front_wall_m = sstep_np(-15.0, 65.0, y)
    strata_shelf = (3.8 * np.sin(strata_phase) + 1.2 * np.sin(strata_phase * 2.0 + 0.5)) * (0.40 + 0.60 * front_wall_m) * (1.0 - 0.75 * spider_shelf)
    macro_n = (fbm3_np(x * 0.0048, y * 0.0048, z * 0.0052, 331.3) - 0.5) * 24.0

    # Start sweep at ur=0.50 so full diagonal fortress wall & West Bastion sweep cleanly into foothills!
    ground_env = _outer_concave_ground(ur, start_u=0.50, power=1.45)
    z = np.maximum(0.0, (z + (strata_shelf + macro_n) * sstep_np(16.0, 105.0, z)) * ground_env)
    z[ur >= 0.999] = 0.0

    cornice_push = sstep_np(240.0, 415.0, z) * sstep_np(-45.0, 55.0, y)
    y = y + 20.0 * cornice_push

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= 424.0 / z_max

    couloir_mask = np.clip(np.maximum(spider_chute, 0.92 * spider_shelf), 0.0, 1.0)
    cornice_snow = sstep_np(300.0, 378.0, z) * sstep_np(-45.0, 68.0, y)
    back_glacier = sstep_np(0.0, -90.0, y) * sstep_np(120.0, 245.0, z)
    snow_bias = np.clip(0.98 * spider_shelf + 0.98 * cornice_snow + 0.78 * back_glacier + 0.65 * spider_chute, 0.0, 1.2)
    rock_bias = np.clip(
        0.82 * sstep_np(28.0, 122.0, y) * (1.0 - 0.92 * spider_shelf) * (1.0 - 0.90 * cornice_snow) * sstep_np(40.0, 195.0, z),
        0.0,
        1.0,
    )

    return _assemble_massif_object(
        name="pp_massif_wall",
        x=x,
        y=y,
        z=z,
        ur=ur,
        couloir_mask=couloir_mask,
        snow_bias=snow_bias,
        rock_bias=rock_bias,
        disk_faces=faces,
        outer_ids=outer_ids,
        mat=mat,
        seed=313.0,
        peak_z_target=424.0,
        snow_base_z=136.0,
        split_angle_deg=48.0,
        taubin_passes=1,
    )


# ---------------------------------------------------------------------------
# Massif 4: `pp_massif_cirque` — Broad Crescent Glacial Amphitheatre
# ---------------------------------------------------------------------------


def build_massif_cirque(mat: bpy.types.Material) -> bpy.types.Object:
    """Broad crescent glacial amphitheatre (~715 m span, +416 m west horn &
    +378 m east horn shoulders cradling a smooth terraced high snow glacier bowl
    opening toward +Y / glTF -Z, -80 m flared skirt).
    """
    ux, uy, ur, faces, outer_ids = _build_hex_disk_topology(HEX_RINGS)
    ang = np.arctan2(uy, ux)

    plan_mod = 1.0 + 0.05 * np.cos(2.0 * ang) + 0.04 * np.sin(ang)
    x = ux * 318.0 * plan_mod
    y = uy * 260.0 * plan_mod

    # 1. Sweeping U-shaped crescent headwall rim wrapping smoothly West -> Rear -> East
    cx_arc, cy_arc = 0.0, 26.0
    dx_a = x - cx_arc
    dy_a = y - cy_arc
    r_arc = np.hypot(dx_a / 1.08, dy_a / 0.94)
    th_arc = np.arctan2(dy_a, dx_a)

    mouth_open = np.exp(-(((th_arc - math.pi * 0.5) / 0.88) ** 2))
    rim_profile = np.exp(-(((r_arc - 174.0) / 88.0) ** 2))
    # Smooth, dignified curved amphitheatre rim (NO tiny detached nose bump in center!)
    rim_h = (
        326.0
        + 24.0 * np.cos(2.0 * (th_arc + 0.55))
        + 14.0 * np.sin(3.0 * th_arc - 0.2)
    ) * (1.0 - 0.90 * mouth_open)
    headwall = rim_h * rim_profile

    # 2. Broad, noble twin sculpted horn shoulders framing the glacial amphitheatre
    horn_w = _alpine_pyramid_lobe(x, y, -166.0, -10.0, 416.0, 146.0, 140.0, angle=-0.34, slope_pow=1.10, tip_soft=0.088)
    horn_e = _alpine_pyramid_lobe(x, y, 164.0, -16.0, 382.0, 140.0, 134.0, angle=0.36, slope_pow=1.12, tip_soft=0.092)

    # Sweeping rocky outer buttress arms reaching ALL the way down to Z = 0!
    arm_w = _alpine_arete(x, y, -166.0, -10.0, 396.0, -268.0, 168.0, 0.0, 56.0, 114.0, curve_bow=-20.0, crest_soft=7.0, power=1.12)
    arm_e = _alpine_arete(x, y, 164.0, -16.0, 364.0, 262.0, 170.0, 0.0, 54.0, 110.0, curve_bow=20.0, crest_soft=7.0, power=1.12)
    outer_w = _alpine_arete(x, y, -166.0, -10.0, 386.0, -308.0, -108.0, 0.0, 56.0, 114.0, curve_bow=16.0, crest_soft=7.5, power=1.14)
    outer_e = _alpine_arete(x, y, 164.0, -16.0, 356.0, 304.0, -116.0, 0.0, 54.0, 112.0, curve_bow=-16.0, crest_soft=7.5, power=1.14)
    outer_bk = _alpine_arete(x, y, 0.0, -148.0, 326.0, 12.0, -266.0, 0.0, 62.0, 122.0, curve_bow=-14.0, crest_soft=9.0, power=1.18)

    # 3. Smooth Terraced High Snow Glacier Bowl flowing gracefully out the valley mouth!
    bowl_u = np.clip((y + 135.0) / 365.0, 0.0, 1.0)
    bowl_mask = np.exp(-((x / (150.0 + 44.0 * bowl_u)) ** 2)) * sstep_np(-170.0, -60.0, y) * (1.0 - sstep_np(158.0, 248.0, y))
    glacier_ramp = (
        262.0 * ((1.0 - bowl_u) ** 1.32)
        + 12.0 * np.sin(bowl_u * math.tau * 2.3 - 0.5) * np.sin(bowl_u * math.pi)
    ) * np.exp(-((x / 205.0) ** 2))

    z = smax_np(headwall, glacier_ramp, 32.0)
    z = smax_np(z, horn_w, 26.0)
    z = smax_np(z, horn_e, 26.0)
    z = smax_np(z, arm_w, 22.0)
    z = smax_np(z, arm_e, 22.0)
    z = smax_np(z, outer_w, 24.0)
    z = smax_np(z, outer_e, 24.0)
    z = smax_np(z, outer_bk, 26.0)

    inner_carve = (
        np.exp(-((x / 118.0) ** 2))
        * np.exp(-(((y + 4.0) / 112.0) ** 2))
        * sstep_np(-95.0, 10.0, y)
    )
    z = z - 28.0 * inner_carve

    # 4. Granite strata on outer arms & headwall (kept velvety smooth across the snow glacier bowl!)
    strata_warp = (fbm3_np(x * 0.0038, y * 0.0038, z * 0.0042, 419.3) - 0.5) * 0.72
    strata_phase = (z / 62.0 + x * 0.0020 - y * 0.0014 + strata_warp) * math.tau
    strata_shelf = (3.8 * np.sin(strata_phase) + 1.2 * np.sin(strata_phase * 2.0)) * (1.0 - 0.82 * bowl_mask)
    macro_n = (fbm3_np(x * 0.0048, y * 0.0048, z * 0.0052, 439.1) - 0.5) * 22.0 * (1.0 - 0.55 * bowl_mask)

    ground_env = _outer_concave_ground(ur, start_u=0.52, power=1.45)
    z = np.maximum(0.0, (z + (strata_shelf + macro_n) * sstep_np(16.0, 105.0, z)) * ground_env)
    z[ur >= 0.999] = 0.0

    z_max = float(np.max(z))
    if z_max > 1.0:
        z *= 416.0 / z_max

    couloir_mask = np.clip(bowl_mask * 0.95, 0.0, 1.0)
    snow_bias = np.clip(
        1.05 * bowl_mask * sstep_np(78.0, 142.0, z)
        + 0.48 * sstep_np(-65.0, -155.0, y) * sstep_np(155.0, 290.0, z),
        0.0,
        1.2,
    )
    rock_bias = np.clip(
        0.72 * sstep_np(120.0, 230.0, np.abs(x)) * (1.0 - 0.88 * bowl_mask) * sstep_np(45.0, 225.0, z),
        0.0,
        1.0,
    )

    return _assemble_massif_object(
        name="pp_massif_cirque",
        x=x,
        y=y,
        z=z,
        ur=ur,
        couloir_mask=couloir_mask,
        snow_bias=snow_bias,
        rock_bias=rock_bias,
        disk_faces=faces,
        outer_ids=outer_ids,
        mat=mat,
        seed=419.0,
        peak_z_target=416.0,
        snow_base_z=126.0,
        split_angle_deg=48.5,
        taubin_passes=1,
    )


# ---------------------------------------------------------------------------
# Shared Matte Rock Material, glTF Export & Strict Automated Verification
# ---------------------------------------------------------------------------


def make_rock_material(tex_path: str) -> bpy.types.Material:
    mat = bpy.data.materials.new(name="Rock")
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path, check_existing=True)
    tex.image.reload()
    vc = nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix.inputs["A"])
    links.new(vc.outputs["Color"], mix.inputs["B"])
    links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def export_and_verify(obj: bpy.types.Object) -> dict:
    asset_id = obj.name
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)

    bpy.ops.object.select_all(action="DESELECT")
    obj.hide_viewport = False
    obj.hide_render = False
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

    uri = f"../textures/{ROCK_TEX_NAME}"
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        img["uri"] = uri
        img["name"] = ROCK_TEX_NAME
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["name"] = "Rock"
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        mat.setdefault("extensions", {})["KHR_materials_specular"] = {"specularFactor": 0.0}

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    accessors, views = doc["accessors"], doc["bufferViews"]
    prim = doc["meshes"][0]["primitives"][0]
    attrs = prim["attributes"]
    has_c0 = "COLOR_0" in attrs
    has_c1 = "COLOR_1" in attrs
    if not has_c0 or has_c1:
        raise RuntimeError(f"{asset_id}: bad vertex color slots has_c0={has_c0} has_c1={has_c1}")

    def read_vec3(acc_idx: int) -> np.ndarray:
        acc = accessors[acc_idx]
        bv = views[acc["bufferView"]]
        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        return np.frombuffer(blob, dtype="<f4", count=acc["count"] * 3, offset=start).reshape(-1, 3)

    pos = read_vec3(attrs["POSITION"])
    nrm = read_vec3(attrs["NORMAL"])
    assert np.all(np.isfinite(pos)) and np.all(np.isfinite(nrm)), f"{asset_id}: non-finite geometry!"

    i_acc = accessors[prim["indices"]]
    i_bv = views[i_acc["bufferView"]]
    i_start = i_bv.get("byteOffset", 0) + i_acc.get("byteOffset", 0)
    idtype = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[i_acc["componentType"]]
    indices = np.frombuffer(blob, dtype=idtype, count=i_acc["count"], offset=i_start).reshape(-1, 3)
    tris = int(indices.shape[0])

    v0, v1, v2 = pos[indices[:, 0]], pos[indices[:, 1]], pos[indices[:, 2]]
    face_cross = np.cross(v1 - v0, v2 - v0)
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, face_cross)) / 6.0)
    face_len = np.linalg.norm(face_cross, axis=1, keepdims=True)
    valid = face_len[:, 0] > 1e-8
    face_n = face_cross[valid] / face_len[valid]

    avg_n = nrm[indices[valid, 0]] + nrm[indices[valid, 1]] + nrm[indices[valid, 2]]
    avg_len = np.linalg.norm(avg_n, axis=1, keepdims=True)
    avg_n = avg_n / np.maximum(avg_len, 1e-8)
    outward_ok = int(np.sum(np.einsum("ij,ij->i", face_n, avg_n) > 0.30))
    outward_total = int(np.sum(valid))

    c_acc = accessors[attrs["COLOR_0"]]
    c_bv = views[c_acc["bufferView"]]
    c_start = c_bv.get("byteOffset", 0) + c_acc.get("byteOffset", 0)
    ncomp = 4 if c_acc["type"] == "VEC4" else 3
    ctype = c_acc["componentType"]
    if ctype == 5123:
        c_lin = np.frombuffer(blob, dtype="<u2", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3] / 65535.0
    elif ctype == 5121:
        c_lin = np.frombuffer(blob, dtype="<u1", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3] / 255.0
    else:
        c_lin = np.frombuffer(blob, dtype="<f4", count=c_acc["count"] * ncomp, offset=c_start).reshape(-1, ncomp)[:, :3]

    tex_lin = srgb_to_lin_scalar(TEX_MEAN_SRGB)
    eff_lin = np.clip(c_lin * tex_lin, 0.0, 1.0)
    eff_srgb = np.where(eff_lin <= 0.0031308, 12.92 * eff_lin, 1.055 * (eff_lin ** (1.0 / 2.4)) - 0.055)
    luma = 0.2126 * eff_srgb[:, 0] + 0.7152 * eff_srgb[:, 1] + 0.0722 * eff_srgb[:, 2]
    luma_min, luma_max = float(luma.min()), float(luma.max())

    mins = pos.min(axis=0)
    maxs = pos.max(axis=0)
    size = [round(float(maxs[i] - mins[i]), 3) for i in range(3)]
    max_r = float(np.max(np.hypot(pos[:, 0], pos[:, 2])))

    if outward_ok != outward_total:
        raise RuntimeError(f"{asset_id}: outward normals mismatch {outward_ok}/{outward_total}")
    if signed_vol <= 0.0:
        raise RuntimeError(f"{asset_id}: negative signed volume {signed_vol:.1f}")
    if abs(float(mins[1]) - SKIRT_Z) > 0.05:
        raise RuntimeError(f"{asset_id}: min_y={mins[1]:.2f} != expected {SKIRT_Z:.2f}")
    if not (3000 <= tris <= 5500):
        raise RuntimeError(f"{asset_id}: tris={tris} outside target [3000..5500]")
    if luma_min < 0.18 or luma_max > 0.96:
        raise RuntimeError(f"{asset_id}: effective sRGB luma [{luma_min:.3f}..{luma_max:.3f}] out of bounds")
    if doc["images"][0]["uri"] != uri:
        raise RuntimeError(f"{asset_id}: bad image uri {doc['images'][0]['uri']}")

    stats = {
        "id": asset_id,
        "triangles": tris,
        "vertices": int(pos.shape[0]),
        "height_m": round(float(maxs[1] - mins[1]), 3),
        "above_ground_m": round(float(maxs[1]), 3),
        "footprint_radius_m": round(max_r, 3),
        "aabb_min_m": [round(float(v), 3) for v in mins],
        "aabb_max_m": [round(float(v), 3) for v in maxs],
        "aabb_size_m": size,
        "srgb_luma": [round(luma_min, 3), round(luma_max, 3)],
        "normals_ok": f"{outward_ok}/{outward_total}",
        "signed_vol_m3": round(signed_vol, 1),
        "texture_uri": doc["images"][0]["uri"],
    }
    print(
        f"  {asset_id:20s} tris={tris:4d} verts={int(pos.shape[0]):4d} size={size} "
        f"y=[{float(mins[1]):.1f}..{float(maxs[1]):.1f}] r={max_r:.1f}m "
        f"luma={stats['srgb_luma']} normals={stats['normals_ok']}"
    )
    return stats


# ---------------------------------------------------------------------------
# 6-Panel Verification & Mount Penguin Side-by-Side Comparison Sheet
# ---------------------------------------------------------------------------


def _make_flat_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    bsdf.inputs["Alpha"].default_value = alpha
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _aim_sun(light_obj: bpy.types.Object, from_dir: Vector) -> None:
    ray_dir = (-from_dir).normalized()
    light_obj.rotation_euler = ray_dir.to_track_quat("-Z", "Y").to_euler()


def _render_panel(
    scene: bpy.types.Scene,
    cam_loc: Vector,
    target: Vector,
    lens: float,
    rx: int,
    ry: int,
    out_path: str,
    samples: int = 24,
) -> None:
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = lens
    cam.data.clip_start = 2.0
    cam.data.clip_end = 18000.0
    fwd = (target - cam_loc).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()
    cam.rotation_euler = Matrix((right, up, -fwd)).transposed().to_quaternion().to_euler()
    scene.camera = cam

    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.14
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)


def _import_mount_penguin_for_comparison() -> bpy.types.Object | None:
    """Import `pp_mount_penguin.gltf` into the preview scene for direct style comparison."""
    mp_path = os.path.join(MODELS_DIR, "pp_mount_penguin.gltf")
    if not os.path.isfile(mp_path):
        print(f"WARNING: {mp_path} not found; skipping Mount Penguin comparison import")
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=mp_path)
    added = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if not added:
        return None
    mp = added[0]
    mp.name = "_compare_mount_penguin"
    return mp


def render_contact_sheet(massifs: list[bpy.types.Object]) -> None:
    """Render 3x2 hero verification sheet (`tools/models/previews/pp_massifs.png`):
    Row 1: [pp_massif_horn front 3/4]          | [pp_massif_ridge front 3/4]
    Row 2: [pp_massif_wall front 3/4]          | [pp_massif_cirque elevated 3/4]
    Row 3: [All 4 massifs range & silhouettes] | [Side-by-side with imported pp_mount_penguin.gltf]
    """
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    for m in massifs:
        m.hide_render = True

    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("MassifPreviewWorld")
    scene.world = world
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    ramp = nodes.new("ShaderNodeValToRGB")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    tc = nodes.new("ShaderNodeTexCoord")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (srgb_to_lin_scalar(0.616), srgb_to_lin_scalar(0.729), srgb_to_lin_scalar(0.784), 1.0)
    ramp.color_ramp.elements[1].position = 0.45
    ramp.color_ramp.elements[1].color = (srgb_to_lin_scalar(0.231), srgb_to_lin_scalar(0.427), srgb_to_lin_scalar(0.549), 1.0)
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 0.88
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.5
    sun.data.color = (1.0, 0.96, 0.89)
    sun.data.angle = math.radians(1.2)
    _aim_sun(sun, Vector((0.74, 0.46, 0.49)))

    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.name = "_prev_fill"
    fill.data.energy = 0.84
    fill.data.color = (0.58, 0.76, 0.98)
    _aim_sun(fill, Vector((-0.72, 0.35, 0.58)))

    valley_mat = _make_flat_mat("_prev_valley", (0.28, 0.40, 0.24, 1.0), alpha=0.92)
    bpy.ops.mesh.primitive_plane_add(size=12000.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.active_object
    ground.name = "_stage_valley"
    ground.data.materials.append(valley_mat)

    pw, ph = 960, 540
    tmp = [os.path.join(PREVIEW_DIR, f"_tmp_mf_{i}.png") for i in range(6)]

    panel_views = [
        (massifs[0], Vector((240.0, 1100.0, 215.0)), Vector((-10.0, 0.0, 205.0)), 36.0),   # horn
        (massifs[1], Vector((-210.0, 1120.0, 210.0)), Vector((0.0, 0.0, 195.0)), 36.0),   # ridge
        (massifs[2], Vector((220.0, 1080.0, 195.0)), Vector((0.0, 0.0, 190.0)), 36.0),    # wall
        (massifs[3], Vector((175.0, 1180.0, 310.0)), Vector((0.0, -15.0, 175.0)), 35.0),  # cirque elevated 3/4
    ]
    for idx, (src, cam_loc, target, lens) in enumerate(panel_views):
        src.location = (0.0, 0.0, 0.0)
        src.rotation_euler = (0.0, 0.0, 0.0)
        src.hide_render = False
        _render_panel(scene, cam_loc, target, lens, pw, ph, tmp[idx], samples=22)
        src.hide_render = True

    range_locs = [
        (-940.0, 40.0, 0.0),    # horn
        (-310.0, -60.0, 0.0),   # ridge
        (320.0, -30.0, 0.0),    # wall
        (960.0, 30.0, 0.0),     # cirque
    ]
    for m, loc in zip(massifs, range_locs):
        m.location = loc
        m.hide_render = False
    _render_panel(
        scene,
        cam_loc=Vector((180.0, 2650.0, 620.0)),
        target=Vector((10.0, -10.0, 195.0)),
        lens=36.0,
        rx=pw,
        ry=ph,
        out_path=tmp[4],
        samples=20,
    )

    for m in massifs:
        m.hide_render = True

    mp = _import_mount_penguin_for_comparison()
    massifs[0].location = (-640.0, -80.0, 0.0)     # horn (left flank)
    massifs[1].location = (630.0, -60.0, 0.0)      # ridge (right flank)
    massifs[2].location = (-1200.0, -320.0, 0.0)   # wall (outer left)
    massifs[3].location = (1220.0, -340.0, 0.0)    # cirque (outer right)
    for m in massifs:
        m.hide_render = False

    if mp is not None:
        mp.location = (0.0, 40.0, 85.0)
        mp.scale = (2.65, 2.65, 2.65)
        mp.hide_render = False

    _render_panel(
        scene,
        cam_loc=Vector((0.0, 2280.0, 240.0)),
        target=Vector((0.0, -40.0, 220.0)),
        lens=35.0,
        rx=pw,
        ry=ph,
        out_path=tmp[5],
        samples=24,
    )

    if mp is not None:
        bpy.data.objects.remove(mp, do_unlink=True)
    bpy.data.objects.remove(ground, do_unlink=True)
    bpy.data.objects.remove(sun, do_unlink=True)
    bpy.data.objects.remove(fill, do_unlink=True)
    for m in massifs:
        m.location = (0.0, 0.0, 0.0)
        m.hide_render = False

    ow, oh = pw * 2, ph * 3
    out = np.zeros((oh, ow, 4), dtype=np.float32)
    offsets = [
        (0, ph * 2), (pw, ph * 2),  # Row 1 (top): horn | ridge
        (0, ph),     (pw, ph),      # Row 2 (mid): wall | cirque
        (0, 0),      (pw, 0),       # Row 3 (bot): all 4 range | Mount Penguin side-by-side
    ]
    for p_path, (ox, oy) in zip(tmp, offsets):
        im = bpy.data.images.load(p_path, check_existing=False)
        arr = np.array(im.pixels[:], dtype=np.float32).reshape(ph, pw, 4)
        out[oy : oy + ph, ox : ox + pw] = arr
        bpy.data.images.remove(im)
        os.remove(p_path)

    out[:, pw - 2 : pw + 2] = (0.08, 0.11, 0.16, 1.0)
    out[ph - 2 : ph + 2, :] = (0.08, 0.11, 0.16, 1.0)
    out[ph * 2 - 2 : ph * 2 + 2, :] = (0.08, 0.11, 0.16, 1.0)

    out_path = os.path.join(PREVIEW_DIR, "pp_massifs.png")
    sheet = bpy.data.images.new("pp_massifs_sheet", ow, oh, alpha=False)
    sheet.pixels.foreach_set(out.ravel())
    sheet.file_format = "PNG"
    sheet.filepath_raw = out_path
    sheet.save()
    bpy.data.images.remove(sheet)
    print(f"wrote {out_path} ({ow}x{oh})")


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    do_export = "--preview-only" not in sys.argv
    clear_scene()

    tex_path = os.path.join(TEX_DIR, ROCK_TEX_NAME)
    if not os.path.isfile(tex_path):
        raise RuntimeError(f"Missing shared alpine rock texture: {tex_path}")

    mat = make_rock_material(tex_path)
    massifs = [
        build_massif_horn(mat),
        build_massif_ridge(mat),
        build_massif_wall(mat),
        build_massif_cirque(mat),
    ]

    if do_export:
        print("Exporting smooth-sculpted alpine mountain massifs...")
        all_stats = [export_and_verify(obj) for obj in massifs]
        stray_pngs = [f for f in os.listdir(MODELS_DIR) if f.lower().endswith(".png")]
        if stray_pngs:
            raise RuntimeError(f"Stray PNGs found in {MODELS_DIR}: {stray_pngs}")
        stats_path = os.path.join(ROOT, "target", "pp_massifs_stats.json")
        os.makedirs(os.path.dirname(stats_path), exist_ok=True)
        with open(stats_path, "w", encoding="utf-8") as f:
            json.dump(all_stats, f, indent=2)
            f.write("\n")
        print(f"wrote {stats_path}")

    render_contact_sheet(massifs)
    print("PP_MASSIFS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
