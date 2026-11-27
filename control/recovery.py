"""recovery.py — verify, classify, retry differently, recover (v3b #14–16, #23).

* verify_every_action: after each action, a fresh perception check
  against the expected outcome — a step is only done when the check
  passes (v3b #14).
* Failure classification first (v3b #23): element_moved /
  still_loading / wrong_window / challenge_shown / element_disabled /
  network_error / unknown. The label decides the recovery.
* Retry differently, never identically (v3b #15): the loop records
  which approaches were tried and never repeats one.
* Recovery playbook (v3b #16): a library of get-unstuck moves, each
  tied to a screen state.
"""

from __future__ import annotations

import os
import re
import time

# ---------------------------------------------------------------------------
# Failure classes (v3b #23)
# ---------------------------------------------------------------------------

FAILURE_CLASSES = (
    "element_moved",
    "still_loading",
    "wrong_window",
    "challenge_shown",
    "element_disabled",
    "network_error",
    "unknown",
)

_CHALLENGE_MARKERS = (
    "captcha", "verify you are human", "i'm not a robot",
    "are you a robot", "bot check", "human verification",
    "verify your identity", "unusual traffic", "access denied",
    "cloudflare", "please verify",
)

_NETWORK_MARKERS = (
    "no internet", "offline", "connection refused", "timed out",
    "err_connection", "dns", "network error", "failed to load",
    "page cannot be displayed",
)


def classify_failure(error_text="", before_desc="", after_desc="",
                     expected=""):
    """Name the failure before fixing it (v3b #23).

    Heuristics over the error text + before/after screen descriptions.
    Returns one of FAILURE_CLASSES. Never raises.
    """
    text = " ".join(str(x or "") for x in
                    (error_text, before_desc, after_desc)).lower()
    if any(m in text for m in _CHALLENGE_MARKERS):
        return "challenge_shown"
    if any(m in text for m in _NETWORK_MARKERS):
        return "network_error"
    if "loading" in text or "still loading" in text:
        return "still_loading"
    if "not found" in text or "no such element" in text \
            or "stale" in text or "moved" in text:
        return "element_moved"
    if "disabled" in text or "not clickable" in text \
            or "not interactable" in text:
        return "element_disabled"
    if "wrong window" in text or "foreground" in text:
        return "wrong_window"
    if before_desc and after_desc and before_desc.strip() == after_desc.strip():
        # The screen did not change at all: most often still loading,
        # or the click landed on the wrong target.
        return "still_loading"
    return "unknown"


# ---------------------------------------------------------------------------
# Verification (v3b #14)
# ---------------------------------------------------------------------------

def verify_action(before, after, expected=""):
    """Check whether an action had its expected effect.

    ``before``/``after`` are perception dicts (see perception.py) or
    plain description strings. Returns {"ok", "verified", "reason"}.
    A step is only marked done when verified is True.
    """
    def _desc(x):
        if isinstance(x, dict):
            return str(x.get("description") or "")
        return str(x or "")

    b, a = _desc(before), _desc(after)
    if not a and not b:
        return {"ok": False, "verified": False,
                "reason": "no screen description available to verify against"}
    if b.strip() and a.strip() and b.strip() == a.strip():
        return {"ok": True, "verified": False,
                "reason": "nothing changed on screen after the action"}
    if expected:
        if expected.strip().lower() in a.lower():
            return {"ok": True, "verified": True,
                    "reason": "expected outcome visible: %s" % expected}
        return {"ok": True, "verified": False,
                "reason": "expected outcome not visible: %s" % expected}
    return {"ok": True, "verified": True,
            "reason": "screen changed after the action"}


# ---------------------------------------------------------------------------
# Retry policy (v3b #15)
# ---------------------------------------------------------------------------

#: Approaches in the order the loop tries them. A retry must change
#: something — never the identical action twice.
APPROACHES = (
    "direct",            # click/type the target as planned
    "scroll_into_view",  # scroll first, then act
    "keyboard",          # Tab to it / shortcut instead of the mouse
    "wait_longer",       # wait for load/animation, then act
    "parent_menu",       # open the parent menu/dialog first
    "dom_action",        # browser accessibility-tree action (CDP)
    "replan",            # re-perceive and rebuild the step
)


class RetryPolicy:
    """Tracks tried approaches for one step; hands out the next
    untried one. ``max_attempts`` counts distinct approaches, not
    identical repeats."""

    def __init__(self, max_attempts=3):
        self.max_attempts = max(1, int(max_attempts))
        self.tried = []

    def next_approach(self):
        """Return the next untried approach, or None when exhausted."""
        if len(self.tried) >= self.max_attempts:
            return None
        for approach in APPROACHES:
            if approach not in self.tried:
                self.tried.append(approach)
                return approach
        return None

    def record(self, approach):
        if approach not in self.tried:
            self.tried.append(approach)

    def exhausted(self):
        return len(self.tried) >= self.max_attempts

    def summary(self):
        return {"tried": list(self.tried),
                "max_attempts": self.max_attempts,
                "exhausted": self.exhausted()}


# ---------------------------------------------------------------------------
# Recovery playbook (v3b #16)
# ---------------------------------------------------------------------------

#: move -> (human-readable description, what it does)
RECOVERY_MOVES = {
    "esc": ("Press Esc to close a stray dialog/menu.",
            "hotkey", ("esc",)),
    "alt_tab_back": ("Alt+Tab back to the expected window.",
                     "hotkey", ("alt", "tab")),
    "browser_back": ("Browser Back to the last known-good page.",
                     "hotkey", ("alt", "left")),
    "reload": ("Reload the page (Ctrl+R) — a stalled load.",
               "hotkey", ("ctrl", "r")),
    "wait_5s": ("Wait 5 seconds for a slow load/animation.",
                "wait", (5.0,)),
    "click_empty_space": ("Click empty space to dismiss a menu/popover.",
                          "click_empty", ()),
    "home": ("Go to the site home / known-good URL.",
             "navigate_home", ()),
    "close_tab": ("Close the stray tab (Ctrl+W).",
                  "hotkey", ("ctrl", "w")),
}

#: Which recovery move fits which failure class (first match wins).
RECOVERY_BY_FAILURE = {
    "still_loading": ["wait_5s", "reload"],
    "wrong_window": ["alt_tab_back", "esc"],
    "element_moved": ["reload", "wait_5s"],
    "element_disabled": ["wait_5s", "esc"],
    "challenge_shown": ["esc"],  # then HAND OFF to Karim — never solve
    "network_error": ["wait_5s", "reload"],
    "unknown": ["esc", "wait_5s", "browser_back"],
}


def recovery_moves_for(failure_class):
    """Recovery moves for a failure class, in preference order."""
    return list(RECOVERY_BY_FAILURE.get(failure_class,
                                        RECOVERY_BY_FAILURE["unknown"]))


def describe_move(move):
    """Human-readable description of a recovery move."""
    entry = RECOVERY_MOVES.get(move)
    return entry[0] if entry else "Unknown recovery move: %s" % move


def apply_recovery(move, executor=None):
    """Apply one recovery move.

    ``executor`` is an optional callable(move_name, action_tuple) the
    control loop supplies so the move actually runs on the machine.
    Without an executor the move is only described (dry-run safe).
    Returns {"ok", "move", "description", "executed"}.
    """
    entry = RECOVERY_MOVES.get(move)
    if entry is None:
        return {"ok": False, "error": "unknown recovery move: %s" % move,
                "move": move, "executed": False}
    description, kind, args = entry
    executed = False
    if executor is not None:
        try:
            if kind == "wait":
                time.sleep(float(args[0]))
                executed = True
            else:
                executor(move, (kind, args))
                executed = True
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "recovery failed: %s" % exc,
                    "move": move, "description": description,
                    "executed": False}
    return {"ok": True, "move": move, "description": description,
            "executed": executed}
