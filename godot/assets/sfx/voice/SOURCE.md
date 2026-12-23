# Coach voice source

Baked on 2026-12-23 with `tools/tts_gemini.py` / the Gemini TTS
`generateContent` API.

| Field | Value |
| --- | --- |
| Model | `gemini-3.8-flash-lite-tts` |
| Male voice | Puck, files under `puck/` |
| Female voice | Zephyr, files under `zephyr/` |
| Prompt catalog | `godot/assets/sfx/voice/voice-cues.json` |
| API | `https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash-lite-tts:generateContent` |
| Terms | https://ai.google.dev/gemini-api/terms and https://developers.google.com/terms |

Gemini returned 24 kHz mono WAV. The shipped files are Ogg Vorbis, quality 3,
peak-normalised to about 0.4, with short end fades, matching the other ride
sfx. WAV masters stay in `target/tts-audition/` and are not committed.
Emphasis is CAPS on one punch word in `voice-cues.json`. Style metadata
is not sent on this bake path.

The running game plays these files. It does not call Gemini.
