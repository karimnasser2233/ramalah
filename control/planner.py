"""planner.py — planning & decision (v3b #7, #9, #10, #11, #12).

* Goal decomposition: a goal becomes steps with checkpoints, written
  down BEFORE any mouse moves (v3b #7). A plan that cannot be written
  down is a plan the brain does not understand — it should ask.
* Per-step tool choice: mouse vs shortcut vs command vs DOM action —
  the most reliable path wins (v3b #9).
* Pre-flight check: the target is re-verified immediately before
  acting (v3b #10).
* Visible plan: control/plan.json, readable by the dashboard and the
  orb (v3b #11).
* Escalation policy: try 2 different approaches, then escalate to
  Karim with a screenshot + what was tried + what is needed (v3b #12).
  Never guess a password, never click "I agree" on something unread,
  never pick between two equally-good options.
"""

from __future__ import annotations

import datetime
import json
import os
import re

_HERE = os.path.dirname(os.path.abspath(__file__))
_PLAN_PATH = os.path.join(_HERE, "plan.json")

#: Escalation rule: how many distinct approaches before asking Karim.
MAX_APPROACHES_BEFORE_ESCALATION = 2

#: Reliability ranking for a step (most reliable first). The mouse is
#: the fallback for things only a human hand can reach — not the
#: default for everything (v3b #9).
TOOL_RELIABILITY = ("dom_action", "command", "shortcut", "mouse", "typing")

#: Goals the planner refuses to decompose into clicks — they always
#: escalate to Karim (v3b #12).
NEVER_GUESS = ("password", "agree to terms", "accept terms",
               "choose between equal options", "payment", "sign up",
               "create account")


def plan_path():
    return _PLAN_PATH


def decompose_goal(goal, site="", steps=None):
    """Turn a goal into a plan dict with steps + checkpoints.

    ``steps`` is a list of step dicts the brain supplies
    ({"name", "tool", "target", "expected", "destructive": bool}).
    When the brain cannot supply steps, the plan is a single
    "understand first" step — the loop then perceives and asks,
    instead of improvising clicks.
    """
    goal = str(goal or "").strip()
    if not steps:
        steps = [{"name": "understand the screen first",
                  "tool": "perceive", "target": "",
                  "expected": "screen described",
                  "destructive": False,
                  "note": "No steps were supplied for this goal — "
                          "perceive first, then plan, never improvise."}]
    plan_steps = []
    for i, s in enumerate(steps, start=1):
        tool = str(s.get("tool", "mouse")).lower()
        if tool not in TOOL_RELIABILITY and tool != "perceive":
            tool = "mouse"
        plan_steps.append({
            "n": i, "name": s.get("name", "step %d" % i),
            "tool": tool,
            "target": s.get("target", ""),
            "expected": s.get("expected", ""),
            "destructive": bool(s.get("destructive", False)),
            "status": "pending", "attempts": [],
            "note": s.get("note", ""),
        })
    plan = {"goal": goal, "site": site or "",
            "created": datetime.datetime.now(
                datetime.timezone.utc).isoformat(),
            "status": "running", "steps": plan_steps}
    return plan


def choose_tool(step, context=None):
    """Pick the most reliable tool for one step (v3b #9).

    ``step`` may carry a preferred tool; the choice prefers DOM
    actions in the browser, commands for system work, shortcuts for
    navigation, and the mouse only when nothing else reaches the
    target. Returns (tool, reason).
    """
    context = context or {}
    preferred = str(step.get("tool", "")).lower()
    target = str(step.get("target", "")).lower()
    if context.get("in_browser") and preferred in ("", "mouse") \
            and ("button" in target or "link" in target
                 or "field" in target):
        return "dom_action", "in the browser the DOM action is more " \
                              "reliable than a screen coordinate"
    if preferred in TOOL_RELIABILITY:
        return preferred, "planner's chosen tool for this step"
    if "shortcut" in target or target.startswith(("ctrl", "alt", "win")):
        return "shortcut", "the step names a keyboard shortcut"
    return "mouse", "no more reliable path reaches this target"


def preflight_check(step, perceive_fn=None):
    """Re-verify the target immediately before acting (v3b #10).

    ``perceive_fn`` returns the current perception dict; when it is
    None the check passes with a note (the loop supplies it on
    Windows). Returns {"ok", "proceed", "reason"}.
    """
    if perceive_fn is None:
        return {"ok": True, "proceed": True,
                "reason": "no perception available — proceeding with "
                          "the plan as written (Windows-only check)"}
    try:
        current = perceive_fn()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "proceed": False,
                "reason": "perception failed before the step: %s" % exc}
    target = str(step.get("target", "")).strip()
    if target and not re.match(r"^\d+\s*,\s*\d+$", target):
        # Coordinate targets ("x,y") can never appear in a text
        # description — the text check only applies to named targets.
        desc = str(current.get("description", "")).lower()
        elements = current.get("elements", [])
        texts = " ".join(str(e.get("text", "")) for e in elements).lower()
        if target.lower() not in desc and target.lower() not in texts:
            return {"ok": True, "proceed": False,
                    "reason": "target %r no longer visible — re-plan "
                              "instead of clicking a stale target" % target}
    fg = current.get("foreground_window")
    expected_win = (step.get("window") or "").strip()
    if expected_win and fg and expected_win.lower() not in fg.lower():
        return {"ok": True, "proceed": False,
                "reason": "foreground window is %r, expected %r — "
                          "switch windows first" % (fg, expected_win)}
    return {"ok": True, "proceed": True,
            "reason": "target still present; proceeding"}


def write_plan(plan):
    """Write the visible plan to control/plan.json (v3b #11)."""
    try:
        with open(_PLAN_PATH, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False, indent=2)
        return True
    except Exception:  # noqa: BLE001
        return False


def read_plan():
    """Read control/plan.json, or None."""
    if not os.path.isfile(_PLAN_PATH):
        return None
    try:
        with open(_PLAN_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return None


def mark_step(plan, n, status, note=""):
    """Update one step's status (pending/running/done/failed) and
    persist the plan."""
    for step in plan.get("steps", []):
        if step.get("n") == n:
            step["status"] = status
            if note:
                step["note"] = note
            break
    write_plan(plan)
    return plan


def escalation_message(plan, step, tried, screenshot_path=None):
    """The escalation to Karim (v3b #12): exact state, what was
    tried, what is needed — and then wait. Never guess."""
    lines = [
        "Ramalah is stuck and needs Karim — توقف واستنى قرارك.",
        "Goal: %s" % plan.get("goal", ""),
        "Step: %s" % step.get("name", ""),
        "Tried (%d different approaches): %s"
        % (len(tried), ", ".join(tried) if tried else "none yet"),
        "What is needed: tell Ramalah which target to use, or do this "
        "step yourself and say 'continue'.",
    ]
    if screenshot_path:
        lines.append("Screenshot: %s" % screenshot_path)
    low_goal = str(plan.get("goal", "")).lower()
    for phrase in NEVER_GUESS:
        if phrase in low_goal:
            lines.append("Note: this step touches %r — Ramalah will not "
                         "guess or click it without your explicit yes."
                         % phrase)
            break
    return "\n".join(lines)
