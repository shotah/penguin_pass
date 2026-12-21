# SPDX-License-Identifier: CC0-1.0
"""Author `pp_jungle_log_mossy` — Sparse Mossy Rainforest Nurse Log.

Fallen old-growth tropical trunk settled into the rainforest floor, built for
sparse jungle scatter and ruin/shrine/grove landmark kits:
- Sculptural, gently curved fluted trunk (~4.6 m long) with sweeping flared
  buttress root arms at the root-plate end, chiseled stepped wood splinters at
  the snapped crown end, and two broken branch stubs.
- Smooth shading (`face.smooth = True`) by default across curved bark, flared
  roots, draped moss blanket, sprouting fern fronds, and shelf fungi, paired
  with selective sharp creases (`edge.smooth = False` + `EDGE_SPLIT`) strictly
  on the broken wood end rims and splinter fracture ridges.
- Continuous sculpted 3D velvety moss blanket with organic scalloped drape hems
  calibrated to the jungle palette (`#2F5934` forest floor loam and `#24543D`
  deep understory shade), plus sprouting opaque 3D nurse-fern rosettes and
  restrained warm shelf-fungi brackets.
- Flared organic mossy-bark/loam slope skirt extending to `Z = -1.55 m`
  (`glTF Y = -1.55 m`) so the full 4.6 m log stays solidly grounded on 30-35°
  hillside slopes whether pitched lengthwise or crosswise
  (`origin_at_base: false`, `lift_m: 0.0`).

Outputs (exclusive writable for this asset):
- godot/assets/penguin-pass/models/pp_jungle_log_mossy.gltf (+ .bin)
- tools/models/previews/pp_jungle_log_mossy.png (4-panel sheet: front 3/4,
  opposite 3/4, lengthwise 35° slope test, crosswise 35° slope test)
- tools/models/previews/pp_jungle_log_mossy_closeup.png (broken wood end
  crease detail + draped moss/fern/fungi close-up)

Reuses existing shared pack textures read-only (never modifies or writes PNGs
in godot/assets/penguin-pass/textures/):
- ../textures/jungle_bark.png
- ../textures/jungle_foliage.png

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_jungle_log_mossy.py"
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
from collections import defaultdict

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_jungle_log_mossy"
BARK_TEX_NAME = "jungle_bark.png"
FOLIAGE_TEX_NAME = "jungle_foliage.png"

# Key structural constants (Blender Z-up, 1 unit = 1 m)
SKIRT_Z = -1.55         # Buried slope-grounding skirt depth (safe on 35-deg slopes)
LOG_X0 = -2.12          # Flared root-crown end
LOG_X1 = 2.08           # Snapped splintered crown end

# Materials: (name, texture_filename, linear baseColorFactor RGB)
# - Bark_Jungle: mossy warm grey-brown bark (reuses jungle_bark.png directly)
# - Heartwood_Jungle: warm weathered tropical timber for broken wood ends
# - Moss_Foliage: jungle_foliage.png calibrated to #2F5934 / #24543D moss tones
#   (named with "Foliage" so Godot tune_prop_materials enables LAMBERT_WRAP)
# - Fern_Foliage: fresh tropical emerald-jade nurse-log fern shoots
# - Fungi_Bracket: restrained warm straw/ochre shelf fungi accent
MATERIAL_SPECS = [
    ("Bark_Jungle",      BARK_TEX_NAME,    (1.00, 1.00, 1.00)),
    ("Heartwood_Jungle", BARK_TEX_NAME,    (1.00, 0.89, 0.66)),
    ("Moss_Foliage",     FOLIAGE_TEX_NAME, (0.62, 0.62, 0.82)),
    ("Fern_Foliage",     FOLIAGE_TEX_NAME, (1.00, 1.00, 1.00)),
    ("Fungi_Bracket",    BARK_TEX_NAME,    (1.00, 0.82, 0.56)),
]
MAT_IDX = {name: i for i, (name, _, _) in enumerate(MATERIAL_SPECS)}


# ---------------------------------------------------------------------------
# Deterministic math & colour helpers
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-8:
        return 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def safe_srgb(
    r: float, g: float, b: float, lo: float = 0.58, hi: float = 0.98
) -> tuple[float, float, float, float]:
    """Clamp sRGB channels >= 0.58 so exported linear COLOR_0 stays >= 0.29."""
    return (
        clamp(r, lo, hi),
        clamp(g, lo, hi),
        clamp(b, lo, hi),
        1.0,
    )


# ---------------------------------------------------------------------------
# Textured matte materials (read-only reuse of shared jungle_*.png)
# ---------------------------------------------------------------------------


def make_textured_material(
    name: str,
    tex_path: str,
    tint_linear: tuple[float, float, float],
) -> bpy.types.Material:
    if not os.path.isfile(tex_path):
        raise FileNotFoundError(f"Expected shared texture missing: {tex_path}")
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()

    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

    img = bpy.data.images.load(tex_path, check_existing=True)
    img.colorspace_settings.name = "sRGB"

    tex = nodes.new(type="ShaderNodeTexImage")
    tex.image = img

    vc = nodes.new(type="ShaderNodeVertexColor")
    vc.layer_name = "Col"

    mix1 = nodes.new(type="ShaderNodeMix")
    mix1.data_type = "RGBA"
    mix1.blend_type = "MULTIPLY"
    mix1.inputs["Factor"].default_value = 1.0
    links.new(tex.outputs["Color"], mix1.inputs["A"])
    links.new(vc.outputs["Color"], mix1.inputs["B"])

    if tint_linear != (1.0, 1.0, 1.0):
        tint_node = nodes.new(type="ShaderNodeRGB")
        tint_node.outputs[0].default_value = (*tint_linear, 1.0)
        mix2 = nodes.new(type="ShaderNodeMix")
        mix2.data_type = "RGBA"
        mix2.blend_type = "MULTIPLY"
        mix2.inputs["Factor"].default_value = 1.0
        links.new(mix1.outputs["Result"], mix2.inputs["A"])
        links.new(tint_node.outputs[0], mix2.inputs["B"])
        links.new(mix2.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        links.new(mix1.outputs["Result"], bsdf.inputs["Base Color"])

    bsdf.inputs["Roughness"].default_value = 0.96
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# Log spine curve & smooth continuous colour fields
# ---------------------------------------------------------------------------


def spine_pos(t: float) -> Vector:
    """Centerline of the fallen nurse log for t in [0.0, 1.0]."""
    x = lerp(LOG_X0, LOG_X1, t)
    # Graceful organic S-bend so it reads as a natural windfall trunk
    y = 0.19 * math.sin(t * math.pi * 1.12 - 0.38) - 0.05 * math.cos(t * math.pi * 2.0)
    # Settled deep into the forest floor: elevated root shoulder -> settled mid belly -> slight lifted tip
    z = 0.42 - 0.10 * math.sin(t * math.pi * 0.90) + 0.05 * ((t - 0.52) ** 2)
    return Vector((x, y, z))


def spine_tangent(t: float) -> Vector:
    dt = 1e-3
    p0 = spine_pos(clamp(t - dt, 0.0, 1.0))
    p1 = spine_pos(clamp(t + dt, 0.0, 1.0))
    return (p1 - p0).normalized()


def spine_radius(t: float, theta: float) -> float:
    """Organic fluted trunk cross-section radius at spine param t, angle theta.

    theta = 0 is +Y (front flank), pi/2 is +Z (top), pi is -Y, -pi/2 is -Z (bottom).
    """
    base_r = lerp(0.50, 0.32, smoothstep(0.0, 1.0, t))
    # Sweeping buttress root flare near t = 0
    root_flare = 0.22 * ((1.0 - smoothstep(0.0, 0.36, t)) ** 1.6)
    flute_amp = lerp(0.115, 0.024, smoothstep(0.0, 0.72, t))
    flute = flute_amp * (
        0.65 * math.cos(5.0 * theta + 0.50 + t * 1.5)
        + 0.35 * math.sin(3.0 * theta - 0.35 - t * 1.0)
    )
    # Knot swellings where broken branch stubs emerge
    knot1 = 0.048 * math.exp(-((t - 0.34) / 0.10) ** 2)
    knot2 = 0.030 * math.exp(-((t - 0.71) / 0.09) ** 2)
    # Slightly broader settled belly against the ground
    belly = 0.045 * max(0.0, -math.sin(theta))
    return max(0.19, base_r + root_flare + flute + knot1 + knot2 + belly)


def frame_from_tangent(tangent: Vector, up_hint: Vector | None = None) -> tuple[Vector, Vector]:
    """Return orthonormal (side_y, up_z) perpendicular to tangent."""
    n = tangent.normalized()
    up = up_hint if up_hint is not None else Vector((0.0, 0.0, 1.0))
    if abs(n.dot(up)) > 0.92:
        up = Vector((0.0, 1.0, 0.0))
    side_y = up.cross(n).normalized()
    up_z = n.cross(side_y).normalized()
    return side_y, up_z


def bark_col(p: Vector, up_dot: float) -> tuple[float, float, float, float]:
    """Continuous smooth sRGB vertex colour for mossy warm tropical bark."""
    sun = clamp(0.5 + 0.5 * up_dot, 0.0, 1.0)
    r = lerp(0.60, 0.93, sun)
    g = lerp(0.66, 0.90, sun)
    b = lerp(0.62, 0.81, sun)
    # Damp mossy tint near the ground line and buried earthen-bark skirt
    collar = smoothstep(0.28, -0.55, p.z)
    r = lerp(r, 0.59, collar * 0.58)
    g = lerp(g, 0.70, collar * 0.48)
    b = lerp(b, 0.62, collar * 0.45)
    wave = 0.038 * math.sin(p.x * 1.45 + p.y * 1.85)
    return safe_srgb(r + wave, g + wave * 0.85, b + wave * 0.55, lo=0.58, hi=0.95)


def heartwood_col(p: Vector, up_dot: float, radial_frac: float) -> tuple[float, float, float, float]:
    """Warm weathered golden-ochre heartwood on broken wood ends."""
    sun = clamp(0.5 + 0.5 * up_dot, 0.0, 1.0)
    core = smoothstep(0.0, 0.85, radial_frac)
    r = lerp(0.75, 0.98, 0.55 * sun + 0.45 * core)
    g = lerp(0.71, 0.94, 0.55 * sun + 0.45 * core)
    b = lerp(0.61, 0.82, 0.55 * sun + 0.45 * core)
    return safe_srgb(r, g, b, lo=0.60, hi=0.98)


def moss_col(p: Vector, up_dot: float) -> tuple[float, float, float, float]:
    """Velvety moss vertex colour calibrated for #2F5934 sunlit loam -> #24543D cool shade."""
    sun = clamp(0.5 + 0.5 * up_dot, 0.0, 1.0)
    # Sunlit top crests read warm #2F5934 forest-floor moss;
    # shaded flanks & folds cool toward #24543D teal-emerald understory shade
    r = lerp(0.60, 0.84, sun)
    g = lerp(0.71, 0.90, sun)
    b = lerp(0.84, 0.72, sun)
    wave = 0.04 * math.sin(p.x * 2.2 - p.y * 2.6 + p.z * 3.0)
    return safe_srgb(r + wave * 0.7, g + wave * 0.9, b - wave * 0.4, lo=0.58, hi=0.94)


def fern_col(t_along: float, up_dot: float) -> tuple[float, float, float, float]:
    """Fresh rainforest emerald-jade gradient along sprouting nurse-fern fronds."""
    sun = clamp(0.5 + 0.5 * up_dot, 0.0, 1.0)
    r = lerp(0.64, 0.92, 0.55 * t_along + 0.45 * sun)
    g = lerp(0.75, 0.97, 0.50 * t_along + 0.50 * sun)
    b = lerp(0.68, 0.72, 0.40 * (1.0 - t_along) + 0.30 * sun)
    return safe_srgb(r, g, b, lo=0.59, hi=0.98)


def fungi_col(radial_frac: float, up_dot: float) -> tuple[float, float, float, float]:
    """Warm cream-ochre rim and deeper russet-tan base on shelf-fungi brackets."""
    sun = clamp(0.5 + 0.5 * up_dot, 0.0, 1.0)
    r = lerp(0.74, 0.98, 0.55 * radial_frac + 0.45 * sun)
    g = lerp(0.68, 0.93, 0.55 * radial_frac + 0.45 * sun)
    b = lerp(0.58, 0.79, 0.55 * radial_frac + 0.45 * sun)
    return safe_srgb(r, g, b, lo=0.58, hi=0.98)


# ---------------------------------------------------------------------------
# BMesh outward-wound geometry builders (with selective crease tagging)
# ---------------------------------------------------------------------------


def _ensure_layers(bm: bmesh.types.BMesh):
    uv_layer = bm.loops.layers.uv.verify()
    col_layer = bm.loops.layers.color.get("Col")
    if col_layer is None:
        col_layer = bm.loops.layers.color.new("Col")
    return uv_layer, col_layer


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
) -> bmesh.types.BMFace | None:
    vl, ul, cl = list(verts), list(uvs), list(cols)
    e1 = vl[1].co - vl[0].co
    e2 = vl[2].co - vl[0].co
    if expected_out.length_squared > 1e-10 and e1.cross(e2).dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
        cl.reverse()
    try:
        f = bm.faces.new(vl)
    except ValueError:
        return None
    f.material_index = mat_idx
    f.smooth = smooth
    for loop, uv, col in zip(f.loops, ul, cl):
        loop[uv_layer].uv = uv
        loop[col_layer] = col
    return f


def _mark_edge_sharp(bm: bmesh.types.BMesh, v0: bmesh.types.BMVert, v1: bmesh.types.BMVert) -> None:
    e = bm.edges.get((v0, v1))
    if e is not None:
        e.smooth = False


def build_main_log_and_broken_ends(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Build smooth fluted main trunk + chiseled splintered broken wood ends.

    Both broken ends use asymmetric stepped shear profiles with selective sharp
    creases (`edge.smooth = False`) along the bark-to-heartwood break rim and
    splinter ridges, while the curved trunk bark stays silky smooth.
    """
    n_rings = 14
    n_seg = 16
    mat_bark = MAT_IDX["Bark_Jungle"]
    mat_heart = MAT_IDX["Heartwood_Jungle"]

    rings: list[list[bmesh.types.BMVert]] = []
    ring_centers: list[Vector] = []
    ring_uvs: list[list[tuple[float, float]]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []

    for ri in range(n_rings):
        t = ri / (n_rings - 1)
        c = spine_pos(t)
        tang = spine_tangent(t)
        side_y, up_z = frame_from_tangent(tang)
        ring_centers.append(c)

        verts, uvs, cols = [], [], []
        for si in range(n_seg):
            theta = (si / n_seg) * math.tau
            r = spine_radius(t, theta)
            ct, st = math.cos(theta), math.sin(theta)
            radial = side_y * ct + up_z * st

            # Asymmetric jagged break rim at both ends (not flat chainsaw discs)
            x_jagged = 0.0
            if ri == 0:
                # Torn uprooted end: sheared oblique break plane sloping upward-back
                x_jagged = (
                    -0.22 * math.sin(theta - 0.25)
                    - 0.11 * math.cos(3.0 * theta + 0.5)
                    + 0.06 * math.sin(5.0 * theta)
                )
            elif ri == n_rings - 1:
                # Snapped crown end: bold projecting jagged wood tongue on upper-front arc
                x_jagged = (
                    0.34 * max(0.0, math.sin(theta + 0.35)) ** 1.3
                    - 0.12 * max(0.0, -math.sin(theta + 0.2))
                    + 0.10 * math.cos(3.0 * theta - 0.8)
                )
            elif ri == n_rings - 2:
                x_jagged = 0.10 * max(0.0, math.sin(theta + 0.35))

            p = c + radial * r + tang * x_jagged
            verts.append(bm.verts.new(p))
            uvs.append((si / n_seg * 2.0, t * 3.8 + x_jagged * 0.5))
            cols.append(bark_col(p, radial.z))

        rings.append(verts)
        ring_uvs.append(uvs)
        ring_cols.append(cols)

    # Smooth curved bark trunk surface
    for ri in range(n_rings - 1):
        c_mid = 0.5 * (ring_centers[ri] + ring_centers[ri + 1])
        for si in range(n_seg):
            sn = (si + 1) % n_seg
            v00, v01 = rings[ri][si], rings[ri][sn]
            v11, v10 = rings[ri + 1][sn], rings[ri + 1][si]
            fc = 0.25 * (v00.co + v01.co + v11.co + v10.co)
            u00 = ring_uvs[ri][si]
            u01 = ring_uvs[ri][sn] if sn > 0 else (2.0, ring_uvs[ri][sn][1])
            u11 = ring_uvs[ri + 1][sn] if sn > 0 else (2.0, ring_uvs[ri + 1][sn][1])
            u10 = ring_uvs[ri + 1][si]
            _add_face_outward(
                bm,
                (v00, v01, v11, v10),
                fc - c_mid,
                mat_bark,
                uv_layer,
                col_layer,
                (u00, u01, u11, u10),
                (
                    ring_cols[ri][si],
                    ring_cols[ri][sn],
                    ring_cols[ri + 1][sn],
                    ring_cols[ri + 1][si],
                ),
                smooth=True,
            )

    # --- Chiseled stepped heartwood end caps with SELECTIVE SHARP CREASES ---
    def _build_broken_cap(
        rim_verts: list[bmesh.types.BMVert],
        end_center: Vector,
        out_axis: Vector,
        step_proj: float,
        seed: float,
    ) -> None:
        _, up_z = frame_from_tangent(out_axis)
        inner_verts: list[bmesh.types.BMVert] = []
        inner_uvs: list[tuple[float, float]] = []
        inner_cols: list[tuple[float, float, float, float]] = []

        # Compute mean axial offset of the rim so inner fracture plane projects cleanly outward
        rim_alongs = [(rv.co - end_center).dot(out_axis) for rv in rim_verts]
        mean_along = sum(rim_alongs) / len(rim_alongs)

        for si, rv in enumerate(rim_verts):
            theta = (si / n_seg) * math.tau
            rel = rv.co - end_center
            along = rim_alongs[si]
            in_plane = rel - out_axis * along
            # Crisp stepped wood cleavage shelves (strictly projecting, zero pinched holes)
            shelf = 0.5 + 0.5 * math.tanh(2.2 * math.sin(theta * 2.0 + seed))
            step_out = max(along * 0.72, mean_along) + step_proj * (0.28 + 0.72 * shelf)
            p_in = end_center + in_plane * 0.54 + out_axis * step_out
            inner_verts.append(bm.verts.new(p_in))
            inner_uvs.append((0.5 + 0.34 * math.cos(theta), 0.5 + 0.34 * math.sin(theta)))
            inner_cols.append(heartwood_col(p_in, (out_axis + up_z * 0.35).normalized().z, 0.54))

        # Slightly proud central heartwood splinter peak (clean outward convex cap)
        core_along = mean_along + step_proj * 0.78
        core_p = end_center + out_axis * core_along + up_z * 0.03
        v_core = bm.verts.new(core_p)
        core_col = heartwood_col(core_p, (out_axis + up_z * 0.25).normalized().z, 0.08)

        for si in range(n_seg):
            sn = (si + 1) % n_seg
            rv0, rv1 = rim_verts[si], rim_verts[sn]
            iv0, iv1 = inner_verts[si], inner_verts[sn]
            th0 = (si / n_seg) * math.tau
            th1 = (sn / n_seg) * math.tau
            ruv0 = (0.5 + 0.48 * math.cos(th0), 0.5 + 0.48 * math.sin(th0))
            ruv1 = (0.5 + 0.48 * math.cos(th1), 0.5 + 0.48 * math.sin(th1))
            rcol0 = heartwood_col(rv0.co, (out_axis + up_z * 0.25).normalized().z, 0.94)
            rcol1 = heartwood_col(rv1.co, (out_axis + up_z * 0.25).normalized().z, 0.94)

            fc = 0.25 * (rv0.co + rv1.co + iv1.co + iv0.co)
            exp_n = (out_axis * 1.5 + (fc - end_center) * 0.35).normalized()
            _add_face_outward(
                bm,
                (rv0, rv1, iv1, iv0),
                exp_n,
                mat_heart,
                uv_layer,
                col_layer,
                (ruv0, ruv1, inner_uvs[sn], inner_uvs[si]),
                (rcol0, rcol1, inner_cols[sn], inner_cols[si]),
                smooth=True,
            )
            fc2 = (iv0.co + iv1.co + v_core.co) / 3.0
            exp_n2 = (out_axis * 1.9 + (fc2 - end_center) * 0.15).normalized()
            _add_face_outward(
                bm,
                (iv0, iv1, v_core),
                exp_n2,
                mat_heart,
                uv_layer,
                col_layer,
                (inner_uvs[si], inner_uvs[sn], (0.5, 0.5)),
                (inner_cols[si], inner_cols[sn], core_col),
                smooth=True,
            )

        # Tag SELECTIVE SHARP CREASES strictly on the broken wood end rims & fracture ribs
        for si in range(n_seg):
            sn = (si + 1) % n_seg
            _mark_edge_sharp(bm, rim_verts[si], rim_verts[sn])
            _mark_edge_sharp(bm, inner_verts[si], inner_verts[sn])
            if si % 2 == 0:
                _mark_edge_sharp(bm, rim_verts[si], inner_verts[si])
            if si % 3 == 0:
                _mark_edge_sharp(bm, inner_verts[si], v_core)

    _build_broken_cap(rings[0], ring_centers[0], -spine_tangent(0.0), step_proj=0.12, seed=-1.2)
    _build_broken_cap(rings[-1], ring_centers[-1], spine_tangent(1.0), step_proj=0.18, seed=1.6)


def add_broken_branch_stub(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    radii: list[float],
    n_seg: int = 10,
    splinter_len: float = 0.11,
    seed: float = 0.0,
) -> None:
    """Curved smooth-shaded branch stub ending in a creased snapped heartwood tip."""
    mat_bark = MAT_IDX["Bark_Jungle"]
    mat_heart = MAT_IDX["Heartwood_Jungle"]
    n_rings = len(pts)

    rings: list[list[bmesh.types.BMVert]] = []
    ring_uvs: list[list[tuple[float, float]]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []

    for ri, (c, rad) in enumerate(zip(pts, radii)):
        if ri == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif ri == n_rings - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[ri + 1] - pts[ri - 1]).normalized()
        side_y, up_z = frame_from_tangent(tang)
        t = ri / (n_rings - 1)

        verts, uvs, cols = [], [], []
        for si in range(n_seg):
            theta = (si / n_seg) * math.tau
            flute = 1.0 + 0.07 * math.cos(3.0 * theta + seed + t * 2.0)
            radial = side_y * math.cos(theta) + up_z * math.sin(theta)
            jag = 0.0
            if ri == n_rings - 1:
                jag = splinter_len * (0.68 * math.sin(theta + seed) + 0.32 * math.cos(2.0 * theta - seed))
            p = c + radial * (rad * flute) + tang * jag
            verts.append(bm.verts.new(p))
            uvs.append((si / n_seg, t * 1.5))
            cols.append(bark_col(p, radial.z))
        rings.append(verts)
        ring_uvs.append(uvs)
        ring_cols.append(cols)

    for ri in range(n_rings - 1):
        c_mid = 0.5 * (pts[ri] + pts[ri + 1])
        for si in range(n_seg):
            sn = (si + 1) % n_seg
            v00, v01 = rings[ri][si], rings[ri][sn]
            v11, v10 = rings[ri + 1][sn], rings[ri + 1][si]
            fc = 0.25 * (v00.co + v01.co + v11.co + v10.co)
            u00 = ring_uvs[ri][si]
            u01 = ring_uvs[ri][sn] if sn > 0 else (1.0, ring_uvs[ri][sn][1])
            u11 = ring_uvs[ri + 1][sn] if sn > 0 else (1.0, ring_uvs[ri + 1][sn][1])
            u10 = ring_uvs[ri + 1][si]
            _add_face_outward(
                bm,
                (v00, v01, v11, v10),
                fc - c_mid,
                mat_bark,
                uv_layer,
                col_layer,
                (u00, u01, u11, u10),
                (
                    ring_cols[ri][si],
                    ring_cols[ri][sn],
                    ring_cols[ri + 1][sn],
                    ring_cols[ri + 1][si],
                ),
                smooth=True,
            )

    # Closed base cap embedded inside trunk
    tang0 = (pts[1] - pts[0]).normalized()
    v_bot = bm.verts.new(pts[0] - tang0 * 0.04)
    for si in range(n_seg):
        sn = (si + 1) % n_seg
        _add_face_outward(
            bm,
            (rings[0][sn], rings[0][si], v_bot),
            -tang0,
            mat_bark,
            uv_layer,
            col_layer,
            ((0.5, 0.5), (0.5, 0.5), (0.5, 0.5)),
            (ring_cols[0][sn], ring_cols[0][si], ring_cols[0][si]),
            smooth=True,
        )

    # Creased snapped heartwood tip cap
    tang1 = (pts[-1] - pts[-2]).normalized()
    v_top = bm.verts.new(pts[-1] + tang1 * (splinter_len * 0.55))
    top_col = heartwood_col(v_top.co, tang1.z, 0.12)
    for si in range(n_seg):
        sn = (si + 1) % n_seg
        th0 = (si / n_seg) * math.tau
        th1 = (sn / n_seg) * math.tau
        _add_face_outward(
            bm,
            (rings[-1][si], rings[-1][sn], v_top),
            tang1,
            mat_heart,
            uv_layer,
            col_layer,
            (
                (0.5 + 0.4 * math.cos(th0), 0.5 + 0.4 * math.sin(th0)),
                (0.5 + 0.4 * math.cos(th1), 0.5 + 0.4 * math.sin(th1)),
                (0.5, 0.5),
            ),
            (
                heartwood_col(rings[-1][si].co, tang1.z, 0.90),
                heartwood_col(rings[-1][sn].co, tang1.z, 0.90),
                top_col,
            ),
            smooth=True,
        )
    for si in range(n_seg):
        sn = (si + 1) % n_seg
        _mark_edge_sharp(bm, rings[-1][si], rings[-1][sn])
        if si % 3 == 0:
            _mark_edge_sharp(bm, rings[-1][si], v_top)


def add_swept_root_arm(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    pts: list[Vector],
    radii: list[float],
    n_seg: int = 8,
    creased_tip: bool = False,
) -> None:
    """Sweeping organic buttress root arm curving outward from the fallen root plate."""
    mat_bark = MAT_IDX["Bark_Jungle"]
    mat_tip = MAT_IDX["Heartwood_Jungle"] if creased_tip else mat_bark
    n_rings = len(pts)

    rings: list[list[bmesh.types.BMVert]] = []
    ring_uvs: list[list[tuple[float, float]]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []

    for ri, (c, rad) in enumerate(zip(pts, radii)):
        if ri == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif ri == n_rings - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[ri + 1] - pts[ri - 1]).normalized()
        side_a, side_b = frame_from_tangent(tang)
        t = ri / (n_rings - 1)

        verts, uvs, cols = [], [], []
        for si in range(n_seg):
            theta = (si / n_seg) * math.tau
            # Slight oval fin cross-section (taller than wide like a kapok buttress rib)
            radial = side_a * (math.cos(theta) * rad * 0.85) + side_b * (math.sin(theta) * rad * 1.15)
            p = c + radial
            verts.append(bm.verts.new(p))
            uvs.append((si / n_seg, t * 1.8))
            cols.append(bark_col(p, radial.normalized().z))
        rings.append(verts)
        ring_uvs.append(uvs)
        ring_cols.append(cols)

    for ri in range(n_rings - 1):
        c_mid = 0.5 * (pts[ri] + pts[ri + 1])
        for si in range(n_seg):
            sn = (si + 1) % n_seg
            v00, v01 = rings[ri][si], rings[ri][sn]
            v11, v10 = rings[ri + 1][sn], rings[ri + 1][si]
            fc = 0.25 * (v00.co + v01.co + v11.co + v10.co)
            u00 = ring_uvs[ri][si]
            u01 = ring_uvs[ri][sn] if sn > 0 else (1.0, ring_uvs[ri][sn][1])
            u11 = ring_uvs[ri + 1][sn] if sn > 0 else (1.0, ring_uvs[ri + 1][sn][1])
            u10 = ring_uvs[ri + 1][si]
            _add_face_outward(
                bm,
                (v00, v01, v11, v10),
                fc - c_mid,
                mat_bark,
                uv_layer,
                col_layer,
                (u00, u01, u11, u10),
                (
                    ring_cols[ri][si],
                    ring_cols[ri][sn],
                    ring_cols[ri + 1][sn],
                    ring_cols[ri + 1][si],
                ),
                smooth=True,
            )

    tang0 = (pts[1] - pts[0]).normalized()
    tang1 = (pts[-1] - pts[-2]).normalized()
    v_start = bm.verts.new(pts[0] - tang0 * 0.04)
    v_end = bm.verts.new(pts[-1] + tang1 * 0.04)
    for si in range(n_seg):
        sn = (si + 1) % n_seg
        _add_face_outward(
            bm,
            (rings[0][sn], rings[0][si], v_start),
            -tang0,
            mat_bark,
            uv_layer,
            col_layer,
            ((0.5, 0.5), (0.5, 0.5), (0.5, 0.5)),
            (ring_cols[0][sn], ring_cols[0][si], ring_cols[0][si]),
            smooth=True,
        )
        end_c = heartwood_col(v_end.co, tang1.z, 0.3) if creased_tip else ring_cols[-1][si]
        _add_face_outward(
            bm,
            (rings[-1][si], rings[-1][sn], v_end),
            tang1,
            mat_tip,
            uv_layer,
            col_layer,
            ((0.5, 0.5), (0.5, 0.5), (0.5, 0.5)),
            (end_c, end_c, end_c),
            smooth=True,
        )
        if creased_tip:
            _mark_edge_sharp(bm, rings[-1][si], rings[-1][sn])


def build_buried_slope_skirt(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Flared organic mossy-bark & forest-loam root-cradle skirt down to SKIRT_Z.

    Sits cleanly tucked below Z = 0.0 on flat terrain, and forms a sculpted
    flared mossy-bark bank cradling the entire 4.6 m trunk on 30-35° slopes
    with zero hovering gap regardless of orientation.
    """
    mat_bark = MAT_IDX["Bark_Jungle"]
    n_perimeter = 28

    def contour_point(u_frac: float, scale_xy: float, z_val: float, flare: float, tier_idx: int) -> Vector:
        ang = u_frac * math.tau
        ca, sa = math.cos(ang), math.sin(ang)
        t = clamp(0.5 + 0.5 * ca, 0.0, 1.0)
        sp = spine_pos(t)
        # Keep skirt tucked strictly beneath the log footprint at Z = 0.0,
        # flaring organically outward ONLY as it descends below ground.
        half_len = 2.18 * scale_xy + flare * 0.28
        x = ca * half_len
        base_w = lerp(0.52, 0.33, smoothstep(0.0, 1.0, t))
        # Natural earthen-root rib undulations (stronger below Z = 0 for sculpted bank look)
        rib_scale = 0.055 if tier_idx <= 1 else 0.11
        rib = rib_scale * (
            0.60 * math.sin(ang * 6.0 + 0.7 + tier_idx * 0.25)
            + 0.40 * math.cos(ang * 9.0 - 0.5)
        )
        y = sp.y + sa * ((base_w + rib) * scale_xy + flare * 0.32)
        return Vector((x, y, z_val))

    tiers = [
        (0.18, 0.78, 0.00),     # tucked inside log lower belly
        (0.00, 0.96, 0.02),     # subtle ground-line collar
        (-0.38, 1.04, 0.18),    # upper mossy soil/root bank
        (-0.96, 1.12, 0.38),    # battered hillside anchor apron
        (SKIRT_Z, 1.20, 0.56),  # deep closed base at Z = -1.55 m
    ]

    rings: list[list[bmesh.types.BMVert]] = []
    ring_uvs: list[list[tuple[float, float]]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []

    for ti, (z_base, s_xy, flare) in enumerate(tiers):
        verts, uvs, cols = [], [], []
        for pi in range(n_perimeter):
            uf = pi / n_perimeter
            p = contour_point(uf, s_xy, z_base, flare, ti)
            if ti == 0:
                t_along = clamp((p.x - LOG_X0) / (LOG_X1 - LOG_X0), 0.0, 1.0)
                p.z = spine_pos(t_along).z - 0.14
            elif ti == 1:
                # Undulate subtly around Z = -0.02..+0.03 so flat ground hides the seam naturally
                p.z = -0.01 + 0.035 * math.sin(uf * math.tau * 5.0 + 0.4)
            verts.append(bm.verts.new(p))
            uvs.append((uf * 4.5, (p.z - SKIRT_Z) * 0.75))
            # Blend smoothly toward mossy forest-floor shadow below ground
            up_est = 0.25 if ti <= 1 else (-0.05 if ti == 2 else -0.28)
            cols.append(bark_col(p, up_est))
        rings.append(verts)
        ring_uvs.append(uvs)
        ring_cols.append(cols)

    for ti in range(len(tiers) - 1):
        for pi in range(n_perimeter):
            pn = (pi + 1) % n_perimeter
            v00, v01 = rings[ti][pi], rings[ti][pn]
            v11, v10 = rings[ti + 1][pn], rings[ti + 1][pi]
            fc = 0.25 * (v00.co + v01.co + v11.co + v10.co)
            out_dir = Vector((fc.x * 0.35, fc.y, 0.22 if ti == 0 else 0.08)).normalized()
            u00 = ring_uvs[ti][pi]
            u01 = ring_uvs[ti][pn] if pn > 0 else (4.5, ring_uvs[ti][pn][1])
            u11 = ring_uvs[ti + 1][pn] if pn > 0 else (4.5, ring_uvs[ti + 1][pn][1])
            u10 = ring_uvs[ti + 1][pi]
            _add_face_outward(
                bm,
                (v00, v01, v11, v10),
                out_dir,
                mat_bark,
                uv_layer,
                col_layer,
                (u00, u01, u11, u10),
                (
                    ring_cols[ti][pi],
                    ring_cols[ti][pn],
                    ring_cols[ti + 1][pn],
                    ring_cols[ti + 1][pi],
                ),
                smooth=True,
            )

    # Closed top (tucked inside log) and flat bottom at SKIRT_Z
    v_top = bm.verts.new(Vector((0.0, 0.0, 0.22)))
    v_bot = bm.verts.new(Vector((0.0, 0.0, SKIRT_Z)))
    c_top = bark_col(v_top.co, 0.4)
    c_bot = bark_col(v_bot.co, -0.7)
    for pi in range(n_perimeter):
        pn = (pi + 1) % n_perimeter
        _add_face_outward(
            bm,
            (rings[0][pi], rings[0][pn], v_top),
            Vector((0.0, 0.0, 1.0)),
            mat_bark,
            uv_layer,
            col_layer,
            (ring_uvs[0][pi], ring_uvs[0][pn], (0.5, 0.5)),
            (ring_cols[0][pi], ring_cols[0][pn], c_top),
            smooth=True,
        )
        _add_face_outward(
            bm,
            (rings[-1][pn], rings[-1][pi], v_bot),
            Vector((0.0, 0.0, -1.0)),
            mat_bark,
            uv_layer,
            col_layer,
            (ring_uvs[-1][pn], ring_uvs[-1][pi], (0.5, 0.5)),
            (ring_cols[-1][pn], ring_cols[-1][pi], c_bot),
            smooth=True,
        )


def add_draped_moss_blanket(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    t0: float,
    t1: float,
    n_len: int,
    n_arc: int,
    thickness: float,
    seed: float,
) -> None:
    """Build a continuous solid 3D velvety moss mantle draped seamlessly over the log.

    Instead of separate ball blobs, this wraps directly onto the log's curved
    spine with organic scalloped side drapes, soft top tuft swells, and rounded
    tucked hems embedded cleanly inside the outer bark so zero dark seams form.
    """
    mat_moss = MAT_IDX["Moss_Foliage"]

    outer_grid: list[list[bmesh.types.BMVert]] = []
    inner_grid: list[list[bmesh.types.BMVert]] = []
    uv_grid: list[list[tuple[float, float]]] = []
    col_grid: list[list[tuple[float, float, float, float]]] = []
    norm_grid: list[list[Vector]] = []

    for li in range(n_len):
        u_len = li / (n_len - 1)
        t = lerp(t0, t1, u_len)
        c = spine_pos(t)
        tang = spine_tangent(t)
        side_y, up_z = frame_from_tangent(tang)

        # Organic scalloped drape reach down front (+Y, theta~0) and back (-Y, theta~pi)
        end_taper = math.sin(u_len * math.pi)
        front_reach = math.radians(lerp(64.0, 12.0, end_taper) + 18.0 * math.sin(u_len * math.pi * 2.5 + seed))
        back_reach = math.radians(lerp(116.0, 170.0, end_taper) + 16.0 * math.cos(u_len * math.pi * 2.1 - seed))

        row_out, row_in, row_uv, row_col, row_n = [], [], [], [], []
        for ai in range(n_arc):
            u_arc = ai / (n_arc - 1)
            theta = lerp(front_reach, back_reach, u_arc)
            r_bark = spine_radius(t, theta)
            radial = side_y * math.cos(theta) + up_z * math.sin(theta)

            # Soft rounded pillow thickness: thickest across the top ridge, tapering smoothly into bark at hems
            arc_env = math.sin(u_arc * math.pi) ** 0.72
            len_env = math.sin(u_len * math.pi) ** 0.65
            tuft = (
                1.0
                + 0.28 * math.sin(u_len * math.pi * 5.0 + seed) * math.sin(u_arc * math.pi)
                + 0.16 * math.cos(u_len * math.pi * 3.0 - u_arc * math.pi * 2.0 + seed)
            )
            # Outer moss surface rises cleanly off the bark, tucking 1.8 cm inside bark right at the hem border
            h_out = lerp(-0.018, thickness * tuft, arc_env * len_env)
            # Inner backing shell stays cleanly buried 7.5 cm inside the bark
            h_in = -0.075

            p_out = c + radial * (r_bark + h_out)
            p_in = c + radial * (r_bark + h_in)

            row_out.append(bm.verts.new(p_out))
            row_in.append(bm.verts.new(p_in))
            row_uv.append((u_len * 2.6, u_arc * 1.4))
            row_col.append(moss_col(p_out, radial.z))
            row_n.append(radial)

        outer_grid.append(row_out)
        inner_grid.append(row_in)
        uv_grid.append(row_uv)
        col_grid.append(row_col)
        norm_grid.append(row_n)

    # Outer visible velvety moss surface
    for li in range(n_len - 1):
        for ai in range(n_arc - 1):
            v00, v01 = outer_grid[li][ai], outer_grid[li][ai + 1]
            v11, v10 = outer_grid[li + 1][ai + 1], outer_grid[li + 1][ai]
            exp_n = (norm_grid[li][ai] + norm_grid[li][ai + 1] + norm_grid[li + 1][ai + 1] + norm_grid[li + 1][ai]).normalized()
            _add_face_outward(
                bm,
                (v00, v01, v11, v10),
                exp_n,
                mat_moss,
                uv_layer,
                col_layer,
                (uv_grid[li][ai], uv_grid[li][ai + 1], uv_grid[li + 1][ai + 1], uv_grid[li + 1][ai]),
                (col_grid[li][ai], col_grid[li][ai + 1], col_grid[li + 1][ai + 1], col_grid[li + 1][ai]),
                smooth=True,
            )
            # Inner backing surface (buried inside trunk so shell is closed & positive volume)
            i00, i01 = inner_grid[li][ai], inner_grid[li][ai + 1]
            i11, i10 = inner_grid[li + 1][ai + 1], inner_grid[li + 1][ai]
            _add_face_outward(
                bm,
                (i00, i10, i11, i01),
                -exp_n,
                mat_moss,
                uv_layer,
                col_layer,
                (uv_grid[li][ai], uv_grid[li + 1][ai], uv_grid[li + 1][ai + 1], uv_grid[li][ai + 1]),
                (col_grid[li][ai], col_grid[li + 1][ai], col_grid[li + 1][ai + 1], col_grid[li][ai + 1]),
                smooth=True,
            )

    # Close all 4 tucked rim borders (buried slightly inside trunk bark)
    for li in range(n_len - 1):
        # Front hem (ai = 0)
        _add_face_outward(
            bm,
            (outer_grid[li][0], outer_grid[li + 1][0], inner_grid[li + 1][0], inner_grid[li][0]),
            (norm_grid[li][0] - norm_grid[li][1]).normalized(),
            mat_moss,
            uv_layer,
            col_layer,
            (uv_grid[li][0], uv_grid[li + 1][0], uv_grid[li + 1][0], uv_grid[li][0]),
            (col_grid[li][0], col_grid[li + 1][0], col_grid[li + 1][0], col_grid[li][0]),
            smooth=True,
        )
        # Back hem (ai = n_arc - 1)
        _add_face_outward(
            bm,
            (outer_grid[li + 1][-1], outer_grid[li][-1], inner_grid[li][-1], inner_grid[li + 1][-1]),
            (norm_grid[li][-1] - norm_grid[li][-2]).normalized(),
            mat_moss,
            uv_layer,
            col_layer,
            (uv_grid[li + 1][-1], uv_grid[li][-1], uv_grid[li][-1], uv_grid[li + 1][-1]),
            (col_grid[li + 1][-1], col_grid[li][-1], col_grid[li][-1], col_grid[li + 1][-1]),
            smooth=True,
        )

    t0_out = -spine_tangent(t0)
    t1_out = spine_tangent(t1)
    for ai in range(n_arc - 1):
        _add_face_outward(
            bm,
            (outer_grid[0][ai + 1], outer_grid[0][ai], inner_grid[0][ai], inner_grid[0][ai + 1]),
            t0_out,
            mat_moss,
            uv_layer,
            col_layer,
            (uv_grid[0][ai + 1], uv_grid[0][ai], uv_grid[0][ai], uv_grid[0][ai + 1]),
            (col_grid[0][ai + 1], col_grid[0][ai], col_grid[0][ai], col_grid[0][ai + 1]),
            smooth=True,
        )
        _add_face_outward(
            bm,
            (outer_grid[-1][ai], outer_grid[-1][ai + 1], inner_grid[-1][ai + 1], inner_grid[-1][ai]),
            t1_out,
            mat_moss,
            uv_layer,
            col_layer,
            (uv_grid[-1][ai], uv_grid[-1][ai + 1], uv_grid[-1][ai + 1], uv_grid[-1][ai]),
            (col_grid[-1][ai], col_grid[-1][ai + 1], col_grid[-1][ai + 1], col_grid[-1][ai]),
            smooth=True,
        )

    # Isolate the buried inner-backing perimeter normals (completely inside the trunk)
    # so the opposing inner backing shell never pulls the visible outer moss hem normals inward.
    for li in range(n_len - 1):
        _mark_edge_sharp(bm, outer_grid[li][0], outer_grid[li + 1][0])
        _mark_edge_sharp(bm, outer_grid[li][-1], outer_grid[li + 1][-1])
        _mark_edge_sharp(bm, inner_grid[li][0], inner_grid[li + 1][0])
        _mark_edge_sharp(bm, inner_grid[li][-1], inner_grid[li + 1][-1])
    for ai in range(n_arc - 1):
        _mark_edge_sharp(bm, outer_grid[0][ai], outer_grid[0][ai + 1])
        _mark_edge_sharp(bm, outer_grid[-1][ai], outer_grid[-1][ai + 1])
        _mark_edge_sharp(bm, inner_grid[0][ai], inner_grid[0][ai + 1])
        _mark_edge_sharp(bm, inner_grid[-1][ai], inner_grid[-1][ai + 1])


def add_ground_moss_tuft(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    radii: tuple[float, float, float],
    yaw: float,
    seed: float,
) -> None:
    """Low nestled mossy bolster tucked seamlessly into the ground collar beside the log."""
    mat_moss = MAT_IDX["Moss_Foliage"]
    tmp = bmesh.new()
    bmesh.ops.create_icosphere(tmp, subdivisions=2, radius=1.0)
    rot = Matrix.Rotation(yaw, 3, "Z")
    rx, ry, rz = radii

    vmap: dict[int, bmesh.types.BMVert] = {}
    vnorm: dict[int, Vector] = {}
    for idx, tv in enumerate(tmp.verts):
        d = tv.co.normalized()
        lump = 1.0 + 0.14 * math.sin(d.x * 2.5 + seed) * math.cos(d.y * 2.3 - seed)
        z_sq = 0.45 if d.z < 0.0 else 1.0
        local = Vector((d.x * rx * lump, d.y * ry * lump, d.z * rz * lump * z_sq))
        world = center + rot @ local
        vmap[idx] = bm.verts.new(world)
        vnorm[idx] = (rot @ d).normalized()

    for tf in tmp.faces:
        idxs = [v.index for v in tf.verts]
        verts = tuple(vmap[i] for i in idxs)
        fc = sum((v.co for v in verts), Vector()) / len(verts)
        uvs = tuple((0.5 + (v.co.x - center.x) * 0.6, 0.5 + (v.co.y - center.y) * 0.6) for v in verts)
        cols = tuple(moss_col(vmap[i].co, vnorm[i].z) for i in idxs)
        _add_face_outward(bm, verts, fc - center, mat_moss, uv_layer, col_layer, uvs, cols, smooth=True)
    tmp.free()


def add_fern_frond(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    yaw: float,
    length: float,
    max_width: float,
    arch_height: float,
    droop: float,
    roll: float = 0.0,
) -> None:
    """Build one solid closed opaque 3D tropical fern frond with graceful fountain arch."""
    mat_fern = MAT_IDX["Fern_Foliage"]
    n_steps = 6
    fwd = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    right = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    up = Vector((0.0, 0.0, 1.0))

    spine: list[Vector] = []
    for i in range(n_steps):
        t = i / (n_steps - 1)
        # Graceful outward sweep right from the base so fronds open like a tropical fountain
        reach = length * (0.14 * t + 0.86 * (t ** 1.08))
        z_arch = arch_height * math.sin(t * math.pi * 0.74) - droop * (t ** 2.3)
        sway = 0.035 * length * math.sin(t * math.pi) * math.sin(yaw * 2.1)
        spine.append(origin + fwd * reach + right * sway + up * z_arch)

    v_base = bm.verts.new(origin - up * 0.06)
    v_tip = bm.verts.new(spine[-1])

    rings: list[list[bmesh.types.BMVert]] = []
    ring_uvs: list[list[tuple[float, float]]] = []
    ring_cols: list[list[tuple[float, float, float, float]]] = []
    ring_quad_n: list[list[Vector]] = []

    for i in range(1, n_steps - 1):
        t = i / (n_steps - 1)
        tang = (spine[i + 1] - spine[i - 1]).normalized()
        side = up.cross(tang)
        if side.length < 1e-4:
            side = right
        else:
            side.normalize()
        loc_up = tang.cross(side).normalized()
        cr, sr = math.cos(roll * t), math.sin(roll * t)
        side_r = side * cr + loc_up * sr
        up_r = -side * sr + loc_up * cr

        # Tapered slender stem at base -> bold readable tropical blade -> sharp pointed tip
        w = max_width * (math.sin(t * math.pi) ** 0.82) * (1.0 - 0.15 * t)
        thick_top = 0.020 * (1.0 - 0.45 * t)
        thick_bot = 0.017 * (1.0 - 0.45 * t)
        camber_drop = min(0.012 * w, thick_bot * 0.35)

        p0 = spine[i] + up_r * thick_top
        p1 = spine[i] + side_r * w - up_r * camber_drop
        p2 = spine[i] - up_r * thick_bot
        p3 = spine[i] - side_r * w - up_r * camber_drop

        verts = [bm.verts.new(p0), bm.verts.new(p1), bm.verts.new(p2), bm.verts.new(p3)]
        uvs = [(0.5, t), (0.95, t), (0.5, t), (0.05, t)]
        cols = [
            fern_col(t, up_r.z),
            fern_col(t, (side_r * 0.6 + up_r * 0.4).z),
            fern_col(t, -up_r.z * 0.8),
            fern_col(t, (-side_r * 0.6 + up_r * 0.4).z),
        ]
        q_norms = [
            (up_r * 2.0 + side_r * 0.45).normalized(),
            (-up_r * 2.0 + side_r * 0.45).normalized(),
            (-up_r * 2.0 - side_r * 0.45).normalized(),
            (up_r * 2.0 - side_r * 0.45).normalized(),
        ]
        rings.append(verts)
        ring_uvs.append(uvs)
        ring_cols.append(cols)
        ring_quad_n.append(q_norms)

    base_col = fern_col(0.0, 0.2)
    for k in range(4):
        kn = (k + 1) % 4
        _add_face_outward(
            bm,
            (v_base, rings[0][k], rings[0][kn]),
            ring_quad_n[0][k],
            mat_fern,
            uv_layer,
            col_layer,
            ((0.5, 0.0), ring_uvs[0][k], ring_uvs[0][kn]),
            (base_col, ring_cols[0][k], ring_cols[0][kn]),
            smooth=True,
        )

    for ri in range(len(rings) - 1):
        for k in range(4):
            kn = (k + 1) % 4
            exp_n = (ring_quad_n[ri][k] + ring_quad_n[ri + 1][k]).normalized()
            _add_face_outward(
                bm,
                (rings[ri][k], rings[ri][kn], rings[ri + 1][kn], rings[ri + 1][k]),
                exp_n,
                mat_fern,
                uv_layer,
                col_layer,
                (ring_uvs[ri][k], ring_uvs[ri][kn], ring_uvs[ri + 1][kn], ring_uvs[ri + 1][k]),
                (ring_cols[ri][k], ring_cols[ri][kn], ring_cols[ri + 1][kn], ring_cols[ri + 1][k]),
                smooth=True,
            )

    tip_col = fern_col(1.0, 0.5)
    for k in range(4):
        kn = (k + 1) % 4
        _add_face_outward(
            bm,
            (rings[-1][k], rings[-1][kn], v_tip),
            ring_quad_n[-1][k],
            mat_fern,
            uv_layer,
            col_layer,
            (ring_uvs[-1][k], ring_uvs[-1][kn], (0.5, 1.0)),
            (ring_cols[-1][k], ring_cols[-1][kn], tip_col),
            smooth=True,
        )


def add_fern_rosette(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    center: Vector,
    count: int,
    base_len: float,
    base_width: float,
    base_arch: float,
    yaw_offset: float,
    seed: float,
) -> None:
    """Sprout an asymmetric radial rosette of 3D nurse-log fern fronds."""
    for i in range(count):
        frac = i / count
        yaw = yaw_offset + frac * math.tau + (hash1(i, seed) - 0.5) * 0.32
        scale = 0.80 + 0.34 * hash1(i + 10, seed)
        upright = 1.12 if (i % 2 == 0) else 0.82
        add_fern_frond(
            bm,
            uv_layer,
            col_layer,
            origin=center + Vector((0.03 * math.cos(yaw), 0.03 * math.sin(yaw), -0.02)),
            yaw=yaw,
            length=base_len * scale,
            max_width=base_width * (0.90 + 0.20 * hash1(i + 20, seed)),
            arch_height=base_arch * scale * upright,
            droop=0.18 * scale / upright,
            roll=(hash1(i + 30, seed) - 0.5) * 0.28,
        )


def add_shelf_fungus(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    origin: Vector,
    out_dir: Vector,
    radius: float,
    thickness: float,
    seed: float,
) -> None:
    """Build a solid fan-shaped bracket fungus emerging horizontally from bark."""
    mat_fungi = MAT_IDX["Fungi_Bracket"]
    fwd = Vector((out_dir.x, out_dir.y, 0.0))
    if fwd.length < 1e-4:
        fwd = Vector((0.0, 1.0, 0.0))
    fwd.normalize()
    side = Vector((-fwd.y, fwd.x, 0.0))
    up = Vector((0.0, 0.0, 1.0))

    n_arc = 7
    v_top_c = bm.verts.new(origin - fwd * 0.05 + up * (thickness * 0.78))
    v_bot_c = bm.verts.new(origin - fwd * 0.05 - up * (thickness * 0.45))

    rim_top, rim_bot, rim_uvs = [], [], []
    for i in range(n_arc):
        u = i / (n_arc - 1)
        ang = lerp(-math.pi * 0.46, math.pi * 0.46, u)
        scallop = 1.0 + 0.10 * math.sin(u * math.pi * 3.0 + seed)
        r = radius * scallop * (0.78 + 0.22 * math.cos(ang))
        radial = fwd * math.cos(ang) + side * math.sin(ang)
        p_mid = origin + radial * r
        rim_top.append(bm.verts.new(p_mid + up * (thickness * 0.26)))
        rim_bot.append(bm.verts.new(p_mid - up * (thickness * 0.14)))
        rim_uvs.append((0.5 + 0.45 * math.sin(ang), 0.15 + 0.75 * math.cos(ang)))

    c_top_c = fungi_col(0.15, 0.85)
    c_bot_c = fungi_col(0.15, -0.75)

    for i in range(n_arc - 1):
        c_rt0 = fungi_col(0.95, 0.75)
        c_rt1 = fungi_col(0.95, 0.75)
        c_rb0 = fungi_col(0.85, -0.60)
        c_rb1 = fungi_col(0.85, -0.60)
        _add_face_outward(
            bm, (v_top_c, rim_top[i], rim_top[i + 1]), up, mat_fungi, uv_layer, col_layer,
            ((0.5, 0.1), rim_uvs[i], rim_uvs[i + 1]), (c_top_c, c_rt0, c_rt1), smooth=True,
        )
        _add_face_outward(
            bm, (v_bot_c, rim_bot[i + 1], rim_bot[i]), -up, mat_fungi, uv_layer, col_layer,
            ((0.5, 0.1), rim_uvs[i + 1], rim_uvs[i]), (c_bot_c, c_rb1, c_rb0), smooth=True,
        )
        fc = 0.25 * (rim_top[i].co + rim_top[i + 1].co + rim_bot[i + 1].co + rim_bot[i].co)
        _add_face_outward(
            bm, (rim_top[i], rim_bot[i], rim_bot[i + 1], rim_top[i + 1]), (fc - origin).normalized(),
            mat_fungi, uv_layer, col_layer,
            (rim_uvs[i], rim_uvs[i], rim_uvs[i + 1], rim_uvs[i + 1]),
            (c_rt0, c_rb0, c_rb1, c_rt1), smooth=True,
        )

    _add_face_outward(
        bm, (v_top_c, v_bot_c, rim_bot[0], rim_top[0]), -fwd - side * 0.4, mat_fungi, uv_layer, col_layer,
        ((0.5, 0.1), (0.5, 0.1), rim_uvs[0], rim_uvs[0]),
        (c_top_c, c_bot_c, fungi_col(0.5, -0.4), fungi_col(0.5, 0.4)), smooth=True,
    )
    _add_face_outward(
        bm, (v_top_c, rim_top[-1], rim_bot[-1], v_bot_c), -fwd + side * 0.4, mat_fungi, uv_layer, col_layer,
        ((0.5, 0.1), rim_uvs[-1], rim_uvs[-1], (0.5, 0.1)),
        (c_top_c, fungi_col(0.5, 0.4), fungi_col(0.5, -0.4), c_bot_c), smooth=True,
    )


# ---------------------------------------------------------------------------
# Assemble complete `pp_jungle_log_mossy` object
# ---------------------------------------------------------------------------


def build_jungle_log_mossy(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer, col_layer = _ensure_layers(bm)

    # 1) Smooth fluted fallen main trunk + chiseled creased broken wood ends
    build_main_log_and_broken_ends(bm, uv_layer, col_layer)

    # 2) Two sculptural broken branch stubs (smooth bark + creased snapped heartwood tips)
    stub1_base = spine_pos(0.33) + Vector((0.0, -0.05, 0.14))
    add_broken_branch_stub(
        bm,
        uv_layer,
        col_layer,
        pts=[
            stub1_base,
            stub1_base + Vector((-0.16, -0.20, 0.28)),
            stub1_base + Vector((-0.30, -0.34, 0.56)),
            stub1_base + Vector((-0.40, -0.42, 0.80)),
        ],
        radii=[0.20, 0.155, 0.125, 0.10],
        n_seg=10,
        splinter_len=0.11,
        seed=0.7,
    )

    stub2_base = spine_pos(0.71) + Vector((0.0, 0.10, 0.10))
    add_broken_branch_stub(
        bm,
        uv_layer,
        col_layer,
        pts=[
            stub2_base,
            stub2_base + Vector((0.16, 0.24, 0.15)),
            stub2_base + Vector((0.32, 0.40, 0.29)),
        ],
        radii=[0.14, 0.11, 0.088],
        n_seg=9,
        splinter_len=0.085,
        seed=2.1,
    )

    # 3) Sweeping organic buttress root fins hugging the root shoulder & plunging cleanly
    # into the buried skirt (zero dangling tips even on 35-deg crosswise slopes)
    r0 = spine_pos(0.11)
    # Front buttress root fin sweeping outward & plunging cleanly into the skirt core
    add_swept_root_arm(
        bm,
        uv_layer,
        col_layer,
        pts=[
            r0 + Vector((0.36, 0.24, 0.14)),
            r0 + Vector((0.02, 0.50, 0.06)),
            r0 + Vector((-0.24, 0.62, -0.32)),
            Vector((r0.x - 0.34, r0.y + 0.66, SKIRT_Z + 0.08)),
        ],
        radii=[0.20, 0.16, 0.15, 0.16],
        n_seg=8,
        creased_tip=False,
    )
    # Back buttress root fin sweeping backward & anchoring deep inside the skirt
    add_swept_root_arm(
        bm,
        uv_layer,
        col_layer,
        pts=[
            r0 + Vector((0.30, -0.24, 0.12)),
            r0 + Vector((-0.02, -0.50, 0.05)),
            r0 + Vector((-0.26, -0.60, -0.34)),
            Vector((r0.x - 0.36, r0.y - 0.64, SKIRT_Z + 0.08)),
        ],
        radii=[0.19, 0.155, 0.145, 0.155],
        n_seg=8,
        creased_tip=False,
    )

    # 4) Deep buried flared mossy-bark root-cradle slope skirt (to Z = -1.55 m)
    build_buried_slope_skirt(bm, uv_layer, col_layer)

    # 5) Continuous velvety 3D draped moss blankets (#2F5934 / #24543D) + nestled collar drifts
    # Primary lush moss mantle across root shoulder & center nurse saddle
    add_draped_moss_blanket(
        bm, uv_layer, col_layer,
        t0=0.06, t1=0.65, n_len=10, n_arc=9, thickness=0.145, seed=1.4,
    )
    # Secondary moss mantle toward the snapped crown (leaves natural bare bark window between)
    add_draped_moss_blanket(
        bm, uv_layer, col_layer,
        t0=0.68, t1=0.93, n_len=6, n_arc=7, thickness=0.118, seed=4.8,
    )
    # Two elongated low mossy collar drifts tucked seamlessly against the trunk base
    for t_c, side_s, rads, yaw_d, sd in [
        (0.32,  1.0, (0.68, 0.24, 0.14),   6.0, 2.1),
        (0.58, -1.0, (0.72, 0.26, 0.15),  -8.0, 5.3),
    ]:
        c = spine_pos(t_c)
        r_surf = spine_radius(t_c, 0.0 if side_s > 0 else math.pi)
        pos = Vector((c.x, c.y + side_s * (r_surf - 0.12), 0.00))
        add_ground_moss_tuft(bm, uv_layer, col_layer, pos, rads, math.radians(yaw_d), sd)

    # 6) Two sculptural nurse-log tropical fern rosettes + smaller root-end sprout
    rosette1_c = spine_pos(0.46) + Vector((0.0, 0.02, spine_radius(0.46, math.pi * 0.5) + 0.07))
    add_fern_rosette(
        bm, uv_layer, col_layer,
        center=rosette1_c, count=6, base_len=0.76, base_width=0.11, base_arch=0.48,
        yaw_offset=0.22, seed=11.0,
    )

    rosette2_c = spine_pos(0.79) + Vector((0.0, -0.02, spine_radius(0.79, math.pi * 0.5) + 0.05))
    add_fern_rosette(
        bm, uv_layer, col_layer,
        center=rosette2_c, count=5, base_len=0.58, base_width=0.095, base_arch=0.36,
        yaw_offset=0.78, seed=23.0,
    )

    rosette3_c = spine_pos(0.18) + Vector((0.0, 0.06, spine_radius(0.18, math.pi * 0.5) + 0.06))
    add_fern_rosette(
        bm, uv_layer, col_layer,
        center=rosette3_c, count=4, base_len=0.48, base_width=0.085, base_arch=0.30,
        yaw_offset=-0.42, seed=37.0,
    )

    # 7) Clustered warm shelf-fungi brackets tucked along both damp bark flanks
    fungi_specs = [
        (0.32,  1.0, -0.04, 0.19, 0.062, 1.0),
        (0.36,  1.0, -0.11, 0.145, 0.048, 2.0),
        (0.28,  1.0, -0.14, 0.12, 0.042, 3.0),
        (0.62, -1.0, -0.02, 0.18, 0.058, 4.0),
        (0.66, -1.0, -0.10, 0.135, 0.046, 5.0),
        (0.84,  1.0, -0.05, 0.13, 0.044, 6.0),
    ]
    for t, side_s, dz, rad, thick, seed in fungi_specs:
        th = 0.0 if side_s > 0 else math.pi
        c = spine_pos(t)
        tang = spine_tangent(t)
        side_y, _ = frame_from_tangent(tang)
        r_surf = spine_radius(t, th)
        out_dir = side_y * side_s
        pos = c + out_dir * (r_surf - 0.02) + Vector((0.0, 0.0, dz))
        add_shelf_fungus(bm, uv_layer, col_layer, pos, out_dir, rad, thick, seed)

    bmesh.ops.triangulate(bm, faces=bm.faces[:])

    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    for m in mats:
        mesh.materials.append(m)

    if mesh.color_attributes:
        idx = mesh.color_attributes.find("Col")
        if idx >= 0:
            mesh.color_attributes.active_color_index = idx
            mesh.color_attributes.render_color_index = idx

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)

    # Selective sharp creases ONLY along edges explicitly tagged `edge.smooth = False`
    # (broken wood end rims and splinter fracture ridges).
    es = obj.modifiers.new(name="BrokenWoodCreases", type="EDGE_SPLIT")
    es.use_edge_angle = False
    es.use_edge_sharp = True

    return obj


# ---------------------------------------------------------------------------
# Export & strict glTF audit
# ---------------------------------------------------------------------------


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
        raise RuntimeError(f"glTF export failed: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        name_l = (img.get("name", "") + " " + old).lower()
        chosen = BARK_TEX_NAME if "bark" in name_l else FOLIAGE_TEX_NAME
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    tint_by_name = {name: tint for name, _, tint in MATERIAL_SPECS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        tr, tg, tb = tint_by_name.get(mat["name"], (1.0, 1.0, 1.0))
        pbr["baseColorFactor"] = [round(tr, 4), round(tg, 4), round(tb, 4), 1.0]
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


def _check_shell_winding(
    positions: list[tuple[float, float, float]], indices: list[int]
) -> tuple[int, int]:
    """Check connected shells welded by quantized position for inverted winding."""
    def qkey(p):
        return (round(p[0], 4), round(p[1], 4), round(p[2], 4))

    q_id: dict[tuple[float, float, float], int] = {}
    v_to_q = []
    for p in positions:
        k = qkey(p)
        if k not in q_id:
            q_id[k] = len(q_id)
        v_to_q.append(q_id[k])

    adj: dict[int, set[int]] = defaultdict(set)
    tris = []
    for ti in range(0, len(indices), 3):
        a, b, c = indices[ti], indices[ti + 1], indices[ti + 2]
        qa, qb, qc = v_to_q[a], v_to_q[b], v_to_q[c]
        tris.append((a, b, c, qa, qb, qc))
        adj[qa].add(qb)
        adj[qb].add(qa)
        adj[qb].add(qc)
        adj[qc].add(qb)
        adj[qc].add(qa)
        adj[qa].add(qc)

    comp: dict[int, int] = {}
    cid = 0
    for q in adj:
        if q in comp:
            continue
        stack = [q]
        comp[q] = cid
        while stack:
            cur = stack.pop()
            for nb in adj[cur]:
                if nb not in comp:
                    comp[nb] = cid
                    stack.append(nb)
        cid += 1

    vols = [0.0] * cid
    for a, b, c, qa, _, _ in tris:
        pa, pb, pc = Vector(positions[a]), Vector(positions[b]), Vector(positions[c])
        vols[comp[qa]] += pa.dot(pb.cross(pc)) / 6.0

    inverted = sum(1 for v in vols if v < -1e-5)
    return cid, inverted


def verify_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            assert k not in node, f"unexpected node transform '{k}'"

    img_uris = [img.get("uri", "") for img in doc.get("images", [])]
    assert len(img_uris) >= 2, f"expected >=2 external textures, got {img_uris}"
    for uri in img_uris:
        assert uri in (
            f"../textures/{BARK_TEX_NAME}",
            f"../textures/{FOLIAGE_TEX_NAME}",
        ), f"bad image uri '{uri}'"
        tex_abs = os.path.normpath(os.path.join(os.path.dirname(path), uri))
        assert os.path.isfile(tex_abs), f"missing external texture {tex_abs}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] >= 0.96
        assert "baseColorTexture" in pbr, f"material {mat['name']} missing baseColorTexture"
        spec = mat.get("extensions", {}).get("KHR_materials_specular", {}).get("specularFactor")
        assert spec == 0.0

    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    max_r = 0.0
    total_tris = 0
    c0_min = 1.0
    c0_max = 0.0
    out_ok = 0
    out_tot = 0
    surfaces = []

    all_positions: list[tuple[float, float, float]] = []
    all_indices: list[int] = []

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert "COLOR_0" in attrs, "missing COLOR_0"
        assert "COLOR_1" not in attrs, "unexpected COLOR_1"
        assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"

        positions = _read_accessor(doc, blob, attrs["POSITION"])
        normals = _read_accessor(doc, blob, attrs["NORMAL"])
        indices = _read_accessor(doc, blob, prim["indices"])
        colors = _read_accessor(doc, blob, attrs["COLOR_0"])

        base_idx = len(all_positions)
        all_positions.extend(positions)
        all_indices.extend(i + base_idx for i in indices)

        for x, y, z in positions:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for c in colors:
            c0_min = min(c0_min, min(c[:3]))
            c0_max = max(c0_max, max(c[:3]))
        for ti in range(0, len(indices), 3):
            pa = Vector(positions[indices[ti]])
            pb = Vector(positions[indices[ti + 1]])
            pc = Vector(positions[indices[ti + 2]])
            gn = (pb - pa).cross(pc - pa)
            if gn.length < 1e-8:
                continue
            an = (
                Vector(normals[indices[ti]])
                + Vector(normals[indices[ti + 1]])
                + Vector(normals[indices[ti + 2]])
            )
            out_tot += 1
            if gn.dot(an) > 0.0:
                out_ok += 1

        mat_name = doc["materials"][prim["material"]]["name"]
        prim_tris = len(indices) // 3
        surfaces.append((mat_name, prim_tris))
        total_tris += prim_tris

    total_shells, total_inverted = _check_shell_winding(all_positions, all_indices)

    assert c0_min >= 0.27, f"COLOR_0 min {c0_min:.4f} < 0.27"
    assert abs(mins[1] - SKIRT_Z) < 0.02, f"buried skirt min Y={mins[1]:.3f} != {SKIRT_Z}"
    assert total_inverted == 0, f"found {total_inverted} inverted closed shells"
    assert out_ok == out_tot, f"outward normals mismatch {out_ok}/{out_tot}"

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    return dict(
        triangles=total_tris,
        shells=total_shells,
        inverted_shells=total_inverted,
        normals_ok=f"{out_ok}/{out_tot}",
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        height_above_ground_m=round(maxs[1], 3),
        buried_depth_m=round(mins[1], 3),
        footprint_radius_m=round(max_r, 3),
        c0_min=round(c0_min, 4),
        c0_max=round(c0_max, 4),
        material_count=len(doc["materials"]),
        surfaces=surfaces,
        textures=sorted(set(img_uris)),
    )


# ---------------------------------------------------------------------------
# Previews: 4-panel overview & 35° slope-grounding sheet + close-up detail
# ---------------------------------------------------------------------------


def _make_preview_mat(
    name: str, rgba_val: tuple[float, float, float, float], alpha: float = 1.0
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba_val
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
    right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def _setup_lighting_and_world(scene: bpy.types.Scene) -> None:
    world = scene.world or bpy.data.worlds.new("JungleLogPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.58, 0.76, 0.75, 1.0)
        bg.inputs[1].default_value = 0.85

    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 2.9
    sun.data.color = (1.0, 0.95, 0.84)
    sun.rotation_euler = (math.radians(42), 0.0, math.radians(-30))

    bpy.ops.object.light_add(type="AREA", location=(6.0, -14.0, 6.0))
    fill = bpy.context.active_object
    fill.data.energy = 420.0
    fill.data.size = 12.0
    fill.data.color = (0.82, 0.94, 0.96)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(20))


def _render_scene(scene: bpy.types.Scene, out_path: str, samples: int = 32) -> None:
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = samples
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)


def render_previews(src: bpy.types.Object) -> tuple[str, str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    sheet_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    closeup_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_closeup.png")

    def _clear_stage():
        for o in list(bpy.data.objects):
            if o is src:
                o.hide_render = True
            else:
                bpy.data.objects.remove(o, do_unlink=True)

    # ---- 1) 4-panel overview & 35° slope-grounding sheet ----
    _clear_stage()
    floor_mat = _make_preview_mat("JungleFloorPad", (0.31, 0.44, 0.28, 1.0), alpha=1.0)
    slope_mat = _make_preview_mat("JungleSlope35", (0.34, 0.46, 0.30, 1.0), alpha=0.52)
    datum_mat = _make_preview_mat("DatumBar", (0.95, 0.98, 1.0, 1.0), alpha=0.95)
    ref_mat = _make_preview_mat("ScaleRef180", (0.88, 0.42, 0.14, 1.0), alpha=1.0)

    dup1 = src.copy()
    dup1.location = (-8.2, 0.0, 0.0)
    dup1.rotation_euler = (0.0, 0.0, math.radians(-16.0))
    dup1.hide_render = False
    bpy.context.collection.objects.link(dup1)

    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.10, depth=1.80, location=(-11.1, -0.6, 0.90))
    bpy.context.active_object.data.materials.append(ref_mat)

    dup2 = src.copy()
    dup2.location = (-2.6, 0.0, 0.0)
    dup2.rotation_euler = (0.0, 0.0, math.radians(156.0))
    dup2.hide_render = False
    bpy.context.collection.objects.link(dup2)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-5.6, 0.0, -1.50))
    ground = bpy.context.active_object
    ground.scale = (12.6, 7.5, 3.00)
    ground.data.materials.append(floor_mat)

    # Panel 3: 35° lengthwise slope test
    dup3 = src.copy()
    dup3.location = (3.4, 0.0, 0.0)
    dup3.rotation_euler = (0.0, 0.0, math.radians(6.0))
    dup3.hide_render = False
    bpy.context.collection.objects.link(dup3)

    slope_rad = math.radians(35.0)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(3.4, 0.0, 0.0))
    slope_a = bpy.context.active_object
    slope_a.scale = (6.0, 3.8, 0.14)
    slope_a.rotation_euler = (0.0, slope_rad, 0.0)
    slope_a.location = (3.4 - 0.07 * math.sin(slope_rad), 0.0, -0.07 * math.cos(slope_rad))
    slope_a.data.materials.append(slope_mat)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(3.4, -2.0, 0.0))
    dbar1 = bpy.context.active_object
    dbar1.scale = (5.4, 0.04, 0.04)
    dbar1.data.materials.append(datum_mat)

    # Panel 4: 35° crosswise slope test
    dup4 = src.copy()
    dup4.location = (9.2, 0.0, 0.0)
    dup4.rotation_euler = (0.0, 0.0, math.radians(82.0))
    dup4.hide_render = False
    bpy.context.collection.objects.link(dup4)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(9.2, 0.0, 0.0))
    slope_b = bpy.context.active_object
    slope_b.scale = (4.6, 5.4, 0.14)
    slope_b.rotation_euler = (0.0, slope_rad, 0.0)
    slope_b.location = (9.2 - 0.07 * math.sin(slope_rad), 0.0, -0.07 * math.cos(slope_rad))
    slope_b.data.materials.append(slope_mat)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(9.2, -2.6, 0.0))
    dbar2 = bpy.context.active_object
    dbar2.scale = (4.0, 0.04, 0.04)
    dbar2.data.materials.append(datum_mat)

    bpy.context.view_layer.update()
    scene = bpy.context.scene
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 660
    _setup_lighting_and_world(scene)

    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 24.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 150.0
    _aim_camera(cam, Vector((-0.2, -22.0, 5.6)), Vector((-0.2, 0.0, 0.15)))
    scene.camera = cam

    _render_scene(scene, sheet_path, samples=32)

    # ---- 2) Close-up on broken wood end creases, draped moss, ferns & fungi ----
    _clear_stage()
    floor_mat2 = _make_preview_mat("JungleFloorPad2", (0.31, 0.44, 0.28, 1.0), alpha=1.0)

    c1 = src.copy()
    c1.location = (-2.4, 0.0, 0.0)
    c1.rotation_euler = (0.0, 0.0, math.radians(-58.0))
    c1.hide_render = False
    bpy.context.collection.objects.link(c1)

    c2 = src.copy()
    c2.location = (2.4, 0.0, 0.0)
    c2.rotation_euler = (0.0, 0.0, math.radians(128.0))
    c2.hide_render = False
    bpy.context.collection.objects.link(c2)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -1.50))
    ground2 = bpy.context.active_object
    ground2.scale = (14.0, 10.0, 3.00)
    ground2.data.materials.append(floor_mat2)

    bpy.context.view_layer.update()
    scene.render.resolution_x = 1440
    scene.render.resolution_y = 720
    _setup_lighting_and_world(scene)

    bpy.ops.object.camera_add()
    cam2 = bpy.context.active_object
    cam2.data.type = "ORTHO"
    cam2.data.ortho_scale = 8.4
    cam2.data.clip_start = 0.1
    cam2.data.clip_end = 100.0
    _aim_camera(cam2, Vector((0.0, -11.0, 3.6)), Vector((0.0, 0.0, 0.55)))
    scene.camera = cam2

    _render_scene(scene, closeup_path, samples=32)

    _clear_stage()
    src.hide_render = False
    return sheet_path, closeup_path


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()

    tex_paths = {
        BARK_TEX_NAME: os.path.join(TEX_DIR, BARK_TEX_NAME),
        FOLIAGE_TEX_NAME: os.path.join(TEX_DIR, FOLIAGE_TEX_NAME),
    }
    mats = [
        make_textured_material(name, tex_paths[tname], tint)
        for name, tname, tint in MATERIAL_SPECS
    ]

    obj = build_jungle_log_mossy(mats)
    gltf_path = export_gltf(obj)
    info = verify_gltf(gltf_path)
    sheet_path, closeup_path = render_previews(obj)

    print(
        f"VERIFIED {ASSET_ID}: tris={info['triangles']} shells={info['shells']} "
        f"inverted={info['inverted_shells']} normals={info['normals_ok']} "
        f"mats={info['material_count']} surfaces={info['surfaces']} "
        f"textures={info['textures']} "
        f"aabb_min={info['aabb_min_m']} aabb_max={info['aabb_max_m']} "
        f"aabb_size={info['aabb_size_m']} height_above_ground={info['height_above_ground_m']} m "
        f"buried_depth={info['buried_depth_m']} m footprint_r={info['footprint_radius_m']} m "
        f"c0=[{info['c0_min']}, {info['c0_max']}]"
    )
    print(f"PREVIEW_SHEET: {sheet_path}")
    print(f"PREVIEW_CLOSEUP: {closeup_path}")
    print("PP_JUNGLE_LOG_MOSSY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
