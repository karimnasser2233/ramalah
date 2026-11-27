"""Brain tool: voice_mute — mute / unmute the voice loop.

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Writes/removes voice/.muted, the flag file the loop checks every turn.
Never raises: failures are returned as {"ok": False, "error": ...}.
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
        muted = (args or {}).get("muted")
        if not isinstance(muted, bool):
            return {"ok": False, "result": None,
                    "error": "voice_mute needs a boolean 'muted' argument"}
        from voice_loop import SETTINGS, VoiceGate
        gate = VoiceGate(SETTINGS)
        new_state = gate.set_muted(muted)
        return {"ok": True,
                "result": {"muted": new_state,
                           "ar": "تم كتم الصوت" if new_state else "تم إلغاء كتم الصوت",
                           "en": "Voice loop muted" if new_state else "Voice loop unmuted"},
                "error": None}
    except Exception as exc:  # never raise out of a tool
        return {"ok": False, "result": None, "error": str(exc)}
