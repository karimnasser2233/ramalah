#!/usr/bin/env python3
"""tools_impl/self_diagnose.py — brain tool (Batch D contract).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Runs the diagnosis probes (brain/diagnosis.py). Never raises for bad
input; never reads or prints a secret value.

To register the tool, Batch A merges brain/tool_defs/self_diagnose.json
into brain/tools.json (this file only implements it).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_BRAIN_DIR = _HERE.parent


def _load_diagnosis():
    spec = importlib.util.spec_from_file_location(
        "diagnosis", str(_BRAIN_DIR / "diagnosis.py"))
    if spec is None or spec.loader is None:
        raise ImportError("cannot load brain/diagnosis.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(args: dict | None, ctx: dict | None = None) -> dict:
    """Run the self-diagnosis probes."""
    try:
        diagnosis = _load_diagnosis()
        result = diagnosis.run_diagnosis(_BRAIN_DIR.parent)
    except Exception as exc:  # noqa: BLE001 — a tool never raises
        return {"ok": False, "result": None,
                "error": "diagnosis failed: %s" % exc}
    reds = [p for p in result["probes"] if p["status"] == "red"]
    summary_ar = "التشخيص: أخضر %d، أحمر %d، غير applicable %d." % (
        result["green"], result["red"], result["na"])
    if reds:
        summary_ar += " المشاكل: " + "؛ ".join(
            "%s — إصلاح: %s" % (p["name_ar"], p["fix_ar"] or "؟")
            for p in reds)
    return {"ok": result["ok"],
            "result": {"summary_ar": summary_ar,
                       "green": result["green"], "red": result["red"],
                       "na": result["na"], "probes": result["probes"]},
            "error": "" if result["ok"] else "some probes are red"}
