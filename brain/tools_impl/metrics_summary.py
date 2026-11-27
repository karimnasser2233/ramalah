# -*- coding: utf-8 -*-
"""metrics_summary tool — wrapper around business/metrics.py."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_BRAIN = os.path.normpath(os.path.join(_HERE, ".."))
_ROOT = os.path.normpath(os.path.join(_BRAIN, ".."))
for _p in (_BRAIN, _ROOT, os.path.join(_ROOT, "business")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    try:
        import metrics
        result = metrics.summary()
    except Exception as exc:
        return {"ok": False, "result": None,
                "error": "metrics_summary failed: %s" % exc}
    return {"ok": True, "result": result, "error": None}
