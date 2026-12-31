#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DIST="${SCRIPT_DIR}/_dist"
ASSETS="${DIST}/assets"

rm -rf "${DIST}"
mkdir -p "${ASSETS}"

cp "${SCRIPT_DIR}/index.html" "${SCRIPT_DIR}/toolkit.html" "${SCRIPT_DIR}/contribute.html" "${SCRIPT_DIR}/courses.html" "${SCRIPT_DIR}/models.html" "${SCRIPT_DIR}/style.css" "${SCRIPT_DIR}/script.js" "${DIST}/"
touch "${DIST}/.nojekyll"

copy_asset() {
  local src="$1"
  local dest_name="$2"
  local full_src="${REPO_ROOT}/${src}"
  if [[ ! -f "${full_src}" ]]; then
    echo "build: missing source ${src}" >&2
    exit 1
  fi
  cp "${full_src}" "${ASSETS}/${dest_name}"
}

# Showcase captures
copy_asset "docs/img/shots/showcase/ride-together.png" "ride-together.png"
copy_asset "docs/img/shots/showcase/gravel-ride.png" "gravel-ride.png"
copy_asset "docs/img/shots/showcase/millbrook-ride.png" "millbrook-ride.png"
copy_asset "docs/img/shots/showcase/desert-ride.png" "desert-ride.png"
copy_asset "docs/img/shots/showcase/penguin-pass-ride.png" "penguin-pass-ride.png"
copy_asset "docs/img/shots/showcase/lonely-road-ride.png" "lonely-road-ride.png"
copy_asset "docs/img/shots/showcase/jungle-ride.png" "jungle-ride.png"
copy_asset "docs/img/shots/showcase/salt-basin-ride.png" "salt-basin-ride.png"
copy_asset "docs/img/shots/showcase/vineyard-terraces-ride.png" "vineyard-terraces-ride.png"
copy_asset "docs/img/shots/showcase/fjord-shelf-ride.png" "fjord-shelf-ride.png"
copy_asset "docs/img/shots/showcase/tidewater-headland-ride.png" "tidewater-headland-ride.png"
copy_asset "docs/img/shots/showcase/harbour-crit-ride.png" "harbour-crit-ride.png"
copy_asset "docs/img/shots/showcase/crater-bore-ride.png" "crater-bore-ride.png"
copy_asset "docs/img/shots/showcase/cinder-corkscrew-ride.png" "cinder-corkscrew-ride.png"
copy_asset "docs/img/shots/showcase/double-crossover-ride.png" "double-crossover-ride.png"
copy_asset "docs/img/shots/showcase/jungle-temple-run.png" "jungle-temple-run.png"
copy_asset "docs/img/shots/showcase/salt-basin-windmill.png" "salt-basin-windmill.png"
copy_asset "docs/img/shots/showcase/vineyard-stair.png" "vineyard-stair.png"
copy_asset "docs/img/shots/showcase/fjord-tunnel.png" "fjord-tunnel.png"
copy_asset "docs/img/shots/showcase/tidewater-strand.png" "tidewater-strand.png"
copy_asset "docs/img/shots/showcase/harbour-lock-cut.png" "harbour-lock-cut.png"
copy_asset "docs/img/shots/showcase/crater-bore-portal.png" "crater-bore-portal.png"
copy_asset "docs/img/shots/showcase/cinder-crest.png" "cinder-crest.png"
copy_asset "docs/img/shots/showcase/double-crossover-tunnel.png" "double-crossover-tunnel.png"
copy_asset "docs/img/shots/showcase/penguin-pass-col.png" "penguin-pass-col.png"
copy_asset "docs/img/shots/showcase/title.png" "title.png"
copy_asset "docs/img/shots/showcase/course-picker.png" "course-picker.png"
copy_asset "docs/img/shots/showcase/workout-picker.png" "workout-picker.png"
copy_asset "docs/img/shots/showcase/rider-bike.png" "rider-bike.png"
copy_asset "docs/img/shots/showcase/progress.png" "progress.png"
copy_asset "docs/img/shots/showcase/pr-celebration.png" "pr-celebration.png"
copy_asset "docs/img/shots/showcase/settings.png" "settings.png"
copy_asset "docs/img/shots/showcase/coaching-metrics.png" "coaching-metrics.png"
copy_asset "docs/img/shots/showcase/coaching-hr-zone.png" "coaching-hr-zone.png"
copy_asset "docs/img/shots/showcase/coaching-trends.png" "coaching-trends.png"
copy_asset "docs/img/shots/showcase/companion-dashboard.png" "companion-dashboard.png"

# Model preview renders (asset toolkit page)
for name in pp_water_chain pp_pines_lineup pp_rocks_shapes pp_bridge pp_hut pp_waterfall pp_bush_types; do
  copy_asset "tools/models/previews/${name}.png" "${name}.png"
done

# Steam screenshots → flat asset names
for name in alpine-peloton-1080 desert-volcano-1080 workout-1080; do
  copy_asset "docs/img/shots/steam/${name}.png" "${name}.png"
done

# Atmosphere strip
for name in alpine-dawn alpine-sunset desert-sunset alpine-night moon-night alpine-clouds alpine-fog alpine-rain alpine-rainbow alpine-snow; do
  copy_asset "docs/img/world/atmosphere/${name}.png" "${name}.png"
done

# Brand marks & hero artwork
copy_asset "packaging/steam/assets/shortcut-icon-256x256.png" "shortcut-icon-256x256.png"
copy_asset "godot/assets/logo-mark.svg" "logo-mark.svg"
copy_asset "packaging/steam/assets/library-hero-3840x1240.png" "library-hero.png"
copy_asset "packaging/steam/assets/main-capsule-1232x706.png" "og-card.png"

# Gameplay trailer
copy_asset "docs/img/trailer.mp4" "trailer.mp4"
copy_asset "docs/img/trailer-poster.jpg" "trailer-poster.jpg"

echo "build: verifying asset references in HTML pages and script.js"
missing=0
while IFS= read -r ref; do
  [[ -z "${ref}" ]] && continue
  path="${DIST}/${ref}"
  if [[ ! -e "${path}" ]]; then
    echo "build: missing referenced file ${ref}" >&2
    missing=$((missing + 1))
  fi
done < <(
  {
    grep -ohE 'src="assets/[a-zA-Z0-9_.-]+"' "${DIST}/index.html" "${DIST}/toolkit.html" "${DIST}/contribute.html" "${DIST}/courses.html" "${DIST}/models.html" | sed 's/^src="//;s/"$//'
    grep -ohE 'poster="assets/[a-zA-Z0-9_.-]+"' "${DIST}/index.html" "${DIST}/toolkit.html" "${DIST}/contribute.html" "${DIST}/courses.html" "${DIST}/models.html" | sed 's/^poster="//;s/"$//'
    grep -ohE '"assets/[a-zA-Z0-9_.-]+"' "${DIST}/script.js" | tr -d '"'
  } | sort -u
)

if [[ "${missing}" -gt 0 ]]; then
  echo "build: ${missing} asset(s) missing" >&2
  exit 1
fi

echo "build: OK — output at ${DIST}"