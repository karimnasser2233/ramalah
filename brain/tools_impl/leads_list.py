# -*- coding: utf-8 -*-
"""leads_list tool — wrapper around business/leads.py."""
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
        result = {"ok": True,
                  "leads": leads.list_leads(
                      status=args.get("status") or None,
                      limit=int(args.get("limit") or 50)),
                  "summary": leads.pipeline_summary()}
    except Exception as exc:
        return {"ok": False, "result": None,
                "error": "leads_list failed: %s" % exc}
    if not result["leads"]:
        result["note"] = "No leads in the pipeline yet — nothing invented."
    return {"ok": True, "result": result, "error": None}
