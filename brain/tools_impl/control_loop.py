"""Brain tool impl: control_loop (Batch B, v3b).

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
        import loop as _loop
    except Exception as exc:
        return {"ok": False, "error": "control loop unavailable: %s" % exc,
                "result": None}
    try:
        result = _loop.run_goal(
            args.get("goal", ""), steps=args.get("steps"),
            site=args.get("site", ""),
            dry_run=args.get("dry_run"),
            confirm=None,  # no confirmer: destructive steps are refused
        )
        return {"ok": result.get("ok", False), "result": result,
                "error": result.get("escalation") or None}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "result": None}
