#!/usr/bin/env bash
# Re-take the standard Penguin Pass screenshot set into docs/img/shots/.
# Always uses the fake trainer. This script never opens Bluetooth.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
# shellcheck source=tools/godot-launch.sh
source "$ROOT/tools/godot-launch.sh"
DIR="$ROOT/docs/img/shots"
mkdir -p "$DIR"
SHOT_DIR=$(mktemp -d /tmp/penguin-pass-shot-XXXXXX)
SETTINGS="$SHOT_DIR/settings.toml"
cat >"$SETTINGS" <<'EOF'
fullscreen = false
dashboard_enabled = true
dashboard_port = 7878
EOF
export PENGUIN_PASS_BACKGROUND=1
fill_godot_cmd
run_godot "${godot_cmd[@]}" --windowed --audio-driver Dummy --path "$ROOT/godot" --script res://tests/shot.gd -- \
    --no-sound \
    --fake-trainer \
    --settings "$SETTINGS" --dashboard-port 0 --dashboard-loopback \
    --set --dir "$DIR" --power 250
