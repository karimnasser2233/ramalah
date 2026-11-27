"""Brain tool impl: human_click (Batch B, v3b).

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
    try:
        x, y = int(args["x"]), int(args["y"])
    except (KeyError, TypeError, ValueError):
        return {"ok": False, "error": "human_click needs integer x and y",
                "result": None}
    width = float(args.get("target_width") or 20)
    dry = args.get("dry_run")
    if args.get("double_click"):
        result = _hi.double_click_at(x, y, target_width=width, dry_run=dry)
    else:
        result = _hi.click_at(x, y, target_width=width, dry_run=dry)
    return {"ok": bool(result.get("ok")), "result": result,
            "error": result.get("error")}
