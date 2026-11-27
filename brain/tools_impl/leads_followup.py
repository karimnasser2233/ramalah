# -*- coding: utf-8 -*-
"""leads_followup tool — wrapper around business/leads.py.

Draft only. Nothing here sends a message; the draft goes to the
approval inbox (+ WhatsApp drafts queue when the lead has a phone)
for Karim to approve.
"""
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
        if args.get("lead_id") is None:
            return {"ok": True,
                    "result": {"ok": True,
                               "due_followup": leads.due_followups(),
                               "due_reengage": leads.due_reengagement(),
                               "note": "Draft only — pass a lead_id to "
                                       "draft its follow-up; Karim "
                                       "approves before anything is sent."},
                    "error": None}
        result = leads.draft_followup(int(args["lead_id"]),
                                      args.get("kind") or "followup")
    except Exception as exc:
        return {"ok": False, "result": None,
                "error": "leads_followup failed: %s" % exc}
    return {"ok": bool(result.get("ok")), "result": result,
            "error": result.get("error")}
