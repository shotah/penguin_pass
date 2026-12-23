#!/usr/bin/env python3
"""Local Gemini TTS audition clips. Not used by the game."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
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

    args = parser.parse_args()

    if args.command == "voices":
        cmd_voices()
    elif args.command == "say":
        cmd_say(args.text, args.voice, args.play, require_api_key())
    elif args.command == "pack":
        cmd_pack(args.voice, args.play, require_api_key())
    else:
        parser.error(f"unknown command {args.command!r}")


if __name__ == "__main__":
    main()