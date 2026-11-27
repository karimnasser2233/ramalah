# -*- coding: utf-8 -*-
"""facebook_draft_reply tool — wrapper around channels/facebook_pages.py."""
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
        import facebook_pages as fb
        record = fb.queue_draft("comment_reply",
                                args.get("page_id", "") or fb._get_env("FACEBOOK_PAGE_ID"),
                                args.get("comment_id", ""),
                                args.get("comment_text", ""),
                                fb._knowledge_reply(args.get("comment_text", "")))
    except Exception as exc:
        return {"ok": False, "result": None, "error": "facebook_draft_reply failed: %s" % exc}
    return {"ok": True,
            "result": {"draft": record,
                       "note": "Draft only — Karim approves on Telegram before anything is posted."},
            "error": None}
