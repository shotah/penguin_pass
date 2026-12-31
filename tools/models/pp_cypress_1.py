# SPDX-License-Identifier: CC0-1.0
"""Final pass: Iconic Tuscan Italian cypress (`pp_cypress_1`).

Stylized Graphic Travel-Poster bar:
- Soaring narrow flame-shaped column (12.80 m tall, ~2.40 m max crown diameter)
  with a graceful windward/organic S-curve lean.
- Continuous sculpted inner flame core embraced by 24 overlapping upward-sweeping
  3D flame-plume boughs (opaque solid geometry, zero alpha cards, zero horizontal
  ring banding).
- Sunlit warm olive-emerald tips vs. deep cool Mediterranean pine-slate shaded
  undersides via continuous position + smooth-normal COLOR_0.
- Visible fluted warm-grey Mediterranean cypress trunk emerging cleanly below an
  organically scalloped lower skirt, sweeping smoothly into 5 grounded buttress
  roots buried to Z = -2.20 m (closed flat cap, origin_at_base: false, lift_m: 0.0).
- Shared 512x512 stylized textures: `bark_cypress.png` (vertical fluted warm-grey
  bark) and `foliage_cypress.png` (upward-sweeping scale-leaf plumes).

Coordinate contract (Blender Z-up, 1 unit = 1 m):
- Height 12.80 m above Z = 0.0
- Crown diameter ~2.40 m; placement radius <= 1.35 m
- Roots buried to Z = -2.20 m
- origin_at_base: false, lift_m: 0.0

Outputs:
- godot/assets/penguin-pass/models/pp_cypress_1.gltf (+ .bin)
- godot/assets/penguin-pass/textures/bark_cypress.png
- godot/assets/penguin-pass/textures/foliage_cypress.png
- tools/models/previews/pp_cypress_1_final_turntable.png
- tools/models/previews/pp_cypress_1_final_threequarter.png
- tools/models/previews/pp_cypress_1_final_roots.png
- target/pp_cypress_1_stats.json

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_cypress_1.py"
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
from mathutils import Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")
PREVIEW_DIR = os.path.join(ROOT, "tools", "models", "previews")
TARGET_DIR = os.path.join(ROOT, "target")

ASSET_ID = "pp_cypress_1"
BARK_TEX = "bark_cypress.png"
FOLIAGE_TEX = "foliage_cypress.png"
TEX_SIZE = 512

HEIGHT_M = 12.80
ROOT_DEPTH_M = 2.20
CROWN_DIAM_M = 2.40
CROWN_RADIUS_M = 1.20
FOOTPRINT_RADIUS_M = 1.35
TRUNK_VISIBLE_M = 1.42
CROWN_START_M = 1.34
TRI_MIN = 1200
TRI_MAX = 2200
SEED = 2311
GOLDEN_ANGLE = 2.399963229728653

TRUNK_SIDES = 10
ROOT_COUNT = 5

MAT_BARK = 0
MAT_FOLIAGE = 1


# ---------------------------------------------------------------------------
# Math, colour, noise
# ---------------------------------------------------------------------------


def _fract(x: float) -> float:
    return x - math.floor(x)


def hash1(x: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + seed * 311.7) * 43758.5453123)


def hash2(x: float, y: float, seed: float = 0.0) -> float:
    return _fract(math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453123)


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp3(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    t: float,
) -> tuple[float, float, float]:
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t))


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp01((x - e0) / (e1 - e0)) if abs(e1 - e0) > 1e-8 else 0.0
    return t * t * (3.0 - 2.0 * t)


def srgb_luma(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def linear_to_srgb(c: float) -> float:
    c = clamp01(c)
    if c <= 0.0031308:
        return 12.92 * c
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def srgb_to_linear(c: float) -> float:
    c = clamp01(c)
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def safe_vcol(
    r: float,
    g: float,
    b: float,
    min_ch: float = 0.57,
    min_luma: float = 0.58,
    max_luma: float = 0.94,
) -> tuple[float, float, float, float]:
    """Clamp sRGB vertex colour safely above linear 0.27 (sRGB ~0.556)."""
    r, g, b = clamp01(r), clamp01(g), clamp01(b)
    lum = srgb_luma((r, g, b))
    if lum < min_luma and lum > 1e-5:
        s = min_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
    elif lum > max_luma:
        s = max_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
    r, g, b = max(r, min_ch), max(g, min_ch), max(b, min_ch)
    lum = srgb_luma((r, g, b))
    if lum > max_luma:
        s = max_luma / lum
        r, g, b = clamp01(r * s), clamp01(g * s), clamp01(b * s)
        r, g, b = max(r, min_ch), max(g, min_ch), max(b, min_ch)
    return (r, g, b, 1.0)


def value_noise_2d(x: float, y: float, period_x: int, period_y: int, seed: float) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0 = ix % period_x
    x1 = (ix + 1) % period_x
    y0 = iy % period_y
    y1 = (iy + 1) % period_y
    a = hash2(x0, y0, seed)
    b = hash2(x1, y0, seed)
    c = hash2(x0, y1, seed)
    d = hash2(x1, y1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm_periodic(u: float, v: float, freq_x: int, freq_y: int, octaves: int, seed: float) -> float:
    val = 0.0
    amp = 0.5
    norm = 0.0
    fx = freq_x
    fy = freq_y
    for o in range(octaves):
        val += amp * value_noise_2d(u * fx, v * fy, fx, fy, seed + o * 19.3)
        norm += amp
        amp *= 0.5
        fx *= 2
        fy *= 2
    return val / max(norm, 1e-6)


# ---------------------------------------------------------------------------
# Shared textures
# ---------------------------------------------------------------------------


def _save_png_atomic(name: str, buf: list[float], path: str, n: int) -> None:
    tmp_path = os.path.join(os.path.dirname(path), f".{name}.{os.getpid()}.tmp.png")
    img = bpy.data.images.new(name, n, n, alpha=False)
    img.pixels.foreach_set(buf)
    img.update()
    img.file_format = "PNG"
    img.filepath_raw = tmp_path
    img.save()
    bpy.data.images.remove(img)
    os.replace(tmp_path, path)
    print(f"wrote {path}")


def _assert_albedo_luma(buf: list[float], n: int, name: str) -> None:
    luma_min = 1.0
    luma_max = 0.0
    luma_sum = 0.0
    for i in range(n * n):
        r, g, b = buf[i * 4], buf[i * 4 + 1], buf[i * 4 + 2]
        lum = srgb_luma((r, g, b))
        luma_min = min(luma_min, lum)
        luma_max = max(luma_max, lum)
        luma_sum += lum
        if buf[i * 4 + 3] < 0.999:
            raise RuntimeError(f"{name} is not fully opaque")
    if luma_min < 0.18 or luma_max > 0.88:
        raise RuntimeError(f"{name} albedo luminance {luma_min:.3f}..{luma_max:.3f} outside 0.18..0.88")
    print(f"{name} luma {luma_min:.3f}..{luma_max:.3f} mean={luma_sum / (n * n):.3f}")


def generate_bark_texture() -> str:
    """Opaque 512x512 stylized Mediterranean warm-grey fluted cypress bark.

    Long, clean interlacing vertical bark strips and crisp shadow furrows that
    read effortlessly at 1280x800 without noisy photo-scan shimmer.
    """
    os.makedirs(TEX_DIR, exist_ok=True)
    path = os.path.join(TEX_DIR, BARK_TEX)

    # Warm silvery-ash grey cypress bark palette (distinct from brown pine/redwood)
    furrow_deep = (0.25, 0.23, 0.21)
    bark_shadow = (0.37, 0.34, 0.31)
    bark_mid = (0.49, 0.46, 0.42)
    ridge_sun = (0.63, 0.59, 0.53)
    warm_inner = (0.45, 0.38, 0.31)
    silver_sheen = (0.66, 0.64, 0.60)

    n = TEX_SIZE
    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        row = py * n
        for px in range(n):
            u = px / n
            # Gently weaving long vertical bark strips (interlacing cypress ribbons)
            sway_a = (fbm_periodic(u, v, 3, 2, 2, 13.7) - 0.5) * 0.055
            sway_b = (fbm_periodic(u, v, 5, 2, 2, 29.1) - 0.5) * 0.025
            uw = (u + sway_a + sway_b) % 1.0

            # Primary broad vertical flutes (8 per tile) + secondary braided sub-ribs
            phase1 = (uw * 8.0 + math.sin(v * math.tau * 1.0) * 0.12) % 1.0
            rib1 = 1.0 - abs(phase1 - 0.5) * 2.0
            flute1 = smoothstep(0.10, 0.78, rib1)

            phase2 = ((uw * 16.0 + 0.35) + fbm_periodic(u, v, 4, 2, 2, 51.3) * 0.45) % 1.0
            rib2 = 1.0 - abs(phase2 - 0.5) * 2.0
            flute2 = smoothstep(0.18, 0.85, rib2)

            # Vertical fibrous peeling striations & subtle weathered patches
            fibre = fbm_periodic(uw, v, 10, 3, 2, 71.5)
            patch = fbm_periodic(u, v, 3, 4, 2, 97.2)

            # Subtle directional bevel across each flute so light reads the ribs
            side_bevel = smoothstep(0.15, 0.55, phase1) * (1.0 - smoothstep(0.55, 0.92, phase1))

            tone = clamp01(
                0.08
                + 0.52 * flute1
                + 0.18 * flute2
                + 0.12 * side_bevel
                + (fibre - 0.5) * 0.16
                + (patch - 0.5) * 0.10
            )
            if tone < 0.30:
                col = lerp3(furrow_deep, bark_shadow, tone / 0.30)
            elif tone < 0.68:
                col = lerp3(bark_shadow, bark_mid, (tone - 0.30) / 0.38)
            else:
                col = lerp3(bark_mid, ridge_sun, (tone - 0.68) / 0.32)

            # Hint of warm cinnamon-ochre bark inside deeper longitudinal fissures
            if flute1 < 0.32:
                col = lerp3(col, warm_inner, (0.32 - flute1) * 0.55)
            # Weathered silvery cypress highlight on raised outer ridges
            if flute1 > 0.76 and patch > 0.52:
                col = lerp3(col, silver_sheen, 0.24)

            lum = srgb_luma(col)
            if lum < 0.20:
                s = 0.20 / max(lum, 1e-5)
                col = (clamp01(col[0] * s), clamp01(col[1] * s), clamp01(col[2] * s))

            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0

    _assert_albedo_luma(buf, n, BARK_TEX)
    _save_png_atomic(BARK_TEX, buf, path, n)
    return path


def generate_foliage_texture() -> str:
    """Opaque 512x512 stylized upward-sweeping cypress scale-leaf plumes.

    Multi-layered painterly cypress sprigs oriented strictly upward (+V),
    pairing deep cool Mediterranean pine-slate crevices with rich dark Tuscan
    cypress bodies and crisp warm sunlit olive-emerald plume tips.
    """
    os.makedirs(TEX_DIR, exist_ok=True)
    path = os.path.join(TEX_DIR, FOLIAGE_TEX)

    # Rich Mediterranean palette calibrated for linear COLOR_0 multiply:
    # deep cool pine-slate -> iconic dark Tuscan cypress -> sunlit warm olive-emerald
    deep_slate = (0.14, 0.27, 0.26)
    pine_shadow = (0.18, 0.33, 0.28)
    cypress_mid = (0.24, 0.40, 0.29)
    olive_sun = (0.37, 0.52, 0.31)
    tip_gold = (0.45, 0.59, 0.34)

    # Overlapping upward-pointing cypress plumes across 3 depth layers.
    # Foreground layer is intentionally selective so deep pine-slate crevices
    # and mid-layer emerald plumes stay richly visible between sunlit tips.
    plumes: list[tuple[float, float, float, float, float, int, float]] = []
    layer_specs = [
        # (cols, rows, base_w, base_h, depth_layer, seed_off)
        (6, 5, 0.115, 0.27, 0, 101.0),
        (7, 6, 0.088, 0.23, 1, 217.0),
        (6, 5, 0.072, 0.20, 2, 349.0),
    ]
    for cols, rows, bw, bh, layer, soff in layer_specs:
        for r in range(rows):
            for c in range(cols):
                idx = r * cols + c
                jx = (hash1(idx * 3.7, soff + 1.3) - 0.5) * (0.64 / cols)
                jy = (hash1(idx * 5.1, soff + 4.7) - 0.5) * (0.58 / rows)
                cx = ((c + (0.5 if (r % 2) else 0.0)) / cols + jx) % 1.0
                cy = ((r + 0.5) / rows + jy) % 1.0
                hw = bw * lerp(0.84, 1.16, hash1(idx * 7.3, soff + 9.1))
                hh = bh * lerp(0.86, 1.16, hash1(idx * 9.7, soff + 13.7))
                lean = (hash1(idx * 11.3, soff + 19.9) - 0.5) * 0.030
                tvar = (hash1(idx * 13.9, soff + 27.1) - 0.5) * 0.14
                plumes.append((cx, cy, hw, hh, lean, layer, tvar))

    grid_n = 8
    buckets: list[list[int]] = [[] for _ in range(grid_n * grid_n)]
    for pi, (cx, cy, hw, hh, lean, _layer, _tvar) in enumerate(plumes):
        pad_x = hw + abs(lean) + 0.03
        pad_y_lo = hh * 0.55 + 0.03
        pad_y_hi = hh * 0.72 + 0.03
        gx0 = math.floor((cx - pad_x) * grid_n)
        gx1 = math.floor((cx + pad_x) * grid_n)
        gy0 = math.floor((cy - pad_y_lo) * grid_n)
        gy1 = math.floor((cy + pad_y_hi) * grid_n)
        visited: set[int] = set()
        for gy in range(gy0, gy1 + 1):
            for gx in range(gx0, gx1 + 1):
                bi = (gy % grid_n) * grid_n + (gx % grid_n)
                if bi not in visited:
                    visited.add(bi)
                    buckets[bi].append(pi)

    n = TEX_SIZE
    buf = [0.0] * (n * n * 4)
    for py in range(n):
        v = py / n
        gy = int(v * grid_n) % grid_n
        row = py * n
        for px in range(n):
            u = px / n
            gx = int(u * grid_n) % grid_n

            macro = fbm_periodic(u, v, 3, 3, 2, 41.0)
            fine_v = fbm_periodic(u, v, 10, 5, 2, 83.0)
            base_tone = clamp01(0.08 + 0.24 * macro + 0.08 * fine_v)
            col = lerp3(deep_slate, pine_shadow, base_tone)

            best_layer = -1
            best_score = -1.0
            shadow_occl = 0.0

            for pi in buckets[gy * grid_n + gx]:
                cx, cy, hw, hh, lean, layer, tvar = plumes[pi]
                dx = u - cx
                if dx > 0.5:
                    dx -= 1.0
                elif dx < -0.5:
                    dx += 1.0
                dy = v - cy
                if dy > 0.5:
                    dy -= 1.0
                elif dy < -0.5:
                    dy += 1.0

                ty = (dy + hh * 0.42) / hh
                if ty < -0.22 or ty > 1.04:
                    continue

                tx = (dx - lean * (ty * ty)) / hw
                if abs(tx) > 1.25:
                    continue

                # Cast crisp cool-slate shadow pocket beneath each overlapping plume
                if -0.20 <= ty < 0.16 and abs(tx) < 0.92:
                    sh = (1.0 - abs(tx) / 0.92) * (1.0 - abs(ty + 0.02) / 0.20)
                    shadow_occl = max(shadow_occl, sh * (0.34 + 0.16 * layer))

                if ty < 0.0 or ty > 1.0:
                    continue

                env = math.sin(min(1.0, ty * 1.15) * math.pi * 0.5) * ((1.0 - ty) ** 0.72) * 1.12
                chevron = 0.16 * math.sin((ty * 5.6 - abs(tx) * 1.45) * math.pi)
                half_width = max(0.0, env + chevron * (1.0 - 0.45 * ty))
                ax = abs(tx)
                if ax > half_width:
                    continue

                edge = clamp01((half_width - ax) / max(half_width * 0.34, 0.06))
                score = layer * 2.0 + ty * 0.35 + edge * 0.25
                if layer > best_layer or (layer == best_layer and score > best_score):
                    best_layer = layer
                    best_score = score

                    # Crisp upward-sweeping scale-leaf chevrons along the plume spine
                    rib_wave = 0.5 + 0.5 * math.sin((ty * 8.0 - ax * 2.8) * math.pi)
                    spine_hi = 1.0 - clamp01(ax / max(half_width, 0.08))

                    # Deep base -> rich mid cypress -> warm sunlit olive-emerald tip
                    layer_lift = (-0.08, 0.10, 0.28)[layer]
                    plume_t = clamp01(
                        0.08
                        + layer_lift
                        + 0.56 * (ty ** 1.10)
                        + 0.14 * spine_hi
                        + 0.11 * rib_wave
                        + tvar
                        + (macro - 0.5) * 0.12
                    )
                    if plume_t < 0.36:
                        pcol = lerp3(pine_shadow, cypress_mid, plume_t / 0.36)
                    elif plume_t < 0.74:
                        pcol = lerp3(cypress_mid, olive_sun, (plume_t - 0.36) / 0.38)
                    else:
                        pcol = lerp3(olive_sun, tip_gold, (plume_t - 0.74) / 0.26)

                    col = lerp3(col, pcol, smoothstep(0.0, 0.72, edge))

            if shadow_occl > 0.01:
                col = lerp3(col, deep_slate, clamp01(shadow_occl * 0.72))

            lum = srgb_luma(col)
            if lum < 0.19:
                s = 0.19 / max(lum, 1e-5)
                col = (clamp01(col[0] * s), clamp01(col[1] * s), clamp01(col[2] * s))

            i = (row + px) * 4
            buf[i] = clamp01(col[0])
            buf[i + 1] = clamp01(col[1])
            buf[i + 2] = clamp01(col[2])
            buf[i + 3] = 1.0

    _assert_albedo_luma(buf, n, FOLIAGE_TEX)
    _save_png_atomic(FOLIAGE_TEX, buf, path, n)
    return path


# ---------------------------------------------------------------------------
# Spine, silhouette envelope, colour fields
# ---------------------------------------------------------------------------


def trunk_spine(z_m: float) -> Vector:
    """Poised Tuscan Italian cypress spine with a graceful windward S-curve.

    Grounded at (0, 0) for Z <= 0, keeps the lower belly near center so the
    placement radius stays <= 1.35 m, and curves organically toward the flame tip.
    """
    if z_m <= 0.0:
        return Vector((0.0, 0.0, z_m))
    t = clamp01(z_m / HEIGHT_M)
    x = -0.072 * math.sin(t * math.pi * 1.15) + 0.265 * (t ** 2.15)
    y = 0.058 * math.sin(t * math.pi * 1.35) + 0.085 * (t ** 2.35)
    return Vector((x, y, z_m))


def crown_envelope_at(z_m: float) -> float:
    """Classic Val d'Orcia candle-flame envelope: full lower-mid shoulder,
    continuous graceful taper upward into a slender flame spire.
    """
    t = clamp01((z_m - CROWN_START_M) / max(HEIGHT_M - CROWN_START_M, 1e-4))
    if t >= 1.0:
        return 0.0
    # Rounded tucked-in lower skirt swelling smoothly to full shoulder near t=0.22
    swell = 0.48 + 0.52 * smoothstep(0.0, 0.20, t)
    # Continuous flame taper (never a stiff straight cylinder!)
    taper = (1.0 - (t ** 1.82)) ** 0.68
    return 1.09 * swell * taper


def _bark_vcol_from_vert(co: Vector, nrm: Vector, lobe_phase: float) -> tuple[float, float, float, float]:
    """Continuous smooth bark vertex colour: warm-grey sunlit flutes vs. rich
    grounded root-collar AO below the foliage skirt and underground.
    """
    ang = math.atan2(co.y, co.x)
    flute_crest = 0.5 + 0.5 * math.cos(ang * ROOT_COUNT + lobe_phase)
    up_dot = clamp01(nrm.z * 0.5 + 0.5)

    if co.z < 0.0:
        depth = clamp01(-co.z / ROOT_DEPTH_M)
        val = lerp(0.74, 0.60, smoothstep(0.0, 1.0, depth)) + 0.06 * flute_crest
        return safe_vcol(val * 0.99, val * 0.98, val * 0.97, min_ch=0.57, min_luma=0.58, max_luma=0.86)

    # Subtle shade right at soil collar & right underneath the lower foliage skirt
    collar_ao = lerp(0.74, 0.88, smoothstep(0.0, 0.55, co.z))
    skirt_ao = lerp(1.0, 0.80, smoothstep(1.05, 1.55, co.z))
    val = collar_ao * skirt_ao * lerp(0.92, 1.05, 0.65 * flute_crest + 0.35 * up_dot)
    return safe_vcol(val * 1.01, val * 0.99, val * 0.96, min_ch=0.57, min_luma=0.59, max_luma=0.90)


def _foliage_vcol_from_vert(co: Vector, nrm: Vector) -> tuple[float, float, float, float]:
    """Rotation-invariant continuous foliage shading:
    - Sunlit warm olive-emerald on upward-facing tuft tips & upper crown crests
    - Deep cool Mediterranean pine-slate on shaded undersides & inner core pockets
    Strictly keeps linear COLOR_0 >= 0.27 (sRGB >= 0.57).
    """
    spine = trunk_spine(co.z)
    env_r = max(crown_envelope_at(co.z), 0.16)
    rad_dist = math.hypot(co.x - spine.x, co.y - spine.y)
    radial_u = clamp01((rad_dist / env_r - 0.55) / 0.58)
    height_u = clamp01((co.z - CROWN_START_M) / max(HEIGHT_M - CROWN_START_M, 1e-4))
    up_dot = clamp01(nrm.z * 0.5 + 0.5)

    # Combine upward normal, radial protrusion, and crown height smoothly
    exposure = clamp01(0.46 * up_dot + 0.34 * radial_u + 0.20 * (height_u ** 0.85))
    # Subtle continuous low-frequency organic modulation (zero per-face confetti)
    wave = 0.03 * math.sin(co.z * 0.85 + math.atan2(co.y - spine.y, co.x - spine.x) * 2.0)
    exposure = clamp01(exposure + wave)

    # Cool Mediterranean pine-slate shadow -> mid cypress -> sunlit warm olive-emerald tip
    cool_slate = (0.57, 0.64, 0.70)
    mid_emerald = (0.74, 0.81, 0.75)
    warm_olive = (0.94, 0.93, 0.78)

    if exposure < 0.52:
        rgb = lerp3(cool_slate, mid_emerald, exposure / 0.52)
    else:
        rgb = lerp3(mid_emerald, warm_olive, (exposure - 0.52) / 0.48)
    return safe_vcol(rgb[0], rgb[1], rgb[2], min_ch=0.57, min_luma=0.58, max_luma=0.94)


# ---------------------------------------------------------------------------
# Geometry builders
# ---------------------------------------------------------------------------


def _frame(tangent: Vector, ref_hint: Vector | None = None) -> tuple[Vector, Vector]:
    n = tangent.normalized()
    ref = ref_hint if ref_hint is not None else Vector((0.0, 1.0, 0.0))
    if abs(n.dot(ref)) > 0.92:
        ref = Vector((1.0, 0.0, 0.0)) if abs(n.x) < 0.92 else Vector((0.0, 0.0, 1.0))
    u = n.cross(ref).normalized()
    v = n.cross(u).normalized()
    return u, v


def _add_face_outward(
    bm: bmesh.types.BMesh,
    verts: tuple[bmesh.types.BMVert, ...],
    expected_out: Vector,
    mat_idx: int,
    uv_layer,
    uvs: tuple[tuple[float, float], ...],
    smooth: bool = True,
) -> bmesh.types.BMFace:
    vl, ul = list(verts), list(uvs)
    e1, e2 = vl[1].co - vl[0].co, vl[2].co - vl[0].co
    if e1.cross(e2).dot(expected_out) < 0.0:
        vl.reverse()
        ul.reverse()
    face = bm.faces.new(vl)
    face.material_index = mat_idx
    face.smooth = smooth
    for loop, uv in zip(face.loops, ul):
        loop[uv_layer].uv = uv
    return face


def _add_tube(
    bm: bmesh.types.BMesh,
    uv_layer,
    points: list[Vector],
    radii: list[float],
    sides: int,
    seed: float,
    mat_idx: int = MAT_BARK,
    root_lobes: int = 0,
    lobe_phase: float = 0.0,
    flatten_bottom_z: float | None = None,
    cap_bottom: bool = True,
    cap_top: bool = True,
    uv_v_scale: float = 0.44,
    flute_amp: float = 0.0,
    radial_squash: float = 1.0,
    squash_dir: Vector | None = None,
) -> None:
    rings: list[list[bmesh.types.BMVert]] = []
    t0 = (points[1] - points[0]).normalized()
    u_ax, v_ax = _frame(t0, squash_dir)
    prev_t = t0

    for idx, (pt, rad) in enumerate(zip(points, radii)):
        if idx == 0:
            tang = (points[1] - pt).normalized()
        elif idx == len(points) - 1:
            tang = (pt - points[idx - 1]).normalized()
        else:
            tang = (points[idx + 1] - points[idx - 1]).normalized()
        if idx > 0:
            rot_q = prev_t.rotation_difference(tang)
            u_ax = (rot_q @ u_ax).normalized()
            v_ax = tang.cross(u_ax).normalized()
            prev_t = tang

        flare, lobe_amp = 1.0, 0.0
        if root_lobes > 0:
            if pt.z >= 0.0:
                collar = 1.0 - smoothstep(0.0, 1.50, pt.z)
                flare = 1.0 + 0.16 * collar
                lobe_amp = 0.24 * collar
            else:
                deep = smoothstep(0.0, -ROOT_DEPTH_M, pt.z)
                flare = lerp(1.16, 1.24, smoothstep(0.0, 0.55, deep))
                lobe_amp = lerp(0.24, 0.14, deep)

        ring = []
        for si in range(sides):
            ang = (si / sides) * math.tau
            r = rad * flare
            if root_lobes > 0 and lobe_amp > 1e-4:
                lobe = 0.5 + 0.5 * math.cos(ang * root_lobes + lobe_phase)
                r *= 1.0 + lobe_amp * (lobe * 1.35 - 0.30)
            if flute_amp > 1e-4:
                flute_fade = 1.0 - 0.55 * clamp01(max(pt.z, 0.0) / HEIGHT_M)
                r *= 1.0 + flute_amp * math.cos(ang * float(sides) + lobe_phase) * flute_fade
            r *= 0.988 + 0.024 * math.sin(ang * 2.0 + idx * 0.7 + seed)
            ca, sa = math.cos(ang), math.sin(ang)
            p = pt + u_ax * (ca * r) + v_ax * (sa * r * radial_squash)
            if flatten_bottom_z is not None and idx == 0:
                p.z = flatten_bottom_z
            ring.append(bm.verts.new(p))
        rings.append(ring)

    dist = 0.0
    n_segs = max(len(rings) - 1, 1)
    for idx in range(n_segs):
        v0 = dist * uv_v_scale
        dist += (points[idx + 1] - points[idx]).length
        v1 = dist * uv_v_scale
        mid = (points[idx] + points[idx + 1]) * 0.5
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[idx][si], rings[idx][sj], rings[idx + 1][sj], rings[idx + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            _add_face_outward(
                bm,
                (va, vb, vc, vd),
                fc - mid,
                mat_idx,
                uv_layer,
                ((si / sides, v0), ((si + 1) / sides, v0), ((si + 1) / sides, v1), (si / sides, v1)),
                smooth=True,
            )

    if cap_bottom:
        sdir = (points[1] - points[0]).normalized()
        bout = Vector((0.0, 0.0, -1.0)) if flatten_bottom_z is not None else -sdir
        cz = flatten_bottom_z if flatten_bottom_z is not None else points[0].z
        bctr = Vector((points[0].x, points[0].y, cz))
        if flatten_bottom_z is None:
            bctr -= sdir * (radii[0] * 0.20)
        cb = bm.verts.new(bctr)
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[0][sj], rings[0][si], cb),
                bout,
                mat_idx,
                uv_layer,
                ((si / sides, 0.0), ((si + 1) / sides, 0.0), (0.5, 0.08)),
                smooth=False,
            )

    if cap_top:
        edir = (points[-1] - points[-2]).normalized()
        ct = bm.verts.new(points[-1] + edir * (radii[-1] * 0.35))
        vt = dist * uv_v_scale
        for si in range(sides):
            sj = (si + 1) % sides
            _add_face_outward(
                bm,
                (rings[-1][si], rings[-1][sj], ct),
                edir,
                mat_idx,
                uv_layer,
                ((si / sides, vt), ((si + 1) / sides, vt), (0.5, vt + 0.10)),
                smooth=True,
            )


def _add_trunk_and_roots(bm: bmesh.types.BMesh, uv_layer, lobe_phase: float) -> None:
    """Muscular fluted Mediterranean cypress bole + 5 integrated sweeping
    buttress roots grounded naturally at Z = 0 and anchored solidly to Z = -2.20 m.
    """
    base_r = 0.295
    trunk_zs = [
        -ROOT_DEPTH_M,
        -1.35,
        -0.55,
        0.0,
        0.48,
        1.05,
        1.65,
        3.80,
        7.20,
        10.60,
    ]
    trunk_pts: list[Vector] = []
    trunk_rads: list[float] = []
    for z in trunk_zs:
        if z <= 0.0:
            p = Vector((0.0, 0.0, z))
            rad = lerp(base_r * 1.20, base_r * 1.02, clamp01((z + ROOT_DEPTH_M) / ROOT_DEPTH_M))
        else:
            p = trunk_spine(z)
            rad = lerp(base_r, 0.065, (z / 10.60) ** 0.78)
        trunk_pts.append(p)
        trunk_rads.append(rad)

    _add_tube(
        bm,
        uv_layer,
        points=trunk_pts,
        radii=trunk_rads,
        sides=TRUNK_SIDES,
        seed=SEED,
        mat_idx=MAT_BARK,
        root_lobes=ROOT_COUNT,
        lobe_phase=lobe_phase,
        flatten_bottom_z=-ROOT_DEPTH_M,
        cap_bottom=True,
        cap_top=True,
        uv_v_scale=0.44,
        flute_amp=0.065,
    )

    # 5 bold fluted root buttresses emerging smoothly from the trunk flutes
    # (no horizontal spider legs! Sweeps cleanly out and down into the slope.)
    for ri in range(ROOT_COUNT):
        ang = (ri / ROOT_COUNT) * math.tau + lobe_phase + (hash1(SEED + ri * 7.3, 4.1) - 0.5) * 0.14
        dir_xy = Vector((math.cos(ang), math.sin(ang), 0.0))
        reach_ground = lerp(0.32, 0.39, hash1(SEED + ri * 11.7, 5.9))
        reach_buried = lerp(0.52, 0.62, hash1(SEED + ri * 15.1, 7.2))
        top_z = lerp(0.72, 0.96, hash1(SEED + ri * 13.1, 6.3))
        origin = Vector((0.0, 0.0, 0.0))
        pts = [
            origin + dir_xy * (reach_buried * 0.78) + Vector((0.0, 0.0, -ROOT_DEPTH_M)),
            origin + dir_xy * (reach_buried * 1.00) + Vector((0.0, 0.0, -1.25)),
            origin + dir_xy * (reach_buried * 0.90) + Vector((0.0, 0.0, -0.45)),
            origin + dir_xy * (reach_ground * 0.92) + Vector((0.0, 0.0, 0.02)),
            origin + dir_xy * (base_r * 0.48) + Vector((0.0, 0.0, top_z)),
        ]
        r_butt = base_r * lerp(0.74, 0.86, hash1(SEED + ri * 19.3, 8.7))
        rads = [
            r_butt * 0.94,
            r_butt * 1.12,
            r_butt * 1.06,
            r_butt * 0.88,
            r_butt * 0.48,
        ]
        _add_tube(
            bm,
            uv_layer,
            points=pts,
            radii=rads,
            sides=6,
            seed=SEED + 53.0 * (ri + 1),
            mat_idx=MAT_BARK,
            flatten_bottom_z=-ROOT_DEPTH_M,
            cap_bottom=True,
            cap_top=True,
            uv_v_scale=0.44,
            flute_amp=0.04,
        )


def _add_crown_core(bm: bmesh.types.BMesh, uv_layer) -> None:
    """Continuous welded smooth inner flame column sealing the interior with
    organic fluted ridges, scalloped lower skirt, and slender flame spire tip.
    """
    n_rad = 12
    z_levels = [
        CROWN_START_M,
        1.78,
        2.45,
        3.35,
        4.35,
        5.45,
        6.60,
        7.75,
        8.85,
        9.90,
        10.82,
        11.58,
        12.18,
        12.56,
    ]
    rings: list[list[bmesh.types.BMVert]] = []
    for zi, z_nom in enumerate(z_levels):
        t = clamp01((z_nom - CROWN_START_M) / (HEIGHT_M - CROWN_START_M))
        env_r = crown_envelope_at(z_nom)
        # Slightly recessed below outer tuft tips so flame plumes project proudly
        core_scale = lerp(0.84, 0.88, smoothstep(0.55, 0.95, t))
        base_r = max(0.055, env_r * core_scale)
        spine = trunk_spine(z_nom)

        ring: list[bmesh.types.BMVert] = []
        for si in range(n_rad):
            a = (si / n_rad) * math.tau
            # Gentle helical fastigiate fluting along the column (zero horizontal rings!)
            flute = (
                1.0
                + 0.068 * math.sin(a * 5.0 - z_nom * 0.34 + 0.5)
                + 0.048 * math.cos(a * 3.0 + z_nom * 0.24 + 1.3)
            )
            r = base_r * flute
            # Organic uneven lower foliage skirt near the base
            skirt_w = 1.0 - smoothstep(0.0, 0.14, t)
            z_off = skirt_w * (0.12 * math.sin(a * 4.0 + 0.7) + 0.06 * math.cos(a * 7.0 - 0.3))
            p = Vector((spine.x + math.cos(a) * r, spine.y + math.sin(a) * r, z_nom + z_off))
            ring.append(bm.verts.new(p))
        rings.append(ring)

    v_scale = 0.48
    u_repeats = 2.5
    for zi in range(len(rings) - 1):
        spine_mid = trunk_spine((z_levels[zi] + z_levels[zi + 1]) * 0.5)
        for si in range(n_rad):
            sj = (si + 1) % n_rad
            va, vb, vc, vd = rings[zi][si], rings[zi][sj], rings[zi + 1][sj], rings[zi + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            out = Vector((fc.x - spine_mid.x, fc.y - spine_mid.y, 0.18))
            u0 = (si / n_rad) * u_repeats
            u1 = ((si + 1) / n_rad) * u_repeats
            uvs = (
                (u0, (va.co.z - CROWN_START_M) * v_scale),
                (u1, (vb.co.z - CROWN_START_M) * v_scale),
                (u1, (vc.co.z - CROWN_START_M) * v_scale),
                (u0, (vd.co.z - CROWN_START_M) * v_scale),
            )
            _add_face_outward(bm, (va, vb, vc, vd), out, MAT_FOLIAGE, uv_layer, uvs, smooth=True)

    # Closed tucked underside of the core skirt around the trunk
    under_sp = trunk_spine(CROWN_START_M + 0.32)
    under_v = bm.verts.new(under_sp)
    for si in range(n_rad):
        sj = (si + 1) % n_rad
        u0 = (si / n_rad) * u_repeats
        u1 = ((si + 1) / n_rad) * u_repeats
        _add_face_outward(
            bm,
            (rings[0][sj], rings[0][si], under_v),
            Vector((0.0, 0.0, -1.0)),
            MAT_FOLIAGE,
            uv_layer,
            ((u1, 0.18), (u0, 0.18), ((u0 + u1) * 0.5, 0.0)),
            smooth=True,
        )

    # Closed slender flame apex tip at exact HEIGHT_M = 12.80 m
    apex_sp = trunk_spine(HEIGHT_M)
    apex_v = bm.verts.new(apex_sp)
    top_sp = trunk_spine(z_levels[-1])
    for si in range(n_rad):
        sj = (si + 1) % n_rad
        va, vb = rings[-1][si], rings[-1][sj]
        fc = (va.co + vb.co + apex_v.co) / 3.0
        out = Vector((fc.x - top_sp.x, fc.y - top_sp.y, 0.55))
        u0 = (si / n_rad) * u_repeats
        u1 = ((si + 1) / n_rad) * u_repeats
        _add_face_outward(
            bm,
            (va, vb, apex_v),
            out,
            MAT_FOLIAGE,
            uv_layer,
            (
                (u0, (va.co.z - CROWN_START_M) * v_scale),
                (u1, (vb.co.z - CROWN_START_M) * v_scale),
                ((u0 + u1) * 0.5, (HEIGHT_M - CROWN_START_M) * v_scale),
            ),
            smooth=True,
        )


def _add_flame_plume(
    bm: bmesh.types.BMesh,
    uv_layer,
    z_base: float,
    length: float,
    angle: float,
    out_factor: float,
    width_m: float,
    tip_flare: float,
    seed: float,
) -> None:
    """One closed, smooth-shaded, upward-sweeping 3D cypress flame bough plume.

    Rooted cleanly inside the inner crown core, billowing outward at its lower-mid
    belly, and sweeping upward along the tree's flame contour to a crisp pointed tip.
    """
    sides = 6
    dir_xy = Vector((math.cos(angle), math.sin(angle), 0.0))
    tang_xy = Vector((-math.sin(angle), math.cos(angle), 0.0))

    # 4 spine rings + closed bottom cap (inside core) + closed pointed flame tip
    z0 = min(HEIGHT_M - 0.55, z_base + 0.14 * length)
    z1 = min(HEIGHT_M - 0.40, z_base + 0.24 * length)
    z2 = min(HEIGHT_M - 0.25, z_base + 0.56 * length)
    z3 = min(HEIGHT_M - 0.14, z_base + 0.82 * length)
    z_tip = min(HEIGHT_M - 0.04, z_base + length)

    # Slight organic sideways curl on each plume so the boughs feel wind-sculpted
    swirl = (hash1(seed, 7.7) - 0.5) * 0.14 * width_m

    def _pt(z: float, r_mul: float, lat: float) -> Vector:
        sp = trunk_spine(z)
        env_r = max(0.06, crown_envelope_at(z))
        # Clamp radial distance tightly near belly so footprint stays <= 1.35 m
        rad = min(CROWN_RADIUS_M - width_m * 0.52, env_r * r_mul)
        return sp + dir_xy * rad + tang_xy * lat

    centers = [
        _pt(z0, 0.34, 0.0),
        _pt(z1, out_factor * 0.86, swirl * 0.35),
        _pt(z2, out_factor * 0.84, swirl * 0.80),
        _pt(z3, out_factor * 0.78 + tip_flare * 0.04, swirl * 1.05),
    ]
    tip_pt = _pt(z_tip, out_factor * 0.68 + tip_flare * 0.10, swirl * 1.15)
    tip_pt.z = z_tip

    # Plume cross-section radii (tucked base -> plump lower belly -> tapered flame tongue)
    rad_scales = [0.46, 1.00, 0.86, 0.44]
    rings: list[list[bmesh.types.BMVert]] = []

    for ri, (ctr, rs) in enumerate(zip(centers, rad_scales)):
        rw = width_m * rs
        # Slightly wider circumferentially than radially, with a proud outer ridge
        r_rad = rw * 0.82
        r_tan = rw * 1.14
        ring: list[bmesh.types.BMVert] = []
        for si in range(sides):
            a = (si / sides) * math.tau
            ca = math.cos(a)
            sa = math.sin(a)
            # Subtle central crest on the outward face (ca > 0) for crisp sunlight turn
            crest = 1.12 if ca > 0.5 else (0.94 if ca < -0.5 else 1.0)
            local_out = dir_xy * (ca * r_rad * crest) + tang_xy * (sa * r_tan)
            # Slight downward droop on the outer lower belly of ring 1
            z_drop = -0.10 * width_m * max(ca, 0.0) if ri == 1 else (0.06 * width_m * max(ca, 0.0) if ri == 3 else 0.0)
            p = ctr + local_out + Vector((0.0, 0.0, z_drop))
            # Never let a low skirt plume drop too close to the ground collar
            p.z = max(CROWN_START_M - 0.14, min(HEIGHT_M - 0.02, p.z))
            ring.append(bm.verts.new(p))
        rings.append(ring)

    u_off = hash1(seed, 3.1)
    v_off = hash1(seed, 5.9)
    v_scale = 0.52

    for ri in range(len(rings) - 1):
        mid = (centers[ri] + centers[ri + 1]) * 0.5
        for si in range(sides):
            sj = (si + 1) % sides
            va, vb, vc, vd = rings[ri][si], rings[ri][sj], rings[ri + 1][sj], rings[ri + 1][si]
            fc = (va.co + vb.co + vc.co + vd.co) * 0.25
            out = fc - mid
            u0 = u_off + (si / sides) * 0.85
            u1 = u_off + ((si + 1) / sides) * 0.85
            uvs = (
                (u0, v_off + (va.co.z - z_base) * v_scale),
                (u1, v_off + (vb.co.z - z_base) * v_scale),
                (u1, v_off + (vc.co.z - z_base) * v_scale),
                (u0, v_off + (vd.co.z - z_base) * v_scale),
            )
            _add_face_outward(bm, (va, vb, vc, vd), out, MAT_FOLIAGE, uv_layer, uvs, smooth=True)

    # Closed bottom cap (tucked inside core, facing down-inward)
    bot_v = bm.verts.new(centers[0] - dir_xy * (width_m * 0.12) + Vector((0.0, 0.0, -width_m * 0.18)))
    for si in range(sides):
        sj = (si + 1) % sides
        u0 = u_off + (si / sides) * 0.85
        u1 = u_off + ((si + 1) / sides) * 0.85
        _add_face_outward(
            bm,
            (rings[0][sj], rings[0][si], bot_v),
            Vector((0.0, 0.0, -1.0)),
            MAT_FOLIAGE,
            uv_layer,
            ((u1, v_off), (u0, v_off), ((u0 + u1) * 0.5, v_off - 0.12)),
            smooth=True,
        )

    # Closed upward flame tip
    tip_v = bm.verts.new(tip_pt)
    for si in range(sides):
        sj = (si + 1) % sides
        va, vb = rings[-1][si], rings[-1][sj]
        fc = (va.co + vb.co + tip_v.co) / 3.0
        out = fc - centers[-1] + Vector((0.0, 0.0, 0.25))
        u0 = u_off + (si / sides) * 0.85
        u1 = u_off + ((si + 1) / sides) * 0.85
        _add_face_outward(
            bm,
            (va, vb, tip_v),
            out,
            MAT_FOLIAGE,
            uv_layer,
            (
                (u0, v_off + (va.co.z - z_base) * v_scale),
                (u1, v_off + (vb.co.z - z_base) * v_scale),
                ((u0 + u1) * 0.5, v_off + length * v_scale),
            ),
            smooth=True,
        )


def _add_all_flame_plumes(bm: bmesh.types.BMesh, uv_layer) -> None:
    """Distribute 24 overlapping upward-sweeping flame plumes organically along
    a golden-angle phyllotaxis spiral — zero horizontal rings, rich silhouette
    rhythm from skirted base to twin-licked flame spire.
    """
    # 22 spiral body plumes + 2 delicate upper crown finial tongues
    n_spiral = 22
    for i in range(n_spiral):
        u = i / max(n_spiral - 1, 1)
        # Organic non-uniform height progression (denser in lush lower/mid belly)
        z_base = lerp(1.24, 9.85, u ** 1.06)
        z_base += (hash1(SEED + i * 17.3, 2.1) - 0.5) * 0.34
        z_base = max(1.20, min(10.15, z_base))

        # Golden-angle spiral + natural jitter breaks all radial symmetry
        angle = i * GOLDEN_ANGLE + 0.42 + (hash1(SEED + i * 13.7, 5.3) - 0.5) * 0.32

        # Longer, fuller boughs low & mid; sleeker narrow flame tongues near upper spire
        length = lerp(2.55, 1.48, u ** 0.90) * lerp(0.88, 1.14, hash1(SEED + i * 19.1, 8.7))
        env_here = max(0.24, crown_envelope_at(z_base + 0.30 * length))
        width_m = clamp01(env_here / 1.15) * lerp(0.46, 0.24, u) * lerp(0.90, 1.12, hash1(SEED + i * 23.3, 11.1))
        width_m = max(0.16, min(0.50, width_m))

        # Proud organic projection out of the slightly recessed core
        out_factor = lerp(0.98, 1.08, hash1(SEED + i * 29.7, 14.3))
        tip_flare = lerp(-0.15, 0.35, hash1(SEED + i * 31.1, 17.9))

        _add_flame_plume(
            bm,
            uv_layer,
            z_base=z_base,
            length=length,
            angle=angle,
            out_factor=out_factor,
            width_m=width_m,
            tip_flare=tip_flare,
            seed=SEED + 100.0 + i * 37.0,
        )

    # 2 slender upper flame finial tongues flanking the 12.80 m spire apex
    for fi, (zb, ln, ang, wid) in enumerate(
        (
            (10.25, 2.05, 0.95, 0.21),
            (10.80, 1.82, 3.85, 0.17),
        )
    ):
        _add_flame_plume(
            bm,
            uv_layer,
            z_base=zb,
            length=ln,
            angle=ang,
            out_factor=0.98,
            width_m=wid,
            tip_flare=0.22,
            seed=SEED + 900.0 + fi * 43.0,
        )


def _reverse_inverted_shells(bm: bmesh.types.BMesh) -> None:
    """Flip any closed island whose signed volume is negative."""
    bm.faces.ensure_lookup_table()
    bm.verts.ensure_lookup_table()
    seen: set[int] = set()
    for start in bm.faces:
        if start.index in seen:
            continue
        stack = [start]
        island: list[bmesh.types.BMFace] = []
        seen.add(start.index)
        while stack:
            face = stack.pop()
            island.append(face)
            for edge in face.edges:
                for linked in edge.link_faces:
                    if linked.index not in seen:
                        seen.add(linked.index)
                        stack.append(linked)
        vol = 0.0
        for face in island:
            vs = face.verts
            if len(vs) < 3:
                continue
            a = vs[0].co
            for i in range(1, len(vs) - 1):
                b, c = vs[i].co, vs[i + 1].co
                vol += a.dot(b.cross(c))
        if vol < 0.0:
            bmesh.ops.reverse_faces(bm, faces=island)


def _paint_continuous_vertex_colors(bm: bmesh.types.BMesh, col_layer, lobe_phase: float) -> None:
    """Evaluate smooth continuous COLOR_0 from welded vertex positions & normals."""
    bm.normal_update()
    for face in bm.faces:
        is_bark = face.material_index == MAT_BARK
        for loop in face.loops:
            v = loop.vert
            if is_bark:
                loop[col_layer] = _bark_vcol_from_vert(v.co, v.normal, lobe_phase)
            else:
                loop[col_layer] = _foliage_vcol_from_vert(v.co, v.normal)


def build_cypress(bark_mat: bpy.types.Material, foliage_mat: bpy.types.Material) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(ASSET_ID)
    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bark_mat)
    obj.data.materials.append(foliage_mat)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Col")
    lobe_phase = hash1(SEED, 3.1) * math.tau

    _add_trunk_and_roots(bm, uv_layer, lobe_phase)
    _add_crown_core(bm, uv_layer)
    _add_all_flame_plumes(bm, uv_layer)

    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY")
    _reverse_inverted_shells(bm)
    _paint_continuous_vertex_colors(bm, col_layer, lobe_phase)

    z_min = min(v.co.z for v in bm.verts)
    z_max = max(v.co.z for v in bm.verts)
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    span_x = max(xs) - min(xs)
    span_y = max(ys) - min(ys)
    max_r = max(math.hypot(v.co.x, v.co.y) for v in bm.verts)
    print(
        f"built {ASSET_ID}: z=[{z_min:.3f}..{z_max:.3f}] "
        f"span=({span_x:.3f} x {span_y:.3f}) r={max_r:.3f} "
        f"verts={len(bm.verts)} faces={len(bm.faces)}"
    )
    # Silhouette profile diagnostic across height slices
    print("  silhouette diameter profile (z -> dx x dy, spine_xy):")
    for zs in (0.0, 1.5, 2.5, 4.0, 6.0, 8.0, 10.0, 11.5, 12.5):
        band = [v.co for v in bm.verts if abs(v.co.z - zs) <= 0.45]
        if band:
            dx = max(p.x for p in band) - min(p.x for p in band)
            dy = max(p.y for p in band) - min(p.y for p in band)
            sp = trunk_spine(zs)
            print(f"    z={zs:4.1f}m: {dx:.2f} x {dy:.2f}m (spine={sp.x:+.2f},{sp.y:+.2f})")

    if abs(z_min + ROOT_DEPTH_M) > 0.02:
        raise RuntimeError(f"{ASSET_ID}: expected z_min={-ROOT_DEPTH_M:.2f}, got {z_min:.4f}")
    if abs(z_max - HEIGHT_M) > 0.02:
        raise RuntimeError(f"{ASSET_ID}: expected z_max={HEIGHT_M:.2f}, got {z_max:.4f}")

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.update()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    return obj


# ---------------------------------------------------------------------------
# Materials, export, inspect
# ---------------------------------------------------------------------------


def make_materials(bark_path: str, foliage_path: str) -> tuple[bpy.types.Material, bpy.types.Material]:
    def _opaque(name: str, tex_path: str, roughness: float) -> bpy.types.Material:
        mat = bpy.data.materials.new(name=name)
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        nodes.clear()
        out = nodes.new("ShaderNodeOutputMaterial")
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(tex_path, check_existing=True)
        tex.image.reload()
        vc = nodes.new("ShaderNodeVertexColor")
        vc.layer_name = "Col"
        mix = nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        links.new(tex.outputs["Color"], mix.inputs["A"])
        links.new(vc.outputs["Color"], mix.inputs["B"])
        links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.14
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    return _opaque("Bark_Cypress", bark_path, 0.82), _opaque("Foliage_Cypress", foliage_path, 0.88)


def _read_vec3(doc: dict, blob: bytes, acc_idx: int) -> list[tuple[float, float, float]]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    st = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", 12)
    return [struct.unpack_from("<3f", blob, st + i * stride) for i in range(acc["count"])]


def _read_indices(doc: dict, blob: bytes, acc_idx: int) -> list[int]:
    acc = doc["accessors"][acc_idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    st = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    fmt, step = {5123: ("<H", 2), 5125: ("<I", 4), 5121: ("<B", 1)}[acc["componentType"]]
    stride = bv.get("byteStride", step)
    return [struct.unpack_from(fmt, blob, st + i * stride)[0] for i in range(acc["count"])]


def _check_shell_winding(positions, indices) -> tuple[int, int]:
    q_id: dict[tuple[float, float, float], int] = {}
    v_to_q = []
    for p in positions:
        k = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
        if k not in q_id:
            q_id[k] = len(q_id)
        v_to_q.append(q_id[k])

    adj: dict[int, set[int]] = defaultdict(set)
    for ti in range(0, len(indices), 3):
        qa, qb, qc = v_to_q[indices[ti]], v_to_q[indices[ti + 1]], v_to_q[indices[ti + 2]]
        adj[qa].update((qb, qc))
        adj[qb].update((qa, qc))
        adj[qc].update((qa, qb))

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
    for ti in range(0, len(indices), 3):
        ia, ib, ic = indices[ti], indices[ti + 1], indices[ti + 2]
        a, b, c = Vector(positions[ia]), Vector(positions[ib]), Vector(positions[ic])
        vols[comp[v_to_q[ia]]] += a.dot(b.cross(c))
    inverted = sum(1 for v in vols if v < 0.0)
    return cid, inverted


def inspect_gltf(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()

    node = doc["nodes"][0]
    for k in ("translation", "rotation", "scale", "matrix"):
        if k in node:
            raise RuntimeError(f"{path}: non-identity node transform key {k}={node[k]}")

    mins, maxs = [math.inf] * 3, [-math.inf] * 3
    total_tris = 0
    has_c0 = has_c1 = False
    luma_min, luma_max = 1.0, 0.0
    c0_min = 1.0
    out_ok = out_tot = 0
    bottom_cap = 0
    max_r = 0.0
    surfaces = []
    total_shells = 0
    total_inverted = 0

    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        has_c0 = has_c0 or ("COLOR_0" in attrs)
        has_c1 = has_c1 or ("COLOR_1" in attrs)
        pos = _read_vec3(doc, blob, attrs["POSITION"])
        nrm = _read_vec3(doc, blob, attrs["NORMAL"])
        idx = _read_indices(doc, blob, prim["indices"])
        for x, y, z in pos:
            mins[0], mins[1], mins[2] = min(mins[0], x), min(mins[1], y), min(mins[2], z)
            maxs[0], maxs[1], maxs[2] = max(maxs[0], x), max(maxs[1], y), max(maxs[2], z)
            max_r = max(max_r, math.hypot(x, z))
        for ti in range(0, len(idx), 3):
            pa, pb, pc = Vector(pos[idx[ti]]), Vector(pos[idx[ti + 1]]), Vector(pos[idx[ti + 2]])
            gn = (pb - pa).cross(pc - pa)
            if gn.length < 1e-8:
                continue
            an = Vector(nrm[idx[ti]]) + Vector(nrm[idx[ti + 1]]) + Vector(nrm[idx[ti + 2]])
            out_tot += 1
            if gn.dot(an) > 0.0:
                out_ok += 1
            cy = (pa.y + pb.y + pc.y) / 3.0
            if cy <= -ROOT_DEPTH_M + 0.02:
                bottom_cap += 1
        shells, inv = _check_shell_winding(pos, idx)
        total_shells += shells
        total_inverted += inv
        if "COLOR_0" in attrs:
            cacc = doc["accessors"][attrs["COLOR_0"]]
            cbv = doc["bufferViews"][cacc["bufferView"]]
            cs = cbv.get("byteOffset", 0) + cacc.get("byteOffset", 0)
            comps = 4 if cacc["type"] == "VEC4" else 3
            ctype = cacc["componentType"]
            fmt, div, bsz = {5123: ("H", 65535.0, 2), 5126: ("f", 1.0, 4), 5121: ("B", 255.0, 1)}[ctype]
            stride = cbv.get("byteStride", comps * bsz)
            for i in range(cacc["count"]):
                vals = struct.unpack_from(f"<{comps}{fmt}", blob, cs + i * stride)
                rgb = (vals[0] / div, vals[1] / div, vals[2] / div)
                c0_min = min(c0_min, min(rgb[0], rgb[1], rgb[2]))
                lum = srgb_luma((linear_to_srgb(rgb[0]), linear_to_srgb(rgb[1]), linear_to_srgb(rgb[2])))
                luma_min, luma_max = min(luma_min, lum), max(luma_max, lum)
        tris = len(idx) // 3
        total_tris += tris
        mat = doc["materials"][prim["material"]]
        surfaces.append(dict(material=mat["name"], triangles=tris, alpha=mat.get("alphaMode", "OPAQUE")))

    size = [round(maxs[i] - mins[i], 3) for i in range(3)]
    stats = dict(
        id=ASSET_ID,
        triangles=total_tris,
        shells=total_shells,
        inverted_shells=total_inverted,
        aabb_min_m=[round(v, 3) for v in mins],
        aabb_max_m=[round(v, 3) for v in maxs],
        aabb_size_m=size,
        height_m=round(maxs[1], 3),
        min_y_m=round(mins[1], 3),
        footprint_m=[size[0], size[2]],
        footprint_radius_m=round(max_r, 3),
        srgb_luma=[round(luma_min, 3), round(luma_max, 3)],
        c0_min=round(c0_min, 3),
        has_c0=has_c0,
        has_c1=has_c1,
        normals_ok=f"{out_ok}/{out_tot}",
        bottom_cap_tris=bottom_cap,
        surfaces=surfaces,
        textures=[img.get("uri", "") for img in doc.get("images", [])],
    )
    print(
        f"  {ASSET_ID}: tris={total_tris} y=[{stats['min_y_m']}..{stats['height_m']}] "
        f"footprint={stats['footprint_m']} r={stats['footprint_radius_m']} "
        f"c0_min={stats['c0_min']} srgb_luma={stats['srgb_luma']} "
        f"normals={stats['normals_ok']} shells={total_shells} inverted={total_inverted} "
        f"bot_cap={bottom_cap} mats={surfaces}"
    )
    if not has_c0 or has_c1:
        raise RuntimeError(f"{path}: COLOR_0={has_c0} COLOR_1={has_c1}")
    if luma_min < 0.55:
        raise RuntimeError(f"{path}: COLOR_0 srgb luma min {luma_min:.3f} < 0.55")
    if c0_min < 0.27:
        raise RuntimeError(f"{path}: linear COLOR_0 min {c0_min:.3f} < 0.27")
    if abs(mins[1] + ROOT_DEPTH_M) > 0.02:
        raise RuntimeError(f"{path}: y_min={mins[1]} != {-ROOT_DEPTH_M}")
    if abs(maxs[1] - HEIGHT_M) > 0.03:
        raise RuntimeError(f"{path}: y_max={maxs[1]} != {HEIGHT_M}")
    if not (TRI_MIN <= total_tris <= TRI_MAX):
        raise RuntimeError(f"{path}: triangles {total_tris} outside {TRI_MIN}..{TRI_MAX}")
    if out_ok != out_tot:
        raise RuntimeError(f"{path}: winding/normal mismatch {out_ok}/{out_tot}")
    if total_inverted != 0:
        raise RuntimeError(f"{path}: {total_inverted} inverted closed shells")
    if bottom_cap < 12:
        raise RuntimeError(f"{path}: missing buried bottom cap ({bottom_cap} tris)")
    if size[0] > CROWN_DIAM_M + 0.28 or size[2] > CROWN_DIAM_M + 0.28:
        raise RuntimeError(f"{path}: footprint {size[0]} x {size[2]} exceeds crown {CROWN_DIAM_M} m")
    if max_r > FOOTPRINT_RADIUS_M + 0.05:
        raise RuntimeError(f"{path}: footprint radius {max_r:.3f} exceeds {FOOTPRINT_RADIUS_M}")
    for mat in doc.get("materials", []):
        if mat.get("alphaMode", "OPAQUE") != "OPAQUE":
            raise RuntimeError(f"{path}: material {mat.get('name')} is not OPAQUE")
        if mat.get("doubleSided"):
            raise RuntimeError(f"{path}: material {mat.get('name')} is double-sided")
    return stats


def export_asset(obj: bpy.types.Object) -> dict:
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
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
        tex_name = BARK_TEX if "bark" in name_l else FOLIAGE_TEX
        img["uri"] = f"../textures/{tex_name}"
        img["name"] = tex_name
        img.pop("mimeType", None)
        img.pop("bufferView", None)
    for mat in doc.get("materials", []):
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        name = mat.get("name", "")
        pbr["metallicFactor"] = 0.0
        pbr["roughnessFactor"] = 0.82 if "Bark" in name else 0.88
        pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        mat["alphaMode"] = "OPAQUE"
        mat.pop("alphaCutoff", None)
        mat["doubleSided"] = False
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    stats = inspect_gltf(path)
    os.makedirs(TARGET_DIR, exist_ok=True)
    stats_path = os.path.join(TARGET_DIR, f"{ASSET_ID}_stats.json")
    with open(stats_path, "w", encoding="utf-8") as sf:
        json.dump(stats, sf, indent=2)
        sf.write("\n")
    print(f"wrote {stats_path}")
    return stats


# ---------------------------------------------------------------------------
# Final previews
# ---------------------------------------------------------------------------


def _flat_mat(name: str, rgba: tuple[float, float, float, float], alpha: float = 1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = 0.94
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.0
    if alpha < 0.999:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def _clear_prev() -> None:
    for ob in list(bpy.data.objects):
        if ob.name.startswith("_prev_"):
            bpy.data.objects.remove(ob, do_unlink=True)


def _render_frame(out_path: str, cam: bpy.types.Object, rx: int, ry: int) -> None:
    scene = bpy.context.scene
    scene.camera = cam
    scene.render.resolution_x = rx
    scene.render.resolution_y = ry
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    world = scene.world or bpy.data.worlds.new("VineyardPreviewWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.66, 0.75, 0.84, 1.0)
        bg.inputs[1].default_value = 0.88
    bpy.context.view_layer.update()
    for eng in ("BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            if eng == "CYCLES":
                scene.cycles.device = "CPU"
                scene.cycles.samples = 24
                scene.cycles.use_denoising = True
            bpy.ops.render.render(write_still=True)
            print(f"wrote {out_path} ({eng})")
            return
        except Exception as exc:
            print(f"render {eng} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"all render engines failed for {out_path}")


def _add_sun() -> None:
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.active_object
    sun.name = "_prev_sun"
    sun.data.energy = 3.4
    sun.data.color = (1.0, 0.96, 0.86)
    sun.rotation_euler = (math.radians(48.0), math.radians(10.0), math.radians(-30.0))
    bpy.ops.object.light_add(type="SUN")
    fill = bpy.context.active_object
    fill.name = "_prev_fill"
    fill.data.energy = 0.95
    fill.data.color = (0.70, 0.82, 0.95)
    fill.rotation_euler = (math.radians(60.0), math.radians(-12.0), math.radians(142.0))


def _place_copy(src: bpy.types.Object, name: str, loc: tuple[float, float, float], rot_z: float = 0.0) -> None:
    dup = src.copy()
    dup.data = src.data
    dup.name = name
    dup.location = loc
    dup.rotation_euler = (0.0, 0.0, rot_z)
    dup.hide_render = False
    bpy.context.collection.objects.link(dup)


def render_previews(tree: bpy.types.Object) -> list[str]:
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    tree.hide_render = True
    ground_mat = _flat_mat("_prev_ground_mat", (0.54, 0.42, 0.27, 1.0))
    slope_mat = _flat_mat("_prev_slope_mat", (0.42, 0.48, 0.30, 1.0))
    ref_mat = _flat_mat("_prev_ref_mat", (0.95, 0.34, 0.08, 1.0))
    written: list[str] = []

    # 1) Four-view turntable. Studio floor stays at Z = 0.
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=80.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(ground_mat)
    for i, yaw in enumerate((0.0, 1.57, 3.14, 4.71)):
        _place_copy(tree, f"_prev_turn_{i}", ((i - 1.5) * 4.6, 0.0, 0.0), rot_z=yaw)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(-8.8, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)
    _add_sun()
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 26.2
    cam.data.clip_end = 200.0
    target = Vector((0.0, 0.0, 6.1))
    cam.location = Vector((0.0, -30.0, 9.2))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_turntable.png")
    _render_frame(path, cam, 1600, 960)
    written.append(path)

    # 2) Three-quarter rider's-eye view with full vertical breathing room.
    _clear_prev()
    bpy.ops.mesh.primitive_plane_add(size=60.0, location=(0.0, 0.0, 0.0))
    g = bpy.context.active_object
    g.name = "_prev_ground"
    g.data.materials.append(ground_mat)
    _place_copy(tree, "_prev_hero", (0.0, 0.0, 0.0), rot_z=0.35)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.19, depth=1.8, location=(-2.6, 0.0, 0.9))
    ref = bpy.context.active_object
    ref.name = "_prev_ref"
    ref.data.materials.append(ref_mat)
    _add_sun()
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "PERSP"
    cam.data.lens = 38.0
    cam.data.clip_end = 200.0
    target = Vector((0.08, 0.0, 6.3))
    cam.location = Vector((4.8, -24.8, 5.6))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_threequarter.png")
    _render_frame(path, cam, 1280, 800)
    written.append(path)

    # 3) Buried roots on a 35 deg slope, plus a translucent Z = 0 datum.
    _clear_prev()
    ang35 = math.radians(35.0)
    bpy.ops.mesh.primitive_plane_add(size=6.4, location=(-3.2, 0.0, 0.0))
    slp = bpy.context.active_object
    slp.name = "_prev_slope"
    slp.rotation_euler = (ang35, 0.0, 0.0)
    slp.data.materials.append(slope_mat)
    _place_copy(tree, "_prev_slope_tree", (-3.2, 0.0, 0.0), rot_z=0.25)

    datum_mat = _flat_mat("_prev_datum_mat", (0.82, 0.88, 0.74, 1.0), alpha=0.30)
    bpy.ops.mesh.primitive_plane_add(size=7.0, location=(3.8, 0.0, 0.0))
    datum = bpy.context.active_object
    datum.name = "_prev_datum"
    datum.data.materials.append(datum_mat)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(3.8, 0.0, -1.20))
    pit = bpy.context.active_object
    pit.name = "_prev_pit"
    pit.scale = (7.0, 3.0, 0.70)
    pit.data.materials.append(ground_mat)
    _place_copy(tree, "_prev_roots", (3.8, 0.0, 0.0), rot_z=0.40)
    _add_sun()
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.name = "_prev_cam"
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 9.6
    cam.data.clip_end = 80.0
    target = Vector((0.10, 0.0, -0.28))
    cam.location = Vector((4.8, -8.6, 0.72))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    path = os.path.join(PREVIEW_DIR, f"{ASSET_ID}_final_roots.png")
    _render_frame(path, cam, 1600, 760)
    written.append(path)

    _clear_prev()
    tree.hide_render = False
    return written


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def main() -> None:
    clear_scene()
    bark_path = generate_bark_texture()
    fol_path = generate_foliage_texture()
    bark_mat, fol_mat = make_materials(bark_path, fol_path)
    tree = build_cypress(bark_mat, fol_mat)
    stats = export_asset(tree)
    print(
        f"measured {ASSET_ID}: height={stats['height_m']} buried={stats['min_y_m']} "
        f"footprint={stats['footprint_m']} r={stats['footprint_radius_m']} tris={stats['triangles']}"
    )
    paths = render_previews(tree)
    for p in paths:
        print(f"preview {p}")
    print("PP_CYPRESS_1_FINAL_OK")


if __name__ == "__main__":
    main()
