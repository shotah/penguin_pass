#!/usr/bin/env bash
# Export Penguin Pass for linux, windows, or macos using the Linux Godot editor.

set -euo pipefail

TARGET="${1:-}"
case "$TARGET" in
    linux|windows|macos) ;;
    *)
        echo "usage: export-player.sh linux|windows|macos" >&2
        exit 1
        ;;
esac

ROOT=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck source=tools/godot-env.sh
source "$ROOT/tools/godot-env.sh"
godot_refresh_current_link
GODOT="$GODOT_BIN"
TPZ="$GODOT_DIR/$GODOT_TEMPLATES_TPZ"

case "$TARGET" in
    linux)
        PRESET="Linux/X11 x86_64"
        LIB="libpp_godot.release.so"
        STEAM_LIB="libsteam_api.so"
        STEAM_DEP_KEY="linux.release.x86_64"
        OUT="$ROOT/dist/penguin-pass-linux-x86_64"
        OUT_PATH="$OUT/penguin-pass.x86_64"
        LOG="$ROOT/dist/logs/export-linux.log"
        TEMPLATES=(linux_debug.x86_64 linux_release.x86_64)
        ;;
    windows)
        PRESET="Windows Desktop x86_64"
        LIB="pp_godot.release.dll"
        STEAM_LIB="steam_api64.dll"
        STEAM_DEP_KEY="windows.release.x86_64"
        OUT="$ROOT/dist/penguin-pass-windows-x86_64"
        OUT_PATH="$OUT/penguin-pass.exe"
        LOG="$ROOT/dist/logs/export-windows.log"
        TEMPLATES=(windows_debug_x86_64.exe windows_release_x86_64.exe)
        ;;
    macos)
        PRESET="macOS"
        LIB="libpp_godot.release.dylib"
        STEAM_LIB="libsteam_api.dylib"
        STEAM_DEP_KEY="macos.release"
        OUT="$ROOT/dist/penguin-pass-macos"
        OUT_PATH="$OUT/penguin-pass.app"
        LOG="$ROOT/dist/logs/export-macos.log"
        TEMPLATES=(macos.zip)
        ;;
esac

STAGE="$ROOT/dist/export-stage-${TARGET}"

[[ -x "$GODOT" ]] || { echo "export: Godot editor missing. Run ./x fetch" >&2; exit 1; }

extract_template() {
    local tpl="$1"
    local dest="$GODOT_DIR/templates/$tpl"
    if [[ -f "$dest" ]]; then
        return 0
    fi
    if [[ ! -f "$TPZ" ]]; then
        echo "export: template missing: $dest (and $TPZ not found)" >&2
        return 1
    fi
    echo "export: extracting templates/$tpl from $TPZ" >&2
    unzip -qo "$TPZ" "templates/$tpl" -d "$GODOT_DIR"
    if [[ "$tpl" == linux_* ]]; then
        chmod +x "$dest"
    fi
}

for tpl in "${TEMPLATES[@]}"; do
    if [[ ! -f "$GODOT_DIR/templates/$tpl" ]]; then
        extract_template "$tpl"
    fi
    [[ -f "$GODOT_DIR/templates/$tpl" ]] || {
        echo "export: export template still missing: $GODOT_DIR/templates/$tpl" >&2
        exit 1
    }
done

[[ -f "$ROOT/godot/bin/$LIB" ]] || {
    echo "export: release library missing ($LIB). Run PROFILE=release ./x build" >&2
    exit 1
}

mkdir -p "$ROOT/dist"
exec 9>"$ROOT/dist/export.lock"
if ! flock -n 9; then
    echo "export: waiting; another export holds $ROOT/dist/export.lock" >&2
    flock 9
fi

mkdir -p "$ROOT/dist/logs"
rm -rf "$STAGE" "$OUT"
mkdir -p "$STAGE/bin" "$OUT"

for f in project.godot icon.svg main.tscn penguin_pass.gdextension export_presets.cfg; do
    cp -a "$ROOT/godot/$f" "$STAGE/$f"
    if [[ -f "$ROOT/godot/$f.uid" ]]; then
        cp -a "$ROOT/godot/$f.uid" "$STAGE/$f.uid"
    fi
done
cp -a "$ROOT/godot/bin/$LIB" "$STAGE/bin/"
# The Linux editor loads the debug library slot during --import.
if [[ -f "$ROOT/godot/bin/libpp_godot.debug.so" ]]; then
    cp -a "$ROOT/godot/bin/libpp_godot.debug.so" "$STAGE/bin/"
elif [[ -f "$ROOT/godot/bin/libpp_godot.release.so" ]]; then
    cp -a "$ROOT/godot/bin/libpp_godot.release.so" "$STAGE/bin/libpp_godot.debug.so"
fi
HAS_STEAM_LIB=0
if [[ -f "$ROOT/godot/bin/$STEAM_LIB" ]]; then
    HAS_STEAM_LIB=1
    cp -a "$ROOT/godot/bin/$STEAM_LIB" "$STAGE/bin/"
    cat >>"$STAGE/penguin_pass.gdextension" <<EOF

[dependencies]

$STEAM_DEP_KEY = { "res://bin/$STEAM_LIB" : "" }
EOF
fi
cp -a "$ROOT/godot/assets" "$ROOT/godot/themes" "$STAGE/"
if [[ -d "$ROOT/godot/routes" ]]; then
    cp -a "$ROOT/godot/routes" "$STAGE/"
fi
if [[ -d "$ROOT/godot/shaders" ]]; then
    cp -a "$ROOT/godot/shaders" "$STAGE/"
fi
if [[ -d "$ROOT/godot/kits" ]]; then
    cp -a "$ROOT/godot/kits" "$STAGE/"
fi
rm -rf "$STAGE/assets/third_party/_incoming"

# Stage is the project that will load these files. Drop any copied live
# import cache and sidecars so this copy generates its own UIDs.
rm -rf "$STAGE/.godot"
find "$STAGE" -name '*.import' -type f -delete

sed -i "s|\\.\\./tools/|$ROOT/tools/|g" "$STAGE/export_presets.cfg"

{
    echo "=== $(date -Is) import ==="
} >"$LOG"

IMPORT_LOG="$LOG.import"
set +e
GODOT="$GODOT" "$ROOT/tools/import-assets.sh" --path "$STAGE" --log "$IMPORT_LOG" >>"$LOG" 2>&1
import_code=$?
set -e
if [[ -f "$IMPORT_LOG" ]]; then
    cat "$IMPORT_LOG" >>"$LOG"
    rm -f "$IMPORT_LOG"
fi
if [[ "$import_code" -ne 0 ]]; then
    echo "export: import failed (exit $import_code); last 80 lines of $LOG:" >&2
    tail -n 80 "$LOG" >&2
    exit "$import_code"
fi

sample="$STAGE/assets/penguin-pass/models/pp_pine_1.gltf.import"
if [[ ! -f "$sample" ]] || ! grep -q 'importer="scene"' "$sample" || grep -q 'importer="keep"' "$sample"; then
    echo "export: Godot did not convert the sample glTF importer ($sample)" >&2
    exit 1
fi

{
    echo "=== $(date -Is) export-release ==="
} >>"$LOG"

set +e
"$GODOT" --headless --path "$STAGE" --export-release "$PRESET" "$OUT_PATH" >>"$LOG" 2>&1
export_code=$?
set -e
if [[ "$export_code" -ne 0 ]]; then
    echo "export: export-release failed (exit $export_code); last 80 lines of $LOG:" >&2
    tail -n 80 "$LOG" >&2
    exit "$export_code"
fi

[[ -f "$OUT/steam_appid.txt" ]] && {
    echo "export: steam_appid.txt must not be shipped in player exports (remove $OUT/steam_appid.txt)" >&2
    exit 1
}

# Godot export omits original imported sources. Pack those raw stage files
# so a missing import can still fall back to GLTFDocument / Image.load.
pack_raw_fallback() {
    local pck="$1"
    python3 - "$pck" "$STAGE" <<'PY'
import hashlib
import os
import struct
import sys
from pathlib import Path

PACK_DIR_ENCRYPTED = 1


def pad(n, align):
    return (align - (n % align)) % align


def load_pck(path):
    data = Path(path).read_bytes()
    if data[:4] != b"GDPC":
        raise SystemExit(f"export: no GDPC header in {path}")
    off = 4
    version, major, minor, patch = struct.unpack_from("<4I", data, off)
    off += 16
    if version not in (2, 3, 4):
        raise SystemExit(f"export: unsupported pack version {version}")
    flags = struct.unpack_from("<I", data, off)[0]
    off += 4
    file_base = struct.unpack_from("<Q", data, off)[0]
    off += 8
    if flags & PACK_DIR_ENCRYPTED:
        raise SystemExit("export: encrypted PCK directory is not supported")
    if version in (3, 4):
        dir_offset = struct.unpack_from("<Q", data, off)[0]
    else:
        dir_offset = off + 64
    off = dir_offset
    count = struct.unpack_from("<I", data, off)[0]
    off += 4
    files = {}
    for _ in range(count):
        length = struct.unpack_from("<I", data, off)[0]
        off += 4
        name = data[off : off + length].decode("utf-8", "replace").rstrip("\x00")
        off += length
        file_off, size = struct.unpack_from("<QQ", data, off)
        off += 16
        off += 16
        off += 4
        files[name] = data[file_base + file_off : file_base + file_off + size]
    return version, major, minor, patch, flags, files


def write_pck(path, version, major, minor, patch, flags, files):
    names = sorted(files)
    header_size = 112 if version in (3, 4) else 104
    blobs = []
    cursor = 0
    for name in names:
        blob = files[name]
        blobs.append((name, cursor, blob))
        cursor += len(blob) + pad(len(blob), 16)
    directory = bytearray()
    directory += struct.pack("<I", len(blobs))
    encoded = []
    for name, file_off, blob in blobs:
        raw = name.encode("utf-8")
        raw += b"\x00" * pad(len(raw), 4)
        encoded.append((raw, file_off, blob))
        directory += struct.pack("<I", len(raw))
        directory += raw
        directory += struct.pack("<QQ", file_off, len(blob))
        directory += hashlib.md5(blob).digest()
        directory += struct.pack("<I", 0)
    dir_offset = header_size + cursor
    out = bytearray()
    out += b"GDPC"
    out += struct.pack("<4I", version, major, minor, patch)
    out += struct.pack("<I", flags)
    file_base = header_size
    out += struct.pack("<Q", file_base)
    if version in (3, 4):
        out += struct.pack("<Q", dir_offset)
    out += b"\x00" * (header_size - len(out))
    for _name, _file_off, blob in blobs:
        out += blob
        out += b"\x00" * pad(len(blob), 16)
    out += directory
    Path(path).write_bytes(out)


pck_path, stage = sys.argv[1], sys.argv[2]
version, major, minor, patch, flags, packed = load_pck(pck_path)
added = 0
for folder in ("assets", "themes", "routes", "kits"):
    base = os.path.join(stage, folder)
    if not os.path.isdir(base):
        continue
    for dirpath, dirnames, names in os.walk(base):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "_incoming"]
        for name in names:
            if name.startswith(".") or name.endswith(".import") or name.endswith(".uid"):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, stage).replace(os.sep, "/")
            if rel in packed or f"res://{rel}" in packed:
                continue
            packed[rel] = Path(full).read_bytes()
            added += 1
if added:
    write_pck(pck_path, version, major, minor, patch, flags, packed)
print(f"export: packed {added} raw fallback files into {pck_path}")
PY
}

case "$TARGET" in
    linux)
        if [[ ! -x "$OUT/penguin-pass.x86_64" ]]; then
            chmod +x "$OUT/penguin-pass.x86_64" 2>/dev/null || true
        fi
        [[ -f "$OUT/penguin-pass.x86_64" ]] || {
            echo "export: binary was not written. See $LOG" >&2
            exit 1
        }
        chmod +x "$OUT/penguin-pass.x86_64"
        pck=$(find "$OUT" -maxdepth 1 -name '*.pck' -print -quit)
        [[ -n "$pck" ]] || { echo "export: no pck next to the binary" >&2; exit 1; }
        if [[ ! -f "$OUT/bin/libpp_godot.release.so" && ! -f "$OUT/libpp_godot.release.so" ]]; then
            mkdir -p "$OUT/bin"
            cp -a "$STAGE/bin/libpp_godot.release.so" "$OUT/bin/"
        fi
        if [[ "$HAS_STEAM_LIB" == "1" ]]; then
            if [[ ! -f "$OUT/libsteam_api.so" && ! -f "$OUT/bin/libsteam_api.so" ]]; then
                if [[ -f "$OUT/bin/libpp_godot.release.so" ]]; then
                    cp -a "$STAGE/bin/libsteam_api.so" "$OUT/bin/"
                else
                    cp -a "$STAGE/bin/libsteam_api.so" "$OUT/"
                fi
            fi
        fi
        pack_raw_fallback "$pck"
        python3 "$ROOT/tools/pck_list.py" "$pck" --check "$STAGE"
        ;;
    windows)
        [[ -f "$OUT/penguin-pass.exe" ]] || {
            echo "export: penguin-pass.exe missing. See $LOG" >&2
            exit 1
        }
        [[ -f "$OUT/penguin-pass.pck" ]] || {
            echo "export: penguin-pass.pck missing" >&2
            exit 1
        }
        if [[ ! -f "$OUT/pp_godot.release.dll" && ! -f "$OUT/bin/pp_godot.release.dll" ]]; then
            echo "export: pp_godot.release.dll missing" >&2
            exit 1
        fi
        if [[ "$HAS_STEAM_LIB" == "1" ]]; then
            if [[ ! -f "$OUT/steam_api64.dll" && ! -f "$OUT/bin/steam_api64.dll" ]]; then
                cp -a "$STAGE/bin/steam_api64.dll" "$OUT/"
            fi
        fi
        pack_raw_fallback "$OUT/penguin-pass.pck"
        python3 "$ROOT/tools/pck_list.py" "$OUT/penguin-pass.pck" --check "$STAGE"
        ;;
    macos)
        MACOS_BIN="$OUT/penguin-pass.app/Contents/MacOS/Penguin Pass"
        [[ -x "$MACOS_BIN" ]] || {
            echo "export: $MACOS_BIN missing or not executable" >&2
            exit 1
        }
        [[ -f "$OUT/penguin-pass.app/Contents/Resources/Penguin Pass.pck" ]] || {
            echo "export: Penguin Pass.pck missing in .app bundle" >&2
            exit 1
        }
        [[ -f "$OUT/penguin-pass.app/Contents/Frameworks/libpp_godot.release.dylib" ]] || {
            echo "export: libpp_godot.release.dylib missing in .app bundle" >&2
            exit 1
        }
        [[ -f "$OUT/penguin-pass.app/Contents/_CodeSignature/CodeResources" ]] || {
            echo "export: CodeResources missing (codesign may have failed)" >&2
            exit 1
        }
        if [[ "$HAS_STEAM_LIB" == "1" ]]; then
            [[ -f "$OUT/penguin-pass.app/Contents/Frameworks/libsteam_api.dylib" ]] || {
                echo "export: libsteam_api.dylib missing in .app bundle (must be present before codesign; check staged gdextension [dependencies])" >&2
                exit 1
            }
        fi
        pack_raw_fallback \
            "$OUT/penguin-pass.app/Contents/Resources/Penguin Pass.pck"
        python3 "$ROOT/tools/pck_list.py" \
            "$OUT/penguin-pass.app/Contents/Resources/Penguin Pass.pck" --check "$STAGE"
        ;;
esac

mkdir -p "$OUT/licenses"
cp -a "$ROOT/LICENSE" "$OUT/licenses/LICENSE"
cp -a "$ROOT/docs/assets.md" "$OUT/licenses/assets.md"
cp -a "$ROOT/docs/cast-notices.md" "$OUT/licenses/cast-notices.md"
if [[ -f "$GODOT_DIR/LICENSE.txt" ]]; then
    cp -a "$GODOT_DIR/LICENSE.txt" "$OUT/licenses/GODOT-LICENSE.txt"
fi
if [[ -f "$GODOT_DIR/COPYRIGHT.txt" ]]; then
    cp -a "$GODOT_DIR/COPYRIGHT.txt" "$OUT/licenses/GODOT-COPYRIGHT.txt"
fi
while IFS= read -r -d '' file; do
    rel=${file#"$ROOT/godot/"}
    dest="$OUT/licenses/$rel"
    mkdir -p "$(dirname "$dest")"
    cp -a "$file" "$dest"
done < <(find "$ROOT/godot/assets" -type f \( -name 'LICENSE.txt' -o -name 'SOURCE.md' -o -name 'README.md' \) ! -path '*/_incoming/*' -print0)

echo "export: $OUT"
find "$OUT" -maxdepth 3 -printf '%s %p\n' 2>/dev/null | sort -n || find "$OUT" -maxdepth 3 | head -50
echo "export: directory size $(du -sh "$OUT" | awk '{print $1}')"