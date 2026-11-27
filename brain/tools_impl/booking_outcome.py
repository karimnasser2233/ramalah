# -*- coding: utf-8 -*-
"""booking_outcome tool — wrapper around business/bookings.py."""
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
        booking_id = int(args.get("booking_id"))
    except (TypeError, ValueError):
        return {"ok": False, "result": None,
                "error": "booking_outcome needs a booking_id"}
    if (args.get("outcome") or "").lower() not in (
            "showed", "no_show", "rescheduled", "cancelled"):
        return {"ok": False, "result": None,
                "error": "outcome must be showed, no_show, rescheduled or cancelled"}
    try:
        import bookings
        result = bookings.record_outcome(booking_id, args["outcome"],
                                         args.get("note", ""))
    except Exception as exc:
        return {"ok": False, "result": None,
                "error": "booking_outcome failed: %s" % exc}
    return {"ok": bool(result.get("ok")), "result": result,
            "error": result.get("error")}
