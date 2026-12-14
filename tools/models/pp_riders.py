# SPDX-License-Identifier: CC0-1.0
"""Stylized rider preset models for Penguin Pass (Blender 5.3).

Exports all 10 rider presets (`godot/assets/penguin-pass/models/pp_rider_<id>.glb`)
matching `crates/pp-rider/src/build.rs` (`RiderPreset::all()`) and renders lineup
and head close-up verification sheets under `tools/models/previews/`:
  Tier-1 Humans:     nils, sigrid, henrik, maya, tomas
  Tier-2 Characters: penguin, goblin, orc, yeti, cyber

Coordinate contract (matches `crates/pp-rider/src/pose.rs` & `body.rs`):
- 1 unit = 1 metre. Built in Blender Z-up (`export_yup=True` maps `(x, y, z)`
  to glTF/Godot `(x, z, -y)`).
- `+X` = rider's right, `+Y` = forward (Godot `-Z`), `+Z` = up (Godot `+Y`).
- Every exported mesh object has applied identity transform (`loc=0, rot=0,
  scale=1`) with vertices baked in its exact local joint space.
- Clean cylindrical UVs on `torso` and `upper_arm_*` jersey cloth so Godot can
  render all 5 `KitPattern`s dynamically for any player or bot `Kit`.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_riders.py"
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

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


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def sample_keys(keys: list[tuple[float, tuple[float, float, float]]], t: float) -> tuple[float, float, float]:
    if t <= keys[0][0]:
        return keys[0][1]
    if t >= keys[-1][0]:
        return keys[-1][1]
    for i in range(len(keys) - 1):
        t0, v0 = keys[i]
        t1, v1 = keys[i + 1]
        if t0 <= t <= t1:
            u = (t - t0) / max(1e-6, t1 - t0)
            s = u * u * (3.0 - 2.0 * u)
            return (lerp(v0[0], v1[0], s), lerp(v0[1], v1[1], s), lerp(v0[2], v1[2], s))
    return keys[-1][1]


# ---------------------------------------------------------------------------
# Exact RiderBuild & Preset specs (matches crates/pp-rider/src/build.rs)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RiderSpec:
    id: str
    name: str
    species: str  # human, penguin, goblin, orc, yeti, cyber
    helmet: str  # vented_road, aero_shell, casquette, beanie, visor_aero, penguin_cap
    hair_style: str  # short, braid, high_bun, short_beard, none
    hip_half: float
    thigh: float
    shin: float
    waist_up: float
    shoulder: tuple[float, float, float]
    head_pivot: tuple[float, float, float]
    upper_arm: float
    forearm: float
    ankle: tuple[float, float, float]
    eye: tuple[float, float, float]
    grip: tuple[float, float, float]
    hand: float
    foot: float
    head: float
    leg_girth: float
    arm_girth: float
    torso_width: float
    torso_depth: float
    waist_pinch: float
    hip_flare: float
    torso_length: float
    saddle_height: float
    reach: float
    stack: float
    stem_length: float
    jersey_primary: tuple[float, float, float]
    jersey_secondary: tuple[float, float, float]
    jersey_accent: tuple[float, float, float]
    bibs: tuple[float, float, float]
    helmet_rgb: tuple[float, float, float]
    shoes: tuple[float, float, float]
    socks: tuple[float, float, float]
    skin: tuple[float, float, float]
    hair: tuple[float, float, float]
    frame_rgb: tuple[float, float, float]


HUMAN_SPECS: list[RiderSpec] = [
    RiderSpec(
        id="nils",
        name="Nils",
        species="human",
        helmet="vented_road",
        hair_style="short",
        hip_half=0.090,
        thigh=0.445,
        shin=0.440,
        waist_up=0.105,
        shoulder=(0.172, 0.385, -0.125),
        head_pivot=(0.0, 0.497, -0.166),
        upper_arm=0.320,
        forearm=0.270,
        ankle=(0.0, 0.100, 0.125),
        eye=(0.0, 0.089, -0.125),
        grip=(0.0, -0.039, -0.118),
        hand=1.0,
        foot=1.0,
        head=1.08,
        leg_girth=1.0,
        arm_girth=1.0,
        torso_width=1.0,
        torso_depth=1.0,
        waist_pinch=0.0,
        hip_flare=0.0,
        torso_length=1.0,
        saddle_height=0.742,
        reach=0.390,
        stack=0.565,
        stem_length=0.100,
        jersey_primary=(0.13, 0.14, 0.18),
        jersey_secondary=(0.96, 0.96, 0.94),
        jersey_accent=(1.0, 0.50, 0.08),
        bibs=(0.07, 0.072, 0.085),
        helmet_rgb=(1.0, 0.50, 0.08),
        shoes=(1.0, 0.50, 0.08),
        socks=(0.96, 0.96, 0.94),
        skin=(0.86, 0.64, 0.50),
        hair=(0.20, 0.13, 0.09),
        frame_rgb=(0.26, 0.56, 0.80),
    ),
    RiderSpec(
        id="sigrid",
        name="Sigrid",
        species="human",
        helmet="vented_road",
        hair_style="braid",
        hip_half=0.100,
        thigh=0.428,
        shin=0.422,
        waist_up=0.098,
        shoulder=(0.146, 0.385 * 0.90, -0.125),
        head_pivot=(0.0, 0.497 * 0.90, -0.166),
        upper_arm=0.300,
        forearm=0.252,
        ankle=(0.0, 0.090, 0.112),
        eye=(0.0, 0.084, -0.118),
        grip=(0.0, -0.033, -0.100),
        hand=0.86,
        foot=0.90,
        head=1.02,
        leg_girth=1.02,
        arm_girth=0.90,
        torso_width=0.88,
        torso_depth=0.94,
        waist_pinch=0.15,
        hip_flare=0.012,
        torso_length=0.90,
        saddle_height=0.684,
        reach=0.356,
        stack=0.530,
        stem_length=0.090,
        jersey_primary=(0.239, 0.518, 0.769),
        jersey_secondary=(0.957, 0.973, 1.0),
        jersey_accent=(1.0, 0.820, 0.400),
        bibs=(0.071, 0.125, 0.247),
        helmet_rgb=(1.0, 0.820, 0.400),
        shoes=(0.086, 0.243, 0.420),
        socks=(0.957, 0.973, 1.0),
        skin=(0.86, 0.64, 0.50),
        hair=(0.28, 0.16, 0.10),
        frame_rgb=(0.110, 0.420, 0.282),
    ),
    RiderSpec(
        id="henrik",
        name="Henrik",
        species="human",
        helmet="casquette",
        hair_style="short_beard",
        hip_half=0.088,
        thigh=0.462,
        shin=0.456,
        waist_up=0.108,
        shoulder=(0.162, 0.385 * 1.04, -0.125),
        head_pivot=(0.0, 0.497 * 1.04, -0.166),
        upper_arm=0.338,
        forearm=0.284,
        ankle=(0.0, 0.102, 0.126),
        eye=(0.0, 0.089, -0.125),
        grip=(0.0, -0.039, -0.118),
        hand=1.00,
        foot=1.02,
        head=1.06,
        leg_girth=0.94,
        arm_girth=0.92,
        torso_width=0.92,
        torso_depth=0.94,
        waist_pinch=0.06,
        hip_flare=0.0,
        torso_length=1.04,
        saddle_height=0.772,
        reach=0.394,
        stack=0.585,
        stem_length=0.098,
        jersey_primary=(0.32, 0.44, 0.30),
        jersey_secondary=(0.94, 0.92, 0.86),
        jersey_accent=(0.84, 0.38, 0.22),
        bibs=(0.12, 0.15, 0.13),
        helmet_rgb=(0.32, 0.44, 0.30),
        shoes=(0.84, 0.38, 0.22),
        socks=(0.94, 0.92, 0.86),
        skin=(0.85, 0.65, 0.52),
        hair=(0.36, 0.24, 0.14),
        frame_rgb=(0.72, 0.40, 0.22),
    ),
    RiderSpec(
        id="maya",
        name="Maya",
        species="human",
        helmet="aero_shell",
        hair_style="high_bun",
        hip_half=0.096,
        thigh=0.422,
        shin=0.416,
        waist_up=0.096,
        shoulder=(0.152, 0.385 * 0.89, -0.125),
        head_pivot=(0.0, 0.497 * 0.89, -0.166),
        upper_arm=0.296,
        forearm=0.250,
        ankle=(0.0, 0.090, 0.112),
        eye=(0.0, 0.084, -0.118),
        grip=(0.0, -0.034, -0.102),
        hand=0.88,
        foot=0.90,
        head=1.03,
        leg_girth=1.10,
        arm_girth=0.96,
        torso_width=0.90,
        torso_depth=0.96,
        waist_pinch=0.14,
        hip_flare=0.010,
        torso_length=0.89,
        saddle_height=0.674,
        reach=0.354,
        stack=0.522,
        stem_length=0.090,
        jersey_primary=(0.78, 0.14, 0.20),
        jersey_secondary=(0.16, 0.17, 0.20),
        jersey_accent=(0.95, 0.74, 0.20),
        bibs=(0.10, 0.10, 0.12),
        helmet_rgb=(0.92, 0.93, 0.95),
        shoes=(0.78, 0.14, 0.20),
        socks=(0.95, 0.95, 0.94),
        skin=(0.54, 0.34, 0.22),
        hair=(0.09, 0.07, 0.06),
        frame_rgb=(0.90, 0.91, 0.93),
    ),
    RiderSpec(
        id="tomas",
        name="Tomas",
        species="human",
        helmet="vented_road",
        hair_style="short",
        hip_half=0.094,
        thigh=0.448,
        shin=0.442,
        waist_up=0.106,
        shoulder=(0.182, 0.385 * 1.01, -0.125),
        head_pivot=(0.0, 0.497 * 1.01, -0.166),
        upper_arm=0.324,
        forearm=0.274,
        ankle=(0.0, 0.100, 0.125),
        eye=(0.0, 0.089, -0.125),
        grip=(0.0, -0.040, -0.120),
        hand=1.03,
        foot=1.02,
        head=1.08,
        leg_girth=1.06,
        arm_girth=1.06,
        torso_width=1.07,
        torso_depth=1.04,
        waist_pinch=0.0,
        hip_flare=0.0,
        torso_length=1.01,
        saddle_height=0.746,
        reach=0.394,
        stack=0.568,
        stem_length=0.102,
        jersey_primary=(0.08, 0.42, 0.46),
        jersey_secondary=(0.92, 0.87, 0.76),
        jersey_accent=(0.94, 0.40, 0.30),
        bibs=(0.09, 0.12, 0.14),
        helmet_rgb=(0.92, 0.87, 0.76),
        shoes=(0.94, 0.40, 0.30),
        socks=(0.92, 0.87, 0.76),
        skin=(0.34, 0.20, 0.13),
        hair=(0.08, 0.07, 0.06),
        frame_rgb=(0.44, 0.48, 0.54),
    ),
]

CHARACTER_SPECS: list[RiderSpec] = [
    RiderSpec(
        id="penguin",
        name="Emperor Penguin",
        species="penguin",
        helmet="penguin_cap",
        hair_style="none",
        hip_half=0.098,
        thigh=0.416,
        shin=0.410,
        waist_up=0.095,
        shoulder=(0.184, 0.375 * 0.90, -0.115),
        head_pivot=(0.0, 0.476 * 0.90, -0.152),
        upper_arm=0.300,
        forearm=0.256,
        ankle=(0.0, 0.088, 0.112),
        eye=(0.0, 0.090, -0.126),
        grip=(0.0, -0.036, -0.108),
        hand=0.96,
        foot=0.96,
        head=1.14,
        leg_girth=1.10,
        arm_girth=1.04,
        torso_width=1.12,
        torso_depth=1.14,
        waist_pinch=0.0,
        hip_flare=0.008,
        torso_length=0.90,
        saddle_height=0.662,
        reach=0.364,
        stack=0.530,
        stem_length=0.092,
        jersey_primary=(0.14, 0.18, 0.28),
        jersey_secondary=(0.95, 0.96, 0.97),
        jersey_accent=(0.98, 0.56, 0.10),
        bibs=(0.09, 0.10, 0.13),
        helmet_rgb=(0.16, 0.52, 0.80),
        shoes=(0.96, 0.48, 0.08),
        socks=(0.96, 0.96, 0.95),
        skin=(0.13, 0.14, 0.18),
        hair=(0.12, 0.13, 0.16),
        frame_rgb=(0.10, 0.58, 0.84),
    ),
    RiderSpec(
        id="goblin",
        name="Goblin",
        species="goblin",
        helmet="vented_road",
        hair_style="short",
        hip_half=0.086,
        thigh=0.416,
        shin=0.410,
        waist_up=0.094,
        shoulder=(0.154, 0.382 * 0.88, -0.132),
        head_pivot=(0.0, 0.488 * 0.88, -0.174),
        upper_arm=0.300,
        forearm=0.256,
        ankle=(0.0, 0.088, 0.112),
        eye=(0.0, 0.084, -0.120),
        grip=(0.0, -0.035, -0.106),
        hand=0.92,
        foot=0.92,
        head=1.08,
        leg_girth=0.90,
        arm_girth=0.86,
        torso_width=0.90,
        torso_depth=0.92,
        waist_pinch=0.08,
        hip_flare=0.0,
        torso_length=0.88,
        saddle_height=0.664,
        reach=0.366,
        stack=0.515,
        stem_length=0.094,
        jersey_primary=(0.20, 0.26, 0.18),
        jersey_secondary=(0.84, 0.70, 0.34),
        jersey_accent=(0.95, 0.74, 0.16),
        bibs=(0.11, 0.13, 0.10),
        helmet_rgb=(0.76, 0.46, 0.16),
        shoes=(0.64, 0.32, 0.14),
        socks=(0.86, 0.78, 0.56),
        skin=(0.44, 0.56, 0.32),
        hair=(0.14, 0.18, 0.10),
        frame_rgb=(0.50, 0.26, 0.16),
    ),
    RiderSpec(
        id="orc",
        name="Orc",
        species="orc",
        helmet="vented_road",
        hair_style="short",
        hip_half=0.098,
        thigh=0.452,
        shin=0.446,
        waist_up=0.108,
        shoulder=(0.194, 0.385 * 1.02, -0.125),
        head_pivot=(0.0, 0.495 * 1.02, -0.166),
        upper_arm=0.330,
        forearm=0.278,
        ankle=(0.0, 0.102, 0.128),
        eye=(0.0, 0.092, -0.128),
        grip=(0.0, -0.041, -0.122),
        hand=1.08,
        foot=1.04,
        head=1.12,
        leg_girth=1.14,
        arm_girth=1.16,
        torso_width=1.16,
        torso_depth=1.10,
        waist_pinch=0.0,
        hip_flare=0.0,
        torso_length=1.02,
        saddle_height=0.752,
        reach=0.398,
        stack=0.574,
        stem_length=0.102,
        jersey_primary=(0.22, 0.23, 0.26),
        jersey_secondary=(0.88, 0.85, 0.78),
        jersey_accent=(0.80, 0.16, 0.18),
        bibs=(0.10, 0.10, 0.12),
        helmet_rgb=(0.22, 0.23, 0.26),
        shoes=(0.80, 0.16, 0.18),
        socks=(0.88, 0.85, 0.78),
        skin=(0.36, 0.48, 0.30),
        hair=(0.08, 0.08, 0.09),
        frame_rgb=(0.30, 0.33, 0.38),
    ),
    RiderSpec(
        id="yeti",
        name="Alpine Yeti",
        species="yeti",
        helmet="beanie",
        hair_style="none",
        hip_half=0.098,
        thigh=0.456,
        shin=0.450,
        waist_up=0.108,
        shoulder=(0.194, 0.385 * 1.03, -0.125),
        head_pivot=(0.0, 0.495 * 1.03, -0.166),
        upper_arm=0.332,
        forearm=0.280,
        ankle=(0.0, 0.102, 0.128),
        eye=(0.0, 0.092, -0.128),
        grip=(0.0, -0.041, -0.122),
        hand=1.08,
        foot=1.04,
        head=1.12,
        leg_girth=1.12,
        arm_girth=1.14,
        torso_width=1.15,
        torso_depth=1.12,
        waist_pinch=0.0,
        hip_flare=0.0,
        torso_length=1.03,
        saddle_height=0.758,
        reach=0.400,
        stack=0.580,
        stem_length=0.104,
        jersey_primary=(0.24, 0.40, 0.56),
        jersey_secondary=(0.92, 0.95, 0.98),
        jersey_accent=(0.96, 0.44, 0.10),
        bibs=(0.12, 0.18, 0.26),
        helmet_rgb=(0.96, 0.44, 0.10),
        shoes=(0.20, 0.36, 0.52),
        socks=(0.92, 0.95, 0.98),
        skin=(0.46, 0.56, 0.68),
        hair=(0.90, 0.93, 0.96),
        frame_rgb=(0.64, 0.84, 0.94),
    ),
    RiderSpec(
        id="cyber",
        name="Cyber-Rider",
        species="cyber",
        helmet="visor_aero",
        hair_style="none",
        hip_half=0.088,
        thigh=0.446,
        shin=0.440,
        waist_up=0.104,
        shoulder=(0.168, 0.385, -0.128),
        head_pivot=(0.0, 0.495, -0.168),
        upper_arm=0.326,
        forearm=0.274,
        ankle=(0.0, 0.100, 0.125),
        eye=(0.0, 0.089, -0.125),
        grip=(0.0, -0.039, -0.118),
        hand=0.98,
        foot=1.00,
        head=1.06,
        leg_girth=0.98,
        arm_girth=0.96,
        torso_width=0.98,
        torso_depth=0.96,
        waist_pinch=0.04,
        hip_flare=0.0,
        torso_length=1.0,
        saddle_height=0.744,
        reach=0.386,
        stack=0.556,
        stem_length=0.098,
        jersey_primary=(0.16, 0.14, 0.30),
        jersey_secondary=(0.22, 0.84, 0.92),
        jersey_accent=(0.96, 0.36, 0.44),
        bibs=(0.10, 0.09, 0.20),
        helmet_rgb=(0.16, 0.14, 0.30),
        shoes=(0.22, 0.84, 0.92),
        socks=(0.16, 0.14, 0.30),
        skin=(0.78, 0.60, 0.48),
        hair=(0.10, 0.10, 0.14),
        frame_rgb=(0.18, 0.16, 0.36),
    ),
]

ALL_SPECS: list[RiderSpec] = HUMAN_SPECS + CHARACTER_SPECS


# ---------------------------------------------------------------------------
# Material library (exact names for Godot StyleColor / KitPattern overrides)
# ---------------------------------------------------------------------------


def make_rider_materials(spec: RiderSpec) -> dict[str, bpy.types.Material]:
    helmet_rough = 0.86 if spec.helmet in ("beanie", "casquette", "penguin_cap") else 0.34
    defs: dict[str, tuple[tuple[float, float, float], float, float]] = {
        "mat_jersey_primary": (spec.jersey_primary, 0.84, 0.0),
        "mat_jersey_secondary": (spec.jersey_secondary, 0.84, 0.0),
        "mat_jersey_accent": (spec.jersey_accent, 0.80, 0.0),
        "mat_bibs": (spec.bibs, 0.85, 0.0),
        "mat_helmet": (spec.helmet_rgb, helmet_rough, 0.0),
        "mat_shoes": (spec.shoes, 0.46, 0.0),
        "mat_socks": (spec.socks, 0.86, 0.0),
        "mat_skin": (spec.skin, 0.72, 0.0),
        "mat_hair": (spec.hair, 0.80, 0.0),
        "mat_lens": ((0.035, 0.04, 0.06), 0.08, 0.62),
        "mat_eyeglass_rim": ((0.09, 0.095, 0.11), 0.42, 0.15),
        "mat_helmet_dark": ((0.05, 0.05, 0.06), 0.70, 0.0),
        "mat_sole": ((0.05, 0.05, 0.055), 0.60, 0.0),
        "mat_zipper": ((0.22, 0.23, 0.26), 0.48, 0.45),
        "mat_seam": ((0.30, 0.31, 0.34), 0.80, 0.0),
        "mat_lips": ((0.46, 0.24, 0.21), 0.60, 0.0),
        "mat_penguin_black": ((0.11, 0.12, 0.16), 0.70, 0.0),
        "mat_penguin_white": ((0.94, 0.95, 0.96), 0.80, 0.0),
        "mat_penguin_gold": ((0.98, 0.68, 0.14), 0.72, 0.0),
        "mat_penguin_beak": ((0.92, 0.44, 0.10), 0.42, 0.0),
        "mat_goggle_lens": ((0.16, 0.42, 0.64), 0.10, 0.55),
        "mat_goggle_strap": ((0.14, 0.15, 0.18), 0.78, 0.0),
        "mat_ivory": ((0.92, 0.89, 0.80), 0.46, 0.0),
        "mat_yeti_fur": ((0.88, 0.92, 0.96), 0.88, 0.0),
        "mat_yeti_scarf": ((0.96, 0.44, 0.10), 0.86, 0.0),
        "mat_cyber_visor": ((0.22, 0.88, 0.96), 0.10, 0.48),
    }
    mats: dict[str, bpy.types.Material] = {}
    for name, (srgb, rough, metal) in defs.items():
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
# BMesh Builder with explicit cylindrical UVs
# ---------------------------------------------------------------------------


class RiderPartBuilder:
    def __init__(self, name: str, mats: dict[str, bpy.types.Material]) -> None:
        self.name = name
        self.mats = mats
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.new("UVMap")
        self.slot_names: list[str] = []
        self.slot_map: dict[str, int] = {}

    def slot(self, mat_name: str) -> int:
        idx = self.slot_map.get(mat_name)
        if idx is None:
            idx = len(self.slot_names)
            self.slot_names.append(mat_name)
            self.slot_map[mat_name] = idx
        return idx

    def _assign(
        self,
        faces: list[bmesh.types.BMFace],
        mat_name: str,
        uv_list: list[list[tuple[float, float]]] | None = None,
        smooth: bool = True,
    ) -> None:
        s = self.slot(mat_name)
        for idx, f in enumerate(faces):
            f.material_index = s
            f.smooth = smooth
            if uv_list is not None:
                for loop, uv in zip(f.loops, uv_list[idx]):
                    loop[self.uv_layer].uv = uv

    def add_loft(
        self,
        rings: list[list[Vector]],
        row_mats: list[str] | str,
        cap_start: bool = True,
        cap_end: bool = True,
        uv_vs: list[float] | None = None,
        uv_u_start: float = 0.0,
        smooth: bool = True,
        pole_start: Vector | None = None,
        pole_end: Vector | None = None,
    ) -> None:
        n_rings = len(rings)
        if n_rings < 2:
            return
        n_seg = len(rings[0])
        bm_rings = [[self.bm.verts.new(p) for p in ring] for ring in rings]
        mat_list = [row_mats] * (n_rings - 1) if isinstance(row_mats, str) else row_mats

        for i in range(n_rings - 1):
            r0 = bm_rings[i]
            r1 = bm_rings[i + 1]
            mname = mat_list[i]
            v0 = uv_vs[i] if uv_vs is not None else (i / max(1, n_rings - 1))
            v1 = uv_vs[i + 1] if uv_vs is not None else ((i + 1) / max(1, n_rings - 1))
            faces: list[bmesh.types.BMFace] = []
            uvs: list[list[tuple[float, float]]] = []
            for j in range(n_seg):
                jn = (j + 1) % n_seg
                u0 = uv_u_start + (j / n_seg)
                u1 = uv_u_start + ((j + 1) / n_seg)
                try:
                    f = self.bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
                    faces.append(f)
                    uvs.append([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
                except ValueError:
                    pass
            self._assign(faces, mname, uvs, smooth=smooth)

        if pole_start is not None:
            vp = self.bm.verts.new(pole_start)
            pfaces: list[bmesh.types.BMFace] = []
            for j in range(n_seg):
                jn = (j + 1) % n_seg
                try:
                    pfaces.append(self.bm.faces.new((vp, bm_rings[0][jn], bm_rings[0][j])))
                except ValueError:
                    pass
            self._assign(pfaces, mat_list[0], smooth=smooth)
        elif cap_start:
            try:
                f = self.bm.faces.new(list(reversed(bm_rings[0])))
                self._assign([f], mat_list[0], smooth=False)
            except ValueError:
                pass
        if pole_end is not None:
            vp = self.bm.verts.new(pole_end)
            pfaces = []
            for j in range(n_seg):
                jn = (j + 1) % n_seg
                try:
                    pfaces.append(self.bm.faces.new((vp, bm_rings[-1][j], bm_rings[-1][jn])))
                except ValueError:
                    pass
            self._assign(pfaces, mat_list[-1], smooth=smooth)
        elif cap_end:
            try:
                f = self.bm.faces.new(bm_rings[-1])
                self._assign([f], mat_list[-1], smooth=False)
            except ValueError:
                pass

    def add_open_grid_shell(
        self,
        outer_grid: list[list[Vector]],
        inner_grid: list[list[Vector]],
        mat_name: str,
        smooth: bool = True,
        uv_grid: list[list[tuple[float, float]]] | None = None,
    ) -> None:
        """Build a closed smooth contoured shell between an outer and inner NxM grid."""
        rows = len(outer_grid)
        cols = len(outer_grid[0])
        out_v = [[self.bm.verts.new(p) for p in row] for row in outer_grid]
        in_v = [[self.bm.verts.new(p) for p in row] for row in inner_grid]
        faces: list[bmesh.types.BMFace] = []
        # Outer & inner faces
        for r in range(rows - 1):
            for c in range(cols - 1):
                try:
                    f_out = self.bm.faces.new((out_v[r][c], out_v[r][c + 1], out_v[r + 1][c + 1], out_v[r + 1][c]))
                    if uv_grid is not None:
                        uvs = (uv_grid[r][c], uv_grid[r][c + 1], uv_grid[r + 1][c + 1], uv_grid[r + 1][c])
                        for loop, uv in zip(f_out.loops, uvs):
                            loop[self.uv_layer].uv = uv
                    faces.append(f_out)
                except ValueError:
                    pass
                try:
                    faces.append(self.bm.faces.new((in_v[r][c], in_v[r + 1][c], in_v[r + 1][c + 1], in_v[r][c + 1])))
                except ValueError:
                    pass
        # Top & bottom rims
        for c in range(cols - 1):
            try:
                f_bot = self.bm.faces.new((out_v[0][c], in_v[0][c], in_v[0][c + 1], out_v[0][c + 1]))
                if uv_grid is not None:
                    uvs = (uv_grid[0][c], uv_grid[0][c], uv_grid[0][c + 1], uv_grid[0][c + 1])
                    for loop, uv in zip(f_bot.loops, uvs):
                        loop[self.uv_layer].uv = uv
                faces.append(f_bot)
            except ValueError:
                pass
            try:
                f_top = self.bm.faces.new((out_v[-1][c], out_v[-1][c + 1], in_v[-1][c + 1], in_v[-1][c]))
                if uv_grid is not None:
                    uvs = (uv_grid[-1][c], uv_grid[-1][c + 1], uv_grid[-1][c + 1], uv_grid[-1][c])
                    for loop, uv in zip(f_top.loops, uvs):
                        loop[self.uv_layer].uv = uv
                faces.append(f_top)
            except ValueError:
                pass
        # Left & right rims
        for r in range(rows - 1):
            try:
                f_l = self.bm.faces.new((out_v[r][0], out_v[r + 1][0], in_v[r + 1][0], in_v[r][0]))
                if uv_grid is not None:
                    uvs = (uv_grid[r][0], uv_grid[r + 1][0], uv_grid[r + 1][0], uv_grid[r][0])
                    for loop, uv in zip(f_l.loops, uvs):
                        loop[self.uv_layer].uv = uv
                faces.append(f_l)
            except ValueError:
                pass
            try:
                f_r = self.bm.faces.new((out_v[r][-1], in_v[r][-1], in_v[r + 1][-1], out_v[r + 1][-1]))
                if uv_grid is not None:
                    uvs = (uv_grid[r][-1], uv_grid[r][-1], uv_grid[r + 1][-1], uv_grid[r + 1][-1])
                    for loop, uv in zip(f_r.loops, uvs):
                        loop[self.uv_layer].uv = uv
                faces.append(f_r)
            except ValueError:
                pass
        self._assign(faces, mat_name, smooth=smooth)

    def add_ellipsoid(
        self,
        center: Vector,
        radii: Vector,
        mat_name: str,
        segs: int = 16,
        rings: int = 9,
        rot: Matrix | None = None,
        smooth: bool = True,
    ) -> None:
        m = rot if rot is not None else Matrix.Identity(3)
        loft_rings: list[list[Vector]] = []
        for r in range(1, rings):
            phi = math.pi * (r / rings) - math.pi * 0.5
            cp, sp = math.cos(phi), math.sin(phi)
            ring = []
            for s in range(segs):
                th = (2.0 * math.pi * s) / segs
                local = Vector((math.sin(th) * cp * radii.x, math.cos(th) * cp * radii.y, sp * radii.z))
                ring.append(center + (m @ local))
            loft_rings.append(ring)
        p_bot = center + (m @ Vector((0.0, 0.0, -radii.z)))
        p_top = center + (m @ Vector((0.0, 0.0, radii.z)))
        bm_rings = [[self.bm.verts.new(p) for p in ring] for ring in loft_rings]
        v_bot = self.bm.verts.new(p_bot)
        v_top = self.bm.verts.new(p_top)
        faces: list[bmesh.types.BMFace] = []
        for i in range(len(bm_rings) - 1):
            r0, r1 = bm_rings[i], bm_rings[i + 1]
            for j in range(segs):
                jn = (j + 1) % segs
                try:
                    faces.append(self.bm.faces.new((r0[j], r0[jn], r1[jn], r1[j])))
                except ValueError:
                    pass
        for j in range(segs):
            jn = (j + 1) % segs
            try:
                faces.append(self.bm.faces.new((v_bot, bm_rings[0][jn], bm_rings[0][j])))
            except ValueError:
                pass
            try:
                faces.append(self.bm.faces.new((v_top, bm_rings[-1][j], bm_rings[-1][jn])))
            except ValueError:
                pass
        self._assign(faces, mat_name, smooth=smooth)

    def add_box(
        self,
        center: Vector,
        size: Vector,
        mat_name: str,
        rot: Matrix | None = None,
        smooth: bool = False,
    ) -> None:
        hx, hy, hz = size.x * 0.5, size.y * 0.5, size.z * 0.5
        corners = [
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
        vs = [self.bm.verts.new(center + (m @ c)) for c in corners]
        faces = []
        for q in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (0, 4, 7, 3), (1, 2, 6, 5)]:
            try:
                faces.append(self.bm.faces.new([vs[k] for k in q]))
            except ValueError:
                pass
        self._assign(faces, mat_name, smooth=smooth)

    def add_tube(
        self,
        a: Vector,
        b: Vector,
        r_a: float,
        r_b: float | None = None,
        mat_name: str = "mat_skin",
        segs: int = 12,
        aspect_x: float = 1.0,
        smooth: bool = True,
    ) -> None:
        if r_b is None:
            r_b = r_a
        axis = b - a
        if axis.length < 1e-6:
            return
        t = axis.normalized()
        ref = Vector((1.0, 0.0, 0.0)) if abs(t.x) < 0.85 else Vector((0.0, 0.0, 1.0))
        u = (ref - t * ref.dot(t)).normalized()
        v = t.cross(u).normalized()
        r0 = [
            a + u * (math.cos(2 * math.pi * i / segs) * r_a * aspect_x) + v * (math.sin(2 * math.pi * i / segs) * r_a)
            for i in range(segs)
        ]
        r1 = [
            b + u * (math.cos(2 * math.pi * i / segs) * r_b * aspect_x) + v * (math.sin(2 * math.pi * i / segs) * r_b)
            for i in range(segs)
        ]
        self.add_loft([r0, r1], mat_name, smooth=smooth)

    def add_cone(
        self,
        base: Vector,
        tip: Vector,
        rx: float,
        ry: float,
        mat_name: str,
        segs: int = 12,
        smooth: bool = True,
    ) -> None:
        axis = tip - base
        if axis.length < 1e-6:
            return
        t = axis.normalized()
        ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.85 else Vector((1.0, 0.0, 0.0))
        u = (ref - t * ref.dot(t)).normalized()
        v = t.cross(u).normalized()
        ring = [
            self.bm.verts.new(base + u * (math.cos(2 * math.pi * i / segs) * rx) + v * (math.sin(2 * math.pi * i / segs) * ry))
            for i in range(segs)
        ]
        vt = self.bm.verts.new(tip)
        faces = []
        for i in range(segs):
            inext = (i + 1) % segs
            try:
                faces.append(self.bm.faces.new((ring[i], ring[inext], vt)))
            except ValueError:
                pass
        try:
            faces.append(self.bm.faces.new(list(reversed(ring))))
        except ValueError:
            pass
        self._assign(faces, mat_name, smooth=smooth)

    def add_arc_visor(
        self,
        center_z: float,
        y_front: float,
        half_w: float,
        wrap_back: float,
        height: float,
        thick: float,
        mat_name: str,
        segs: int = 14,
        angle_span: float = 1.12,
        smooth: bool = True,
    ) -> None:
        rings: list[list[Vector]] = []
        for i in range(segs + 1):
            u = -1.0 + 2.0 * (i / segs)
            ang = u * angle_span
            x = math.sin(ang) * half_w
            y = y_front - (1.0 - math.cos(ang)) * wrap_back
            nose_lift = 0.007 * math.exp(-((u * 4.5) ** 2))
            h_bot = center_z - height * 0.50 + nose_lift
            h_top = center_z + height * 0.50 - 0.004 * (u * u)
            nx = math.sin(ang)
            ny = math.cos(ang)
            rings.append([
                Vector((x, y, h_bot)),
                Vector((x, y, h_top)),
                Vector((x - nx * thick, y - ny * thick, h_top)),
                Vector((x - nx * thick, y - ny * thick, h_bot)),
            ])
        self.add_loft(rings, mat_name, cap_start=True, cap_end=True, smooth=smooth)

    def finish(self, col: bpy.types.Collection) -> bpy.types.Object:
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        bmesh.ops.triangulate(self.bm, faces=self.bm.faces, quad_method="FIXED")
        mesh = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(mesh)
        self.bm.free()
        for mname in self.slot_names:
            mesh.materials.append(self.mats[mname])
        obj = bpy.data.objects.new(self.name, mesh)
        obj.location = (0.0, 0.0, 0.0)
        obj.rotation_euler = (0.0, 0.0, 0.0)
        obj.scale = (1.0, 1.0, 1.0)
        col.objects.link(obj)
        return obj


def _ring_xy(
    center: Vector,
    rx: float,
    ry_front: float,
    ry_back: float | None = None,
    segs: int = 16,
    tilt_x: float = 0.0,
) -> list[Vector]:
    if ry_back is None:
        ry_back = ry_front
    rot = Matrix.Rotation(tilt_x, 3, "X")
    pts = []
    for i in range(segs):
        ang = (2.0 * math.pi * i) / segs
        ca = math.cos(ang)
        sa = math.sin(ang)
        ry = ry_front if ca >= 0.0 else ry_back
        pts.append(center + (rot @ Vector((sa * rx, ca * ry, 0.0))))
    return pts


def _limb_rings(
    length: float,
    keys: list[tuple[float, tuple[float, float, float]]],
    stations: list[tuple[float, str, float]],
    girth_scale: float,
    segs: int = 12,
) -> tuple[list[list[Vector]], list[str], list[float]]:
    rings: list[list[Vector]] = []
    vs: list[float] = []
    for t, _, pad in stations:
        hw, hd, back_gz = sample_keys(keys, t)
        center = from_godot(0.0, -t * length, back_gz)
        rings.append(_ring_xy(center, hw * girth_scale + pad, hd * girth_scale + pad, segs=segs))
        vs.append(1.0 - t)
    row_mats = [stations[i][1] for i in range(len(stations) - 1)]
    return rings, row_mats, vs


# ---------------------------------------------------------------------------
# Species-aware skin / limb helpers
# ---------------------------------------------------------------------------


def _bare_limb_mat(spec: RiderSpec) -> str:
    if spec.species == "penguin":
        return "mat_penguin_black"
    if spec.species == "yeti":
        return "mat_yeti_fur"
    if spec.species == "cyber":
        return "mat_bibs"
    return "mat_skin"


# ---------------------------------------------------------------------------
# 15-Part Rider Builder (Humans + All 5 Tier-2 Characters)
# ---------------------------------------------------------------------------


def _smooth_torso_ring(
    center: Vector,
    rx: float,
    ry_front: float,
    ry_back: float,
    segs: int = 24,
    spine_groove: float = 0.004,
) -> list[Vector]:
    """Anatomical torso cross-section: gently flattened chest, rounded obliques, subtle spine hollow."""
    pts = []
    for i in range(segs):
        ang = (2.0 * math.pi * i) / segs
        ca = math.cos(ang)  # +1 = front chest (+Y Blender), -1 = center back (-Y Blender)
        sa = math.sin(ang)  # +1 = right (+X), -1 = left (-X)
        ry = ry_front if ca >= 0.0 else ry_back
        # Superellipse-like subtle athletic fullness at shoulders/obliques
        r_mod = 1.0 + 0.035 * (sa * sa * ca * ca)
        # Subtle lumbar/thoracic spine valley along center back (ca < 0)
        back_indent = spine_groove * max(0.0, -ca) ** 4
        x = sa * rx * r_mod
        y = ca * (ry * r_mod - back_indent)
        pts.append(center + Vector((x, y, 0.0)))
    return pts


def _interp_torso_profile(
    stations: list[tuple[float, float, float, float, float, str, float]],
    gy: float,
) -> tuple[float, float, float, float]:
    """Interpolate (gz_center, rx, ry_front, ry_back) at Godot height gy."""
    if gy <= stations[0][0]:
        s = stations[0]
        return s[1], s[2], s[3], s[4]
    if gy >= stations[-1][0]:
        s = stations[-1]
        return s[1], s[2], s[3], s[4]
    for i in range(len(stations) - 1):
        s0, s1 = stations[i], stations[i + 1]
        if s0[0] <= gy <= s1[0]:
            u = (gy - s0[0]) / max(1e-6, s1[0] - s0[0])
            return (
                lerp(s0[1], s1[1], u),
                lerp(s0[2], s1[2], u),
                lerp(s0[3], s1[3], u),
                lerp(s0[4], s1[4], u),
            )
    s = stations[-1]
    return s[1], s[2], s[3], s[4]


def _back_surface_point(
    stations: list[tuple[float, float, float, float, float, str, float]],
    gy: float,
    phi: float,
    spine_groove: float = 0.004,
) -> tuple[Vector, Vector]:
    """Exact point & outward horizontal normal on the torso's curved back at height gy and arc angle phi."""
    gz, rx, _, ry_back = _interp_torso_profile(stations, gy)
    ang = math.pi + phi
    ca = math.cos(ang)
    sa = math.sin(ang)
    r_mod = 1.0 + 0.035 * (sa * sa * ca * ca)
    back_indent = spine_groove * max(0.0, -ca) ** 4
    c = from_godot(0.0, gy, gz)
    pt = c + Vector((sa * rx * r_mod, ca * (ry_back * r_mod - back_indent), 0.0))
    n = Vector((sa / max(1e-4, rx), ca / max(1e-4, ry_back), 0.0)).normalized()
    return pt, n


def _add_contoured_pockets(
    b: RiderPartBuilder,
    stations: list[tuple[float, float, float, float, float, str, float]],
    tl: float,
) -> None:
    """Sculpt 3 stitched rear jersey pockets that wrap seamlessly around the curved lower back."""
    y0 = 0.044 * tl
    y1 = 0.168 * tl
    phi_span = 0.64  # radians on each side of center back (~73 deg wrap)
    n_rows = 8
    n_cols = 25

    outer_grid: list[list[Vector]] = []
    inner_grid: list[list[Vector]] = []
    uv_grid: list[list[tuple[float, float]]] = []
    y_top_torso = max(1e-4, stations[-1][0])
    for r in range(n_rows):
        vt = r / (n_rows - 1)
        gy = lerp(y0, y1, vt)
        uv_v = max(0.0, min(1.0, gy / y_top_torso))
        # Smooth billow: flush at bottom stitched hem, full across body, softly rounded top lip
        v_bulge = (math.sin(vt * math.pi * 0.84) ** 0.72) if vt > 0.0 else 0.0
        row_out: list[Vector] = []
        row_in: list[Vector] = []
        row_uv: list[tuple[float, float]] = []
        for c in range(n_cols):
            ut = -1.0 + 2.0 * (c / (n_cols - 1))
            phi = ut * phi_span
            pt, n = _back_surface_point(stations, gy, phi)
            # Soft outer-edge taper into jersey sides
            edge = max(0.0, min(1.0, (1.0 - abs(ut)) / 0.16))
            edge_s = edge * edge * (3.0 - 2.0 * edge)
            # 3-pocket vertical stitch valleys at ut = +/- 0.34
            d_l = math.exp(-(((ut + 0.34) / 0.075) ** 2))
            d_r = math.exp(-(((ut - 0.34) / 0.075) ** 2))
            seam_dip = 1.0 - 0.72 * (d_l + d_r)
            out_off = 0.0006 + 0.0115 * edge_s * seam_dip * v_bulge
            row_out.append(pt + n * out_off)
            row_in.append(pt - n * 0.004)
            row_uv.append(((math.pi + phi) / (2.0 * math.pi), uv_v))
        outer_grid.append(row_out)
        inner_grid.append(row_in)
        uv_grid.append(row_uv)
    b.add_open_grid_shell(outer_grid, inner_grid, "mat_jersey_primary", smooth=True, uv_grid=uv_grid)

    # Curved top elastic accent piping wrapping seamlessly along the pocket top lip
    lip_out: list[list[Vector]] = []
    lip_in: list[list[Vector]] = []
    for r in range(3):
        vt = r / 2.0
        gy = lerp(y1 - 0.006 * tl, y1 + 0.007 * tl, vt)
        r_out: list[Vector] = []
        r_in: list[Vector] = []
        for c in range(n_cols):
            ut = -1.0 + 2.0 * (c / (n_cols - 1))
            phi = ut * phi_span
            pt, n = _back_surface_point(stations, gy, phi)
            edge = max(0.0, min(1.0, (1.0 - abs(ut)) / 0.14))
            edge_s = edge * edge * (3.0 - 2.0 * edge)
            d_l = math.exp(-(((ut + 0.34) / 0.075) ** 2))
            d_r = math.exp(-(((ut - 0.34) / 0.075) ** 2))
            seam_dip = 1.0 - 0.45 * (d_l + d_r)
            arch = math.sin(vt * math.pi)
            off = 0.002 + (0.0065 + 0.003 * arch) * edge_s * seam_dip
            r_out.append(pt + n * off)
            r_in.append(pt - n * 0.003)
        lip_out.append(r_out)
        lip_in.append(r_in)
    b.add_open_grid_shell(lip_out, lip_in, "mat_jersey_accent", smooth=True)

    # Subtle curved vertical stitch dividers following exact back curvature
    for ut_s in (-0.34, 0.34):
        phi = ut_s * phi_span
        pts_s = []
        for r in range(6):
            vt = r / 5.0
            gy = lerp(y0 + 0.005 * tl, y1, vt)
            pt, n = _back_surface_point(stations, gy, phi)
            pts_s.append(pt + n * (0.0032 * (0.5 + 0.5 * math.sin(vt * math.pi * 0.85))))
        for i in range(len(pts_s) - 1):
            b.add_tube(pts_s[i], pts_s[i + 1], 0.0024, 0.0024, "mat_seam", segs=8, smooth=True)


def build_pelvis(spec: RiderSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    b = RiderPartBuilder("pelvis", mats)
    hw_hip = spec.hip_half + 0.062 + spec.hip_flare
    # Smooth athletic bib-short pelvis flowing cleanly from waist down into upper thighs
    profile = [
        (-0.070, hw_hip * 0.56, 0.062, 0.072, 0.014),
        (-0.048, hw_hip * 0.80, 0.084, 0.095, 0.016),
        (-0.022, hw_hip * 0.92, 0.094, 0.104, 0.014),
        (0.008, hw_hip * 0.95, 0.097, 0.104, 0.010),
        (0.038, hw_hip * 0.92, 0.095, 0.099, 0.006),
        (0.070, hw_hip * 0.86, 0.090, 0.092, 0.001),
        (spec.waist_up + 0.018, hw_hip * (0.81 - 0.10 * spec.waist_pinch), 0.084, 0.086, -0.004),
    ]
    rings = [
        _ring_xy(from_godot(0.0, gy, gz), rx, ry_f, ry_b, segs=24)
        for gy, rx, ry_f, ry_b, gz in profile
    ]
    b.add_loft(rings, "mat_bibs", cap_start=True, cap_end=True, smooth=True)
    for side in (-1.0, 1.0):
        b.add_ellipsoid(
            from_godot(side * spec.hip_half, -0.012, 0.006),
            Vector((0.074 * spec.leg_girth, 0.080 * spec.leg_girth, 0.074)),
            "mat_bibs",
            segs=18,
            rings=10,
            smooth=True,
        )
    if spec.species == "penguin":
        b.add_cone(
            from_godot(0.0, -0.018, 0.098),
            from_godot(0.0, -0.055, 0.175),
            0.036,
            0.024,
            "mat_penguin_black",
            segs=12,
            smooth=True,
        )
    return b.finish(col)


def build_torso(spec: RiderSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    b = RiderPartBuilder("torso", mats)
    tw = spec.torso_width
    td = spec.torso_depth
    tl = spec.torso_length
    pinch = spec.waist_pinch
    sh_x, sh_y, sh_z = spec.shoulder
    hp_y, hp_z = spec.head_pivot[1], spec.head_pivot[2]

    spine_slope = sh_z / max(0.05, sh_y)
    spine_tilt = -math.atan2(-sh_z, sh_y)

    # 12 smooth anatomical stations: smooth athletic taper from waist to trapezius & neck
    stations = [
        (0.000, -0.001, 0.144 * tw * (1.0 - 0.10 * pinch), 0.102 * td, 0.105 * td, "mat_jersey_accent", 0.00),
        (0.022, -0.007, 0.142 * tw * (1.0 - 0.11 * pinch), 0.101 * td, 0.104 * td, "mat_jersey_primary", 0.05),
        (0.068 * tl, 0.068 * tl * spine_slope, 0.142 * tw * (1.0 - 0.11 * pinch), 0.102 * td, 0.104 * td, "mat_jersey_primary", 0.16),
        (0.118 * tl, 0.118 * tl * spine_slope, 0.147 * tw * (1.0 - 0.08 * pinch), 0.106 * td, 0.107 * td, "mat_jersey_primary", 0.28),
        (0.175 * tl, 0.175 * tl * spine_slope, 0.156 * tw * (1.0 - 0.03 * pinch), 0.112 * td, 0.112 * td, "mat_jersey_primary", 0.42),
        (0.242 * tl, 0.242 * tl * spine_slope, 0.169 * tw, 0.118 * td, 0.116 * td, "mat_jersey_primary", 0.56),
        (0.305 * tl, 0.305 * tl * spine_slope, sh_x + 0.012, 0.117 * td, 0.114 * td, "mat_jersey_primary", 0.70),
        (sh_y - 0.022, sh_z + 0.008, sh_x + 0.018, 0.112 * td, 0.109 * td, "mat_jersey_primary", 0.80),
        (sh_y + 0.008, sh_z + 0.000, sh_x + 0.004, 0.101 * td, 0.100 * td, "mat_jersey_primary", 0.88),
        (sh_y + 0.030, hp_z + 0.024, sh_x * 0.78, 0.088 * td, 0.089 * td, "mat_jersey_primary", 0.93),
        (sh_y + 0.050, hp_z + 0.020, 0.094 * tw, 0.075 * td, 0.077 * td, "mat_jersey_primary", 0.97),
        (sh_y + 0.068, hp_z + 0.016, 0.068 * tw, 0.064 * td, 0.066 * td, "mat_jersey_accent", 1.00),
    ]
    rings = [
        _smooth_torso_ring(from_godot(0.0, gy, gz), rx, ry_f, ry_b, segs=24)
        for gy, gz, rx, ry_f, ry_b, _, _ in stations
    ]
    row_mats = [stations[i][5] for i in range(len(stations) - 1)]
    uv_vs = [stations[i][6] for i in range(len(stations))]
    b.add_loft(rings, row_mats, cap_start=True, cap_end=True, uv_vs=uv_vs, smooth=True)

    # Raised smooth cycling collar & sculpted neck
    neck_mat = _bare_limb_mat(spec)
    col_base = from_godot(0.0, sh_y + 0.056, hp_z + 0.016)
    col_top = from_godot(0.0, sh_y + 0.088, hp_z + 0.006)
    b.add_tube(col_base, col_top, 0.060, 0.055, "mat_jersey_accent", segs=20, smooth=True)
    b.add_tube(col_top - Vector((0, 0, 0.012)), from_godot(0.0, hp_y + 0.026, hp_z), 0.050, 0.045, neck_mat, segs=20, smooth=True)

    # Penguin: smooth snow-white belly patch hugging chest front
    if spec.species == "penguin":
        b.add_ellipsoid(
            from_godot(0.0, 0.195 * tl, 0.195 * tl * spine_slope - 0.084 * td),
            Vector((0.088 * tw, 0.052 * td, 0.145 * tl)),
            "mat_penguin_white",
            segs=18,
            rings=10,
            rot=Matrix.Rotation(spine_tilt, 3, "X"),
            smooth=True,
        )

    # Yeti: chunky knitted alpine-orange scarf around neck + smooth fluttering tail
    if spec.species == "yeti":
        sc_c = from_godot(0.0, sh_y + 0.068, hp_z + 0.012)
        b.add_ellipsoid(sc_c, Vector((0.128, 0.112, 0.048)), "mat_yeti_scarf", segs=20, rings=9, smooth=True)
        b.add_ellipsoid(sc_c + Vector((0.0, 0.0, 0.026)), Vector((0.112, 0.100, 0.032)), "mat_jersey_secondary", segs=20, rings=8, smooth=True)
        tail_pts = [
            from_godot(-0.095, sh_y + 0.072, hp_z + 0.045),
            from_godot(-0.145, sh_y + 0.068, hp_z + 0.155),
            from_godot(-0.175, sh_y + 0.052, hp_z + 0.275),
            from_godot(-0.195, sh_y + 0.030, hp_z + 0.385),
        ]
        for i in range(len(tail_pts) - 1):
            w_s = 0.036 - i * 0.003
            b.add_tube(tail_pts[i], tail_pts[i + 1], w_s, w_s * 0.94, "mat_yeti_scarf", segs=12, aspect_x=1.45, smooth=True)
        b.add_tube(tail_pts[-2], tail_pts[-1], 0.030, 0.027, "mat_jersey_secondary", segs=12, aspect_x=1.45, smooth=True)

    # Body-contoured 3 rear jersey pockets (wrap seamlessly around the torso curve!)
    _add_contoured_pockets(b, stations, tl)

    # Smooth chest zipper strip following the front chest contour
    if spec.species != "penguin":
        z_pts = []
        for k in range(7):
            gy = lerp(0.026, sh_y + 0.058, k / 6.0)
            gz, _, ry_f, _ = _interp_torso_profile(stations, gy)
            z_pts.append(from_godot(0.0, gy, gz - ry_f - 0.0015))
        for i in range(len(z_pts) - 1):
            b.add_tube(z_pts[i], z_pts[i + 1], 0.0035, 0.0035, "mat_zipper", segs=8, smooth=True)

    # Cyber: smooth glowing cyan spine strip hugging back contour
    if spec.species == "cyber":
        c_pts = []
        for k in range(6):
            gy = lerp(0.175 * tl, sh_y + 0.048, k / 5.0)
            pt, n = _back_surface_point(stations, gy, 0.0)
            c_pts.append(pt + n * 0.004)
        for i in range(len(c_pts) - 1):
            b.add_tube(c_pts[i], c_pts[i + 1], 0.008, 0.007, "mat_cyber_visor", segs=10, smooth=True)

    # Natural tucked deltoid shoulder caps (blended smoothly into upper back & arms)
    for side in (-1.0, 1.0):
        b.add_ellipsoid(
            from_godot(side * (sh_x - 0.006), sh_y - 0.012, sh_z),
            Vector((0.052 * spec.arm_girth, 0.054 * spec.arm_girth, 0.052)),
            "mat_jersey_primary",
            segs=18,
            rings=10,
            smooth=True,
        )

    return b.finish(col)


# ---------------------------------------------------------------------------
# Head & Headgear Builders — Sculpted Smooth Pass (Humans + All 5 Species!)
# ---------------------------------------------------------------------------


def _sculpted_ring(
    center: Vector,
    rx: float,
    ry_front: float,
    ry_back: float,
    segs: int = 28,
    tilt_x: float = 0.0,
    jaw_taper: float = 0.0,
    cheek_flare: float = 0.0,
    brow_ridge: float = 0.0,
    vent_flutes: float = 0.0,
    tail_pinch: float = 0.0,
) -> list[Vector]:
    """Smooth anatomical cross-section ring for sculpted heads and aerodynamic helmets."""
    rot = Matrix.Rotation(tilt_x, 3, "X")
    pts: list[Vector] = []
    for i in range(segs):
        ang = (2.0 * math.pi * i) / segs
        ca = math.cos(ang)  # +1 = front (+Y Blender = -Z Godot), -1 = back
        sa = math.sin(ang)  # +1 = right (+X), -1 = left (-X)
        ry = ry_front if ca >= 0.0 else ry_back

        # Cheekbone fullness at front-sides (|sa| ~ 0.7, ca ~ 0.5)
        cheek = cheek_flare * (max(0.0, ca) ** 1.2) * (sa * sa)
        # Taper front width toward rounded chin/jaw when jaw_taper > 0
        x_scale = 1.0 - jaw_taper * (max(0.0, ca) ** 1.6)
        # Subtle brow prominence across front upper face
        brow = brow_ridge * (max(0.0, ca) ** 3.0)
        # Optional aerodynamic crown flutes on vented road helmets
        flute = 0.0
        if vent_flutes != 0.0:
            flute = -vent_flutes * (math.sin(ang * 4.0) ** 2) * (0.4 + 0.6 * max(0.0, ca))
        # Tapered Kamm-tail rear pinch for aero helmets
        if tail_pinch > 0.0 and ca < 0.0:
            x_scale *= 1.0 - tail_pinch * ((-ca) ** 1.8)

        x = sa * rx * x_scale + (sa * cheek)
        y = ca * (ry + brow + flute) + (ca * cheek * 0.45)
        pts.append(center + (rot @ Vector((x, y, 0.0))))
    return pts


def _add_curved_cap_brim(
    b: RiderPartBuilder,
    y_base: float,
    z_front_edge: float,
    half_w: float,
    length: float,
    pitch_deg: float,
    top_mat: str,
    under_mat: str,
    s: float,
    tilt_rot: Matrix | None = None,
    pivot: Vector | None = None,
) -> None:
    """True curved crescent cycling cap brim (wraps smoothly around the brow, zero boxiness!)."""
    n_r = 6
    n_c = 19
    pitch = math.radians(pitch_deg)
    thick = 0.0055 * s
    outer_top: list[list[Vector]] = []
    outer_bot: list[list[Vector]] = []
    for r in range(n_r):
        vr = r / (n_r - 1)  # 0 = brow attachment, 1 = curved front edge
        row_t: list[Vector] = []
        row_b: list[Vector] = []
        for c in range(n_c):
            ut = -1.0 + 2.0 * (c / (n_c - 1))  # -1 = left temple, +1 = right temple
            ang = ut * 1.15
            # Crescent reach: fullest at center front, tapers smoothly into the sides
            reach = length * (0.28 + 0.72 * (math.cos(ut * math.pi * 0.5) ** 1.15)) * vr
            gx = math.sin(ang) * half_w * (1.0 - 0.08 * vr)
            # Attach along curved brow arc and project forward + pitched up/down
            brow_z = z_front_edge + (1.0 - math.cos(ang)) * (half_w * 0.52)
            gz = brow_z - reach * math.cos(pitch)
            # Gentle transverse arch across the brim (authentic curved cyclist peak!)
            arch_drop = 0.011 * s * (ut * ut) * vr
            gy = y_base + reach * math.sin(pitch) - arch_drop
            p_t = from_godot(gx, gy + thick * 0.5, gz)
            p_b = from_godot(gx, gy - thick * 0.5, gz)
            if tilt_rot is not None and pivot is not None:
                p_t = pivot + (tilt_rot @ (p_t - pivot))
                p_b = pivot + (tilt_rot @ (p_b - pivot))
            row_t.append(p_t)
            row_b.append(p_b)
        outer_top.append(row_t)
        outer_bot.append(row_b)
    b.add_open_grid_shell(outer_top, outer_bot, top_mat, smooth=True)
    # Thin contrasting accent underside visible when the brim tilts upward
    under_top = [[p - Vector((0, 0, 0.0012 * s)) for p in row] for row in outer_bot]
    under_bot = [[p - Vector((0, 0, 0.0028 * s)) for p in row] for row in outer_bot]
    b.add_open_grid_shell(under_top, under_bot, under_mat, smooth=True)


def _add_curved_nose(
    b: RiderPartBuilder,
    pts_g: list[tuple[float, float, float, float]],
    mat_name: str,
    s: float,
    segs: int = 12,
) -> None:
    """Smooth sculpted nose loft from nasal bridge to rounded tip. pts_g: (gy, gz, rx, ry)."""
    rings: list[list[Vector]] = []
    for idx, (gy, gz, rx, ry) in enumerate(pts_g):
        c = from_godot(0.0, gy * s, gz * s)
        # Normal orientation along nose bridge (horizontal cross-section tilted slightly)
        tilt = math.radians(-16.0 if idx < len(pts_g) - 1 else -35.0)
        rings.append(_ring_xy(c, rx * s, ry * s, ry * s * 0.8, segs=segs, tilt_x=tilt))
    tip = pts_g[-1]
    pole_end = from_godot(0.0, (tip[0] - 0.004) * s, (tip[1] - 0.004) * s)
    b.add_loft(rings, mat_name, cap_start=True, cap_end=False, pole_end=pole_end, smooth=True)


def _add_sculpted_ear(
    b: RiderPartBuilder,
    side: float,
    base_g: tuple[float, float, float],
    mat_name: str,
    s: float,
) -> None:
    """Smooth rounded human ear tucked neatly at the side of the head."""
    bx, by, bz = base_g
    rot = Matrix.Rotation(side * math.radians(-18.0), 3, "Z") @ Matrix.Rotation(math.radians(-10.0), 3, "X")
    b.add_ellipsoid(
        from_godot(side * bx * s, by * s, bz * s),
        Vector((0.011 * s, 0.018 * s, 0.025 * s)),
        mat_name,
        segs=14,
        rings=8,
        rot=rot,
        smooth=True,
    )
    b.add_ellipsoid(
        from_godot(side * (bx + 0.003) * s, (by - 0.012) * s, (bz - 0.002) * s),
        Vector((0.008 * s, 0.010 * s, 0.011 * s)),
        mat_name,
        segs=12,
        rings=6,
        rot=rot,
        smooth=True,
    )


def _add_pointed_ear(
    b: RiderPartBuilder,
    side: float,
    stations_g: list[tuple[float, float, float, float, float]],
    mat_name: str,
    s: float,
    segs: int = 14,
) -> None:
    """Organic swept-back pointed ear loft (Goblin / Orc) with cupped base and sleek tapered tip."""
    centers = [from_godot(side * gx * s, gy * s, gz * s) for gx, gy, gz, _, _ in stations_g]
    rings: list[list[Vector]] = []
    n = len(stations_g)
    for i, (gx, gy, gz, r_vert, r_thick) in enumerate(stations_g):
        c = centers[i]
        if i == 0:
            t = (centers[1] - centers[0]).normalized()
        elif i == n - 1:
            t = (centers[-1] - centers[-2]).normalized()
        else:
            t = (centers[i + 1] - centers[i - 1]).normalized()
        up = Vector((0.0, 0.0, 1.0))
        v_fwd = t.cross(up)
        if v_fwd.length < 1e-4:
            v_fwd = Vector((0.0, 1.0, 0.0))
        else:
            v_fwd.normalize()
        v_up = v_fwd.cross(t).normalized()
        ring = []
        for k in range(segs):
            ang = (2.0 * math.pi * k) / segs
            ca = math.cos(ang)  # along vertical ear height
            sa = math.sin(ang)  # along ear thickness (front/back)
            # Subtle cupped concave hollow on the front face of the ear
            cup = -0.32 * r_thick * s * max(0.0, sa) * (1.0 - ca * ca) if i < n - 1 else 0.0
            pt = c + v_up * (ca * r_vert * s) + v_fwd * (sa * r_thick * s + cup)
            ring.append(pt)
        rings.append(ring)
    tip_dir = (centers[-1] - centers[-2]).normalized()
    pole_end = centers[-1] + tip_dir * (0.008 * s)
    b.add_loft(rings, mat_name, cap_start=True, cap_end=False, pole_end=pole_end, smooth=True)


def _add_curved_tusk(
    b: RiderPartBuilder,
    side: float,
    pts_g: list[tuple[float, float, float, float]],
    mat_name: str,
    s: float,
    segs: int = 12,
) -> None:
    """Gracefully curved tapered ivory tusk loft."""
    centers = [from_godot(side * gx * s, gy * s, gz * s) for gx, gy, gz, _ in pts_g]
    rings: list[list[Vector]] = []
    n = len(pts_g)
    for i, (_, _, _, rad) in enumerate(pts_g):
        c = centers[i]
        if i == 0:
            t = (centers[1] - centers[0]).normalized()
        elif i == n - 1:
            t = (centers[-1] - centers[-2]).normalized()
        else:
            t = (centers[i + 1] - centers[i - 1]).normalized()
        ref = Vector((1.0, 0.0, 0.0)) if abs(t.x) < 0.85 else Vector((0.0, 0.0, 1.0))
        u = (ref - t * ref.dot(t)).normalized()
        v = t.cross(u).normalized()
        rings.append([
            c + u * (math.cos(2 * math.pi * k / segs) * rad * s) + v * (math.sin(2 * math.pi * k / segs) * rad * s)
            for k in range(segs)
        ])
    tip_dir = (centers[-1] - centers[-2]).normalized()
    pole_end = centers[-1] + tip_dir * (0.005 * s)
    b.add_loft(rings, mat_name, cap_start=True, cap_end=False, pole_end=pole_end, smooth=True)


def _add_wraparound_glasses(b: RiderPartBuilder, spec: RiderSpec, s: float) -> None:
    """Sleek smooth 20-segment panoramic cycling shield sunglasses hugging the face cleanly."""
    ey = spec.eye[1]
    ez = spec.eye[2]
    y_front = -ez + 0.003 * s
    # Smooth curved panoramic shield lens
    n_c = 21
    n_r = 5
    half_w = 0.072 * s
    wrap_back = 0.050 * s
    angle_span = 1.18
    thick = 0.0045 * s
    outer_g: list[list[Vector]] = []
    inner_g: list[list[Vector]] = []
    for r in range(n_r):
        vr = r / (n_r - 1)  # 0 = bottom edge, 1 = top brow edge
        row_o: list[Vector] = []
        row_i: list[Vector] = []
        for c in range(n_c):
            ut = -1.0 + 2.0 * (c / (n_c - 1))
            ang = ut * angle_span
            x = math.sin(ang) * half_w
            y = y_front - (1.0 - math.cos(ang)) * wrap_back
            # Sporty nose-bridge arch cut + subtle swept-up cheek contour
            nose_cut = 0.010 * s * math.exp(-((ut * 4.2) ** 2))
            side_taper = 0.007 * s * (ut * ut)
            z_bot = (ey - 0.017 * s) + nose_cut + side_taper
            z_top = (ey + 0.019 * s) - 0.003 * s * (ut * ut)
            z = lerp(z_bot, z_top, vr)
            # Gentle spherical vertical curve on the lens face
            vert_bow = 0.0035 * s * math.sin(vr * math.pi)
            nx = math.sin(ang)
            ny = math.cos(ang)
            row_o.append(Vector((x + nx * vert_bow, y + ny * vert_bow, z)))
            row_i.append(Vector((x - nx * thick, y - ny * thick, z)))
        outer_g.append(row_o)
        inner_g.append(row_i)
    b.add_open_grid_shell(outer_g, inner_g, "mat_lens", smooth=True)

    # Sleek sculpted top brow frame bar hugging the upper shield curve
    rim_o: list[list[Vector]] = []
    rim_i: list[list[Vector]] = []
    for r in range(3):
        vr = r / 2.0
        ro: list[Vector] = []
        ri: list[Vector] = []
        for c in range(n_c):
            ut = -1.0 + 2.0 * (c / (n_c - 1))
            ang = ut * (angle_span + 0.03)
            x = math.sin(ang) * (half_w + 0.002 * s)
            y = (y_front + 0.002 * s) - (1.0 - math.cos(ang)) * (wrap_back + 0.002 * s)
            z = (ey + 0.016 * s) - 0.003 * s * (ut * ut) + vr * 0.0065 * s
            nx, ny = math.sin(ang), math.cos(ang)
            arch = 0.0018 * s * math.sin(vr * math.pi)
            ro.append(Vector((x + nx * arch, y + ny * arch, z)))
            ri.append(Vector((x - nx * 0.0065 * s, y - ny * 0.0065 * s, z)))
        rim_o.append(ro)
        rim_i.append(ri)
    b.add_open_grid_shell(rim_o, rim_i, "mat_eyeglass_rim", smooth=True)

    # Smooth curved temple arms tucking cleanly above the ears
    for side in (-1.0, 1.0):
        p0 = from_godot(side * 0.068 * s, ey + 0.016 * s, ez + 0.042 * s)
        p1 = from_godot(side * 0.075 * s, ey + 0.013 * s, 0.002 * s)
        p2 = from_godot(side * 0.074 * s, ey - 0.002 * s, 0.032 * s)
        b.add_tube(p0, p1, 0.0042 * s, 0.0038 * s, "mat_eyeglass_rim", segs=10, smooth=True)
        b.add_tube(p1, p2, 0.0038 * s, 0.0032 * s, "mat_eyeglass_rim", segs=10, smooth=True)


def _interp_helmet_surface(
    spec_rings: list[tuple[float, ...]],
    t_idx: float,
    ang: float,
    s: float,
) -> tuple[Vector, Vector]:
    """Evaluate an exact point & outward normal on a helmet/cap loft given fractional ring index & azimuth ang."""
    n = len(spec_rings)
    t_c = max(0.0, min(float(n - 1), t_idx))
    i0 = min(n - 2, int(t_c))
    u = t_c - i0
    r0, r1 = spec_rings[i0], spec_rings[i0 + 1]
    gy = lerp(r0[0], r1[0], u)
    gz = lerp(r0[1], r1[1], u)
    rx = lerp(r0[2], r1[2], u)
    ryf = lerp(r0[3], r1[3], u)
    ryb = lerp(r0[4], r1[4], u)
    tx = math.radians(lerp(r0[5], r1[5], u)) if len(r0) > 5 else 0.0
    flute_v = lerp(r0[6], r1[6], u) if len(r0) > 7 else 0.0
    tp = lerp(r0[7], r1[7], u) if len(r0) > 7 else (lerp(r0[6], r1[6], u) if len(r0) == 7 else 0.0)

    ca, sa = math.cos(ang), math.sin(ang)
    ry = ryf if ca >= 0.0 else ryb
    flute = -flute_v * (math.sin(ang * 4.0) ** 2) * (0.4 + 0.6 * max(0.0, ca)) if flute_v != 0.0 else 0.0
    x_scale = 1.0
    if tp > 0.0 and ca < 0.0:
        x_scale = 1.0 - tp * ((-ca) ** 1.8)
    rot = Matrix.Rotation(tx, 3, "X")
    c = from_godot(0.0, gy * s, gz * s)
    local = Vector((sa * rx * x_scale * s, ca * (ry + flute) * s, 0.0))
    pt = c + (rot @ local)
    n_local = Vector((sa / max(1e-4, rx * x_scale), ca / max(1e-4, ry), 0.35 * (t_c / max(1.0, n - 1)))).normalized()
    return pt, (rot @ n_local).normalized()


def _add_surface_ribbon(
    b: RiderPartBuilder,
    spec_rings: list[tuple[float, ...]],
    t_samples: list[float],
    ang_center: float,
    ang_half_w: float,
    out_thick: float,
    mat_name: str,
    s: float,
    tilt_rot: Matrix | None = None,
    pivot: Vector | None = None,
    n_cols: int = 7,
) -> None:
    """Flush curved ribbon (racing stripe or aero vent slot) hugging a helmet/cap surface seamlessly."""
    # Subdivide t_samples densely so straight chords NEVER dip beneath the curved helmet dome!
    t0, t1 = t_samples[0], t_samples[-1]
    n_steps = max(14, int(abs(t1 - t0) * 4) + 1)
    dense_t = [lerp(t0, t1, i / (n_steps - 1)) for i in range(n_steps)]

    outer_g: list[list[Vector]] = []
    inner_g: list[list[Vector]] = []
    for r_i, t_val in enumerate(dense_t):
        vr = r_i / max(1, len(dense_t) - 1)
        end_fade = math.sin(vr * math.pi) ** 0.25
        w_here = ang_half_w * (0.55 + 0.45 * end_fade)
        row_o: list[Vector] = []
        row_i: list[Vector] = []
        for c in range(n_cols):
            ut = -1.0 + 2.0 * (c / (n_cols - 1))
            pt, n = _interp_helmet_surface(spec_rings, t_val, ang_center + ut * w_here, s)
            crown = math.cos(ut * math.pi * 0.46)
            p_o = pt + n * ((0.0012 + out_thick * (0.5 + 0.5 * crown)) * s)
            p_i = pt - n * (0.004 * s)
            if tilt_rot is not None and pivot is not None:
                p_o = pivot + (tilt_rot @ (p_o - pivot))
                p_i = pivot + (tilt_rot @ (p_i - pivot))
            row_o.append(p_o)
            row_i.append(p_i)
        outer_g.append(row_o)
        inner_g.append(row_i)
    b.add_open_grid_shell(outer_g, inner_g, mat_name, smooth=True)


def _add_human_headgear(b: RiderPartBuilder, spec: RiderSpec, s: float, tilt_z_deg: float = 0.0) -> None:
    if spec.helmet == "vented_road":
        tz = math.radians(tilt_z_deg)
        rz = Matrix.Rotation(tz, 3, "Y") if abs(tilt_z_deg) > 0.1 else None
        piv = from_godot(0.0, 0.135 * s, 0.0)

        # Silky smooth 28-segment sculpted modern pro-peloton road helmet dome (ZERO flat top!)
        spec_rings = [
            (0.094, -0.020, 0.085, 0.106, 0.098, 9.0, 0.000, 0.00),
            (0.106, -0.018, 0.093, 0.118, 0.114, 7.5, 0.002, 0.04),
            (0.124, -0.013, 0.097, 0.124, 0.128, 5.5, 0.004, 0.08),
            (0.144, -0.005, 0.095, 0.120, 0.135, 3.5, 0.005, 0.12),
            (0.164, 0.003, 0.087, 0.108, 0.130, 1.5, 0.004, 0.14),
            (0.181, 0.009, 0.071, 0.088, 0.108, 0.5, 0.003, 0.12),
            (0.194, 0.013, 0.046, 0.058, 0.072, 0.0, 0.001, 0.06),
            (0.201, 0.014, 0.020, 0.025, 0.032, 0.0, 0.000, 0.00),
        ]
        h_rings = [
            _sculpted_ring(
                from_godot(0.0, gy * s, gz * s),
                rx * s,
                ryf * s,
                ryb * s,
                segs=28,
                tilt_x=math.radians(tx),
                vent_flutes=flute * s,
                tail_pinch=tp,
            )
            for gy, gz, rx, ryf, ryb, tx, flute, tp in spec_rings
        ]
        pole_top = from_godot(0.0, 0.2035 * s, 0.014 * s)
        if rz is not None:
            h_rings = [[piv + (rz @ (p - piv)) for p in ring] for ring in h_rings]
            pole_top = piv + (rz @ (pole_top - piv))
        b.add_loft(h_rings, "mat_helmet", cap_start=True, cap_end=False, pole_end=pole_top, smooth=True)

        # Dark EPS lower rim trim peeking subtly beneath the outer shell
        eps_rings = [
            _sculpted_ring(from_godot(0.0, 0.088 * s, -0.018 * s), 0.082 * s, 0.101 * s, 0.094 * s, segs=28, tilt_x=math.radians(9.0)),
            _sculpted_ring(from_godot(0.0, 0.098 * s, -0.020 * s), 0.086 * s, 0.107 * s, 0.099 * s, segs=28, tilt_x=math.radians(9.0)),
        ]
        if rz is not None:
            eps_rings = [[piv + (rz @ (p - piv)) for p in ring] for ring in eps_rings]
        b.add_loft(eps_rings, "mat_helmet_dark", cap_start=True, cap_end=False, smooth=True)

        # Flush contoured center racing stripe wrapping front-to-back over the exact helmet dome!
        _add_surface_ribbon(b, spec_rings, [1.4, 2.5, 3.6, 4.7, 5.8, 6.7], 0.0, 0.095, 0.0024, "mat_jersey_secondary", s, rz, piv)
        _add_surface_ribbon(b, spec_rings, [6.7, 5.8, 4.7, 3.6, 2.4, 1.5], math.pi, 0.105, 0.0024, "mat_jersey_secondary", s, rz, piv)

        # Sleek elongated aerodynamic vent channels along the brow & crown (ZERO "eye dots"!)
        for side in (-1.0, 1.0):
            # Front-to-crown swept aero intake vent slot
            _add_surface_ribbon(
                b,
                spec_rings,
                [1.6, 2.3, 3.1, 3.9, 4.7],
                side * 0.42,
                0.085,
                0.0018,
                "mat_helmet_dark",
                s,
                rz,
                piv,
                n_cols=5,
            )
            # Side-rear exhaust vent slot (looks awesome from chase cam!)
            _add_surface_ribbon(
                b,
                spec_rings,
                [2.0, 2.8, 3.6, 4.4],
                side * 2.42,
                0.095,
                0.0018,
                "mat_helmet_dark",
                s,
                rz,
                piv,
                n_cols=5,
            )
            # Slender Y-straps hugging the cheeks and tucking cleanly under the jaw (zero chin poke-through!)
            s0 = from_godot(side * 0.077 * s, 0.095 * s, -0.020 * s)
            s1 = from_godot(side * 0.062 * s, 0.046 * s, -0.032 * s)
            s2 = from_godot(side * 0.026 * s, 0.008 * s, -0.036 * s)
            if rz is not None:
                s0 = piv + (rz @ (s0 - piv))
            b.add_tube(s0, s1, 0.0034 * s, 0.0032 * s, "mat_helmet_dark", segs=8, smooth=True)
            b.add_tube(s1, s2, 0.0032 * s, 0.0030 * s, "mat_helmet_dark", segs=8, smooth=True)

        # Sleek curved rear occipital retention cradle + circular micro-dial
        cradle_p = from_godot(0.0, 0.084 * s, 0.084 * s)
        b.add_ellipsoid(cradle_p, Vector((0.036 * s, 0.011 * s, 0.011 * s)), "mat_helmet_dark", segs=14, rings=7, smooth=True)
        b.add_tube(
            from_godot(0.0, 0.083 * s, 0.088 * s),
            from_godot(0.0, 0.083 * s, 0.097 * s),
            0.011 * s,
            0.010 * s,
            "mat_helmet_dark",
            segs=14,
            smooth=True,
        )

    elif spec.helmet == "aero_shell":
        # Ultra-sleek sculpted teardrop aero sprint helmet (zero flat top!)
        spec_rings = [
            (0.092, -0.018, 0.088, 0.110, 0.108, 9.0, 0.04),
            (0.108, -0.014, 0.096, 0.120, 0.130, 6.5, 0.10),
            (0.128, -0.004, 0.098, 0.123, 0.148, 4.0, 0.16),
            (0.150, 0.010, 0.093, 0.114, 0.160, 1.5, 0.22),
            (0.170, 0.022, 0.081, 0.096, 0.154, -1.0, 0.24),
            (0.186, 0.028, 0.060, 0.072, 0.128, -2.0, 0.20),
            (0.197, 0.030, 0.034, 0.042, 0.080, -1.5, 0.12),
            (0.203, 0.030, 0.014, 0.018, 0.034, 0.0, 0.04),
        ]
        h_rings = [
            _sculpted_ring(
                from_godot(0.0, gy * s, gz * s),
                rx * s,
                ryf * s,
                ryb * s,
                segs=28,
                tilt_x=math.radians(tx),
                tail_pinch=tp,
            )
            for gy, gz, rx, ryf, ryb, tx, tp in spec_rings
        ]
        b.add_loft(h_rings, "mat_helmet", cap_start=True, cap_end=False, pole_end=from_godot(0.0, 0.205 * s, 0.030 * s), smooth=True)
        # Flush continuous accent center stripe hugging front-to-Kamm-tail seamlessly!
        _add_surface_ribbon(b, spec_rings, [1.2, 2.3, 3.5, 4.6, 5.7, 6.7], 0.0, 0.10, 0.0024, "mat_jersey_accent", s)
        _add_surface_ribbon(b, spec_rings, [6.7, 5.6, 4.5, 3.4, 2.3, 1.4], math.pi, 0.11, 0.0024, "mat_jersey_accent", s)
        for side in (-1.0, 1.0):
            s0 = from_godot(side * 0.077 * s, 0.094 * s, -0.020 * s)
            s1 = from_godot(side * 0.062 * s, 0.046 * s, -0.032 * s)
            s2 = from_godot(side * 0.026 * s, 0.008 * s, -0.036 * s)
            b.add_tube(s0, s1, 0.0034 * s, 0.0032 * s, "mat_helmet_dark", segs=8, smooth=True)
            b.add_tube(s1, s2, 0.0032 * s, 0.0030 * s, "mat_helmet_dark", segs=8, smooth=True)

    elif spec.helmet == "casquette":
        # Smooth woven 6-panel classic cycling cap + true curved crescent peak!
        c_spec = [
            (0.100, -0.016, 0.084, 0.101, 0.096, 10.0),
            (0.120, -0.014, 0.087, 0.105, 0.102, 7.5),
            (0.142, -0.011, 0.086, 0.104, 0.102, 5.0),
            (0.164, -0.007, 0.079, 0.095, 0.094, 2.5),
            (0.183, -0.004, 0.064, 0.077, 0.077, 1.0),
            (0.197, -0.002, 0.041, 0.049, 0.049, 0.0),
            (0.205, -0.001, 0.018, 0.021, 0.021, 0.0),
        ]
        c_rings = [
            _sculpted_ring(from_godot(0.0, gy * s, gz * s), rx * s, ryf * s, ryb * s, segs=28, tilt_x=math.radians(tx))
            for gy, gz, rx, ryf, ryb, tx in c_spec
        ]
        b.add_loft(c_rings, "mat_helmet", cap_start=True, cap_end=False, pole_end=from_godot(0.0, 0.208 * s, -0.001 * s), smooth=True)
        # Cute little top fabric cap button
        b.add_ellipsoid(from_godot(0.0, 0.2085 * s, -0.001 * s), Vector((0.009 * s, 0.009 * s, 0.004 * s)), "mat_jersey_accent", segs=12, rings=6, smooth=True)
        # Flush continuous classic center woven ribbon stripes hugging the entire cap front-to-back!
        _add_surface_ribbon(b, c_spec, [0.8, 1.8, 2.8, 3.8, 4.8, 5.8], 0.0, 0.135, 0.0018, "mat_jersey_secondary", s)
        _add_surface_ribbon(b, c_spec, [5.8, 4.8, 3.8, 2.8, 1.8, 0.8], math.pi, 0.135, 0.0018, "mat_jersey_secondary", s)
        _add_surface_ribbon(b, c_spec, [0.8, 1.8, 2.8, 3.8, 4.8, 5.8], 0.0, 0.055, 0.0028, "mat_jersey_accent", s)
        _add_surface_ribbon(b, c_spec, [5.8, 4.8, 3.8, 2.8, 1.8, 0.8], math.pi, 0.055, 0.0028, "mat_jersey_accent", s)
        # True curved rounded crescent brim (no rectangular board!)
        _add_curved_cap_brim(
            b,
            y_base=0.106 * s,
            z_front_edge=-0.114 * s,
            half_w=0.075 * s,
            length=0.068 * s,
            pitch_deg=20.0,
            top_mat="mat_helmet",
            under_mat="mat_jersey_accent",
            s=s,
        )


def _add_human_hair(b: RiderPartBuilder, spec: RiderSpec, s: float) -> None:
    # Smooth sculpted nape/back hair volume hugging the occiput cleanly under the helmet
    b.add_ellipsoid(
        from_godot(0.0, 0.088 * s, 0.018 * s),
        Vector((0.077 * s, 0.076 * s, 0.064 * s)),
        "mat_hair",
        segs=20,
        rings=10,
        smooth=True,
    )
    if spec.hair_style == "braid":
        # Silky intertwined sculpted double-strand braid curving gracefully behind neck
        braid_pts = [
            (0.082, 0.084, 0.025),
            (0.066, 0.104, 0.024),
            (0.046, 0.122, 0.023),
            (0.024, 0.138, 0.022),
            (0.000, 0.152, 0.020),
            (-0.024, 0.165, 0.019),
            (-0.048, 0.176, 0.017),
            (-0.070, 0.186, 0.014),
            (-0.090, 0.195, 0.010),
        ]
        for i, (gy, gz, rad) in enumerate(braid_pts):
            x_zig = (0.0055 if i % 2 == 0 else -0.0055) * s
            rot_l = Matrix.Rotation(math.radians(24.0 if i % 2 == 0 else -24.0), 3, "Y")
            b.add_ellipsoid(
                from_godot(x_zig, gy * s, gz * s),
                Vector((rad * s * 1.05, rad * s * 0.90, rad * s * 1.28)),
                "mat_hair",
                segs=14,
                rings=8,
                rot=rot_l,
                smooth=True,
            )
        # Cute accent hair elastic & tapered tassel tip
        b.add_ellipsoid(
            from_godot(0.0, -0.074 * s, 0.188 * s),
            Vector((0.014 * s, 0.014 * s, 0.009 * s)),
            "mat_jersey_accent",
            segs=14,
            rings=7,
            smooth=True,
        )
        b.add_cone(
            from_godot(0.0, -0.080 * s, 0.191 * s),
            from_godot(0.0, -0.114 * s, 0.208 * s),
            0.012 * s,
            0.011 * s,
            "mat_hair",
            segs=12,
            smooth=True,
        )
    elif spec.hair_style == "high_bun":
        # Smooth sculpted rounded athletic bun + contoured accent scrunchie
        b.add_ellipsoid(
            from_godot(0.0, 0.094 * s, 0.114 * s),
            Vector((0.041 * s, 0.039 * s, 0.041 * s)),
            "mat_hair",
            segs=18,
            rings=10,
            smooth=True,
        )
        b.add_ellipsoid(
            from_godot(0.0, 0.094 * s, 0.089 * s),
            Vector((0.031 * s, 0.013 * s, 0.031 * s)),
            "mat_jersey_accent",
            segs=18,
            rings=8,
            smooth=True,
        )
    elif spec.hair_style == "short_beard":
        # Sculpted contoured full trimmed beard + smooth curved moustache wrapping the jawline (zero cubes!)
        beard_spec = [
            (-0.003, -0.056, 0.036, 0.044, 0.032, 0.25),
            (0.012, -0.052, 0.054, 0.062, 0.044, 0.15),
            (0.030, -0.046, 0.064, 0.068, 0.050, 0.08),
            (0.048, -0.036, 0.069, 0.064, 0.048, 0.04),
            (0.064, -0.022, 0.071, 0.050, 0.042, 0.00),
        ]
        b_rings = [
            _sculpted_ring(from_godot(0.0, gy * s, gz * s), rx * s, ryf * s, ryb * s, segs=22, jaw_taper=jt)
            for gy, gz, rx, ryf, ryb, jt in beard_spec
        ]
        b.add_loft(b_rings, "mat_hair", cap_start=False, cap_end=True, pole_start=from_godot(0.0, -0.009 * s, -0.058 * s), smooth=True)
        # Sculpted curved moustache arching smoothly above the lips
        for side in (-1.0, 1.0):
            p0 = from_godot(0.0, 0.048 * s, -0.106 * s)
            p1 = from_godot(side * 0.022 * s, 0.046 * s, -0.102 * s)
            p2 = from_godot(side * 0.038 * s, 0.036 * s, -0.088 * s)
            b.add_tube(p0, p1, 0.0095 * s, 0.0085 * s, "mat_hair", segs=10, smooth=True)
            b.add_tube(p1, p2, 0.0085 * s, 0.0065 * s, "mat_hair", segs=10, smooth=True)


def _add_sculpted_human_skull(b: RiderPartBuilder, spec: RiderSpec, s: float) -> None:
    """Unified smooth 28-segment sculpted human head loft: neck -> chin -> jaw -> cheekbones -> dome."""
    # (gy, gz, rx, ry_front, ry_back, jaw_taper, cheek_flare, brow_ridge)
    skull_spec = [
        (0.004, -0.042, 0.024, 0.032, 0.024, 0.35, 0.000, 0.000),   # bottom of rounded chin
        (0.015, -0.038, 0.044, 0.054, 0.040, 0.28, 0.000, 0.000),   # lower chin / jaw
        (0.032, -0.032, 0.058, 0.068, 0.052, 0.18, 0.002, 0.000),   # jawline
        (0.052, -0.026, 0.067, 0.077, 0.064, 0.10, 0.005, 0.000),   # mouth & lower cheeks
        (0.072, -0.022, 0.073, 0.082, 0.076, 0.04, 0.007, 0.000),   # cheekbones
        (0.094, -0.018, 0.076, 0.085, 0.086, 0.00, 0.003, 0.002),   # eyes & temples
        (0.116, -0.015, 0.077, 0.087, 0.093, 0.00, 0.000, 0.004),   # brow ridge
        (0.138, -0.010, 0.075, 0.084, 0.095, 0.00, 0.000, 0.001),   # forehead
        (0.160, -0.004, 0.068, 0.075, 0.088, 0.00, 0.000, 0.000),   # upper cranium
        (0.178, 0.000, 0.051, 0.056, 0.066, 0.00, 0.000, 0.000),    # crown taper
        (0.190, 0.002, 0.024, 0.026, 0.030, 0.00, 0.000, 0.000),    # top pole ring
    ]
    rings = [
        _sculpted_ring(
            from_godot(0.0, gy * s, gz * s),
            rx * s,
            ryf * s,
            ryb * s,
            segs=28,
            jaw_taper=jt,
            cheek_flare=cf * s,
            brow_ridge=br * s,
        )
        for gy, gz, rx, ryf, ryb, jt, cf, br in skull_spec
    ]
    b.add_loft(
        rings,
        "mat_skin",
        cap_start=False,
        cap_end=False,
        pole_start=from_godot(0.0, -0.001 * s, -0.044 * s),
        pole_end=from_godot(0.0, 0.194 * s, 0.002 * s),
        smooth=True,
    )
    # Sculpted organic nose loft (NO cube!)
    _add_curved_nose(
        b,
        [
            (0.090, -0.092, 0.009, 0.011),
            (0.078, -0.104, 0.0095, 0.012),
            (0.066, -0.116, 0.0115, 0.013),
            (0.059, -0.115, 0.009, 0.009),
        ],
        "mat_skin",
        s,
        segs=14,
    )
    # Subtle warm smile lip contour (tucked beneath Henrik's beard when bearded)
    if spec.hair_style != "short_beard":
        p_l = from_godot(-0.018 * s, 0.041 * s, -0.096 * s)
        p_c = from_godot(0.0, 0.038 * s, -0.101 * s)
        p_r = from_godot(0.018 * s, 0.041 * s, -0.096 * s)
        b.add_tube(p_l, p_c, 0.0038 * s, 0.0046 * s, "mat_lips", segs=10, smooth=True)
        b.add_tube(p_c, p_r, 0.0046 * s, 0.0038 * s, "mat_lips", segs=10, smooth=True)

    # Sculpted ears
    for side in (-1.0, 1.0):
        _add_sculpted_ear(b, side, (0.075, 0.082, -0.010), "mat_skin", s)


def _build_head_penguin(b: RiderPartBuilder, spec: RiderSpec, s: float) -> None:
    """Silky-smooth Emperor Penguin head: sculpted teardrop cranium, contoured golden cheeks, 2-part curved beak, ski goggles & jaunty cap."""
    # Unified smooth teardrop Emperor Penguin head loft
    p_spec = [
        (-0.004, -0.018, 0.054, 0.058, 0.052),
        (0.016, -0.020, 0.074, 0.080, 0.074),
        (0.044, -0.018, 0.085, 0.094, 0.088),
        (0.076, -0.014, 0.089, 0.098, 0.096),
        (0.108, -0.010, 0.086, 0.094, 0.096),
        (0.136, -0.006, 0.077, 0.084, 0.088),
        (0.160, -0.002, 0.060, 0.066, 0.070),
        (0.178, 0.000, 0.036, 0.040, 0.042),
        (0.188, 0.000, 0.015, 0.017, 0.018),
    ]
    p_rings = [
        _sculpted_ring(from_godot(0.0, gy * s, gz * s), rx * s, ryf * s, ryb * s, segs=28)
        for gy, gz, rx, ryf, ryb in p_spec
    ]
    b.add_loft(
        p_rings,
        "mat_penguin_black",
        cap_start=False,
        cap_end=False,
        pole_start=from_godot(0.0, -0.012 * s, -0.018 * s),
        pole_end=from_godot(0.0, 0.192 * s, 0.0),
        smooth=True,
    )

    # Helper to sample exact penguin head surface for flush contoured white throat & golden ear patches!
    def _peng_surf(gy_u: float, ang: float) -> tuple[Vector, Vector]:
        # Linear interpolate p_spec along gy_u
        idx = 0
        for i in range(len(p_spec) - 1):
            if p_spec[i][0] <= gy_u <= p_spec[i + 1][0]:
                idx = i
                break
        else:
            idx = len(p_spec) - 2
        s0, s1 = p_spec[idx], p_spec[idx + 1]
        u = max(0.0, min(1.0, (gy_u - s0[0]) / max(1e-5, s1[0] - s0[0])))
        gz = lerp(s0[1], s1[1], u)
        rx = lerp(s0[2], s1[2], u)
        ryf = lerp(s0[3], s1[3], u)
        ryb = lerp(s0[4], s1[4], u)
        ca, sa = math.cos(ang), math.sin(ang)
        ry = ryf if ca >= 0.0 else ryb
        c = from_godot(0.0, gy_u * s, gz * s)
        pt = c + Vector((sa * rx * s, ca * ry * s, 0.0))
        n = Vector((sa / max(1e-4, rx), ca / max(1e-4, ry), 0.0)).normalized()
        return pt, n

    # Smooth flush snow-white throat & chin bib hugging the lower front head seamlessly
    th_o: list[list[Vector]] = []
    th_i: list[list[Vector]] = []
    for r in range(8):
        vt = r / 7.0
        gy_u = lerp(-0.002, 0.068, vt)
        ro: list[Vector] = []
        ri: list[Vector] = []
        span = lerp(1.35, 0.85, vt)
        for c in range(17):
            ut = -1.0 + 2.0 * (c / 16.0)
            pt, n = _peng_surf(gy_u, ut * span)
            fade = math.sin(vt * math.pi * 0.92) * math.cos(ut * math.pi * 0.48)
            ro.append(pt + n * ((0.0012 + 0.0038 * fade) * s))
            ri.append(pt - n * (0.004 * s))
        th_o.append(ro)
        th_i.append(ri)
    b.add_open_grid_shell(th_o, th_i, "mat_penguin_white", smooth=True)

    # Flush contoured golden-amber Emperor ear/cheek patches (wrap cleanly along the cheeks — NO protruding lumps!)
    for side in (-1.0, 1.0):
        go_o: list[list[Vector]] = []
        go_i: list[list[Vector]] = []
        for r in range(8):
            vt = r / 7.0
            gy_u = lerp(0.018, 0.092, vt)
            ro = []
            ri = []
            # Teardrop angular width: narrower at bottom throat, fuller at upper cheek
            w_ang = 0.24 + 0.22 * math.sin(vt * math.pi)
            ang_c = side * lerp(0.88, 1.48, vt)
            for c in range(11):
                ut = -1.0 + 2.0 * (c / 10.0)
                pt, n = _peng_surf(gy_u, ang_c + ut * w_ang)
                bulge = math.sin(vt * math.pi) * math.cos(ut * math.pi * 0.48)
                ro.append(pt + n * ((0.0012 + 0.0045 * bulge) * s))
                ri.append(pt - n * (0.004 * s))
            go_o.append(ro)
            go_i.append(ri)
        b.add_open_grid_shell(go_o, go_i, "mat_penguin_gold", smooth=True)

    # Sculpted curved 2-part Emperor Penguin beak (glossy black upper culmen + bright orange lower mandible!)
    upper_beak = [
        (0.072, -0.094, 0.025, 0.014),
        (0.070, -0.122, 0.020, 0.013),
        (0.064, -0.152, 0.014, 0.011),
        (0.055, -0.180, 0.0085, 0.008),
        (0.046, -0.198, 0.0038, 0.0042),
    ]
    ub_rings = [
        _ring_xy(from_godot(0.0, gy * s, gz * s), rx * s, rz * s, rz * s * 0.5, segs=16, tilt_x=math.radians(82.0))
        for gy, gz, rx, rz in upper_beak
    ]
    b.add_loft(ub_rings, "mat_penguin_black", cap_start=True, cap_end=False, pole_end=from_godot(0.0, 0.042 * s, -0.205 * s), smooth=True)

    lower_beak = [
        (0.058, -0.094, 0.024, 0.014),
        (0.057, -0.122, 0.019, 0.0125),
        (0.053, -0.150, 0.0135, 0.010),
        (0.047, -0.176, 0.008, 0.007),
        (0.043, -0.194, 0.0032, 0.0035),
    ]
    lb_rings = [
        _ring_xy(from_godot(0.0, gy * s, gz * s), rx * s, rz * s * 0.6, rz * s, segs=16, tilt_x=math.radians(85.0))
        for gy, gz, rx, rz in lower_beak
    ]
    b.add_loft(lb_rings, "mat_penguin_beak", cap_start=True, cap_end=False, pole_end=from_godot(0.0, 0.041 * s, -0.201 * s), smooth=True)

    # Smooth curved alpine ski goggles + mirrored blue shield lens + snug wraparound strap
    ey = spec.eye[1]
    ez = spec.eye[2]
    b.add_arc_visor(ey + 0.012 * s, -ez + 0.005 * s, 0.080 * s, 0.050 * s, 0.045 * s, 0.016 * s, "mat_goggle_strap", segs=20, smooth=True)
    b.add_arc_visor(ey + 0.012 * s, -ez + 0.010 * s, 0.074 * s, 0.045 * s, 0.033 * s, 0.008 * s, "mat_goggle_lens", segs=20, smooth=True)
    b.add_loft(
        [
            _sculpted_ring(from_godot(0.0, ey + 0.000 * s, -0.011 * s), 0.091 * s, 0.096 * s, 0.100 * s, segs=28),
            _sculpted_ring(from_godot(0.0, ey + 0.012 * s, -0.011 * s), 0.093 * s, 0.098 * s, 0.102 * s, segs=28),
            _sculpted_ring(from_godot(0.0, ey + 0.024 * s, -0.011 * s), 0.091 * s, 0.096 * s, 0.100 * s, segs=28),
        ],
        "mat_goggle_strap",
        cap_start=False,
        cap_end=False,
        smooth=True,
    )

    # Jaunty smooth rounded cycling cap perched cleanly over the penguin's crown + curved crescent peak!
    cap_spec = [
        (0.144, -0.008, 0.081, 0.091, 0.093, 7.0),
        (0.162, -0.006, 0.077, 0.087, 0.089, 4.5),
        (0.180, -0.004, 0.066, 0.075, 0.077, 2.0),
        (0.195, -0.002, 0.045, 0.052, 0.053, 0.0),
        (0.204, -0.001, 0.020, 0.023, 0.024, 0.0),
    ]
    cap_rings = [
        _sculpted_ring(from_godot(0.0, gy * s, gz * s), rx * s, ryf * s, ryb * s, segs=26, tilt_x=math.radians(tx))
        for gy, gz, rx, ryf, ryb, tx in cap_spec
    ]
    b.add_loft(cap_rings, "mat_helmet", cap_start=True, cap_end=False, pole_end=from_godot(0.0, 0.207 * s, -0.001 * s), smooth=True)
    b.add_ellipsoid(from_godot(0.0, 0.2075 * s, -0.001 * s), Vector((0.0085 * s, 0.0085 * s, 0.004 * s)), "mat_jersey_accent", segs=12, rings=6, smooth=True)
    _add_surface_ribbon(b, cap_spec, [0.4, 1.4, 2.4, 3.4, 4.0], 0.0, 0.13, 0.0020, "mat_jersey_accent", s)
    _add_surface_ribbon(b, cap_spec, [4.0, 3.4, 2.4, 1.4, 0.4], math.pi, 0.13, 0.0020, "mat_jersey_accent", s)
    _add_curved_cap_brim(
        b,
        y_base=0.149 * s,
        z_front_edge=-0.095 * s,
        half_w=0.068 * s,
        length=0.058 * s,
        pitch_deg=22.0,
        top_mat="mat_jersey_accent",
        under_mat="mat_helmet",
        s=s,
    )


def _build_head_goblin(b: RiderPartBuilder, spec: RiderSpec, s: float) -> None:
    """Sculpted cheeky Goblin head: lean angular cheekbones, pointed chin, hooked nose, organic swept pointed ears & tilted road helmet."""
    g_spec = [
        (0.004, -0.052, 0.018, 0.026, 0.018, 0.45, 0.000, 0.000),  # mischievous pointed chin
        (0.018, -0.046, 0.036, 0.048, 0.034, 0.34, 0.002, 0.000),
        (0.038, -0.038, 0.052, 0.064, 0.048, 0.20, 0.006, 0.000),
        (0.060, -0.030, 0.064, 0.076, 0.062, 0.10, 0.011, 0.000),  # sharp high goblin cheekbones!
        (0.084, -0.022, 0.072, 0.082, 0.078, 0.02, 0.008, 0.004),
        (0.108, -0.016, 0.075, 0.084, 0.088, 0.00, 0.002, 0.007),  # expressive brow
        (0.134, -0.010, 0.074, 0.082, 0.092, 0.00, 0.000, 0.002),
        (0.160, -0.004, 0.064, 0.072, 0.084, 0.00, 0.000, 0.000),
        (0.180, 0.000, 0.042, 0.048, 0.056, 0.00, 0.000, 0.000),
        (0.190, 0.001, 0.018, 0.020, 0.024, 0.00, 0.000, 0.000),
    ]
    rings = [
        _sculpted_ring(
            from_godot(0.0, gy * s, gz * s),
            rx * s,
            ryf * s,
            ryb * s,
            segs=28,
            jaw_taper=jt,
            cheek_flare=cf * s,
            brow_ridge=br * s,
        )
        for gy, gz, rx, ryf, ryb, jt, cf, br in g_spec
    ]
    b.add_loft(
        rings,
        "mat_skin",
        cap_start=False,
        cap_end=False,
        pole_start=from_godot(0.0, -0.002 * s, -0.056 * s),
        pole_end=from_godot(0.0, 0.193 * s, 0.001 * s),
        smooth=True,
    )
    # Sculpted curved cheeky hooked Goblin nose
    _add_curved_nose(
        b,
        [
            (0.088, -0.092, 0.012, 0.014),
            (0.080, -0.116, 0.012, 0.013),
            (0.072, -0.140, 0.010, 0.011),
            (0.062, -0.156, 0.0065, 0.0075),
        ],
        "mat_skin",
        s,
        segs=14,
    )
    # Cheeky grin!
    p_l = from_godot(-0.022 * s, 0.047 * s, -0.097 * s)
    p_c = from_godot(0.0, 0.040 * s, -0.106 * s)
    p_r = from_godot(0.022 * s, 0.047 * s, -0.097 * s)
    b.add_tube(p_l, p_c, 0.0034 * s, 0.0040 * s, "mat_helmet_dark", segs=8, smooth=True)
    b.add_tube(p_c, p_r, 0.0040 * s, 0.0034 * s, "mat_helmet_dark", segs=8, smooth=True)

    # Signature organic sculpted swept-back pointed Goblin ears (iconic from chase & front cam!)
    for side in (-1.0, 1.0):
        _add_pointed_ear(
            b,
            side,
            [
                (0.064, 0.076, -0.012, 0.026, 0.013),
                (0.095, 0.084, 0.006, 0.024, 0.011),
                (0.132, 0.096, 0.028, 0.019, 0.0085),
                (0.168, 0.110, 0.048, 0.012, 0.006),
                (0.196, 0.122, 0.062, 0.005, 0.0035),
            ],
            "mat_skin",
            s,
            segs=14,
        )
    _add_human_hair(b, spec, s)
    _add_wraparound_glasses(b, spec, s)
    _add_human_headgear(b, spec, s, tilt_z_deg=6.0)


def _build_head_orc(b: RiderPartBuilder, spec: RiderSpec, s: float) -> None:
    """Unified sculpted heavy Orc skull: powerful rounded underbite jaw (NO box!), furrowed brow, curved ivory tusks & notched ears."""
    o_spec = [
        (0.002, -0.056, 0.044, 0.050, 0.036, 0.10, 0.006, 0.000),  # broad muscular underbite chin
        (0.018, -0.054, 0.068, 0.078, 0.056, 0.04, 0.012, 0.000),  # heavy rounded lower jaw!
        (0.038, -0.046, 0.076, 0.086, 0.068, 0.02, 0.014, 0.000),  # strong masseter jaw angle
        (0.060, -0.032, 0.078, 0.086, 0.076, 0.00, 0.010, 0.000),  # cheeks & upper lip
        (0.084, -0.022, 0.080, 0.088, 0.086, 0.00, 0.006, 0.004),  # cheekbones / eyes
        (0.108, -0.016, 0.084, 0.094, 0.094, 0.00, 0.002, 0.013),  # pronounced heavy Orc brow ridge!
        (0.132, -0.010, 0.082, 0.088, 0.098, 0.00, 0.000, 0.004),
        (0.158, -0.004, 0.075, 0.080, 0.094, 0.00, 0.000, 0.000),
        (0.180, 0.000, 0.056, 0.060, 0.070, 0.00, 0.000, 0.000),
        (0.194, 0.002, 0.024, 0.026, 0.030, 0.00, 0.000, 0.000),
    ]
    rings = [
        _sculpted_ring(
            from_godot(0.0, gy * s, gz * s),
            rx * s,
            ryf * s,
            ryb * s,
            segs=28,
            jaw_taper=jt,
            cheek_flare=cf * s,
            brow_ridge=br * s,
        )
        for gy, gz, rx, ryf, ryb, jt, cf, br in o_spec
    ]
    b.add_loft(
        rings,
        "mat_skin",
        cap_start=False,
        cap_end=False,
        pole_start=from_godot(0.0, -0.004 * s, -0.056 * s),
        pole_end=from_godot(0.0, 0.198 * s, 0.002 * s),
        smooth=True,
    )
    # Sculpted broad pug Orc nose (zero box!)
    _add_curved_nose(
        b,
        [
            (0.092, -0.098, 0.015, 0.013),
            (0.082, -0.114, 0.018, 0.015),
            (0.072, -0.123, 0.020, 0.014),
            (0.065, -0.120, 0.016, 0.010),
        ],
        "mat_skin",
        s,
        segs=14,
    )
    # Determined lower-jaw mouth crease
    b.add_tube(
        from_godot(-0.036 * s, 0.044 * s, -0.124 * s),
        from_godot(0.036 * s, 0.044 * s, -0.124 * s),
        0.0042 * s,
        0.0042 * s,
        "mat_helmet_dark",
        segs=10,
        smooth=True,
    )
    # Gracefully curved polished ivory lower tusks curving up & subtly inward from the mighty jaw!
    for side in (-1.0, 1.0):
        _add_curved_tusk(
            b,
            side,
            [
                (0.030, 0.034, -0.120, 0.010),
                (0.035, 0.048, -0.132, 0.0088),
                (0.037, 0.064, -0.138, 0.0068),
                (0.035, 0.078, -0.139, 0.0042),
                (0.032, 0.088, -0.136, 0.0020),
            ],
            "mat_ivory",
            s,
            segs=12,
        )
        # Sculpted thick swept Orc ears
        _add_pointed_ear(
            b,
            side,
            [
                (0.078, 0.082, -0.012, 0.024, 0.013),
                (0.104, 0.088, 0.004, 0.021, 0.011),
                (0.126, 0.096, 0.020, 0.014, 0.0075),
                (0.142, 0.104, 0.030, 0.006, 0.004),
            ],
            "mat_skin",
            s,
            segs=14,
        )
    _add_human_hair(b, spec, s)
    _add_wraparound_glasses(b, spec, s)
    _add_human_headgear(b, spec, s)


def _build_head_yeti(b: RiderPartBuilder, spec: RiderSpec, s: float) -> None:
    """Plush sculpted Snow-Yeti: layered fur cranium & flowing alpine beard, weathered slate face, cozy ribbed knit beanie & fluffy pom-pom."""
    # Smooth fluffy snow-fur cranium loft
    y_spec = [
        (0.020, -0.012, 0.082, 0.086, 0.086),
        (0.056, -0.012, 0.096, 0.102, 0.102),
        (0.096, -0.010, 0.100, 0.106, 0.106),
        (0.132, -0.006, 0.094, 0.100, 0.102),
        (0.164, -0.002, 0.076, 0.082, 0.084),
        (0.186, 0.000, 0.044, 0.048, 0.050),
    ]
    y_rings = [
        _sculpted_ring(from_godot(0.0, gy * s, gz * s), rx * s, ryf * s, ryb * s, segs=28)
        for gy, gz, rx, ryf, ryb in y_spec
    ]
    b.add_loft(
        y_rings,
        "mat_yeti_fur",
        cap_start=True,
        cap_end=False,
        pole_end=from_godot(0.0, 0.196 * s, 0.0),
        smooth=True,
    )

    # Sculpted weathered slate-blue alpine face peeking cleanly out of the snow fur
    b.add_ellipsoid(
        from_godot(0.0, 0.084 * s, -0.074 * s),
        Vector((0.068 * s, 0.044 * s, 0.054 * s)),
        "mat_skin",
        segs=22,
        rings=12,
        smooth=True,
    )
    # Friendly broad sculpted alpine nose (NO cube!)
    _add_curved_nose(
        b,
        [
            (0.086, -0.106, 0.014, 0.013),
            (0.076, -0.120, 0.017, 0.015),
            (0.068, -0.126, 0.016, 0.012),
            (0.063, -0.122, 0.012, 0.009),
        ],
        "mat_skin",
        s,
        segs=14,
    )

    # Lush sculpted contoured snow-white Yeti beard loft wrapping cheeks down to full rounded beard tip!
    beard_spec = [
        (-0.022, -0.064, 0.036, 0.036, 0.032, 0.25),
        (-0.004, -0.066, 0.062, 0.058, 0.048, 0.12),
        (0.018, -0.064, 0.082, 0.070, 0.058, 0.05),
        (0.042, -0.056, 0.092, 0.072, 0.060, 0.02),
        (0.062, -0.042, 0.090, 0.062, 0.054, 0.00),
    ]
    b_rings = [
        _sculpted_ring(from_godot(0.0, gy * s, gz * s), rx * s, ryf * s, ryb * s, segs=24, jaw_taper=jt)
        for gy, gz, rx, ryf, ryb, jt in beard_spec
    ]
    b.add_loft(
        b_rings,
        "mat_yeti_fur",
        cap_start=False,
        cap_end=True,
        pole_start=from_godot(0.0, -0.030 * s, -0.062 * s),
        smooth=True,
    )
    # Fluffy snow-white moustache & layered cheek fur tufts
    for side in (-1.0, 1.0):
        b.add_ellipsoid(
            from_godot(side * 0.026 * s, 0.052 * s, -0.106 * s),
            Vector((0.030 * s, 0.016 * s, 0.015 * s)),
            "mat_yeti_fur",
            segs=14,
            rings=8,
            rot=Matrix.Rotation(side * math.radians(-18.0), 3, "Y"),
            smooth=True,
        )
        b.add_ellipsoid(
            from_godot(side * 0.078 * s, 0.066 * s, -0.034 * s),
            Vector((0.030 * s, 0.044 * s, 0.044 * s)),
            "mat_yeti_fur",
            segs=16,
            rings=9,
            smooth=True,
        )

    _add_wraparound_glasses(b, spec, s)

    # Cozy ribbed knitted alpine beanie with thick rolled cuff, clean cream stripe & fluffy multi-tuft pom-pom!
    cuff_spec = [
        (0.110, -0.012, 0.102, 0.110, 0.110, 6.0),
        (0.120, -0.011, 0.110, 0.118, 0.118, 5.5),
        (0.136, -0.009, 0.111, 0.119, 0.119, 4.5),
        (0.150, -0.007, 0.104, 0.111, 0.112, 3.5),
    ]
    cuff_rings = [
        _sculpted_ring(from_godot(0.0, gy * s, gz * s), rx * s, ryf * s, ryb * s, segs=28, tilt_x=math.radians(tx))
        for gy, gz, rx, ryf, ryb, tx in cuff_spec
    ]
    b.add_loft(cuff_rings, "mat_helmet", cap_start=True, cap_end=True, smooth=True)

    dome_spec = [
        (0.146, -0.007, 0.100, 0.108, 0.110, 3.5, "mat_jersey_secondary"),
        (0.164, -0.003, 0.098, 0.106, 0.108, 2.5, "mat_helmet"),
        (0.186, 0.003, 0.091, 0.098, 0.102, 1.5, "mat_helmet"),
        (0.208, 0.010, 0.078, 0.084, 0.090, 0.5, "mat_helmet"),
        (0.228, 0.016, 0.056, 0.060, 0.066, 0.0, "mat_helmet"),
        (0.242, 0.021, 0.026, 0.028, 0.032, 0.0, "mat_helmet"),
    ]
    dome_rings = [
        _sculpted_ring(from_godot(0.0, gy * s, gz * s), rx * s, ryf * s, ryb * s, segs=28, tilt_x=math.radians(tx))
        for gy, gz, rx, ryf, ryb, tx, _ in dome_spec
    ]
    dome_mats = [dome_spec[i][6] for i in range(len(dome_spec) - 1)]
    b.add_loft(dome_rings, dome_mats, cap_start=False, cap_end=False, pole_end=from_godot(0.0, 0.247 * s, 0.023 * s), smooth=True)

    # Fluffy sculpted multi-tuft snow-white pom-pom on top of the beanie!
    pom_c = from_godot(0.0, 0.260 * s, 0.028 * s)
    b.add_ellipsoid(pom_c, Vector((0.034 * s, 0.034 * s, 0.034 * s)), "mat_jersey_secondary", segs=18, rings=10, smooth=True)
    for k in range(6):
        a = k * (math.pi / 3.0)
        off = Vector((math.cos(a) * 0.017 * s, math.sin(a) * 0.017 * s, (0.008 if k % 2 == 0 else -0.006) * s))
        b.add_ellipsoid(pom_c + off, Vector((0.021 * s, 0.021 * s, 0.021 * s)), "mat_jersey_secondary", segs=12, rings=7, smooth=True)


def _build_head_cyber(b: RiderPartBuilder, spec: RiderSpec, s: float) -> None:
    """Ultra-sleek wind-tunnel teardrop enclosed TT helmet with flush contoured panoramic cyan visor & swept coral dorsal fin."""
    # (gy, gz, rx, ry_front, ry_back, tail_pinch)
    c_spec = [
        (0.012, -0.024, 0.056, 0.072, 0.060, 0.04),
        (0.030, -0.028, 0.076, 0.100, 0.078, 0.06),
        (0.054, -0.030, 0.090, 0.118, 0.096, 0.08),
        (0.082, -0.026, 0.098, 0.128, 0.118, 0.12),
        (0.112, -0.016, 0.100, 0.129, 0.144, 0.18),
        (0.142, 0.000, 0.096, 0.120, 0.172, 0.24),
        (0.168, 0.018, 0.084, 0.102, 0.190, 0.28),
        (0.188, 0.032, 0.064, 0.078, 0.178, 0.28),
        (0.201, 0.040, 0.038, 0.048, 0.132, 0.22),
        (0.208, 0.044, 0.016, 0.020, 0.060, 0.12),
    ]
    c_rings = [
        _sculpted_ring(from_godot(0.0, gy * s, gz * s), rx * s, ryf * s, ryb * s, segs=32, tail_pinch=tp)
        for gy, gz, rx, ryf, ryb, tp in c_spec
    ]
    b.add_loft(
        c_rings,
        "mat_helmet",
        cap_start=False,
        cap_end=False,
        pole_start=from_godot(0.0, 0.006 * s, -0.022 * s),
        pole_end=from_godot(0.0, 0.211 * s, 0.045 * s),
        smooth=True,
    )

    # Exact surface evaluator on the Cyber TT helmet so the glowing cyan visor wraps 100% FLUSH!
    def _cyber_surf(gy_u: float, ang: float) -> tuple[Vector, Vector]:
        idx = 0
        for i in range(len(c_spec) - 1):
            if c_spec[i][0] <= gy_u <= c_spec[i + 1][0]:
                idx = i
                break
        else:
            idx = len(c_spec) - 2
        s0, s1 = c_spec[idx], c_spec[idx + 1]
        u = max(0.0, min(1.0, (gy_u - s0[0]) / max(1e-5, s1[0] - s0[0])))
        gz = lerp(s0[1], s1[1], u)
        rx = lerp(s0[2], s1[2], u)
        ryf = lerp(s0[3], s1[3], u)
        ryb = lerp(s0[4], s1[4], u)
        ca, sa = math.cos(ang), math.sin(ang)
        ry = ryf if ca >= 0.0 else ryb
        c = from_godot(0.0, gy_u * s, gz * s)
        pt = c + Vector((sa * rx * s, ca * ry * s, 0.0))
        n = Vector((sa / max(1e-4, rx), ca / max(1e-4, ry), 0.0)).normalized()
        return pt, n

    # Flush contoured panoramic glowing-cyan visor band wrapping seamlessly around front 155 degrees!
    vis_o: list[list[Vector]] = []
    vis_i: list[list[Vector]] = []
    n_r = 7
    n_c = 25
    for r in range(n_r):
        vr = r / (n_r - 1)
        ro: list[Vector] = []
        ri: list[Vector] = []
        for c in range(n_c):
            ut = -1.0 + 2.0 * (c / (n_c - 1))
            ang = ut * 1.38
            # Sleek futuristic angular dip on cheekbones & slight center nose peak
            nose_lift = 0.008 * math.exp(-((ut * 4.5) ** 2))
            wing_taper = 0.012 * (ut * ut)
            gy_bot = 0.068 + nose_lift + wing_taper * 0.6
            gy_top = 0.128 - wing_taper * 0.45
            gy_u = lerp(gy_bot, gy_top, vr)
            pt, n = _cyber_surf(gy_u, ang)
            # Taper flush at outer wingtips
            edge = max(0.0, min(1.0, (1.0 - abs(ut)) / 0.12))
            edge_s = edge * edge * (3.0 - 2.0 * edge)
            out_off = (0.0012 + 0.0042 * edge_s) * s
            ro.append(pt + n * out_off)
            ri.append(pt - n * (0.004 * s))
        vis_o.append(ro)
        vis_i.append(ri)
    b.add_open_grid_shell(vis_o, vis_i, "mat_cyber_visor", smooth=True)

    # Flush contoured dark chin intake vent hugging the lower fairing
    ch_o: list[list[Vector]] = []
    ch_i: list[list[Vector]] = []
    for r in range(4):
        vr = r / 3.0
        gy_u = lerp(0.024, 0.044, vr)
        ro = []
        ri = []
        for c in range(9):
            ut = -1.0 + 2.0 * (c / 8.0)
            pt, n = _cyber_surf(gy_u, ut * 0.42)
            ro.append(pt + n * (0.0028 * s))
            ri.append(pt - n * (0.004 * s))
        ch_o.append(ro)
        ch_i.append(ri)
    b.add_open_grid_shell(ch_o, ch_i, "mat_helmet_dark", smooth=True)

    # Sleek sculpted airfoil coral aero dorsal fin curving smoothly along crown to Kamm-tail!
    fin_stations = [
        (0.168, -0.095, 0.003, 0.003),
        (0.196, -0.050, 0.005, 0.011),
        (0.212, 0.015, 0.006, 0.016),
        (0.216, 0.090, 0.0055, 0.018),
        (0.206, 0.165, 0.0045, 0.014),
        (0.184, 0.218, 0.0025, 0.006),
    ]
    fin_rings = []
    for gy, gz, rx, h in fin_stations:
        c = from_godot(0.0, gy * s, gz * s)
        ring = []
        for k in range(10):
            ang = (2.0 * math.pi * k) / 10
            # Airfoil-like teardrop vertical blade cross-section
            ring.append(c + Vector((math.cos(ang) * rx * s, 0.0, math.sin(ang) * h * s)))
        fin_rings.append(ring)
    b.add_loft(fin_rings, "mat_jersey_accent", cap_start=True, cap_end=True, smooth=True)


def build_head(spec: RiderSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    b = RiderPartBuilder("head", mats)
    s = spec.head / 1.08

    if spec.species == "penguin":
        _build_head_penguin(b, spec, s)
    elif spec.species == "goblin":
        _build_head_goblin(b, spec, s)
    elif spec.species == "orc":
        _build_head_orc(b, spec, s)
    elif spec.species == "yeti":
        _build_head_yeti(b, spec, s)
    elif spec.species == "cyber":
        _build_head_cyber(b, spec, s)
    else:
        _add_sculpted_human_skull(b, spec, s)
        _add_human_hair(b, spec, s)
        _add_wraparound_glasses(b, spec, s)
        _add_human_headgear(b, spec, s)

    return b.finish(col)


def build_upper_arm(spec: RiderSpec, is_right: bool, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    name = "upper_arm_r" if is_right else "upper_arm_l"
    b = RiderPartBuilder(name, mats)
    bare = _bare_limb_mat(spec)
    keys = [
        (0.00, (0.053, 0.055, 0.000)),
        (0.18, (0.052, 0.054, 0.001)),
        (0.38, (0.049, 0.051, 0.003)),
        (0.58, (0.044, 0.046, 0.002)),
        (0.80, (0.040, 0.042, 0.000)),
        (1.00, (0.038, 0.040, 0.000)),
    ]
    if spec.species == "cyber":
        stations = [
            (0.00, "mat_jersey_primary", 0.003),
            (0.24, "mat_jersey_primary", 0.003),
            (0.45, "mat_jersey_primary", 0.003),
            (0.55, "mat_jersey_secondary", 0.0035),
            (0.64, "mat_jersey_primary", 0.0025),
            (0.84, "mat_jersey_primary", 0.0025),
            (1.01, "mat_jersey_primary", 0.0025),
        ]
        elbow_mat = "mat_jersey_primary"
    else:
        stations = [
            (0.00, "mat_jersey_primary", 0.003),
            (0.18, "mat_jersey_primary", 0.003),
            (0.38, "mat_jersey_primary", 0.003),
            (0.51, "mat_jersey_accent", 0.0035),
            (0.58, bare, 0.0012),
            (0.62, bare, 0.000),
            (0.78, bare, 0.000),
            (0.92, bare, 0.000),
            (1.01, bare, 0.000),
        ]
        elbow_mat = bare
    rings, row_mats, vs = _limb_rings(spec.upper_arm, keys, stations, spec.arm_girth, segs=20)
    b.add_loft(rings, row_mats, cap_start=True, cap_end=True, uv_vs=vs, smooth=True)
    # Rounded shoulder dome so the upper sleeve blends organically into the deltoid
    b.add_ellipsoid(
        from_godot(0.0, 0.0, 0.0),
        Vector((0.054 * spec.arm_girth + 0.002, 0.056 * spec.arm_girth + 0.002, 0.054)),
        "mat_jersey_primary",
        segs=18,
        rings=10,
        smooth=True,
    )
    b.add_ellipsoid(
        from_godot(0.0, -spec.upper_arm, 0.0),
        Vector((0.039 * spec.arm_girth, 0.041 * spec.arm_girth, 0.039)),
        elbow_mat,
        segs=18,
        rings=10,
        smooth=True,
    )
    return b.finish(col)


def build_forearm(spec: RiderSpec, is_right: bool, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    name = "forearm_r" if is_right else "forearm_l"
    b = RiderPartBuilder(name, mats)
    bare = "mat_jersey_primary" if spec.species == "cyber" else _bare_limb_mat(spec)
    keys = [
        (0.00, (0.039, 0.041, 0.000)),
        (0.20, (0.042, 0.044, 0.002)),
        (0.42, (0.038, 0.039, 0.002)),
        (0.72, (0.031, 0.032, 0.000)),
        (1.00, (0.027, 0.026, 0.000)),
    ]
    if spec.species == "cyber":
        stations = [
            (0.00, "mat_jersey_primary", 0.002),
            (0.22, "mat_jersey_primary", 0.002),
            (0.50, "mat_jersey_primary", 0.002),
            (0.74, "mat_jersey_primary", 0.002),
            (0.86, "mat_jersey_secondary", 0.0025),
            (1.02, "mat_bibs", 0.002),
        ]
    else:
        stations = [
            (0.00, bare, 0.0),
            (0.18, bare, 0.0),
            (0.40, bare, 0.0),
            (0.68, bare, 0.0),
            (0.88, bare, 0.0),
            (1.02, bare, 0.0),
        ]
    rings, row_mats, vs = _limb_rings(spec.forearm, keys, stations, spec.arm_girth, segs=18)
    b.add_loft(rings, row_mats, cap_start=True, cap_end=True, uv_vs=vs, smooth=True)
    # Smooth rounded elbow cap blended seamlessly onto forearm top
    b.add_ellipsoid(
        from_godot(0.0, 0.0, 0.0),
        Vector((0.038 * spec.arm_girth, 0.040 * spec.arm_girth, 0.038)),
        bare,
        segs=18,
        rings=9,
        smooth=True,
    )
    return b.finish(col)


def build_hand(spec: RiderSpec, is_right: bool, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    name = "hand_r" if is_right else "hand_l"
    side = 1.0 if is_right else -1.0
    hs = spec.hand
    b = RiderPartBuilder(name, mats)
    finger_mat = _bare_limb_mat(spec)
    if spec.species == "penguin":
        # Sleek smooth paddle-shaped black penguin flipper gripping the hood
        b.add_ellipsoid(
            from_godot(0.0, -0.022 * hs, -0.070 * hs),
            Vector((0.038 * hs, 0.068 * hs, 0.019 * hs)),
            "mat_penguin_black",
            segs=16,
            rings=9,
            smooth=True,
        )
        b.add_ellipsoid(
            from_godot(0.0, -0.044 * hs, -0.114 * hs),
            Vector((0.030 * hs, 0.026 * hs, 0.022 * hs)),
            "mat_penguin_black",
            segs=14,
            rings=8,
            smooth=True,
        )
    else:
        # Smooth contoured cycling glove palm loft (no blocky stacked cubes!)
        glove_stations = [
            (0.002 * hs, -0.002 * hs, 0.028 * hs, 0.020 * hs, "mat_bibs"),
            (-0.028 * hs, -0.008 * hs, 0.034 * hs, 0.019 * hs, "mat_bibs"),
            (-0.064 * hs, -0.014 * hs, 0.036 * hs, 0.018 * hs, "mat_bibs"),
            (-0.082 * hs, -0.019 * hs, 0.034 * hs, 0.016 * hs, finger_mat),
            (-0.106 * hs, -0.028 * hs, 0.031 * hs, 0.015 * hs, finger_mat),
            (-0.120 * hs, -0.052 * hs, 0.027 * hs, 0.016 * hs, finger_mat),
        ]
        rings = []
        row_mats = []
        for gz, gy, rx, ry in [(s[0], s[1], s[2], s[3]) for s in glove_stations]:
            ring = []
            for k in range(14):
                ang = (2.0 * math.pi * k) / 14
                ring.append(from_godot(math.cos(ang) * rx, gy + math.sin(ang) * ry, gz))
            rings.append(ring)
        row_mats = [glove_stations[i][4] for i in range(len(glove_stations) - 1)]
        b.add_loft(rings, row_mats, cap_start=True, cap_end=True, smooth=True)
        # Curled thumb wrapping cleanly around the hood
        p0 = from_godot(-side * 0.028 * hs, -0.010 * hs, -0.030 * hs)
        p1 = from_godot(-side * 0.042 * hs, -0.022 * hs, -0.066 * hs)
        p2 = from_godot(-side * 0.038 * hs, -0.034 * hs, -0.098 * hs)
        b.add_tube(p0, p1, 0.013 * hs, 0.012 * hs, "mat_bibs", segs=10, smooth=True)
        b.add_tube(p1, p2, 0.012 * hs, 0.010 * hs, finger_mat, segs=10, smooth=True)
        b.add_ellipsoid(p2, Vector((0.010 * hs, 0.010 * hs, 0.010 * hs)), finger_mat, segs=10, rings=6, smooth=True)
    return b.finish(col)


def build_thigh(spec: RiderSpec, is_right: bool, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    name = "thigh_r" if is_right else "thigh_l"
    b = RiderPartBuilder(name, mats)
    bare = _bare_limb_mat(spec)
    keys = [
        (0.00, (0.079, 0.086, 0.004)),
        (0.18, (0.079, 0.086, 0.003)),
        (0.38, (0.075, 0.082, 0.002)),
        (0.58, (0.067, 0.072, 0.000)),
        (0.76, (0.059, 0.062, -0.001)),
        (0.90, (0.053, 0.056, -0.002)),
        (1.00, (0.051, 0.053, 0.000)),
    ]
    stations = [
        (0.00, "mat_bibs", 0.0025),
        (0.16, "mat_bibs", 0.0025),
        (0.36, "mat_bibs", 0.0025),
        (0.54, "mat_bibs", 0.0025),
        (0.58, "mat_jersey_accent", 0.003),
        (0.64, bare, 0.001),
        (0.68, bare, 0.000),
        (0.80, bare, 0.000),
        (0.92, bare, 0.000),
        (1.01, bare, 0.000),
    ]
    rings, row_mats, vs = _limb_rings(spec.thigh, keys, stations, spec.leg_girth, segs=22)
    b.add_loft(rings, row_mats, cap_start=True, cap_end=True, uv_vs=vs, smooth=True)
    b.add_ellipsoid(
        from_godot(0.0, 0.0, 0.0),
        Vector((0.080 * spec.leg_girth + 0.002, 0.086 * spec.leg_girth + 0.002, 0.080)),
        "mat_bibs",
        segs=18,
        rings=10,
        smooth=True,
    )
    b.add_ellipsoid(
        from_godot(0.0, -spec.thigh, 0.0),
        Vector((0.051 * spec.leg_girth, 0.053 * spec.leg_girth, 0.051)),
        bare,
        segs=18,
        rings=10,
        smooth=True,
    )
    return b.finish(col)


def build_shin(spec: RiderSpec, is_right: bool, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    name = "shin_r" if is_right else "shin_l"
    b = RiderPartBuilder(name, mats)
    bare = _bare_limb_mat(spec)
    sock_mat = "mat_penguin_black" if spec.species == "penguin" else "mat_socks"
    keys = [
        (0.00, (0.051, 0.053, 0.000)),
        (0.14, (0.053, 0.057, 0.006)),
        (0.28, (0.056, 0.061, 0.012)),
        (0.44, (0.050, 0.054, 0.008)),
        (0.60, (0.043, 0.046, 0.003)),
        (0.78, (0.037, 0.040, 0.001)),
        (0.92, (0.035, 0.039, 0.000)),
        (1.00, (0.036, 0.040, 0.000)),
    ]
    stations = [
        (0.00, bare, 0.000),
        (0.14, bare, 0.000),
        (0.28, bare, 0.000),
        (0.46, bare, 0.000),
        (0.51, bare, 0.0008),
        (0.53, sock_mat, 0.0018),
        (0.66, sock_mat, 0.0018),
        (0.84, sock_mat, 0.0018),
        (1.03, sock_mat, 0.0018),
    ]
    rings, row_mats, vs = _limb_rings(spec.shin, keys, stations, spec.leg_girth, segs=20)
    b.add_loft(rings, row_mats, cap_start=True, cap_end=True, uv_vs=vs, smooth=True)
    # Smooth knee cap seamlessly closing the top of the shin
    b.add_ellipsoid(
        from_godot(0.0, 0.0, 0.0),
        Vector((0.050 * spec.leg_girth, 0.052 * spec.leg_girth, 0.050)),
        bare,
        segs=18,
        rings=9,
        smooth=True,
    )
    return b.finish(col)


def build_foot(spec: RiderSpec, is_right: bool, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> bpy.types.Object:
    name = "foot_r" if is_right else "foot_l"
    side = 1.0 if is_right else -1.0
    fs = spec.foot
    b = RiderPartBuilder(name, mats)
    if spec.species == "penguin":
        # Smooth bright-orange webbed penguin foot clipped onto pedal
        b.add_box(from_godot(0.0, 0.006 * fs, 0.0), Vector((0.046 * fs, 0.056 * fs, 0.012 * fs)), "mat_sole")
        b.add_ellipsoid(
            from_godot(0.0, 0.024 * fs, 0.010 * fs),
            Vector((0.062 * fs, 0.118 * fs, 0.016 * fs)),
            "mat_shoes",
            segs=16,
            rings=8,
            smooth=True,
        )
        for tx, tz in ((-0.042, -0.098), (0.0, -0.114), (0.042, -0.098)):
            p_tip = from_godot(tx * fs, 0.023 * fs, tz * fs)
            b.add_tube(
                from_godot(tx * 0.45 * fs, 0.028 * fs, 0.045 * fs),
                p_tip,
                0.019 * fs,
                0.013 * fs,
                "mat_shoes",
                segs=12,
                smooth=True,
            )
            b.add_ellipsoid(p_tip, Vector((0.013 * fs, 0.014 * fs, 0.012 * fs)), "mat_shoes", segs=10, rings=6, smooth=True)
        ank = from_godot(*spec.ankle)
        b.add_ellipsoid(ank, Vector((0.040 * spec.leg_girth, 0.042 * spec.leg_girth, 0.040)), "mat_penguin_black", segs=14, rings=8, smooth=True)
        return b.finish(col)

    # Smooth carbon sole & cleat
    sole_stations = [
        (0.168 * fs, 0.018 * fs, 0.036 * fs, 0.008 * fs),
        (0.105 * fs, 0.018 * fs, 0.042 * fs, 0.009 * fs),
        (0.015 * fs, 0.018 * fs, 0.045 * fs, 0.009 * fs),
        (-0.062 * fs, 0.019 * fs, 0.040 * fs, 0.008 * fs),
        (-0.096 * fs, 0.021 * fs, 0.024 * fs, 0.006 * fs),
    ]
    sole_rings = []
    for gz, gy, rx, rz in sole_stations:
        ring = []
        for k in range(14):
            ang = (2.0 * math.pi * k) / 14
            ring.append(from_godot(math.cos(ang) * rx, gy + math.sin(ang) * rz, gz))
        sole_rings.append(ring)
    b.add_loft(sole_rings, "mat_sole", cap_start=True, cap_end=True, smooth=True)
    b.add_box(from_godot(0.0, 0.006 * fs, 0.0), Vector((0.046 * fs, 0.056 * fs, 0.012 * fs)), "mat_sole")

    # Smooth sculpted aerodynamic cycling shoe upper
    shoe_stations = [
        (0.172 * fs, 0.052 * fs, 0.033 * fs, 0.036 * fs),
        (0.150 * fs, 0.060 * fs, 0.040 * fs, 0.044 * fs),
        (0.105 * fs, 0.068 * fs, 0.045 * fs, 0.049 * fs),
        (0.048 * fs, 0.056 * fs, 0.047 * fs, 0.040 * fs),
        (-0.010 * fs, 0.045 * fs, 0.046 * fs, 0.031 * fs),
        (-0.060 * fs, 0.036 * fs, 0.040 * fs, 0.022 * fs),
        (-0.094 * fs, 0.028 * fs, 0.025 * fs, 0.013 * fs),
    ]
    rings = []
    for gz, gy, rx, rz in shoe_stations:
        ring = []
        for k in range(16):
            ang = (2.0 * math.pi * k) / 16
            # Slightly flatter underside against the carbon sole
            s = math.sin(ang)
            dy = s * rz * (0.65 if s < 0.0 else 1.0)
            ring.append(from_godot(math.cos(ang) * rx, gy + dy, gz))
        rings.append(ring)
    b.add_loft(rings, "mat_shoes", cap_start=True, cap_end=True, smooth=True)

    # Smooth molded heel cup & contoured forefoot accent strap
    b.add_ellipsoid(
        from_godot(0.0, 0.048 * fs, 0.160 * fs),
        Vector((0.036 * fs, 0.018 * fs, 0.028 * fs)),
        "mat_sole",
        segs=14,
        rings=7,
        smooth=True,
    )
    b.add_ellipsoid(
        from_godot(0.0, 0.064 * fs, 0.048 * fs),
        Vector((0.047 * fs, 0.015 * fs, 0.024 * fs)),
        "mat_jersey_secondary",
        segs=14,
        rings=7,
        smooth=True,
    )
    # Dual BOA dials on outer side
    for bz, by in ((0.082, 0.072), (0.042, 0.062)):
        b.add_tube(
            from_godot(side * 0.042 * fs, by * fs, bz * fs),
            from_godot(side * 0.050 * fs, by * fs, bz * fs),
            0.009 * fs,
            0.009 * fs,
            "mat_sole",
            segs=12,
            smooth=True,
        )
    ank = from_godot(*spec.ankle)
    b.add_ellipsoid(ank, Vector((0.038 * spec.leg_girth, 0.040 * spec.leg_girth, 0.038)), "mat_socks", segs=14, rings=8, smooth=True)
    return b.finish(col)


def build_rider(spec: RiderSpec, mats: dict[str, bpy.types.Material], col: bpy.types.Collection) -> list[bpy.types.Object]:
    return [
        build_pelvis(spec, mats, col),
        build_torso(spec, mats, col),
        build_head(spec, mats, col),
        build_upper_arm(spec, False, mats, col),
        build_upper_arm(spec, True, mats, col),
        build_forearm(spec, False, mats, col),
        build_forearm(spec, True, mats, col),
        build_hand(spec, False, mats, col),
        build_hand(spec, True, mats, col),
        build_thigh(spec, False, mats, col),
        build_thigh(spec, True, mats, col),
        build_shin(spec, False, mats, col),
        build_shin(spec, True, mats, col),
        build_foot(spec, False, mats, col),
        build_foot(spec, True, mats, col),
    ]


# ---------------------------------------------------------------------------
# Seated Cycling IK & Reference-Frame Fit
# ---------------------------------------------------------------------------


def _two_bone(root: Vector, target: Vector, upper: float, lower: float, pole: Vector) -> tuple[Vector, Vector]:
    to_t = target - root
    min_d = abs(upper - lower) + 1e-4
    max_d = upper + lower - 1e-5
    dist = max(min_d, min(max_d, to_t.length))
    d = to_t.normalized() if to_t.length > 1e-6 else Vector((0, -1, 0))
    out = pole - d * pole.dot(d)
    out = out.normalized() if out.length > 1e-6 else Vector((0, 0, -1))
    along = (upper * upper + dist * dist - lower * lower) / (2.0 * dist)
    across = math.sqrt(max(0.0, upper * upper - along * along))
    return root + d * along + out * across, out


def _bone_frame_godot(frm: Vector, to: Vector, out: Vector, front_out: bool) -> tuple[Vector, Quaternion]:
    y = (frm - to).normalized()
    out_n = (out - y * out.dot(y)).normalized()
    z = -out_n if front_out else out_n
    x = y.cross(z)
    mat = Matrix(((x.x, y.x, z.x), (x.y, y.y, z.y), (x.z, y.z, z.z)))
    return frm, mat.to_quaternion()


def _godot_frame_to_blender_matrix(pos_g: Vector, rot_g: Quaternion) -> Matrix:
    C = Matrix(((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))
    rot_b = C @ rot_g.to_matrix() @ C.transposed()
    m4 = rot_b.to_4x4()
    m4.translation = from_godot(pos_g.x, pos_g.y, pos_g.z)
    return m4


def compute_fit_offsets_blender(spec: RiderSpec) -> tuple[Vector, Vector]:
    sa = math.radians(73.5)
    seat_dir_g = Vector((0.0, math.sin(sa), math.cos(sa)))
    saddle_delta_g = seat_dir_g * (spec.saddle_height - 0.742)

    ha = math.radians(73.0)
    steer_axis_g = Vector((0.0, math.sin(ha), math.cos(ha)))
    steer_fwd_g = Vector((0.0, math.cos(ha), -math.sin(ha)))
    sd = math.radians(6.0)
    stem_dir_g = steer_fwd_g * math.cos(sd) - steer_axis_g * math.sin(sd)

    ref_clamp_g = Vector((0.0, 0.27 + 0.565, -0.390)) + steer_axis_g * 0.040 + stem_dir_g * 0.100
    spec_clamp_g = Vector((0.0, 0.27 + spec.stack, -spec.reach)) + steer_axis_g * 0.040 + stem_dir_g * spec.stem_length
    return from_godot(*saddle_delta_g), from_godot(*(spec_clamp_g - ref_clamp_g))


def solve_seated_pose_blender(spec: RiderSpec, crank_deg: float = 35.0) -> dict[str, Matrix]:
    bb = Vector((0.0, 0.27, 0.0))
    sa = math.radians(73.5)
    seat_dir = Vector((0.0, math.sin(sa), math.cos(sa)))
    saddle_top = bb + seat_dir * spec.saddle_height
    hip_mid = saddle_top + Vector((0.0, 0.072, 0.015))

    ha = math.radians(73.0)
    steer_axis = Vector((0.0, math.sin(ha), math.cos(ha)))
    steer_fwd = Vector((0.0, math.cos(ha), -math.sin(ha)))
    head_top = Vector((0.0, 0.27 + spec.stack, -spec.reach))
    stem_base = head_top + steer_axis * 0.040
    sd = math.radians(6.0)
    stem_dir = steer_fwd * math.cos(sd) - steer_axis * math.sin(sd)
    bar_clamp = stem_base + stem_dir * spec.stem_length

    pelvis_rot = Quaternion((1.0, 0.0, 0.0), -math.radians(26.0))
    waist = hip_mid + (pelvis_rot @ Vector((0.0, spec.waist_up, 0.0)))
    torso_rot = Quaternion((1.0, 0.0, 0.0), -math.radians(37.0))
    head_pos = waist + (torso_rot @ Vector(spec.head_pivot))
    head_rot = Quaternion((1.0, 0.0, 0.0), -math.radians(7.0))

    frames: dict[str, tuple[Vector, Quaternion]] = {
        "pelvis": (hip_mid, pelvis_rot),
        "torso": (waist, torso_rot),
        "head": (head_pos, head_rot),
    }

    theta = math.radians(crank_deg)
    for is_right, suffix in ((False, "l"), (True, "r")):
        side = 1.0 if is_right else -1.0
        ang = theta if is_right else (theta + math.pi)
        pedal_pos = bb + Vector((side * 0.127, -0.1725 * math.sin(ang), -0.1725 * math.cos(ang)))
        foot_rot = Quaternion((1.0, 0.0, 0.0), -math.radians(15.0))
        ankle_pos = pedal_pos + (foot_rot @ Vector(spec.ankle))
        hip_pos = hip_mid + (pelvis_rot @ Vector((side * spec.hip_half, 0.0, 0.0)))
        knee_pole = Vector((side * 0.08, 0.15, -1.0)).normalized()
        knee_pos, knee_out = _two_bone(hip_pos, ankle_pos, spec.thigh, spec.shin, knee_pole)
        frames[f"thigh_{suffix}"] = _bone_frame_godot(hip_pos, knee_pos, knee_out, True)
        frames[f"shin_{suffix}"] = _bone_frame_godot(knee_pos, ankle_pos, knee_out, True)
        frames[f"foot_{suffix}"] = (pedal_pos, foot_rot)

        hood_r = bar_clamp + Vector((0.200, 0.025, -0.094))
        wrist_r = hood_r + Vector((0.022, 0.030, 0.086))
        rot_r = Quaternion((0, 1, 0), 0.14) @ Quaternion((1, 0, 0), -0.20) @ Quaternion((0, 0, 1), -0.95)
        if is_right:
            wrist_pos, hand_rot = wrist_r, rot_r
        else:
            wrist_pos = Vector((-wrist_r.x, wrist_r.y, wrist_r.z))
            hand_rot = Quaternion((rot_r.w, rot_r.x, -rot_r.y, -rot_r.z))
        sh_local = Vector((side * spec.shoulder[0], spec.shoulder[1], spec.shoulder[2]))
        sh_pos = waist + (torso_rot @ sh_local)
        elbow_pole = Vector((side * 0.35, -0.65, 0.70)).normalized()
        elbow_pos, elbow_out = _two_bone(sh_pos, wrist_pos, spec.upper_arm, spec.forearm, elbow_pole)
        frames[f"upper_arm_{suffix}"] = _bone_frame_godot(sh_pos, elbow_pos, elbow_out, False)
        frames[f"forearm_{suffix}"] = _bone_frame_godot(elbow_pos, wrist_pos, elbow_out, False)
        frames[f"hand_{suffix}"] = (wrist_pos, hand_rot)

    return {k: _godot_frame_to_blender_matrix(p, q) for k, (p, q) in frames.items()}


# ---------------------------------------------------------------------------
# Export & Preview Rendering
# ---------------------------------------------------------------------------


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for m in list(bpy.data.meshes):
        bpy.data.meshes.remove(m)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)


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


def render_rider_lineup(specs: list[RiderSpec], out_path: str, bike_name: str = "pp_bike_all_rounder.glb") -> None:
    clear_scene()
    scene = bpy.context.scene
    sys.path.insert(0, os.path.dirname(__file__))
    import pp_bikes

    rig = pp_bikes.RIG
    bpy.ops.import_scene.gltf(filepath=os.path.join(MODELS_DIR, bike_name))
    base_bike_objs = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in base_bike_objs:
        o.hide_render = True

    crank_deg = 35.0
    theta = math.radians(crank_deg)
    slots = [
        (Vector((-2.15, 0.45, 0.0)), -124.0),
        (Vector((0.0, 0.45, 0.0)), -124.0),
        (Vector((2.15, 0.45, 0.0)), -124.0),
        (Vector((-1.15, -1.75, 0.0)), 38.0),
        (Vector((1.15, -1.75, 0.0)), -118.0),
    ]
    for idx, spec in enumerate(specs):
        pos, yaw = slots[idx]
        root = bpy.data.objects.new(f"slot_{spec.id}", None)
        root.location = pos
        root.rotation_euler = (0.0, 0.0, math.radians(yaw))
        scene.collection.objects.link(root)

        saddle_off, cockpit_off = compute_fit_offsets_blender(spec)
        bike_mats = {
            "frame": Matrix.Identity(4),
            "saddle": Matrix.Translation(saddle_off),
            "fork_bars": Matrix.Identity(4),
            "cockpit": Matrix.Translation(cockpit_off),
            "front_wheel": Matrix.Translation(rig.front_axle),
            "rear_wheel": Matrix.Translation(rig.rear_axle),
            "crankset": Matrix.Translation(rig.bb) @ Matrix.Rotation(-theta, 4, "X"),
            "pedal_r": Matrix.Translation(rig.bb + Vector((rig.pedal_x, rig.crank_length * math.cos(theta), -rig.crank_length * math.sin(theta)))),
            "pedal_l": Matrix.Translation(rig.bb + Vector((-rig.pedal_x, -rig.crank_length * math.cos(theta), rig.crank_length * math.sin(theta)))),
        }
        frame_mat = bpy.data.materials.new(name=f"frame_{spec.id}")
        bsdf = frame_mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = srgb_to_linear_rgba(spec.frame_rgb)
        bsdf.inputs["Roughness"].default_value = 0.30
        bsdf.inputs["Metallic"].default_value = 0.12

        for bo in base_bike_objs:
            bname = bo.name.split(".")[0]
            if bname not in bike_mats:
                continue
            dup = bo.copy()
            dup.data = bo.data.copy()
            for mi, m in enumerate(dup.data.materials):
                if m and m.name.startswith("mat_frame"):
                    dup.data.materials[mi] = frame_mat
            dup.parent = root
            dup.matrix_basis = bike_mats[bname]
            dup.hide_render = False
            scene.collection.objects.link(dup)

        mats = make_rider_materials(spec)
        for m in mats.values():
            m.name = f"{spec.id}_{m.name}"
        r_objs = build_rider(spec, mats, scene.collection)
        r_mats = solve_seated_pose_blender(spec, crank_deg)
        for ro in r_objs:
            rname = ro.name.split(".")[0]
            ro.parent = root
            ro.matrix_basis = r_mats[rname]

    pp_bikes.setup_studio(scene, Vector((0.0, -7.8, 2.35)), Vector((0.0, -0.50, 0.85)), lens=46.0)
    pp_bikes.render_image(out_path, 1600, 960)


def render_heads_sheet(specs: list[RiderSpec], out_path: str, yaw_deg: float = -148.0) -> None:
    """Close-up 2x5 portrait grid of all 10 rider heads so every face, ear, beak, tusk, and helmet is crisp."""
    clear_scene()
    scene = bpy.context.scene
    sys.path.insert(0, os.path.dirname(__file__))
    import pp_bikes

    for idx, spec in enumerate(specs):
        row = idx // 5
        col_i = idx % 5
        x = (col_i - 2.0) * 0.42
        z = 0.56 if row == 0 else 0.10
        mats = make_rider_materials(spec)
        for m in mats.values():
            m.name = f"head_{spec.id}_{m.name}"
        head_obj = build_head(spec, mats, scene.collection)
        head_obj.location = (x, 0.0, z)
        head_obj.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))

    pp_bikes.setup_studio(scene, Vector((0.0, -3.15, 0.56)), Vector((0.0, 0.0, 0.43)), lens=52.0)
    pp_bikes.render_image(out_path, 1800, 860)


def render_body_closeup(specs: list[RiderSpec], out_path: str) -> None:
    """Close-up rear, rear-3/4, and side-rear inspection of smoothed bodies & contoured jersey pockets."""
    clear_scene()
    scene = bpy.context.scene
    sys.path.insert(0, os.path.dirname(__file__))
    import pp_bikes

    crank_deg = 35.0
    # 3 views of Nils (rear 3/4, straight rear, side 3/4) + 1 rear 3/4 of Sigrid
    views = [
        (specs[0], Vector((-1.05, 0.0, 0.0)), 32.0),   # rear 3/4 right
        (specs[0], Vector((-0.35, 0.0, 0.0)), 0.0),    # straight rear (pockets & torso silhouette!)
        (specs[1], Vector((0.35, 0.0, 0.0)), -34.0),   # rear 3/4 left (Sigrid contoured back!)
        (specs[0], Vector((1.05, 0.0, 0.0)), -92.0),   # side profile (arm/leg/shoe/pocket contour!)
    ]
    for idx, (spec, pos, yaw) in enumerate(views):
        root = bpy.data.objects.new(f"body_check_{idx}_{spec.id}", None)
        root.location = pos
        root.rotation_euler = (0.0, 0.0, math.radians(yaw))
        scene.collection.objects.link(root)

        mats = make_rider_materials(spec)
        for m in mats.values():
            m.name = f"bc{idx}_{spec.id}_{m.name}"
        r_objs = build_rider(spec, mats, scene.collection)
        r_mats = solve_seated_pose_blender(spec, crank_deg)
        for ro in r_objs:
            rname = ro.name.split(".")[0]
            ro.parent = root
            ro.matrix_basis = r_mats[rname]

    pp_bikes.setup_studio(scene, Vector((0.0, -3.5, 1.48)), Vector((0.0, 0.0, 1.06)), lens=52.0)
    pp_bikes.render_image(out_path, 1600, 860)


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    only_body = "--body-check" in argv
    only_heads = "--heads-check" in argv

    if not only_body and not only_heads:
        for spec in ALL_SPECS:
            clear_scene()
            mats = make_rider_materials(spec)
            objs = build_rider(spec, mats, bpy.context.scene.collection)
            total_tris = sum(len(o.data.polygons) for o in objs)
            out_glb = os.path.join(MODELS_DIR, f"pp_rider_{spec.id}.glb")
            export_glb(objs, out_glb)
            print(f"pp_rider_{spec.id}: parts={len(objs)} tris={total_tris} bytes={os.path.getsize(out_glb)}")

    if only_body:
        render_body_closeup(HUMAN_SPECS, os.path.join(PREVIEW_DIR, "pp_riders_body_check.png"))
        render_rider_lineup(HUMAN_SPECS, os.path.join(PREVIEW_DIR, "pp_riders_humans.png"))
        print("PP_RIDERS_BODY_CHECK_OK")
        return 0

    if only_heads:
        render_heads_sheet(ALL_SPECS, os.path.join(PREVIEW_DIR, "pp_riders_heads.png"), yaw_deg=-148.0)
        render_heads_sheet(ALL_SPECS, os.path.join(PREVIEW_DIR, "pp_riders_heads_rear.png"), yaw_deg=-34.0)
        print("PP_RIDERS_HEADS_CHECK_OK")
        return 0

    render_body_closeup(HUMAN_SPECS, os.path.join(PREVIEW_DIR, "pp_riders_body_check.png"))
    render_rider_lineup(HUMAN_SPECS, os.path.join(PREVIEW_DIR, "pp_riders_humans.png"))
    render_rider_lineup(CHARACTER_SPECS, os.path.join(PREVIEW_DIR, "pp_riders_characters.png"))
    render_heads_sheet(ALL_SPECS, os.path.join(PREVIEW_DIR, "pp_riders_heads.png"), yaw_deg=-148.0)
    render_heads_sheet(ALL_SPECS, os.path.join(PREVIEW_DIR, "pp_riders_heads_rear.png"), yaw_deg=-34.0)
    print("PP_RIDERS_ALL_10_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
