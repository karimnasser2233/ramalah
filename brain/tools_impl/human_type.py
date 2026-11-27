"""Brain tool impl: human_type (Batch B, v3b).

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
        import human_input as _hi
    except Exception as exc:
        return {"ok": False,
                "error": "human_input unavailable: %s" % exc,
                "result": None}
    text = str(args.get("text") or "")
    if not text:
        return {"ok": False, "error": "human_type needs text",
                "result": None}
    result = _hi.type_text(
        text, human_mode=bool(args.get("human_mode", True)),
        safe_text=bool(args.get("safe_text", True)),
        dry_run=args.get("dry_run"))
    return {"ok": bool(result.get("ok")), "result": result,
            "error": result.get("error")}
