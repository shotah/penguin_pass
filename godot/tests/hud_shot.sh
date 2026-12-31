#!/usr/bin/env bash
# Ride HUD pictures. Never opens Bluetooth.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
# shellcheck source=tools/godot-launch.sh
source "$ROOT/tools/godot-launch.sh"
DIR="${1:-$ROOT/docs/img/hud/history/round1}"
mkdir -p "$DIR"
DIR=$(cd "$DIR" && pwd)
SHOT_DIR=$(mktemp -d /tmp/penguin-pass-hud-XXXXXX)
SETTINGS="$SHOT_DIR/settings.toml"
cat >"$SETTINGS" <<'EOF'
fullscreen = false
dashboard_enabled = false
EOF
export PENGUIN_PASS_BACKGROUND=1
fill_godot_cmd
run_godot "${godot_cmd[@]}" --windowed --audio-driver Dummy --path "$ROOT/godot" --script res://tests/hud_shot.gd -- \
    --no-sound \
    --fake-trainer \
    --settings "$SETTINGS" \
    --dashboard-port 0 \
    --skip-title \
    --dir "$DIR"
