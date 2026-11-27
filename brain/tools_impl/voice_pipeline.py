"""Brain tool: voice_pipeline — Pipecat pipeline status (Batch C2 #171).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Reuses pipecat_pipeline.describe_pipeline / check_pipeline (the same
output as `python pipecat_pipeline.py --describe/--check`).
Never raises. Read-only: it never starts the pipeline or the loop.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_VOICE_DIR = _HERE.parents[2] / "voice"
if str(_VOICE_DIR) not in sys.path:
    sys.path.insert(0, str(_VOICE_DIR))


def run(args, ctx=None):
    try:
        args = args or {}
        action = str(args.get("action") or "status").strip().lower()
        from pipecat_pipeline import check_pipeline, describe_pipeline
        if action == "describe":
            return {"ok": True, "result": describe_pipeline(), "error": None}
        result = check_pipeline()
        result["note"] = ("voice_loop.py stays the live loop until Pipecat "
                          "is verified on real Windows.")
        return {"ok": True, "result": result, "error": None}
    except Exception as exc:  # never raise out of a tool
        return {"ok": False, "result": None, "error": str(exc)}
