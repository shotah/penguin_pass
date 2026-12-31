# shellcheck shell=bash
# Shared Godot command wiring for repo scripts.

if [[ -z "${ROOT:-}" ]]; then
    ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
fi

# shellcheck source=tools/godot-env.sh
[[ -n "${GODOT_BIN:-}" ]] || source "${ROOT}/tools/godot-env.sh"

# Fills godot_cmd: native GODOT, or flatpak with forwarded env vars.
fill_godot_cmd() {
    if [[ -n "${GODOT:-}" ]]; then
        godot_cmd=("$GODOT")
        return
    fi
    godot_cmd=(flatpak run)
    if [[ -n "${PENGUIN_PASS_THEME:-}" ]]; then
        godot_cmd+=(--env="PENGUIN_PASS_THEME=${PENGUIN_PASS_THEME}")
    fi
    if [[ "${PENGUIN_PASS_BACKGROUND:-}" == 1 ]]; then
        godot_cmd+=(--env="PENGUIN_PASS_BACKGROUND=1")
    fi
    godot_cmd+=(org.godotengine.Godot)
}

# Run a Godot command; when PENGUIN_PASS_BACKGROUND=1, keep windows minimized.
run_godot() {
    if [[ "${PENGUIN_PASS_BACKGROUND:-}" == 1 ]]; then
        "$ROOT/tools/godot-background.sh" "$@"
    else
        "$@"
    fi
}