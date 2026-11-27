# -*- coding: utf-8 -*-
"""business_ask tool — wrapper around brain/business.py."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_BRAIN = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_BRAIN,):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import business
        result = business.ask(args.get("question", ""))
    except Exception as exc:
        return {"ok": False, "result": None, "error": "business_ask failed: %s" % exc}
    return {"ok": True, "result": result, "error": None}
