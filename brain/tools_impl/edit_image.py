# -*- coding: utf-8 -*-
"""edit_image tool — wrapper around brain/office_tools.py."""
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
        kwargs = {k: args[k] for k in ("width", "height", "box", "text", "format")
                  if args.get(k) is not None}
        result = office_tools.edit_image(args.get("path", ""),
                                         args.get("out_path", ""),
                                         args.get("operation", ""),
                                         **kwargs)
    except Exception as exc:
        return {"ok": False, "result": None, "error": "edit_image failed: %s" % exc}
    if not result.get("ok"):
        return {"ok": False, "result": None, "error": result.get("error")}
    return {"ok": True, "result": result, "error": None}
