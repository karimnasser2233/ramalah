#!/usr/bin/env python3
"""tools_impl/honesty_audit.py — brain tool (Batch D contract).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Runs the weekly honesty audit (brain/honesty_audit.py): started vs
finished, and what is stuck waiting on a decision only Karim can
make — with the decision named. Read-only; never raises.

To register the tool, Batch A merges brain/tool_defs/honesty_audit.json
into brain/tools.json (this file only implements it).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_BRAIN_DIR = _HERE.parent


def _load_audit():
    spec = importlib.util.spec_from_file_location(
        "honesty_audit", str(_BRAIN_DIR / "honesty_audit.py"))
    if spec is None or spec.loader is None:
        raise ImportError("cannot load brain/honesty_audit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(args: dict | None, ctx: dict | None = None) -> dict:
    """Run the weekly honesty audit (read-only)."""
    try:
        audit = _load_audit()
        result = audit.run_honesty_audit(_BRAIN_DIR.parent)
    except Exception as exc:  # noqa: BLE001 — a tool never raises
        return {"ok": False, "result": None,
                "error": "honesty audit failed: %s" % exc}
    summary_ar = audit.format_report(result)
    return {"ok": True,
            "result": {"summary_ar": summary_ar,
                       "tracks_started": result["tracks_started"],
                       "tracks_finished": result["tracks_finished"],
                       "tracks_in_progress": result["tracks_in_progress"],
                       "tracks_stuck": result["tracks_stuck"],
                       "stuck": result["stuck"],
                       "tasks": result["tasks"],
                       "proposals_waiting": result["proposals_waiting"]},
            "error": ""}
