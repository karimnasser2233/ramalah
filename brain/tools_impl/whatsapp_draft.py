# -*- coding: utf-8 -*-
"""whatsapp_draft tool — wrapper around channels/whatsapp.py."""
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
        import whatsapp
        record = whatsapp.queue_draft(args.get("sender", ""),
                                      args.get("incoming_text", ""),
                                      args.get("draft_text", ""))
    except Exception as exc:
        return {"ok": False, "result": None, "error": "whatsapp_draft failed: %s" % exc}
    return {"ok": True,
            "result": {"draft": record,
                       "note": "Draft only — Karim approves before anything is sent."},
            "error": None}
