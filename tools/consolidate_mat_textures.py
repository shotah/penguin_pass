#!/usr/bin/env python3
"""One-off: dedupe per-model textures into mat_*.png and remap glTF URIs."""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEX_DIR = ROOT / "godot/assets/penguin-pass/textures"
MODELS_DIR = ROOT / "godot/assets/penguin-pass/models"
MANIFESTS_DIR = ROOT / "godot/assets/manifests"

CONSOLIDATION: list[tuple[str, list[str]]] = [
    (
        "mat_alpine_stone.png",
        [
            "shop_bakery_stone.png",
            "shop_bike_stone.png",
            "town_hall_stone.png",
            "watermill_stone.png",
            "quay_wall_stone.png",
            "bench_planter_stone.png",
            "street_lamp_stone.png",
            "bunting_span_stone.png",
            "dock_boat_stone.png",
            "bridge_covered_stone.png",
            "bridge_truss_stone.png",
            "house_stone.png",
            "church_stone.png",
            "farmhouse_stone.png",
            "winery_stone.png",
            "start_arch_stone.png",
            "road_props_stone.png",
            "village_props_stone.png",
        ],
    ),
    (
        "mat_alpine_wood.png",
        [
            "shop_bakery_wood.png",
            "shop_bike_wood.png",
            "town_hall_wood.png",
            "watermill_wood.png",
            "bench_planter_wood.png",
            "bunting_span_wood.png",
            "dock_boat_wood.png",
            "market_stall_wood.png",
            "bridge_covered_timber.png",
            "house_timber.png",
            "church_timber.png",
            "farmhouse_timber.png",
            "winery_timber.png",
            "start_arch_timber.png",
            "road_props_timber.png",
            "fence_timber.png",
        ],
    ),
    (
        "mat_alpine_plaster.png",
        [
            "shop_bakery_plaster.png",
            "shop_bike_plaster.png",
            "town_hall_plaster.png",
            "watermill_plaster.png",
            "house_plaster.png",
            "church_plaster.png",
            "farmhouse_plaster.png",
            "winery_plaster.png",
        ],
    ),
    (
        "mat_alpine_roof_slate.png",
        [
            "shop_bakery_roof.png",
            "shop_bike_roof.png",
            "town_hall_roof.png",
            "house_roof.png",
            "church_roof.png",
            "start_arch_roof.png",
        ],
    ),
    (
        "mat_alpine_roof_tile.png",
        [
            "watermill_roof.png",
            "farmhouse_roof.png",
            "winery_roof.png",
            "bridge_covered_roof.png",
            "hut_roof.png",
        ],
    ),
    (
        "mat_forged_iron.png",
        [
            "quay_wall_iron.png",
            "bench_planter_iron.png",
            "street_lamp_iron.png",
            "bridge_truss_iron.png",
        ],
    ),
    (
        "mat_abandoned_stone.png",
        [
            "abandoned_barn_stone.png",
            "abandoned_house_stone.png",
            "abandoned_shed_stone.png",
            "abandoned_wall_stone.png",
            "abandoned_well_stone.png",
            "abandoned_wooden_stone.png",
        ],
    ),
    (
        "mat_abandoned_wood.png",
        [
            "abandoned_barn_wood.png",
            "abandoned_fence_wood.png",
            "abandoned_house_wood.png",
            "abandoned_shed_wood.png",
            "abandoned_well_wood.png",
            "abandoned_wooden_wood.png",
            "abandoned_barn_trim.png",
            "abandoned_wooden_trim.png",
        ],
    ),
    (
        "mat_abandoned_roof.png",
        [
            "abandoned_barn_roof.png",
            "abandoned_house_roof.png",
            "abandoned_shed_roof.png",
            "abandoned_well_roof.png",
            "abandoned_wooden_roof.png",
        ],
    ),
    (
        "mat_abandoned_red.png",
        ["abandoned_barn_red.png", "abandoned_shed_red.png"],
    ),
    (
        "mat_desert_sandstone.png",
        [
            "adobe_cantina_sandstone.png",
            "adobe_house_1_stone.png",
            "adobe_house_2_stone.png",
            "desert_watertower_sandstone.png",
            "lookout_tower_stone.png",
            "windmill_pump_stone.png",
        ],
    ),
    (
        "mat_desert_wood.png",
        [
            "adobe_cantina_wood.png",
            "adobe_house_1_wood.png",
            "adobe_house_2_cedar.png",
            "desert_watertower_timber.png",
            "lookout_tower_wood.png",
            "windmill_pump_wood.png",
        ],
    ),
    (
        "mat_desert_adobe.png",
        [
            "adobe_house_1_plaster.png",
            "adobe_cantina_adobe.png",
            "adobe_house_2_stucco.png",
        ],
    ),
    (
        "mat_desert_terracotta.png",
        [
            "adobe_cantina_tile.png",
            "adobe_house_1_terracotta.png",
            "adobe_house_2_terracotta.png",
            "lookout_tower_roof.png",
        ],
    ),
    ("mat_palm_bark.png", ["palm_oasis_1_bark.png", "palm_oasis_2_bark.png"]),
    ("mat_palm_frond.png", ["palm_oasis_1_frond.png", "palm_oasis_2_frond.png"]),
    ("mat_palm_dates.png", ["palm_oasis_1_dates.png", "palm_oasis_2_dates.png"]),
    ("mat_willow_bark.png", ["willow_1_bark.png", "willow_2_bark.png"]),
    ("mat_willow_foliage.png", ["willow_1_foliage.png", "willow_2_foliage.png"]),
    (
        "mat_granite_flagstone.png",
        ["sidewalk_flagstone.png", "plaza_flagstone.png"],
    ),
    ("mat_granite_curb.png", ["sidewalk_granite.png", "plaza_granite.png"]),
]

SOURCE_TO_TARGET: dict[str, str] = {}
for target, sources in CONSOLIDATION:
    for src in sources:
        if src in SOURCE_TO_TARGET and SOURCE_TO_TARGET[src] != target:
            raise SystemExit(f"conflict: {src} maps to both targets")
        SOURCE_TO_TARGET[src] = target

ALL_SOURCES = set(SOURCE_TO_TARGET)


def manifest_references(names: set[str]) -> list[tuple[str, str]]:
    """Return (texture_name, family_manifest_path) for names still in any family JSON."""
    hits: list[tuple[str, str]] = []
    for manifest_path in sorted(MANIFESTS_DIR.glob("*.json")):
        text = manifest_path.read_text(encoding="utf-8")
        rel = str(manifest_path.relative_to(ROOT))
        for n in names:
            if n in text:
                hits.append((n, rel))
    return sorted(hits, key=lambda x: (x[1], x[0]))


def create_canonical_copies() -> None:
    for target, sources in CONSOLIDATION:
        dst = TEX_DIR / target
        if dst.exists():
            print(f"canonical exists: {target}")
            continue
        first = TEX_DIR / sources[0]
        if not first.is_file():
            raise SystemExit(f"missing source for {target}: {first}")
        shutil.copy2(first, dst)
        print(f"created {target} <- {sources[0]}")


def remap_gltfs() -> int:
    updated = 0
    for path in sorted(MODELS_DIR.glob("*.gltf")):
        data = json.loads(path.read_text(encoding="utf-8"))
        images = data.get("images") or []
        changed = False
        for img in images:
            uri = img.get("uri", "")
            if not uri.startswith("../textures/"):
                continue
            base = os.path.basename(uri)
            if base not in SOURCE_TO_TARGET:
                continue
            new_name = SOURCE_TO_TARGET[base]
            new_uri = f"../textures/{new_name}"
            if img.get("uri") != new_uri:
                img["uri"] = new_uri
                changed = True
            if img.get("name") in SOURCE_TO_TARGET or img.get("name") == base:
                if img.get("name") != new_name:
                    img["name"] = new_name
                    changed = True
        if changed:
            path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            updated += 1
    return updated


def reference_scan(roots: list[Path], names: set[str]) -> dict[str, list[str]]:
    pat = re.compile("|".join(re.escape(n) for n in sorted(names)))
    found: dict[str, list[str]] = {n: [] for n in names}
    for root in roots:
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if p.suffix not in {".gltf", ".json", ".py", ".md", ".rs"}:
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for n in names:
                if n in text:
                    found[n].append(str(p.relative_to(ROOT)))
    return {k: v for k, v in found.items() if v}


def gltf_or_manifest_refs(name: str) -> list[str]:
    hits: list[str] = []
    for manifest_path in sorted(MANIFESTS_DIR.glob("*.json")):
        text = manifest_path.read_text(encoding="utf-8")
        if f"/textures/{name}" in text or f"textures/{name}" in text:
            hits.append(str(manifest_path.relative_to(ROOT)))
    uri_suffix = f"../textures/{name}"
    for path in MODELS_DIR.glob("*.gltf"):
        data = json.loads(path.read_text(encoding="utf-8"))
        for img in data.get("images") or []:
            uri = img.get("uri", "")
            if uri == uri_suffix or os.path.basename(uri) == name:
                hits.append(str(path.relative_to(ROOT)))
                break
            if img.get("name") == name:
                hits.append(str(path.relative_to(ROOT)))
                break
    return hits


def delete_orphans() -> int:
    deleted = 0
    for src in sorted(ALL_SOURCES):
        refs = gltf_or_manifest_refs(src)
        if refs:
            raise SystemExit(f"still referenced, not deleting {src}: {refs}")
        path = TEX_DIR / src
        if path.is_file():
            path.unlink()
            deleted += 1
    return deleted


def audit_gltf_uris() -> tuple[int, list[str]]:
    missing: list[str] = []
    for path in sorted(MODELS_DIR.glob("*.gltf")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for img in data.get("images") or []:
            uri = img.get("uri")
            if not uri or uri.startswith("data:"):
                continue
            resolved = (path.parent / uri).resolve()
            if not resolved.is_file():
                missing.append(f"{path.name}: {uri}")
    return len(missing), missing


def main() -> None:
    hits = manifest_references(ALL_SOURCES)
    if hits:
        raise SystemExit(f"family manifest under godot/assets/manifests/ references sources; abort: {hits}")

    before_count = len(list(TEX_DIR.glob("*.png")))
    before_bytes = sum(p.stat().st_size for p in TEX_DIR.glob("*.png"))

    create_canonical_copies()
    gltf_updated = remap_gltfs()

    miss_count, miss_list = audit_gltf_uris()
    if miss_count:
        for m in miss_list[:20]:
            print("MISSING:", m)
        raise SystemExit(f"{miss_count} broken glTF URIs before delete")

    deleted = delete_orphans()
    miss_count2, miss_list2 = audit_gltf_uris()

    after_count = len(list(TEX_DIR.glob("*.png")))
    after_bytes = sum(p.stat().st_size for p in TEX_DIR.glob("*.png"))

    print("---")
    print(f"PNG count before: {before_count}")
    print(f"PNG count after:  {after_count}")
    print(f"PNG bytes before: {before_bytes}")
    print(f"PNG bytes after:  {after_bytes}")
    print(f"gltf files updated: {gltf_updated}")
    print(f"orphan PNGs deleted: {deleted}")
    print(f"broken image URIs: {miss_count2}")
    if miss_list2:
        for m in miss_list2:
            print("  ", m)
        raise SystemExit(1)


if __name__ == "__main__":
    main()