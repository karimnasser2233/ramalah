#!/usr/bin/env python3
"""tools_impl/run_doctor.py — brain tool (Batch D contract).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Runs the health check (brain/doctor.py). Never raises for bad input;
never reads or prints a secret value.

To register the tool, Batch A merges brain/tool_defs/run_doctor.json
into brain/tools.json (this file only implements it).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_BRAIN_DIR = _HERE.parent


def _load_doctor():
    spec = importlib.util.spec_from_file_location(
        "doctor", str(_BRAIN_DIR / "doctor.py"))
    if spec is None or spec.loader is None:
        raise ImportError("cannot load brain/doctor.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(args: dict | None, ctx: dict | None = None) -> dict:
    """Run the doctor health check."""
    try:
        doctor = _load_doctor()
        result = doctor.run_doctor(_BRAIN_DIR.parent)
    except Exception as exc:  # noqa: BLE001 — a tool never raises
        return {"ok": False, "result": None,
                "error": "doctor failed: %s" % exc}
    reds = [c for c in result["checks"] if c["status"] == "red"]
    summary_ar = "فحص الصحة: أخضر %d، أحمر %d، غير applicable %d." % (
        result["green"], result["red"], result["na"])
    if reds:
        summary_ar += " المشاكل: " + "؛ ".join(
            "%s — إصلاح: %s" % (c["name_ar"], c["fix_ar"] or "؟")
            for c in reds)
    else:
        summary_ar += " كل الفحوصات خضرا — رمالة سليم."
    return {"ok": result["ok"],
            "result": {"summary_ar": summary_ar,
                       "green": result["green"], "red": result["red"],
                       "na": result["na"], "checks": result["checks"]},
            "error": "" if result["ok"] else "some checks are red"}
