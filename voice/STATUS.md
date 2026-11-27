# STATUS — Voice Loop (component 3 of 7)

Built 26 Nov 2026 in `~/workspace/zaky/voice/`. Free + local only:
faster-whisper STT + Piper TTS. No API keys, no payments, no cloud calls.

## What was built

- `voice_loop.py` — mic → STT → `respond()` → TTS → speaker. Modes:
  `--test` (no mic), `--file <wav>`, `--loop` (live mic), `--no-tts`,
  `--lang ar|en` (default auto-detect), `--model tiny|base|small|medium|path`.
  Brain hook: `respond(text, lang)` — mock echo by default; plug the Hermes
  brain via env `ZAKY_BRAIN_MODULE` or by editing `respond()`.
  TTS voice follows the reply language automatically (Arabic script → Arabic voice).
- `requirements.txt` — faster-whisper, piper-tts, sounddevice, numpy.
- `README.md` — Windows 11 install steps (venv, ffmpeg, PATH), voice/model
  download commands, usage, brain wiring, known quirks.
- `voices/` — **downloaded, verified working**: Arabic Kareem medium
  (`ar_JO-kareem-medium.onnx`, 61 MB) + English Lessac medium
  (`en_US-lessac-medium.onnx`, 61 MB), each with its `.onnx.json`.
- `samples/` — `en_hello_karim.wav` (3.5 s, 151 KB) + `ar_hello_karim.wav`
  (5.5 s, 237 KB), generated with Piper; `samples/README.md` notes source + method.
- `elevenlabs-upgrade.md` — OPTIONAL/PAID swap guide (key in `.env` only,
  Turbo ~$0.04/1k chars, Starter $5/mo). Not required; Piper stays the fallback.
- `reply_*.wav` — outputs of the `--test` run below (kept as proof).

Total folder size: ~122 MB (voices dominate; samples + code < 2 MB).

## Smoke tests — all run in this VM, 26 Nov 2026

Environment: Linux VM, Python 3.12.3, venv `~/workspace/.venv-stt`
(faster-whisper 1.2.1), ffmpeg 8.1.2, RAM tight (~400–500 MB free at the time).

### 1. Piper synthesis (both voices)

```
PiperVoice.load + synthesize, via piper-tts
  ar "أهلاً كريم، أنا ذكي. جاهز أساعدك النهاردة." -> ar_hello_karim.wav
     2.7 s synth, 5.5 s audio, 237 KB, 22050 Hz mono
  en "Hello Karim, this is Zaky. I am ready to help you today." -> en_hello_karim.wav
     1.4 s synth, 3.5 s audio, 151 KB, 22050 Hz mono
```
PASS.

### 2. Whisper transcription (auto language detect, int8 CPU)

| Model | Load | EN clip (3.5 s) | AR clip (5.5 s) |
|---|---|---|---|
| tiny (75 MB) | 2.1 s | 3.2 s, en 0.97, perfect | 1.7 s, ar 0.95, **garbled** ("أحلك ريم… أسائد كان هاردتا") |
| **base (142 MB)** | 2.2 s | 3.6 s, en 0.98, perfect | 3.5 s, ar 1.00, nearly perfect ("أهلا كريم أنا جارفس جاهز أساعدكاً نهاردة") |
| medium (1.5 GB, reused — NOT re-downloaded) | 23.5 s | 31.3 s, en 0.99, perfect | 30.0 s, ar 0.99, **word-perfect** ("أهلا كريم أنا ذكي جاهز أساعدك النهاردة") |

tiny/base were downloaded fresh (75 MB + 142 MB, small); medium reused from
`~/workspace/models/whisper-medium`. **Default model is `base`** — best
size/quality trade-off; `tiny` is English-only in practice; `medium` is
accurate but ~30 s/clip on weak CPUs.

### 3. Full loop — `python voice_loop.py --test --no-play` (base model)

```
[stt] model 'base' loaded in 1.1s
[stt] (3.3s) lang=en prob=0.98: 'Hello Karim, this is Zaky, I am ready to help you today.'
[brain] reply (en): 'I heard you say: Hello Karim, this is Zaky, I am ready to help you today.'
[tts] (1.6s) en -> reply_en_hello_karim.wav (5.3 s, 228 KB)
[stt] (3.6s) lang=ar prob=1.00: 'أهلا كريم أنا جارفس جاهز أساعدكاً نهاردة'
[brain] reply (ar): 'سمعتك، قلت: أهلا كريم أنا جارفس جاهز أساعدكاً نهاردة'
[tts] (2.0s) ar -> reply_ar_hello_karim.wav (6.6 s, 283 KB)
Total wall time: ~16 s for both turns. PASS.
```

### 4. `--file` + `--no-tts` mode — PASS (transcribed EN sample in 2.2 s, mock reply printed, no TTS).

## Failures / quirks found (all worked around or documented)

1. **faster-whisper 1.2.1 + av 19 incompatible**: built-in file decode crashes
   (`TypeError: metadata_errors`). Workaround in `voice_loop.py`: decode with
   ffmpeg to 16 kHz mono float32 numpy and pass the array to `transcribe()`.
   ffmpeg is therefore a hard requirement — documented in README.
2. **sounddevice has no PortAudio in this VM** (`OSError: PortAudio library
   not found`; no `libportaudio2` installed). Mic capture and playback could
   NOT be tested here. The script degrades gracefully: `--test`/`--file`
   work, reply wavs are written, playback prints a clear message instead of
   crashing. On Windows the sounddevice wheel bundles PortAudio, so this
   should not affect Karim's laptop — but it is **untested on Windows**.
3. Arabic Piper voice is Kareem (Jordanian MSA) — Piper ships no Egyptian
   dialect voice. STT understands Egyptian dialect; TTS speaks it with an
   MSA accent. Noted in README + samples README.

## Still needs Karim's laptop

- [ ] `pip install -r requirements.txt` in a venv + ffmpeg on PATH (README has exact steps).
- [ ] `python voice_loop.py --test` — should pass as in this VM.
- [ ] `python voice_loop.py --loop` — **first real mic test** (speak Arabic, then English; check transcription + reply voice + speaker playback).
- [ ] If mic/PortAudio misbehaves on Windows, check the mic is the default input device (`--list-devices`).
- [ ] Wire the Hermes brain: set `ZAKY_BRAIN_MODULE` or edit `respond()`.
- [ ] Nothing to download: both Piper voices + base/tiny/medium Whisper models
  are already in this workspace; on the laptop the first `--model base` run
  downloads base (142 MB) once from Hugging Face, or copy
  `~/workspace/models/whisper-base` over.

## Hard-constraint check

- No payments: nothing bought, subscribed or card-linked. ElevenLabs is documented only, marked OPTIONAL/PAID.
- No secrets in any file: scanned — only env-var *names* (`ELEVENLABS_API_KEY`) appear in docs; no key/password values anywhere.
- Work confined to `~/workspace/zaky/voice/` (+ reused shared venv/models, no new large downloads beyond tiny/base 217 MB total).
