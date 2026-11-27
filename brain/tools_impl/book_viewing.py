# -*- coding: utf-8 -*-
"""book_viewing tool — wrapper around business/bookings.py."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_BRAIN = os.path.normpath(os.path.join(_HERE, ".."))
_ROOT = os.path.normpath(os.path.join(_BRAIN, ".."))
for _p in (_BRAIN, _ROOT, os.path.join(_ROOT, "business")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    if not (args.get("when") or "").strip():
        return {"ok": False, "result": None,
                "error": "book_viewing needs a when, e.g. 'Saturday 11:00'"}
    try:
        import bookings
        result = bookings.create_booking(
            args["when"], args.get("lead_id"),
            args.get("unit_code", ""), args.get("title", ""),
            args.get("notes", ""))
    except Exception as exc:
        return {"ok": False, "result": None,
                "error": "book_viewing failed: %s" % exc}
    return {"ok": bool(result.get("ok")), "result": result,
            "error": result.get("error")}
