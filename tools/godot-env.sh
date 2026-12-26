# shellcheck shell=bash
# Source from repo scripts after ROOT is set (or let this file set ROOT).
# Exports GODOT_VERSION, GODOT_TAG, GODOT_DIR, GODOT_BASE_URL, GODOT_EDITOR_ZIP,
# GODOT_TEMPLATES_TPZ, GODOT_BIN, GODOT_CURRENT_DIR.

if [[ -z "${ROOT:-}" ]]; then
    ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
fi

_godot_pin_file="$ROOT/tools/godot-version"
if [[ ! -f "$_godot_pin_file" ]]; then
    echo "error: missing tools/godot-version (expected $_godot_pin_file)" >&2
    return 1 2>/dev/null || exit 1
fi

GODOT_VERSION=$(tr -d '[:space:]' <"$_godot_pin_file")
if [[ -z "$GODOT_VERSION" ]]; then
    echo "error: tools/godot-version is empty" >&2
    return 1 2>/dev/null || exit 1
fi

GODOT_TAG="${GODOT_VERSION}-stable"
GODOT_DIR="$ROOT/tools/godot/${GODOT_VERSION}"
GODOT_BASE_URL="https://github.com/godotengine/godot/releases/download/${GODOT_TAG}"
GODOT_EDITOR_ZIP="Godot_v${GODOT_TAG}_linux.x86_64.zip"
GODOT_TEMPLATES_TPZ="Godot_v${GODOT_TAG}_export_templates.tpz"
GODOT_BIN="$GODOT_DIR/Godot_v${GODOT_TAG}_linux.x86_64"
GODOT_CURRENT_DIR="$ROOT/tools/godot/current"

godot_refresh_current_link() {
    mkdir -p "$ROOT/tools/godot"
    (
        cd "$ROOT/tools/godot"
        if [[ -e current && ! -L current ]]; then
            rm -rf current
        fi
        ln -sfn "$GODOT_VERSION" current
    )
}

export GODOT_VERSION GODOT_TAG GODOT_DIR GODOT_BASE_URL GODOT_EDITOR_ZIP
export GODOT_TEMPLATES_TPZ GODOT_BIN GODOT_CURRENT_DIR