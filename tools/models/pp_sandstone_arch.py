# SPDX-License-Identifier: CC0-1.0
"""Pass 2 (Final Polish) for `pp_sandstone_arch` (Hero Road-Spanning Natural Red-Rock Arch).

Authors a monumental, sculpted Utah Arches / Monument Valley carved Navajo sandstone rock
formation spanning the road for the Redrock Caldera desert course, matching
`docs/art-direction.md` (Stylized Graphic Travel-Poster aesthetic) and
`docs/blender-assets.md`.

Geological & sculptural design:
- Bold, faceted, multi-stepped Navajo sandstone cliff massing rather than a smooth tube:
  - Broad, craggy, multi-tiered outer cliff buttresses on both flanks (wider at the base,
    stepping inward via crisp horizontal sedimentary ledges, undercut shale partings, and
    layered foreground/midground cleaved canyon ribs).
  - Asymmetric, thick sculpted sandstone lintel & flat-stepped mesa-slab caprock across
    the top with a sweeping wind-carved underside vault, natural overhangs, and bold
    vertical fracture planes (`EDGE_SPLIT` at 44 deg).
  - Multi-scale clusters of angular cleaved sandstone talus slabs & desert boulders nested
    naturally around both pillar bases (strictly outside |X| >= 5.5 m).
- Cohesive painterly Utah Navajo red-rock strata textures (`sandstone_arch_strata.png`,
  `sandstone_arch_talus.png`): warm terracotta (#B86A42), sunlit sandstone (#D49563),
  muted ochre (#A6623B), and subtle iron-oxide seams (#7A422B) — horizontal in world Z
  with organic ripple, cross-bedding, and desert varnish, zero zebra stripes.

Structural & clearance contract (Blender Z-up, 1 unit = 1 m):
- Road passes straight along Blender Y (glTF Z) through the arch opening.
- Pillars stand on the left (-X) and right (+X) sides of the road.
- Clear road opening width: >= 11.0 m (|X| >= 5.5 m completely clear for Z in [0.0, 7.8 m]).
- Clear vertical headroom: arch soffit >= 8.2 m above Z = 0.0 m across |X| <= 4.8 m.
- Buried bedrock roots: pillars and cliff buttresses extend solidly down to Z = -3.80 m
  with closed bottom caps (`origin_at_base: false`, `lift_m: 0.0`).
- Target triangles: 3,500-5,500.
- Matte PBR: roughness = 0.96, metallic = 0.0, specularFactor = 0.0, doubleSided = false,
  sRGB texture luminance in [0.18, 0.88], linear COLOR_0 >= 0.27, 0 inverted closed shells.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_sandstone_arch.py"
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
import numpy as np
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")

ASSET_ID = "pp_sandstone_arch"
ROOT_Z0 = -3.80
TEX_SIZE = 512

# Clearance guardrails (with build safety margins)
MIN_CLEAR_HALF_X = 5.50
SAFE_CLEAR_HALF_X = 5.78
CLEAR_WALL_TOP_Z = 7.80
MIN_HEADROOM_HALF_X = 4.80
MIN_HEADROOM_Z = 8.20
SAFE_HEADROOM_Z = 8.70


# ---------------------------------------------------------------------------
# Colour & math helpers
# ---------------------------------------------------------------------------


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


def clamp01(x: float) -> float:
    return clamp(x, 0.0, 1.0)


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp01((x - edge0) / max(1e-8, edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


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


def strata_step_profile(z: float) -> float:
    """Crisp stepped Navajo sandstone cliff-ledge profile as a function of world Z.

    Produces broad monumental sandstone cliff benches separated by recessed shale
    partings so horizontal bedding reads directly in 3D silhouette and shadow.
    """
    b1 = math.tanh(math.sin(z * 0.85 + 0.40) * 3.0)
    b2 = math.tanh(math.sin(z * 1.90 - 0.75) * 2.5)
    b3 = math.tanh(math.sin(z * 3.30 + 1.15) * 1.8)
    notches = 0.0
    for zn, depth, w in (
        (1.85, 0.42, 0.30),
        (4.65, 0.48, 0.32),
        (7.50, 0.44, 0.30),
        (10.60, 0.42, 0.32),
        (13.30, 0.36, 0.28),
    ):
        notches += depth * math.exp(-((z - zn) / w) ** 2)
    return 0.50 * b1 + 0.28 * b2 + 0.14 * b3 - notches


def strata_uv(p: Vector) -> tuple[float, float]:
    """Continuous seam-free UV mapping with V strictly locked to world Z height.

    Because the strata textures are strictly periodic in U (period 1.0), this smooth
    linear horizontal projection has zero branch cuts, zero face-boundary flips, and
    keeps geological strata dead horizontal across piers, buttresses, caprock, and talus.
    """
    u = p.x * 0.044 + p.y * 0.038
    v = (p.z + 3.80) * 0.064
    return (u, v)


def rock_ao_color(p: Vector, n: Vector, is_talus: bool = False) -> tuple[float, float, float, float]:
    """Continuous smooth sRGB vertex AO (kept >= 0.62 sRGB -> linear >= 0.34 >= 0.27).

    Paints warm sunlit sandstone shelves & mesa caprock tops vs cool canyon plum-indigo
    shaded arch soffit, overhang undercuts, and anchored bedrock roots.
    """
    h_t = smoothstep(-3.80, 15.5, p.z)
    base = 0.73 + 0.21 * h_t

    up_fac = clamp(n.z, -1.0, 1.0)
    # Warm graphic travel-poster lift on horizontal mesa benches & caprock tables
    sun_lift = 0.105 * (max(0.0, up_fac) ** 1.15)
    under_shade = 0.135 * (max(0.0, -up_fac) ** 0.88)

    # Extra cool plum-indigo canyon shadow inside the wind-carved arch soffit vault
    in_vault = (
        smoothstep(7.8, 3.6, abs(p.x))
        * smoothstep(13.6, 8.6, p.z)
        * max(0.0, -up_fac * 0.82 + 0.25)
    )
    vault_shade = 0.105 * in_vault

    # Subtle geological ledge contrast (brighter proud benches, shaded shale partings)
    st = strata_step_profile(p.z)
    ledge_mod = 0.036 * clamp(st, -1.0, 1.0)

    # Ground collar anchoring near & below Z = 0
    root_shade = 0.068 * (1.0 - smoothstep(-2.4, 0.85, p.z))

    v = base + sun_lift - under_shade - vault_shade + ledge_mod - root_shade
    if is_talus:
        v -= 0.025
    v = clamp(v, 0.63, 1.00)

    # Warm sunlit desert sandstone tops, cool plum-indigo canyon shadows underneath
    warm = (max(0.0, up_fac) ** 1.1) * 0.048 + h_t * 0.016
    cool = max(0.0, -up_fac) * 0.052 + in_vault * 0.065

    r = clamp01(v + warm * 0.88 - cool * 0.80)
    g = clamp01(v + warm * 0.30 - cool * 0.56)
    b = clamp01(v - warm * 0.50 + cool * 0.98)
    return (max(0.62, r), max(0.62, g), max(0.62, b), 1.0)


# ---------------------------------------------------------------------------
# Vectorized seamless 512x512 painterly Utah Navajo sandstone textures
# ---------------------------------------------------------------------------


def _vnoise_grid(u: np.ndarray, v: np.ndarray, px: int, py: int, seed: float) -> np.ndarray:
    x = u * px
    y = v * py
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0 = ix % px
    x1 = (ix + 1) % px
    y0 = iy % py
    y1 = (iy + 1) % py

    def h2(gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
        val = np.sin(gx * 127.1 + gy * 311.7 + seed * 74.7) * 43758.5453123
        return val - np.floor(val)

    a = h2(x0, y0)
    b = h2(x1, y0)
    c = h2(x0, y1)
    d = h2(x1, y1)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def _fbm_grid(u: np.ndarray, v: np.ndarray, fx: int, fy: int, octaves: int, seed: float) -> np.ndarray:
    val = np.zeros_like(u)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        val += amp * _vnoise_grid(u, v, fx, fy, seed + o * 13.7)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / norm


def _save_png(filename: str, rgb: np.ndarray) -> str:
    os.makedirs(TEX_DIR, exist_ok=True)
    rgb = np.clip(rgb, 0.0, 1.0)
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    min_l = float(lum.min())
    max_l = float(lum.max())
    avg_l = float(lum.mean())
    assert 0.18 <= min_l and max_l <= 0.88, (
        f"{filename} sRGB luma [{min_l:.3f}, {max_l:.3f}] outside [0.18, 0.88]"
    )

    h, w, _ = rgb.shape
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = rgb.astype(np.float32)

    img = bpy.data.images.new(filename, w, h, alpha=False)
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    path = os.path.join(TEX_DIR, filename)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.reload()
    print(f"wrote {path} (luma min={min_l:.3f} avg={avg_l:.3f} max={max_l:.3f})")
    return path


def _sample_strata_palette(vw: np.ndarray, bands: list[tuple[float, int]], blend_w: float) -> np.ndarray:
    """Evaluate cohesive, softly blended periodic horizontal Navajo sandstone beds."""
    n = len(bands)
    edges = [b[0] for b in bands] + [1.0]
    cols = [hex_srgb(b[1]) for b in bands]
    out = np.zeros((*vw.shape, 3), dtype=np.float64)

    for i in range(n):
        v0, v1 = edges[i], edges[i + 1]
        c_cur = np.array(cols[i], dtype=np.float64)
        c_prev = np.array(cols[(i - 1) % n], dtype=np.float64)
        c_next = np.array(cols[(i + 1) % n], dtype=np.float64)

        mask = (vw >= v0) & (vw < v1)
        if not np.any(mask):
            continue
        sub_v = vw[mask]
        col = np.broadcast_to(c_cur, (sub_v.size, 3)).copy()

        bw = min(blend_w, 0.42 * (v1 - v0))
        lo_m = (sub_v - v0) < bw
        if np.any(lo_m):
            t = 0.5 + 0.5 * (sub_v[lo_m] - v0) / max(1e-6, bw)
            t = t * t * (3.0 - 2.0 * t)
            col[lo_m] = c_prev * (1.0 - t[:, None]) + c_cur * t[:, None]
        hi_m = (v1 - sub_v) < bw
        if np.any(hi_m):
            t = 0.5 + 0.5 * (v1 - sub_v[hi_m]) / max(1e-6, bw)
            t = t * t * (3.0 - 2.0 * t)
            col[hi_m] = c_next * (1.0 - t[:, None]) + c_cur * t[:, None]

        out[mask] = col
    return out


def generate_textures() -> dict[str, str]:
    """Generate two 512x512 cohesive painterly Utah Navajo red-rock sandstone textures.

    Follows `docs/art-direction.md` Desert palette:
    - Warm terracotta (#B86A42)
    - Sunlit sandstone (#D49563)
    - Muted ochre (#A6623B)
    - Subtle thin iron-oxide sedimentary seams (#7A422B)
    Zero bright cream or harsh zebra stripes!
    """
    lin = np.linspace(0.0, 1.0, TEX_SIZE, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)  # v is world-Z vertical axis

    # 1) sandstone_arch_strata.png — Painterly cohesive Utah Navajo sandstone:
    # Gentle organic bedding ripple (strictly horizontal overall, natural rocky undulation)
    warp = (
        0.006 * np.sin(u * math.tau * 1.0 + 0.4)
        + 0.003 * np.sin(u * math.tau * 2.0 - 1.1)
        + 0.015 * (_fbm_grid(u, v, 4, 4, 3, 14.3) - 0.5)
    )
    vw = (v + warp) % 1.0

    # Cohesive warm Navajo red-rock beds: rich terracotta, sunlit ochre, muted sienna —
    # NO bright cream stripes!
    main_bands = [
        (0.00, 0xB86A42),  # warm Navajo terracotta base (22%)
        (0.22, 0xCA8252),  # sunlit sandstone bed (18%)
        (0.40, 0xA6623B),  # muted desert ochre formation (16%)
        (0.56, 0xD49563),  # warm sunlit sandstone bench (15%)
        (0.71, 0xAE613C),  # deeper red-rock terracotta (16%)
        (0.87, 0xC67D4E),  # warm canyon ochre cap bed (13%)
    ]
    strata_rgb = _sample_strata_palette(vw, main_bands, blend_w=0.040)

    # Organic discontinuous thin iron-oxide sedimentary seams (#7A422B) —
    # modulated strongly by low-frequency noise along U and slightly warped so they
    # weather naturally in and out instead of reading as ruled horizontal pencil lines!
    iron_col = np.array(hex_srgb(0x7A422B), dtype=np.float64)
    seam_warp = 0.012 * (_fbm_grid(u, v, 6, 4, 3, 39.1) - 0.5)
    vw_seam = (vw + seam_warp) % 1.0
    seam_break = np.clip((_fbm_grid(u, v, 5, 3, 3, 31.4) - 0.28) / 0.55, 0.0, 1.0)
    seam_mask = np.zeros_like(vw)
    for sv, sw, strength in (
        (0.15, 0.010, 0.42),
        (0.41, 0.012, 0.46),
        (0.62, 0.009, 0.36),
        (0.85, 0.011, 0.44),
    ):
        dv = np.abs(((vw_seam - sv + 0.5) % 1.0) - 0.5)
        seam_mask = np.maximum(seam_mask, strength * np.exp(-((dv / sw) ** 2)))
    seam_alpha = np.clip(seam_mask * (0.28 + 0.72 * seam_break), 0.0, 0.50)
    strata_rgb = (
        strata_rgb * (1.0 - seam_alpha[:, :, None])
        + iron_col * seam_alpha[:, :, None]
    )

    # Fine wind-blown Navajo cross-bedding & horizontal painterly sandstone micro-laminae
    cross_v = (v + 0.07 * np.sin(u * math.tau * 2.0 + v * math.tau * 1.0)) % 1.0
    lam_h = 0.960 + 0.080 * _fbm_grid(u, vw, 3, 24, 2, 19.7)
    lam_x = 0.975 + 0.050 * _fbm_grid(u, cross_v, 4, 16, 2, 53.2)

    # Broad painterly matte rock washes (Firewatch-style color cohesion across cliff planes)
    macro_warm = _fbm_grid(u, v, 4, 4, 3, 27.1)
    sunlit_wash = np.array(hex_srgb(0xD49563), dtype=np.float64)
    ochre_wash = np.array(hex_srgb(0xA6623B), dtype=np.float64)
    wash_t = np.clip((macro_warm - 0.32) / 0.42, 0.0, 1.0)
    wash_rgb = ochre_wash * (1.0 - wash_t[:, :, None]) + sunlit_wash * wash_t[:, :, None]
    strata_rgb = strata_rgb * 0.80 + wash_rgb * 0.20

    # Restrained vertical desert-varnish mineral streaks draped down steep cliff faces
    varnish_n = _fbm_grid(u, v, 11, 2, 3, 43.8)
    varnish_mask = np.clip((varnish_n - 0.56) / 0.38, 0.0, 1.0)
    varnish_col = np.array(hex_srgb(0x7A422B), dtype=np.float64)
    strata_rgb = (
        strata_rgb * (1.0 - 0.24 * varnish_mask[:, :, None])
        + varnish_col * (0.24 * varnish_mask[:, :, None])
    )

    # Calm matte sandstone surface texture (clean at 800p, zero photo grit)
    grain = 0.968 + 0.064 * (_fbm_grid(u, v, 12, 12, 2, 61.9) - 0.5)
    strata_rgb = strata_rgb * lam_h[:, :, None] * lam_x[:, :, None] * grain[:, :, None]
    p_strata = _save_png("sandstone_arch_strata.png", strata_rgb)

    # 2) sandstone_arch_talus.png — Weathered canyon sandstone & desert-dusted fallen slabs
    warp_t = (
        0.008 * np.sin(u * math.tau * 2.0 + 1.8)
        + 0.014 * (_fbm_grid(u, v, 4, 4, 2, 79.4) - 0.5)
    )
    vw_t = (v + warp_t) % 1.0
    talus_bands = [
        (0.00, 0xB86A42),  # canyon terracotta (32%)
        (0.32, 0xA6623B),  # muted desert ochre (22%)
        (0.54, 0xCD8958),  # warm sunlit sandstone (26%)
        (0.80, 0xB1653E),  # weathered mesa sienna (20%)
    ]
    talus_rgb = _sample_strata_palette(vw_t, talus_bands, blend_w=0.048)
    t_macro = 0.92 + 0.16 * _fbm_grid(u, v, 4, 4, 3, 93.2)
    t_lam = 0.972 + 0.056 * _fbm_grid(u, vw_t, 2, 16, 2, 113.1)
    t_dust = np.clip((_fbm_grid(u, v, 5, 4, 2, 107.5) - 0.50) / 0.45, 0.0, 1.0)
    dust_col = np.array(hex_srgb(0xCE9766), dtype=np.float64)
    talus_rgb = (
        talus_rgb * t_macro[:, :, None] * t_lam[:, :, None] * (1.0 - 0.20 * t_dust[:, :, None])
        + dust_col * (0.20 * t_dust[:, :, None])
    )
    p_talus = _save_png("sandstone_arch_talus.png", talus_rgb)

    return {
        "strata": p_strata,
        "talus": p_talus,
    }


# ---------------------------------------------------------------------------
# Materials (2 matte textured sandstone PBR materials)
# ---------------------------------------------------------------------------

MAT_STRATA = 0  # sandstone_arch_strata.png (hero arch, caprock & stepped buttresses)
MAT_TALUS = 1   # sandstone_arch_talus.png (weathered cleaved talus slabs)

MATERIAL_DEFS: list[tuple[str, str]] = [
    ("SandstoneStrata", "strata"),
    ("SandstoneTalus", "talus"),
]


def make_materials(tex_paths: dict[str, str]) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    for name, tex_key in MATERIAL_DEFS:
        mat = bpy.data.materials.new(name=name)
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()
        out = nodes.new(type="ShaderNodeOutputMaterial")
        bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")

        vc = nodes.new(type="ShaderNodeVertexColor")
        vc.layer_name = "Col"

        tex = nodes.new(type="ShaderNodeTexImage")
        tex.image = bpy.data.images.load(tex_paths[tex_key], check_existing=True)
        tex.image.reload()

        mix_ao = nodes.new(type="ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.inputs["Factor"].default_value = 1.0
        links.new(tex.outputs["Color"], mix_ao.inputs["A"])
        links.new(vc.outputs["Color"], mix_ao.inputs["B"])
        links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])

        bsdf.inputs["Roughness"].default_value = 0.96
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.0
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        mats.append(mat)
    return mats


# ---------------------------------------------------------------------------
# Watertight closed-shell BMesh builders (strictly verified outward winding)
# ---------------------------------------------------------------------------


def _shell_signed_volume(faces: list[bmesh.types.BMFace]) -> float:
    """Compute 6x signed volume of a closed shell of BMFace polygons."""
    vol6 = 0.0
    for f in faces:
        vs = [v.co for v in f.verts]
        v0 = vs[0]
        for k in range(1, len(vs) - 1):
            v1 = vs[k]
            v2 = vs[k + 1]
            vol6 += v0.dot(v1.cross(v2))
    return vol6


def _finalize_shell(
    faces: list[bmesh.types.BMFace],
    uv_layer,
    col_layer,
    mat_idx: int,
    is_talus: bool = False,
) -> None:
    """Ensure a closed shell has positive signed volume, smooth shading, strata UVs & AO."""
    vol6 = _shell_signed_volume(faces)
    assert abs(vol6) > 1e-6, f"degenerate closed shell with signed volume {vol6}"
    if vol6 < 0.0:
        for f in faces:
            f.normal_flip()

    verts_set = set()
    for f in faces:
        f.normal_update()
        f.material_index = mat_idx
        f.smooth = True
        for v in f.verts:
            verts_set.add(v)

    v_normals: dict[bmesh.types.BMVert, Vector] = {v: Vector((0.0, 0.0, 0.0)) for v in verts_set}
    for f in faces:
        area = f.calc_area()
        fn = f.normal
        for v in f.verts:
            v_normals[v] += fn * area
    for v, acc in v_normals.items():
        if acc.length > 1e-8:
            acc.normalize()
        else:
            v_normals[v] = Vector((0.0, 0.0, 1.0))

    for f in faces:
        for loop in f.loops:
            p = loop.vert.co
            n = v_normals[loop.vert]
            loop[uv_layer].uv = strata_uv(p)
            loop[col_layer] = rock_ao_color(p, n, is_talus=is_talus)


def add_closed_loft(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    rings: list[list[Vector]],
    mat_idx: int,
    is_talus: bool = False,
) -> list[bmesh.types.BMFace]:
    """Build a watertight closed manifold shell from a sequence of vertex rings with end caps."""
    n_rings = len(rings)
    n_seg = len(rings[0])
    assert n_rings >= 2 and n_seg >= 3

    bm_rings: list[list[bmesh.types.BMVert]] = []
    for ring in rings:
        assert len(ring) == n_seg
        bm_rings.append([bm.verts.new(p) for p in ring])

    faces: list[bmesh.types.BMFace] = []
    for i in range(n_rings - 1):
        r0 = bm_rings[i]
        r1 = bm_rings[i + 1]
        for j in range(n_seg):
            jn = (j + 1) % n_seg
            faces.append(bm.faces.new([r0[j], r0[jn], r1[jn], r1[j]]))

    # Close start cap (fan around centroid)
    c0 = sum((p for p in rings[0]), Vector((0.0, 0.0, 0.0))) / n_seg
    v_c0 = bm.verts.new(c0)
    r_start = bm_rings[0]
    for j in range(n_seg):
        jn = (j + 1) % n_seg
        faces.append(bm.faces.new([v_c0, r_start[jn], r_start[j]]))

    # Close end cap (fan around centroid)
    c1 = sum((p for p in rings[-1]), Vector((0.0, 0.0, 0.0))) / n_seg
    v_c1 = bm.verts.new(c1)
    r_end = bm_rings[-1]
    for j in range(n_seg):
        jn = (j + 1) % n_seg
        faces.append(bm.faces.new([v_c1, r_end[j], r_end[jn]]))

    _finalize_shell(faces, uv_layer, col_layer, mat_idx, is_talus=is_talus)
    return faces


def _enforce_road_clearance(p: Vector, side_hint: float, is_soffit_side: bool = False) -> Vector:
    """Hard geometric clearance clamp guaranteeing the road & chase camera envelope."""
    q = p.copy()
    if q.z <= CLEAR_WALL_TOP_Z + 0.45:
        if abs(q.x) < SAFE_CLEAR_HALF_X:
            sgn = -1.0 if (side_hint < 0.0 or (side_hint == 0.0 and q.x < 0.0)) else 1.0
            q.x = sgn * SAFE_CLEAR_HALF_X
    if is_soffit_side and abs(q.x) <= MIN_HEADROOM_HALF_X + 0.45 and q.z > 0.0:
        t_c = clamp01(1.0 - (abs(q.x) / (MIN_HEADROOM_HALF_X + 0.45)) ** 2)
        min_z = SAFE_HEADROOM_Z + 1.80 * t_c
        if q.z < min_z:
            q.z = min_z
    return q


# ---------------------------------------------------------------------------
# Hero Natural Sculpted Navajo Sandstone Arch Geometry (Monument Valley / Arches)
# ---------------------------------------------------------------------------


def build_sculpted_arch_fin(bm: bmesh.types.BMesh, uv_layer, col_layer) -> None:
    """Build the core carved sandstone arch fin from left bedrock root across the
    wind-carved sweeping elliptical vault and asymmetric stepped mesa lintel down
    into the right bedrock root.

    Uses a 12-vertex cleaved angular rock-slab cross-section with flat beveled mesa top,
    crisp vertical cliff walls, horizontal bedding step-outs, and a soaring wind-carved
    underside arch vault (never a smooth cylindrical pipe!).
    """
    SLAB_PROFILE: list[tuple[float, float]] = [
        (1.00, -0.52),   # 0: top-front caprock lip
        (1.00, 0.52),    # 1: top-back caprock lip
        (0.76, 0.90),    # 2: upper-back bevel shoulder
        (0.24, 1.00),    # 3: mid-back upper cliff facet
        (-0.34, 0.96),   # 4: mid-back lower cliff facet
        (-0.78, 0.74),   # 5: lower-back soffit bevel
        (-1.00, 0.34),   # 6: soffit back rib
        (-1.00, -0.34),  # 7: soffit front rib
        (-0.78, -0.74),  # 8: lower-front soffit bevel
        (-0.34, -0.96),  # 9: mid-front lower cliff facet
        (0.24, -1.00),   # 10: mid-front upper cliff facet
        (0.76, -0.90),   # 11: upper-front bevel shoulder
    ]

    n_stations = 52
    ts = [i / (n_stations - 1) for i in range(n_stations)]

    def arch_bounds(t: float) -> tuple[Vector, Vector, float, float]:
        """Return (inner_pt, outer_pt, y_center, y_half) directly in world space."""
        if t < 0.27:
            # Left (-X) massive canyon cliff pier rising from Z = -3.80 to springline Z = 7.95
            u = t / 0.27
            z_in = ROOT_Z0 + (7.95 - ROOT_Z0) * u
            z_out = ROOT_Z0 + (12.60 - ROOT_Z0) * u
            x_in = -5.92 - 0.52 * (1.0 - smoothstep(0.0, 0.48, u))
            x_out = -10.80 + 1.15 * smoothstep(0.0, 1.0, u)
            y_c = -0.14 + 0.22 * math.sin(u * math.pi * 0.85)
            y_h = 3.20 - 0.58 * smoothstep(0.10, 1.0, u)
            return Vector((x_in, y_c, z_in)), Vector((x_out, y_c, z_out)), y_c, y_h
        elif t > 0.73:
            # Right (+X) slightly leaner eroded cliff pier rising from Z = -3.80 to Z = 7.80
            u = (1.0 - t) / 0.27
            z_in = ROOT_Z0 + (7.80 - ROOT_Z0) * u
            z_out = ROOT_Z0 + (11.75 - ROOT_Z0) * u
            x_in = 5.92 + 0.48 * (1.0 - smoothstep(0.0, 0.48, u))
            x_out = 10.40 - 1.35 * smoothstep(0.0, 1.0, u)
            y_c = 0.16 - 0.22 * math.sin(u * math.pi * 0.85)
            y_h = 3.05 - 0.62 * smoothstep(0.10, 1.0, u)
            return Vector((x_in, y_c, z_in)), Vector((x_out, y_c, z_out)), y_c, y_h
        else:
            # Sweeping wind-carved elliptical desert vault + asymmetric stepped mesa lintel
            s = (t - 0.27) / 0.46
            ang = math.pi * (1.0 - s)  # pi (left) -> 0 (right)

            # Graceful sweeping elliptical/catenary vault (no flat boxy ceiling or hard kinks!)
            x_in = 5.92 * math.cos(ang)
            vault_rise = (math.sin(ang) ** 1.08) * 3.45
            asym_vault = 0.36 * math.exp(-((s - 0.44) / 0.28) ** 2)
            z_in = (7.95 * (1.0 - s) + 7.80 * s) + vault_rise + asym_vault

            # Monumental stepped mesa lintel top: proud high left-center mesa crown (~15.7 m)
            # stepping down cleanly toward the right haunch (~14.1 m -> 11.75 m)
            x_out = -9.65 * (1.0 - s) + 9.05 * s
            mesa_arch = math.sin(s * math.pi) ** 0.55
            left_table = 1.05 * (1.0 - smoothstep(0.48, 0.65, s)) * smoothstep(0.06, 0.24, s)
            right_step = -0.30 * smoothstep(0.58, 0.80, s) * (1.0 - smoothstep(0.88, 1.0, s))
            z_out = (12.60 * (1.0 - s) + 11.75 * s) + 2.35 * mesa_arch + left_table + right_step

            y_c = 0.14 * math.sin(ang * 1.8 - 0.30) + 0.10 * math.cos(ang)
            span_waist = math.exp(-((s - 0.56) / 0.26) ** 2)
            y_h = 2.62 - 0.68 * span_waist
            return Vector((x_in, y_c, z_in)), Vector((x_out, y_c, z_out)), y_c, y_h

    rings: list[list[Vector]] = []
    for i, t in enumerate(ts):
        p_in, p_out, y_c, y_h = arch_bounds(t)
        mid = (p_in + p_out) * 0.5
        half_vec = (p_out - p_in) * 0.5
        side_hint = -1.0 if t < 0.5 else 1.0
        in_span = 0.25 < t < 0.75

        fracture_y = 0.16 * math.sin(t * 18.0 + 0.7) + 0.10 * math.cos(t * 31.0 - 0.4)

        ring: list[Vector] = []
        for j, (u_o, u_y) in enumerate(SLAB_PROFILE):
            pos = mid + half_vec * u_o
            cleave_y = 1.0 + 0.075 * math.sin(j * 1.7 + t * 9.5) + 0.045 * math.cos(j * 2.6 - t * 14.0)
            pos.y = y_c + u_y * y_h * cleave_y + fracture_y * (0.4 + 0.6 * abs(u_y))

            # Horizontal sedimentary bedding ledges carved along vertical cliff faces
            ledge = strata_step_profile(pos.z)
            if u_o > -0.45:
                ledge_amp = 0.34 if not in_span else 0.24
                horiz = Vector((half_vec.x * u_o, u_y * y_h, 0.0))
                if horiz.length > 1e-4:
                    horiz.normalize()
                    pos += horiz * (ledge * ledge_amp)

            # Crisp flat-ish sandstone bedding across top caprock face
            if in_span and u_o > 0.85:
                pos.z += 0.09 * math.tanh(math.sin(pos.x * 0.75 + 0.5) * 2.0)

            # Subtle organic wind-carved ribs along the soffit vault
            if in_span and u_o < -0.70:
                pos.z += 0.10 * math.sin(pos.x * 0.80 - 0.2)

            if i == 0 or i == n_stations - 1:
                pos.z = ROOT_Z0
            else:
                is_soffit = (u_o < -0.30) and (0.22 < t < 0.78)
                pos = _enforce_road_clearance(pos, side_hint=side_hint, is_soffit_side=is_soffit)

            ring.append(pos)
        rings.append(ring)

    add_closed_loft(bm, uv_layer, col_layer, rings, MAT_STRATA, is_talus=False)


def build_stepped_cliff_buttress(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    terrace_specs: list[tuple[float, float, float, float]],
    lean_x: float,
    lean_y: float,
    yaw_deg: float,
    seed: float,
    n_seg: int = 8,
    mat_idx: int = MAT_STRATA,
    is_talus: bool = False,
) -> None:
    """Build a crisp, stepped horizontal-bedded Navajo sandstone cliff buttress or tower.

    `terrace_specs` is a list of `(u_height, rx, ry, overhang_bias)` tuples from u=0.0 to 1.0.
    Paired `u` steps produce sharp flat sandstone benches and vertical fractured cliff walls.
    """
    side_hint = -1.0 if cx < 0.0 else 1.0
    rot = Matrix.Rotation(math.radians(yaw_deg), 2)

    base_pts: list[tuple[float, float]] = []
    for j in range(n_seg):
        ang = j * math.tau / n_seg + seed * 0.37
        ang_jit = ang + 0.13 * math.sin(j * 2.3 + seed * 1.9)
        ca = math.cos(ang_jit)
        sa = math.sin(ang_jit)
        # Crisp cleaved slab superellipse (p=0.50 -> flat cliff walls & bold fracture corners!)
        sx = math.copysign(abs(ca) ** 0.50, ca)
        sy = math.copysign(abs(sa) ** 0.50, sa)
        wob = 1.0 + 0.13 * math.sin(j * 1.9 + seed * 2.7) + 0.07 * math.cos(j * 3.1 - seed * 1.4)
        base_pts.append((sx * wob, sy * wob))

    rings: list[list[Vector]] = []
    n_levels = len(terrace_specs)
    for iz, (u, rx, ry, overhang) in enumerate(terrace_specs):
        z = z0 + (z1 - z0) * u
        lx = cx + lean_x * smoothstep(0.0, 1.0, u)
        ly = cy + lean_y * smoothstep(0.0, 1.0, u)

        st = 1.0 + 0.045 * strata_step_profile(z + seed * 0.15)
        if iz == n_levels - 1:
            st = 1.0

        ring: list[Vector] = []
        for j, (bx, by) in enumerate(base_pts):
            tier_shift = 1.0 + 0.04 * math.sin(j * 2.1 + iz * 1.4 + seed)
            local = rot @ Vector((bx * rx * st * tier_shift, by * ry * st * tier_shift))
            px = lx + local.x + overhang * side_hint * (0.35 + 0.65 * max(0.0, bx * side_hint))
            py = ly + local.y
            pz = z
            if iz == n_levels - 1:
                pz += 0.10 * math.sin(j * 1.3 + seed) * min(1.0, rx * 0.25)
            elif iz == 0:
                pz = z0

            pos = Vector((px, py, pz))
            if z0 <= CLEAR_WALL_TOP_Z + 0.35:
                pos = _enforce_road_clearance(pos, side_hint=side_hint, is_soffit_side=False)
            ring.append(pos)
        rings.append(ring)

    add_closed_loft(bm, uv_layer, col_layer, rings, mat_idx, is_talus=is_talus)


def build_caprock_mesa_plate(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    z_bot: float,
    z_top: float,
    rx_bot: float,
    ry_bot: float,
    rx_top: float,
    ry_top: float,
    tilt_x: float,
    tilt_y: float,
    yaw_deg: float,
    seed: float,
    n_seg: int = 10,
) -> None:
    """Build a razor-crisp, flat-topped, stepped Navajo sandstone caprock mesa plate
    integrated across the arch lintel (sharp vertical fractured walls, thin cornice shelf,
    dead-flat tabletop cap — zero puffy bread-loaf bulge!).
    """
    rot = Matrix.Rotation(math.radians(yaw_deg), 2)
    # Crisp architectural-geological mesa plate: deeply embedded base -> sharp recessed shale
    # parting -> crisp vertical fractured caprock cliff wall -> thin 45-deg bevel -> flat top!
    profile = [
        (0.00, 0.90, 0.88),  # deeply embedded into arch fin core
        (0.32, 0.92, 0.90),  # recessed shale undercut notch
        (0.38, 1.02, 1.01),  # crisp horizontal sandstone overhang shelf!
        (0.86, 1.00, 0.99),  # dead-vertical cleaved caprock cliff face
        (0.95, 0.93, 0.91),  # crisp narrow chamfer lip
        (1.00, 0.86, 0.84),  # flat Navajo mesa tabletop
    ]

    base_pts: list[tuple[float, float]] = []
    for j in range(n_seg):
        ang = j * math.tau / n_seg + seed * 0.27
        ca = math.cos(ang)
        sa = math.sin(ang)
        # Sharp cleaved slab superellipse (p=0.45 -> crisp fractured rectangular/faceted slab!)
        sx = math.copysign(abs(ca) ** 0.45, ca)
        sy = math.copysign(abs(sa) ** 0.48, sa)
        wob = 1.0 + 0.09 * math.sin(j * 2.0 + seed * 2.3) + 0.06 * math.cos(j * 3.0 - seed)
        base_pts.append((sx * wob, sy * wob))

    rings: list[list[Vector]] = []
    for iz, (u, sx_m, sy_m) in enumerate(profile):
        z_lvl = z_bot + (z_top - z_bot) * u
        rx = (rx_bot * (1.0 - u) + rx_top * u) * sx_m
        ry = (ry_bot * (1.0 - u) + ry_top * u) * sy_m
        ring: list[Vector] = []
        for j, (bx, by) in enumerate(base_pts):
            local = rot @ Vector((bx * rx, by * ry))
            px = cx + local.x
            py = cy + local.y
            pz = z_lvl + local.x * tilt_x + local.y * tilt_y
            if iz == len(profile) - 1:
                pz += 0.06 * math.sin(j * 1.5 + seed)
            ring.append(Vector((px, py, pz)))
        rings.append(ring)

    add_closed_loft(bm, uv_layer, col_layer, rings, MAT_STRATA, is_talus=False)


def add_cleaved_talus_boulder(
    bm: bmesh.types.BMesh,
    uv_layer,
    col_layer,
    cx: float,
    cy: float,
    z_bot: float,
    z_top: float,
    rx: float,
    ry: float,
    yaw_deg: float,
    seed: float,
    slab_tilt: tuple[float, float] = (0.16, 0.12),
) -> None:
    """Build a crisp, cleaved angular red-rock sandstone slab/boulder via deterministic
    half-space fracture planes (`bmesh.ops.bisect_plane`), grounded solidly below Z = 0.
    """
    side_hint = -1.0 if cx < 0.0 else 1.0
    tbm = bmesh.new()
    bmesh.ops.create_icosphere(tbm, subdivisions=2, radius=1.0)

    h_span = z_top - z_bot
    cz = z_bot + h_span * 0.48
    for v in tbm.verts:
        v.co.x *= rx * 1.26
        v.co.y *= ry * 1.26
        v.co.z *= h_span * 0.58

    tx, ty = slab_tilt
    cut_planes = [
        # Stratified tilted flat sandstone bedding top plane
        (Vector((0.0, 0.0, h_span * 0.40)), Vector((tx * math.sin(seed), ty * math.cos(seed), 1.0))),
        # 5 unequal steep angular cleavage walls around the slab
        (Vector((rx * 0.78, 0.0, 0.0)), Vector((0.95, 0.22 * math.sin(seed + 1.1), 0.20))),
        (Vector((-rx * 0.74, 0.0, 0.0)), Vector((-0.93, -0.25 * math.cos(seed + 2.2), 0.24))),
        (Vector((0.0, ry * 0.78, 0.0)), Vector((0.20 * math.cos(seed + 3.3), 0.95, 0.18))),
        (Vector((0.0, -ry * 0.76, 0.0)), Vector((-0.24 * math.sin(seed + 4.4), -0.94, 0.22))),
        # Two angled shoulder bevel cuts for authentic fractured mesa talus geometry
        (
            Vector((rx * 0.46 * math.cos(seed), ry * 0.46 * math.sin(seed), h_span * 0.22)),
            Vector((0.66 * math.cos(seed), 0.66 * math.sin(seed), 0.56)),
        ),
        (
            Vector((-rx * 0.48 * math.sin(seed + 1.5), ry * 0.42 * math.cos(seed + 1.5), h_span * 0.26)),
            Vector((-0.62 * math.sin(seed + 1.5), 0.62 * math.cos(seed + 1.5), 0.60)),
        ),
        # Clean buried bottom base cut at z_bot
        (Vector((0.0, 0.0, -(cz - z_bot))), Vector((0.0, 0.0, -1.0))),
    ]

    for pt, nrm in cut_planes:
        n = nrm.normalized()
        geom = list(tbm.verts) + list(tbm.edges) + list(tbm.faces)
        res = bmesh.ops.bisect_plane(
            tbm,
            geom=geom,
            plane_co=pt,
            plane_no=n,
            clear_outer=True,
            clear_inner=False,
        )
        cut_edges = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
        if len(cut_edges) >= 3:
            try:
                cap_res = bmesh.ops.contextual_create(tbm, geom=cut_edges)
                for g in cap_res.get("geom", []):
                    if isinstance(g, bmesh.types.BMFace):
                        g.normal_update()
                        if g.normal.dot(n) < 0.0:
                            g.normal_flip()
            except RuntimeError:
                pass

    bmesh.ops.triangulate(tbm, faces=list(tbm.faces))
    b_centroid = sum((v.co for v in tbm.verts), Vector((0.0, 0.0, 0.0))) / max(1, len(tbm.verts))
    for f in tbm.faces:
        f.normal_update()
        if (f.calc_center_median() - b_centroid).dot(f.normal) < 0.0:
            f.normal_flip()

    # World placement + strict road clearance guardrail (|X| >= 5.90 m)
    rot = Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
    for v in tbm.verts:
        p = (rot @ v.co) + Vector((cx, cy, cz))
        if p.z < z_bot:
            p.z = z_bot
        if abs(p.x) < SAFE_CLEAR_HALF_X + 0.12:
            p.x = side_hint * (SAFE_CLEAR_HALF_X + 0.12)
        v.co = p

    v_map: dict[bmesh.types.BMVert, bmesh.types.BMVert] = {}
    for v in tbm.verts:
        v_map[v] = bm.verts.new(v.co)

    copied_faces: list[bmesh.types.BMFace] = []
    for f in tbm.faces:
        vs = [v_map[v] for v in f.verts]
        try:
            copied_faces.append(bm.faces.new(vs))
        except ValueError:
            pass
    tbm.free()

    _finalize_shell(copied_faces, uv_layer, col_layer, MAT_TALUS, is_talus=True)


def build_sandstone_arch(mats: list[bpy.types.Material]) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")

    # 1) Core carved Navajo sandstone arch fin (roots to Z = -3.80 m)
    build_sculpted_arch_fin(bm, uv_layer, col_layer)

    # 2) Crisp stepped mesa-slab caprock plates integrated into the asymmetric lintel
    #    (flat horizontal caprock tables + sharp overhanging sandstone cornices!)
    # Primary high left-center mesa caprock plate (peaks cleanly at Z ~ 16.2 m)
    build_caprock_mesa_plate(
        bm, uv_layer, col_layer,
        cx=-2.65, cy=-0.08, z_bot=13.50, z_top=16.15,
        rx_bot=4.85, ry_bot=2.50, rx_top=4.55, ry_top=2.35,
        tilt_x=-0.022, tilt_y=0.014, yaw_deg=-3.0, seed=11.2, n_seg=10,
    )
    # Lower stepped right-center sandstone caprock deck (Z ~ 14.9 m, crisp horizontal step-down)
    build_caprock_mesa_plate(
        bm, uv_layer, col_layer,
        cx=2.95, cy=0.14, z_bot=12.60, z_top=14.85,
        rx_bot=4.35, ry_bot=2.35, rx_top=4.05, ry_top=2.18,
        tilt_x=-0.030, tilt_y=-0.012, yaw_deg=4.0, seed=12.7, n_seg=10,
    )
    # Mid-span front-facing overhanging sandstone eyebrow ledge (breaks lintel wall into 2 strata!)
    build_caprock_mesa_plate(
        bm, uv_layer, col_layer,
        cx=-0.90, cy=-1.35, z_bot=12.80, z_top=14.45,
        rx_bot=4.10, ry_bot=1.55, rx_top=3.80, ry_top=1.42,
        tilt_x=-0.018, tilt_y=0.010, yaw_deg=-2.0, seed=13.8, n_seg=8,
    )

    # 3) Bold, craggy, multi-stepped outer cliff buttresses & vertical fracture ribs!
    #    Every buttress extends solidly down to Z = -3.80 m with crisp horizontal benches.

    # --- LEFT (-X) FLANK: Monumental multi-tiered Navajo cliff bastion ---
    # L0: Tall integrated left-shoulder cliff tower (replaces floating haunch loaf;
    #     rises monolithically from bedrock -3.80 m all the way to Z = 13.75 m!)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=-8.25, cy=-0.15, z0=ROOT_Z0, z1=13.75,
        terrace_specs=[
            (0.00, 2.55, 3.30, 0.00),
            (0.32, 2.40, 3.12, 0.04),
            (0.56, 2.34, 2.98, 0.14),  # mid-height bench brow
            (0.60, 2.02, 2.68, -0.05), # crisp step-in at Z ~ 6.7 m
            (0.82, 2.05, 2.64, 0.12),  # upper shoulder cornice
            (0.86, 1.80, 2.38, -0.03), # upper terrace step at Z ~ 11.3 m
            (0.95, 1.84, 2.42, 0.10),  # proud caprock crown overhang
            (1.00, 1.62, 2.15, 0.00),  # flat mesa shoulder table at Z = 13.75 m
        ],
        lean_x=0.65, lean_y=-0.06, yaw_deg=5.0, seed=1.0, n_seg=8,
    )
    # L1: Broad outer lower stepped mesa bench (flares out to X ~ -13.9 m, flat shelf Z = 4.95 m)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=-10.80, cy=-0.35, z0=ROOT_Z0, z1=4.95,
        terrace_specs=[
            (0.00, 3.15, 4.05, 0.00),
            (0.40, 3.00, 3.85, 0.05),
            (0.62, 2.88, 3.62, 0.14),
            (0.66, 2.38, 3.12, -0.04),
            (0.92, 2.34, 3.00, 0.12),
            (1.00, 1.98, 2.62, 0.00),
        ],
        lean_x=0.35, lean_y=0.10, yaw_deg=-6.0, seed=1.3, n_seg=8,
    )
    # L2: Mid-height cleaved cliff bastion (steps boldly to Z = 9.45 m, juts to X ~ -12.4 m)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=-9.85, cy=0.58, z0=ROOT_Z0, z1=9.45,
        terrace_specs=[
            (0.00, 2.70, 3.45, 0.00),
            (0.32, 2.55, 3.25, 0.06),
            (0.54, 2.46, 3.08, 0.16),
            (0.58, 2.02, 2.65, -0.05),
            (0.78, 2.06, 2.62, 0.14),
            (0.82, 1.72, 2.25, -0.03),
            (0.95, 1.72, 2.18, 0.10),
            (1.00, 1.44, 1.86, 0.00),
        ],
        lean_x=0.55, lean_y=-0.18, yaw_deg=9.0, seed=2.7, n_seg=8,
    )
    # L3: Front-facing (-Y) cleaved canyon buttress rib (breaks left pier face into crisp facets!)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=-8.35, cy=-2.35, z0=ROOT_Z0, z1=8.15,
        terrace_specs=[
            (0.00, 2.25, 2.15, 0.00),
            (0.38, 2.10, 2.00, 0.05),
            (0.58, 2.04, 1.90, 0.14),
            (0.63, 1.65, 1.58, -0.04),
            (0.86, 1.62, 1.50, 0.12),
            (0.91, 1.38, 1.28, -0.02),
            (1.00, 1.22, 1.12, 0.00),
        ],
        lean_x=0.38, lean_y=0.55, yaw_deg=-14.0, seed=3.4, n_seg=8,
    )
    # L4: Inner-front vertical fracture rib hugging left road-side corner (strictly X <= -5.90 m!)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=-7.05, cy=-2.65, z0=ROOT_Z0, z1=5.60,
        terrace_specs=[
            (0.00, 1.45, 1.45, 0.00),
            (0.48, 1.35, 1.32, 0.04),
            (0.66, 1.12, 1.10, -0.04),
            (0.92, 1.10, 1.04, 0.08),
            (1.00, 0.90, 0.88, 0.00),
        ],
        lean_x=0.10, lean_y=0.45, yaw_deg=18.0, seed=3.9, n_seg=7,
    )
    # L5: Rear-facing (+Y) stepped cliff spur (anchors silhouette from back & 3/4 rear views)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=-8.55, cy=2.45, z0=ROOT_Z0, z1=6.80,
        terrace_specs=[
            (0.00, 2.15, 2.10, 0.00),
            (0.45, 1.98, 1.90, 0.08),
            (0.66, 1.62, 1.56, -0.04),
            (0.92, 1.58, 1.48, 0.10),
            (1.00, 1.30, 1.22, 0.00),
        ],
        lean_x=0.30, lean_y=-0.45, yaw_deg=16.0, seed=4.8, n_seg=8,
    )

    # --- RIGHT (+X) FLANK: Asymmetric wind-carved stepped canyon buttresses ---
    # R0: Integrated right-shoulder cliff column (rises monolithically to Z = 12.60 m!)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=8.05, cy=0.20, z0=ROOT_Z0, z1=12.60,
        terrace_specs=[
            (0.00, 2.40, 3.10, 0.00),
            (0.35, 2.25, 2.92, 0.05),
            (0.58, 2.18, 2.78, 0.14),
            (0.63, 1.88, 2.48, -0.04),
            (0.84, 1.90, 2.42, 0.12),
            (0.90, 1.68, 2.18, -0.02),
            (0.96, 1.70, 2.20, 0.08),
            (1.00, 1.48, 1.92, 0.00),
        ],
        lean_x=-0.55, lean_y=-0.05, yaw_deg=-7.0, seed=5.0, n_seg=8,
    )
    # R1: Broad outer lower canyon bench (flares out to X ~ +13.5 m, lower asymmetric Z = 4.10 m)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=10.50, cy=0.30, z0=ROOT_Z0, z1=4.10,
        terrace_specs=[
            (0.00, 3.05, 3.90, 0.00),
            (0.42, 2.88, 3.70, 0.06),
            (0.64, 2.80, 3.48, 0.14),
            (0.69, 2.32, 2.98, -0.04),
            (0.92, 2.26, 2.85, 0.12),
            (1.00, 1.88, 2.46, 0.00),
        ],
        lean_x=-0.35, lean_y=-0.12, yaw_deg=7.0, seed=5.1, n_seg=8,
    )
    # R2: Mid-height cleaved cliff wing (steps cleanly to Z = 8.45 m, juts to X ~ +11.8 m)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=9.45, cy=-0.75, z0=ROOT_Z0, z1=8.45,
        terrace_specs=[
            (0.00, 2.60, 3.28, 0.00),
            (0.35, 2.44, 3.08, 0.06),
            (0.56, 2.36, 2.92, 0.15),
            (0.61, 1.92, 2.48, -0.05),
            (0.80, 1.94, 2.44, 0.14),
            (0.85, 1.62, 2.10, -0.03),
            (0.95, 1.60, 2.02, 0.08),
            (1.00, 1.32, 1.70, 0.00),
        ],
        lean_x=-0.50, lean_y=0.22, yaw_deg=-11.0, seed=6.5, n_seg=8,
    )
    # R3: Front-facing (-Y) canyon spur breaking right pier front face into crisp cleaved facets
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=8.15, cy=-2.35, z0=ROOT_Z0, z1=6.15,
        terrace_specs=[
            (0.00, 2.15, 2.05, 0.00),
            (0.45, 2.00, 1.90, 0.08),
            (0.66, 1.62, 1.56, -0.04),
            (0.92, 1.58, 1.48, 0.10),
            (1.00, 1.28, 1.20, 0.00),
        ],
        lean_x=-0.30, lean_y=0.50, yaw_deg=14.0, seed=7.3, n_seg=8,
    )
    # R4: Rear-facing (+Y) tall eroded buttress fin (Z = 7.20 m)
    build_stepped_cliff_buttress(
        bm, uv_layer, col_layer,
        cx=8.45, cy=2.30, z0=ROOT_Z0, z1=7.20,
        terrace_specs=[
            (0.00, 2.18, 2.08, 0.00),
            (0.42, 2.02, 1.92, 0.06),
            (0.62, 1.65, 1.58, -0.04),
            (0.93, 1.62, 1.50, 0.12),
            (1.00, 1.32, 1.22, 0.00),
        ],
        lean_x=-0.35, lean_y=-0.45, yaw_deg=-15.0, seed=8.2, n_seg=8,
    )

    # 4) Varied multi-scale clusters of angular faceted sandstone talus slabs & desert boulders
    #    nested naturally around both pillar bases (strictly outside |X| >= 5.90 m!)
    talus_specs = [
        # Left (-X) pillar base: mix of wide low fallen flat slabs + tall tilted angular blocks
        (-7.60, -3.70, -1.65, 1.45, 1.85, 1.15, 22.0, 1.1, (0.22, 0.10)),
        (-10.55, -3.45, -1.80, 2.55, 1.95, 1.55, -30.0, 2.4, (0.14, 0.18)),
        (-13.45, -1.85, -1.75, 2.15, 1.85, 1.45, 18.0, 3.1, (0.24, 0.12)),
        (-13.65, 1.40, -1.75, 1.75, 1.65, 1.30, -44.0, 3.9, (0.16, 0.20)),
        (-10.75, 3.55, -1.70, 2.20, 1.75, 1.35, 52.0, 4.5, (0.18, 0.14)),
        (-7.45, 3.65, -1.65, 1.30, 1.55, 1.05, -16.0, 5.2, (0.12, 0.18)),
        (-9.10, -4.75, -1.50, 0.95, 1.45, 0.95, 38.0, 5.8, (0.10, 0.14)),
        # Right (+X) pillar base: natural desert scree & cleaved sandstone slabs
        (7.70, -3.60, -1.70, 1.85, 1.75, 1.25, -24.0, 6.2, (0.20, 0.14)),
        (10.65, -3.20, -1.80, 2.65, 1.95, 1.50, 36.0, 7.5, (0.14, 0.18)),
        (13.25, -1.30, -1.75, 1.60, 1.90, 1.30, -18.0, 8.1, (0.24, 0.10)),
        (13.05, 1.90, -1.75, 2.25, 1.75, 1.40, 44.0, 8.8, (0.16, 0.18)),
        (10.35, 3.55, -1.70, 1.85, 1.65, 1.25, -50.0, 9.4, (0.18, 0.12)),
        (7.55, 3.60, -1.65, 1.25, 1.45, 1.00, 15.0, 9.9, (0.14, 0.14)),
        (9.30, -4.60, -1.50, 0.90, 1.50, 0.98, -40.0, 10.6, (0.12, 0.16)),
    ]
    for cx, cy, zb, zt, rx, ry, yaw, sd, tilt in talus_specs:
        add_cleaved_talus_boulder(bm, uv_layer, col_layer, cx, cy, zb, zt, rx, ry, yaw, sd, slab_tilt=tilt)

    # Do NOT call global bmesh.ops.recalc_face_normals — every closed shell is already
    # verified & oriented strictly outward via signed volume!
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm.to_mesh(mesh)
    bm.free()

    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0

    for m in mats:
        mesh.materials.append(m)

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)

    # Selective sharp creases at 44 deg (40-48 deg band) so cleaved sandstone fracture planes
    # & horizontal mesa shelf lips catch crisp graphic light while soffit vault stays smooth!
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(44.0)
    mod.use_edge_sharp = True
    return obj


# ---------------------------------------------------------------------------
# glTF export & strict programmatic verification (winding + clearance + PBR)
# ---------------------------------------------------------------------------


def export_gltf(obj: bpy.types.Object, asset_id: str) -> str:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{asset_id}.gltf")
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
        raise RuntimeError(f"glTF export failed for {asset_id}: {ret}")

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)

    tex_map = {
        "strata": "sandstone_arch_strata.png",
        "talus": "sandstone_arch_talus.png",
    }
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = (img.get("name", "") + " " + old).lower()
        chosen = "sandstone_arch_strata.png"
        for k, fname in tex_map.items():
            if k in raw:
                chosen = fname
                break
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    used_ext = doc.setdefault("extensionsUsed", [])
    if "KHR_materials_specular" not in used_ext:
        used_ext.append("KHR_materials_specular")

    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.96
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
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


def _clip_poly_plane(poly: list[tuple[float, float, float]], axis: int, bound: float, keep_ge: bool):
    """Exact Sutherland-Hodgman clip of a 3D polygon against coord[axis] >= bound (or <= bound)."""
    if not poly:
        return []

    def inside(pt):
        return pt[axis] >= bound if keep_ge else pt[axis] <= bound

    out = []
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        in_a = inside(a)
        in_b = inside(b)
        if in_a and in_b:
            out.append(b)
        elif in_a and not in_b:
            t = (bound - a[axis]) / (b[axis] - a[axis])
            out.append((
                a[0] + t * (b[0] - a[0]),
                a[1] + t * (b[1] - a[1]),
                a[2] + t * (b[2] - a[2]),
            ))
        elif (not in_a) and in_b:
            t = (bound - a[axis]) / (b[axis] - a[axis])
            out.append((
                a[0] + t * (b[0] - a[0]),
                a[1] + t * (b[1] - a[1]),
                a[2] + t * (b[2] - a[2]),
            ))
            out.append(b)
    return out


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
        assert u.startswith("../textures/sandstone_arch_"), f"unexpected image URI: {u}"
        disk = os.path.normpath(os.path.join(MODELS_DIR, u))
        assert os.path.isfile(disk), f"missing texture on disk: {disk}"

    for mat in doc.get("materials", []):
        pbr = mat["pbrMetallicRoughness"]
        assert mat.get("alphaMode") == "OPAQUE"
        assert mat.get("doubleSided") is False
        assert pbr["metallicFactor"] == 0.0
        assert pbr["roughnessFactor"] == 0.96
        assert mat["extensions"]["KHR_materials_specular"]["specularFactor"] == 0.0

    mn = [math.inf, math.inf, math.inf]
    mx = [-math.inf, -math.inf, -math.inf]
    total_tris = 0
    min_c0 = math.inf
    all_tris = []
    normal_mismatches = 0

    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim["attributes"]
            assert "TEXCOORD_0" in attrs, "missing TEXCOORD_0"
            assert "COLOR_0" in attrs, "missing COLOR_0"
            assert "COLOR_1" not in attrs, "unexpected COLOR_1"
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
            cols = _read_accessor(doc, blob, attrs["COLOR_0"])
            for c in cols:
                min_c0 = min(min_c0, c[0], c[1], c[2])

    assert normal_mismatches == 0, f"triangle normal/winding mismatches: {normal_mismatches}"

    # Verify every connected closed manifold sub-shell has positive signed volume
    def _vkey(v):
        return (round(v[0], 4), round(v[1], 4), round(v[2], 4))

    edge_to_tris: dict = defaultdict(list)
    tri_keys = []
    for ti, (p0, p1, p2) in enumerate(all_tris):
        k0, k1, k2 = _vkey(p0), _vkey(p1), _vkey(p2)
        tri_keys.append((k0, k1, k2))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            edge_to_tris[(a, b) if a < b else (b, a)].append(ti)

    visited = [False] * len(all_tris)
    closed_shells = 0
    inverted_shells = 0
    non_oriented_shells = 0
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
        direc: dict = defaultdict(int)
        vol6 = 0.0
        for cti in comp:
            p0, p1, p2 = all_tris[cti]
            k0, k1, k2 = tri_keys[cti]
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                direc[(a, b)] += 1
                undir[(a, b) if a < b else (b, a)] += 1
            cx = p1[1] * p2[2] - p1[2] * p2[1]
            cy = p1[2] * p2[0] - p1[0] * p2[2]
            cz = p1[0] * p2[1] - p1[1] * p2[0]
            vol6 += p0[0] * cx + p0[1] * cy + p0[2] * cz
        if all(c == 2 for c in undir.values()):
            closed_shells += 1
            if not all(direc[(b, a)] == direc[(a, b)] for (a, b) in direc):
                non_oriented_shells += 1
            if vol6 < -1e-9:
                inverted_shells += 1

    assert non_oriented_shells == 0, f"non-oriented closed shells: {non_oriented_shells}"
    assert inverted_shells == 0, f"closed inverted shells: {inverted_shells}"
    assert min_c0 >= 0.27, f"COLOR_0 linear floor violated: {min_c0:.4f} < 0.27"

    # Exact clearance audit on exported glTF Y-up geometry:
    #   glTF X = Blender X (across road)
    #   glTF Y = Blender Z (height above road)
    #   glTF Z = -Blender Y (along road)
    left_inner_max_x = -math.inf
    right_inner_min_x = math.inf
    corridor_violations = 0
    min_soffit_y = math.inf
    center_soffit_y = math.inf

    for tri in all_tris:
        poly = list(tri)
        p_wall = _clip_poly_plane(poly, 1, 0.0, keep_ge=True)
        p_wall = _clip_poly_plane(p_wall, 1, CLEAR_WALL_TOP_Z, keep_ge=False)
        if p_wall:
            xs = [pt[0] for pt in p_wall]
            if min(xs) < MIN_CLEAR_HALF_X and max(xs) > -MIN_CLEAR_HALF_X:
                corridor_violations += 1
            for x in xs:
                if x < 0.0:
                    left_inner_max_x = max(left_inner_max_x, x)
                else:
                    right_inner_min_x = min(right_inner_min_x, x)

        p_head = _clip_poly_plane(poly, 0, -MIN_HEADROOM_HALF_X, keep_ge=True)
        p_head = _clip_poly_plane(p_head, 0, MIN_HEADROOM_HALF_X, keep_ge=False)
        p_head = _clip_poly_plane(p_head, 1, 0.0, keep_ge=True)
        if p_head:
            for pt in p_head:
                min_soffit_y = min(min_soffit_y, pt[1])

        p_ctr = _clip_poly_plane(poly, 0, -0.5, keep_ge=True)
        p_ctr = _clip_poly_plane(p_ctr, 0, 0.5, keep_ge=False)
        p_ctr = _clip_poly_plane(p_ctr, 1, 0.0, keep_ge=True)
        if p_ctr:
            for pt in p_ctr:
                center_soffit_y = min(center_soffit_y, pt[1])

    clear_width = right_inner_min_x - left_inner_max_x
    assert corridor_violations == 0, f"road corridor violations inside |X|<5.5, Z<=7.8: {corridor_violations}"
    assert left_inner_max_x <= -MIN_CLEAR_HALF_X, f"left pillar encroaches: {left_inner_max_x:.3f}"
    assert right_inner_min_x >= MIN_CLEAR_HALF_X, f"right pillar encroaches: {right_inner_min_x:.3f}"
    assert clear_width >= 11.0, f"clear width {clear_width:.3f} < 11.0 m"
    assert min_soffit_y >= MIN_HEADROOM_Z, f"min headroom {min_soffit_y:.3f} < 8.2 m"
    assert 3500 <= total_tris <= 5500, f"triangle count {total_tris} outside target [3500, 5500]"

    return {
        "aabb_min": mn,
        "aabb_max": mx,
        "size": [mx[i] - mn[i] for i in range(3)],
        "tris": total_tris,
        "min_color0_lin": min_c0,
        "materials": len(doc.get("materials", [])),
        "textures": sorted(set(uris)),
        "closed_shells": closed_shells,
        "inverted_shells": inverted_shells,
        "left_inner_max_x": left_inner_max_x,
        "right_inner_min_x": right_inner_min_x,
        "clear_width": clear_width,
        "min_headroom": min_soffit_y,
        "center_headroom": center_soffit_y,
    }


# ---------------------------------------------------------------------------
# Final 3-quarter Cycles preview (800x600 from -Y looking +Y with road strip)
# ---------------------------------------------------------------------------


def _make_simple_mat(name: str, hex_col: int, alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new(type="ShaderNodeOutputMaterial")
    bsdf = nodes.new(type="ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = hex_lin_rgba(hex_col)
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
    world_up = Vector((0.0, 0.0, 1.0))
    right = forward.cross(world_up).normalized()
    up = right.cross(forward).normalized()
    cam.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def render_final_preview(obj: bpy.types.Object) -> str:
    """800x600 3-quarter Cycles render from -Y looking +Y with desert ground & 7.2 m road."""
    out_path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}.png")
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    for o in list(bpy.data.objects):
        if o.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(o, do_unlink=True)

    obj.hide_render = False
    created: list[bpy.types.Object] = []

    # Desert valley floor sand at Z = 0.0 (#C99B6E)
    bpy.ops.mesh.primitive_plane_add(size=160.0, location=(0.0, 12.0, 0.0))
    ground = bpy.context.active_object
    ground.data.materials.append(_make_simple_mat("DesertSand", 0xC99B6E))
    created.append(ground)

    # 7.2 m matte charcoal carriageway passing straight along Blender Y through the arch
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 12.0, 0.03))
    road = bpy.context.active_object
    road.scale = (7.2, 110.0, 1.0)
    road.data.materials.append(_make_simple_mat("RoadAsphalt", 0x3A414A))
    created.append(road)

    line_mat = _make_simple_mat("RoadLine", 0xE8ECF2)
    for lx in (-3.35, 3.35):
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(lx, 12.0, 0.045))
        ln = bpy.context.active_object
        ln.scale = (0.14, 110.0, 1.0)
        ln.data.materials.append(line_mat)
        created.append(ln)
    for dy in range(-36, 56, 6):
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, float(dy), 0.045))
        dash = bpy.context.active_object
        dash.scale = (0.14, 2.8, 1.0)
        dash.data.materials.append(line_mat)
        created.append(dash)

    bpy.context.view_layer.update()

    scene = bpy.context.scene
    scene.render.resolution_x = 800
    scene.render.resolution_y = 600
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    world = scene.world or bpy.data.worlds.new("DesertPreviewWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = hex_lin_rgba(0xB8CBE0)
        bg.inputs[1].default_value = 0.85

    # Warm desert key sun from upper front-left (-Y, -X) to sculpt cleaved ledges & soffit
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.data.energy = 3.35
    sun.data.color = (1.0, 0.93, 0.82)
    sun.rotation_euler = (math.radians(50), 0.0, math.radians(-42))

    # Cool canyon sky fill from front-right so shaded facets keep travel-poster cool tint
    bpy.ops.object.light_add(type="AREA", location=(20.0, -28.0, 12.0))
    fill = bpy.context.active_object
    fill.data.energy = 1450.0
    fill.data.size = 26.0
    fill.data.color = (0.72, 0.82, 1.0)
    fill.rotation_euler = (math.radians(66), 0.0, math.radians(34))

    # 3-quarter hero perspective camera from -Y looking +Y framing full arch, buttresses & road
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.type = "PERSP"
    cam.data.lens = 35.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 300.0
    _aim_camera(cam, Vector((-13.5, -35.0, 7.6)), Vector((0.0, 0.0, 6.8)))
    scene.camera = cam

    for eng in ("CYCLES", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 40
                scene.cycles.use_denoising = False
            bpy.ops.render.render(write_still=True)
            print(f"rendered {out_path} with {scene.render.engine}")
            break
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)

    for o in created:
        bpy.data.objects.remove(o, do_unlink=True)
    return out_path


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> int:
    clear_scene()
    tex_paths = generate_textures()
    mats = make_materials(tex_paths)
    obj = build_sandstone_arch(mats)
    gltf_path = export_gltf(obj, ASSET_ID)
    stats = verify_gltf(gltf_path)
    preview_path = render_final_preview(obj)

    mn = stats["aabb_min"]
    mx = stats["aabb_max"]
    sz = stats["size"]
    print("=== pp_sandstone_arch Pass 2 Final Summary ===")
    print(f"glTF:             {gltf_path}")
    print(f"Preview:          {preview_path}")
    print(f"Textures:         {', '.join(stats['textures'])}")
    print(f"AABB min (glTF):  X={mn[0]:.3f} m, Y={mn[1]:.3f} m, Z={mn[2]:.3f} m")
    print(f"AABB max (glTF):  X={mx[0]:.3f} m, Y={mx[1]:.3f} m, Z={mx[2]:.3f} m")
    print(f"Size (glTF):      W(X)={sz[0]:.3f} m, H_total(Y)={sz[1]:.3f} m (above ground={mx[1]:.3f} m), D(Z)={sz[2]:.3f} m")
    print(f"Buried roots:     glTF Y = {mn[1]:.3f} m (target -3.800 m)")
    print(f"Clear width:      {stats['clear_width']:.3f} m (left_max_x={stats['left_inner_max_x']:.3f} m, right_min_x={stats['right_inner_min_x']:.3f} m; req >= 11.0 m)")
    print(f"Clear headroom:   {stats['min_headroom']:.3f} m across |X|<=4.8 m (apex={stats['center_headroom']:.3f} m; req >= 8.2 m)")
    print(f"Triangles:        {stats['tris']} (target 3,500-5,500)")
    print(f"Closed shells:    {stats['closed_shells']} (inverted={stats['inverted_shells']})")
    print(f"Min COLOR_0 lin:  {stats['min_color0_lin']:.4f} (>= 0.27)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
