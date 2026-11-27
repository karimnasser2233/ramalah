#!/usr/bin/env python3
"""
Ramalah — Component 3: Voice Loop  (free & local)

    mic -> faster-whisper (STT) -> respond() -> Piper (TTS) -> speaker

Languages: Arabic (Egyptian dialect) + English. STT auto-detects ar/en per
utterance; the reply is spoken with the matching Piper voice.

FREE / LOCAL ONLY: no cloud STT/TTS, no API keys, no payments.
ElevenLabs is an *optional paid* upgrade — see elevenlabs-upgrade.md.

Runs on Windows 11 (Karim's laptop) and Linux (this VM).
No Windows-only imports at module level; everything optional is
imported lazily and degrades gracefully (see --file / --no-tts).

Usage:
    # one-shot test, no mic needed (transcribes bundled samples + speaks a reply)
    python voice_loop.py --test

    # transcribe a wav file, synthesise the reply to reply.wav
    python voice_loop.py --file samples/ar_hello_karim.wav --out reply.wav

    # same, but only transcribe (no TTS)
    python voice_loop.py --file samples/en_hello_karim.wav --no-tts

    # live mic loop (needs a microphone + sounddevice; Ctrl+C to stop)
    python voice_loop.py --loop

    # pick a different whisper model (tiny | base | small | medium, or a path)
    python voice_loop.py --test --model tiny
    python voice_loop.py --file in.wav --model ~/workspace/models/whisper-medium

Model recommendation (measured 26 Nov 2026, this VM, int8 CPU):
    tiny   (75 MB)  ~2 s load, ~2-3 s per clip — fast, but Arabic/Egyptian
                    transcription is garbled. English-only fallback.
    base   (142 MB) ~2 s load, ~3.5 s per clip — DEFAULT. Arabic nearly
                    perfect, English perfect. Best size/quality trade-off.
    medium (1.5 GB) ~24 s load, ~30 s per clip on this VM — most accurate
                    (Arabic word-perfect), but slow + heavy. Use on a
                    strong laptop only, or for offline batch transcription.

Setup: see requirements.txt + README.md in this folder.

Voice package (v3 #7/#8/#9/#10 + v3b Part B, 27 Nov 2026) — the fix for
"Ramalah talks by itself": the live loop is now a gated state machine, not an
always-open ear. THE COMBINED RULE: Ramalah speaks only when (a) the wake word
("يا رمالة" / "Ramalah", old "يا ذكي" kept as an alias) was heard, (b) from Karim's voice (speaker check when
enrolled), (c) outside quiet hours (22:00-07:00, wake word still wakes),
(d) not while it is itself speaking (echo gate) — any of those overridable
by push-to-talk. See voice/VOICE_PACKAGE.md for the full package.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
import os
import platform
import re
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

# ---------------------------------------------------------------- paths
HERE = Path(__file__).resolve().parent
# Project root on sys.path so the shared single-instance guard
# (brain/single_instance.py) is importable — this file runs as a script,
# so sys.path[0] is voice/ only.
_ROOT = HERE.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
SAMPLES_DIR = HERE / "samples"
VOICES_DIR = HERE / "voices"

DEFAULT_VOICE_AR = VOICES_DIR / "ar_JO-kareem-medium.onnx"   # Arabic (Jordanian MSA voice; closest free Piper Arabic voice)
DEFAULT_VOICE_EN = VOICES_DIR / "en_US-lessac-medium.onnx"   # English (US, female)


def _load_voice_config():
    """Piper voice choice from voice/voice.json (dashboard) + env overrides.

    Returns (voice_ar_path, voice_en_path). Env ZAKY_PIPER_VOICE /
    ZAKY_PIPER_VOICE_EN win over the JSON file; the JSON file wins over
    the built-in defaults. Unknown names fall back to the defaults.
    The file is read once at import — restart the loop to apply a change.
    """
    ar = DEFAULT_VOICE_AR
    en = DEFAULT_VOICE_EN
    try:
        cfg = json.loads((HERE / "voice.json").read_text(encoding="utf-8"))
        for key in ("ar", "en"):
            name = str((cfg or {}).get(key) or "").strip()
            if not name:
                continue
            cand = VOICES_DIR / (name if name.endswith(".onnx") else name + ".onnx")
            if cand.exists():
                if key == "ar":
                    ar = cand
                else:
                    en = cand
    except (OSError, ValueError):
        pass
    env_ar = os.environ.get("ZAKY_PIPER_VOICE", "").strip()
    env_en = os.environ.get("ZAKY_PIPER_VOICE_EN", "").strip()
    if env_ar:
        ar = Path(env_ar)
    if env_en:
        en = Path(env_en)
    return ar, en


CONFIG_VOICE_AR, CONFIG_VOICE_EN = _load_voice_config()

# ---------------------------------------------------------------- voice settings
# v3 voice package: all behaviour flags live in voice.json (see
# VOICE_PACKAGE.md). Defaults below apply when a key is missing, so an old
# voice.json (ar/en only) still works unchanged.
DEFAULT_VOICE_SETTINGS = {
    "engine": "piper",  # piper | xtts (xtts only when a clone is enrolled AND approved)
    # Voice-output volume: gain applied to Piper playback, 0.0 (silent) to
    # 1.5 (loud, clipped to avoid distortion). Default 1.0 = full, clearly
    # audible. Dashboard slider (/api/voice) + voice.json "volume".
    "volume": 1.0,
    "wake_word": {"enabled": True,
                  "phrases": ["\u064a\u0627 \u0631\u0645\u0627\u0644\u0629", "\u0631\u0645\u0627\u0644\u0629",
                              "ramalah", "hey ramalah",
                              "\u064a\u0627 \u0630\u0643\u064a", "\u064a\u0627 \u0632\u0643\u064a",
                              "zaky", "hey zaky"],  # old phrases kept as aliases
                  "method": "auto",
                  "model": "wakewords/ya-zaky.onnx",
                  "threshold": 0.5},  # auto | openwakeword | whisper-window
    "push_to_talk": {"enabled": False, "key": "ctrl+alt+space", "flag_file": ".ptt"},
    "vad": {"method": "auto", "threshold": 0.65, "min_speech_s": 0.8,
            "silero": {"enabled": True, "threshold": 0.5}},  # Batch C2 #165
    "speaker_id": {"enabled": True, "enforce": False, "threshold": 0.70,
                   "enrollment": "speaker_karim.json",
                   "backend": "auto"},  # auto: sherpa -> resemblyzer -> spectral (C2 #169)
    "sherpa": {"enabled": True, "models_dir": "sherpa-models",
               "speaker_model": "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
               "stt_language": "ar", "tts_model": ""},  # Batch C2 #169
    "voicebox": {"enabled": True, "base_url": "http://127.0.0.1:17493",
                 "client_id": "zaky", "profile": "Karim",
                 "engine_ar": "chatterbox-multilingual",
                 "engine_en": "kokoro"},  # Batch C2 #167
    "pipecat": {"enabled": False, "transport": "local",
                "stt": "faster-whisper",
                "llm_url": "http://127.0.0.1:8000",
                "tts": "voicebox"},  # Batch C2 #171; False = voice_loop.py stays the loop
    "quiet_hours": {"enabled": True, "start": "22:00", "end": "07:00"},
    "timeout_s": 30,
    "mute": {"hotkey": "ctrl+alt+m", "flag_file": ".muted"},
    "echo_gate": {"enabled": True},
}


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_voice_settings(path: str | Path | None = None) -> dict:
    """Load voice.json merged over DEFAULT_VOICE_SETTINGS. Never raises."""
    try:
        cfg = json.loads((Path(path) if path else HERE / "voice.json").read_text(encoding="utf-8"))
        if not isinstance(cfg, dict):
            return dict(DEFAULT_VOICE_SETTINGS)
        merged = _deep_merge(DEFAULT_VOICE_SETTINGS, cfg)
        # keep the Piper voice names (ar/en) in the same dict for callers
        merged.setdefault("ar", cfg.get("ar", "ar_JO-kareem-medium"))
        merged.setdefault("en", cfg.get("en", "en_US-lessac-medium"))
        return merged
    except (OSError, ValueError):
        merged = dict(DEFAULT_VOICE_SETTINGS)
        merged["ar"] = "ar_JO-kareem-medium"
        merged["en"] = "en_US-lessac-medium"
        return merged


SETTINGS = load_voice_settings()


def _parse_hhmm(value: str) -> int | None:
    """'22:00' -> minutes since midnight, or None if unparsable."""
    try:
        h, m = (int(p) for p in str(value).strip().split(":"))
        if 0 <= h < 24 and 0 <= m < 60:
            return h * 60 + m
    except (ValueError, AttributeError):
        pass
    return None


def in_quiet_hours(start: str, end: str, now: datetime | None = None) -> bool:
    """True when `now` falls inside the quiet-hours range. Overnight ranges wrap
    (e.g. 22:00-07:00). `now` is injectable so tests can use fake timestamps."""
    s = _parse_hhmm(start)
    e = _parse_hhmm(end)
    if s is None or e is None or s == e:
        return False
    cur = (now or datetime.now()).hour * 60 + (now or datetime.now()).minute
    if s < e:
        return s <= cur < e
    return cur >= s or cur < e  # overnight wrap


# Set while Ramalah's own TTS is playing (echo gate, v3b Part B #7). The mic
# input is gated while this is set, so Ramalah's own voice never feeds back
# into the listener and starts a conversation with itself.
TTS_PLAYING = threading.Event()

# Set while the push-to-talk key is held (pynput listener, when installed).
PTT_HELD = threading.Event()


class VoiceGate:
    """Pure-logic gate for the combined speaking rule. No audio deps, no I/O
    except the mute / push-to-talk flag files — fully unit-testable.

    Ramalah may speak only when (a) the wake word was heard, (b) the speaker is
    Karim (when a voiceprint is enrolled AND enforcement is on), (c) outside
    quiet hours, (d) not while its own TTS is playing. Push-to-talk overrides
    (a), (c) and (d) — never (b) when enforcement is on, and never mute.
    """

    def __init__(self, settings: dict | None = None, here: str | Path | None = None):
        self.settings = settings if settings is not None else SETTINGS
        self.here = Path(here) if here else HERE

    # -- flag files ------------------------------------------------------
    def _flag(self, name: str) -> Path:
        return self.here / name

    def is_muted(self) -> bool:
        """Mute = the flag file exists (dashboard button / hotkey / tool)."""
        try:
            return self._flag(str(self.settings.get("mute", {}).get("flag_file", ".muted"))).exists()
        except Exception:
            return False

    def set_muted(self, muted: bool) -> bool:
        """Create/remove the mute flag file. Returns the new muted state."""
        flag = self._flag(str(self.settings.get("mute", {}).get("flag_file", ".muted")))
        try:
            if muted:
                flag.touch(exist_ok=True)
            elif flag.exists():
                flag.unlink()
        except OSError:
            pass
        return self.is_muted()

    def ptt_active(self) -> bool:
        """Push-to-talk held: orb mic-button flag file, or the PTT key."""
        if PTT_HELD.is_set():
            return True
        try:
            return self._flag(str(self.settings.get("push_to_talk", {}).get("flag_file", ".ptt"))).exists()
        except Exception:
            return False

    # -- time / state ----------------------------------------------------
    def is_quiet_hours(self, now: datetime | None = None) -> bool:
        q = self.settings.get("quiet_hours", {}) or {}
        if not q.get("enabled", True):
            return False
        return in_quiet_hours(str(q.get("start", "22:00")), str(q.get("end", "07:00")), now)

    def conversation_timed_out(self, last_speech_ts: float, now_ts: float | None = None) -> bool:
        """30 s (timeout_s) with no speech addressed to Ramalah -> passive."""
        timeout = float(self.settings.get("timeout_s", 30) or 30)
        return (now_ts if now_ts is not None else time.time()) - last_speech_ts >= timeout

    def tts_playing(self) -> bool:
        return TTS_PLAYING.is_set()

    def mic_allowed(self) -> bool:
        """Mic may listen only when the echo gate is open (no own TTS playing)."""
        if not (self.settings.get("echo_gate", {}) or {}).get("enabled", True):
            return True
        return not TTS_PLAYING.is_set()

    # -- the combined rule ------------------------------------------------
    def may_speak(self, *, wake_heard: bool, speaker_ok: bool = True,
                  now: datetime | None = None, push_to_talk: bool = False) -> tuple[bool, str]:
        """Return (allowed, reason). `push_to_talk` overrides wake word,
        quiet hours and the echo gate — it never overrides mute, and never
        overrides speaker enforcement when it is on."""
        if self.is_muted():
            return False, "muted"
        enforce = bool((self.settings.get("speaker_id", {}) or {}).get("enforce", False))
        if not speaker_ok and enforce:
            return False, "speaker is not Karim"
        if self.tts_playing() and not push_to_talk:
            return False, "echo gate: own TTS playing"
        if self.is_quiet_hours(now) and not wake_heard and not push_to_talk:
            return False, "quiet hours"
        if not wake_heard and not push_to_talk:
            return False, "no wake word"
        return True, "ok"


class VadGate:
    """Voice-activity gate: stricter threshold + minimum speech length.

    Batch C2 #165: Silero VAD (silero_vad.py) is now the PRIMARY VAD —
    real 30 ms-frame speech probabilities via torch.hub — and the
    energy-based VAD below is only the fallback when Silero is
    unavailable (no torch on the machine). `threshold` 0..1 maps to an
    int16 RMS floor of 200..1700 (the old code used a fixed 500 — the
    new default 0.65 is ~1175, deliberately stricter so TV mumbles,
    clatter and half-words never open a turn).
    A turn opens only when continuous speech lasts >= min_speech_s (0.8 s).
    """

    def __init__(self, threshold: float = 0.65, min_speech_s: float = 0.8,
                 chunk_s: float = 0.1, silero_threshold: float = 0.5):
        self.threshold = float(threshold)
        self.min_speech_s = float(min_speech_s)
        self.chunk_s = float(chunk_s)
        self.silero_threshold = float(silero_threshold)
        self._silero = None  # loaded lazily; None means "energy fallback"
        self._silero_tried = False

    @property
    def backend(self) -> str:
        """'silero' when the Silero model loaded, else 'energy'."""
        return "silero" if self.try_load_silero() is not None else "energy"

    @property
    def rms_floor(self) -> float:
        return 200.0 + self.threshold * 1500.0

    def is_speech_rms(self, rms: float) -> bool:
        return rms > self.rms_floor

    def try_load_silero(self):
        """Return a Silero VAD model, or None (energy fallback). Never raises.

        Delegates to silero_vad.py (Batch C2 #165); the old inline
        torch.hub call is kept as a fallback if that module is missing.
        """
        if self._silero is not None:
            return self._silero
        if self._silero_tried:
            return None
        self._silero_tried = True
        try:
            from silero_vad import get_silero_vad
            model = get_silero_vad(threshold=self.silero_threshold).load()
            if model is not None:
                self._silero = model
                return model
        except Exception:
            pass
        try:
            import torch  # noqa: F401  (Silero ships via torch.hub)
            model, _utils = torch.hub.load("snakers4/silero-vad", "silero_vad",
                                           onnx=False, trust_repo=False)
            self._silero = model
            return model
        except Exception:
            return None

    def is_speech_frame(self, frame) -> bool | None:
        """Silero verdict for ONE 512-sample int16 frame (30 ms).

        True/False when Silero is loaded, None when it is unavailable
        (caller falls back to is_speech_rms). Never raises.
        """
        try:
            from silero_vad import get_silero_vad
            return get_silero_vad(threshold=self.silero_threshold).is_speech(frame)
        except Exception:
            return None

    def speech_seconds(self, rms_chunks: list[float]) -> float:
        """Longest continuous run of speech chunks, in seconds."""
        best = cur = 0
        for rms in rms_chunks:
            if self.is_speech_rms(rms):
                cur += 1
                best = max(best, cur)
            else:
                cur = 0
        return best * self.chunk_s

    def utterance_accepted(self, rms_chunks: list[float]) -> bool:
        """True only when a speech run lasted >= min_speech_s."""
        return self.speech_seconds(rms_chunks) >= self.min_speech_s


def start_mute_hotkey(gate: VoiceGate | None = None) -> bool:
    """Listen for the mute hotkey (default Ctrl+Alt+M) and toggle the mute
    flag file. pynput is optional — returns False when unavailable."""
    gate = gate or VoiceGate(SETTINGS)
    try:
        from pynput import keyboard as _kb
    except Exception:
        return False
    hotkey = str((SETTINGS.get("mute", {}) or {}).get("hotkey", "ctrl+alt+m"))

    def _toggle():
        new = not gate.is_muted()
        gate.set_muted(new)
        print(f"[mute] hotkey -> {'MUTED' if new else 'unmuted'}")

    try:
        hk = _kb.GlobalHotKeys({f"<{hotkey.replace('+', '>+<')}>": _toggle})
        hk.start()
        print(f"[mute] hotkey {hotkey} armed")
        return True
    except Exception as exc:
        print(f"[mute] hotkey unavailable ({exc})")
        return False


def start_ptt_listener() -> bool:
    """Hold the push-to-talk key (default Ctrl+Alt+Space) to talk. pynput is
    optional — returns False when unavailable (orb flag file still works)."""
    try:
        from pynput import keyboard as _kb
    except Exception:
        return False
    key = str((SETTINGS.get("push_to_talk", {}) or {}).get("key", "ctrl+alt+space"))
    parts = [p.strip().lower() for p in key.split("+")]
    held: set[str] = set()

    def _name(k) -> str:
        try:
            return str(k.char).lower() if getattr(k, "char", None) else str(k).split(".")[-1].lower()
        except Exception:
            return ""

    def _update():
        # combo held = every named part currently pressed (space = "space")
        want = {"ctrl": {"ctrl", "ctrl_l", "ctrl_r"},
                "alt": {"alt", "alt_l", "alt_r"},
                "shift": {"shift", "shift_l", "shift_r"}}
        ok = True
        for p in parts:
            names = want.get(p, {p})
            if not (held & names):
                ok = False
                break
        if ok:
            PTT_HELD.set()
        else:
            PTT_HELD.clear()

    def _on_press(k):
        held.add(_name(k))
        _update()

    def _on_release(k):
        held.discard(_name(k))
        _update()

    try:
        listener = _kb.Listener(on_press=_on_press, on_release=_on_release)
        listener.start()
        print(f"[ptt] key {key} armed (orb mic-button flag file also works)")
        return True
    except Exception as exc:
        print(f"[ptt] key listener unavailable ({exc})")
        return False


# Whisper model names map to Hugging Face `Systran/faster-whisper-*` when a
# bare name is given; a path is used as-is. Reuse the shared models dir when
# it exists (~/workspace/models/whisper-<size>), so nothing is re-downloaded.
SHARED_MODELS_DIR = Path.home() / "workspace" / "models"

ARABIC_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")

# ---------------------------------------------------------------- brain hook
# HOOK POINT FOR THE HERMES BRAIN (component 2 / the LLM brain).
#
# By default respond() is a local echo/mock so the voice loop can be tested
# with no brain attached. To plug the real brain in, EITHER:
#   1. set env RAMALAH_BRAIN_MODULE to a dotted module path exposing
#      `respond(text: str, lang: str) -> str`, e.g.
#          RAMALAH_BRAIN_MODULE=zaky_brain_voice
#      (the module is imported lazily; on failure we fall back to mock —
#      LOUDLY, see respond() below; the old ZAKY_BRAIN_MODULE /
#      JARVIS_BRAIN_MODULE names still work as fallbacks), OR
#   2. edit respond() below to call the brain directly.
#
# The brain receives the transcribed text + detected language ('ar'/'en')
# and returns the reply text. TTS voice is chosen from the reply language.
# ----------------------------------------------------------------


# Brain-fallback audit trail (v4): the 27 Nov laptop diagnosis found NO
# voice-loop log file, so recent mock fallbacks could not be verified.
# Every brain failure / mock echo is now appended to voice_loop.log AND
# summarised in loop_status.json, which the dashboard shows.
_BRAIN_LOG = HERE / "voice_loop.log"
_LOOP_STATUS = HERE / "loop_status.json"
_BRAIN_STATE = {"module": None, "mode": "unknown",
                "fallback_count": 0, "last_fallback_at": None}


def _log_brain_event(message: str) -> None:
    """Append a timestamped brain/fallback event to voice/voice_loop.log."""
    try:
        line = f"{datetime.now().isoformat(timespec='seconds')} {message}\n"
        if _BRAIN_LOG.exists() and _BRAIN_LOG.stat().st_size > 200_000:
            _BRAIN_LOG.write_bytes(_BRAIN_LOG.read_bytes()[-50_000:])
        with open(_BRAIN_LOG, "a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError:
        pass


def _write_loop_status() -> None:
    """Write voice/loop_status.json for the dashboard (brain mode, fallbacks)."""
    try:
        data = {"updated_at": datetime.now().isoformat(timespec="seconds"),
                "brain": {"module": _BRAIN_STATE["module"],
                          "mode": _BRAIN_STATE["mode"]},
                "fallback_count": _BRAIN_STATE["fallback_count"],
                "last_fallback_at": _BRAIN_STATE["last_fallback_at"],
                "volume": _output_volume()}
        _LOOP_STATUS.write_text(json.dumps(data, ensure_ascii=False),
                                encoding="utf-8")
    except OSError:
        pass


def _mock_respond(text: str, lang: str) -> str:
    """Stand-in reply until the Hermes brain is wired in."""
    if lang == "ar":
        return f"سمعتك، قلت: {text}"
    return f"I heard you say: {text}"


def respond(text: str, lang: str = "en") -> str:
    """Route user text to the brain and return the reply text.

    LOUD mock fallback (v4): when no brain module is configured, or the
    configured brain fails, the loop falls back to a mock echo — but it
    NEVER does so silently. Every fallback turn logs a WARNING, and
    voice_status_dict()["brain"]["mode"] reports "mock" so the dashboard
    can show it. Silent parroting ("سمعتك، قلت: ...") was the 26 Nov
    complaint; a mock reply must always be visible as a mock reply.
    """
    module_path = (os.environ.get("RAMALAH_BRAIN_MODULE")
                   or os.environ.get("ZAKY_BRAIN_MODULE")  # legacy name kept as fallback
                   or os.environ.get("JARVIS_BRAIN_MODULE"))
    _BRAIN_STATE["module"] = module_path
    if module_path:
        try:
            import importlib

            mod = importlib.import_module(module_path)
            fn = getattr(mod, "respond", None) or getattr(mod, "chat", None)
            if callable(fn):
                try:
                    reply = str(fn(text, lang))
                    _BRAIN_STATE["mode"] = "real"
                    _write_loop_status()
                    return reply
                except TypeError:
                    reply = str(fn(text))
                    _BRAIN_STATE["mode"] = "real"
                    _write_loop_status()
                    return reply
        except Exception as exc:  # brain must never kill the voice loop
            _BRAIN_STATE["mode"] = "mock"
            _BRAIN_STATE["fallback_count"] += 1
            _BRAIN_STATE["last_fallback_at"] = datetime.now().isoformat(timespec="seconds")
            _log_brain_event(f"BRAIN FAILURE module={module_path} error={exc!r} — mock echo reply")
            _write_loop_status()
            print(f"[brain] WARNING: {module_path} failed ({exc}); "
                  "MOCK ECHO reply (parrot mode) — brain unreachable.",
                  file=sys.stderr)
    else:
        _BRAIN_STATE["mode"] = "mock"
        _BRAIN_STATE["fallback_count"] += 1
        _BRAIN_STATE["last_fallback_at"] = datetime.now().isoformat(timespec="seconds")
        _log_brain_event("BRAIN MISSING no brain module configured — mock echo reply")
        _write_loop_status()
        print("[brain] WARNING: no brain module configured — MOCK ECHO reply "
              "(parrot mode). Run voice/zaky-voice.bat or set "
              "RAMALAH_BRAIN_MODULE=zaky_brain_voice.", file=sys.stderr)
    return _mock_respond(text, lang)


# ---------------------------------------------------------------- audio decode
def decode_audio_16k(path: str | Path) -> "object":
    """Decode any audio file to 16 kHz mono float32 numpy array.

    Uses ffmpeg (present on the laptop + this VM). This deliberately avoids
    faster-whisper's built-in PyAV decode: faster-whisper 1.2.1 + av 19
    are incompatible (TypeError: metadata_errors kwarg), so passing a
    numpy array is the reliable path on both Windows and Linux.
    """
    import numpy as np

    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path),
         "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
        stderr=subprocess.STDOUT,
    )
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def wav_duration(path: str | Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / wf.getframerate()


# ---------------------------------------------------------------- STT
class Transcriber:
    """faster-whisper wrapper. Model is loaded lazily, once."""

    def __init__(self, model: str = "base", compute_type: str = "int8"):
        self.model_spec = model
        self.compute_type = compute_type
        self._model = None

    def _resolve(self) -> str:
        spec = self.model_spec
        p = Path(os.path.expanduser(spec))
        if p.exists():
            return str(p)
        shared = SHARED_MODELS_DIR / f"whisper-{spec}"
        if shared.exists():
            return str(shared)
        return spec  # bare name -> faster-whisper downloads Systran/faster-whisper-<name>

    def load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            t0 = time.time()
            self._model = WhisperModel(
                self._resolve(), device="cpu", compute_type=self.compute_type
            )
            print(f"[stt] model '{self.model_spec}' loaded in {time.time()-t0:.1f}s")
        return self._model

    def transcribe(self, audio_path: str | Path, language: str | None = None):
        """Return (text, detected_lang, lang_probability)."""
        model = self.load()
        audio = decode_audio_16k(audio_path)
        t0 = time.time()
        segments, info = model.transcribe(
            audio, language=language, beam_size=1, vad_filter=False
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        dt = time.time() - t0
        lang = info.language or language or "en"
        print(f"[stt] ({dt:.1f}s) lang={lang} "
              f"prob={info.language_probability:.2f}: {text!r}")
        return text, lang, info.language_probability


# ---------------------------------------------------------------- TTS
class Synthesizer:
    """Piper TTS wrapper. Voices are loaded lazily, once per language."""

    def __init__(self, voice_ar: str | Path | None = None,
                 voice_en: str | Path | None = None):
        self.voice_ar = Path(voice_ar or DEFAULT_VOICE_AR)
        self.voice_en = Path(voice_en or DEFAULT_VOICE_EN)
        self._voices: dict[str, object] = {}

    def _load(self, lang: str):
        if lang in self._voices:
            return self._voices[lang]
        from piper import PiperVoice

        model = self.voice_ar if lang == "ar" else self.voice_en
        if not model.exists():
            raise FileNotFoundError(
                f"Piper voice not found: {model}\n"
                "Download it — see README.md 'Piper voices' (one command per voice)."
            )
        voice = PiperVoice.load(str(model))
        self._voices[lang] = voice
        print(f"[tts] loaded {lang} voice: {model.name}")
        return voice

    @staticmethod
    def detect_reply_lang(text: str, stt_lang: str = "en") -> str:
        """Arabic if the reply contains Arabic script, else the STT language."""
        return "ar" if ARABIC_RE.search(text) else stt_lang

    def synthesize(self, text: str, out_path: str | Path,
                   lang: str = "en") -> Path:
        """Synthesise text to a 16-bit mono wav file. Returns the path."""
        voice = self._load(lang)
        out_path = Path(out_path)
        t0 = time.time()
        with wave.open(str(out_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(voice.config.sample_rate)
            for chunk in voice.synthesize(text):
                wf.writeframes(chunk.audio_int16_bytes)
        dur = wav_duration(out_path)
        print(f"[tts] ({time.time()-t0:.1f}s) {lang} -> {out_path} "
              f"({dur:.1f}s, {out_path.stat().st_size/1024:.0f} KB)")
        return out_path


# ---------------------------------------------------------------- playback
def _pick_speaker_device(sd):
    """Choose REAL speakers/headphones for playback, never the virtual cable.

    Mirrors _pick_mic_device: Karim's laptop keeps CABLE Input as the
    Windows default playback device so Phone Link calls work (Ramalah's
    voice reaches the caller through the cable). play_wav must therefore
    NOT use the default output — the reply would play into the silent
    cable and Karim would hear nothing.
    Priority: env ZAKY_SPEAKER_DEVICE (substring of the device name, or
    an index number) > first output device whose name says
    Speakers/Headphones (a real output, no CABLE) > first output device
    that is neither the VB-Cable nor a Windows mapper alias (Sound
    Mapper / Primary Sound Driver map to the default device, which is
    CABLE Input here) > None (sounddevice default).
    """
    try:
        devices = sd.query_devices()
    except Exception:
        return None
    outputs = [
        (i, dev)
        for i, dev in enumerate(devices)
        if dev.get("max_output_channels", 0) > 0
    ]
    want = os.environ.get("ZAKY_SPEAKER_DEVICE", "").strip()
    if want:
        if want.isdigit():
            try:
                idx = int(want)
                if 0 <= idx < len(devices) and devices[idx].get("max_output_channels", 0) > 0:
                    return idx
            except Exception:
                pass
        low = want.lower()
        for i, dev in outputs:
            if low in str(dev.get("name", "")).lower():
                return i
        print(f"[play] ZAKY_SPEAKER_DEVICE={want!r} not found, auto-picking…")
    for i, dev in outputs:
        name = str(dev.get("name", "")).upper()
        if "CABLE" in name:
            continue
        if "SPEAKER" in name or "HEADPHONE" in name:
            return i
    for i, dev in outputs:
        name = str(dev.get("name", "")).upper()
        if "CABLE" in name or "SOUND MAPPER" in name or "PRIMARY SOUND" in name:
            continue
        return i
    return None


def _output_volume() -> float:
    """Playback gain from voice.json (0.0–1.5, default 1.0 = full, clearly
    audible). Set from the dashboard slider (/api/voice) — restart the
    loop to apply, like the other voice.json settings."""
    try:
        return max(0.0, min(1.5, float(SETTINGS.get("volume", 1.0) or 1.0)))
    except (TypeError, ValueError):
        return 1.0


def play_wav(path: str | Path) -> bool:
    """Play a wav via sounddevice if available. Returns True if played.

    Output goes to a real speaker/headphone device (see
    _pick_speaker_device), never the Windows default output — on Karim's
    laptop the default is CABLE Input for Phone Link calls.
    Volume (voice.json "volume", dashboard slider) is applied as a gain
    here, so the reply is actually audible at the level Karim chose.
    """
    try:
        import sounddevice as sd
    except Exception as exc:
        print(f"[play] sounddevice unavailable ({exc}); wav saved at {path}")
        return False
    try:
        import numpy as np

        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
            audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        vol = _output_volume()
        if vol != 1.0:
            audio = np.clip(audio * vol, -1.0, 1.0)
            print(f"[play] volume gain {vol:.2f}")
        speaker = _pick_speaker_device(sd)
        try:
            out_name = sd.query_devices(speaker)["name"] if speaker is not None else "default"
        except Exception:
            out_name = "default"
        print(f"[play] using output: {out_name}")
        # Echo gate (v3b Part B #7): flag own TTS so the mic input is gated
        # while Ramalah speaks — its own voice must never feed back in.
        TTS_PLAYING.set()
        try:
            sd.play(audio, rate, device=speaker)
            sd.wait()
        finally:
            TTS_PLAYING.clear()
        print(f"[play] played {path}")
        return True
    except Exception as exc:
        print(f"[play] failed ({exc}); wav saved at {path}")
        return False


def play_wav_interruptible(path: str | Path, *,
                           vad_threshold: float | None = None,
                           mic_device=None) -> str:
    """Play a wav, but let Karim interrupt mid-sentence (barge-in, v3 #9).

    Plays without blocking, then watches the mic in short slices: sustained
    speech energy above a HIGH threshold (1.5x the VAD floor, held 0.4 s)
    stops playback and returns "interrupted". Returns "played" when the
    reply finishes, "failed" when playback is unavailable.

    Honest limit: with loudspeakers the mic also hears Ramalah's own voice, so
    barge-in is most reliable with headphones or a mic far from the
    speakers. The high threshold + 0.4 s hold is what keeps ordinary echo
    from cutting Ramalah off mid-word.
    """
    try:
        import sounddevice as sd
    except Exception as exc:
        print(f"[play] sounddevice unavailable ({exc}); falling back to plain play")
        return "played" if play_wav(path) else "failed"
    try:
        import numpy as np

        with wave.open(str(path), "rb") as wf:
            rate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
            audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        vol = _output_volume()
        if vol != 1.0:
            audio = np.clip(audio * vol, -1.0, 1.0)
            print(f"[play] volume gain {vol:.2f}")
        duration = len(audio) / rate if rate else 0.0
        speaker = _pick_speaker_device(sd)
        gate = VadGate(threshold=(vad_threshold if vad_threshold is not None
                                  else SETTINGS["vad"]["threshold"]))
        barge_floor = gate.rms_floor * 1.5
        TTS_PLAYING.set()
        try:
            sd.play(audio, rate, device=speaker)
            try:
                mic = mic_device if mic_device is not None else _pick_mic_device(sd)
                chunk = int(16000 * 0.1)
                loud_chunks = 0
                elapsed = 0.0
                with sd.InputStream(samplerate=16000, channels=1, dtype="int16",
                                   blocksize=chunk, device=mic) as stream:
                    while elapsed < duration:
                        data, _ = stream.read(chunk)
                        mono = data.reshape(-1)
                        rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2))) if len(mono) else 0.0
                        if rms > barge_floor:
                            loud_chunks += 1
                            if loud_chunks >= 4:  # 0.4 s of loud speech
                                sd.stop()
                                print("[barge-in] Karim interrupted — TTS stopped, mic re-opened")
                                return "interrupted"
                        else:
                            loud_chunks = 0
                        elapsed += 0.1
                        time.sleep(0.01)
            except Exception:
                sd.wait()  # mic unavailable: just finish playing
            else:
                sd.wait()
        finally:
            TTS_PLAYING.clear()
        print(f"[play] played {path}")
        return "played"
    except Exception as exc:
        print(f"[play] interrupted playback failed ({exc}); wav saved at {path}")
        return "failed"


# ---------------------------------------------------------------- mic capture
def _pick_mic_device(sd):
    """Choose a REAL microphone for the voice loop, never the virtual cable.

    Karim's laptop keeps CABLE Output as the Windows default recording
    device so Phone Link calls work (Ramalah's voice reaches the caller
    through the cable). The voice loop must therefore NOT use the
    default input — it would hear only silence from the cable.
    Priority: env ZAKY_MIC_DEVICE (substring of the device name, or an
    index number) > first input device whose name says Microphone/Array
    (a real mic) > first input device that is neither the VB-Cable nor
    a Windows mapper alias (Sound Mapper / Primary Sound Capture map to
    the default device, which is CABLE Output here — hearing them means
    hearing the cable's silence) > None (sounddevice default).
    """
    try:
        devices = sd.query_devices()
    except Exception:
        return None
    inputs = [
        (i, dev)
        for i, dev in enumerate(devices)
        if dev.get("max_input_channels", 0) > 0
    ]
    want = os.environ.get("ZAKY_MIC_DEVICE", "").strip()
    if want:
        if want.isdigit():
            try:
                idx = int(want)
                if 0 <= idx < len(devices) and devices[idx].get("max_input_channels", 0) > 0:
                    return idx
            except Exception:
                pass
        low = want.lower()
        for i, dev in inputs:
            if low in str(dev.get("name", "")).lower():
                return i
        print(f"[mic] ZAKY_MIC_DEVICE={want!r} not found, auto-picking…")
    for i, dev in inputs:
        name = str(dev.get("name", "")).upper()
        if "CABLE" in name:
            continue
        if "MICROPHONE" in name or "ARRAY" in name or "MIC " in name:
            return i
    for i, dev in inputs:
        name = str(dev.get("name", "")).upper()
        if "CABLE" in name or "SOUND MAPPER" in name or "PRIMARY SOUND" in name:
            continue
        return i
    return None


def record_utterance(max_seconds: float = 20.0, silence_seconds: float = 1.5,
                     sample_rate: int = 16000,
                     vad_threshold: float | None = None,
                     min_speech_s: float | None = None) -> Path | None:
    """Record from a real mic until ~silence_seconds of quiet.

    VAD-gated (v3b Part B #2): speech must cross the configured VAD
    threshold AND last >= min_speech_s (default 0.8 s) — TV mumbles, clatter
    and half-words never open a turn. The mic is also gated while Ramalah's own
    TTS is playing (echo gate, v3b Part B #7): returns None immediately.
    Returns a temp wav path, or None if sounddevice / a mic is unavailable,
    if only silence/noise was heard, or if the echo gate is closed.
    Windows: sounddevice's pip wheel bundles PortAudio. Linux: needs
    system libportaudio2 installed. The input device is picked by
    _pick_mic_device (real mic, never the VB-Cable) so the Windows default
    recording device can stay CABLE Output for Phone Link calls.
    """
    gate = VoiceGate(SETTINGS)
    if not gate.mic_allowed():
        print("[mic] echo gate closed — Ramalah is speaking, mic gated")
        return None
    vad = VadGate(threshold=(vad_threshold if vad_threshold is not None
                             else SETTINGS["vad"]["threshold"]),
                  min_speech_s=(min_speech_s if min_speech_s is not None
                                else SETTINGS["vad"]["min_speech_s"]))
    try:
        import sounddevice as sd
    except Exception as exc:
        print(f"[mic] sounddevice unavailable: {exc}", file=sys.stderr)
        return None
    import numpy as np

    mic_device = _pick_mic_device(sd)
    try:
        dev_name = sd.query_devices(mic_device)["name"] if mic_device is not None else "default"
    except Exception:
        dev_name = "default"
    print(f"[mic] using input: {dev_name}")
    print("[mic] listening… speak now (Ctrl+C to stop the loop)")
    chunk = int(sample_rate * 0.1)  # 100 ms chunks
    frames: list[np.ndarray] = []
    rms_chunks: list[float] = []
    silent_chunks = 0
    heard_speech = False
    need_silence = int(silence_seconds * 10)
    max_chunks = int(max_seconds * 10)
    try:
        with sd.InputStream(samplerate=sample_rate, channels=1,
                            dtype="int16", blocksize=chunk,
                            device=mic_device) as stream:
            for _ in range(max_chunks):
                data, _ = stream.read(chunk)
                mono = data.reshape(-1)
                frames.append(mono.copy())
                rms = float(np.sqrt(np.mean(mono.astype(np.float32) ** 2))) if len(mono) else 0.0
                rms_chunks.append(rms)
                if vad.is_speech_rms(rms):  # VAD threshold, not the old fixed 500
                    heard_speech = True
                    silent_chunks = 0
                elif heard_speech:
                    silent_chunks += 1
                    if silent_chunks >= need_silence:
                        break
    except Exception as exc:
        print(f"[mic] recording failed: {exc}", file=sys.stderr)
        return None
    if not heard_speech:
        return None
    if not vad.utterance_accepted(rms_chunks):
        print(f"[mic] speech too short "
              f"({vad.speech_seconds(rms_chunks):.1f}s < {vad.min_speech_s:.1f}s) — ignored as noise")
        return None
    out = HERE / "_mic_utterance.wav"
    audio = np.concatenate(frames)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio.tobytes())
    return out


# ---------------------------------------------------------------- one turn
def run_turn(stt: Transcriber, tts: Synthesizer | None,
             audio_path: str | Path, out_path: str | Path | None,
             language: str | None = None, play: bool = True,
             barge_in: bool = False) -> dict:
    """One full loop: transcribe -> respond -> (speak). Returns the turn dict."""
    text, lang, prob = stt.transcribe(audio_path, language=language)
    if not text:
        print("[loop] no speech detected.")
        return {"text": "", "lang": lang, "reply": "", "reply_wav": None}
    reply = respond(text, lang)
    print(f"[brain] reply ({lang}): {reply!r}")
    reply_wav = None
    if tts is not None:
        reply_lang = Synthesizer.detect_reply_lang(reply, lang)
        dest = Path(out_path) if out_path else HERE / "reply.wav"
        reply_wav = str(tts.synthesize(reply, dest, lang=reply_lang))
        if play:
            if barge_in:
                play_wav_interruptible(reply_wav)
            else:
                play_wav(reply_wav)
    _write_loop_status()
    return {"text": text, "lang": lang, "lang_prob": prob,
            "reply": reply, "reply_wav": reply_wav}


# ---------------------------------------------------------------- status helper
def voice_status_dict(gate: VoiceGate | None = None) -> dict:
    """JSON status for --status / the dashboard / the voice_status tool."""
    gate = gate or VoiceGate(SETTINGS)
    s = SETTINGS
    try:
        from speaker_id import speaker_status
        spk = speaker_status()
    except Exception:
        spk = {"enrolled": False, "method": "unavailable"}
    try:
        from clone import clone_status
        clo = clone_status()
    except Exception:
        clo = {"engine_config": s.get("engine", "piper"), "active_engine": "piper"}
    # Batch C2 backends (all guarded — missing libs report unavailable).
    try:
        from wakeword import model_status as _wake_status
        wake = _wake_status(SETTINGS)
    except Exception:
        wake = {"method": "whisper-window", "model_exists": False}
    try:
        from silero_vad import silero_status as _silero_status
        sil = _silero_status(float((s.get("vad", {}) or {}).get("silero", {}).get("threshold", 0.5)))
    except Exception:
        sil = {"backend": "silero", "available": False}
    try:
        from sherpa_fallback import sherpa_status as _sherpa_status
        she = _sherpa_status()
    except Exception:
        she = {"backend": "sherpa-onnx", "installed": False}
    try:
        from voicebox import voicebox_status as _vb_status
        vbx = _vb_status()
    except Exception:
        vbx = {"backend": "voicebox", "available": False}
    try:
        from pipecat_pipeline import check_pipeline as _pipe_check
        _pc = _pipe_check()
        pipe = {"pipecat_installed": _pc["pipecat_installed"],
                "mode": _pc["mode"]}
    except Exception:
        pipe = {"pipecat_installed": False, "mode": "sequential-fallback"}
    brain_module = (os.environ.get("RAMALAH_BRAIN_MODULE")
                    or os.environ.get("ZAKY_BRAIN_MODULE")
                    or os.environ.get("JARVIS_BRAIN_MODULE"))
    brain = {"module": brain_module,
             "mode": "real" if brain_module else "mock",
             "note": ("real brain connected" if brain_module
                      else "MOCK ECHO — no brain module configured; "
                           "replies parrot the user. Set "
                           "RAMALAH_BRAIN_MODULE=zaky_brain_voice "
                           "or run voice/zaky-voice.bat."),
             "fallback_count": _BRAIN_STATE["fallback_count"],
             "last_fallback_at": _BRAIN_STATE["last_fallback_at"]}
    # Prefer the running loop's own status file (fallback counts from the
    # live process, not this --status process's fresh state).
    try:
        _ls = json.loads(_LOOP_STATUS.read_text(encoding="utf-8"))
        brain["fallback_count"] = _ls.get("fallback_count", brain["fallback_count"])
        brain["last_fallback_at"] = _ls.get("last_fallback_at")
        if (_ls.get("brain") or {}).get("mode") == "mock":
            brain["mode"] = "mock"
    except (OSError, ValueError):
        pass
    return {
        "muted": gate.is_muted(),
        "volume": _output_volume(),
        "brain": brain,
        "quiet_hours": gate.is_quiet_hours(),
        "quiet_hours_config": s.get("quiet_hours", {}),
        "push_to_talk": {"enabled": bool(s.get("push_to_talk", {}).get("enabled", False)),
                         "active": gate.ptt_active()},
        "wake_word": {"enabled": bool(s.get("wake_word", {}).get("enabled", True)),
                      "phrases": list(s.get("wake_word", {}).get("phrases", [])),
                      "model": wake},
        "vad": dict(s.get("vad", {}), backend=sil.get("available") and "silero" or "energy",
                    silero=sil),
        "timeout_s": s.get("timeout_s", 30),
        "echo_gate": {"enabled": bool(s.get("echo_gate", {}).get("enabled", True)),
                      "tts_playing": gate.tts_playing()},
        "speaker_id": spk,
        "voice_engine": clo,
        "sherpa_fallback": she,
        "voicebox": vbx,
        "pipecat": pipe,
        "combined_rule": ("speak only on wake word + Karim's voice + outside quiet "
                          "hours + not while speaking; push-to-talk overrides"),
    }


# ---------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah voice loop (free/local: faster-whisper + Piper)")
    ap.add_argument("--file", help="transcribe this audio file instead of the mic")
    ap.add_argument("--model", default="base",
                    help="whisper model: tiny|base|small|medium or a local path (default: base)")
    ap.add_argument("--lang", default=None, choices=["ar", "en"],
                    help="force STT language; default is auto-detect ar/en")
    ap.add_argument("--voice-ar", default=str(CONFIG_VOICE_AR), help="Piper Arabic .onnx voice")
    ap.add_argument("--voice-en", default=str(CONFIG_VOICE_EN), help="Piper English .onnx voice")
    ap.add_argument("--out", default=None, help="where to write the reply wav (default: reply.wav)")
    ap.add_argument("--no-tts", action="store_true", help="transcribe + respond, skip speech synthesis")
    ap.add_argument("--no-play", action="store_true", help="write reply wav but don't play it")
    ap.add_argument("--loop", action="store_true", help="live mic loop until Ctrl+C")
    ap.add_argument("--max-seconds", type=float, default=20.0, help="max mic recording per turn")
    ap.add_argument("--test", action="store_true",
                    help="no-mic smoke test: transcribe both bundled samples, synthesise a reply")
    ap.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    ap.add_argument("--push-to-talk", action="store_true",
                    help="push-to-talk mode: only listen while the PTT key / orb mic button is held")
    ap.add_argument("--no-wake-word", action="store_true",
                    help="disable the wake word (old always-listening behaviour; NOT recommended)")
    ap.add_argument("--mute", action="store_true", help="mute the voice loop and exit")
    ap.add_argument("--unmute", action="store_true", help="unmute the voice loop and exit")
    ap.add_argument("--status", action="store_true", help="print voice-gate status as JSON and exit")
    args = ap.parse_args(argv)

    print(f"[ramalah-voice] Python {platform.python_version()} on "
          f"{platform.system()} {platform.release()}")

    if not (os.environ.get("RAMALAH_BRAIN_MODULE")
            or os.environ.get("ZAKY_BRAIN_MODULE")
            or os.environ.get("JARVIS_BRAIN_MODULE")):
        print("[ramalah-voice] WARNING: no brain module configured — the loop "
              "will answer with MOCK ECHO replies (parrot mode). Run "
              "voice/zaky-voice.bat or set "
              "RAMALAH_BRAIN_MODULE=zaky_brain_voice for the real brain.")

    if args.list_devices:
        import sounddevice as sd
        print(sd.query_devices())
        return 0

    gate = VoiceGate(SETTINGS)
    if args.mute:
        print(f"muted={gate.set_muted(True)}")
        return 0
    if args.unmute:
        print(f"muted={gate.set_muted(False)}")
        return 0
    if args.status:
        print(json.dumps(voice_status_dict(gate), ensure_ascii=False, indent=2))
        return 0

    stt = Transcriber(model=args.model)
    tts = None if args.no_tts else Synthesizer(args.voice_ar, args.voice_en)

    if args.test:
        for sample in (SAMPLES_DIR / "en_hello_karim.wav",
                       SAMPLES_DIR / "ar_hello_karim.wav"):
            if not sample.exists():
                print(f"[test] missing sample: {sample}", file=sys.stderr)
                continue
            print(f"--- {sample.name} ---")
            run_turn(stt, tts, sample,
                     HERE / f"reply_{sample.stem}.wav",
                     language=args.lang, play=not args.no_play)
        print("[test] done. Reply wavs are next to this script.")
        return 0

    if args.file:
        run_turn(stt, tts, args.file, args.out,
                 language=args.lang, play=not args.no_play)
        return 0

    if args.loop:
        # Single-instance guard (v4): the 27 Nov laptop diagnosis found
        # TWO voice loops at once (venv python + system Python312, same
        # file, same start time) — a second --loop now exits and reports
        # the holder PID instead of talking over the first one.
        from brain.single_instance import SingleInstance
        _guard = SingleInstance("ramalah-voice-loop.lock")
        if not _guard.acquire():
            print(f"[ramalah-voice] already running (PID {_guard.holder_pid()}) — "
                  "not starting a second loop.")
            return 0
        print("[loop] live mic mode (gated) — Ctrl+C to stop.")
        print("[loop] combined rule: wake word + Karim's voice + outside quiet "
              "hours + not while speaking; push-to-talk overrides.")
        ptt_mode = bool(args.push_to_talk or SETTINGS["push_to_talk"]["enabled"])
        wake_enabled = bool((not args.no_wake_word)
                            and SETTINGS["wake_word"]["enabled"])
        start_mute_hotkey(gate)
        if ptt_mode:
            start_ptt_listener()
        # Speaker check is best-effort: no enrollment -> allow (never block
        # Karim); enrolled + enforce -> strangers are refused.
        try:
            from speaker_id import SpeakerVerifier
            verifier = SpeakerVerifier()
        except Exception:
            verifier = None
        state = "passive"  # passive (wake word only) <-> active (conversation)
        last_speech = 0.0
        wake_listener = None
        if wake_enabled:
            try:
                from wakeword import WakeWordListener
                wake_listener = WakeWordListener(settings=SETTINGS, transcriber=stt)
            except Exception as exc:
                print(f"[wake] wake-word listener unavailable ({exc}); "
                      "falling back to wake-word-in-text check")
        try:
            while True:
                if gate.is_muted() and not gate.ptt_active():
                    print("[loop] muted — waiting (hotkey / dashboard / --unmute)…")
                    time.sleep(2)
                    continue
                if ptt_mode and not gate.ptt_active():
                    time.sleep(0.2)
                    continue
                if state == "passive" and wake_enabled and not gate.ptt_active():
                    if gate.is_quiet_hours():
                        print("[loop] quiet hours — passive listening (wake word only)…")
                    heard = False
                    wake_wav = None
                    if wake_listener is not None:
                        heard, wake_wav = wake_listener.listen_once()
                    if not heard:
                        # Fallback: record one energy-gated utterance and look
                        # for the wake word in its transcription.
                        wav0 = record_utterance(max_seconds=6.0)
                        if wav0 is not None:
                            try:
                                text0, _l, _p = stt.transcribe(wav0, language=args.lang)
                            except Exception:
                                text0 = ""
                            from wakeword import contains_wake_word
                            heard, _m = contains_wake_word(
                                text0, SETTINGS["wake_word"]["phrases"])
                            wake_wav = wav0 if heard else None
                    if not heard:
                        continue
                    print("[wake] wake word heard — conversation open")
                    if verifier is not None and wake_wav is not None:
                        ok, score, method = verifier.check(wake_wav)
                        if not ok:
                            print(f"[speaker] not Karim ({method}, score={score}) "
                                  "— ignoring")
                            continue
                    state = "active"
                    last_speech = time.time()
                    continue
                wav = record_utterance(max_seconds=args.max_seconds)
                if wav is None:
                    if state == "active" and gate.conversation_timed_out(last_speech):
                        print("[loop] 30 s with no speech — back to passive listening")
                        state = "passive"
                    else:
                        print("[loop] (silence / noise — listening again…)")
                    continue
                if state == "active" and verifier is not None:
                    ok, score, method = verifier.check(wav)
                    if not ok:
                        print(f"[speaker] not Karim ({method}, score={score}) — ignoring")
                        continue
                last_speech = time.time()
                run_turn(stt, tts, wav, args.out,
                         language=args.lang, play=not args.no_play,
                         barge_in=True)
                if state == "active" and gate.conversation_timed_out(last_speech):
                    state = "passive"
        except KeyboardInterrupt:
            print("\n[loop] stopped.")
            _guard.release()
        return 0

    ap.print_help()
    print("\nTip: start with  python voice_loop.py --test   (no mic needed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
