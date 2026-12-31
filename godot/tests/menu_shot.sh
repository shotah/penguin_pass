#!/usr/bin/env bash
# Capture every Penguin Pass menu into target/shots/menus/.
# Always uses the fake trainer. This script never opens Bluetooth.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
# shellcheck source=tools/godot-launch.sh
source "$ROOT/tools/godot-launch.sh"
OUT="$ROOT/target/shots/menus"
mkdir -p "$OUT"
# Flatpak Godot has its own /tmp, so the scratch files live in the repo tree.
SHOT_DIR="$ROOT/target/menu-shot-scratch"
rm -rf "$SHOT_DIR"
mkdir -p "$SHOT_DIR"
SETTINGS="$SHOT_DIR/settings.toml"

# Script mode loads only the extensions named in .godot/extension_list.cfg.
mkdir -p "$ROOT/godot/.godot"
: >"$ROOT/godot/.godot/extension_list.cfg"
for ext in "$ROOT"/godot/*.gdextension; do
    [[ -e "$ext" ]] || continue
    printf 'res://%s\n' "$(basename "$ext")" >>"$ROOT/godot/.godot/extension_list.cfg"
done

cat >"$SETTINGS" <<'EOF'
fullscreen = false
dashboard_enabled = false
ftp_w = 250
rider_mass_kg = 72.0
bike_mass_kg = 8.5
resting_hr_bpm = 48
max_hr_bpm = 186
lthr_bpm = 168
time_of_day = "day"
weather = "clear"
arcade = true
ghost = true
display_name = "Marta"
EOF

cat >"$SHOT_DIR/coach.toml" <<'EOF'
# Penguin Pass coaching profile
peaks = { peak_5s_w = 980, peak_15s_w = 820, peak_1m_w = 540, peak_5m_w = 360, peak_20m_w = 305, peak_60m_w = 268 }
observed_max_hr_bpm = 184
active_plan_id = "base-builder"
completed_plan_sessions = [0, 1, 2]

[[recent_rides]]
date = "2026-11-01"
course = "Penguin Pass"
moving_s = 2480.0
distance_m = 18400.0
ascent_m = 420.0
average_power_w = 178.0
max_power_w = 640.0
average_heart_rate_bpm = 142.0
tss = 48.0
efficiency_factor = 1.25
decoupling_pct = 4.2
peak_5s_w = 760
peak_1m_w = 420
peak_5m_w = 310
peak_20m_w = 255

[[recent_rides]]
date = "2026-11-03"
course = "Rolling 10 km"
moving_s = 1860.0
distance_m = 10200.0
ascent_m = 180.0
average_power_w = 188.0
max_power_w = 710.0
average_heart_rate_bpm = 145.0
tss = 52.0
efficiency_factor = 1.30
decoupling_pct = 3.8
peak_5s_w = 810
peak_1m_w = 450
peak_5m_w = 322
peak_20m_w = 262

[[recent_rides]]
date = "2026-11-05"
course = "Lonely Road"
moving_s = 3120.0
distance_m = 22100.0
ascent_m = 260.0
average_power_w = 184.0
max_power_w = 690.0
average_heart_rate_bpm = 144.0
tss = 61.0
efficiency_factor = 1.28
decoupling_pct = 5.1
peak_5s_w = 790
peak_1m_w = 438
peak_5m_w = 318
peak_20m_w = 258

[[recent_rides]]
date = "2026-11-07"
course = "Penguin Pass"
moving_s = 2710.0
distance_m = 20150.0
ascent_m = 510.0
average_power_w = 198.0
max_power_w = 820.0
average_heart_rate_bpm = 148.0
tss = 72.0
efficiency_factor = 1.34
decoupling_pct = 4.6
peak_5s_w = 880
peak_1m_w = 490
peak_5m_w = 340
peak_20m_w = 275

[[recent_rides]]
date = "2026-11-10"
course = "Mountain 10 km"
moving_s = 2940.0
distance_m = 10440.0
ascent_m = 640.0
average_power_w = 214.0
max_power_w = 910.0
average_heart_rate_bpm = 152.0
tss = 84.0
efficiency_factor = 1.41
decoupling_pct = 5.4
peak_5s_w = 920
peak_1m_w = 510
peak_5m_w = 348
peak_20m_w = 288

[[recent_rides]]
date = "2026-11-12"
course = "Desert 20 km"
moving_s = 3480.0
distance_m = 20680.0
ascent_m = 310.0
average_power_w = 206.0
max_power_w = 860.0
average_heart_rate_bpm = 150.0
tss = 79.0
efficiency_factor = 1.37
decoupling_pct = 3.9
peak_5s_w = 900
peak_1m_w = 500
peak_5m_w = 344
peak_20m_w = 282

[[recent_rides]]
date = "2026-11-15"
course = "Penguin Pass"
moving_s = 2560.0
distance_m = 19880.0
ascent_m = 490.0
average_power_w = 228.0
max_power_w = 970.0
average_heart_rate_bpm = 154.0
tss = 91.0
efficiency_factor = 1.48
decoupling_pct = 4.1
peak_5s_w = 960
peak_1m_w = 530
peak_5m_w = 356
peak_20m_w = 298

[[recent_rides]]
date = "2026-11-18"
course = "Rolling 20 km"
moving_s = 3720.0
distance_m = 21420.0
ascent_m = 380.0
average_power_w = 236.0
max_power_w = 980.0
average_heart_rate_bpm = 156.0
tss = 98.0
efficiency_factor = 1.51
decoupling_pct = 3.6
peak_5s_w = 980
peak_1m_w = 540
peak_5m_w = 360
peak_20m_w = 305
EOF

cat >"$SHOT_DIR/arcade.toml" <<'EOF'
# Penguin Pass arcade profile
version = 1
rides = 42
time_s = 186420.0
distance_m = 612400.0
ascent_m = 9420.0
fish = 1284
golden_fish = 14
best_combo = 36
longest_ride_s = 5480.0
streak_days = 6
streak_last = { year = 2026, month = 11, day = 18 }
penguin_pass_laps = 18
segment_records = 7
courses = ["penguin_pass", "flat", "rolling", "mountain", "desert"]

[[badges]]
id = "first-ride"
earned = { year = 2026, month = 1, day = 4 }

[[badges]]
id = "first-loop"
earned = { year = 2026, month = 1, day = 4 }

[[badges]]
id = "distance-10"
earned = { year = 2026, month = 1, day = 6 }

[[badges]]
id = "distance-50"
earned = { year = 2026, month = 1, day = 18 }

[[badges]]
id = "distance-100"
earned = { year = 2026, month = 2, day = 2 }

[[badges]]
id = "distance-500"
earned = { year = 2026, month = 8, day = 12 }

[[badges]]
id = "climb-1000"
earned = { year = 2026, month = 2, day = 20 }

[[badges]]
id = "climb-5000"
earned = { year = 2026, month = 6, day = 3 }

[[badges]]
id = "climb-8849"
earned = { year = 2026, month = 10, day = 9 }

[[badges]]
id = "fish-100"
earned = { year = 2026, month = 1, day = 11 }

[[badges]]
id = "fish-1000"
earned = { year = 2026, month = 4, day = 16 }

[[badges]]
id = "combo-25"
earned = { year = 2026, month = 3, day = 8 }

[[badges]]
id = "streak-3"
earned = { year = 2026, month = 1, day = 8 }

[[badges]]
id = "streak-7"
earned = { year = 2026, month = 2, day = 1 }

[[badges]]
id = "every-course"
earned = { year = 2026, month = 5, day = 22 }

[[badges]]
id = "segment-record"
earned = { year = 2026, month = 1, day = 14 }

[[badges]]
id = "hour-ride"
earned = { year = 2026, month = 3, day = 2 }
EOF

cat >"$SHOT_DIR/records.toml" <<'EOF'
[[courses]]
key = "penguin_pass"
length_m = 5000.0

[[courses.efforts]]
id = "lap"
time_s = 812.4
date = "2026-11-15"
tenths_s = [78.2, 156.4, 238.1, 321.0, 402.6, 486.2, 568.4, 652.0, 734.8, 812.4]

[[courses.efforts]]
id = "sprint"
time_s = 28.6
date = "2026-11-15"
tenths_s = [3.1, 5.8, 8.6, 11.4, 14.2, 17.0, 19.8, 22.7, 25.6, 28.6]

[[courses.efforts]]
id = "climb-273"
time_s = 246.8
date = "2026-10-09"
tenths_s = [26.4, 51.2, 76.8, 101.5, 126.0, 150.4, 174.6, 198.8, 223.0, 246.8]

[[courses.efforts]]
id = "climb-2100"
time_s = 612.5
date = "2026-10-09"
tenths_s = [64.0, 126.5, 188.0, 249.2, 310.4, 371.0, 431.6, 492.0, 552.4, 612.5]

[courses.ghost]
end_s = 798.0
end_m = 5000.0
date = "2026-11-15"
samples_m = [0.0, 250.0, 750.0, 1500.0, 2500.0, 3600.0, 4500.0, 5000.0]

[[courses]]
key = "lonely_road"
length_m = 8200.0

[[courses.efforts]]
id = "lap"
time_s = 1104.0
date = "2026-11-05"
tenths_s = [108.0, 220.0, 332.0, 444.0, 556.0, 668.0, 778.0, 888.0, 996.0, 1104.0]

[[courses.efforts]]
id = "sprint"
time_s = 31.2
date = "2026-11-05"
tenths_s = [3.4, 6.2, 9.4, 12.4, 15.5, 18.6, 21.6, 24.8, 28.0, 31.2]

[courses.ghost]
end_s = 1090.0
end_m = 8200.0
date = "2026-11-05"
samples_m = [2.0, 400.0, 1600.0, 3200.0, 5000.0, 6800.0, 8200.0]
EOF

export PENGUIN_PASS_BACKGROUND=1
fill_godot_cmd

log=$(mktemp)
set +e
run_godot "${godot_cmd[@]}" --windowed --audio-driver Dummy --path "$ROOT/godot" \
    --script res://tests/menu_shot.gd -- \
    --no-bluetooth --fake-trainer --no-sound \
    --settings "$SETTINGS" --dashboard-port 0 --dashboard-loopback \
    --dir "$OUT" \
    >"$log" 2>&1
code=$?
set -e
cat "$log"

python3 - "$log" "$OUT" "$code" <<'PY'
import pathlib, struct, sys
log = pathlib.Path(sys.argv[1]).read_text(errors="replace")
out = pathlib.Path(sys.argv[2])
code = int(sys.argv[3])
expected = [
    ("01-title-top", "title", "Settings", ""),
    ("02-title-bottom", "title", "Settings", ""),
    ("03-course-top", "course", "Settings", ""),
    ("04-course-bottom", "course", "Settings", ""),
    ("05-workout-top", "workout", "Settings", ""),
    ("06-workout-bottom", "workout", "Settings", ""),
    ("06b-rider-bike", "rider-bike", "Settings", ""),
    ("07-progress", "progress", "Settings", ""),
    ("08-metrics-top", "metrics", "Settings", ""),
    ("08b-metrics-physiology", "metrics", "Settings", ""),
    ("09-metrics-bottom", "metrics", "Settings", ""),
    ("10-trends", "trends", "Settings", ""),
    ("11-together-hub", "title", "Settings", "Ride together"),
    ("12-together-address", "title", "Settings", "Join an address"),
    ("13-together-lobby", "title", "Settings", "Lobby"),
    ("14-settings-top", "settings", "Settings", ""),
    ("15-settings-mid", "settings", "Settings", ""),
    ("16-settings-bottom", "settings", "Settings", ""),
    ("17-pairing", "settings", "Trainers", ""),
    ("18-heart-rate", "settings", "Heart rate", ""),
    ("19-cast-tv", "settings", "Cast to TV", ""),
    ("19b-settings-cast-tv", "settings", "Cast to TV", ""),
    ("20-confirm-quit-title", "confirm-quit", "Settings", ""),
    ("21-pause-top", "pause", "Settings", ""),
    ("22-pause-bottom", "pause", "Settings", ""),
    ("23-confirm-end", "confirm-end", "Settings", ""),
    ("24-confirm-restart", "confirm-restart", "Settings", ""),
    ("25-summary", "summary", "Settings", ""),
    ("26-pause-workout", "pause", "Settings", ""),
    ("27-together-friends", "title", "Settings", "Friends riding"),
    ("28-together-find", "title", "Settings", "Find a ride"),
    ("29-pause-in-group", "pause", "Settings", ""),
    ("30-net-riders", "net-riders", "Settings", ""),
]
failed = 0
if "MENU_SHOT_DONE" not in log:
    print("menu_shot: missing MENU_SHOT_DONE", file=sys.stderr)
    failed = 1
if code != 0:
    print(f"menu_shot: Godot exited {code}", file=sys.stderr)
    failed = 1
for name, screen, menu, together in expected:
    line = f"MENU_SHOT {name} screen={screen} menu={menu} together={together}"
    if line not in log:
        print(f"menu_shot: log missing exact line: {line}", file=sys.stderr)
        failed = 1
    path = out / f"{name}.png"
    if not path.is_file() or path.stat().st_size < 64:
        print(f"menu_shot: missing or empty {path}", file=sys.stderr)
        failed = 1
        continue
    blob = path.read_bytes()[:24]
    if blob[:8] != b"\x89PNG\r\n\x1a\n":
        print(f"menu_shot: not a png {path}", file=sys.stderr)
        failed = 1
        continue
    width, height = struct.unpack(">II", blob[16:24])
    if (width, height) != (1280, 800):
        print(f"menu_shot: {path.name} is {width}x{height}", file=sys.stderr)
        failed = 1
    else:
        print(f"MENU_SHOT_PNG {name} {width}x{height} bytes={path.stat().st_size}")
sys.exit(failed)
PY
rm -f "$log"
rm -rf "$SHOT_DIR"
