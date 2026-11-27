# -*- coding: utf-8 -*-
"""leads_score tool — wrapper around business/leads.py."""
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
        lead_id = int(args.get("lead_id"))
    except (TypeError, ValueError):
        return {"ok": False, "result": None,
                "error": "leads_score needs a lead_id"}
    try:
        import leads
        answers = args.get("answers") or {}
        if isinstance(answers, dict) and answers:
            result = leads.qualify_lead(lead_id, answers)
        else:
            lead = leads.get_lead(lead_id)
            if not lead:
                return {"ok": False, "result": None,
                        "error": "lead %s not found" % lead_id}
            score, band, reasons = leads.score_lead(lead)
            result = {"ok": True, "lead": lead, "score": score,
                      "band": band, "score_reasons": reasons}
    except Exception as exc:
        return {"ok": False, "result": None,
                "error": "leads_score failed: %s" % exc}
    return {"ok": bool(result.get("ok")), "result": result,
            "error": result.get("error")}
