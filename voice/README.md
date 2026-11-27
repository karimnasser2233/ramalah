# Ramalah — Voice Loop (component 3 of 7)

Free, local, offline voice: **microphone → faster-whisper (STT) → brain →
Piper (TTS) → speaker**. Arabic (Egyptian dialect) + English, auto-detected
per utterance. No cloud, no API keys, no payments.

## Files

| File | What it is |
|---|---|
| `voice_loop.py` | The loop. `--test` / `--file` / `--loop` modes, `--no-tts` flag |
| `requirements.txt` | `faster-whisper`, `piper-tts`, `sounddevice`, `numpy` |
| `voices/` | Piper voices (downloaded 26 Nov 2026, see below) |
| `samples/` | Test wavs generated with Piper (see `samples/README.md`) |
| `elevenlabs-upgrade.md` | OPTIONAL paid upgrade path — not required |
| `STATUS.md` | What was built + measured smoke-test results |

## Install — Windows 11 (Karim's laptop)

```powershell
# 1. Python 3.11 or 3.12 from python.org (tick "Add python to PATH")
# 2. ffmpeg:  https://www.gyan.dev/ffmpeg/builds/  -> ffmpeg-release-essentials.zip
#    unzip, add its bin\ folder to PATH, then check:  ffmpeg -version
#    (ffmpeg is needed to decode audio files; mic recording does not need it)
# 3. In a terminal inside this folder:
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

`sounddevice` on Windows bundles PortAudio in its wheel — no extra install.
On Linux, `sudo apt install libportaudio2 ffmpeg` is needed instead.

## Piper voices

Already in `voices/` (downloaded, no action needed):

| Voice | File | Size | Language |
|---|---|---|---|
| Arabic — Kareem (medium) | `ar_JO-kareem-medium.onnx` (+`.json`) | 61 MB | ar (Jordanian MSA — the only Arabic voice Piper ships; closest free Arabic voice available; Egyptian dialect is understood by STT, the TTS accent is MSA) |
| English — Lessac (medium) | `en_US-lessac-medium.onnx` (+`.json`) | 61 MB | en-US, female |

If a voice is ever missing, re-download it (free, Hugging Face):

```powershell
# Arabic (Kareem, medium)
curl.exe -L -o voices\ar_JO-kareem-medium.onnx https://huggingface.co/rhasspy/piper-voices/resolve/main/ar/ar_JO/kareem/medium/ar_JO-kareem-medium.onnx
curl.exe -L -o voices\ar_JO-kareem-medium.onnx.json https://huggingface.co/rhasspy/piper-voices/resolve/main/ar/ar_JO/kareem/medium/ar_JO-kareem-medium.onnx.json
# English (Lessac, medium)
curl.exe -L -o voices\en_US-lessac-medium.onnx https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx
curl.exe -L -o voices\en_US-lessac-medium.onnx.json https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json
```

Smaller `low` quality variants exist at the same paths with `/low/` instead of
`/medium/` (~15 MB each) if disk/RAM is tight; quality drops noticeably.

## Whisper models

Default is **base** (142 MB) — best size/quality trade-off; Arabic nearly
perfect, English perfect in our tests. `tiny` (75 MB) is fast but garbles
Egyptian Arabic; `medium` (1.5 GB) is word-perfect but slow on CPU.

First run with a bare name downloads from Hugging Face
(`Systran/faster-whisper-<size>`) into the HF cache — free, one-time.
A local path also works: `--model C:\path\to\whisper-base`.
The script also reuses `~/workspace/models/whisper-<size>` when present.

## Usage

```powershell
# Smoke test, no mic needed (transcribes both samples + synthesises replies)
python voice_loop.py --test

# Transcribe one file, speak the reply (writes reply.wav)
python voice_loop.py --file samples\ar_hello_karim.wav

# Transcribe only, no TTS
python voice_loop.py --file samples\en_hello_karim.wav --no-tts

# Live mic loop (Ctrl+C to stop)
python voice_loop.py --loop

# Different model / forced language
python voice_loop.py --test --model tiny
python voice_loop.py --file in.wav --lang ar
```

## Wiring in the Hermes brain (component 2)

`voice_loop.py` → `respond(text, lang)`. Default is a mock echo so the loop
is testable standalone. To plug the real brain in, either:

1. Set `ZAKY_BRAIN_MODULE` to a module exposing `respond(text, lang)`:
   ```powershell
   $env:ZAKY_BRAIN_MODULE = "zaky.brain.respond"
   python voice_loop.py --loop
   ```
2. Or edit `respond()` in `voice_loop.py` to call the brain directly.

The reply language picks the TTS voice automatically (Arabic script → the
Arabic voice, otherwise the STT language's voice).

## Known quirks (found during testing, 26 Nov 2026)

- **faster-whisper 1.2.1 + av 19 are incompatible** (built-in file decode
  crashes: `TypeError: metadata_errors`). The script works around it by
  decoding audio with ffmpeg to 16 kHz mono float32 and passing a numpy
  array to `transcribe()`. Keep ffmpeg installed.
- **sounddevice on Linux needs system PortAudio** (`libportaudio2`); this VM
  lacks it, so mic capture/playback could not be tested here — `--file`
  and `--test` modes work without it. On Windows the pip wheel bundles
  PortAudio, so no extra step is needed on Karim's laptop.
- Whisper `medium` on CPU is slow (~30 s per short clip on this throttled VM);
  `base` is ~3.5 s. Use `base` on the laptop.
