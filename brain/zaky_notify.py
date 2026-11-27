#!/usr/bin/env python3
"""zaky_notify.py — shared notify helper for Ramalah (Morning Brief + Alerts).

Two functions, both NEVER raise and NEVER crash the caller:

    send_telegram(text) -> bool   instant Telegram message to Karim
    speak(text)         -> bool   spoken announcement on the laptop speakers

Free / local only. Stdlib + already-installed deps (piper-tts, sounddevice
— both from voice/requirements.txt). No payments, no new accounts, no
secrets in code or logs: the Telegram bot token is read at runtime from
%LOCALAPPDATA%\\hermes\\.env and is never printed.

TTS follows calls/call_agent.py exactly (same synthesize approach):
  * voice: ZAKY_PIPER_VOICE env var, else voice/voice.json "ar" entry,
    else voice/voices/ar_JO-kareem-medium.onnx
  * the wav header is written with Piper's TRUE sample rate (22050 Hz for
    Kareem) — writing 16000 Hz there made playback ~27% slow and the
    voice sounded deep/thick (see call_agent.py).
  * playback: winsound (Windows stdlib) first, sounddevice fallback.
    If Piper / the voice file / playback are all unavailable, log to
    stderr and return False — never raise.

Importable from any script running under jarvis\\.venv\\Scripts\\python.exe
with cwd = jarvis root (or any cwd): all paths are resolved relative to
this file, not the cwd.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
import wave
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths (resolved from this file: brain/ is one level below the jarvis root)
# ---------------------------------------------------------------------------
_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent
_VOICES_DIR = _JARVIS_ROOT / "voice" / "voices"
_VOICE_JSON = _JARVIS_ROOT / "voice" / "voice.json"
_DEFAULT_VOICE = _VOICES_DIR / "ar_JO-kareem-medium.onnx"

# Karim's Telegram chat (his own user id — a number, not a secret).
TELEGRAM_CHAT_ID = "1765109376"
_TELEGRAM_API = "https://api.telegram.org"

_piper_voice = None  # cached PiperVoice instance, loaded lazily


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------
def _read_bot_token() -> str:
    """Read TELEGRAM_BOT_TOKEN from %LOCALAPPDATA%\\hermes\\.env.

    Parses KEY=VALUE lines (quotes stripped). The token is NEVER printed
    or logged. Returns "" when the file / key is missing.
    """
    candidates: list[Path] = []
    # Test/override hook (no secret here — just a path): lets the VM or a
    # test point at a scratch .env instead of the real one.
    override = os.environ.get("ZAKY_HERMES_ENV", "").strip()
    if override:
        candidates.append(Path(override))
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        candidates.append(Path(local_appdata) / "hermes" / ".env")
    # Windows fallback when LOCALAPPDATA is unset in the process env.
    home = Path.home()
    candidates.append(home / "AppData" / "Local" / "hermes" / ".env")
    for path in candidates:
        try:
            if not path.is_file():
                continue
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                if key.strip() == "TELEGRAM_BOT_TOKEN":
                    value = value.strip().strip('"').strip("'")
                    if value:
                        return value
                    return ""
        except Exception as exc:  # noqa: BLE001 — token read must never crash
            print(f"[notify] could not read {path}: {exc}", file=sys.stderr)
            return ""
    return ""


def send_telegram(text: str) -> bool:
    """Send `text` to Karim via the Telegram bot. Returns True on success.

    Never raises: missing token / network failure / API error all log to
    stderr and return False.
    """
    if not text or not str(text).strip():
        print("[notify] send_telegram: empty text, nothing sent.",
              file=sys.stderr)
        return False
    token = _read_bot_token()
    if not token:
        print("[notify] send_telegram: no TELEGRAM_BOT_TOKEN in "
              "%LOCALAPPDATA%\\hermes\\.env — Telegram skipped.",
              file=sys.stderr)
        return False
    try:
        payload = json.dumps(
            {"chat_id": TELEGRAM_CHAT_ID, "text": str(text)},
            ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{_TELEGRAM_API}/bot{token}/sendMessage",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            try:
                ok = bool(json.loads(body).get("ok"))
            except ValueError:
                ok = resp.status == 200
            if not ok:
                print(f"[notify] send_telegram: Telegram API error: "
                      f"HTTP {resp.status}", file=sys.stderr)
            return ok
    except (urllib.error.URLError, urllib.error.HTTPError,
            OSError, ValueError) as exc:
        print(f"[notify] send_telegram failed: {exc}", file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
# Speech (Piper TTS — same approach as calls/call_agent.py)
# ---------------------------------------------------------------------------
def _resolve_voice_path() -> Path:
    """Piper Arabic voice .onnx: env var, else voice.json, else default."""
    env_voice = os.environ.get("ZAKY_PIPER_VOICE", "").strip()
    if env_voice:
        return Path(env_voice)
    try:
        cfg = json.loads(_VOICE_JSON.read_text(encoding="utf-8"))
        name = str((cfg or {}).get("ar") or "").strip()
        if name:
            cand = _VOICES_DIR / (name if name.endswith(".onnx")
                                  else name + ".onnx")
            if cand.exists():
                return cand
    except Exception:
        pass
    return _DEFAULT_VOICE


def _synthesize(text: str, out_path: str) -> str | None:
    """Synthesise `text` to a wav at `out_path` with Piper.

    Mirrors calls/call_agent.py synthesize(): the wav header carries
    Piper's true sample rate (22050 Hz for Kareem), NOT 16000 — the old
    16000 Hz header made playback run ~27% slow. Returns the path, or
    None when Piper / the voice is unavailable. Never raises.
    """
    global _piper_voice
    voice_path = _resolve_voice_path()
    if not voice_path.exists():
        print(f"[notify] speak: Piper voice not found: {voice_path}",
              file=sys.stderr)
        return None
    try:
        from piper import PiperVoice
    except ImportError:
        print("[notify] speak: piper-tts not installed.", file=sys.stderr)
        return None
    try:
        if _piper_voice is None:
            _piper_voice = PiperVoice.load(str(voice_path))
        voice_rate = getattr(_piper_voice.config, "sample_rate", 22050)
        with wave.open(out_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(voice_rate)
            for chunk in _piper_voice.synthesize(text):
                wf.writeframes(chunk.audio_int16_bytes)
        return out_path
    except Exception as exc:  # noqa: BLE001 — TTS must never crash the caller
        print(f"[notify] speak: Piper failed ({exc})", file=sys.stderr)
        return None


def _play_wav(path: str) -> bool:
    """Play a wav on the default audio device. Returns True if played.

    Windows: winsound (stdlib) plays the wav as-is at its own sample
    rate, so the 22050 Hz Piper wav sounds correct. Fallback:
    sounddevice (already-installed dep) when winsound is unavailable.
    Never raises.
    """
    if os.name == "nt":
        try:
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME)
            return True
        except Exception as exc:  # noqa: BLE001 — try the next player
            print(f"[notify] speak: winsound failed ({exc})",
                  file=sys.stderr)
    try:
        import sounddevice as sd
        import numpy as np
        with wave.open(path, "rb") as wf:
            rate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        sd.play(audio, rate)
        sd.wait()
        return True
    except Exception as exc:  # noqa: BLE001 — no player available
        print(f"[notify] speak: playback failed ({exc})", file=sys.stderr)
        return False


def speak(text: str) -> bool:
    """Speak `text` aloud on the laptop speakers. Returns True if played.

    Synthesises with Piper (same voice/rate handling as
    calls/call_agent.py) and plays the wav via the default audio device.
    If Piper / the voice / playback is unavailable, logs to stderr and
    returns False — NEVER raises, NEVER crashes the caller.
    """
    if not text or not str(text).strip():
        print("[notify] speak: empty text, nothing spoken.", file=sys.stderr)
        return False
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp_path = tmp.name
    tmp.close()
    try:
        wav = _synthesize(str(text), tmp_path)
        if wav is None:
            return False
        return _play_wav(wav)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
