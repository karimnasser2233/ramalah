# STATUS — Calls component (5 of 7)

**Date:** 2026-11-26 · **Location:** `~/workspace/zaky/calls/`
**Main path:** Microsoft Phone Link (Karim's own Nothing Phone 1, his Egyptian
number, his minutes) + free VB-Cable for audio routing. **Twilio is fallback
only — never the default.**

## What was built

| File | What it is |
|---|---|
| `phone-link-setup.md` | Step-by-step setup (Arabic + English): Link to Windows on the Nothing Phone 1, pairing Phone Link on Windows 11, enabling Calls, manual test call, troubleshooting table |
| `audio-routing.md` | VB-Cable design + ASCII diagram, exact Windows Sound settings (CABLE Input = default playback, CABLE Output = default recording), 16 kHz mono for Whisper, per-leg verification procedure |
| `call_agent.py` | Call agent: `--live` (audio devices), `--file` (one wav turn), `--simulate` (full fake call, no hardware). faster-whisper STT + Piper TTS via lazy imports shared with the voice component (no second setup), pluggable `respond()` (mock default, `ZAKY_BRAIN_MODULE` hook for Hermes), greeting/message/goodbye scripts AR+EN, text-only logs in `logs/` |
| `call-flow.md` | Inbound + outbound flows, exact greeting wording (AR + EN), may/may-not rules (never promise payments, never share personal data), handoff rule (caller asks for Karim → take a message) |
| `twilio-fallback.md` | Why Twilio is not default: no Egyptian numbers (caller sees a US +1), $0.209/min to EG mobiles, card needed after the $15 trial; minimal plug-in outline for later |
| `requirements.txt` | Shared deps (faster-whisper, piper-tts, sounddevice, numpy); Twilio deliberately NOT installed |
| `tests/` | Synthetic caller wavs (sine tones, clearly labelled — no local TTS exists in this VM), caller scripts AR + EN, generated reply wavs |
| `logs/` | Text-only call transcripts from the test runs |
| `.venv/` | Test venv (420 MB) with faster-whisper 1.2.1 + numpy — kept so `--real-stt` can be re-run without re-downloading; delete freely, `requirements.txt` rebuilds it |

## Tests run in this VM (exact commands + results)

Environment: Linux VM, Python 3.12.3, ffmpeg 8.1.2. **No phone, no Windows,
no Phone Link, no VB-Cable here** — live audio paths could not be tested.

### 1. Test audio generated (synthetic tones, labelled — NOT speech)

```bash
ffmpeg -f lavfi -i "sine=frequency=440:duration=2" -ac 1 -ar 16000 tests/caller_turn1.wav
ffmpeg -f lavfi -i "sine=frequency=660:duration=2" -ac 1 -ar 16000 tests/caller_turn2.wav
ffmpeg -f lavfi -i "sine=frequency=550:duration=2" -ac 1 -ar 16000 tests/caller_turn3.wav
```
Verified with ffprobe: 16 kHz, mono, pcm_s16le. Tones carry no words — the
simulated transcript therefore comes from the caller script, and the log
marks those lines `[simulated]`.

### 2. Full simulated call, Arabic — ✅ PASS (exit 0)

```bash
python3 call_agent.py --simulate \
  --caller-wav tests/caller_turn1.wav --caller-wav tests/caller_turn2.wav \
  --caller-wav tests/caller_turn3.wav --caller-lines tests/caller_script_ar.txt \
  --out-wav tests/replies_sim.wav --caller-name ahmed-test
```
Result: greeting → "أنا أحمد، عايز أكلم كريم" → take-a-message offer →
message intent → goodbye. Log written to
`logs/2026-11-26_141713_ahmed-test.txt`; replies wav `tests/replies_sim.wav`
(4 turns, 5.22 s, verified with ffprobe). State: `{'awaiting_message': True,
'ended': True}`.

### 3. Full simulated call, English — ✅ PASS (exit 0)

```bash
python3 call_agent.py --simulate --caller-lines tests/caller_script_en.txt \
  --lang en --out-wav tests/replies_sim_en.wav --caller-name sara-test
```
Same flow in English, correct greeting/goodbye wording.

### 4. Real STT leg (faster-whisper `tiny`) — ✅ PASS (correct behaviour)

```bash
ZAKY_WHISPER_MODEL=tiny .venv/bin/python call_agent.py \
  --file tests/caller_turn1.wav --real-stt --caller-name stt-test2
```
Result: model loaded from the shared HF cache, transcribed the 440 Hz tone
as `[no speech detected]` — **the correct result for a tone with no speech**,
and the agent handled it gracefully (repeat question → goodbye).
Log: `logs/2026-11-26_141742_stt-test2.txt`.

Note: the first attempt hit a `faster-whisper` ↔ `av` version mismatch
(`metadata_errors` TypeError). Fixed in `transcribe_wav()` by decoding with
ffmpeg to PCM and passing a numpy array to Whisper, bypassing PyAV entirely.

### 5. Simulate + real STT combined — ✅ PASS

```bash
ZAKY_WHISPER_MODEL=tiny .venv/bin/python call_agent.py --simulate \
  --caller-wav tests/caller_turn1.wav --caller-lines tests/caller_script_ar.txt \
  --real-stt --out-wav tests/replies_sim_rstt.wav --caller-name sim-rstt
```
Real STT correctly overrode the scripted line for the tone turn
(`[no speech detected]`), remaining turns used the script. Log:
`logs/2026-11-26_141752_sim-rstt.txt`.

### 6. Live mode without hardware — ✅ PASS (clean failure, exit 2)

```bash
python3 call_agent.py --live
```
Result: `ERROR: sounddevice / PortAudio is not available here. On Karim's
Windows 11 laptop install it with: pip install sounddevice ...` — no
traceback, exit code 2. (PortAudio library is absent on this Linux VM;
`sounddevice` itself installed in `.venv` but cannot load without it.)

### 7. Syntax + audio checks

- `python3 -m py_compile call_agent.py` → OK.
- `ffprobe` on `tests/replies_sim.wav` → 16 kHz mono wav, 5.22 s duration.

## What was NOT tested (honest list)

- **No real Phone Link pairing** — needs Karim's laptop + Nothing Phone 1.
- **No VB-Cable** — Windows-only; cannot install on Linux. The routing
  design (device names, defaults, 16 kHz) is documented from the official
  VB-Audio spec, not from a live install.
- **No real Piper TTS** — no Piper voice is installed; replies in tests are
  clearly-labelled placeholder tone wavs (`[tts] no Piper voice configured`
  warnings in the output). Real voice needs `ZAKY_PIPER_VOICE` set to a
  `.onnx` voice file (shared with the voice component).
- **No real speech transcription** — test audio is sine tones; Whisper was
  proven to run and to correctly report "no speech", but word accuracy on
  real Arabic caller speech is untested until a real call.
- **No live device I/O** — `record_turn()` / `play_wav_to_device()` code
  paths are written but never executed (no audio devices in the VM).
- **No Twilio** — deliberately not implemented; fallback doc only.
- The voice component (`~/workspace/zaky/voice/`) does not exist yet, so
  the "shared" Whisper/Piper dependency is by convention (same package,
  same model name, same HF cache) rather than a shared import — the code
  documents this and works standalone.

## What still needs Karim's laptop + phone

1. **Phone Link pairing** — follow `phone-link-setup.md` steps 1–3
   (Link to Windows, same Microsoft account, Bluetooth, Calls permission).
2. **Manual test call from the PC** — step 4 of `phone-link-setup.md`
   (caller heard on laptop speakers, caller hears laptop mic). Do not
   proceed until this passes.
3. **VB-Cable install** — https://vb-audio.com/Cable/ → run setup as
   administrator → reboot → set CABLE Input / CABLE Output as defaults
   per `audio-routing.md`, then run the per-leg verification (Sound level
   meter moves with caller speech).
4. **Python deps on the laptop** — `pip install faster-whisper piper-tts
   sounddevice numpy` + a Piper Arabic voice file, `RAMALAH_PIPER_VOICE`
   pointing at it.
5. **First live Ramalah call** — `python call_agent.py --live` during a real
   incoming call; check `logs/` afterwards for a correct transcript.
6. **Hermes brain hookup** (later, when the brain component lands) —
   set `ZAKY_BRAIN_MODULE` to the brain module with `respond(text, state)`.

## No-payments / no-secrets check

- No payments made, no accounts created, no cards involved.
- No passwords or API keys in any file in this component (verified: only
  device names, model names and file paths in config).
- VB-Cable is free donationware; Phone Link is preinstalled on Windows 11.
