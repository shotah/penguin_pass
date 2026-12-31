#!/usr/bin/env bash
# Run Godot while keeping Penguin Pass windows minimized (no X11 focus steal).
# Usage: tools/godot-background.sh <godot-binary-or-wrapper> [godot args...]
set -euo pipefail

if [[ $# -lt 1 ]]; then
    echo "godot-background: missing command" >&2
    exit 2
fi

if ! command -v xdotool >/dev/null 2>&1; then
    echo "godot-background: xdotool missing; running Godot without host minimize watcher" >&2
    exec "$@"
fi

minimize_pp_windows() {
    local ids id
    ids=$(xdotool search --name "Penguin Pass" 2>/dev/null || true)
    for id in $ids; do
        xdotool windowminimize "$id" 2>/dev/null || true
    done
}

"$@" &
godot_pid=$!

while kill -0 "$godot_pid" 2>/dev/null; do
    minimize_pp_windows
    sleep 0.02
done

wait "$godot_pid"
exit $?