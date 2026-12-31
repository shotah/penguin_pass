#!/usr/bin/env bash
# Capture gameplay clips with godot/tests/clip.gd, synthesize optional Gemini TTS
# narration from tools/steam/trailer-script.json, and mux a Steam-ready trailer.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
SCRIPT="${SCRIPT:-$ROOT/tools/steam/trailer-script.json}"
OUT_DIR="${OUT_DIR:-$ROOT/target/trailer}"
WRITE_WEB="${WRITE_WEB:-1}"
WEB_OUT="${WEB_OUT:-$ROOT/docs/img/trailer.mp4}"
POSTER_OUT="${POSTER_OUT:-$ROOT/docs/img/trailer-poster.jpg}"
WIDTH="${WIDTH:-1920}"
HEIGHT="${HEIGHT:-1080}"
FPS="${FPS:-60}"
ENDCARD="${ENDCARD:-1}"
CAPTIONS="${CAPTIONS:-1}"
VO="${VO:-1}"
VOICE="${VOICE:-}"
REUSE_CLIPS="${REUSE_CLIPS:-0}"
MUSIC="${MUSIC:-}"
MUSIC_START="${MUSIC_START:-}"
FADE="${FADE:-}"

FONT="$ROOT/godot/assets/fonts/barlow-semi-condensed/BarlowSemiCondensed-Bold.ttf"
HERO_IMG="$ROOT/packaging/steam/assets/library-hero-3840x1240.png"
LOGO_IMG="$ROOT/packaging/steam/assets/library-logo-1280x720.png"

if [[ ! -f "$SCRIPT" ]]; then
  echo "trailer script not found: $SCRIPT" >&2
  exit 1
fi

# shellcheck source=tools/godot-env.sh
source "$ROOT/tools/godot-env.sh"
# shellcheck source=tools/godot-launch.sh
source "$ROOT/tools/godot-launch.sh"
# Keep capture windows in the foreground by default: minimizing a Vulkan window
# on Linux/KWin can throttle SubViewport redraws and cause repeated/stuttering frames.
export PENGUIN_PASS_BACKGROUND="${PENGUIN_PASS_BACKGROUND:-0}"
fill_godot_cmd
GODOT_CMD=("${godot_cmd[@]}")

mkdir -p "$OUT_DIR/clips"

# Load defaults from trailer-script.json when env vars are unset.
eval "$(python3 - "$SCRIPT" "$ROOT" <<'PY'
import json, shlex, sys
from pathlib import Path

spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
root = Path(sys.argv[2])
music = spec.get("music") or "godot/assets/music/bathing-in-the-sun.mp3"
if music != "none" and not Path(music).is_absolute():
    music = str(root / music)
print(f"DEFAULT_VOICE={shlex.quote(str(spec.get('voice') or 'Puck'))}")
print(f"DEFAULT_FADE={shlex.quote(str(spec.get('fade_s', 0.35)))}")
print(f"VO_LEAD_IN={shlex.quote(str(spec.get('vo_lead_in_s', 0.30)))}")
print(f"VO_TAIL_PAD={shlex.quote(str(spec.get('vo_tail_pad_s', 0.45)))}")
print(f"DEFAULT_MUSIC={shlex.quote(music)}")
print(f"DEFAULT_MUSIC_START={shlex.quote(str(spec.get('music_start_s', 8.0)))}")
PY
)"

VOICE="${VOICE:-$DEFAULT_VOICE}"
FADE="${FADE:-$DEFAULT_FADE}"
MUSIC="${MUSIC:-$DEFAULT_MUSIC}"
MUSIC_START="${MUSIC_START:-$DEFAULT_MUSIC_START}"

if [[ $# -gt 0 ]]; then
  SCENES=("$@")
else
  mapfile -t SCENES < <(python3 - "$SCRIPT" <<'PY'
import json, sys
from pathlib import Path
spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
for s in spec.get("scenes", []):
    print(s["id"])
PY
)
fi

VO_MANIFEST=""
if [[ "$VO" == "1" ]]; then
  vo_filter_args=("${SCENES[@]}")
  if [[ "$ENDCARD" == "1" ]]; then
    vo_filter_args+=("endcard")
  fi
  python3 "$ROOT/tools/tts_gemini.py" trailer \
    --script "$SCRIPT" \
    --voice "$VOICE" \
    --out "$OUT_DIR/vo" \
    --scenes "${vo_filter_args[@]}"
  VO_MANIFEST="$OUT_DIR/vo/${VOICE}/manifest.json"
fi

work_dir=""
godot_log=""

cleanup() {
  if [[ -n "${work_dir:-}" && -d "$work_dir" ]]; then
    rm -rf "$work_dir"
  fi
  if [[ -n "${godot_log:-}" && -f "$godot_log" ]]; then
    rm -f "$godot_log"
  fi
}
trap cleanup EXIT INT TERM

# Resolve final duration for one clip (scene id or "endcard"), ensuring VO fits cleanly.
clip_duration_for() {
  local id="$1"
  python3 - "$SCRIPT" "$VO_MANIFEST" "$id" "$VO_LEAD_IN" "$VO_TAIL_PAD" <<'PY'
import json, math, sys
from pathlib import Path

spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
manifest_path = sys.argv[2]
cid = sys.argv[3]
lead_in = float(sys.argv[4])
tail_pad = float(sys.argv[5])

if cid == "endcard":
    base = float((spec.get("endcard") or {}).get("duration_s", 5.0))
else:
    scene = next((s for s in spec.get("scenes", []) if s["id"] == cid), None)
    if scene is None:
        raise SystemExit(f"unknown scene id in script: {cid}")
    base = float(scene.get("duration_s", 5.0))

vo_dur = 0.0
if manifest_path and Path(manifest_path).is_file():
    m = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    info = (m.get("clips") or {}).get(cid)
    if info:
        vo_dur = float(info.get("duration_s", 0.0))

needed = vo_dur + lead_in + tail_pad if vo_dur > 0.0 else 0.0
dur = max(base, math.ceil(needed * 10.0) / 10.0)
print(f"{dur:.2f}")
PY
}

capture_scene() {
  local scene="$1"
  local dur="$2"
  local clip="$OUT_DIR/clips/${scene}.mp4"
  if [[ "$REUSE_CLIPS" == "1" && -s "$clip" ]]; then
    echo "reusing $clip (${dur}s)"
    return
  fi

  local frames
  frames=$(python3 -c "print(int(round(float('${dur}') * float('${FPS}'))))")

  # Export scene parameters from JSON.
  eval "$(python3 - "$SCRIPT" "$scene" <<'PY'
import json, shlex, sys
from pathlib import Path

spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
sid = sys.argv[2]
s = next((item for item in spec.get("scenes", []) if item["id"] == sid), None)
if s is None:
    raise SystemExit(f"unknown scene: {sid}")

def out(k, v):
    print(f"{k}={shlex.quote(str(v))}")

out("S_COURSE", s.get("course", "penguin_pass"))
out("S_DISTANCE", s.get("distance_m", 120))
out("S_POWER", s.get("power_w", 240))
out("S_SEEK_POWER", s.get("seek_power_w", -1))
out("S_ADVANCE", s.get("advance_s", 0))
out("S_SETTLE", s.get("settle", 30))
out("S_CAMERA", s.get("camera", "chase"))
out("S_TOD", s.get("time_of_day", "day"))
out("S_WEATHER", s.get("weather", "light-clouds"))
out("S_BOTS", s.get("bots", 12))
out("S_RIDER", s.get("rider", "nils"))
out("S_BIKE", s.get("bike", "all-rounder"))
out("S_KIT", s.get("kit", "default"))
out("S_WORKOUT", s.get("workout", -1))
out("S_FISH", "1" if s.get("fish") else "0")
out("S_NET", "1" if s.get("net") else "0")
out("S_PR", s.get("pr", ""))
out("S_PR_FRAME", s.get("pr_frame", 30))
out("S_SKY_TIME", s.get("sky_time", ""))
out("S_SKY_WEATHER", s.get("sky_weather", ""))
out("S_CAPTION", s.get("caption", ""))
out("S_CAPTION_Y", s.get("caption_y", 124))
PY
)"

  mkdir -p "$OUT_DIR/tmp"
  work_dir=$(mktemp -d "${TMPDIR:-$OUT_DIR/tmp}/pp-trailer-${scene}-XXXXXX")
  local raw="$work_dir/frames.raw"
  local settings="$work_dir/settings.toml"
  local course_line=""
  local preloaded=0
  if [[ -f "$ROOT/godot/routes/${S_COURSE}/route.json" ]]; then
    course_line="course = \"${S_COURSE}\""
    preloaded=1
  elif [[ "$S_COURSE" == "endless" ]]; then
    course_line=$'[course]\nendless = true\nseed = 1'
    preloaded=1
  fi

  cat >"$settings" <<EOF
fullscreen = false
dashboard_enabled = false
music_volume = 0
announcer = "off"
ftp_w = 200
rider = "${S_RIDER}"
bike = "${S_BIKE}"
kit = "${S_KIT}"
time_of_day = "${S_TOD}"
weather = "${S_WEATHER}"
bots_count = ${S_BOTS}
${course_line}
EOF

  godot_log=$(mktemp "${TMPDIR:-$OUT_DIR/tmp}/pp-clip-${scene}-XXXXXX.log")
  local -a extra_net=()
  local -a clip_args=(
    --course "$S_COURSE"
    --distance "$S_DISTANCE"
    --power "$S_POWER"
    --settle "$S_SETTLE"
    --camera "$S_CAMERA"
  )
  if [[ "$preloaded" == "1" ]]; then
    clip_args+=(--preloaded)
  fi
  if [[ "$S_SEEK_POWER" != "-1" ]]; then
    clip_args+=(--seek-power "$S_SEEK_POWER")
  fi
  if [[ "$S_ADVANCE" != "0" && "$S_ADVANCE" != "0.0" ]]; then
    clip_args+=(--advance "$S_ADVANCE")
  fi
  if [[ "$S_WORKOUT" != "-1" ]]; then
    clip_args+=(--workout "$S_WORKOUT")
  fi
  if [[ "$S_FISH" == "1" ]]; then
    clip_args+=(--fish)
  fi
  if [[ "$S_NET" == "1" ]]; then
    clip_args+=(--net)
    extra_net=(--net-fake-riders 5 --net-autostart)
  fi
  if [[ -n "$S_PR" ]]; then
    clip_args+=(--pr "$S_PR" --pr-frame "$S_PR_FRAME")
  fi
  if [[ -n "$S_SKY_TIME" && -n "$S_SKY_WEATHER" ]]; then
    clip_args+=(--sky-time "$S_SKY_TIME" --sky-weather "$S_SKY_WEATHER")
  fi

  set +e
  run_godot "${GODOT_CMD[@]}" --windowed --fixed-fps "$FPS" --audio-driver Dummy --path "$ROOT/godot" \
    --script res://tests/clip.gd -- \
    --no-bluetooth --fake-trainer --no-sound \
    --settings "$settings" \
    "${extra_net[@]}" \
    --raw "$raw" --width "$WIDTH" --height "$HEIGHT" --frames "$frames" \
    "${clip_args[@]}" 2>&1 | tee "$godot_log"
  local godot_status=${PIPESTATUS[0]}
  set -e

  if ! grep -q 'PENGUIN_PASS_CLIP_DONE' "$godot_log"; then
    echo "missing PENGUIN_PASS_CLIP_DONE for scene $scene" >&2
    exit 1
  fi
  if [[ ! -s "$raw" ]]; then
    echo "missing or empty raw frames for scene $scene: $raw" >&2
    exit 1
  fi
  if [[ "$godot_status" -ne 0 ]]; then
    echo "Godot exited $godot_status after PENGUIN_PASS_CLIP_DONE (ignored)" >&2
  fi

  local -a ffmpeg_args=(
    -hide_banner -loglevel error -y
    -f rawvideo -pix_fmt rgb24 -s "${WIDTH}x${HEIGHT}" -r "$FPS" -i "$raw"
  )
  if [[ "$CAPTIONS" == "1" && -f "$FONT" && -n "$S_CAPTION" ]]; then
    local vf
    vf=$(python3 - "$FONT" "$S_CAPTION" "$S_CAPTION_Y" "$dur" <<'PY'
import sys
font, text, y, dur = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
out0 = max(0.9, dur - 0.85)
out1 = max(out0 + 0.2, dur - 0.45)
esc = text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
alpha = (
    f"if(lt(t\\,0.35)\\,0\\,"
    f"if(lt(t\\,0.75)\\,(t-0.35)/0.4\\,"
    f"if(lt(t\\,{out0:.2f})\\,1\\,"
    f"if(lt(t\\,{out1:.2f})\\,({out1:.2f}-t)/0.4\\,0))))"
)
print(
    f"drawtext=fontfile={font}:text='{esc}':x=72:y={y}:fontsize=34:"
    f"fontcolor=white:box=1:boxcolor=0x0B101C@0.78:boxborderw=14:alpha='{alpha}'"
)
PY
)
    ffmpeg_args+=(-vf "$vf")
  fi
  ffmpeg_args+=(
    -c:v libx264 -preset fast -crf 14 -pix_fmt yuv420p
    "$clip"
  )

  if ! ffmpeg "${ffmpeg_args[@]}"; then
    echo "ffmpeg encode failed for scene $scene" >&2
    exit 1
  fi

  rm -rf "$work_dir"
  rm -f "$godot_log"
  work_dir=""
  godot_log=""

  python3 - "$clip" "$scene" <<'PY'
import subprocess, sys
path, scene = sys.argv[1], sys.argv[2]
w, h = 160, 90
raw = subprocess.check_output(
    ["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
)
fsz = w * h
n = len(raw) // fsz
diffs = [
    sum(abs(x - y) for x, y in zip(raw[i * fsz:(i + 1) * fsz], raw[(i + 1) * fsz:(i + 2) * fsz])) / fsz
    for i in range(n - 1)
]
frozen = sum(1 for d in diffs if d < 0.08)
mean = sum(diffs) / max(1, len(diffs))
print(f"smoothness {scene}: frames={n} mean={mean:.2f} min={min(diffs):.2f} max={max(diffs):.2f} frozen={frozen}")
if frozen > 3:
    raise SystemExit(f"stutter detected in {scene}: {frozen} frozen frames (run with PENGUIN_PASS_BACKGROUND=0)")
PY

  echo "captured $clip ($S_COURSE, ${dur}s)"
}

build_endcard() {
  local dur="$1"
  local out="$OUT_DIR/clips/endcard.mp4"
  if [[ ! -f "$HERO_IMG" ]]; then
    echo "endcard: missing hero image: $HERO_IMG" >&2
    exit 1
  fi
  if [[ ! -f "$LOGO_IMG" ]]; then
    echo "endcard: missing logo image: $LOGO_IMG" >&2
    exit 1
  fi
  if [[ ! -f "$FONT" ]]; then
    echo "endcard: missing font: $FONT" >&2
    exit 1
  fi
  eval "$(python3 - "$SCRIPT" <<'PY'
import json, shlex, sys
from pathlib import Path
spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
ec = spec.get("endcard") or {}
print(f"EC_LINE1={shlex.quote(str(ec.get('line1', 'SMART TRAINERS  ·  REAL CLIMBS  ·  ZERO SUBSCRIPTION')))}")
print(f"EC_LINE2={shlex.quote(str(ec.get('line2', 'FREE & OPEN SOURCE  ·  LINUX  ·  STEAM DECK  ·  WINDOWS  ·  MACOS')))}")
PY
)"
  local fade_out
  fade_out=$(python3 -c "print(f'{max(0.0, float(\"${dur}\") - 0.6):.2f}')")
  local filter
  filter=$(cat <<EOF
[0:v]scale=${WIDTH}:${HEIGHT}:force_original_aspect_ratio=increase,crop=${WIDTH}:${HEIGHT},drawbox=x=0:y=0:w=iw:h=ih:color=0x0B101C@0.38:t=fill[bg];
[1:v]scale=1080:-1[logo];
[bg][logo]overlay=x=(W-w)/2:y=(H-h)/2-70[v1];
[v1]drawtext=fontfile=${FONT}:text='${EC_LINE1}':fontsize=42:fontcolor=white:shadowcolor=0x0B101C@0.85:shadowx=0:shadowy=3:x=(w-text_w)/2:y=h/2+190[v2];
[v2]drawtext=fontfile=${FONT}:text='${EC_LINE2}':fontsize=28:fontcolor=0x93C5FD:shadowcolor=0x0B101C@0.85:shadowx=0:shadowy=3:x=(w-text_w)/2:y=h/2+255,fade=t=out:st=${fade_out}:d=0.6[vout]
EOF
)
  if ! ffmpeg -hide_banner -loglevel error -y \
    -loop 1 -t "$dur" -i "$HERO_IMG" \
    -i "$LOGO_IMG" \
    -filter_complex "$filter" \
    -map "[vout]" \
    -r "$FPS" \
    -c:v libx264 -preset fast -crf 14 -pix_fmt yuv420p \
    "$out"; then
    echo "ffmpeg endcard encode failed" >&2
    exit 1
  fi
  echo "built $out (${dur}s)"
}

clip_ids=()
clip_paths=()
clip_durs=()

for scene in "${SCENES[@]}"; do
  dur=$(clip_duration_for "$scene")
  capture_scene "$scene" "$dur"
  clip_ids+=("$scene")
  clip_paths+=("$OUT_DIR/clips/${scene}.mp4")
  clip_durs+=("$dur")
done

if [[ "$ENDCARD" == "1" ]]; then
  endcard_dur=$(clip_duration_for "endcard")
  build_endcard "$endcard_dur"
  clip_ids+=("endcard")
  clip_paths+=("$OUT_DIR/clips/endcard.mp4")
  clip_durs+=("$endcard_dur")
fi

trailer="$OUT_DIR/trailer.mp4"

# Assemble ffmpeg command in Python for exact xfade offsets and sidechain VO ducking.
python3 - \
  "$trailer" "$FPS" "$FADE" "$MUSIC" "$MUSIC_START" "$VO_MANIFEST" "$VO_LEAD_IN" \
  "$(IFS=,; echo "${clip_ids[*]}")" \
  "$(IFS=,; echo "${clip_paths[*]}")" \
  "$(IFS=,; echo "${clip_durs[*]}")" <<'PY'
import json, subprocess, sys
from pathlib import Path

out_path = sys.argv[1]
fps = sys.argv[2]
fade = float(sys.argv[3])
music = sys.argv[4]
music_start = float(sys.argv[5])
vo_manifest_path = sys.argv[6]
vo_lead_in = float(sys.argv[7])
ids = sys.argv[8].split(",")
paths = sys.argv[9].split(",")
durs = [float(x) for x in sys.argv[10].split(",")]

n = len(paths)
offsets = []
cur = 0.0
for i, d in enumerate(durs):
    offsets.append(cur)
    cur += d - (fade if i + 1 < n else 0.0)
total_dur = cur

# Video filtergraph
vparts = []
if n == 1:
    vparts.append(f"[0:v]fps={fps}[vout]")
else:
    prev = "0:v"
    for i in range(1, n):
        label = "vout" if i == n - 1 else f"v{i}"
        vparts.append(
            f"[{prev}][{i}:v]xfade=transition=fade:duration={fade:.3f}:offset={offsets[i]:.3f}[{label}]"
        )
        prev = label

cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
for p in paths:
    cmd += ["-i", p]

# Music / bed input at index `n`
music_idx = n
if music == "none":
    cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
else:
    if not Path(music).is_file():
        raise SystemExit(f"music file not found: {music}")
    cmd += ["-i", music]

# VO inputs starting at index `n + 1`
vo_entries = []
if vo_manifest_path and Path(vo_manifest_path).is_file():
    manifest = json.loads(Path(vo_manifest_path).read_text(encoding="utf-8"))
    clips = manifest.get("clips") or {}
    for idx, cid in enumerate(ids):
        info = clips.get(cid)
        if info and Path(info["path"]).is_file():
            start_s = offsets[idx] + vo_lead_in
            vo_entries.append((cid, info["path"], start_s))
            cmd += ["-i", info["path"]]

aparts = []
fade_out_st = max(0.0, total_dur - 2.0)

if music == "none":
    aparts.append(f"[{music_idx}:a]atrim=duration={total_dur:.3f},asetpts=PTS-STARTPTS[bed]")
else:
    bed_vol = 0.56 if vo_entries else 0.92
    aparts.append(
        f"[{music_idx}:a]atrim=start={music_start:.3f},asetpts=PTS-STARTPTS,"
        f"atrim=duration={total_dur:.3f},aresample=48000,"
        f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"volume={bed_vol:.2f},"
        f"afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_st:.3f}:d=2.0[bed]"
    )

if not vo_entries:
    aparts.append("[bed]anull[aout]")
else:
    vo_labels = []
    for k, (_cid, _vpath, start_s) in enumerate(vo_entries):
        in_idx = music_idx + 1 + k
        delay_ms = max(0, int(round(start_s * 1000.0)))
        lbl = f"vo{k}"
        aparts.append(
            f"[{in_idx}:a]aresample=48000,"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"adelay={delay_ms}|{delay_ms},"
            f"apad=whole_dur={total_dur:.3f},"
            f"atrim=duration={total_dur:.3f}[{lbl}]"
        )
        vo_labels.append(f"[{lbl}]")
    if len(vo_labels) == 1:
        aparts.append(f"{vo_labels[0]}volume=1.12,asplit=2[vo_sc][vo_out]")
    else:
        aparts.append(
            f"{''.join(vo_labels)}amix=inputs={len(vo_labels)}:normalize=0:dropout_transition=0,"
            f"volume=1.12,asplit=2[vo_sc][vo_out]"
        )
    if music == "none":
        aparts.append("[vo_out]alimiter=limit=0.95[aout]")
    else:
        aparts.append(
            "[bed][vo_sc]sidechaincompress=threshold=0.025:ratio=5:attack=35:release=320:makeup=1[bed_ducked]"
        )
        aparts.append(
            "[bed_ducked][vo_out]amix=inputs=2:normalize=0:dropout_transition=0,"
            "alimiter=limit=0.95[aout]"
        )

filter_complex = ";".join(vparts + aparts)
cmd += [
    "-filter_complex", filter_complex,
    "-map", "[vout]", "-map", "[aout]",
    "-c:v", "libx264", "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p",
    "-b:v", "20M", "-maxrate", "22M", "-bufsize", "40M", "-r", str(fps),
    "-movflags", "+faststart",
    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
    "-t", f"{total_dur:.3f}",
    out_path,
]
print(f"muxing {n} clips ({total_dur:.2f}s) with {len(vo_entries)} VO lines -> {out_path}")
subprocess.run(cmd, check=True)
PY

echo "trailer: $trailer"
ffprobe -hide_banner -show_entries format=duration,size:stream=codec_name,width,height,avg_frame_rate \
  -of default=noprint_wrappers=1 "$trailer"

if [[ "$WRITE_WEB" == "1" ]]; then
  mkdir -p "$(dirname "$WEB_OUT")" "$(dirname "$POSTER_OUT")"
  ffmpeg -hide_banner -loglevel error -y -i "$trailer" \
    -vf "scale=1280:720,fps=30" \
    -c:v libx264 -preset slow -crf 26 -profile:v main -pix_fmt yuv420p -movflags +faststart \
    -c:a aac -b:a 128k -ar 48000 -ac 2 \
    "$WEB_OUT"
  poster_dir=$(dirname "$POSTER_OUT")
  if [[ -f "$ROOT/tools/steam/make-thumbnails.py" ]]; then
    python3 "$ROOT/tools/steam/make-thumbnails.py" --out-dir "$poster_dir" --poster "$POSTER_OUT"
  else
    poster_ts=$(python3 -c "print(2.4)")
    ffmpeg -hide_banner -loglevel error -y -ss "$poster_ts" -i "$trailer" \
      -vf "scale=1280:720" -frames:v 1 -q:v 3 "$POSTER_OUT"
  fi
  echo "web trailer: $WEB_OUT"
  echo "poster: $POSTER_OUT"
fi
