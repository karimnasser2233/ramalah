"""loop.py — ONE control loop that everything runs through (v3b #13).

Observe → understand → plan → act → verify → recover, with:
* intent logging before EVERY action (v3b #8),
* a visible plan in control/plan.json (v3b #11),
* a stop-flag check before EVERY action (v3b #47),
* a confirm-before-destructive gate (v3b #48),
* narration in plain Arabic for the orb/dashboard (v3b #17),
* a session recording for replay (v3b #18),
* outcome + timing learning after every step (v3b #19, #22).

Every GUI/browser action runs through this loop; no brain tool
touches the screen directly. A ``confirm`` callback decides
destructive steps: when it is None, destructive steps are REFUSED
(the safe default) and escalated to Karim instead.

Dry-run: pass dry_run=True (or set ZAKY_DRY_RUN=1) and the loop
perceives, plans and logs without moving a real mouse — the mode
used for testing on machines without a display.
"""

from __future__ import annotations

import datetime
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import human_input as _hi  # noqa: E402
import outcome_memory as _om  # noqa: E402
import perception as _perc  # noqa: E402
import planner as _planner  # noqa: E402
import recovery as _rec  # noqa: E402
import session as _session  # noqa: E402
import stop as _stop  # noqa: E402
import undo as _undo  # noqa: E402

#: Arabic narration per step kind, shown on the orb/dashboard.
NARRATION = {
    "perceive": "ببص على الشاشة…",
    "click": "بدوس على {target}…",
    "type": "بكتب…",
    "hotkey": "بستخدم اختصار…",
    "navigate": "بفتح الصفحة…",
    "verify": "بتأكد إن الخطوة نفعت…",
    "recover": "بحاول أصلّح الموقف…",
    "done": "خلصت.",
}

DESTRUCTIVE_TOOLS = ("delete", "send", "publish", "pay", "order")


class NeedsConfirmation(Exception):
    """Raised when a destructive step has no confirmed yes."""


class Stopped(Exception):
    """Raised when the stop flag is set mid-run."""


class Escalated(Exception):
    """Raised when the loop escalates to Karim (with the message)."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


def narrate(kind, target=""):
    """One plain-Arabic line for the orb/dashboard (v3b #17)."""
    text = NARRATION.get(kind, "بشتغل…")
    return text.format(target=target or "الهدف")


class ControlLoop:
    """The spine: every control task runs through run_plan()."""

    def __init__(self, dry_run=None, confirm=None, site="",
                 executor=None):
        self.dry_run = _hi.is_dry_run(dry_run)
        self.confirm = confirm  # callable(step) -> True/False/None
        self.site = site or ""
        self.executor = executor  # callable(step) -> {"ok", ...} or None
        self.session = None
        self.log = []

    # -- helpers ---------------------------------------------------------
    def _check_stop(self):
        if _stop.is_stopped():
            raise Stopped("stopped by Karim (stop flag / Ctrl+Alt+Z)")

    def _log(self, action, intent="", target="", ok=True, result=""):
        self.log.append({"action": action, "intent": intent,
                         "target": target, "ok": ok, "result": result})
        _om.record_activity(action, intent=intent, target=target,
                            ok=ok, result=result)

    def _confirm_destructive(self, step):
        """Confirm-before-destructive gate (v3b #48)."""
        tool = str(step.get("tool", "")).lower()
        name = str(step.get("name", "")).lower()
        if not step.get("destructive") \
                and not any(w in tool or w in name
                            for w in DESTRUCTIVE_TOOLS):
            return True
        if self.confirm is None:
            return False  # no confirmer: refuse, escalate instead
        try:
            return bool(self.confirm(step))
        except Exception:  # noqa: BLE001 — a broken confirmer = no
            return False

    def _execute_step(self, step, approach="direct"):
        """Run one step through the human_input layer (or the injected
        executor, e.g. the browser module for DOM actions).

        The ``approach`` changes WHAT is actually done (v3b #15 — a
        retry must never be the identical action):
        * direct — as planned.
        * scroll_into_view — scroll the page first, then act.
        * keyboard — the step's shortcut alternative (when the step
          defines "keys"); otherwise not applicable.
        * wait_longer — wait the calibrated time, then act.
        * parent_menu — open the step's "parent" target first.
        * dom_action — only via an executor that supports it.
        * replan — re-perceive; if the target text is found in the
          element map, retarget to its centre.
        Returns (proceed, result-dict). proceed=False means the
        approach does not apply — the loop moves to the next one
        without executing.
        """
        tool = str(step.get("tool", "mouse")).lower()
        target = step.get("target", "")
        if approach == "wait_longer":
            wait = _om.calibrated_wait(self.site, tool, default=3.0)
            if not self.dry_run:
                time.sleep(wait)
        elif approach == "scroll_into_view":
            _hi.scroll(-3, dry_run=self.dry_run)
        elif approach == "parent_menu":
            parent = step.get("parent")
            if parent:
                try:
                    px, py = [int(v) for v in str(parent).split(",")[:2]]
                    _hi.click_at(px, py, dry_run=self.dry_run)
                except (ValueError, TypeError):
                    return False, {"ok": False,
                                   "error": "parent target not 'x,y'"}
            else:
                return False, {"ok": False,
                               "error": "no parent menu defined"}
        elif approach == "keyboard":
            keys = step.get("keys")
            if keys:
                return True, _hi.press_hotkey(
                    *[p.strip() for p in str(keys).split("+")],
                    dry_run=self.dry_run)
            return False, {"ok": False,
                           "error": "no keyboard alternative for this step"}
        elif approach == "dom_action":
            if self.executor is not None:
                return True, self.executor(step)
            return False, {"ok": False,
                           "error": "no DOM executor available"}
        elif approach == "replan":
            current = _perc.perceive_screen(use_vision=False)
            matches = _perc.find_element(current.get("elements", []),
                                         text=str(target))
            if matches:
                centre = _perc.element_center(matches[0])
                if centre:
                    step["target"] = "%d,%d" % centre
                    step["note"] = "retargeted from element map"
            else:
                return False, {"ok": False,
                               "error": "target not found on re-perceive"}
        if self.executor is not None and tool not in (
                "perceive", "shortcut", "hotkey", "typing"):
            return True, self.executor(step)
        if tool == "perceive":
            return True, {"ok": True,
                          "result": _perc.perceive_screen()}
        if tool == "shortcut":
            return True, _hi.shortcut(target, dry_run=self.dry_run)
        if tool == "hotkey":
            parts = [p.strip() for p in str(target).split("+")]
            return True, _hi.press_hotkey(*parts, dry_run=self.dry_run)
        if tool == "typing":
            return True, _hi.type_text(str(step.get("text", "")),
                                       human_mode=True, safe_text=True,
                                       dry_run=self.dry_run)
        if tool == "command":
            return True, {"ok": False,
                          "error": "command steps need a command executor — "
                                   "use run_command through the brain tools"}
        # Default: mouse click at "x,y" or by element text.
        try:
            x, y = [int(v) for v in str(target).split(",")[:2]]
        except (ValueError, TypeError):
            return True, {"ok": False,
                          "error": "mouse step needs target as 'x,y' — "
                                   "got %r" % target}
        width = float(step.get("target_width", 20) or 20)
        return True, _hi.click_at(x, y, target_width=width,
                                  dry_run=self.dry_run)

    # -- the loop --------------------------------------------------------
    def _journal_inverse(self, step, snapshot):
        """Inverse info for the action journal (#181), derived from
        the step. Steps may declare "inverse" explicitly; otherwise
        the tool decides. Clicks and sends have no safe inverse."""
        declared = step.get("inverse")
        if isinstance(declared, dict) and declared.get("kind"):
            return declared
        tool = str(step.get("tool", "mouse")).lower()
        if snapshot is not None:
            return {"kind": "restore_snapshot"}
        if tool == "typing":
            prior = step.get("prior_value")
            if prior is None:
                return {"kind": "retype", "prior_value": ""}
            return {"kind": "retype", "prior_value": str(prior)}
        if tool in ("shortcut", "hotkey") \
                and str(step.get("target", "")).lower() in (
                    "ctrl+shift+t",):
            return {"kind": "none",
                    "reason": "restoring a tab cannot itself be undone"}
        if tool == "mouse":
            return {"kind": "none",
                    "reason": "a click has no inverse — use the "
                              "snapshot/context restore when available"}
        return {"kind": "none",
                "reason": "no safe inverse recorded for tool %r" % tool}

    def _undo_executor(self, kind, entry):
        """Live inverses for undo_last (#181), through the human layer."""
        if kind == "ctrl_z":
            return _hi.press_hotkey("ctrl", "z", dry_run=self.dry_run)
        if kind == "close_dialog":
            return _hi.press_hotkey("esc", dry_run=self.dry_run)
        if kind == "restore_tab":
            return _hi.press_hotkey("ctrl", "shift", "t",
                                    dry_run=self.dry_run)
        if kind == "retype":
            prior = (entry.get("inverse") or {}).get("prior_value", "")
            _hi.press_hotkey("ctrl", "a", dry_run=self.dry_run)
            if prior:
                return _hi.type_text(str(prior), human_mode=True,
                                     safe_text=True,
                                     dry_run=self.dry_run)
            return _hi.press_hotkey("delete", dry_run=self.dry_run)
        if kind == "close_pid":
            pid = (entry.get("inverse") or {}).get("pid")
            if not pid:
                return {"ok": False, "error": "no PID recorded"}
            try:
                import psutil  # type: ignore
                proc = psutil.Process(int(pid))
                proc.terminate()
                return {"ok": True,
                        "message": "terminated PID %s" % pid}
            except ImportError:
                if os.name == "nt":
                    import subprocess as _sp
                    done = _sp.run(
                        ["taskkill", "/PID", str(pid), "/T"],
                        capture_output=True, text=True, timeout=15)
                    return {"ok": done.returncode == 0,
                            "message": "taskkill PID %s (rc=%s)"
                                       % (pid, done.returncode)}
                try:
                    os.kill(int(pid), 15)
                    return {"ok": True,
                            "message": "terminated PID %s" % pid}
                except Exception as exc:  # noqa: BLE001
                    return {"ok": False, "error": str(exc)}
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}
        return {"ok": False, "error": "unknown inverse kind: %s" % kind}

    def run_step(self, plan, step):
        """Observe → pre-flight → act → verify → recover, for one step.
        Returns {"ok", "step", "verified", "attempts"}.
        """
        self._check_stop()
        n = step["n"]
        _planner.mark_step(plan, n, "running")
        intent = "Step %d: %s (tool %s, target %s) — because the plan " \
                 "needs it to reach the goal %r" % (
                     n, step["name"], step.get("tool"),
                     step.get("target"), plan.get("goal"))
        self._log("intent", intent=intent, target=str(step.get("target")),
                  ok=True, result=narrate("click", step.get("target")))
        retry = _rec.RetryPolicy(
            max_attempts=_planner.MAX_APPROACHES_BEFORE_ESCALATION)
        before = _perc.perceive_screen(use_vision=False)
        before_path = before.get("path")
        snapshot = None
        if step.get("destructive"):
            snapshot = _undo.take_snapshot(
                "step-%d" % n,
                files=step.get("files") or [],
                context={"step": step.get("name"),
                         "window": before.get("foreground_window")})
        started = time.time()
        while True:
            self._check_stop()
            approach = retry.next_approach()
            if approach is None:
                break
            step["attempts"].append(approach)
            _planner.write_plan(plan)
            # Pre-flight: is the target still there? (v3b #10)
            check = _planner.preflight_check(
                step, perceive_fn=lambda: _perc.perceive_screen(
                    use_vision=False))
            if not check.get("proceed"):
                self._log("preflight", intent=intent,
                          target=str(step.get("target")), ok=False,
                          result=check.get("reason", ""))
                break
            if not self._confirm_destructive(step):
                self._log("confirm", intent=intent,
                          target=str(step.get("target")), ok=False,
                          result="destructive step refused — no "
                                 "confirmation from Karim")
                _planner.mark_step(plan, n, "failed",
                                   "needs Karim's confirmation")
                return {"ok": False, "step": n, "verified": False,
                        "attempts": step["attempts"],
                        "error": "destructive step needs Karim's yes"}
            proceed, result = self._execute_step(step, approach=approach)
            if not proceed:
                # Approach does not apply to this step — record it as
                # tried and move to the next DIFFERENT approach
                # without executing the identical action.
                self._log("retry", intent=intent,
                          target=str(step.get("target")), ok=True,
                          result="approach %s not applicable: %s"
                                 % (approach, result.get("error")))
                continue
            if self.dry_run:
                # No real screen exists to verify against in dry-run:
                # the executor's ok is the verification, stated as such.
                verified = {"verified": bool(result.get("ok")),
                            "reason": "dry-run — no real screen; action "
                                      "logged only, nothing verified "
                                      "against pixels"}
                after = _perc.perceive_screen(use_vision=False)
                after_path = after.get("path")
            else:
                after = _perc.perceive_screen(use_vision=False)
                after_path = after.get("path")
                verified = _rec.verify_action(
                    before, after, expected=step.get("expected", ""))
            self._log("action", intent=intent,
                      target=str(step.get("target")),
                      ok=bool(result.get("ok")) and verified["verified"],
                      result=verified["reason"])
            if self.session is not None:
                self.session.record_step(
                    "%s (%s)" % (step["name"], approach), intent=intent,
                    before_path=before_path, after_path=after_path,
                    outcome=verified["reason"],
                    ok=verified["verified"])
            if verified["verified"]:
                _om.record_timing(self.site, step.get("tool", "mouse"),
                                  time.time() - started)
                _om.record_outcome(self.site, plan.get("goal", ""),
                                   approach, True, verified["reason"])
                # Action journal (#181): record the action + its
                # inverse so one-click Undo can invert it later.
                _undo.record_journal(
                    action="step:%s" % step.get("tool", "mouse"),
                    target=str(step.get("target", "")),
                    intent=intent,
                    inverse=self._journal_inverse(step, snapshot),
                    snapshot_id=(snapshot or {}).get("snapshot_id"),
                    extra={"goal": plan.get("goal", ""),
                           "step": step.get("name", ""),
                           "approach": approach})
                _planner.mark_step(plan, n, "done", verified["reason"])
                return {"ok": True, "step": n, "verified": True,
                        "attempts": step["attempts"]}
            # Failed: classify, then recover (v3b #23, #16, #15).
            failure = _rec.classify_failure(
                str(result.get("error", "")), before.get("description", ""),
                after.get("description", ""), step.get("expected", ""))
            _om.record_outcome(self.site, plan.get("goal", ""),
                               approach, False, failure)
            moves = _rec.recovery_moves_for(failure)
            recovered = False
            for move in moves:
                self._check_stop()
                applied = _rec.apply_recovery(
                    move, executor=self._recovery_executor)
                self._log("recover", intent="recover from %s with %s"
                          % (failure, move), ok=applied.get("ok"),
                          result=applied.get("description", ""))
                if applied.get("ok"):
                    recovered = True
                    break
            before = _perc.perceive_screen(use_vision=False)
            before_path = before.get("path")
            if not recovered:
                break
        # Out of approaches: escalate to Karim (v3b #12).
        _planner.mark_step(plan, n, "failed", "escalated to Karim")
        after = _perc.perceive_screen(use_vision=False)
        message = _planner.escalation_message(
            plan, step, step["attempts"],
            screenshot_path=after.get("path"))
        self._log("escalate", intent=intent,
                  target=str(step.get("target")), ok=False, result=message)
        raise Escalated(message)

    def _recovery_executor(self, move, action_tuple):
        """Run a recovery move through the human layer."""
        kind, args = action_tuple
        if kind == "hotkey":
            return _hi.press_hotkey(*args, dry_run=self.dry_run)
        if kind == "click_empty":
            return _hi.click_at(10, 10, dry_run=self.dry_run)
        if kind == "navigate_home":
            return {"ok": False, "error": "no home URL configured"}
        return {"ok": False, "error": "unknown recovery action"}

    def undo_last(self, n=1):
        """One-click Undo (#181) through this loop's live executor."""
        self._check_stop()
        return _undo.undo_last(n=n, executor=self._undo_executor)

    def run_plan(self, goal, steps=None, site=""):
        """Run a whole goal: decompose → plan.json → steps → done.

        Returns {"ok", "goal", "steps_done", "steps_failed",
        "session_id", "escalation": str|None}.
        """
        site = site or self.site
        self._check_stop()
        plan = _planner.decompose_goal(goal, site=site, steps=steps)
        _planner.write_plan(plan)
        self.session = _session.SessionRecorder(goal=goal)
        done, failed, escalation = 0, 0, None
        try:
            for step in plan["steps"]:
                self._check_stop()
                try:
                    result = self.run_step(plan, step)
                    if result.get("ok"):
                        done += 1
                    else:
                        failed += 1
                except Escalated as exc:
                    escalation = exc.message
                    failed += 1
                    break
                except Stopped:
                    raise
        except Stopped:
            plan["status"] = "stopped"
            _planner.write_plan(plan)
            self.session.finish("stopped by Karim")
            return {"ok": False, "goal": goal, "steps_done": done,
                    "steps_failed": failed,
                    "session_id": self.session.session_id,
                    "escalation": "stopped by Karim"}
        plan["status"] = "done" if failed == 0 else "failed"
        _planner.write_plan(plan)
        self.session.finish(plan["status"])
        return {"ok": failed == 0, "goal": goal, "steps_done": done,
                "steps_failed": failed,
                "session_id": self.session.session_id,
                "escalation": escalation}


def run_goal(goal, steps=None, site="", dry_run=None, confirm=None,
             executor=None):
    """One-call entry point: run a goal through the loop."""
    loop = ControlLoop(dry_run=dry_run, confirm=confirm, site=site,
                       executor=executor)
    return loop.run_plan(goal, steps=steps, site=site)
