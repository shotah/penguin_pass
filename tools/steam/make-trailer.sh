#!/usr/bin/env bash
# Capture gameplay clips with godot/tests/clip.gd and mux a Steam-ready trailer.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT_DIR="${OUT_DIR:-$ROOT/target/trailer}"
WRITE_WEB="${WRITE_WEB:-1}"
WEB_OUT="${WEB_OUT:-$ROOT/docs/img/trailer.mp4}"
POSTER_OUT="${POSTER_OUT:-$ROOT/docs/img/trailer-poster.jpg}"
WIDTH="${WIDTH:-1920}"
HEIGHT="${HEIGHT:-1080}"
FPS="${FPS:-60}"
CLIP_SECS="${CLIP_SECS:-6}"
FADE="${FADE:-0.4}"
ENDCARD="${ENDCARD:-1}"
ENDCARD_SECS="${ENDCARD_SECS:-4.5}"
CAPTIONS="${CAPTIONS:-1}"
MUSIC="${MUSIC:-$ROOT/godot/assets/music/bathing-in-the-sun.mp3}"
MUSIC_START="${MUSIC_START:-8}"

FONT="$ROOT/godot/assets/fonts/barlow-semi-condensed/BarlowSemiCondensed-Bold.ttf"
HERO_IMG="$ROOT/packaging/steam/assets/library-hero-3840x1240.png"
LOGO_IMG="$ROOT/packaging/steam/assets/library-logo-1280x720.png"

# shellcheck source=tools/godot-env.sh
source "$ROOT/tools/godot-env.sh"
GODOT_LOCAL="$GODOT_BIN"
GODOT_CMD=()
if [[ -n "${GODOT:-}" ]]; then
  GODOT_CMD=("$GODOT")
elif [[ -x "$GODOT_LOCAL" ]]; then
  GODOT_CMD=("$GODOT_LOCAL")
else
  GODOT_CMD=(flatpak run org.godotengine.Godot)
fi

FRAMES=$(python3 -c "print(int(float('${CLIP_SECS}') * float('${FPS}')))")

if [[ $# -gt 0 ]]; then
  SCENES=("$@")
else
  SCENES=(millbrook redrock penguin gravel workout multiplayer night)
fi

mkdir -p "$OUT_DIR/clips"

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

scene_time_of_day() {
  case "$1" in
    sunrise) echo dawn ;;
    night) echo night ;;
    redrock | desert) echo sunset ;;
    *) echo day ;;
  esac
}

scene_weather() {
  case "$1" in
    millbrook | sunrise | penguin | multiplayer | gravel | redrock | desert | workout) echo light-clouds ;;
    night) echo clear ;;
    *) echo light-clouds ;;
  esac
}

scene_bots() {
  case "$1" in
    multiplayer) echo 0 ;;
    millbrook | sunrise | penguin | workout) echo 16 ;;
    gravel | redrock | desert | night) echo 12 ;;
    *) echo 12 ;;
  esac
}

scene_course() {
  case "$1" in
    millbrook | sunrise | workout | multiplayer) echo millbrook_crossing ;;
    penguin) echo penguin_pass ;;
    gravel) echo gravel ;;
    redrock | night) echo redrock_caldera ;;
    desert) echo desert ;;
    *) echo millbrook_crossing ;;
  esac
}

scene_caption() {
  case "$1" in
    millbrook | sunrise) echo 'MILLBROOK CROSSING' ;;
    penguin) echo '16.5 KM FLAGSHIP ALPINE PASS' ;;
    multiplayer) echo 'RIDE TOGETHER UP TO 16' ;;
    gravel) echo 'PAVED ROADS & GRAVEL TRAILS' ;;
    workout) echo '15 STRUCTURED ERG WORKOUTS' ;;
    redrock | desert) echo 'REDROCK CALDERA' ;;
    night) echo 'DAY, DUSK & NIGHT RIDING' ;;
    *) echo '' ;;
  esac
}

scene_godot_args() {
  local scene="$1"
  local -a args=()
  case "$scene" in
    millbrook)
      args+=(--course millbrook_crossing --distance 260 --power 240 --camera chase --fish)
      ;;
    sunrise)
      args+=(--course millbrook_crossing --distance 260 --power 240 --camera chase --fish)
      ;;
    penguin)
      args+=(--course penguin_pass --distance 7880 --power 260 --camera chase)
      ;;
    multiplayer)
      args+=(--course millbrook_crossing --net --distance 260 --seek-power 480 --power 235 --camera chase --settle 240)
      ;;
    gravel)
      args+=(--course gravel --distance 150 --power 240 --camera chase)
      ;;
    redrock)
      args+=(--course redrock_caldera --distance 1935 --power 230 --camera chase)
      ;;
    desert)
      args+=(--course redrock_caldera --distance 1935 --power 230 --camera chase)
      ;;
    workout)
      args+=(--course millbrook_crossing --distance 2510 --power 182 --advance 26 --camera chase --workout 2)
      ;;
    night)
      args+=(--course redrock_caldera --distance 310 --power 220 --camera chase)
      ;;
    *)
      echo "unknown scene: $scene" >&2
      exit 1
      ;;
  esac
  printf '%s\n' "${args[@]}"
}

clip_drawtext_filter() {
  local caption="$1"
  local y="${2:-124}"
  local out0 out1 alpha_expr
  out0=$(python3 -c "print(float('${CLIP_SECS}') - 0.9)")
  out1=$(python3 -c "print(float('${CLIP_SECS}') - 0.5)")
  alpha_expr="if(lt(t\,0.4)\,0\,if(lt(t\,0.8)\,(t-0.4)/0.4\,if(lt(t\,${out0})\,1\,if(lt(t\,${out1})\,(${out1}-t)/0.4\,0))))"
  printf "drawtext=fontfile=%s:text='%s':x=72:y=%s:fontsize=34:fontcolor=white:box=1:boxcolor=0x0B101C@0.78:boxborderw=14:alpha='%s'" \
    "$FONT" "$caption" "$y" "$alpha_expr"
}

capture_scene() {
  local scene="$1"
  local clip="$OUT_DIR/clips/${scene}.mp4"
  local tod weather bots course
  tod=$(scene_time_of_day "$scene")
  weather=$(scene_weather "$scene")
  bots=$(scene_bots "$scene")
  course=$(scene_course "$scene")

  mkdir -p "$OUT_DIR/tmp"
  work_dir=$(mktemp -d "${TMPDIR:-$OUT_DIR/tmp}/pp-trailer-${scene}-XXXXXX")
  local raw="$work_dir/frames.raw"
  local settings="$work_dir/settings.toml"
  local course_line=""
  case "$course" in
    millbrook_crossing | redrock_caldera | penguin_pass | lonely_road)
      course_line="course = \"$course\""
      ;;
  esac
  cat >"$settings" <<EOF
fullscreen = false
dashboard_enabled = false
music_volume = 0
ftp_w = 200
rider = "nils"
kit = "default"
${course_line}
time_of_day = "$tod"
weather = "$weather"
bots_count = $bots
EOF

  godot_log=$(mktemp "${TMPDIR:-$OUT_DIR/tmp}/pp-clip-${scene}-XXXXXX.log")
  local -a extra_net=()
  if [[ "$scene" == "multiplayer" ]]; then
    extra_net=(--net-fake-riders 5 --net-autostart)
  fi

  local -a clip_args=()
  mapfile -t clip_args < <(scene_godot_args "$scene")

  set +e
  "${GODOT_CMD[@]}" --fixed-fps "$FPS" --audio-driver Dummy --path "$ROOT/godot" \
    --script res://tests/clip.gd -- \
    --no-bluetooth --fake-trainer --no-sound \
    --settings "$settings" \
    "${extra_net[@]}" \
    --raw "$raw" --width "$WIDTH" --height "$HEIGHT" --frames "$FRAMES" \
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
  if [[ "$CAPTIONS" == "1" && -f "$FONT" ]]; then
    local caption vf
    caption=$(scene_caption "$scene")
    if [[ -n "$caption" ]]; then
      local cap_y=124
      if [[ "$scene" == "workout" ]]; then
        cap_y=295
      fi
      vf=$(clip_drawtext_filter "$caption" "$cap_y")
      ffmpeg_args+=(-vf "$vf")
    fi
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

  echo "captured $clip ($course)"
}

build_endcard() {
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
  local fade_out
  fade_out=$(python3 -c "print(max(0.0, float('${ENDCARD_SECS}') - 0.6))")
  local line1='SMART TRAINERS  ·  REAL CLIMBS  ·  ZERO SUBSCRIPTION'
  local line2='EARLY ACCESS  ·  LINUX  ·  STEAM DECK  ·  WINDOWS  ·  MACOS'
  local filter
  filter=$(cat <<EOF
[0:v]scale=${WIDTH}:${HEIGHT}:force_original_aspect_ratio=increase,crop=${WIDTH}:${HEIGHT},drawbox=x=0:y=0:w=iw:h=ih:color=0x0B101C@0.35:t=fill[bg];
[1:v]scale=1080:-1[logo];
[bg][logo]overlay=x=(W-w)/2:y=(H-h)/2-70[v1];
[v1]drawtext=fontfile=${FONT}:text='${line1}':fontsize=42:fontcolor=white:shadowcolor=0x0B101C@0.85:shadowx=0:shadowy=3:x=(w-text_w)/2:y=h/2+190[v2];
[v2]drawtext=fontfile=${FONT}:text='${line2}':fontsize=28:fontcolor=0x93C5FD:shadowcolor=0x0B101C@0.85:shadowx=0:shadowy=3:x=(w-text_w)/2:y=h/2+255,fade=t=out:st=${fade_out}:d=0.6[vout]
EOF
)
  if ! ffmpeg -hide_banner -loglevel error -y \
    -loop 1 -t "$ENDCARD_SECS" -i "$HERO_IMG" \
    -i "$LOGO_IMG" \
    -filter_complex "$filter" \
    -map "[vout]" \
    -r "$FPS" \
    -c:v libx264 -preset fast -crf 14 -pix_fmt yuv420p \
    "$out"; then
    echo "ffmpeg endcard encode failed" >&2
    exit 1
  fi
  echo "built $out"
}

for scene in "${SCENES[@]}"; do
  capture_scene "$scene"
done

clip_paths=()
clip_durs=()
for scene in "${SCENES[@]}"; do
  clip_paths+=("$OUT_DIR/clips/${scene}.mp4")
  clip_durs+=("$CLIP_SECS")
done

if [[ "$ENDCARD" == "1" ]]; then
  build_endcard
  clip_paths+=("$OUT_DIR/clips/endcard.mp4")
  clip_durs+=("$ENDCARD_SECS")
fi

n=${#clip_paths[@]}
durs_csv=$(IFS=,; echo "${clip_durs[*]}")
total_dur=$(python3 -c "
durs = [float(x) for x in '${durs_csv}'.split(',')]
fade = float('${FADE}')
print(sum(durs) - (len(durs) - 1) * fade if len(durs) > 1 else durs[0])
")
trailer="$OUT_DIR/trailer.mp4"

build_video_filter() {
  if [[ "$n" -eq 1 ]]; then
    echo "[0:v]fps=${FPS}[vout]"
    return
  fi
  python3 -c "
durs = [float(x) for x in '${durs_csv}'.split(',')]
fade = float('${FADE}')
parts = []
prev = '0:v'
for i in range(1, len(durs)):
    offset = sum(durs[:i]) - i * fade
    label = 'vout' if i == len(durs) - 1 else f'v{i}'
    parts.append(f'[{prev}][{i}:v]xfade=transition=fade:duration={fade}:offset={offset}[{label}]')
    prev = label
print(';'.join(parts))
"
}

video_filter=$(build_video_filter)

video_inputs=()
for p in "${clip_paths[@]}"; do
  video_inputs+=(-i "$p")
done

if [[ "$MUSIC" == "none" ]]; then
  audio_filter="[${n}:a]atrim=duration=${total_dur}[aout]"
  ffmpeg -hide_banner -loglevel error -y \
    "${video_inputs[@]}" \
    -f lavfi -i "anullsrc=channel_layout=stereo:sample_rate=48000" \
    -filter_complex "${video_filter};${audio_filter}" \
    -map "[vout]" -map "[aout]" \
    -c:v libx264 -profile:v high -level 4.2 -pix_fmt yuv420p \
    -b:v 20M -maxrate 22M -bufsize 40M -r "$FPS" -movflags +faststart \
    -c:a aac -b:a 192k -ar 48000 -ac 2 \
    -shortest \
    "$trailer"
else
  if [[ ! -f "$MUSIC" ]]; then
    echo "music file not found: $MUSIC" >&2
    exit 1
  fi
  fade_out_start=$(python3 -c "d=float('${total_dur}'); print(max(0.0, d - 1.8))")
  audio_filter="[${n}:a]atrim=start=${MUSIC_START},asetpts=PTS-STARTPTS,atrim=duration=${total_dur},afade=t=in:st=0:d=0.8,afade=t=out:st=${fade_out_start}:d=1.8[aout]"
  music_inputs=("${video_inputs[@]}" -i "$MUSIC")
  ffmpeg -hide_banner -loglevel error -y \
    "${music_inputs[@]}" \
    -filter_complex "${video_filter};${audio_filter}" \
    -map "[vout]" -map "[aout]" \
    -c:v libx264 -profile:v high -level 4.2 -pix_fmt yuv420p \
    -b:v 20M -maxrate 22M -bufsize 40M -r "$FPS" -movflags +faststart \
    -c:a aac -b:a 192k -ar 48000 -ac 2 \
    -shortest \
    "$trailer"
fi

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
  poster_ts=$(python3 -c "d=float('${total_dur}'); print(min(2.5, d/2))")
  ffmpeg -hide_banner -loglevel error -y -ss "$poster_ts" -i "$trailer" \
    -vf "scale=1280:720" -frames:v 1 -q:v 3 "$POSTER_OUT"
  echo "web trailer: $WEB_OUT"
  echo "poster: $POSTER_OUT"
fi