"""Brain tool: voice_status — current voice state as JSON.

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Reuses voice_loop.voice_status_dict (the same output as --status).
Never raises.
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
        from voice_loop import SETTINGS, VoiceGate, voice_status_dict
        return {"ok": True,
                "result": voice_status_dict(VoiceGate(SETTINGS)),
                "error": None}
    except Exception as exc:  # never raise out of a tool
        return {"ok": False, "result": None, "error": str(exc)}
