# -*- coding: utf-8 -*-
"""calendar_prep tool — thin wrapper around channels/calendar.py."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_BRAIN = os.path.normpath(os.path.join(_HERE, ".."))
_ROOT = os.path.normpath(os.path.join(_BRAIN, ".."))
for _p in (_BRAIN, _ROOT, os.path.join(_ROOT, "channels")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import calendar as cal
        events = cal.list_events(days=args.get("days", 1), max_results=10)
    except Exception as exc:
        return {"ok": False, "result": None, "error": "calendar_prep failed: %s" % exc}
    if not events.get("ok"):
        return {"ok": False, "result": None, "error": events.get("error")}
    items = events.get("events") or []
    idx = int(args.get("index", 0))
    if idx < 0 or idx >= len(items):
        return {"ok": False, "result": None,
                "error": "no event at index %d (%d upcoming)" % (idx, len(items))}
    try:
        import calendar as cal2
        card = cal2.meeting_prep(items[idx])
    except Exception as exc:
        return {"ok": False, "result": None, "error": "calendar_prep failed: %s" % exc}
    return {"ok": True, "result": card, "error": None}
