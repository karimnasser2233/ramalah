# -*- coding: utf-8 -*-
"""make_excel tool — wrapper around brain/office_tools.py."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_BRAIN = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_BRAIN,):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import office_tools
        result = office_tools.make_excel(args.get("path", ""),
                                         title=args.get("title", ""),
                                         headers=args.get("headers"),
                                         rows=args.get("rows"),
                                         formulas=args.get("formulas"))
    except Exception as exc:
        return {"ok": False, "result": None, "error": "make_excel failed: %s" % exc}
    if not result.get("ok"):
        return {"ok": False, "result": None, "error": result.get("error")}
    return {"ok": True, "result": result, "error": None}
