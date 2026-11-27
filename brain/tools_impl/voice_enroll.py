"""Brain tool: voice_enroll — enroll a voice sample.

kind="speaker": build Karim's voiceprint (speaker_id.py) for the speaker
    check. Takes effect immediately; enforcement stays off unless
    voice.json speaker_id.enforce is true.
kind="clone": register a recording as the XTTS clone source (clone.py).
    Status becomes "pending_approval" — the cloned voice is NEVER used
    until Karim approves it (clone.py --approve).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Never raises; never downloads models (XTTS downloads only on first
synthesis, on the laptop, when explicitly tested).
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_VOICE_DIR = _HERE.parents[2] / "voice"
if str(_VOICE_DIR) not in sys.path:
    sys.path.insert(0, str(_VOICE_DIR))


def run(args, ctx=None):
    try:
        args = args or {}
        audio_path = str(args.get("audio_path") or "").strip()
        kind = str(args.get("kind") or "").strip().lower()
        if not audio_path:
            return {"ok": False, "result": None, "error": "voice_enroll needs 'audio_path'"}
        if kind not in ("speaker", "clone"):
            return {"ok": False, "result": None,
                    "error": "voice_enroll 'kind' must be 'speaker' or 'clone'"}
        if not Path(audio_path).exists():
            return {"ok": False, "result": None,
                    "error": f"audio file not found: {audio_path}"}
        if kind == "speaker":
            from speaker_id import SpeakerVerifier
            record = SpeakerVerifier().enroll(audio_path)
            return {"ok": True,
                    "result": {"kind": "speaker", "method": record.get("method"),
                               "ar": "تم تسجيل بصمة صوت كريم (أرقام فقط، بلا صوت محفوظ)",
                               "en": "Karim's voiceprint enrolled (feature numbers only)"},
                    "error": None}
        from clone import enroll as clone_enroll
        record = clone_enroll(audio_path)
        return {"ok": True,
                "result": {"kind": "clone", "status": record.get("status"),
                           "duration_s": record.get("duration_s"),
                           "ar": ("تم تسجيل عينة الاستنساخ — بانتظار موافقة كريم "
                                  "(جرّبها أولاً ثم: python clone.py --approve)"),
                           "en": "Clone source enrolled — pending Karim's approval"},
                "error": None}
    except Exception as exc:  # never raise out of a tool
        return {"ok": False, "result": None, "error": str(exc)}
