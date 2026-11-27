# -*- coding: utf-8 -*-
"""call_summary tool — wrapper around brain/call_summary.py."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_BRAIN = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_BRAIN,):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import call_summary
        result = call_summary.summarise(args.get("transcript", ""),
                                        caller_number=args.get("caller_number", ""))
    except Exception as exc:
        return {"ok": False, "result": None, "error": "call_summary failed: %s" % exc}
    if not result.get("ok"):
        return {"ok": False, "result": None, "error": result.get("error")}
    return {"ok": True, "result": result, "error": None}
