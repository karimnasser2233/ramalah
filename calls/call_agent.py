#!/usr/bin/env python3
"""
call_agent.py — Ramalah call agent (component 5 of 7).

MAIN PATH (Karim's model): the call itself goes through Karim's own phone
(Nothing Phone 1, his Egyptian number, his mobile minutes) via Microsoft
Phone Link on his Windows 11 laptop. Only STT / LLM / TTS run on the PC.
Audio reaches this script through a FREE virtual audio cable (VB-Cable):
  * caller voice:  Phone Link -> "CABLE Output" (recording device) -> this script
  * Ramalah voice:  this script -> "CABLE Input" (playback device) -> Phone Link

This script NEVER dials anything itself and NEVER uses Twilio by default.
Twilio is a fallback only — see twilio-fallback.md.

Modes
-----
1. Live mode (needs Karim's laptop + phone + VB-Cable):
       python call_agent.py --live
       python call_agent.py --live --input-device "CABLE Output" --output-device "CABLE Input"
   Records the caller from the input device, transcribes, replies, speaks
   the reply to the output device. Requires `sounddevice` (Windows: ships
   with PortAudio in the wheel; Linux VM: NOT testable — no PortAudio here).

2. File mode (single caller turn, no hardware):
       python call_agent.py --file caller.wav --out-wav reply.wav [--real-stt]

3. Simulate mode (full fake call, no hardware — the testable path):
       python call_agent.py --simulate --caller-lines caller_script.txt --out-wav replies.wav
       python call_agent.py --simulate --caller-wav turn1.wav --caller-wav turn2.wav \
           --caller-lines caller_script.txt --out-wav replies.wav [--real-stt]

4. Receptionist mode (like --live, but the watcher drives it):
       python call_agent.py --receptionist --caller +201111111111
   Greeting comes from calls/receptionist.json, the brain runs with
   persona="receptionist", the call is capped at 5 minutes, and the
   watcher passes is_call_active so a hangup ends the loop. Standalone
   (no watcher) it behaves like --live with the receptionist greeting.

   In --simulate, the conversation logic (greeting -> identify caller ->
   take message / answer -> goodbye) runs end-to-end. The "caller speech"
   is the text in --caller-lines (one line per caller turn); the wav files
   are the audio stand-ins for those turns (they are also passed through
   Whisper when --real-stt is given, to prove the STT leg works).

Shared dependencies — DO NOT duplicate a second Whisper/Piper setup
----------------------------------------------------------------------
* STT: faster-whisper, model name from ZAKY_WHISPER_MODEL (default
  "base"), same Hugging Face cache as the voice component, so the model
  is downloaded once and shared. Imported lazily; if it is missing the
  script falls back to the mock transcriber and says so in the log.
* TTS: Piper (piper-tts), voice file from ZAKY_PIPER_VOICE. Imported
  lazily; if it is missing, TTS falls back to a clearly-labelled
  placeholder tone wav (NOT real speech) so the audio-routing logic can
  still be tested end-to-end.
* Brain: reply generation is the pluggable `respond(text, state)` function.
  Default is a built-in mock (rule-based, Arabic + English). To plug in
  the Hermes brain, set RAMALAH_BRAIN_MODULE to a module with a
  `respond(text, state) -> str` function, e.g.
  `RAMALAH_BRAIN_MODULE=zaky_brain python call_agent.py --live`
  The brain module is imported lazily and any failure falls back to mock
  with a warning — the call never crashes because the brain is missing.

Audio format: 16 kHz mono 16-bit PCM everywhere (Whisper's native rate).
Transcript logs: text only, written to calls/logs/.

No payments, no credentials, no API keys anywhere in this file.
"""

from __future__ import annotations

import argparse
import datetime
import importlib
import io
import json
import os
import sys
import wave
from pathlib import Path

# ---------------------------------------------------------------------------
# Config (overridable by CLI flags / env vars — no secrets here)
# ---------------------------------------------------------------------------
DEFAULT_INPUT_DEVICE = os.environ.get(
    "ZAKY_CALL_INPUT_DEVICE", "CABLE Output (VB-Audio Virtual Cable)")
DEFAULT_OUTPUT_DEVICE = os.environ.get(
    "ZAKY_CALL_OUTPUT_DEVICE", "CABLE Input (VB-Audio Virtual Cable)")
SAMPLE_RATE = 16000          # Whisper native rate; VB-Cable set to 16 kHz
CHANNELS = 1
LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
WHISPER_MODEL = os.environ.get("ZAKY_WHISPER_MODEL", "base")
PIPER_VOICE = os.environ.get("ZAKY_PIPER_VOICE", "")  # path to .onnx voice
if not PIPER_VOICE:
    # Dashboard voice choice (voice/voice.json) — Arabic voice.
    # The .bat sets ZAKY_PIPER_VOICE; this is the fallback when it doesn't.
    try:
        _vcfg = json.loads(
            (Path(__file__).resolve().parent.parent / "voice" / "voice.json")
            .read_text(encoding="utf-8"))
        _vname = str(_vcfg.get("ar") or "").strip()
        if _vname:
            _vpath = (Path(__file__).resolve().parent.parent / "voice" / "voices"
                      / (_vname if _vname.endswith(".onnx") else _vname + ".onnx"))
            if _vpath.exists():
                PIPER_VOICE = str(_vpath)
    except Exception:
        pass
BRAIN_MODULE = (os.environ.get("RAMALAH_BRAIN_MODULE")
              or os.environ.get("ZAKY_BRAIN_MODULE")  # legacy name kept as fallback
              or os.environ.get("JARVIS_BRAIN_MODULE", ""))

GREETING_AR = "أهلاً، ده رمالة، مساعد كريم الشخصي. مين معايا؟"
GREETING_EN = "Hello, this is Ramalah, Karim's personal assistant. Who am I speaking with?"
GOODBYE_AR = "شكراً لاتصالك، هبلّغ كريم رسالتك. مع السلامة."
GOODBYE_EN = "Thank you for calling, I'll pass your message to Karim. Goodbye."


# ---------------------------------------------------------------------------
# Transcript logging (text only)
# ---------------------------------------------------------------------------
def new_log(caller: str = "unknown") -> tuple[str, io.TextIOWrapper]:
    os.makedirs(LOG_DIR, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in caller)[:30]
    path = os.path.join(LOG_DIR, f"{stamp}_{safe}.txt")
    fh = open(path, "w", encoding="utf-8")
    fh.write(f"RAMALAH call log — {stamp}\nCaller: {caller}\n")
    fh.write("Mode: Phone Link (Karim's own phone/minutes). No Twilio.\n")
    fh.write("=" * 60 + "\n")
    fh.flush()
    return path, fh


def log_line(fh: io.TextIOWrapper, speaker: str, text: str) -> None:
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    fh.write(f"[{ts}] {speaker}: {text}\n")
    fh.flush()
    print(f"[{ts}] {speaker}: {text}")


# ---------------------------------------------------------------------------
# STT — faster-whisper, shared with the voice component (lazy import)
# ---------------------------------------------------------------------------
_whisper_model = None


def transcribe_wav(path: str, language: str | None = None) -> str:
    """Transcribe a 16 kHz mono wav with faster-whisper. Raises if missing."""
    global _whisper_model
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper is not installed. Install the shared voice "
            "dependency (pip install faster-whisper) or run without "
            "--real-stt to use the mock transcriber.") from exc
    if _whisper_model is None:
        print(f"[stt] loading faster-whisper model '{WHISPER_MODEL}' "
              f"(shared cache with voice component)...", file=sys.stderr)
        _whisper_model = WhisperModel(WHISPER_MODEL, device="cpu",
                                      compute_type="int8")
    # Decode with ffmpeg to raw PCM first, then pass a numpy array: this
    # avoids faster-whisper's PyAV decoder path (its `av` version can
    # mismatch, e.g. "metadata_errors" TypeError seen with av>=15).
    import numpy as np
    pcm, _rate = read_wav_mono16(path)
    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    segments, _info = _whisper_model.transcribe(
        audio, language=language, beam_size=5)
    return " ".join(s.text for s in segments).strip()


def mock_transcribe(scripted_line: str) -> str:
    """Simulate-mode stand-in: the caller's scripted line IS the transcript.

    Used when there is no real speech audio (synthetic test tones carry no
    words). The log marks these lines as [simulated] so nobody mistakes
    them for a real transcription.
    """
    return scripted_line


# ---------------------------------------------------------------------------
# Brain — pluggable respond(text, state) -> str. Default: mock.
# ---------------------------------------------------------------------------
def mock_respond(text: str, state: dict) -> str:
    """Rule-based stand-in for the Hermes brain. Arabic + English.

    Behaviour (see call-flow.md for the full rules):
    * first turn -> greeting already spoken; ask who is calling
    * caller gives a name -> confirm, ask what they need
    * caller asks for Karim -> take a message, do NOT promise a time
    * caller says goodbye / thanks -> goodbye script
    * never promises payments, never shares personal data
    """
    low = text.strip().lower()
    arabic = any("\u0600" <= ch <= "\u06ff" for ch in text)

    def reply(ar: str, en: str) -> str:
        return ar if arabic else en

    if any(w in low for w in ("مع السلامة", "سلام", "bye", "goodbye", "شكرا", "شكراً")):
        state["ended"] = True
        return reply(GOODBYE_AR, GOODBYE_EN)
    if any(w in low for w in ("كريم", "karim")) and not state.get("name"):
        return reply(
            "حاضر، كريم مش متاح دلوقتي. تحب أسيب له رسالة؟ قولي اسمك ورسالتك.",
            "Of course — Karim isn't available right now. Would you like me "
            "to take a message? Please tell me your name and your message.")
    if state.get("awaiting_message"):
        state["message"] = text
        state["ended"] = True
        return reply(
            "تمام، سجّلت رسالتك وهبلّغها لكريم. في حاجة تانية؟",
            "Got it, I've saved your message and will pass it to Karim. "
            "Anything else?")
    if any(w in low for w in ("رسالة", "message", "سيب", "leave")):
        state["awaiting_message"] = True
        return reply("تمام، قولي رسالتك.",
                     "Sure, please go ahead with your message.")
    if not state.get("name"):
        state["name"] = text.strip()
        return reply(
            f"أهلاً {text.strip()}، أقدر أساعدك إزاي؟",
            f"Hello {text.strip()}, how can I help you?")
    return reply(
        "تمام، فهمت. هبلّغ كريم بالتفاصيل دي. تحب أسيب له رسالة؟",
        "Understood. I'll pass these details to Karim. "
        "Would you like me to leave him a message?")


def load_brain():
    """Return a respond(text, state) callable: Hermes brain if configured,
    otherwise the mock. Never raises — falls back to mock with a warning."""
    if BRAIN_MODULE:
        try:
            mod = importlib.import_module(BRAIN_MODULE)
            fn = getattr(mod, "respond")
            print(f"[brain] using plugged-in brain: {BRAIN_MODULE}",
                  file=sys.stderr)
            return fn
        except Exception as exc:  # noqa: BLE001 — fall back, never crash a call
            print(f"[brain] WARNING: could not load {BRAIN_MODULE} ({exc}); "
                  f"falling back to mock respond().", file=sys.stderr)
    return mock_respond


# ---------------------------------------------------------------------------
# TTS — Piper, shared approach with the voice component (lazy import)
# ---------------------------------------------------------------------------
_piper_voice = None


def _mock_tts_wav(text: str, out_path: str) -> str:
    """Placeholder TTS: a short tone wav, clearly NOT real speech.

    Lets the audio-routing logic (write wav -> output device / --out-wav)
    be tested end-to-end without a Piper voice installed. The log and the
    filename note it is a placeholder.
    """
    import numpy as np  # numpy is present in the VM; Piper path avoids it
    dur = min(max(0.4, len(text) * 0.03), 5.0)  # ~30 ms per char, capped
    n = int(SAMPLE_RATE * dur)
    t = np.arange(n) / SAMPLE_RATE
    tone = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    pcm = (tone * 32767).astype("<i2")
    _write_wav_bytes(out_path, pcm.tobytes())
    return out_path


def synthesize(text: str, out_path: str) -> str:
    """Synthesise `text` to a 16 kHz mono wav at `out_path`.

    Real path: Piper voice from ZAKY_PIPER_VOICE. Fallback: placeholder
    tone wav (labelled in the log). Returns the wav path.
    """
    global _piper_voice
    if PIPER_VOICE and os.path.exists(PIPER_VOICE):
        try:
            from piper import PiperVoice
            if _piper_voice is None:
                _piper_voice = PiperVoice.load(PIPER_VOICE)
            # Write Piper's TRUE sample rate in the header (22050 Hz for
            # Kareem). The old code wrote SAMPLE_RATE (16000) here while
            # the samples were 22050 Hz — playback then ran ~27% slow and
            # the voice sounded deep/thick on the call. read_wav_mono16
            # resamples the correctly-labelled wav to 16 kHz.
            voice_rate = getattr(_piper_voice.config, "sample_rate",
                                 SAMPLE_RATE)
            with wave.open(out_path, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(voice_rate)
                for chunk in _piper_voice.synthesize(text):
                    wf.writeframes(chunk.audio_int16_bytes)
            return out_path
        except ImportError:
            print("[tts] piper-tts not installed; using placeholder tone.",
                  file=sys.stderr)
        except Exception as exc:  # noqa: BLE001 — TTS must not kill the call
            print(f"[tts] Piper failed ({exc}); using placeholder tone.",
                  file=sys.stderr)
    else:
        print("[tts] no Piper voice configured (ZAKY_PIPER_VOICE); "
              "using placeholder tone wav.", file=sys.stderr)
    return _mock_tts_wav(text, out_path)


# ---------------------------------------------------------------------------
# WAV helpers
# ---------------------------------------------------------------------------
def _write_wav_bytes(path: str, pcm_bytes: bytes,
                     rate: int = SAMPLE_RATE) -> None:
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm_bytes)


def read_wav_mono16(path: str) -> tuple[bytes, int]:
    """Read a wav, convert to 16 kHz mono 16-bit PCM bytes.

    The wav header is read with Python's own `wave` module — no ffprobe
    needed. Conversion tries ffmpeg first; if ffmpeg is not on PATH (or
    fails), falls back to a pure-numpy resample so a live call never
    crashes on a missing binary. Returns (pcm_bytes, sample_rate).
    """
    import subprocess
    import wave
    with wave.open(path, "rb") as wf:
        rate = wf.getframerate()
        ch = wf.getnchannels()
        width = wf.getsampwidth()
        frames = wf.readframes(wf.getnframes())
    if rate == SAMPLE_RATE and ch == 1 and width == 2:
        return frames, SAMPLE_RATE
    # Convert with ffmpeg when available.
    try:
        out = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", path,
             "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"],
            capture_output=True)
        if out.returncode == 0 and out.stdout:
            return out.stdout, SAMPLE_RATE
    except FileNotFoundError:
        pass
    # Pure-numpy fallback: 16-bit PCM only, mix to mono, linear resample.
    import numpy as np
    if width != 2:
        raise RuntimeError(f"unsupported wav sample width {width} in {path} "
                           "(ffmpeg not available)")
    audio = np.frombuffer(frames, dtype="<i2").astype(np.float32)
    if ch > 1:
        audio = audio.reshape(-1, ch).mean(axis=1)
    if rate != SAMPLE_RATE:
        n_out = int(round(len(audio) * SAMPLE_RATE / rate))
        audio = np.interp(
            np.linspace(0, len(audio) - 1, n_out),
            np.arange(len(audio)), audio)
    return np.clip(audio, -32768, 32767).astype("<i2").tobytes(), SAMPLE_RATE


def concat_wavs(paths: list[str], out_path: str) -> str:
    """Concatenate 16 kHz mono wavs into one wav (for --out-wav)."""
    import subprocess
    if not paths:
        raise ValueError("no wav files to concatenate")
    if len(paths) == 1:
        import shutil
        shutil.copy(paths[0], out_path)
        return out_path
    lst = out_path + ".list.txt"
    with open(lst, "w", encoding="utf-8") as fh:
        for p in paths:
            fh.write(f"file '{os.path.abspath(p)}'\n")
    res = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", lst, "-c", "copy", out_path],
        capture_output=True)
    os.remove(lst)
    if res.returncode != 0:
        raise RuntimeError("ffmpeg concat failed: "
                           + res.stderr.decode(errors="ignore"))
    return out_path


# ---------------------------------------------------------------------------
# Live audio device I/O (Windows + VB-Cable; NOT testable on this Linux VM)
# ---------------------------------------------------------------------------
def _require_sounddevice():
    try:
        import sounddevice as sd
        return sd
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            "sounddevice / PortAudio is not available here. On Karim's "
            "Windows 11 laptop install it with: "
            "pip install sounddevice (the Windows wheel bundles PortAudio). "
            "On this Linux VM live device I/O cannot be tested — use "
            "--file or --simulate instead.") from exc


def _device_opens(idx, kind):
    """True when a short stream actually opens on this device index.

    A device can exist in the list yet refuse to open (the WASAPI
    "CABLE Input" endpoint on this laptop fails every rate with
    Invalid device / Invalid sample rate, while its DirectSound twin
    opens fine — audio_probe.py, 26 Nov 2026). Opening a stream is
    the only reliable check; the device list alone lies.
    """
    sd = _require_sounddevice()
    try:
        if kind == "output":
            # play_wav_to_device plays 16 kHz mono; verify exactly that.
            stream = sd.OutputStream(samplerate=SAMPLE_RATE, channels=1,
                                     dtype="int16", device=idx,
                                     blocksize=int(SAMPLE_RATE * 0.1))
            stream.close()
            return True
        # record_turn tries these (rate, channels) combos in order.
        for rate, ch in ((16000, 1), (16000, 2), (16000, 4)):
            try:
                stream = sd.InputStream(samplerate=rate, channels=ch,
                                        dtype="int16", device=idx,
                                        blocksize=int(rate * 0.1))
                stream.close()
                return True
            except Exception:
                continue
        return False
    except Exception:
        return False


def _resolve_device(name, kind):
    """Resolve a device name to an index, preferring WASAPI on Windows.

    sounddevice matches names by substring, and on Windows every device
    exists 3x (MME / DirectSound / WASAPI) — a bare name like
    "CABLE Input" is ambiguous and raises ValueError. Candidates are
    tried in host-API order (WASAPI, DirectSound, MME, WDM-KS) and the
    first one that actually OPENS a stream wins — a listed device can
    still refuse to open (26 Nov 2026: the WASAPI CABLE Input endpoint
    failed every rate, DirectSound worked). If none opens, the first
    candidate is returned so the caller raises the real error.
    """
    sd = _require_sounddevice()
    if isinstance(name, int):
        return name
    matches = []
    for i, dev in enumerate(sd.query_devices()):
        if name.lower() not in dev["name"].lower():
            continue
        if kind == "output" and dev["max_output_channels"] <= 0:
            continue
        if kind == "input" and dev["max_input_channels"] <= 0:
            continue
        matches.append(i)
    if not matches:
        return name  # let sounddevice raise its own error
    if len(matches) == 1:
        return matches[0]
    hostapis = sd.query_hostapis()

    def _api_rank(i):
        api = hostapis[sd.query_devices(i)["hostapi"]]["name"].lower()
        for rank, key in enumerate(("wasapi", "directsound", "mme",
                                    "wdm-ks")):
            if key in api:
                return rank
        return 4

    ordered = sorted(matches, key=_api_rank)
    for i in ordered:
        if _device_opens(i, kind):
            return i
    return ordered[0]


def play_wav_to_device(path: str, device: str) -> None:
    """Play a wav file to a named output device (e.g. CABLE Input)."""
    sd = _require_sounddevice()
    pcm, _rate = read_wav_mono16(path)
    import numpy as np
    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    sd.play(audio, samplerate=SAMPLE_RATE,
            device=_resolve_device(device, "output"))
    sd.wait()


def record_turn(device: str, max_seconds: float = 20.0,
                silence_seconds: float = 1.5) -> bytes:
    """Record one caller turn from the input device.

    Records until `silence_seconds` of near-silence after speech starts,
    or `max_seconds` elapse. Returns 16 kHz mono PCM bytes.
    Simple energy-based end-of-turn detection — good enough for a phone
    call; the brain component can replace it with real VAD later.
    """
    sd = _require_sounddevice()
    import numpy as np
    frames: list[bytes] = []
    silent_chunks = 0
    heard_speech = False
    max_chunks = int(max_seconds * 10)
    silence_limit = int(silence_seconds * 10)
    # VB-Cable's input endpoint rejects some (rate, channels) combos
    # outright. The probe showed why: its WASAPI endpoint reports FOUR
    # input channels, so 1ch and 2ch both fail with "Invalid number of
    # channels". Try combos in order; whatever opens wins, and the
    # recording is converted to 16 kHz mono in code afterwards.
    combos = [(16000, 1), (16000, 2), (16000, 4), (48000, 4),
              (48000, 2), (48000, 1), (44100, 2), (44100, 1)]
    stream = None
    used_rate, used_ch = SAMPLE_RATE, 1
    last_exc = None
    for rate, ch in combos:
        try:
            stream = sd.InputStream(
                samplerate=rate, channels=ch, dtype="int16",
                device=_resolve_device(device, "input"),
                blocksize=int(rate * 0.1))
            used_rate, used_ch = rate, ch
            break
        except Exception as exc:  # noqa: BLE001 — try next combo
            last_exc = exc
            continue
    if stream is None:
        raise last_exc
    if (used_rate, used_ch) != (SAMPLE_RATE, 1):
        print(f"[call] input stream: {used_rate} Hz {used_ch}ch "
              f"(converting to 16 kHz mono)", file=sys.stderr)
    chunk = int(used_rate * 0.1)  # 100 ms chunks at the stream rate
    with stream:
        for _ in range(max_chunks):
            data, _overflow = stream.read(chunk)
            if used_ch > 1:
                data = data.reshape(-1, used_ch).mean(axis=1).astype("int16")
            frames.append(data.tobytes())
            rms = float(np.sqrt(np.mean(
                data.astype(np.float32) ** 2))) if data.size else 0.0
            if rms > 300:  # speech-ish energy for int16 phone audio
                heard_speech = True
                silent_chunks = 0
            elif heard_speech:
                silent_chunks += 1
                if silent_chunks >= silence_limit:
                    break
    pcm = b"".join(frames)
    if used_rate != SAMPLE_RATE:
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        n_out = int(round(len(audio) * SAMPLE_RATE / used_rate))
        audio = np.interp(np.linspace(0, len(audio) - 1, n_out),
                          np.arange(len(audio)), audio)
        pcm = np.clip(audio, -32768, 32767).astype("<i2").tobytes()
    return pcm


# ---------------------------------------------------------------------------
# Conversation driver — shared by live / file / simulate
# ---------------------------------------------------------------------------
def run_conversation(respond_fn, caller_turns: list[dict],
                     log_fh, out_wavs: list[str],
                     tmpdir: str, lang: str = "ar") -> dict:
    """Run one call. Each caller turn: {'text': str|None, 'wav': str|None,
    'real_stt': bool}. Ramalah greets first, then alternates.
    Returns the call state dict (name, message, ended...)."""
    state: dict = {}
    greeting = GREETING_AR if lang == "ar" else GREETING_EN
    reply_wav = os.path.join(tmpdir, "reply_00_greeting.wav")
    synthesize(greeting, reply_wav)
    out_wavs.append(reply_wav)
    log_line(log_fh, "RAMALAH", greeting + "  [greeting script]")

    for i, turn in enumerate(caller_turns, start=1):
        if state.get("ended"):
            break
        # --- STT leg ---
        if turn.get("real_stt") and turn.get("wav"):
            try:
                text = transcribe_wav(turn["wav"])
                log_line(log_fh, "CALLER",
                         (text or "[no speech detected]") + "  [real STT]")
            except RuntimeError as exc:
                log_line(log_fh, "SYSTEM", f"STT unavailable: {exc}")
                text = turn.get("text") or ""
                if text:
                    log_line(log_fh, "CALLER", text + "  [simulated]")
        elif turn.get("text"):
            text = mock_transcribe(turn["text"])
            log_line(log_fh, "CALLER", text + "  [simulated]")
        elif turn.get("wav"):
            try:
                text = transcribe_wav(turn["wav"])
                log_line(log_fh, "CALLER",
                         (text or "[no speech detected]") + "  [real STT]")
            except RuntimeError as exc:
                log_line(log_fh, "SYSTEM", f"STT unavailable: {exc}")
                text = ""
        else:
            text = ""
        if not text.strip():
            log_line(log_fh, "RAMALAH",
                     "(no caller speech heard — repeating the question)")
            continue
        # --- Brain leg ---
        reply = respond_fn(text, state)
        # --- TTS leg ---
        reply_wav = os.path.join(tmpdir, f"reply_{i:02d}.wav")
        synthesize(reply, reply_wav)
        out_wavs.append(reply_wav)
        log_line(log_fh, "RAMALAH", reply)
    if not state.get("ended"):
        bye = GOODBYE_AR if lang == "ar" else GOODBYE_EN
        reply_wav = os.path.join(tmpdir, "reply_99_goodbye.wav")
        synthesize(bye, reply_wav)
        out_wavs.append(reply_wav)
        log_line(log_fh, "RAMALAH", bye + "  [goodbye script]")
        state["ended"] = True
    return state


# ---------------------------------------------------------------------------
# Live conversation driver — shared by --live and --receptionist
# ---------------------------------------------------------------------------
RECEPTIONIST_GREETING_DEFAULT = (
    "أهلاً، ده رمالة، مساعد كريم الشخصي. كريم مش متاح دلوقتي — "
    "ممكن آخد رسالة؟")


def _load_receptionist_greeting() -> str:
    """Greeting from calls/receptionist.json, else the Arabic default."""
    try:
        cfg = json.loads(
            (Path(__file__).resolve().parent / "receptionist.json")
            .read_text(encoding="utf-8"))
        g = str((cfg or {}).get("greeting") or "").strip()
        if g:
            return g
    except Exception:
        pass
    return RECEPTIONIST_GREETING_DEFAULT


def run_receptionist_conversation(respond_fn, input_device, output_device,
                                  greeting, max_seconds=300,
                                  is_call_active=None, lang="ar",
                                  log_fh=None, tmpdir=None,
                                  record_fn=None, transcribe_fn=None,
                                  speak_fn=None, closing=None):
    """Live listen -> transcribe -> reply -> speak loop (device audio).

    Used by --live (max_seconds=None, no hangup detection) and by
    --receptionist / the watcher (max_seconds=300, is_call_active stops
    the loop when the caller hangs up). Returns (state, transcript)
    where transcript is a list of {"speaker", "text"} dicts.

    Injection points (for tests — no sounddevice needed when all three
    are given):
      * record_fn(device) -> bytes (16 kHz mono PCM) or str (already
        transcribed text — transcribe_fn is then skipped for that turn)
      * transcribe_fn(wav_path) -> str (default: transcribe_wav)
      * speak_fn(text) -> None (default: synthesize + play_wav_to_device)
    is_call_active: optional callable returning False when the call has
    ended (watcher: dumpsys shows IDLE). Checked before every turn.
    """
    import tempfile
    import time
    state: dict = {}
    transcript: list[dict] = []
    if tmpdir is None:
        tmpdir = tempfile.mkdtemp(prefix="ramalah_call_")
    if closing is None:
        closing = GOODBYE_AR if lang == "ar" else GOODBYE_EN
    _speak_n = [0]

    def _default_speak(text: str) -> None:
        _speak_n[0] += 1
        wav = os.path.join(tmpdir, f"live_reply_{_speak_n[0]:03d}.wav")
        synthesize(text, wav)
        play_wav_to_device(wav, output_device)

    speak = speak_fn or _default_speak
    record = record_fn or record_turn

    def _say(speaker: str, text: str) -> None:
        transcript.append({"speaker": speaker, "text": text})
        if log_fh is not None:
            log_line(log_fh, speaker, text)

    started = time.monotonic()
    hung_up = False
    speak(greeting)
    _say("RAMALAH", greeting + "  [greeting script]")
    try:
        while not state.get("ended"):
            if max_seconds is not None and (
                    time.monotonic() - started) > max_seconds:
                print("[call] 5-minute cap reached — closing the call.",
                      file=sys.stderr)
                break
            if is_call_active is not None:
                try:
                    if not is_call_active():
                        print("[call] caller hung up (call no longer "
                              "active) — ending.", file=sys.stderr)
                        hung_up = True
                        break
                except Exception as exc:  # noqa: BLE001 — transient adb
                    # A failed hangup check must not kill the call; assume
                    # still connected and keep listening.
                    print(f"[call] hangup check failed ({exc}); "
                          f"assuming still connected.", file=sys.stderr)
            print("[call] listening for caller...", file=sys.stderr)
            pcm = record(input_device)
            if isinstance(pcm, str):
                text = pcm
            else:
                turn_wav = os.path.join(tmpdir, "caller_turn.wav")
                _write_wav_bytes(turn_wav, pcm)
                if transcribe_fn is not None:
                    text = transcribe_fn(turn_wav)
                else:
                    try:
                        text = transcribe_wav(turn_wav)
                    except RuntimeError as exc:
                        if log_fh is not None:
                            log_line(log_fh, "SYSTEM",
                                     f"STT unavailable: {exc}")
                        else:
                            print(f"[call] STT unavailable: {exc}",
                                  file=sys.stderr)
                        break
            if not (text or "").strip():
                continue
            _say("CALLER", text)
            reply = respond_fn(text, state)
            speak(reply)
            _say("RAMALAH", reply)
    except KeyboardInterrupt:
        print("\n[call] interrupted by user.", file=sys.stderr)
    if not state.get("ended"):
        if not hung_up:
            # Caller is still on the line: speak a polite closing.
            # (If they already hung up there is nobody to speak it to.)
            speak(closing)
            _say("RAMALAH", closing + "  [goodbye script]")
        state["ended"] = True
    return state, transcript


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Ramalah call agent — Phone Link main path, no Twilio.")
    ap.add_argument("--live", action="store_true",
                    help="live mode: use audio devices (Windows laptop)")
    ap.add_argument("--receptionist", action="store_true",
                    help="receptionist mode: like --live but with the "
                         "receptionist greeting + brain persona, a "
                         "5-minute cap, and hangup detection when run "
                         "under the watcher (no detection standalone)")
    ap.add_argument("--caller", default="unknown",
                    help="caller number (receptionist mode; label only)")
    ap.add_argument("--file", metavar="WAV",
                    help="file mode: one caller turn from a wav file")
    ap.add_argument("--simulate", action="store_true",
                    help="simulate a full fake call, no hardware")
    ap.add_argument("--caller-wav", action="append", default=[],
                    metavar="WAV", help="caller turn audio (repeatable)")
    ap.add_argument("--caller-lines", metavar="TXT",
                    help="caller script: one line per caller turn "
                         "(used as simulated transcript)")
    ap.add_argument("--real-stt", action="store_true",
                    help="run real faster-whisper on caller wavs "
                         "(needs the model; downloads on first use)")
    ap.add_argument("--input-device", default=DEFAULT_INPUT_DEVICE,
                    help="audio input device (caller voice). "
                         f"Default: {DEFAULT_INPUT_DEVICE}")
    ap.add_argument("--output-device", default=DEFAULT_OUTPUT_DEVICE,
                    help="audio output device (Ramalah voice to caller). "
                         f"Default: {DEFAULT_OUTPUT_DEVICE}")
    ap.add_argument("--out-wav", metavar="WAV",
                    help="write all Ramalah replies concatenated to this wav")
    ap.add_argument("--lang", default="ar", choices=["ar", "en"],
                    help="greeting language (default: ar)")
    ap.add_argument("--caller-name", default="unknown",
                    help="caller label for the log filename")
    args = ap.parse_args(argv)

    # Project root on sys.path so brain/single_instance.py is importable.
    _root = Path(__file__).resolve().parent.parent
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))

    respond_fn = load_brain()
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="zaky_call_")

    if args.simulate:
        lines: list[str] = []
        if args.caller_lines:
            with open(args.caller_lines, encoding="utf-8") as fh:
                lines = [ln.strip() for ln in fh if ln.strip()]
        turns: list[dict] = []
        n = max(len(lines), len(args.caller_wav))
        for i in range(n):
            turns.append({
                "text": lines[i] if i < len(lines) else None,
                "wav": args.caller_wav[i] if i < len(args.caller_wav) else None,
                "real_stt": args.real_stt,
            })
        if not turns:
            print("ERROR: --simulate needs --caller-lines and/or "
                  "--caller-wav.", file=sys.stderr)
            return 2
        log_path, log_fh = new_log(args.caller_name)
        print(f"[call] SIMULATED call — no hardware, no phone, no Twilio.")
        print(f"[call] log: {log_path}")
        out_wavs: list[str] = []
        state = run_conversation(respond_fn, turns, log_fh, out_wavs, tmpdir,
                                 lang=args.lang)
        log_fh.write(f"Call state: {state}\n")
        log_fh.close()
        if args.out_wav:
            concat_wavs(out_wavs, args.out_wav)
            print(f"[call] replies wav: {args.out_wav} "
                  f"({len(out_wavs)} turns)")
        print(f"[call] done. state={state}")
        return 0

    if args.file:
        log_path, log_fh = new_log(args.caller_name)
        print(f"[call] FILE mode: {args.file} -> log {log_path}")
        turns = [{"text": None, "wav": args.file,
                  "real_stt": args.real_stt}]
        # In file mode the caller text comes from real STT when available;
        # without --real-stt there is no script, so note it in the log.
        if not args.real_stt:
            log_line(log_fh, "SYSTEM",
                     "file mode without --real-stt: no transcript available "
                     "(use --real-stt, or --simulate with --caller-lines).")
            log_fh.close()
            return 0
        out_wavs = []
        state = run_conversation(respond_fn, turns, log_fh, out_wavs, tmpdir,
                                 lang=args.lang)
        log_fh.write(f"Call state: {state}\n")
        log_fh.close()
        if args.out_wav:
            concat_wavs(out_wavs, args.out_wav)
            print(f"[call] replies wav: {args.out_wav}")
        return 0

    if args.receptionist:
        # Single-instance guard (v4) — one live call at a time.
        from brain.single_instance import SingleInstance
        _guard = SingleInstance("ramalah-call-agent.lock")
        if not _guard.acquire():
            print(f"[call] already running (PID {_guard.holder_pid()}) — "
                  "not starting a second call agent.", file=sys.stderr)
            return 0
        try:
            sd = _require_sounddevice()  # noqa: F841 — raises a clear error
        except RuntimeError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        greeting = _load_receptionist_greeting()
        base_respond = respond_fn

        def receptionist_respond(text: str, state: dict) -> str:
            try:
                return base_respond(text, state, persona="receptionist")
            except TypeError:
                # Brain without a persona parameter (e.g. the mock).
                return base_respond(text, state)

        log_path, log_fh = new_log(args.caller or "unknown")
        print(f"[call] RECEPTIONIST mode — caller: {args.caller} | "
              f"input: {args.input_device} | output: {args.output_device}")
        print(f"[call] log: {log_path}")
        state, _transcript = run_receptionist_conversation(
            receptionist_respond, args.input_device, args.output_device,
            greeting, max_seconds=300, is_call_active=None,
            lang=args.lang, log_fh=log_fh, tmpdir=tmpdir)
        log_fh.write(f"Call state: {state}\n")
        log_fh.close()
        return 0

    if args.live:
        # Single-instance guard (v4) — one live call at a time.
        from brain.single_instance import SingleInstance
        _guard = SingleInstance("ramalah-call-agent.lock")
        if not _guard.acquire():
            print(f"[call] already running (PID {_guard.holder_pid()}) — "
                  "not starting a second call agent.", file=sys.stderr)
            return 0
        try:
            sd = _require_sounddevice()  # noqa: F841 — raises a clear error
        except RuntimeError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        log_path, log_fh = new_log(args.caller_name)
        print(f"[call] LIVE mode — input: {args.input_device} | "
              f"output: {args.output_device}")
        print(f"[call] log: {log_path}")
        greeting = GREETING_AR if args.lang == "ar" else GREETING_EN
        state, _transcript = run_receptionist_conversation(
            respond_fn, args.input_device, args.output_device, greeting,
            max_seconds=None, is_call_active=None,
            lang=args.lang, log_fh=log_fh, tmpdir=tmpdir)
        log_fh.write(f"Call state: {state}\n")
        log_fh.close()
        return 0

    ap.print_help()
    print("\nPick a mode: --live, --file, or --simulate.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
