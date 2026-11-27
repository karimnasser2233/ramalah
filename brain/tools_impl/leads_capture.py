# -*- coding: utf-8 -*-
"""leads_capture tool — wrapper around business/leads.py."""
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
        import leads
        result = leads.capture_lead(
            name=args.get("name", ""), phone=args.get("phone", ""),
            channel=args.get("channel", ""), source=args.get("source", ""),
            kind=args.get("kind", "general"),
            interest=args.get("interest", ""),
            budget_egp=args.get("budget_egp"),
            area=args.get("area", ""), mortgage=args.get("mortgage", ""),
            size_kg=args.get("size_kg", ""), colour=args.get("colour", ""),
            design=args.get("design", ""),
            governorate=args.get("governorate", ""),
            unit_code=args.get("unit_code", ""),
            notes=args.get("notes", ""))
    except Exception as exc:
        return {"ok": False, "result": None,
                "error": "leads_capture failed: %s" % exc}
    return {"ok": bool(result.get("ok")), "result": result,
            "error": result.get("error")}
