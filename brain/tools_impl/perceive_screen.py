"""Brain tool impl: perceive_screen (Batch B, v3b).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Never raises. No secrets, no keys, no payments. Windows-only parts
report that plainly on other platforms instead of crashing.
"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
for _p in (os.path.join(_ROOT, "control"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import perception as _perc
    except Exception as exc:
        return {"ok": False,
                "error": "perception unavailable: %s" % exc,
                "result": None}
    try:
        result = _perc.perceive_screen(
            use_vision=bool(args.get("use_vision", True)))
        return {"ok": result.get("ok", False), "result": result,
                "error": None if result.get("ok") else "perception failed"}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "result": None}
