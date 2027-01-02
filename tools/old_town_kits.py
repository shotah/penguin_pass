#!/usr/bin/env python3
"""Deterministic generator for Millbrook Crossing Old Town street kits.

Reads `godot/routes/millbrook_crossing/route.json` and `godot/assets/manifests/*.json`,
emits `godot/kits/old_town_*.json`, verifies fixed route pins, and runs world-space
clearance, overlap, exposed-party-wall, paving, and hero-sightline checks.
"""

from __future__ import annotations

import bisect
import json
import math
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ROUTE_PATH = ROOT / "godot" / "routes" / "millbrook_crossing" / "route.json"
MANIFEST_DIR = ROOT / "godot" / "assets" / "manifests"
KITS_DIR = ROOT / "godot" / "kits"

CENTERLINE_SMOOTH_STEP_M = 0.5

# New model footprints from manifest / layout brief: (min_x, max_x, min_z, max_z)
NEW_MODEL_RECTS: dict[str, tuple[float, float, float, float]] = {
    "pp_oldtown_terrace_a": (-3.0, 3.0, -4.3, 4.3),
    "pp_oldtown_terrace_b": (-3.2, 3.2, -4.3, 4.3),
    "pp_oldtown_arcade": (-4.0, 4.0, -4.5, 4.5),
    "pp_oldtown_fountain": (-2.6, 2.6, -2.6, 2.6),
    "pp_oldtown_gate": (-7.8, 7.8, -3.2, 3.2),
}

# Explicit footprint [half_x, half_z] overrides written into JSON
EXPLICIT_FOOTPRINTS: dict[str, list[float]] = {
    "pp_oldtown_terrace_a": [3.0, 4.3],
    "pp_oldtown_terrace_b": [3.2, 4.3],
    "pp_oldtown_arcade": [4.0, 4.5],
    "pp_oldtown_fountain": [2.6, 2.6],
    "pp_harbour_lime_1": [0.7, 0.7],
    "pp_broadleaf_1": [0.7, 0.7],
    "pp_broadleaf_2": [0.7, 0.7],
    "pp_broadleaf_4": [0.7, 0.7],
}

BUILDING_IDS = {
    "pp_oldtown_terrace_a",
    "pp_oldtown_terrace_b",
    "pp_oldtown_arcade",
    "pp_oldtown_gate",
    "pp_house_1",
    "pp_house_2",
    "pp_house_3",
    "pp_shop_bakery",
    "pp_shop_bike",
    "pp_town_hall",
    "pp_church",
}

# Models with plain party walls on ±X that must NEVER have an exposed un-abutted side
BLANK_PARTY_WALL_IDS = {
    "pp_oldtown_terrace_a",
    "pp_oldtown_terrace_b",
    "pp_oldtown_arcade",
}

ABUTTABLE_IDS = {
    "pp_oldtown_terrace_a",
    "pp_oldtown_terrace_b",
    "pp_oldtown_arcade",
    "pp_house_1",
    "pp_house_2",
    "pp_house_3",
    "pp_shop_bakery",
    "pp_shop_bike",
    "pp_town_hall",
}

WALL_IDS = {
    "pp_stone_wall",
    "pp_stone_wall_continuous",
    "pp_stone_wall_mossy",
}

PACK_HALF_W: dict[str, float] = {
    "pp_oldtown_terrace_a": 3.0,
    "pp_oldtown_terrace_b": 3.2,
    "pp_oldtown_arcade": 4.0,
    "pp_house_1": 4.06,
    "pp_house_2": 3.24,
    "pp_house_3": 5.66,
    "pp_shop_bakery": 3.94,
    "pp_shop_bike": 3.70,
}

FRONT_HALF_D: dict[str, float] = {
    "pp_oldtown_terrace_a": 4.30,
    "pp_oldtown_terrace_b": 4.30,
    "pp_oldtown_arcade": 4.50,
    "pp_house_1": 3.59,
    "pp_house_2": 4.48,
    "pp_house_3": 5.16,  # faces glTF -Z -> turn_deg 180 puts min_z (-5.16) toward road
    "pp_shop_bakery": 3.65,
    "pp_shop_bike": 3.79,
}

# Warm European aged stone paving tints (gutter uses neutral [1, 1, 1] granite to match kerb)
TINT_GUTTER = [1.0, 1.0, 1.0]
TINT_FOOTWAY = [0.81, 0.78, 0.72]
TINT_SQUARE_COBBLE = [0.82, 0.79, 0.74]
TINT_SQUARE_INLAY = [0.88, 0.85, 0.79]
TINT_SQUARE_BRICK = [0.84, 0.77, 0.72]
TINT_ALLEY = [0.76, 0.74, 0.70]
TINT_COURTYARD = [0.76, 0.75, 0.70]

BUNTING_MS = [5720.0, 5845.0, 160.0]
GATE_MS = [5616.0, 466.0]
START_ARCH_M = 18.0


# ---------------------------------------------------------------------------
# Centerline spline matching crates/pp-course/src/centerline.rs
# ---------------------------------------------------------------------------

def _dist3(a: list[float], b: list[float]) -> float:
    return math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2)


def _lerp3(a: list[float], b: list[float], t: float) -> list[float]:
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]


def _centripetal_cr(p0: list[float], p1: list[float], p2: list[float], p3: list[float], u: float) -> list[float]:
    def knot(ti: float, a: list[float], b: list[float]) -> float:
        return ti + math.sqrt(max(_dist3(a, b), 1.0e-6))

    t0 = 0.0
    t1 = knot(t0, p0, p1)
    t2 = knot(t1, p1, p2)
    t3 = knot(t2, p2, p3)
    t = t1 + (t2 - t1) * u
    a1 = _lerp3(p0, p1, (t - t0) / (t1 - t0))
    a2 = _lerp3(p1, p2, (t - t1) / (t2 - t1))
    a3 = _lerp3(p2, p3, (t - t2) / (t3 - t2))
    b1 = _lerp3(a1, a2, (t - t0) / (t2 - t0))
    b2 = _lerp3(a2, a3, (t - t1) / (t3 - t1))
    return _lerp3(b1, b2, (t - t1) / (t2 - t1))


class CourseCenterline:
    def __init__(self, raw_points: list[list[float]]) -> None:
        pts = [list(p) for p in raw_points]
        if len(pts) >= 2 and _dist3(pts[0], pts[-1]) <= 1.0e-3:
            pts.pop()
        n = len(pts)
        smoothed: list[list[float]] = [pts[0]]
        for i in range(n):
            p0 = pts[(i - 1) % n]
            p1 = pts[i % n]
            p2 = pts[(i + 1) % n]
            p3 = pts[(i + 2) % n]
            chord = max(_dist3(p1, p2), CENTERLINE_SMOOTH_STEP_M)
            steps = max(1, math.ceil(chord / CENTERLINE_SMOOTH_STEP_M))
            y_lo = min(p1[1], p2[1])
            y_hi = max(p1[1], p2[1])
            for k in range(1, steps + 1):
                sample = _centripetal_cr(p0, p1, p2, p3, k / steps)
                sample[1] = max(y_lo, min(y_hi, sample[1]))
                smoothed.append(sample)
        if len(smoothed) >= 2 and _dist3(smoothed[0], smoothed[-1]) <= 1.0e-6:
            smoothed.pop()
        self.points = smoothed
        self.cum_3d = [0.0]
        m = len(smoothed)
        for i in range(m):
            a = smoothed[i]
            b = smoothed[(i + 1) % m]
            self.cum_3d.append(self.cum_3d[-1] + _dist3(a, b))
        self.lap_m = self.cum_3d[-1]

    def wrap_s(self, s: float) -> float:
        return s % self.lap_m

    def wrap_delta(self, delta: float) -> float:
        half = self.lap_m * 0.5
        return (delta + half) % self.lap_m - half

    def pos_tan(self, s: float) -> tuple[tuple[float, float], tuple[float, float]]:
        sw = self.wrap_s(s)
        idx = bisect.bisect_right(self.cum_3d, sw) - 1
        n = len(self.points)
        idx = max(0, min(idx, n - 1))
        s0 = self.cum_3d[idx]
        s1 = self.cum_3d[idx + 1]
        a = self.points[idx]
        b = self.points[(idx + 1) % n]
        t = (sw - s0) / max(s1 - s0, 1.0e-9)
        x = a[0] + (b[0] - a[0]) * t
        z = a[2] + (b[2] - a[2]) * t
        dx = b[0] - a[0]
        dz = b[2] - a[2]
        h = math.hypot(dx, dz)
        if h > 1.0e-9:
            return (x, z), (dx / h, dz / h)
        return (x, z), (1.0, 0.0)

    def road_right(self, s: float) -> tuple[float, float]:
        _, (tx, tz) = self.pos_tan(s)
        return (-tz, tx)

    def outward_dir(self, s: float, side: str) -> tuple[float, float]:
        rx, rz = self.road_right(s)
        sign = 1.0 if side == "right" else -1.0
        return (rx * sign, rz * sign)

    def world_xz(self, s: float, side: str, out: float) -> tuple[float, float]:
        (px, pz), _ = self.pos_tan(s)
        ox, oz = self.outward_dir(s, side)
        return (px + ox * out, pz + oz * out)

    def prop_yaw(self, s: float, side: str, turn_deg: float) -> float:
        ox, oz = self.outward_dir(s, side)
        return math.atan2(-ox, -oz) + math.radians(turn_deg)

    def curvature_signed(self, s: float) -> float:
        """Signed curvature d(heading)/ds: >0 curves RIGHT, <0 curves LEFT."""
        _, (tx0, tz0) = self.pos_tan(s - 2.0)
        _, (tx1, tz1) = self.pos_tan(s + 2.0)
        h0 = math.atan2(tz0, tx0)
        h1 = math.atan2(tz1, tx1)
        dh = (h1 - h0 + math.pi) % (2.0 * math.pi) - math.pi
        return dh / 4.0

    def arc_scale(self, s: float, side: str, out: float) -> float:
        """Local arc length per 1 m of centreline at offset `out` on `side`."""
        k = self.curvature_signed(s)
        if side == "right":
            return max(0.5, 1.0 - k * out)
        return max(0.5, 1.0 + k * out)

    def town_points_xz(self) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        s = 5560.0
        while s < self.lap_m:
            (px, pz), _ = self.pos_tan(s)
            pts.append((px, pz))
            s += 1.0
        s = 0.0
        while s <= 540.0:
            (px, pz), _ = self.pos_tan(s)
            pts.append((px, pz))
            s += 1.0
        return pts


def load_manifest_rects() -> dict[str, tuple[float, float, float, float]]:
    rects = dict(NEW_MODEL_RECTS)
    for path in sorted(MANIFEST_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for asset in data.get("assets", []):
            aid = asset.get("id")
            if not aid or aid in rects:
                continue
            mn = asset.get("aabb_min_m")
            sz = asset.get("aabb_size_m")
            if mn and sz and len(mn) == 3 and len(sz) == 3:
                rects[aid] = (
                    float(mn[0]),
                    float(mn[0]) + float(sz[0]),
                    float(mn[2]),
                    float(mn[2]) + float(sz[2]),
                )
    return rects


# ---------------------------------------------------------------------------
# Kit builder
# ---------------------------------------------------------------------------

def r3(v: float) -> float:
    val = round(float(v), 3)
    return 0.0 if val == 0.0 else val


def r2(v: float) -> float:
    val = round(float(v), 2)
    return 0.0 if val == 0.0 else val


@dataclass
class KitSpec:
    kit_id: str
    side: str
    s_start: float
    s_end: float
    pin_s: float
    paving: list[dict[str, Any]] = field(default_factory=list)
    props: list[dict[str, Any]] = field(default_factory=list)
    fans: list[list[float]] = field(default_factory=list)
    _name_counts: dict[str, int] = field(default_factory=dict)

    def to_along(self, course: CourseCenterline, s: float) -> float:
        delta = course.wrap_delta(s - self.pin_s)
        return delta if self.side == "right" else -delta

    def add_band(
        self,
        course: CourseCenterline,
        s_lo: float,
        s_hi: float,
        inner: float,
        outer_lo: float,
        outer_hi: float | None = None,
        lift: float = 0.0,
        surface: str = "road_cobble",
        tint: list[float] | None = None,
        taper: float = 0.0,
        lift_hi: float | None = None,
    ) -> None:
        if outer_hi is None:
            outer_hi = outer_lo
        if lift_hi is None:
            lift_hi = lift
        a_lo = self.to_along(course, s_lo)
        a_hi = self.to_along(course, s_hi)
        if self.side == "right":
            frm, to = a_lo, a_hi
            o0, o1 = outer_lo, outer_hi
            l0, l1 = lift, lift_hi
        else:
            frm, to = a_hi, a_lo
            o0, o1 = outer_hi, outer_lo
            l0, l1 = lift_hi, lift
        assert frm < to, f"{self.kit_id}: band from {frm} >= to {to} ({s_lo}..{s_hi})"
        assert min(o0, o1) >= inner - 1.0e-6 and max(o0, o1) > inner + 1.0e-6, (
            f"{self.kit_id}: invalid band outer ({o0}, {o1}) for inner {inner}"
        )
        band: dict[str, Any] = {
            "from": r3(frm),
            "to": r3(to),
            "inner": r2(inner),
            "outer": r2(o0),
        }
        if abs(o1 - o0) > 1.0e-4:
            band["outer_end"] = r2(o1)
        if taper > 0.0:
            band["taper"] = r2(taper)
        if abs(l0) > 1.0e-5 or abs(l1 - l0) > 1.0e-5:
            band["lift"] = r3(l0)
        if abs(l1 - l0) > 1.0e-5:
            band["lift_end"] = r3(l1)
        band["surface"] = surface
        if tint is not None and tint != [1.0, 1.0, 1.0]:
            band["tint"] = [r2(c) for c in tint]
        self.paving.append(band)

    def add_prop(
        self,
        course: CourseCenterline,
        prop_id: str,
        s: float,
        out: float,
        turn_deg: float = 0.0,
        name_prefix: str | None = None,
        scale: float = 1.0,
        y: float = 0.0,
        footprint: list[float] | None = None,
    ) -> None:
        prefix = name_prefix or prop_id.replace("pp_oldtown_", "").replace("pp_", "").title().replace("_", "")
        idx = self._name_counts.get(prefix, 0)
        self._name_counts[prefix] = idx + 1
        name = f"{prefix}{idx}"
        along = self.to_along(course, s)
        entry: dict[str, Any] = {
            "name": name,
            "id": prop_id,
            "along": r3(along),
            "out": r3(out),
        }
        if abs(turn_deg) > 1.0e-4:
            entry["turn_deg"] = r2(turn_deg)
        if abs(y) > 1.0e-4:
            entry["y"] = r3(y)
        if abs(scale - 1.0) > 1.0e-4:
            entry["scale"] = r3(scale)
        fp = footprint if footprint is not None else EXPLICIT_FOOTPRINTS.get(prop_id)
        if fp is not None:
            entry["footprint"] = [r2(fp[0]), r2(fp[1])]
        self.props.append(entry)

    def add_fan(self, course: CourseCenterline, s: float, out: float) -> None:
        assert out >= 3.8, f"{self.kit_id}: fan out {out} < 3.8"
        self.fans.append([r3(self.to_along(course, s)), r2(out)])

    def add_standard_paving(
        self,
        course: CourseCenterline,
        s_lo: float,
        s_hi: float,
        outer_lo: float = 13.8,
        outer_hi: float | None = None,
    ) -> None:
        self.add_band(course, s_lo, s_hi, 2.4, 3.15, 3.15, 0.0, "paving_granite", TINT_GUTTER)
        self.add_band(course, s_lo, s_hi, 3.0, outer_lo, outer_hi, 0.12, "paving_granite", TINT_FOOTWAY)

    def add_garden_court(
        self,
        course: CourseCenterline,
        s_center: float,
        width_walls: int = 2,
        tree_id: str = "pp_harbour_lime_1",
        bench: bool = True,
        wall_out: float = 6.6,
    ) -> None:
        """Walled alpine townhouse garden break (1-mat stone walls + shade tree)."""
        if width_walls == 1:
            self.add_prop(course, "pp_stone_wall", s_center, wall_out, 0.0, name_prefix="GardenWall")
        else:
            step = 6.0 / course.arc_scale(s_center, self.side, wall_out)
            self.add_prop(course, "pp_stone_wall", s_center - step * 0.5, wall_out, 0.0, name_prefix="GardenWall")
            self.add_prop(course, "pp_stone_wall_continuous", s_center + step * 0.5, wall_out, 0.0, name_prefix="GardenWall")
        self.add_prop(course, tree_id, s_center, wall_out + 4.8, 18.0, name_prefix="GardenTree")
        if bench:
            self.add_prop(course, "pp_bench_planter", s_center, 4.6, 0.0, name_prefix="Bench")

    def add_alley(
        self,
        course: CourseCenterline,
        s_center: float,
        width: float = 4.6,
        depth: float = 28.0,
        tree_id: str = "pp_broadleaf_1",
        rear_house: str | None = "pp_house_1",
    ) -> None:
        hw = width * 0.5
        self.add_band(
            course,
            s_center - hw,
            s_center + hw,
            3.0,
            depth,
            depth,
            0.09,
            "road_cobble",
            TINT_ALLEY,
        )
        self.add_prop(course, "pp_stone_wall_continuous", s_center, 25.0, 0.0, name_prefix="AlleyWall")
        if rear_house:
            rear_out = 20.0 if rear_house == "pp_house_1" else 20.2
            offset_s = 6.6 if self.side == "left" else -6.6
            self.add_prop(course, rear_house, s_center + offset_s, rear_out, 0.0, name_prefix="AlleyBack")
        tree_offset = -3.6 if self.side == "left" else 3.6
        self.add_prop(course, tree_id, s_center + tree_offset, 21.8, 18.0, name_prefix="AlleyTree")

    def pack_terrace(
        self,
        course: CourseCenterline,
        s_lo: float,
        s_hi: float,
        models: list[str],
        facade_out: float = 5.45,
        stagger: list[float] | None = None,
        fit_exact: bool = True,
        align: str = "center",
    ) -> list[tuple[float, float, str]]:
        """Pack a terrace sequence cleanly across [s_lo, s_hi] with curve-adjusted abutment.

        Every model in `models` is placed when it fits; when `fit_exact=True`, small residual
        slack is absorbed via slight overlap/stretch so the last house reaches `s_hi` cleanly
        without leaving narrow gaps or exposing party walls at kit seams.
        """
        span = course.wrap_delta(s_hi - s_lo)
        assert span > 0.0
        # Compute nominal along-centreline widths for each requested model
        widths: list[float] = []
        s_est = s_lo
        for idx, mid in enumerate(models):
            hw = PACK_HALF_W[mid]
            hd = FRONT_HALF_D[mid]
            st = stagger[idx % len(stagger)] if stagger else 0.0
            f_out = facade_out + st
            out_origin = f_out + hd
            k = course.curvature_signed(s_est + hw)
            is_inside = (k > 0 and self.side == "right") or (k < 0 and self.side == "left")
            ref_out = (out_origin + hd * 0.85) if is_inside else (f_out + 0.3)
            scale = course.arc_scale(s_est + hw, self.side, ref_out)
            w = (2.0 * hw) / scale
            widths.append(w)
            s_est += w

        # Trim interior models (never index 0 or -1 end-caps!) only if total exceeds span + overlap allowance
        while len(models) > 2 and sum(widths) > span + 0.35 * (len(models) - 1):
            del models[-2]
            del widths[-2]

        total_w = sum(widths)
        # Distribute slack or pull uniformly between adjacent models so row fills [s_lo, s_hi]
        # cleanly right to both edges (allowing kit-to-kit abutment with zero exposed gaps)
        if fit_exact and len(models) > 1:
            delta = span - total_w
            per_join = delta / (len(models) - 1)
            per_join = max(-0.38, min(0.18, per_join))
        else:
            per_join = -0.10

        placed: list[tuple[float, float, str]] = []
        used = total_w + per_join * max(0, len(models) - 1)
        if align == "left":
            cursor = 0.0
        elif align == "right":
            cursor = max(0.0, span - used)
        else:
            cursor = max(0.0, (span - used) * 0.5)
        for idx, (mid, w) in enumerate(zip(models, widths)):
            hw = PACK_HALF_W[mid]
            hd = FRONT_HALF_D[mid]
            st = stagger[idx % len(stagger)] if stagger else 0.0
            s_pos = course.wrap_s(s_lo + cursor + w * 0.5)
            f_out = facade_out + st
            for bm in BUNTING_MS:
                if abs(course.wrap_delta(s_pos - bm)) < hw + 3.2:
                    f_out = max(f_out, 6.40)
            if abs(course.wrap_delta(s_pos - START_ARCH_M)) < hw + 6.5:
                f_out = max(f_out, 7.25)
            out_origin = f_out + hd
            turn = 180.0 if mid == "pp_house_3" else 0.0
            self.add_prop(course, mid, s_pos, out_origin, turn_deg=turn)
            placed.append((s_pos, out_origin, mid))
            cursor += w + per_join
        return placed

    def add_lamps(self, course: CourseCenterline, s_list: list[float], out: float = 3.55) -> None:
        for s in s_list:
            self.add_prop(course, "pp_street_lamp", s, out, 0.0, name_prefix="Lamp")


# ---------------------------------------------------------------------------
# Author the refined Old Town layout
# Rules:
#  - Keep exact fixed kit IDs & pins matching courses/millbrook_crossing/cityscape.rs
#  - NEVER leave a blank party wall (terrace_a / terrace_b / arcade) un-abutted!
#    Every exposed row end at a gate, alley, garden court, pocket, or plaza uses
#    a windowed-side building (pp_house_1 / pp_house_2 / pp_house_3 / pp_shop_bakery / pp_shop_bike).
# ---------------------------------------------------------------------------

def build_town(course: CourseCenterline) -> tuple[list[KitSpec], list[dict[str, Any]]]:
    kits: list[KitSpec] = []

    def new_kit(kit_id: str, side: str, s_start: float, s_end: float, pin_s: float) -> KitSpec:
        k = KitSpec(kit_id=kit_id, side=side, s_start=s_start, s_end=s_end, pin_s=pin_s)
        kits.append(k)
        return k

    # =====================================================================
    # LEFT SIDE (11 kits: 5608 -> 6001.347 / 0 -> 471.5 m)
    # =====================================================================

    # 1L. West Gate & Rivergate Arrival (5602..5672, pin 5637 L)
    # Flush granite gutter taper (5603.0..5609.6, >5599) -> kerb ramp (5609.6..5612.8) -> archway footway (5612.8..5616.2) -> wide town footway inside curtain wall (5616.2..5672.0)
    k = new_kit("old_town_west_gate_l", "left", 5602.0, 5672.0, 5637.0)
    k.add_band(course, 5603.0, 5609.6, 2.4, 2.4, 3.34, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 5609.6, 5612.8, 2.4, 3.0, 3.0, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 5609.6, 5612.8, 3.0, 3.34, 3.34, 0.0, "paving_granite", TINT_GUTTER, lift_hi=0.12)
    k.add_band(course, 5612.8, 5672.0, 2.4, 3.15, 3.15, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 5612.8, 5616.2, 3.0, 4.15, 4.15, 0.12, "paving_granite", TINT_FOOTWAY)
    k.add_band(course, 5616.2, 5672.0, 3.0, 13.8, 13.8, 0.12, "paving_granite", TINT_FOOTWAY)
    # Fortified 2-segment stone town wall perpendicular from West Gate pier + asymmetric lime tree
    k.add_prop(course, "pp_stone_wall", 5616.0, 10.8, 90.0, name_prefix="CurtainWall")
    k.add_prop(course, "pp_stone_wall_mossy", 5616.0, 16.4, 90.0, name_prefix="CurtainWing")
    k.add_prop(course, "pp_harbour_lime_1", 5605.5, 14.5, 12.0, name_prefix="GateLime")
    # Continuous arrival terrace capped by windowed pp_house_2 at West Gate (5621.5); aligns flush to 5672 seam
    k.pack_terrace(
        course, 5621.5, 5672.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_a",
         "pp_house_1", "pp_oldtown_arcade", "pp_oldtown_terrace_b"],
        facade_out=5.45, stagger=[0.0, 0.0, -0.15, 0.1, 0.0, 0.1], align="right",
    )
    k.add_lamps(course, [5630.0, 5660.0])
    for s, o in [(5626.0, 4.3), (5629.0, 4.6), (5652.0, 4.3)]:
        k.add_fan(course, s, o)

    # 2L. Guild Street Left (5672..5762, pin 5717 L) — bunting at 5720 m
    k = new_kit("old_town_guild_l", "left", 5672.0, 5762.0, 5717.0)
    k.add_standard_paving(course, 5672.0, 5762.0, 13.8)
    # Block 1 (5672..5712): flush left at 5672 abutting 1L, caps with windowed pp_house_2 before garden
    k.pack_terrace(
        course, 5672.0, 5712.0,
        ["pp_oldtown_terrace_a", "pp_oldtown_arcade", "pp_oldtown_terrace_b",
         "pp_oldtown_terrace_a", "pp_house_2"],
        facade_out=5.45, stagger=[-0.1, 0.0, 0.15, -0.1, 0.0], align="left",
    )
    # Walled linden garden straddling bunting span (5712..5728)
    k.add_garden_court(course, 5720.0, width_walls=2, tree_id="pp_harbour_lime_1", bench=False, wall_out=7.2)
    k.add_prop(course, "pp_bench_planter", 5715.5, 4.6, 0.0, name_prefix="Bench")
    # Block 2 (5728..5762): capped by windowed pp_shop_bakery on garden side, abuts 3L's pp_house_3 at 5762
    k.pack_terrace(
        course, 5728.0, 5763.5,
        ["pp_shop_bakery", "pp_oldtown_terrace_b", "pp_oldtown_terrace_a",
         "pp_oldtown_arcade", "pp_oldtown_terrace_b"],
        facade_out=5.50, stagger=[0.15, -0.15, 0.1, 0.0, -0.1],
    )
    k.add_lamps(course, [5690.0, 5730.0, 5756.0])
    for s, o in [(5684.0, 4.3), (5736.0, 4.3), (5739.0, 4.6), (5752.0, 4.2)]:
        k.add_fan(course, s, o)

    # 3L. Bend Outer Left (5762..5858, pin 5810 L) — R240 right starts ~5787, Merchant Alley 5815, bunting 5845
    k = new_kit("old_town_bend_outer_l", "left", 5762.0, 5858.0, 5810.0)
    k.add_standard_paving(course, 5762.0, 5858.0, 13.8)
    k.add_alley(course, 5815.0, width=4.6, depth=28.0, tree_id="pp_harbour_lime_1", rear_house=None)
    # Block 1 (5762..5812): windowed pp_house_3 start, windowed pp_house_2 cap at Merchant Alley!
    k.pack_terrace(
        course, 5762.0, 5812.0,
        ["pp_house_3", "pp_oldtown_terrace_a", "pp_oldtown_arcade",
         "pp_oldtown_terrace_b", "pp_oldtown_arcade", "pp_house_2"],
        facade_out=5.45, stagger=[0.1, -0.15, 0.0, 0.15, 0.0, 0.0],
    )
    # Block 2 (5818..5841.5): windowed pp_house_2 on Merchant Alley side AND windowed pp_house_1 on garden side!
    k.pack_terrace(
        course, 5818.0, 5841.5,
        ["pp_house_2", "pp_oldtown_arcade", "pp_house_1"],
        facade_out=5.45, stagger=[0.0, 0.0, 0.0],
    )
    # Garden court under bunting span at 5845 m (5841.5..5851)
    k.add_garden_court(course, 5846.5, width_walls=1, tree_id="pp_broadleaf_2", bench=False, wall_out=7.2)
    k.add_prop(course, "pp_house_2", 5854.6, 5.5 + FRONT_HALF_D["pp_house_2"], 0.0, name_prefix="House2")
    k.add_lamps(course, [5786.0, 5822.0, 5853.0])
    for s, o in [(5778.0, 4.3), (5808.0, 4.3), (5826.0, 4.4), (5830.0, 4.6)]:
        k.add_fan(course, s, o)

    # 4L. Finish Boulevard Left (5858..5954, pin 5906 L) — exits R240 ~5891
    k = new_kit("old_town_finish_l", "left", 5858.0, 5954.0, 5906.0)
    k.add_standard_paving(course, 5858.0, 5954.0, 13.8)
    # Block 1 (5858..5898): windowed caps at both ends
    k.pack_terrace(
        course, 5858.0, 5898.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_b",
         "pp_oldtown_terrace_a", "pp_house_1"],
        facade_out=5.45, stagger=[0.0, 0.0, -0.15, 0.1, 0.0],
    )
    k.add_garden_court(course, 5905.0, width_walls=2, tree_id="pp_harbour_lime_1", bench=True, wall_out=6.4)
    # Block 2 (5912..5954): windowed pp_shop_bike on garden side, aligns flush right to 5954 seam
    k.pack_terrace(
        course, 5912.0, 5954.0,
        ["pp_shop_bike", "pp_oldtown_terrace_a", "pp_oldtown_arcade",
         "pp_oldtown_terrace_b", "pp_oldtown_terrace_a"],
        facade_out=5.55, stagger=[0.0, -0.15, 0.0, 0.15, 0.0], align="right",
    )
    k.add_lamps(course, [5882.0, 5914.0, 5942.0])
    for s, o in [
        (5874.0, 4.4), (5916.0, 4.3), (5919.0, 4.6), (5924.0, 4.2),
        (5932.0, 4.3), (5946.0, 4.2), (5950.0, 4.5),
    ]:
        k.add_fan(course, s, o)

    # 5L. Start/Finish Plazetta Left (5954..6001.347/0..42, pin 5998 L) — Start Arch at 18 m
    k = new_kit("old_town_start_plaza_l", "left", 5954.0, 42.0, 5998.0)
    k.add_standard_paving(course, 5954.0, 42.0, 15.0)
    # Sprint finish block (5954..5997.5): flush left abutting 4L at 5954, windowed pp_house_2 cap at Plazetta!
    k.pack_terrace(
        course, 5954.0, 5997.5,
        ["pp_oldtown_terrace_b", "pp_oldtown_arcade", "pp_oldtown_terrace_a",
         "pp_oldtown_terrace_b", "pp_oldtown_arcade", "pp_house_2"],
        facade_out=5.95, stagger=[0.0, 0.0, 0.1, -0.1, 0.0, 0.0], align="left",
    )
    # Setback Start Arch Plazetta (0..42 m): ALL windowed-side buildings!
    k.add_prop(course, "pp_house_3", 5.5, 12.6, 180.0, name_prefix="PlazettaHall")
    k.add_prop(course, "pp_house_2", 18.0, 12.2, 0.0, name_prefix="ArchBackdrop")
    k.add_prop(course, "pp_house_1", 27.5, 10.6, 0.0, name_prefix="LaunchHouse")
    k.add_prop(course, "pp_house_2", 36.8, 10.1, 0.0, name_prefix="LaunchHouse")
    k.add_prop(course, "pp_bench_planter", 5993.5, 4.9, 0.0, name_prefix="Bench")
    k.add_prop(course, "pp_bench_planter", 31.0, 4.8, 0.0, name_prefix="Bench")
    k.add_lamps(course, [5972.0, 0.0, 36.0])
    for s, o in [
        (5964.0, 4.3), (5968.0, 4.6), (5978.0, 4.2), (5982.0, 4.5),
        (5987.0, 4.3), (5999.0, 4.4), (3.0, 4.7), (7.5, 4.4),
        (26.5, 4.4), (38.5, 4.3),
    ]:
        k.add_fan(course, s, o)

    # 6L. Old High Street Left (42..122, pin 82 L) — enters R240 right at 110 m
    k = new_kit("old_town_high_street_l", "left", 42.0, 122.0, 82.0)
    k.add_standard_paving(course, 42.0, 122.0, 13.8)
    # Block 1 (41..85): windowed caps at both ends
    k.pack_terrace(
        course, 41.0, 85.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_b",
         "pp_shop_bakery", "pp_oldtown_terrace_a", "pp_house_2"],
        facade_out=5.45, stagger=[0.0, 0.0, -0.15, 0.15, -0.1, 0.0],
    )
    k.add_garden_court(course, 89.5, width_walls=1, tree_id="pp_broadleaf_1", bench=False, wall_out=6.4)
    # Block 2 (94..122): windowed pp_house_2 on garden side, abuts 7L seamlessly at 122!
    k.pack_terrace(
        course, 94.0, 122.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_b", "pp_oldtown_terrace_a"],
        facade_out=5.45, stagger=[0.0, 0.0, -0.15, 0.1],
    )
    k.add_lamps(course, [66.0, 96.0])
    for s, o in [(54.0, 4.2), (57.0, 4.5), (84.0, 4.3), (108.0, 4.4)]:
        k.add_fan(course, s, o)

    # 7L. Bakers' Alley & Curve Entry Left (122..202, pin 162 L) — R240 -> R115 (173 m), Alley 148, bunting 160
    k = new_kit("old_town_bakers_alley_l", "left", 122.0, 202.0, 162.0)
    k.add_standard_paving(course, 122.0, 202.0, 13.8)
    k.add_alley(course, 148.0, width=4.6, depth=28.0, tree_id="pp_broadleaf_4", rear_house=None)
    # Block 1 (121.5..145): abuts 6L's terrace_a seamlessly, caps with windowed pp_house_2 at Bakers' Alley!
    k.pack_terrace(
        course, 121.0, 145.0,
        ["pp_oldtown_terrace_b", "pp_oldtown_arcade", "pp_oldtown_terrace_a", "pp_house_2"],
        facade_out=5.45, stagger=[0.1, 0.0, -0.15, 0.0],
    )
    # Block 2 (151..202): windowed pp_house_2 at Bakers' Alley, flush right to 202 seam!
    k.pack_terrace(
        course, 151.0, 202.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_b",
         "pp_oldtown_terrace_a", "pp_oldtown_arcade", "pp_oldtown_terrace_b",
         "pp_oldtown_terrace_a", "pp_oldtown_arcade"],
        facade_out=5.45, stagger=[0.0, 0.0, 0.15, -0.15, 0.0, -0.1, 0.1, 0.0], align="right",
    )
    k.add_lamps(course, [126.0, 154.0, 184.0])
    for s, o in [(136.0, 4.3), (170.0, 4.3), (192.0, 4.3), (195.0, 4.6)]:
        k.add_fan(course, s, o)

    # 8L. Cobble Crescent Left (202..298, pin 250 L) — R115 -> R240 (233 m) -> straight (296 m), Clockmaker's Alley 264
    k = new_kit("old_town_cobble_crescent_l", "left", 202.0, 298.0, 250.0)
    k.add_standard_paving(course, 202.0, 298.0, 13.8)
    k.add_alley(course, 264.0, width=4.6, depth=28.0, tree_id="pp_broadleaf_1", rear_house=None)
    # Block 1 (202..261): flush left abutting 7L at 202, caps with windowed pp_house_2 at Clockmaker's Alley!
    k.pack_terrace(
        course, 202.0, 261.0,
        ["pp_oldtown_terrace_b", "pp_shop_bike", "pp_oldtown_arcade",
         "pp_oldtown_terrace_a", "pp_oldtown_terrace_b", "pp_oldtown_arcade",
         "pp_oldtown_terrace_a", "pp_house_2"],
        facade_out=5.45, stagger=[0.0, 0.1, 0.0, -0.15, 0.15, 0.0, -0.15, 0.0], align="left",
    )
    # Block 2 (267..298): windowed caps at Clockmaker's Alley (267) AND Market Square mouth (298)!
    k.pack_terrace(
        course, 267.0, 298.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_a",
         "pp_house_2"],
        facade_out=5.50, stagger=[0.0, 0.0, -0.15, 0.0],
    )
    k.add_lamps(course, [214.0, 244.0, 274.0])
    for s, o in [(224.0, 4.3), (254.0, 4.3), (284.0, 4.3), (287.5, 4.6)]:
        k.add_fan(course, s, o)

    # 9L. Market Square Left (298..386, pin 342 L) — HERO PRECINCT (camera at 315..320 m!)
    k = new_kit("old_town_market_square_l", "left", 298.0, 386.0, 342.0)
    k.add_band(course, 298.0, 386.0, 2.4, 3.15, 3.15, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 298.0, 305.0, 3.0, 13.8, 27.5, 0.12, "road_cobble", TINT_SQUARE_COBBLE)
    k.add_band(course, 305.0, 380.0, 3.0, 27.5, 27.5, 0.12, "road_cobble", TINT_SQUARE_COBBLE)
    k.add_band(course, 380.0, 386.0, 3.0, 27.5, 18.0, 0.12, "road_cobble", TINT_SQUARE_COBBLE)
    k.add_band(course, 310.0, 372.0, 5.0, 21.8, 21.8, 0.14, "paving_granite", TINT_SQUARE_INLAY)
    k.add_band(course, 331.0, 351.0, 6.8, 15.0, 15.0, 0.155, "road_brick", TINT_SQUARE_BRICK)
    # Hero anchors
    k.add_prop(course, "pp_town_hall", 346.0, 21.2, 0.0, name_prefix="TownHall")
    k.add_prop(course, "pp_oldtown_fountain", 340.5, 10.2, 0.0, name_prefix="MarketFountain")
    # Continuous back wall closing BOTH sides of Town Hall (340.25..351.75) with windowed end-caps
    k.add_prop(course, "pp_house_2", 323.5, 21.2, 0.0, name_prefix="SquareBackL")
    k.add_prop(course, "pp_oldtown_arcade", 330.6, 21.4, 0.0, name_prefix="SquareBackL")
    k.add_prop(course, "pp_oldtown_terrace_a", 337.4, 21.4, 0.0, name_prefix="SquareBackL")
    k.add_prop(course, "pp_oldtown_terrace_b", 354.8, 21.4, 0.0, name_prefix="SquareBackR")
    k.add_prop(course, "pp_house_2", 361.0, 21.4, 0.0, name_prefix="SquareBackR")
    # Far-side wing at s=373 facing BACKWARD (-s, turn_deg=-90 -> faces +along = backward on left!)
    k.add_prop(course, "pp_house_2", 373.0, 15.6, -90.0, name_prefix="SquareFarWing")
    k.add_prop(course, "pp_house_1", 373.0, 22.8, -90.0, name_prefix="SquareFarWing")
    # 4 lively market stalls in two facing pairs around the fountain (cap <= 4)
    k.add_prop(course, "pp_market_stall", 319.0, 12.6, 18.0, name_prefix="MarketStall")
    k.add_prop(course, "pp_market_stall", 326.5, 14.2, 24.0, name_prefix="MarketStall")
    k.add_prop(course, "pp_market_stall", 353.0, 13.6, -18.0, name_prefix="MarketStall")
    k.add_prop(course, "pp_market_stall", 360.5, 12.2, -28.0, name_prefix="MarketStall")
    # Benches framing the square & trees set BACK so pp_church spire is 100% clear from 315..320 m!
    k.add_prop(course, "pp_bench_planter", 331.0, 5.8, 0.0, name_prefix="Bench")
    k.add_prop(course, "pp_bench_planter", 350.0, 5.8, 0.0, name_prefix="Bench")
    k.add_prop(course, "pp_bench_planter", 364.5, 7.6, -35.0, name_prefix="Bench")
    k.add_prop(course, "pp_harbour_lime_1", 307.5, 16.2, 14.0, name_prefix="SquareTree")
    k.add_prop(course, "pp_harbour_lime_1", 384.5, 21.5, -22.0, name_prefix="SquareTree")
    # Lamps shifted away from Town Hall's clock tower sightline in chase_0320m
    k.add_lamps(course, [308.0, 364.0, 382.0])
    for s, o in [
        (312.5, 4.8), (316.0, 5.4), (321.5, 7.0), (324.5, 9.2),
        (329.0, 8.2), (334.5, 5.0), (337.0, 6.8), (338.5, 5.4),
        (343.5, 5.2), (345.0, 7.8), (348.0, 8.6), (352.5, 7.4),
        (356.0, 5.0), (358.5, 6.6), (362.0, 5.2), (367.5, 5.0),
        (371.0, 6.2), (376.5, 5.2),
    ]:
        k.add_fan(course, s, o)

    # 10L. Church Close Left (386..444, pin 415 L) — R220 left curve
    k = new_kit("old_town_church_close_l", "left", 386.0, 444.0, 415.0)
    k.add_band(course, 386.0, 444.0, 2.4, 3.15, 3.15, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 386.0, 434.0, 3.0, 18.0, 18.0, 0.12, "paving_granite", TINT_FOOTWAY)
    k.add_band(course, 434.0, 444.0, 3.0, 18.0, 13.8, 0.12, "paving_granite", TINT_FOOTWAY)
    k.add_prop(course, "pp_church", 422.0, 15.6, 0.0, name_prefix="Church")
    for ws, wid in [
        (392.0, "pp_stone_wall"),
        (398.2, "pp_stone_wall_continuous"),
        (404.4, "pp_stone_wall_continuous"),
        (410.6, "pp_stone_wall"),
        (432.5, "pp_stone_wall"),
        (438.7, "pp_stone_wall_mossy"),
    ]:
        k.add_prop(course, wid, ws, 6.0, 0.0, name_prefix="ChurchWall")
    # Set trees behind church so 320 m hero shot sees full church nave & red spire!
    k.add_prop(course, "pp_harbour_lime_1", 401.0, 21.5, 10.0, name_prefix="ChurchTree")
    k.add_prop(course, "pp_broadleaf_1", 437.5, 17.5, -18.0, name_prefix="ChurchTree")
    k.add_prop(course, "pp_bench_planter", 408.0, 4.5, 0.0, name_prefix="Bench")
    k.add_lamps(course, [414.0, 431.0])
    for s, o in [(417.0, 4.6), (425.0, 4.6)]:
        k.add_fan(course, s, o)

    # 11L. East Gate & Countryside Exit Left (444..482, pin 463 L) — East Gate at 466 m
    # Wide footway stops inside curtain wall (465.8) -> archway footway (465.8..469.2) -> kerb ramp (469.2..472.4) -> flush gutter taper (472.4..479.0, <482)
    k = new_kit("old_town_east_gate_l", "left", 444.0, 482.0, 463.0)
    k.add_band(course, 444.0, 469.2, 2.4, 3.15, 3.15, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 444.0, 465.8, 3.0, 13.8, 13.8, 0.12, "paving_granite", TINT_FOOTWAY)
    k.add_band(course, 465.8, 469.2, 3.0, 4.15, 4.15, 0.12, "paving_granite", TINT_FOOTWAY)
    k.add_band(course, 469.2, 472.4, 2.4, 3.0, 3.0, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 469.2, 472.4, 3.0, 3.34, 3.34, 0.12, "paving_granite", TINT_GUTTER, lift_hi=0.0)
    k.add_band(course, 472.4, 479.0, 2.4, 3.34, 2.4, 0.0, "paving_granite", TINT_GUTTER)
    k.add_prop(course, "pp_house_1", 451.5, 9.8, 0.0, name_prefix="VergerHouse")
    k.add_prop(course, "pp_stone_wall", 466.0, 10.8, 90.0, name_prefix="EastCurtain")
    k.add_prop(course, "pp_stone_wall_mossy", 466.0, 16.4, 90.0, name_prefix="EastWing")
    k.add_prop(course, "pp_broadleaf_2", 473.5, 14.5, 15.0, name_prefix="OrchardTree")
    k.add_prop(course, "pp_broadleaf_4", 478.5, 19.5, -25.0, name_prefix="OrchardTree")
    k.add_lamps(course, [454.5])
    k.add_fan(course, 458.5, 4.4)

    # =====================================================================
    # RIGHT SIDE (12 kits: 5607 -> 6001.347 / 0 -> 471.5 m)
    # =====================================================================

    # 1R. West Gate & West Alley Right (5602..5672, pin 5637 R)
    k = new_kit("old_town_west_gate_r", "right", 5602.0, 5672.0, 5637.0)
    k.add_band(course, 5603.0, 5609.6, 2.4, 2.4, 3.34, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 5609.6, 5612.8, 2.4, 3.0, 3.0, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 5609.6, 5612.8, 3.0, 3.34, 3.34, 0.0, "paving_granite", TINT_GUTTER, lift_hi=0.12)
    k.add_band(course, 5612.8, 5672.0, 2.4, 3.15, 3.15, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 5612.8, 5616.2, 3.0, 4.15, 4.15, 0.12, "paving_granite", TINT_FOOTWAY)
    k.add_band(course, 5616.2, 5672.0, 3.0, 13.8, 13.8, 0.12, "paving_granite", TINT_FOOTWAY)
    k.add_alley(course, 5658.0, width=4.6, depth=28.0, tree_id="pp_broadleaf_1", rear_house=None)
    # 2-segment fortified curtain wall + asymmetric autumn/broadleaf pair
    k.add_prop(course, "pp_stone_wall", 5616.0, 10.8, 90.0, name_prefix="CurtainWall")
    k.add_prop(course, "pp_stone_wall_mossy", 5616.0, 16.4, 90.0, name_prefix="CurtainWing")
    k.add_prop(course, "pp_broadleaf_2", 5609.0, 16.5, -18.0, name_prefix="GateTree")
    k.add_prop(course, "pp_broadleaf_4", 5603.5, 21.0, 22.0, name_prefix="GateMaple")
    # Windowed pp_house_1 at West Gate AND windowed pp_house_2 at West Alley!
    k.pack_terrace(
        course, 5621.5, 5655.0,
        ["pp_house_1", "pp_oldtown_terrace_b", "pp_oldtown_arcade",
         "pp_oldtown_terrace_a", "pp_house_2"],
        facade_out=5.45, stagger=[0.0, -0.15, 0.0, 0.15, 0.0],
    )
    # Past West Alley (5661..5672): windowed pp_house_2 + pp_house_1 (zero blank wall!)
    k.add_prop(course, "pp_house_2", 5665.5, 5.45 + FRONT_HALF_D["pp_house_2"], 0.0, name_prefix="AlleyCorner")
    k.add_lamps(course, [5644.0, 5665.0])
    for s, o in [(5628.0, 4.4), (5648.0, 4.3)]:
        k.add_fan(course, s, o)

    # 2R. Guild Street Right (5672..5756, pin 5714 R) — bunting at 5720 m
    k = new_kit("old_town_guild_r", "right", 5672.0, 5756.0, 5714.0)
    k.add_standard_paving(course, 5672.0, 5756.0, 13.8)
    k.pack_terrace(
        course, 5670.5, 5714.5,
        ["pp_house_1", "pp_oldtown_arcade", "pp_house_3",
         "pp_oldtown_terrace_a", "pp_shop_bike"],
        facade_out=5.45, stagger=[0.0, 0.0, 0.0, -0.15, 0.0],
    )
    # Garden court under bunting span at 5720 m (5715..5725)
    k.add_garden_court(course, 5720.0, width_walls=1, tree_id="pp_broadleaf_2", bench=False, wall_out=7.2)
    # Starts with windowed pp_house_2 on garden side (fixes chase_5700m blank wall!) & ends with windowed pp_house_1 at Courtyard Pocket!
    k.pack_terrace(
        course, 5725.5, 5756.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_b",
         "pp_oldtown_terrace_a", "pp_house_1"],
        facade_out=5.50, stagger=[0.0, 0.0, -0.15, 0.1, 0.0],
    )
    k.add_lamps(course, [5698.0, 5736.0])
    for s, o in [(5688.0, 4.4), (5732.0, 4.3), (5744.0, 4.5)]:
        k.add_fan(course, s, o)

    # 3R. Courtyard Pocket & Inner Bend Right (5756..5856, pin 5806 R) — R240 right starts ~5787, bunting 5845
    k = new_kit("old_town_courtyard_r", "right", 5756.0, 5856.0, 5806.0)
    k.add_standard_paving(course, 5756.0, 5856.0, 13.8)
    k.add_band(course, 5756.0, 5782.0, 13.5, 20.5, 20.5, 0.02, "road_cobble", TINT_COURTYARD)
    # Recessed Courtyard Pocket (5758..5780): windowed pp_house_2 & pp_house_1 at rear (zero blank walls!)
    k.add_prop(course, "pp_house_2", 5763.5, 14.4, 0.0, name_prefix="PocketHouse")
    k.add_prop(course, "pp_house_1", 5772.0, 14.2, 0.0, name_prefix="PocketHouse")
    k.add_prop(course, "pp_harbour_lime_1", 5767.5, 8.2, 15.0, name_prefix="PocketLime")
    k.add_prop(course, "pp_bench_planter", 5762.5, 4.9, 0.0, name_prefix="Bench")
    k.add_prop(course, "pp_bench_planter", 5773.5, 4.9, 0.0, name_prefix="Bench")
    # Curved inside-of-R240 frontage (5782..5840): capped at BOTH ends by windowed pp_house_2!
    k.pack_terrace(
        course, 5782.0, 5840.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_b",
         "pp_oldtown_terrace_a", "pp_oldtown_arcade", "pp_oldtown_terrace_b",
         "pp_house_2"],
        facade_out=5.55, stagger=[0.0, 0.0, 0.15, -0.1, 0.0, -0.1, 0.0],
    )
    k.add_garden_court(course, 5848.0, width_walls=2, tree_id="pp_harbour_lime_1", bench=False, wall_out=7.2)
    k.add_lamps(course, [5768.0, 5800.0, 5832.0])
    for s, o in [(5760.0, 4.6), (5770.0, 5.2), (5776.0, 4.7), (5812.0, 4.4), (5820.0, 4.6)]:
        k.add_fan(course, s, o)

    # 4R. Finish Boulevard Right (5856..5954, pin 5905 R) — exits R240 ~5891
    k = new_kit("old_town_finish_r", "right", 5856.0, 5954.0, 5905.0)
    k.add_standard_paving(course, 5856.0, 5954.0, 13.8)
    # Capped at garden side (5856) by windowed pp_house_2 and before garden (5905) by windowed pp_house_1
    k.pack_terrace(
        course, 5856.0, 5905.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_house_3",
         "pp_oldtown_terrace_b", "pp_oldtown_terrace_a", "pp_house_1"],
        facade_out=5.45, stagger=[0.0, 0.0, 0.1, -0.15, 0.1, 0.0],
    )
    k.add_garden_court(course, 5912.0, width_walls=2, tree_id="pp_broadleaf_2", bench=True, wall_out=6.4)
    # Capped by windowed pp_shop_bakery on garden side, continues cleanly into 5R
    k.pack_terrace(
        course, 5919.0, 5954.0,
        ["pp_shop_bakery", "pp_oldtown_terrace_b", "pp_oldtown_arcade",
         "pp_oldtown_terrace_a", "pp_house_2"],
        facade_out=5.55, stagger=[0.0, -0.15, 0.0, 0.15, 0.0],
    )
    k.add_lamps(course, [5866.0, 5896.0, 5928.0])
    for s, o in [
        (5878.0, 4.3), (5920.0, 4.3), (5924.0, 4.6),
        (5934.0, 4.3), (5938.0, 4.6), (5948.0, 4.2),
    ]:
        k.add_fan(course, s, o)

    # 5R. Start/Finish Plazetta Right (5954..6001.347/0..42, pin 5998 R) — Start Arch at 18 m
    k = new_kit("old_town_start_plaza_r", "right", 5954.0, 42.0, 5998.0)
    k.add_standard_paving(course, 5954.0, 42.0, 15.0)
    # Sprint finish block (5954..5997.5): windowed caps at both ends
    k.pack_terrace(
        course, 5954.0, 5997.5,
        ["pp_house_1", "pp_oldtown_arcade", "pp_shop_bike",
         "pp_oldtown_terrace_a", "pp_house_2"],
        facade_out=5.95, stagger=[0.0, 0.0, 0.1, -0.1, 0.0],
    )
    # Setback Start Arch Plazetta (0..36 m): ALL windowed-side buildings!
    k.add_prop(course, "pp_house_2", 5.0, 11.8, 0.0, name_prefix="PlazettaRow")
    k.add_prop(course, "pp_house_3", 18.0, 12.8, 180.0, name_prefix="ArchBackdrop")
    k.add_prop(course, "pp_house_1", 29.0, 10.6, 0.0, name_prefix="LaunchHouse")
    k.add_prop(course, "pp_house_2", 36.8, 10.1, 0.0, name_prefix="LaunchHouse")
    k.add_prop(course, "pp_bench_planter", 5992.0, 4.9, 0.0, name_prefix="Bench")
    k.add_prop(course, "pp_bench_planter", 31.0, 4.8, 0.0, name_prefix="Bench")
    k.add_lamps(course, [5958.0, 5986.0, 28.0])
    for s, o in [
        (5966.0, 4.3), (5970.0, 4.6), (5980.0, 4.3), (5984.0, 4.6),
        (5996.0, 4.4), (2.0, 4.6), (6.0, 4.3), (26.0, 4.5), (37.0, 4.6),
    ]:
        k.add_fan(course, s, o)

    # 6R. Old High Street & South Alley Right (42..122, pin 82 R)
    k = new_kit("old_town_high_street_r", "right", 42.0, 122.0, 82.0)
    k.add_standard_paving(course, 42.0, 122.0, 13.8)
    k.add_alley(course, 80.0, width=4.6, depth=28.0, tree_id="pp_broadleaf_2", rear_house=None)
    # Block 1 (41..77): windowed caps at BOTH ends
    k.pack_terrace(
        course, 41.0, 77.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_a",
         "pp_oldtown_terrace_b", "pp_house_2"],
        facade_out=5.45, stagger=[0.0, 0.0, -0.15, 0.1, 0.0],
    )
    # Block 2 (83..113.5): windowed caps at BOTH ends
    k.pack_terrace(
        course, 83.0, 113.5,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_b", "pp_house_1"],
        facade_out=5.45, stagger=[0.0, 0.0, 0.15, 0.0],
    )
    k.add_garden_court(course, 117.5, width_walls=1, tree_id="pp_broadleaf_1", bench=False, wall_out=6.4)
    k.add_lamps(course, [52.0, 86.0, 114.0])
    for s, o in [(60.0, 4.3), (63.5, 4.6), (96.0, 4.3), (100.0, 4.6)]:
        k.add_fan(course, s, o)

    # 7R. Bend Inner Right (122..196, pin 159 R) — inside R240 -> R115 (173 m), bunting at 160 m
    k = new_kit("old_town_bend_inner_r", "right", 122.0, 196.0, 159.0)
    k.add_standard_paving(course, 122.0, 196.0, 13.8)
    k.pack_terrace(
        course, 122.0, 155.5,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_a", "pp_house_2"],
        facade_out=5.55, stagger=[0.0, 0.0, -0.15, 0.0],
    )
    k.add_garden_court(course, 160.5, width_walls=1, tree_id="pp_harbour_lime_1", bench=False, wall_out=7.2)
    k.pack_terrace(
        course, 166.0, 196.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_b", "pp_house_2"],
        facade_out=5.55, stagger=[0.0, 0.0, 0.1, 0.0],
    )
    k.add_lamps(course, [142.0, 174.0])
    for s, o in [(132.0, 4.3), (168.0, 4.4), (171.0, 4.6)]:
        k.add_fan(course, s, o)

    # 8R. Tanners' Nook Right (196..260, pin 228 R) — inside R115 apex (205..222 m)
    k = new_kit("old_town_tanners_nook_r", "right", 196.0, 260.0, 228.0)
    k.add_standard_paving(course, 196.0, 260.0, 13.8)
    k.add_band(course, 200.0, 226.0, 13.5, 20.5, 20.5, 0.02, "road_cobble", TINT_COURTYARD)
    k.add_prop(course, "pp_stone_wall", 206.0, 9.8, 0.0, name_prefix="NookWall")
    k.add_prop(course, "pp_stone_wall_continuous", 213.0, 9.8, 0.0, name_prefix="NookWall")
    k.add_prop(course, "pp_stone_wall", 220.0, 9.8, 0.0, name_prefix="NookWall")
    k.add_prop(course, "pp_broadleaf_1", 212.0, 7.6, 12.0, name_prefix="NookTree")
    k.add_prop(course, "pp_house_1", 213.0, 15.6, 0.0, name_prefix="NookHouse")
    k.add_prop(course, "pp_bench_planter", 216.0, 5.1, 0.0, name_prefix="Bench")
    # Windowed cap at Tanners' Nook (227), flush right to 260 seam abutting 9R!
    k.pack_terrace(
        course, 227.0, 260.0,
        ["pp_house_2", "pp_oldtown_arcade", "pp_oldtown_terrace_b", "pp_house_2"],
        facade_out=5.55, stagger=[0.0, 0.0, -0.15, 0.0], align="right",
    )
    k.add_lamps(course, [202.0, 232.0])
    for s, o in [(208.0, 4.7), (211.0, 5.1), (242.0, 4.3)]:
        k.add_fan(course, s, o)

    # 9R. Market Approach Right (260..308, pin 284 R) — exits R240 at 296 m
    k = new_kit("old_town_market_approach_r", "right", 260.0, 308.0, 284.0)
    k.add_standard_paving(course, 260.0, 308.0, 13.8)
    k.pack_terrace(
        course, 260.0, 308.0,
        ["pp_oldtown_terrace_a", "pp_oldtown_terrace_b", "pp_oldtown_arcade",
         "pp_oldtown_terrace_a", "pp_oldtown_terrace_b", "pp_oldtown_arcade",
         "pp_oldtown_terrace_a"],
        facade_out=5.50, stagger=[0.0, 0.15, 0.0, -0.15, 0.1, 0.0, 0.0], align="right",
    )
    k.add_lamps(course, [262.0, 292.0])
    for s, o in [(274.0, 4.3), (277.0, 4.6), (298.0, 4.3)]:
        k.add_fan(course, s, o)

    # 10R. Market Row Right (308..386, pin 347 R) — HERO RIGHT BACKDROP opposite Market Square
    k = new_kit("old_town_market_row_r", "right", 308.0, 386.0, 347.0)
    k.add_standard_paving(course, 308.0, 386.0, 13.8)
    k.pack_terrace(
        course, 308.0, 384.0,
        ["pp_oldtown_terrace_b", "pp_shop_bike", "pp_oldtown_arcade",
         "pp_oldtown_terrace_a", "pp_house_1", "pp_oldtown_arcade",
         "pp_shop_bakery", "pp_oldtown_terrace_b", "pp_oldtown_arcade",
         "pp_oldtown_terrace_a"],
        facade_out=5.50, stagger=[0.0, 0.1, 0.0, -0.15, 0.1, 0.0, 0.15, -0.15, 0.0, 0.0], align="left",
    )
    k.add_prop(course, "pp_bench_planter", 330.0, 4.4, 0.0, name_prefix="Bench")
    k.add_prop(course, "pp_bench_planter", 362.0, 4.4, 0.0, name_prefix="Bench")
    k.add_lamps(course, [320.0, 346.0, 372.0])
    for s, o in [
        (314.0, 4.3), (317.0, 4.6), (325.0, 4.3), (336.0, 4.4),
        (340.0, 4.6), (350.0, 4.3), (354.0, 4.6), (366.0, 4.3),
        (376.0, 4.4), (380.0, 4.6),
    ]:
        k.add_fan(course, s, o)

    # 11R. Millers' Row Right (386..444, pin 415 R) — sweeping outside of R220 left bend
    k = new_kit("old_town_millers_row_r", "right", 386.0, 444.0, 415.0)
    k.add_standard_paving(course, 386.0, 444.0, 13.8)
    k.pack_terrace(
        course, 382.0, 444.0,
        ["pp_house_3", "pp_oldtown_terrace_a", "pp_oldtown_arcade",
         "pp_oldtown_terrace_b", "pp_oldtown_arcade", "pp_house_1"],
        facade_out=5.45, stagger=[0.1, -0.15, 0.0, 0.15, 0.0, 0.0], align="left",
    )
    k.add_lamps(course, [402.0, 434.0])
    for s, o in [(396.0, 4.4), (424.0, 4.3), (427.0, 4.6)]:
        k.add_fan(course, s, o)

    # 12R. East Gate & Countryside Exit Right (444..482, pin 463 R) — East Gate at 466 m
    # Wide footway stops inside curtain wall (465.8) -> archway footway (465.8..469.2) -> kerb ramp (469.2..472.4) -> flush gutter taper (472.4..479.0, <482)
    k = new_kit("old_town_east_gate_r", "right", 444.0, 482.0, 463.0)
    k.add_band(course, 444.0, 469.2, 2.4, 3.15, 3.15, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 444.0, 465.8, 3.0, 13.8, 13.8, 0.12, "paving_granite", TINT_FOOTWAY)
    k.add_band(course, 465.8, 469.2, 3.0, 4.15, 4.15, 0.12, "paving_granite", TINT_FOOTWAY)
    k.add_band(course, 469.2, 472.4, 2.4, 3.0, 3.0, 0.0, "paving_granite", TINT_GUTTER)
    k.add_band(course, 469.2, 472.4, 3.0, 3.34, 3.34, 0.12, "paving_granite", TINT_GUTTER, lift_hi=0.0)
    k.add_band(course, 472.4, 479.0, 2.4, 3.34, 2.4, 0.0, "paving_granite", TINT_GUTTER)
    k.add_prop(course, "pp_house_2", 451.5, 10.1, 0.0, name_prefix="GateCottage")
    k.add_prop(course, "pp_stone_wall", 466.0, 10.8, 90.0, name_prefix="EastCurtain")
    k.add_prop(course, "pp_stone_wall_mossy", 466.0, 16.4, 90.0, name_prefix="EastWing")
    k.add_prop(course, "pp_harbour_lime_1", 473.5, 14.5, -15.0, name_prefix="OrchardTree")
    k.add_prop(course, "pp_broadleaf_1", 478.5, 19.5, 20.0, name_prefix="OrchardTree")
    k.add_lamps(course, [454.5])
    k.add_fan(course, 458.5, 4.4)

    # Build pins list (must match courses/millbrook_crossing/cityscape.rs exactly)
    pins: list[dict[str, Any]] = []
    for ks in kits:
        pins.append({
            "id": ks.kit_id,
            "distance_m": r3(ks.pin_s),
            "side": ks.side,
            "road_m": 10.0,
            "footprint_m": 14.0,
            "parallel_to_road": False,
        })
    for gm in GATE_MS:
        pins.append({
            "id": "old_town_gate",
            "distance_m": r3(gm),
            "side": "span",
            "road_m": 0.0,
            "footprint_m": 16.0,
            "parallel_to_road": True,
        })
    for bm in BUNTING_MS:
        pins.append({
            "id": "bunting",
            "distance_m": r3(bm),
            "side": "span",
            "road_m": 0.0,
            "footprint_m": 14.0,
            "parallel_to_road": True,
        })
    return kits, pins


# ---------------------------------------------------------------------------
# World-space geometry & comprehensive validation
# ---------------------------------------------------------------------------

def model_to_world_xz(wx: float, wz: float, yaw: float, lx: float, lz: float) -> tuple[float, float]:
    sy, cy = math.sin(yaw), math.cos(yaw)
    return (wx + lx * cy + lz * sy, wz - lx * sy + lz * cy)


def rect_corners_world(
    wx: float, wz: float, yaw: float, rect: tuple[float, float, float, float], pad: float = 0.0
) -> list[tuple[float, float]]:
    mnx, mxx, mnz, mxz = rect[0] - pad, rect[1] + pad, rect[2] - pad, rect[3] + pad
    return [
        model_to_world_xz(wx, wz, yaw, mnx, mnz),
        model_to_world_xz(wx, wz, yaw, mxx, mnz),
        model_to_world_xz(wx, wz, yaw, mxx, mxz),
        model_to_world_xz(wx, wz, yaw, mnx, mxz),
    ]


def sat_penetration(poly_a: list[tuple[float, float]], poly_b: list[tuple[float, float]]) -> float:
    min_pen = float("inf")
    for poly in (poly_a, poly_b):
        for i in range(4):
            p0 = poly[i]
            p1 = poly[(i + 1) % 4]
            ex, ez = p1[0] - p0[0], p1[1] - p0[1]
            length = math.hypot(ex, ez)
            if length < 1.0e-9:
                continue
            nx, nz = -ez / length, ex / length
            a_proj = [p[0] * nx + p[1] * nz for p in poly_a]
            b_proj = [p[0] * nx + p[1] * nz for p in poly_b]
            overlap = min(max(a_proj), max(b_proj)) - max(min(a_proj), min(b_proj))
            if overlap <= 0.0:
                return overlap
            if overlap < min_pen:
                min_pen = overlap
    return min_pen


def point_in_obb(px: float, pz: float, wx: float, wz: float, yaw: float, rect: tuple[float, float, float, float], pad: float) -> bool:
    dx, dz = px - wx, pz - wz
    sy, cy = math.sin(yaw), math.cos(yaw)
    lx = dx * cy - dz * sy
    lz = dx * sy + dz * cy
    return (rect[0] - pad <= lx <= rect[1] + pad) and (rect[2] - pad <= lz <= rect[3] + pad)


def seg_intersects_poly(a: tuple[float, float], b: tuple[float, float], poly: list[tuple[float, float]]) -> bool:
    def cross(o: tuple[float, float], p: tuple[float, float], q: tuple[float, float]) -> float:
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])

    def seg_seg(p1: tuple[float, float], p2: tuple[float, float], q1: tuple[float, float], q2: tuple[float, float]) -> bool:
        d1 = cross(q1, q2, p1)
        d2 = cross(q1, q2, p2)
        d3 = cross(p1, p2, q1)
        d4 = cross(p1, p2, q2)
        return ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0))

    for i in range(4):
        if seg_seg(a, b, poly[i], poly[(i + 1) % 4]):
            return True
    return False


def validate_world(
    course: CourseCenterline,
    kits: list[KitSpec],
    rects: dict[str, tuple[float, float, float, float]],
) -> int:
    road_pts = course.town_points_xz()
    issues = 0

    def min_road_dist(x: float, z: float) -> float:
        best2 = float("inf")
        for rx, rz in road_pts:
            d2 = (x - rx) ** 2 + (z - rz) ** 2
            if d2 < best2:
                best2 = d2
        return math.sqrt(best2)

    all_props: list[dict[str, Any]] = []
    all_fans: list[dict[str, Any]] = []
    counts: dict[str, int] = {}

    for ks in kits:
        span_len = course.wrap_delta(ks.s_end - ks.s_start)
        if span_len > 105.0:
            print(f"WARN kit-length: {ks.kit_id} is {span_len:.1f}m > 105m")
        for p in ks.props:
            pid = p["id"]
            counts[pid] = counts.get(pid, 0) + 1
            s = course.wrap_s(ks.pin_s + (p["along"] if ks.side == "right" else -p["along"]))
            wx, wz = course.world_xz(s, ks.side, p["out"])
            yaw = course.prop_yaw(s, ks.side, p.get("turn_deg", 0.0))
            if "footprint" in p:
                hx, hz = p["footprint"]
                rect = (-hx, hx, -hz, hz)
            else:
                rect = rects[pid]
            corners = rect_corners_world(wx, wz, yaw, rect)
            min_d = float("inf")
            for i in range(4):
                c0, c1 = corners[i], corners[(i + 1) % 4]
                steps = max(1, math.ceil(math.hypot(c1[0] - c0[0], c1[1] - c0[1]) / 0.8))
                for step in range(steps + 1):
                    t = step / steps
                    d = min_road_dist(c0[0] + (c1[0] - c0[0]) * t, c0[1] + (c1[1] - c0[1]) * t)
                    if d < min_d:
                        min_d = d
            if min_d < 3.2:
                print(f"ERROR road-clearance: {ks.kit_id}/{p['name']} ({pid}) s={s:.1f} out={p['out']:.2f} min_d={min_d:.2f}m < 3.2m")
                issues += 1
            if pid in BUILDING_IDS and p["out"] > 26.0:
                print(f"ERROR flat-terrain: {ks.kit_id}/{p['name']} out={p['out']:.2f}m > 26m")
                issues += 1
            if pid in BUILDING_IDS and p["out"] <= 13.5:
                on_terrace = any(
                    b.get("lift", 0.0) >= 0.11
                    and b["from"] - 0.1 <= p["along"] <= b["to"] + 0.1
                    and b["inner"] <= p["out"] <= max(b["outer"], b.get("outer_end", b["outer"]))
                    for b in ks.paving
                )
                if not on_terrace:
                    print(f"ERROR off-terrace: {ks.kit_id}/{p['name']} along={p['along']} out={p['out']}")
                    issues += 1
            all_props.append({
                "kit": ks.kit_id, "side": ks.side, "s": s, "out": p["out"],
                "name": p["name"], "id": pid, "wx": wx, "wz": wz, "yaw": yaw,
                "rect": rect, "corners": corners,
            })
        for along, out in ks.fans:
            s = course.wrap_s(ks.pin_s + (along if ks.side == "right" else -along))
            wx, wz = course.world_xz(s, ks.side, out)
            rd = min_road_dist(wx, wz)
            if rd < 3.8:
                print(f"ERROR fan-road: {ks.kit_id} s={s:.1f} out={out:.2f} rd={rd:.2f}m < 3.8m")
                issues += 1
            all_fans.append({"kit": ks.kit_id, "side": ks.side, "s": s, "out": out, "wx": wx, "wz": wz})

    counts["pp_oldtown_gate"] = len(GATE_MS)
    counts["pp_bunting_span"] = len(BUNTING_MS)
    span_obstacles: list[dict[str, Any]] = []
    for gi, gm in enumerate(GATE_MS):
        (gx, gz), (tx, tz) = course.pos_tan(gm)
        yaw = math.atan2(tx, tz)
        for sign, tag in ((-1.0, "L"), (1.0, "R")):
            rect = (4.1, 7.8, -3.2, 3.2) if sign > 0 else (-7.8, -4.1, -3.2, 3.2)
            span_obstacles.append({
                "kit": "old_town_gate", "side": "span", "s": gm, "out": 6.0,
                "name": f"Gate{gi}_{tag}", "id": "pp_oldtown_gate",
                "wx": gx, "wz": gz, "yaw": yaw, "rect": rect,
                "corners": rect_corners_world(gx, gz, yaw, rect),
            })
    (ax, az), (atx, atz) = course.pos_tan(START_ARCH_M)
    ayaw = math.atan2(atx, atz)
    for sign, tag in ((-1.0, "L"), (1.0, "R")):
        rect = (3.8, 5.2, -1.8, 1.8) if sign > 0 else (-5.2, -3.8, -1.8, 1.8)
        span_obstacles.append({
            "kit": "start_arch", "side": "span", "s": START_ARCH_M, "out": 4.5,
            "name": f"StartArchPier_{tag}", "id": "pp_start_arch",
            "wx": ax, "wz": az, "yaw": ayaw, "rect": rect,
            "corners": rect_corners_world(ax, az, ayaw, rect),
        })
    for bi, bm in enumerate(BUNTING_MS):
        (bx, bz), (btx, btz) = course.pos_tan(bm)
        byaw = math.atan2(btx, btz)
        for sign, tag in ((-1.0, "L"), (1.0, "R")):
            rect = (5.4, 6.1, -0.45, 0.45) if sign > 0 else (-6.1, -5.4, -0.45, 0.45)
            span_obstacles.append({
                "kit": "bunting", "side": "span", "s": bm, "out": 5.8,
                "name": f"BuntingPole{bi}_{tag}", "id": "pp_bunting_span",
                "wx": bx, "wz": bz, "yaw": byaw, "rect": rect,
                "corners": rect_corners_world(bx, bz, byaw, rect),
            })

    # Check prop-vs-prop overlaps
    for i in range(len(all_props)):
        a = all_props[i]
        for j in range(i + 1, len(all_props)):
            b = all_props[j]
            if math.hypot(a["wx"] - b["wx"], a["wz"] - b["wz"]) > 22.0:
                continue
            pen = sat_penetration(a["corners"], b["corners"])
            if pen <= 0.01:
                continue
            both_abut = (a["id"] in ABUTTABLE_IDS) and (b["id"] in ABUTTABLE_IDS) and (a["side"] == b["side"])
            both_walls = (a["id"] in WALL_IDS) and (b["id"] in WALL_IDS)
            if both_abut and pen <= 0.55:
                continue
            if both_walls and pen <= 0.65:
                continue
            print(
                f"ERROR overlap ({pen:.2f}m): {a['kit']}/{a['name']}({a['id']} s={a['s']:.1f} o={a['out']:.1f}) "
                f"<-> {b['kit']}/{b['name']}({b['id']} s={b['s']:.1f} o={b['out']:.1f})"
            )
            issues += 1

    # Check exposed blank party walls on EVERY terrace_a, terrace_b, arcade across kit boundaries!
    buildings = [p for p in all_props if p["id"] in BUILDING_IDS]
    for b in buildings:
        if b["id"] not in BLANK_PARTY_WALL_IDS:
            continue
        hx = b["rect"][1]
        for side_sign, side_lbl in ((-1.0, "-X"), (1.0, "+X")):
            probe_x, probe_z = model_to_world_xz(b["wx"], b["wz"], b["yaw"], side_sign * (hx + 0.55), 0.0)
            covered = False
            for other in buildings:
                if other is b:
                    continue
                if math.hypot(probe_x - other["wx"], probe_z - other["wz"]) > 14.0:
                    continue
                if point_in_obb(probe_x, probe_z, other["wx"], other["wz"], other["yaw"], other["rect"], pad=0.75):
                    covered = True
                    break
            if not covered:
                print(
                    f"ERROR exposed-party-wall ({side_lbl}): {b['kit']}/{b['name']}({b['id']} s={b['s']:.1f} o={b['out']:.1f})"
                )
                issues += 1

    # Check street props against spanning piers/poles
    for p in all_props:
        for obs in span_obstacles:
            if math.hypot(p["wx"] - obs["wx"], p["wz"] - obs["wz"]) > 20.0:
                continue
            pen = sat_penetration(p["corners"], obs["corners"])
            if pen <= 0.01:
                continue
            if obs["id"] == "pp_oldtown_gate" and p["id"] in WALL_IDS and pen <= 0.60:
                continue
            print(
                f"ERROR span-collision ({pen:.2f}m): {p['kit']}/{p['name']}({p['id']} s={p['s']:.1f} o={p['out']:.1f}) "
                f"<-> {obs['name']}"
            )
            issues += 1

    # Check fans inside any prop or spanning pier
    for fan in all_fans:
        for p in all_props + span_obstacles:
            if math.hypot(fan["wx"] - p["wx"], fan["wz"] - p["wz"]) > 16.0:
                continue
            if point_in_obb(fan["wx"], fan["wz"], p["wx"], p["wz"], p["yaw"], p["rect"], pad=0.40):
                print(
                    f"ERROR fan-in-prop: {fan['kit']} fan(s={fan['s']:.1f}, out={fan['out']:.2f}) "
                    f"inside {p['kit']}/{p['name']}({p['id']})"
                )
                issues += 1

    # Check paving seam continuity between consecutive kits on each side
    for side in ("left", "right"):
        side_kits = [ks for ks in kits if ks.side == side]
        for idx in range(len(side_kits) - 1):
            a, b = side_kits[idx], side_kits[idx + 1]
            if abs(course.wrap_delta(a.s_end - b.s_start)) > 0.01:
                print(f"ERROR seam-gap ({side}): {a.kit_id} ends {a.s_end} != {b.kit_id} starts {b.s_start}")
                issues += 1

    # Check hero sightlines from s=318 m (camera at out=0) to Fountain, TownHall, Church (against buildings AND trees!)
    cam_xz, _ = course.pos_tan(318.0)
    blockers = [p for p in all_props if p["id"] in BUILDING_IDS or p["id"].startswith("pp_harbour_lime") or p["id"].startswith("pp_broadleaf")]
    hero_targets = {p["name"]: p for p in all_props if p["id"] in {"pp_oldtown_fountain", "pp_town_hall", "pp_church"}}
    for tname, tp in hero_targets.items():
        for bl in blockers:
            if bl["name"] == tname:
                continue
            # Use 3.0 m canopy radius for trees on the hero church/townhall sightline
            if bl["id"].startswith("pp_harbour_lime") or bl["id"].startswith("pp_broadleaf"):
                poly = rect_corners_world(bl["wx"], bl["wz"], bl["yaw"], (-2.8, 2.8, -2.8, 2.8))
            else:
                poly = bl["corners"]
            if seg_intersects_poly(cam_xz, (tp["wx"], tp["wz"]), poly):
                print(f"ERROR hero-sightline: {bl['kit']}/{bl['name']}({bl['id']}) blocks 318m -> {tname}")
                issues += 1

    total_buildings = sum(counts.get(bid, 0) for bid in BUILDING_IDS)
    print("\n=== Old Town Totals ===")
    for aid in sorted(counts):
        tag = " [building]" if aid in BUILDING_IDS else ""
        print(f"  {aid:26s}: {counts[aid]:3d}{tag}")
    print(f"  {'TOTAL BUILDINGS':26s}: {total_buildings:3d} (target 150-180)")
    print(f"  {'TOTAL FANS':26s}: {len(all_fans):3d} (cap <= 120)")
    print(f"  {'TOTAL STREET KITS':26s}: {len(kits):3d} + 1 gate kit")
    print(f"  {'VALIDATION ISSUES':26s}: {issues:3d}")
    return issues


# ---------------------------------------------------------------------------
# JSON formatting (one prop or band per line, atomic writes)
# ---------------------------------------------------------------------------

def format_street_kit(ks: KitSpec) -> str:
    lines = [
        "{",
        f'  "id": {json.dumps(ks.kit_id)},',
        '  "skip_terrain_pad": true,',
        '  "ops": [',
        "    {",
        '      "op": "street",',
        '      "paving": [',
    ]
    for i, b in enumerate(ks.paving):
        comma = "," if i + 1 < len(ks.paving) else ""
        lines.append(f"        {json.dumps(b, separators=(', ', ': '))}{comma}")
    lines.append("      ],")
    lines.append('      "props": [')
    for i, p in enumerate(ks.props):
        comma = "," if i + 1 < len(ks.props) else ""
        lines.append(f"        {json.dumps(p, separators=(', ', ': '))}{comma}")
    lines.append("      ],")
    lines.append('      "fans": [')
    for i, f_xy in enumerate(ks.fans):
        comma = "," if i + 1 < len(ks.fans) else ""
        lines.append(f"        {json.dumps(f_xy, separators=(', ', ': '))}{comma}")
    lines.extend([
        "      ]",
        "    }",
        "  ]",
        "}",
        "",
    ])
    return "\n".join(lines)


def format_gate_kit() -> str:
    return (
        "{\n"
        '  "id": "old_town_gate",\n'
        '  "spans_road": true,\n'
        '  "snap_to_centerline": true,\n'
        '  "aliases": [],\n'
        '  "props": [\n'
        '    {"name": "OldTownGate", "id": "pp_oldtown_gate", "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0, "scale": 1.0}\n'
        "  ]\n"
        "}\n"
    )


def pin_tuple(pin: dict[str, Any]) -> tuple[str, float, str, float, float, bool]:
    return (
        pin["id"],
        r3(pin["distance_m"]),
        pin["side"],
        r3(pin["road_m"]),
        r3(pin["footprint_m"]),
        bool(pin["parallel_to_road"]),
    )


def is_old_town_route_pin(pin: dict[str, Any]) -> bool:
    pid = pin.get("id", "")
    return pid.startswith("old_town_") or pid == "bunting"


def compare_route_pins(route_landmarks: list[dict[str, Any]], pins: list[dict[str, Any]]) -> int:
    expected = sorted(pin_tuple(p) for p in pins)
    actual = sorted(pin_tuple(p) for p in route_landmarks if is_old_town_route_pin(p))
    issues = 0
    if len(expected) != len(actual):
        print(
            f"ERROR route-pins-count: expected {len(expected)} old-town landmarks, "
            f"route has {len(actual)}"
        )
        issues += 1
    for row in expected:
        if row not in actual:
            print(f"ERROR route-pin-missing: {row}")
            issues += 1
    for row in actual:
        if row not in expected:
            print(f"ERROR route-pin-extra: {row}")
            issues += 1
    if not issues:
        print("Route old-town landmark pins match generator output.")
    return issues


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    json.loads(text)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def main() -> int:
    route = json.loads(ROUTE_PATH.read_text(encoding="utf-8"))
    course = CourseCenterline(route["centerline"])
    print(f"Loaded Millbrook centreline: lap_m={course.lap_m:.3f} m ({len(course.points)} smoothed samples)")
    rects = load_manifest_rects()
    kits, pins = build_town(course)
    issues = validate_world(course, kits, rects)
    issues += compare_route_pins(route.get("landmarks", []), pins)

    atomic_write(KITS_DIR / "old_town_gate.json", format_gate_kit())
    for ks in kits:
        atomic_write(KITS_DIR / f"{ks.kit_id}.json", format_street_kit(ks))

    print(f"Wrote {len(kits) + 1} kit files to {KITS_DIR.relative_to(ROOT)}")
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
