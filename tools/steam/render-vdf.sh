#!/usr/bin/env bash
# Render filled SteamPipe VDF files from committed templates (does not upload).

set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
HERE=$(cd "$(dirname "$0")" && pwd)

OUT=""
APP_ID=""
LINUX_DEPOT=""
WINDOWS_DEPOT=""
MACOS_DEPOT=""
CONTENT_ROOT="$ROOT/dist"
BUILD_OUTPUT="$ROOT/dist/steam-build-output"
BRANCH=""
DESC="Penguin Pass Linux, Windows, and macOS"
PREVIEW="0"

id_re='^[1-9][0-9]*$'
branch_re='^[A-Za-z0-9._-]+$'

usage() {
    echo "usage: render-vdf.sh --out DIR --app-id ID --linux-depot ID --windows-depot ID --macos-depot ID" >&2
    echo "       [--content-root PATH] [--build-output PATH] [--branch NAME] [--desc TEXT] [--preview 0|1]" >&2
    exit 1
}

validate_no_breaking_chars() {
    local label="$1"
    local value="$2"
    if [[ "$value" == *'"'* ]] || [[ "$value" == *$'\n'* ]]; then
        echo "render-vdf: $label must not contain double quotes or newlines" >&2
        exit 1
    fi
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --out)
            OUT="${2:-}"
            shift 2
            ;;
        --app-id)
            APP_ID="${2:-}"
            shift 2
            ;;
        --linux-depot)
            LINUX_DEPOT="${2:-}"
            shift 2
            ;;
        --windows-depot)
            WINDOWS_DEPOT="${2:-}"
            shift 2
            ;;
        --macos-depot)
            MACOS_DEPOT="${2:-}"
            shift 2
            ;;
        --content-root)
            CONTENT_ROOT="${2:-}"
            shift 2
            ;;
        --build-output)
            BUILD_OUTPUT="${2:-}"
            shift 2
            ;;
        --branch)
            BRANCH="${2:-}"
            shift 2
            ;;
        --desc)
            DESC="${2:-}"
            shift 2
            ;;
        --preview)
            PREVIEW="${2:-}"
            shift 2
            ;;
        -h|--help)
            usage
            ;;
        *)
            echo "render-vdf: unknown argument: $1" >&2
            usage
            ;;
    esac
done

[[ -n "$OUT" ]] || {
    echo "render-vdf: --out is required" >&2
    exit 1
}

for label in APP_ID LINUX_DEPOT WINDOWS_DEPOT MACOS_DEPOT; do
    val="${!label}"
    if [[ -z "$val" ]] || [[ ! "$val" =~ $id_re ]]; then
        echo "render-vdf: --app-id, --linux-depot, --windows-depot, and --macos-depot are required and must be positive integers (got ${label}=${val:-<empty>})" >&2
        exit 1
    fi
done

if [[ "$PREVIEW" != "0" && "$PREVIEW" != "1" ]]; then
    echo "render-vdf: --preview must be 0 or 1 (got $PREVIEW)" >&2
    exit 1
fi

if [[ -n "$BRANCH" ]] && [[ "$(printf '%s' "$BRANCH" | tr '[:upper:]' '[:lower:]')" == "default" ]]; then
    echo "render-vdf: branch name \"default\" cannot be set with SetLive in app_build.vdf; set the default branch live in the Steamworks web UI instead (use beta or leave --branch empty)" >&2
    exit 1
fi

if [[ -n "$BRANCH" ]]; then
    if [[ ! "$BRANCH" =~ $branch_re ]]; then
        echo "render-vdf: --branch must contain only letters, digits, dots, underscores, and hyphens" >&2
        exit 1
    fi
fi

validate_no_breaking_chars "--desc" "$DESC"
validate_no_breaking_chars "--content-root" "$CONTENT_ROOT"
validate_no_breaking_chars "--build-output" "$BUILD_OUTPUT"

mkdir -p "$OUT"

sed "s/YOUR_LINUX_DEPOT_ID/$LINUX_DEPOT/g" "$HERE/depot_build_linux.vdf" >"$OUT/depot_build_linux.vdf"
sed "s/YOUR_WINDOWS_DEPOT_ID/$WINDOWS_DEPOT/g" "$HERE/depot_build_windows.vdf" >"$OUT/depot_build_windows.vdf"
sed "s/YOUR_MACOS_DEPOT_ID/$MACOS_DEPOT/g" "$HERE/depot_build_macos.vdf" >"$OUT/depot_build_macos.vdf"

APP_BUILD="$OUT/app_build.vdf"
{
    printf '%s\n' '"AppBuild"'
    printf '%s\n' '{'
    printf '\t"AppID" "%s" // Steamworks app ID\n' "$APP_ID"
    printf '\t"Desc" "%s" // visible only in Steamworks build history\n' "$DESC"
    printf '\t"Preview" "%s" // set to "1" for a local manifest only; nothing is uploaded\n' "$PREVIEW"
    if [[ -n "$BRANCH" ]]; then
        printf '\t"SetLive" "%s" // branch to set live after upload\n' "$BRANCH"
    fi
    printf '\t"ContentRoot" "%s" // folder containing depot LocalPath trees\n' "$CONTENT_ROOT"
    printf '\t"BuildOutput" "%s" // logs and chunk cache\n' "$BUILD_OUTPUT"
    printf '\t"Depots"\n'
    printf '\t{\n'
    printf '\t\t"%s" "depot_build_linux.vdf"\n' "$LINUX_DEPOT"
    printf '\t\t"%s" "depot_build_windows.vdf"\n' "$WINDOWS_DEPOT"
    printf '\t\t"%s" "depot_build_macos.vdf"\n' "$MACOS_DEPOT"
    printf '\t}\n'
    printf '%s\n' '}'
} >"$APP_BUILD"

if grep -q 'YOUR_' "$OUT"/*.vdf; then
    echo "render-vdf: placeholder YOUR_* remains in rendered VDF files under $OUT" >&2
    exit 1
fi

printf '%s\n' "$APP_BUILD"