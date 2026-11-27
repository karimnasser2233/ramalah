#!/usr/bin/env python3
"""tools_impl/propose_fix.py — brain tool (Batch D contract).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Classifies a diagnosed problem (v3c #111), scores a fix proposal
(v3c #103: value x feasibility / risk) and routes it by risk tier
(v3c #107). This tool PROPOSES — it never applies anything. Applying
is the self-upgrade loop's job (brain/self_upgrade.py), which also
creates an approval-inbox entry for HIGH-tier proposals.

To register the tool, Batch A merges brain/tool_defs/propose_fix.json
into brain/tools.json (this file only implements it).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_BRAIN_DIR = _HERE.parent


def _load_self_upgrade():
    spec = importlib.util.spec_from_file_location(
        "self_upgrade", str(_BRAIN_DIR / "self_upgrade.py"))
    if spec is None or spec.loader is None:
        raise ImportError("cannot load brain/self_upgrade.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(args: dict | None, ctx: dict | None = None) -> dict:
    """Propose a fix for a diagnosed problem (no applying)."""
    args = args or {}
    problem = str(args.get("problem") or "").strip()
    if not problem:
        return {"ok": False, "result": None,
                "error": "problem is required (a probe id or a failure "
                         "description)"}
    try:
        su = _load_self_upgrade()
    except Exception as exc:  # noqa: BLE001 — a tool never raises
        return {"ok": False, "result": None,
                "error": "self_upgrade failed to load: %s" % exc}
    failure_class = su.classify_failure(problem)
    proposal = {"title": "Fix: %s" % problem[:80],
                "title_ar": "إصلاح: %s" % problem[:80],
                "description": problem[:500],
                "files": [], "change": "", "kind": ""}
    score = su.score_proposal(proposal)
    cfg = su._load_upgrade_config()
    tier, tier_reason = su.risk_tier(proposal, cfg)
    auto = su._tier_allows_apply(tier, cfg)
    summary_ar = (
        "المشكلة «%s» تصنيفها: %s. التقييم %.2f (قيمة %d × تنفيذ %d ÷ "
        "خطر %d). المستوى: %s (%s) — %s."
        % (problem[:60], failure_class, score["score"], score["value"],
           score["feasibility"], score["risk"], tier, tier_reason,
           "هيتطبق تلقائياً مع تقرير" if auto
           else "محتاج موافقة كريم الأول"))
    return {"ok": True,
            "result": {"summary_ar": summary_ar,
                       "problem": problem,
                       "failure_class": failure_class,
                       "score": score, "tier": tier,
                       "tier_reason": tier_reason,
                       "auto_applies": auto,
                       "approval_mode": cfg.get("approval_mode")},
            "error": ""}
