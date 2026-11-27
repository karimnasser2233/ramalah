# -*- coding: utf-8 -*-
"""x_trends tool — wrapper around brain/x_trends.py."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_BRAIN = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_BRAIN,):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import x_trends
        q = (args.get("query") or "").strip()
        if q.lower() == "daily":
            result = x_trends.daily_trends()
        else:
            result = x_trends.search_trends(q)
    except Exception as exc:
        return {"ok": False, "result": None, "error": "x_trends failed: %s" % exc}
    if not result.get("ok"):
        return {"ok": False, "result": None, "error": result.get("error")}
    return {"ok": True, "result": result, "error": None}
