#!/usr/bin/env bash
# Write real Godot import sidecars for the live catalog, then run official
# 4.8 --headless --import on a live-shaped project.
#
# Catalog glTF / GLB files import as scene with meshes/generate_lods=true.
# Ground, road, sky, map, and glTF-shared images import as Texture2D Streamed
# (importer="streamed_texture_2d", type="StreamedTexture2D", dest .stex).
# UI/2D stays regular Texture2D (importer="texture") with
# mipmaps/generate=false, compress/mode=0, and detect_3d/compress_to=0.
#
# Streamed import has no mipmaps/generate, compress/mode, or
# detect_3d/compress_to. .stex always stores mip levels. Streamed
# textures always use VRAM formats (s3tc/etc2). Those are the I5b
# equivalents for 3D/world maps.
#
# Does not write importer="keep". Does not enable mip streaming.
# .import files stay untracked. Never commit godot/.godot/.
#
#   tools/import-assets.sh
#   tools/import-assets.sh --path godot
#   tools/import-assets.sh --path /some/live-shaped-project --log /tmp/import.log

set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck source=tools/godot-env.sh
source "$ROOT/tools/godot-env.sh"
godot_refresh_current_link

PROJECT="$ROOT/godot"
LOG=""

usage() {
    echo "usage: tools/import-assets.sh [--path PROJECT] [--log FILE]" >&2
    exit 1
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --path)
            [[ $# -ge 2 ]] || usage
            PROJECT="$2"
            shift 2
            ;;
        --log)
            [[ $# -ge 2 ]] || usage
            LOG="$2"
            shift 2
            ;;
        -h|--help)
            usage
            ;;
        *)
            usage
            ;;
    esac
done

if [[ "$PROJECT" != /* ]]; then
    PROJECT="$ROOT/$PROJECT"
fi

GODOT="${GODOT:-$GODOT_BIN}"
if [[ "$GODOT" == *flatpak* ]] || [[ "$GODOT" == *org.godotengine.Godot* ]]; then
    echo "import-assets: refuse Flatpak Godot; use the official 4.8 binary" >&2
    exit 1
fi
[[ -x "$GODOT" ]] || {
    echo "import-assets: Godot editor missing ($GODOT). Run ./x fetch" >&2
    exit 1
}

[[ -f "$PROJECT/project.godot" ]] || {
    echo "import-assets: not a Godot project: $PROJECT" >&2
    exit 1
}

if [[ -f "$PROJECT/penguin_pass.gdextension" ]]; then
    has_lib=0
    for lib in \
        "$PROJECT/bin/libpp_godot.debug.so" \
        "$PROJECT/bin/libpp_godot.release.so" \
        "$PROJECT/bin/pp_godot.debug.dll" \
        "$PROJECT/bin/pp_godot.release.dll" \
        "$PROJECT/bin/libpp_godot.debug.dylib" \
        "$PROJECT/bin/libpp_godot.release.dylib"
    do
        if [[ -f "$lib" ]]; then
            has_lib=1
            break
        fi
    done
    if [[ "$has_lib" -eq 0 ]]; then
        echo "import-assets: pp-godot library missing under $PROJECT/bin. Run ./x build" >&2
        exit 1
    fi
fi

python3 - "$PROJECT" <<'PY'
import json
import re
import sys
from pathlib import Path

project = Path(sys.argv[1])
SCENE_EXT = {".gltf", ".glb"}
TEXTURE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".hdr", ".exr", ".svg"}
UI_REL = (
    "assets/boot-splash.png",
    "assets/window-icon.png",
    "assets/logo-mark.svg",
    "icon.svg",
)
URI_RE = re.compile(r'"uri"\s*:\s*"([^"]+)"')
STREAMED = "streamed_texture_2d"
REGULAR = "texture"


def importer_of(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("importer="):
            return stripped.split("=", 1)[1].strip().strip('"')
    return ""


def texture_importer(rel: str) -> str:
    return REGULAR if rel in UI_REL else STREAMED


def ui_texture_params() -> dict[str, str]:
    return {
        "compress/mode": "0",
        "mipmaps/generate": "false",
        "detect_3d/compress_to": "0",
    }


def scene_params() -> dict[str, str]:
    return {
        "meshes/generate_lods": "true",
    }


def ensure_params(text: str, wanted: dict[str, str]) -> tuple[str, bool]:
    lines = text.splitlines()
    params_idx = None
    for idx, line in enumerate(lines):
        if line.strip() == "[params]":
            params_idx = idx
            break
    if params_idx is None:
        out = list(lines)
        if out and out[-1] != "":
            out.append("")
        out.append("[params]")
        out.append("")
        for key, value in wanted.items():
            out.append(f"{key}={value}")
        return "\n".join(out) + "\n", True

    end_idx = len(lines)
    for idx in range(params_idx + 1, len(lines)):
        stripped = lines[idx].strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            end_idx = idx
            break

    changed = False
    found: set[str] = set()
    out = list(lines)
    for idx in range(params_idx + 1, end_idx):
        stripped = out[idx].strip()
        for key, value in wanted.items():
            if stripped.startswith(key + "="):
                found.add(key)
                desired = f"{key}={value}"
                if stripped != desired:
                    out[idx] = desired
                    changed = True
                break

    missing_lines = [f"{k}={v}" for k, v in wanted.items() if k not in found]
    if missing_lines:
        insert_at = end_idx
        while insert_at > params_idx + 1 and out[insert_at - 1].strip() == "":
            insert_at -= 1
        out[insert_at:insert_at] = missing_lines
        changed = True

    return "\n".join(out) + "\n", changed


def res_to_rel(res: str) -> str:
    if not res.startswith("res://"):
        raise SystemExit(f"import-assets: catalog path is not res:// ({res})")
    return res[len("res://") :]


def add_target(targets: dict[str, str], rel: str, importer: str) -> None:
    rel = rel.replace("\\", "/")
    current = targets.get(rel)
    if current and current != importer:
        raise SystemExit(
            f"import-assets: {rel} wants both {current} and {importer}"
        )
    targets[rel] = importer


def collect_targets() -> dict[str, str]:
    targets: dict[str, str] = {}
    manifests = project / "assets" / "manifests"
    catalog_models: list[Path] = []
    if manifests.is_dir():
        for manifest in sorted(manifests.glob("*.json")):
            data = json.loads(manifest.read_text(encoding="utf-8"))
            for entry in data.get("assets", []):
                path = entry.get("path") or ""
                if path:
                    rel = res_to_rel(path)
                    ext = Path(rel).suffix.lower()
                    if ext in SCENE_EXT:
                        add_target(targets, rel, "scene")
                        catalog_models.append(project / rel)
                    elif ext in TEXTURE_EXT:
                        add_target(targets, rel, texture_importer(rel))
                    else:
                        raise SystemExit(
                            f"import-assets: unsupported catalog path {path}"
                        )
                maps = entry.get("maps") or {}
                for key in ("albedo", "normal", "roughness"):
                    mapped = maps.get(key) or ""
                    if mapped:
                        mapped_rel = res_to_rel(mapped)
                        add_target(targets, mapped_rel, texture_importer(mapped_rel))
    else:
        assets = project / "assets"
        if assets.is_dir():
            for source in assets.rglob("*"):
                if not source.is_file():
                    continue
                ext = source.suffix.lower()
                rel = str(source.relative_to(project)).replace("\\", "/")
                if ext in SCENE_EXT:
                    add_target(targets, rel, "scene")
                    catalog_models.append(source)
                elif ext in TEXTURE_EXT and rel not in UI_REL:
                    add_target(targets, rel, STREAMED)

    for model in catalog_models:
        if model.suffix.lower() != ".gltf" or not model.is_file():
            continue
        text = model.read_text(encoding="utf-8", errors="replace")
        for uri in URI_RE.findall(text):
            if uri.startswith("data:"):
                continue
            resolved = (model.parent / uri).resolve()
            try:
                rel = str(resolved.relative_to(project.resolve())).replace("\\", "/")
            except ValueError as error:
                raise SystemExit(
                    f"import-assets: glTF texture outside project ({model}: {uri})"
                ) from error
            if resolved.suffix.lower() in TEXTURE_EXT:
                add_target(targets, rel, texture_importer(rel))

    assets = project / "assets"
    if assets.is_dir():
        for source in assets.rglob("*"):
            if not source.is_file():
                continue
            rel = str(source.relative_to(project)).replace("\\", "/")
            if rel in UI_REL:
                continue
            ext = source.suffix.lower()
            if ext in SCENE_EXT:
                add_target(targets, rel, "scene")
            elif ext in TEXTURE_EXT:
                add_target(targets, rel, STREAMED)

    for rel in UI_REL:
        if (project / rel).is_file():
            add_target(targets, rel, REGULAR)
    return targets


targets = collect_targets()
if not targets:
    raise SystemExit("import-assets: no catalog files found to import")

wrote = 0
kept = 0
missing = 0
for rel, importer in sorted(targets.items()):
    source = project / rel
    if not source.is_file():
        print(f"import-assets: missing catalog file {source}", file=sys.stderr)
        missing += 1
        continue
    sidecar = source.with_name(source.name + ".import")
    existing = sidecar.read_text(encoding="utf-8") if sidecar.is_file() else ""
    current = importer_of(existing) if existing else ""
    if current == importer:
        wanted = None
        if importer == REGULAR:
            wanted = ui_texture_params()
        elif importer == "scene":
            wanted = scene_params()
        if wanted is not None:
            updated, changed = ensure_params(existing, wanted)
            if changed:
                sidecar.write_text(updated, encoding="utf-8")
                wrote += 1
                print(
                    f"import-assets: updated params {sidecar.relative_to(project)}"
                )
                continue
        kept += 1
        continue
    if importer == REGULAR:
        params_block = "\n".join(
            f"{key}={value}" for key, value in ui_texture_params().items()
        )
        sidecar.write_text(
            "[remap]\n\n"
            f'importer="{importer}"\n\n'
            "[deps]\n\n"
            f'source_file="res://{rel}"\n\n'
            "[params]\n\n"
            f"{params_block}\n",
            encoding="utf-8",
        )
    elif importer == "scene":
        params_block = "\n".join(
            f"{key}={value}" for key, value in scene_params().items()
        )
        sidecar.write_text(
            "[remap]\n\n"
            f'importer="{importer}"\n\n'
            "[deps]\n\n"
            f'source_file="res://{rel}"\n\n'
            "[params]\n\n"
            f"{params_block}\n",
            encoding="utf-8",
        )
    else:
        sidecar.write_text(
            "[remap]\n\n"
            f'importer="{importer}"\n\n'
            "[deps]\n\n"
            f'source_file="res://{rel}"\n',
            encoding="utf-8",
        )
    wrote += 1
    action = "replaced keep" if current == "keep" else "wrote"
    print(f"import-assets: {action} {sidecar.relative_to(project)} importer={importer}")

if missing:
    raise SystemExit(1)
print(
    f"import-assets: catalog sidecars ready (wrote {wrote}, already real {kept})"
)
PY

if [[ -z "$LOG" ]]; then
    LOG=$(mktemp)
    trap 'rm -f "$LOG"' EXIT
fi

echo "import-assets: $GODOT --headless --path $PROJECT --import"
set +e
"$GODOT" --headless --path "$PROJECT" --import >"$LOG" 2>&1
import_code=$?
set -e
if [[ "$import_code" -ne 0 ]]; then
    echo "import-assets: --import failed (exit $import_code); last 80 lines of $LOG:" >&2
    tail -n 80 "$LOG" >&2
    exit "$import_code"
fi

python3 - "$PROJECT" <<'PY'
import json
import re
import sys
from pathlib import Path

project = Path(sys.argv[1])
SCENE_EXT = {".gltf", ".glb"}
TEXTURE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".hdr", ".exr", ".svg"}
UI_REL = (
    "assets/boot-splash.png",
    "assets/window-icon.png",
    "assets/logo-mark.svg",
    "icon.svg",
)
URI_RE = re.compile(r'"uri"\s*:\s*"([^"]+)"')
STREAMED = "streamed_texture_2d"
REGULAR = "texture"


def field(text: str, key: str) -> str:
    prefix = key + "="
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(prefix):
            return stripped.split("=", 1)[1].strip().strip('"')
    return ""


def res_to_rel(res: str) -> str:
    if not res.startswith("res://"):
        raise SystemExit(f"import-assets: catalog path is not res:// ({res})")
    return res[len("res://") :]


def texture_importer(rel: str) -> str:
    return REGULAR if rel in UI_REL else STREAMED


def collect_checks() -> list[tuple[str, str, bool]]:
    checks: dict[str, tuple[str, bool]] = {}

    def add(rel: str, want: str, ui: bool) -> None:
        rel = rel.replace("\\", "/")
        current = checks.get(rel)
        if current and current != (want, ui):
            raise SystemExit(f"import-assets: conflicting check for {rel}")
        checks[rel] = (want, ui)

    manifests = project / "assets" / "manifests"
    catalog_models: list[Path] = []
    if manifests.is_dir():
        for manifest in sorted(manifests.glob("*.json")):
            data = json.loads(manifest.read_text(encoding="utf-8"))
            for entry in data.get("assets", []):
                path = entry.get("path") or ""
                if path:
                    rel = res_to_rel(path)
                    ext = Path(rel).suffix.lower()
                    if ext in SCENE_EXT:
                        add(rel, "scene", False)
                        catalog_models.append(project / rel)
                    elif ext in TEXTURE_EXT:
                        add(rel, texture_importer(rel), rel in UI_REL)
                maps = entry.get("maps") or {}
                for key in ("albedo", "normal", "roughness"):
                    mapped = maps.get(key) or ""
                    if mapped:
                        mapped_rel = res_to_rel(mapped)
                        add(mapped_rel, texture_importer(mapped_rel), mapped_rel in UI_REL)
    for model in catalog_models:
        if model.suffix.lower() != ".gltf" or not model.is_file():
            continue
        text = model.read_text(encoding="utf-8", errors="replace")
        for uri in URI_RE.findall(text):
            if uri.startswith("data:"):
                continue
            resolved = (model.parent / uri).resolve()
            rel = str(resolved.relative_to(project.resolve())).replace("\\", "/")
            if resolved.suffix.lower() in TEXTURE_EXT:
                add(rel, texture_importer(rel), rel in UI_REL)
    assets = project / "assets"
    if assets.is_dir():
        for source in assets.rglob("*"):
            if not source.is_file():
                continue
            rel = str(source.relative_to(project)).replace("\\", "/")
            ext = source.suffix.lower()
            if ext in SCENE_EXT:
                add(rel, "scene", False)
            elif ext in TEXTURE_EXT:
                add(rel, texture_importer(rel), rel in UI_REL)
    for rel in UI_REL:
        if (project / rel).is_file():
            add(rel, REGULAR, True)
    return [(rel, want, ui) for rel, (want, ui) in sorted(checks.items())]


failed = False
checked = 0
streamed_ok = 0
for rel, want, ui in collect_checks():
    sidecar = project / (rel + ".import")
    checked += 1
    if not sidecar.is_file():
        print(f"import-assets: missing sidecar {sidecar}", file=sys.stderr)
        failed = True
        continue
    text = sidecar.read_text(encoding="utf-8")
    importer = field(text, "importer")
    kind = field(text, "type")
    if importer != want or importer == "keep":
        print(
            f"import-assets: {rel} importer={importer!r}, expected {want!r}",
            file=sys.stderr,
        )
        failed = True
    streamed = (
        importer == STREAMED
        or "stream" in importer.lower()
        or "stream" in kind.lower()
        or "StreamedTexture2D" in text
        or ".stex" in text
    )
    if ui:
        if streamed:
            print(
                f"import-assets: UI sidecar {rel} must stay regular Texture2D, "
                f"got importer={importer} type={kind}",
                file=sys.stderr,
            )
            failed = True
        elif kind and kind not in ("CompressedTexture2D", "Texture2D"):
            print(
                f"import-assets: UI sidecar {rel} type={kind!r}, expected regular Texture2D",
                file=sys.stderr,
            )
            failed = True
        want_mips = "false"
        got_mips = field(text, "mipmaps/generate")
        if got_mips != want_mips:
            print(
                f"import-assets: {rel} mipmaps/generate={got_mips!r}, expected {want_mips!r}",
                file=sys.stderr,
            )
            failed = True
        got_compress = field(text, "compress/mode")
        if got_compress != "0":
            print(
                f"import-assets: {rel} compress/mode={got_compress!r}, expected '0'",
                file=sys.stderr,
            )
            failed = True
        got_detect = field(text, "detect_3d/compress_to")
        if got_detect != "0":
            print(
                f"import-assets: {rel} detect_3d/compress_to={got_detect!r}, expected '0'",
                file=sys.stderr,
            )
            failed = True
    elif want == STREAMED:
        if importer != STREAMED or kind != "StreamedTexture2D" or ".stex" not in text:
            print(
                f"import-assets: {rel} is not Texture2D Streamed "
                f"(importer={importer!r} type={kind!r})",
                file=sys.stderr,
            )
            failed = True
        else:
            streamed_ok += 1
    elif want == "scene":
        if kind and kind != "PackedScene":
            print(
                f"import-assets: {rel} type={kind!r}, expected PackedScene",
                file=sys.stderr,
            )
            failed = True
        got_lods = field(text, "meshes/generate_lods")
        if got_lods != "true":
            print(
                f"import-assets: {rel} meshes/generate_lods={got_lods!r}, expected 'true'",
                file=sys.stderr,
            )
            failed = True

imported = project / ".godot" / "imported"
stex = list(imported.glob("*.stex")) if imported.is_dir() else []
if streamed_ok and not stex:
    print("import-assets: no .stex files under .godot/imported", file=sys.stderr)
    failed = True

if failed:
    raise SystemExit(1)
print(
    f"import-assets: catalog sidecars are real scene/texture imports ({checked} checked)"
)
print(
    f"import-assets: 3D/world maps are Texture2D Streamed ({streamed_ok} sidecars, {len(stex)} .stex)"
)
print("import-assets: UI/2D sidecars stay regular Texture2D, not Streamed")
PY

echo "import-assets: --import exit 0"
