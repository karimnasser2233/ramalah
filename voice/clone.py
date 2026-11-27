#!/usr/bin/env python3
"""Ramalah — own voice (v3 #10, #153): local free voice cloning, Coqui XTTS-v2.

Goal: Ramalah speaks Egyptian dialect in Karim's own voice, cloned locally
from a short recording — no cloud, no payment, no upload.

Pipeline (exact steps — see also voice/VOICE_PACKAGE.md):
  1. RECORD  — 1-3 minutes of Karim speaking Egyptian Arabic, quiet room,
     normal distance from the mic:
         python clone.py --record --seconds 120
     (or record on the phone and copy the wav here).
  2. ENROLL  — register the recording as the clone source:
         python clone.py --enroll karim-voice.wav
     This writes voice/clone_enrollment.json (metadata only: path, length,
     status "pending_approval"). No model is downloaded at this step.
  3. TEST    — synthesise a test sentence (XTTS if installed, else Piper):
         python clone.py --test "أهلاً كريم، أنا ذكي"
     The first XTTS run downloads the model (~1.8 GB, free, MPL 2.0) on the
     LAPTOP — never on this VM, never automatically.
  4. APPROVE — only Karim decides the clone is good enough:
         python clone.py --approve
     Until then the engine stays Piper (voice.json engine="piper" is the
     DEFAULT and the active engine until enrolled AND approved).

Engine rule (hard, Batch C2 #167): voice.json "engine" = piper | xtts |
voicebox. The active engine is resolved in this order:
  1. "voicebox" — config engine==voicebox AND a Voicebox profile is set
     AND Karim approved the cloned voice AND the Voicebox sidecar is
     reachable on localhost. (Voicebox is a separate desktop app.)
  2. "xtts" — config engine==xtts AND a clone is enrolled AND Karim
     approved it AND XTTS is installed.
  3. "piper" — the permanent fallback (Kareem Jordanian-MSA voice).
Anything missing at a step falls through to the next. Piper stays
the default.

Graceful fallback: XTTS absent -> Piper, cleanly, with a clear log line.
No model is ever downloaded by importing this module.
"""

from __future__ import annotations

import argparse
import json
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLONE_DIR = HERE / "cloned"
ENROLL_FILE = HERE / "clone_enrollment.json"
APPROVAL_FILE = HERE / "clone_approved.json"


def _load_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def is_xtts_available() -> bool:
    """True when Coqui XTTS-v2 is importable. Never downloads anything."""
    try:
        from TTS.api import TTS  # noqa: F401  (pip install TTS)
        return True
    except Exception:
        return False


def is_voicebox_available() -> bool:
    """True when the Voicebox sidecar answers on localhost (Batch C2 #167)."""
    try:
        from voicebox import is_voicebox_available as _vb
        return _vb()
    except Exception:
        return False


def voicebox_status() -> dict:
    """Voicebox sidecar state (profile, engines, reachability)."""
    try:
        from voicebox import voicebox_status as _vb_status
        return _vb_status()
    except Exception as exc:
        return {"backend": "voicebox", "available": False, "error": str(exc)}


def _config_engine() -> str:
    cfg = _load_json(HERE / "voice.json") or {}
    return str(cfg.get("engine", "piper")).strip().lower()


def clone_status() -> dict:
    """Full clone state for the dashboard / voice_status tool."""
    enrollment = _load_json(ENROLL_FILE)
    approval = _load_json(APPROVAL_FILE)
    config_engine = _config_engine()
    enrolled = bool(enrollment and Path(str(enrollment.get("audio_path", ""))).exists())
    approved = bool(approval and approval.get("approved") is True)
    xtts = is_xtts_available()
    vb = voicebox_status()
    vb_ready = bool(config_engine == "voicebox" and approved
                    and vb.get("available") and vb.get("profile"))
    active = ("voicebox" if vb_ready else
              "xtts" if (config_engine == "xtts" and enrolled and approved and xtts)
              else "piper")
    return {
        "engine_config": config_engine,
        "active_engine": active,
        "voicebox": vb,
        "voicebox_ready": vb_ready,
        "xtts_available": xtts,
        "enrolled": enrolled,
        "enrollment": enrollment,
        "approved": approved,
        "approval": approval,
        "note": ("Cloned voice active via Voicebox (Karim approved)."
                 if active == "voicebox" else
                 "Cloned voice active (Karim approved)."
                 if active == "xtts" else
                 "Piper is the active engine until a clone is enrolled AND "
                 "approved by Karim."),
    }


def resolve_engine() -> str:
    """'voicebox' | 'xtts' | 'piper', in that preference order (see header)."""
    return clone_status()["active_engine"]


def _voicebox_synthesize(text: str, lang: str, out_path: Path) -> Path | None:
    """Voicebox sidecar synthesis. Returns the wav or None (unreachable)."""
    from voicebox import get_voicebox
    return get_voicebox().synthesize(text, lang=lang, out_path=out_path)


def record_enrollment(seconds: int = 120, out_path: str | Path | None = None) -> Path:
    """Record Karim speaking (Egyptian Arabic) for cloning. Needs a mic."""
    try:
        import sounddevice as sd
        import numpy as np
    except Exception as exc:
        raise RuntimeError(f"recording needs sounddevice ({exc})")
    try:
        from voice_loop import _pick_mic_device
        mic = _pick_mic_device(sd)
    except Exception:
        mic = None
    out = Path(out_path) if out_path else (CLONE_DIR / "karim-voice.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    print(f"[clone] recording {seconds}s — speak Egyptian Arabic, normal voice…")
    data = sd.rec(int(seconds * 16000), samplerate=16000, channels=1,
                  dtype="int16", device=mic)
    sd.wait()
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(data.tobytes())
    print(f"[clone] saved {out} ({seconds}s)")
    return out


def enroll(audio_path: str | Path, name: str = "Karim") -> dict:
    """Register a recording as the clone source. Status: pending_approval."""
    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise FileNotFoundError(f"recording not found: {audio_path}")
    with wave.open(str(audio_path), "rb") as wf:
        duration = wf.getnframes() / wf.getframerate()
    if duration < 10:
        raise ValueError(f"recording too short ({duration:.0f}s) — record at least 30 s, "
                         "1-3 minutes is best")
    record = {"name": name, "audio_path": str(audio_path.resolve()),
              "duration_s": round(duration, 1), "language": "ar (Egyptian)",
              "engine": "xtts-v2", "status": "pending_approval",
              "enrolled_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    _save_json(ENROLL_FILE, record)
    print("[clone] enrolled — status pending_approval. "
          "Test it, then Karim approves with: python clone.py --approve")
    return record


def approve(by: str = "Karim") -> dict:
    """Karim approves the cloned voice. Only now may XTTS become active."""
    record = {"approved": True, "by": by, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    _save_json(APPROVAL_FILE, record)
    return record


def revoke() -> dict:
    record = {"approved": False, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    _save_json(APPROVAL_FILE, record)
    return record


def _xtts_synthesize(text: str, lang: str, out_path: Path, speaker_wav: str) -> Path:
    """Coqui XTTS-v2 inference. Downloads the model on FIRST use (laptop)."""
    from TTS.api import TTS
    print("[clone] loading XTTS-v2 (first run downloads ~1.8 GB — laptop only)…")
    tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
    tts.tts_to_file(text=text, speaker_wav=speaker_wav,
                    language="ar" if lang == "ar" else "en",
                    file_path=str(out_path))
    return out_path


def _piper_synthesize(text: str, lang: str, out_path: Path) -> Path:
    """Piper fallback (lazy import of the voice loop's Synthesizer)."""
    from voice_loop import Synthesizer
    synth = Synthesizer()
    return synth.synthesize(text, out_path, lang=lang)


def synthesize(text: str, lang: str = "ar", out_path: str | Path | None = None) -> tuple[Path, str]:
    """Synthesise with the active engine. Returns (wav_path, engine_used).

    Order: voicebox -> xtts -> piper, each falling through cleanly on
    failure. Raises only when every engine fails (e.g. Piper voice
    file missing) — the caller decides what to do.
    """
    out = Path(out_path) if out_path else (HERE / "reply_clone.wav")
    status = clone_status()
    if status["active_engine"] == "voicebox":
        try:
            vb_wav = _voicebox_synthesize(text, lang, out)
            if vb_wav is not None:
                return vb_wav, "voicebox"
            print("[clone] Voicebox unreachable — falling back to Piper")
        except Exception as exc:
            print(f"[clone] Voicebox failed ({exc}) — falling back to Piper")
    if status["active_engine"] == "xtts":
        enrollment = status["enrollment"] or {}
        try:
            return _xtts_synthesize(text, lang, out, str(enrollment["audio_path"])), "xtts"
        except Exception as exc:
            print(f"[clone] XTTS failed ({exc}) — falling back to Piper")
    return _piper_synthesize(text, lang, out), "piper"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Ramalah voice cloning (local, free, XTTS-v2)")
    ap.add_argument("--record", action="store_true", help="record 1-3 min of Karim speaking")
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--enroll", help="wav to enroll as the clone source")
    ap.add_argument("--test", help="test sentence to synthesise")
    ap.add_argument("--lang", default="ar", choices=["ar", "en"])
    ap.add_argument("--approve", action="store_true", help="Karim approves the cloned voice")
    ap.add_argument("--revoke", action="store_true", help="withdraw approval (back to Piper)")
    ap.add_argument("--status", action="store_true", help="print clone status")
    args = ap.parse_args()
    if args.status or not any([args.record, args.enroll, args.test, args.approve, args.revoke]):
        print(json.dumps(clone_status(), ensure_ascii=False, indent=2))
    if args.record:
        wav = record_enrollment(seconds=args.seconds)
        enroll(wav)
    if args.enroll:
        enroll(args.enroll)
    if args.test:
        path, engine = synthesize(args.test, lang=args.lang)
        print(f"synthesised with {engine}: {path}")
    if args.approve:
        approve()
        print("approved — set voice.json engine to \"voicebox\" (Voicebox "
              "profile) or \"xtts\" (local XTTS clone) to activate (after testing)")
    if args.revoke:
        revoke()
        print("approval withdrawn — Piper is active again")
