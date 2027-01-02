#!/usr/bin/env bash
# Course load and frame-time benchmark (tour stops, vsync off, no PNGs).
# Uses the installed debug GDExtension; does not run cargo build.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck source=tools/godot-launch.sh
source "$ROOT/tools/godot-launch.sh"

DEFAULT_VIEWS="512 1024"
DEFAULT_FRAMES=120
DEFAULT_COURSES=(
    penguin_pass
    double_crossover
    lonely_road
    fjord_shelf
    harbour_crit
    welcome_to_the_jungle
)
RUN_TIMEOUT_SEC=300

VIEWS=()
FRAMES="$DEFAULT_FRAMES"
OUT_FILE=""
COURSES=()

usage() {
    echo "usage: tools/perf-bench.sh [--views \"512 1024\"] [--frames N] [--out FILE] [course ...]" >&2
    exit 1
}

tail_log() {
    local label="$1"
    local log="$2"
    echo "perf-bench: last 80 lines of $label:" >&2
    tail -n 80 "$log" >&2
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -h | --help)
            usage
            ;;
        --views)
            [[ $# -ge 2 ]] || usage
            # shellcheck disable=SC2206
            VIEWS=($2)
            shift 2
            ;;
        --frames)
            [[ $# -ge 2 ]] || usage
            FRAMES="$2"
            shift 2
            ;;
        --out)
            [[ $# -ge 2 ]] || usage
            OUT_FILE="$2"
            shift 2
            ;;
        --)
            shift
            COURSES+=("$@")
            break
            ;;
        -*)
            echo "perf-bench: unknown option $1" >&2
            usage
            ;;
        *)
            COURSES+=("$1")
            shift
            ;;
    esac
done

if [[ ${#VIEWS[@]} -eq 0 ]]; then
    # shellcheck disable=SC2206
    VIEWS=($DEFAULT_VIEWS)
fi
if [[ ${#COURSES[@]} -eq 0 ]]; then
    COURSES=("${DEFAULT_COURSES[@]}")
fi

if [[ ! -f "$ROOT/godot/bin/libpp_godot.debug.so" ]]; then
    echo "perf-bench: missing $ROOT/godot/bin/libpp_godot.debug.so (build elsewhere)" >&2
    exit 1
fi

SCRATCH="$ROOT/target/.tmp-perf-bench-$$"
mkdir -p "$SCRATCH"

cleanup() {
    rm -rf "$SCRATCH"
}
trap cleanup EXIT

resolve_course() {
    local spec="$1"
    if [[ -f "$ROOT/godot/routes/$spec/route.json" ]]; then
        COURSE_ID="$spec"
        ROUTE_JSON="$ROOT/godot/routes/$spec/route.json"
        return 0
    fi
    if [[ -f "$ROOT/godot/routes/$spec.json" ]]; then
        COURSE_ID="$spec"
        ROUTE_JSON="$ROOT/godot/routes/$spec.json"
        return 0
    fi
    echo "perf-bench: unknown course '$spec'" >&2
    return 1
}

run_course_check() {
    local route_json="$1"
    local report_dir="$2"
    local lint_log="$3"
    mkdir -p "$report_dir"
    local lint_code=0
    local pp_check="$ROOT/target/debug/pp-course-check"
    set +e
    if [[ -x "$pp_check" ]]; then
        "$pp_check" --report-dir "$report_dir" "$route_json" >"$lint_log" 2>&1
        lint_code=$?
    else
        "$ROOT/x" course-check --report-dir "$report_dir" "$route_json" >"$lint_log" 2>&1
        lint_code=$?
    fi
    set -e
    STOPS_REL=$(awk '/-stops\.txt$/ { print $1 }' "$lint_log" | tail -n 1)
    if [[ -z "$STOPS_REL" ]]; then
        echo "perf-bench: no *-stops.txt (exit $lint_code)" >&2
        tail_log "course-check" "$lint_log"
        return 1
    fi
    STOPS_FILE="$report_dir/$(basename "$STOPS_REL")"
    if [[ ! -s "$STOPS_FILE" ]]; then
        echo "perf-bench: missing or empty $STOPS_FILE" >&2
        tail_log "course-check" "$lint_log"
        return 1
    fi
    if [[ "$lint_code" -ne 0 ]]; then
        echo "perf-bench: continuing despite course-check exit $lint_code" >&2
    fi
    return 0
}

append_out() {
    [[ -n "$OUT_FILE" ]] || return 0
    printf '%s\n' "$1" >>"$OUT_FILE"
}

append_raw_lines() {
    [[ -n "$OUT_FILE" ]] || return 0
    grep -E 'PENGUIN_PASS_(BAKE|WORLD|READY|TOUR|STREAM)' "$1" >>"$OUT_FILE" || true
}

FAILED=0
WALL_START=$(date +%s)

for course in "${COURSES[@]}"; do
    COURSE_ID=""
    ROUTE_JSON=""
    resolve_course "$course" || { FAILED=1; continue; }

    REPORT_DIR="$SCRATCH/report-$COURSE_ID"
    LINT_LOG="$SCRATCH/lint-$COURSE_ID.log"
    run_course_check "$ROUTE_JSON" "$REPORT_DIR" "$LINT_LOG" || { FAILED=1; continue; }

    for view_m in "${VIEWS[@]}"; do
        SETTINGS="$SCRATCH/settings-${COURSE_ID}-${view_m}.toml"
        RUN_LOG="$SCRATCH/run-${COURSE_ID}-${view_m}.log"
        cat >"$SETTINGS" <<EOF
fullscreen = false
dashboard_enabled = false
time_of_day = "day"
weather = "clear"
course = "$COURSE_ID"
view_distance_m = $view_m
EOF

        export PENGUIN_PASS_BACKGROUND=1
        godot_cmd=()
        fill_godot_cmd
        godot_runner=("${godot_cmd[@]}")
        if [[ "${PENGUIN_PASS_BACKGROUND:-}" == 1 ]]; then
            godot_runner=("$ROOT/tools/godot-background.sh" "${godot_cmd[@]}")
        fi

        code=0
        set +e
        timeout "$RUN_TIMEOUT_SEC" "${godot_runner[@]}" --windowed --audio-driver Dummy \
            --path "$ROOT/godot" --script res://tests/shot.gd -- \
            --no-bluetooth --fake-trainer --no-sound \
            --settings "$SETTINGS" \
            --tour-file "$STOPS_FILE" --dir "$REPORT_DIR" \
            --bench --tour-frames "$FRAMES" \
            >"$RUN_LOG" 2>&1
        code=$?
        set -e

        if [[ "$code" -eq 124 ]]; then
            echo "perf-bench: timed out after ${RUN_TIMEOUT_SEC}s ($course view=$view_m)" >&2
            tail_log "godot" "$RUN_LOG"
            FAILED=1
            continue
        fi
        if ! grep -q 'PENGUIN_PASS_TOUR_DONE' "$RUN_LOG"; then
            echo "perf-bench: missing PENGUIN_PASS_TOUR_DONE ($course view=$view_m, exit $code)" >&2
            tail_log "godot" "$RUN_LOG"
            FAILED=1
            continue
        fi

        ready_ms="-"
        world_ms="-"
        bake_ms="-"
        avg="-"
        p95="-"
        max="-"
        draws="-"
        gpu="-"

        bench_line=$(grep 'PENGUIN_PASS_TOUR_BENCH ' "$RUN_LOG" | tail -n 1 || true)
        if [[ -n "$bench_line" ]]; then
            ready_ms=$(printf '%s' "$bench_line" | sed -nE 's/.*ready_ms=([0-9]+).*/\1/p')
            avg=$(printf '%s' "$bench_line" | sed -nE 's/.* avg=([0-9.]+).*/\1/p')
            p95=$(printf '%s' "$bench_line" | sed -nE 's/.* p95=([0-9.]+).*/\1/p')
            max=$(printf '%s' "$bench_line" | sed -nE 's/.* max=([0-9.]+).*/\1/p')
            draws=$(printf '%s' "$bench_line" | sed -nE 's/.* draws=([0-9.]+).*/\1/p')
            gpu=$(printf '%s' "$bench_line" | sed -nE 's/.* gpu=([0-9.]+).*/\1/p')
        fi
        if [[ -z "$draws" || "$draws" == "0" || "$draws" == "0.0" ]]; then
            echo "perf-bench: draws=0 ($course view=$view_m); frames were not rendered" >&2
            tail_log "godot" "$RUN_LOG"
            FAILED=1
            continue
        fi
        parts_line=$(grep 'PENGUIN_PASS_READY_PARTS ' "$RUN_LOG" | tail -n 1 || true)
        if [[ -n "$parts_line" ]]; then
            world_ms=$(printf '%s' "$parts_line" | sed -nE 's/.* world=([0-9]+).*/\1/p')
            [[ -n "$world_ms" ]] || world_ms="-"
        fi
        bake_line=$(grep 'PENGUIN_PASS_BAKE ' "$RUN_LOG" | head -n 1 || true)
        if [[ -n "$bake_line" ]]; then
            bake_ms=$(printf '%s' "$bake_line" | sed -nE 's/.*total_ms=([0-9]+).*/\1/p')
            [[ -n "$bake_ms" ]] || bake_ms="-"
        fi
        [[ -n "$ready_ms" ]] || ready_ms="-"

        summary="$course view=$view_m ready_ms=$ready_ms world_ms=$world_ms bake_ms=$bake_ms avg=$avg p95=$p95 max=$max draws=$draws gpu=$gpu"
        echo "$summary"
        append_out "$summary"
        append_raw_lines "$RUN_LOG"
    done
done

WALL_END=$(date +%s)
echo "perf-bench: total_elapsed_s=$((WALL_END - WALL_START))"

if [[ "$FAILED" -ne 0 ]]; then
    exit 1
fi
