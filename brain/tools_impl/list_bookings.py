# -*- coding: utf-8 -*-
"""list_bookings tool — wrapper around business/bookings.py."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_BRAIN = os.path.normpath(os.path.join(_HERE, ".."))
_ROOT = os.path.normpath(os.path.join(_BRAIN, ".."))
for _p in (_BRAIN, _ROOT, os.path.join(_ROOT, "business")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import bookings
        result = {"ok": True,
                  "bookings": bookings.list_bookings(
                      status=args.get("status") or None,
                      limit=int(args.get("limit") or 50))}
    except Exception as exc:
        return {"ok": False, "result": None,
                "error": "list_bookings failed: %s" % exc}
    if not result["bookings"]:
        result["note"] = "No viewings booked yet."
    return {"ok": True, "result": result, "error": None}
