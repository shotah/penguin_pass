#!/usr/bin/env python3
"""Local Gemini TTS audition clips. Not used by the game."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_MODEL = "gemini-3.8-flash-lite-tts"
DEFAULT_VOICE = "Kore"

PREBUILT_VOICES: tuple[str, ...] = (
    "Kore",
    "Puck",
    "Charon",
    "Aoede",
    "Fenrir",
    "Leda",
    "Orus",
    "Zephyr",
)

PACK_LINES: list[tuple[str, str]] = [
    ("way-to-go", "Way to go."),
    ("you-got-this", "You got this."),
    ("almost-there", "Almost there."),
    ("nice-work", "Nice work."),
    ("keep-going", "Keep going."),
]

GENERATE_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{DEFAULT_MODEL}:generateContent"
)


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if not key or key in os.environ:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ[key] = value


def require_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise SystemExit(
            "GEMINI_API_KEY is not set. Copy .env.example to .env and add your key "
            "(https://aistudio.google.com/apikey). Do not commit .env."
        )
    return key


def canonical_voice(name: str) -> str:
    needle = name.strip().lower()
    for voice in PREBUILT_VOICES:
        if voice.lower() == needle:
            return voice
    raise SystemExit(
        f"Unknown voice {name!r}. Choose one of: {', '.join(PREBUILT_VOICES)}."
    )


def _google_error_body(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read().decode("utf-8")
        data = json.loads(raw)
        err = data.get("error", {})
        message = err.get("message") or raw
        return str(message)
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        return exc.reason or "HTTP error"


def synthesize(text: str, voice: str, api_key: str) -> bytes:
    voice = canonical_voice(voice)
    body = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice},
                },
            },
        },
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        GENERATE_URL,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        msg = _google_error_body(exc)
        raise SystemExit(f"Gemini TTS API error ({exc.code}): {msg}") from exc

    candidates = payload.get("candidates") or []
    if not candidates:
        raise SystemExit("Generate response did not include candidates.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    if not parts:
        raise SystemExit("Generate response did not include content parts.")
    inline = parts[0].get("inlineData") or {}
    audio_b64 = inline.get("data")
    if not audio_b64:
        raise SystemExit("Generate response did not include inline audio data.")
    return base64.b64decode(audio_b64)


def output_dir(voice: str) -> Path:
    out = repo_root() / "target" / "tts-audition" / voice
    out.mkdir(parents=True, exist_ok=True)
    return out


PACK_PLAY_GAP_S = 0.4


def _run_player(argv: list[str]) -> bool:
    try:
        proc = subprocess.run(argv, check=False, capture_output=True)
    except FileNotFoundError:
        return False
    return proc.returncode == 0


def play_file(path: Path) -> None:
    if _run_player(["ffplay", "-nodisp", "-autoexit", str(path)]):
        return
    if _run_player(["paplay", str(path)]):
        return
    raise SystemExit(
        f"Could not play {path} (tried ffplay and paplay)."
    )


def play_files(paths: list[Path]) -> None:
    for index, path in enumerate(paths):
        play_file(path)
        if index + 1 < len(paths):
            time.sleep(PACK_PLAY_GAP_S)


def cmd_voices() -> None:
    for name in PREBUILT_VOICES:
        print(name)


def cmd_say(text: str, voice: str, play: bool, api_key: str) -> None:
    audio = synthesize(text, voice, api_key)
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "clip"
    path = output_dir(voice) / f"{slug}.wav"
    path.write_bytes(audio)
    print(path)
    if play:
        play_file(path)


def cmd_pack(voice: str, play: bool, api_key: str) -> None:
    paths: list[Path] = []
    for stem, line in PACK_LINES:
        audio = synthesize(line, voice, api_key)
        path = output_dir(voice) / f"{stem}.wav"
        path.write_bytes(audio)
        print(path)
        paths.append(path)
    if play and paths:
        play_files(paths)


def _probe_duration(path: Path) -> float:
    proc = subprocess.run(
        [
            "ffprobe",
            "-hide_banner",
            "-loglevel",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(proc.stdout.strip())


def _polish_vo_wav(raw_path: Path, out_path: Path) -> None:
    """Trim silence, roll off rumble, and loudness-normalize for trailer VO."""
    af = (
        "highpass=f=80,"
        "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-42dB,"
        "areverse,"
        "silenceremove=start_periods=1:start_duration=0.04:start_threshold=-42dB,"
        "areverse,"
        "loudnorm=I=-15:TP=-1.5:LRA=9,"
        "apad=pad_dur=0.08"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(raw_path),
            "-af",
            af,
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_path),
        ],
        check=True,
    )


def _vo_digest(voice: str, text: str) -> str:
    payload = f"{DEFAULT_MODEL}\0{voice}\0{text}\0polish-v1".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def cmd_trailer(
    script_path: Path,
    voice_override: str | None,
    out_root: Path,
    scene_filter: set[str] | None,
    force: bool,
    play: bool,
) -> None:
    spec = json.loads(script_path.read_text(encoding="utf-8"))
    voice = canonical_voice(voice_override or spec.get("voice") or DEFAULT_VOICE)
    vo_dir = out_root / voice
    vo_dir.mkdir(parents=True, exist_ok=True)

    entries: list[tuple[str, str]] = []
    for scene in spec.get("scenes", []):
        sid = str(scene["id"])
        if scene_filter and sid not in scene_filter:
            continue
        text = str(scene.get("vo") or "").strip()
        if text:
            entries.append((sid, text))
    endcard = spec.get("endcard") or {}
    endcard_vo = str(endcard.get("vo") or "").strip()
    if endcard_vo and (not scene_filter or "endcard" in scene_filter):
        entries.append(("endcard", endcard_vo))

    api_key: str | None = None
    manifest: dict[str, dict[str, object]] = {}
    paths: list[Path] = []
    have_ffmpeg = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None

    for stem, line in entries:
        wav_path = vo_dir / f"{stem}.wav"
        raw_path = vo_dir / f"{stem}.raw.wav"
        hash_path = vo_dir / f"{stem}.sha256"
        digest = _vo_digest(voice, line)
        cached = (
            not force
            and wav_path.is_file()
            and hash_path.is_file()
            and hash_path.read_text(encoding="utf-8").strip() == digest
        )
        if not cached:
            if api_key is None:
                api_key = require_api_key()
            audio = synthesize(line, voice, api_key)
            raw_path.write_bytes(audio)
            if have_ffmpeg:
                _polish_vo_wav(raw_path, wav_path)
            else:
                wav_path.write_bytes(audio)
            hash_path.write_text(digest + "\n", encoding="utf-8")
            status = "synthesized"
        else:
            status = "cached"
        dur = _probe_duration(wav_path) if have_ffmpeg else 0.0
        manifest[stem] = {
            "path": str(wav_path),
            "duration_s": round(dur, 3),
            "text": line,
        }
        print(f"vo {stem}: {status} ({dur:.2f}s) -> {wav_path}")
        paths.append(wav_path)

    manifest_path = vo_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps({"voice": voice, "model": DEFAULT_MODEL, "clips": manifest}, indent=2)
        + "\n",
        encoding="utf-8",
    )
    if play and paths:
        play_files(paths)


def main() -> None:
    load_dotenv(repo_root() / ".env")
    parser = argparse.ArgumentParser(
        description="Audition Gemini TTS clips (local tool only)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("voices", help="List prebuilt voice names")

    p_say = sub.add_parser("say", help="Synthesize one phrase")
    p_say.add_argument("text", help="Text to speak")
    p_say.add_argument("--voice", default=DEFAULT_VOICE, help="Prebuilt voice name")
    p_say.add_argument("--play", action="store_true", help="Play after writing WAV")

    p_pack = sub.add_parser("pack", help="Synthesize the encouragement pack")
    p_pack.add_argument("--voice", default=DEFAULT_VOICE, help="Prebuilt voice name")
    p_pack.add_argument(
        "--play",
        action="store_true",
        help="Play each written clip in order (short pause between)",
    )

    p_trailer = sub.add_parser(
        "trailer",
        help="Synthesize and cache voiceover clips from a trailer script JSON",
    )
    p_trailer.add_argument(
        "--script",
        type=Path,
        default=repo_root() / "tools" / "steam" / "trailer-script.json",
        help="Path to trailer-script.json",
    )
    p_trailer.add_argument("--voice", default=None, help="Override script voice name")
    p_trailer.add_argument(
        "--out",
        type=Path,
        default=repo_root() / "target" / "trailer" / "vo",
        help="Output directory for cached voiceover WAVs",
    )
    p_trailer.add_argument(
        "--scenes",
        nargs="*",
        default=None,
        help="Optional subset of scene ids (plus 'endcard') to synthesize",
    )
    p_trailer.add_argument(
        "--force",
        action="store_true",
        help="Re-synthesize even when cached hash matches",
    )
    p_trailer.add_argument(
        "--play",
        action="store_true",
        help="Play all voiceover clips in order",
    )

    args = parser.parse_args()

    if args.command == "voices":
        cmd_voices()
    elif args.command == "say":
        cmd_say(args.text, args.voice, args.play, require_api_key())
    elif args.command == "pack":
        cmd_pack(args.voice, args.play, require_api_key())
    elif args.command == "trailer":
        scene_filter = set(args.scenes) if args.scenes else None
        cmd_trailer(
            args.script,
            args.voice,
            args.out,
            scene_filter,
            args.force,
            args.play,
        )
    else:
        parser.error(f"unknown command {args.command!r}")


if __name__ == "__main__":
    main()