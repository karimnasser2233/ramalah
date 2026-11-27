#!/usr/bin/env python3
"""freeze.py — emergency stop for self-development (scope item #174).

One button (dashboard + Telegram command + hotkey) that instantly
freezes ALL self-improvement activity — self-heal, self-upgrade,
nightly lessons, proposal generation, maintenance autopilot — with
a visible "FROZEN" state on the dashboard. Nothing autonomous runs
until Karim unfreezes it.

    python brain/freeze.py --freeze [--reason "..."] [--source cli]
    python brain/freeze.py --unfreeze [--source cli]
    python brain/freeze.py --status
    python brain/freeze.py --toggle

    from freeze import is_frozen, freeze, unfreeze, status

State file: brain/selfdev_freeze.json
    {"frozen": bool, "frozen_at": ISO, "frozen_by": source,
     "reason": "...", "unfrozen_at": ISO, "unfrozen_by": source}
Audit log: brain/freeze_log.jsonl — one JSON object per line, every
freeze/unfreeze with timestamp + source. The audit log is append-only.

Every autonomous entry point checks is_frozen() FIRST, before doing
anything (self_upgrade, nightly_review, diagnosis CLI, maintenance
autopilot — and proposal generation, which runs inside self_upgrade).
The check is a file read, so it works even when the brain is down.
A frozen run exits 0 with a plain "FROZEN" message — a freeze must
never look like a crash.

Wiring that lives OUTSIDE this file (patch specs in the Batch D
report — Batch G renders the dashboard panel, the Telegram gateway
owns /freeze + /unfreeze, the desktop shell owns the hotkey):
  * dashboard: read brain/selfdev_freeze.json, show a FROZEN banner
    + Freeze/Unfreeze button (calls this CLI).
  * Telegram: /freeze and /unfreeze commands call this CLI with
    --source telegram.
  * hotkey: a global hotkey calls `python brain/freeze.py --toggle`.

Stdlib only. No payments, no accounts, no keys in this file.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent

FREEZE_PATH = _HERE / "selfdev_freeze.json"
FREEZE_LOG_PATH = _HERE / "freeze_log.jsonl"


def _freeze_path(root: Path | None = None) -> Path:
    return (Path(root) / "brain" / "selfdev_freeze.json") \
        if root is not None else FREEZE_PATH


def _log_path(root: Path | None = None) -> Path:
    return (Path(root) / "brain" / "freeze_log.jsonl") \
        if root is not None else FREEZE_LOG_PATH


def _read_state(root: Path | None = None) -> dict:
    path = _freeze_path(root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {"frozen": False}


def _write_state(state: dict, root: Path | None = None) -> None:
    path = _freeze_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    tmp.replace(path)


def _append_log(event: str, source: str, reason: str = "",
                root: Path | None = None) -> None:
    """Append one audit line. Never raises."""
    try:
        entry = {"at": datetime.now(timezone.utc).isoformat(),
                 "event": event, "source": source, "reason": reason}
        with _log_path(root).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def is_frozen(root: Path | None = None) -> bool:
    """True when self-development is frozen. Never raises."""
    try:
        return bool(_read_state(root).get("frozen"))
    except Exception:  # noqa: BLE001 — a missing/corrupt file = not frozen
        return False


def status(root: Path | None = None) -> dict:
    """Full freeze state (for the dashboard banner + CLI --status)."""
    state = _read_state(root)
    return {"frozen": bool(state.get("frozen")),
            "frozen_at": state.get("frozen_at"),
            "frozen_by": state.get("frozen_by"),
            "reason": state.get("reason", ""),
            "unfrozen_at": state.get("unfrozen_at"),
            "unfrozen_by": state.get("unfrozen_by")}


def freeze(source: str = "cli", reason: str = "",
           root: Path | None = None) -> dict:
    """Freeze ALL self-improvement activity. Returns the new state."""
    state = _read_state(root)
    state.update({"frozen": True,
                  "frozen_at": datetime.now(timezone.utc).isoformat(),
                  "frozen_by": source,
                  "reason": reason or ""})
    state.pop("unfrozen_at", None)
    state.pop("unfrozen_by", None)
    _write_state(state, root)
    _append_log("freeze", source, reason, root)
    return status(root)


def unfreeze(source: str = "cli", reason: str = "",
             root: Path | None = None) -> dict:
    """Unfreeze self-improvement activity. Returns the new state."""
    state = _read_state(root)
    state.update({"frozen": False,
                  "unfrozen_at": datetime.now(timezone.utc).isoformat(),
                  "unfrozen_by": source})
    if reason:
        state["reason"] = reason
    _write_state(state, root)
    _append_log("unfreeze", source, reason, root)
    return status(root)


def toggle(source: str = "cli", reason: str = "",
           root: Path | None = None) -> dict:
    """Flip the freeze state (for the hotkey). Returns the new state."""
    if is_frozen(root):
        return unfreeze(source, reason, root)
    return freeze(source, reason, root)


def format_status(state: dict) -> str:
    """One plain-Arabic line describing the state."""
    if state["frozen"]:
        line = "التطوير الذاتي: مجمّد (FROZEN)"
        if state.get("frozen_at"):
            line += " — من %s" % state["frozen_at"][:16].replace("T", " ")
        if state.get("frozen_by"):
            line += " — بواسطة %s" % state["frozen_by"]
        if state.get("reason"):
            line += " — السبب: %s" % state["reason"]
        return line + ". مفيش حاجة مستقلة هتشتغل لحد ما كريم يفك التجميد."
    line = "التطوير الذاتي: شغال."
    if state.get("unfrozen_at"):
        line += " آخر فك تجميد %s بواسطة %s." % (
            state["unfrozen_at"][:16].replace("T", " "),
            state.get("unfrozen_by") or "؟")
    return line


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Emergency stop for self-development — freeze or "
                    "unfreeze all autonomous self-improvement.")
    ap.add_argument("--freeze", action="store_true",
                    help="freeze all self-improvement now")
    ap.add_argument("--unfreeze", action="store_true",
                    help="unfreeze self-improvement")
    ap.add_argument("--toggle", action="store_true",
                    help="flip the freeze state (hotkey)")
    ap.add_argument("--status", action="store_true",
                    help="print the current freeze state")
    ap.add_argument("--reason", default="",
                    help="why (recorded in the audit log)")
    ap.add_argument("--source", default="cli",
                    help="who froze/unfroze (cli, telegram, dashboard, "
                         "hotkey)")
    ap.add_argument("--json", action="store_true",
                    help="print the raw JSON state")
    args = ap.parse_args(argv)
    if args.freeze:
        state = freeze(args.source, args.reason)
    elif args.unfreeze:
        state = unfreeze(args.source, args.reason)
    elif args.toggle:
        state = toggle(args.source, args.reason)
    else:
        state = status()
    if args.json:
        print(json.dumps(state, ensure_ascii=False, indent=2))
    else:
        print(format_status(state))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
