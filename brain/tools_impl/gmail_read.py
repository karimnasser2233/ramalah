# -*- coding: utf-8 -*-
"""gmail_read tool — thin wrapper around channels/gmail.py."""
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
        import gmail
        result = gmail.list_inbox(args.get("query", ""),
                                  args.get("max_results", 10))
    except Exception as exc:
        return {"ok": False, "result": None, "error": "gmail_read failed: %s" % exc}
    if not result.get("ok"):
        return {"ok": False, "result": None, "error": result.get("error")}
    return {"ok": True, "result": result, "error": None}
