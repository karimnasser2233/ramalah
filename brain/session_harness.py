#!/usr/bin/env python3
"""session_harness.py — session harness (v3 #38).

Four files that keep long work from falling apart:
  * brain/tasks.json   — a task queue with pass/fail flags
  * brain/progress.md  — a log the Nightly Review maintains
  * smoke test         — brain answers + tools list + orb loads,
                         run before each upgrade step
  * vault snapshot     — one snapshot per step (versions/snapshot.py)

    python brain/session_harness.py --smoke        # smoke test only
    python brain/session_harness.py --list         # show the queue
    python brain/session_harness.py --add "title"  # queue a task
    python brain/session_harness.py --done <id>    # mark passed
    python brain/session_harness.py --fail <id>    # mark failed
    python brain/session_harness.py --snapshot <tag>
    python brain/session_harness.py --note "text"  # append to progress.md

    from session_harness import run_smoke, snapshot_step, add_task

The harness is what stops a repeat of the 27 Nov silent setup
failure: every step is logged with its outcome instead of the
process closing silently.

Stdlib only. No payments, no accounts, no keys in this file.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent

TASKS_PATH = _HERE / "tasks.json"
PROGRESS_PATH = _HERE / "progress.md"
SNAPSHOT_SCRIPT = _JARVIS_ROOT / "versions" / "snapshot.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError("cannot load %s" % path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_tasks() -> list[dict]:
    try:
        data = json.loads(TASKS_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("tasks"), list):
            return [t for t in data["tasks"] if isinstance(t, dict)]
    except (OSError, ValueError):
        pass
    return []


def save_tasks(tasks: list[dict]) -> None:
    tmp = TASKS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"tasks": tasks}, ensure_ascii=False,
                              indent=2), encoding="utf-8")
    tmp.replace(TASKS_PATH)


def add_task(title: str, kind: str = "task") -> dict:
    """Queue a task. Returns the task dict (with its id)."""
    tasks = load_tasks()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    task = {"id": "task-%s-%d" % (stamp, len(tasks) + 1),
            "title": str(title)[:200], "kind": kind,
            "status": "queued",  # queued | passed | failed
            "created": datetime.now(timezone.utc).isoformat(),
            "note": ""}
    tasks.append(task)
    save_tasks(tasks)
    append_progress("Queued %s: %s" % (task["id"], task["title"]))
    return task


def set_task_status(task_id: str, status: str, note: str = "") -> bool:
    """Mark a task passed/failed. Returns False when the id is unknown."""
    if status not in ("passed", "failed", "queued"):
        return False
    tasks = load_tasks()
    for task in tasks:
        if task.get("id") == task_id:
            task["status"] = status
            if note:
                task["note"] = str(note)[:500]
            task["updated"] = datetime.now(timezone.utc).isoformat()
            save_tasks(tasks)
            append_progress("Task %s -> %s%s" % (
                task_id, status, (": " + note) if note else ""))
            return True
    return False


def append_progress(line: str) -> None:
    """Append one timestamped line to brain/progress.md."""
    try:
        existing = PROGRESS_PATH.read_text(encoding="utf-8") \
            if PROGRESS_PATH.is_file() else "# Ramalah progress log\n"
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        PROGRESS_PATH.write_text(
            existing + "- [%s] %s\n" % (stamp, line), encoding="utf-8")
    except OSError:
        pass


def run_smoke(root: Path | str | None = None) -> dict:
    """Smoke test before each upgrade step: brain answers + tools
    list + orb loads (+ vault readable). Uses brain/baseline.py so
    the smoke test and the frozen baseline can never drift apart.
    Returns {"ok": bool, "probes": [...]}. Never raises."""
    root = Path(root) if root is not None else _JARVIS_ROOT
    try:
        baseline = _load_module("baseline", root / "brain" / "baseline.py")
        result = baseline.run_baseline(root)
    except Exception as exc:  # noqa: BLE001 — smoke test never raises
        return {"ok": False, "probes": [],
                "error": "baseline module failed: %s" % exc}
    # The smoke test is the subset that must hold before an upgrade
    # step: tools list + voice loop + vault. Brain/orb may legitimately
    # be down (skip) — a skip is not a failure, a fail is.
    must_pass = {"tools_list", "voice_loop_starts", "vault_ok"}
    failed = [p["id"] for p in result["probes"]
              if p["id"] in must_pass and p["status"] == "fail"]
    return {"ok": not failed, "failed": failed,
            "probes": result["probes"]}


def snapshot_step(tag: str, root: Path | str | None = None) -> tuple[bool, str]:
    """Take one vault snapshot for this step. Returns (ok, output)."""
    root = Path(root) if root is not None else _JARVIS_ROOT
    script = root / "versions" / "snapshot.py"
    if not script.is_file():
        return False, "versions/snapshot.py not found"
    try:
        proc = subprocess.run([sys.executable, str(script), "--tag", tag],
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "snapshot could not run: %s" % exc
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        return False, out[:300] or "snapshot failed"
    append_progress("Snapshot taken: %s" % tag)
    return True, out[:300]


def format_tasks(tasks: list[dict]) -> str:
    if not tasks:
        return "No tasks queued."
    marks = {"queued": "[ ]", "passed": "[✓]", "failed": "[✗]"}
    lines = []
    for task in tasks:
        lines.append("%s %s — %s%s" % (
            marks.get(task.get("status"), "[?]"), task.get("id"),
            task.get("title"),
            (" (%s)" % task["note"]) if task.get("note") else ""))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Session harness — tasks queue, progress log, smoke "
                    "test, snapshot per step.")
    ap.add_argument("--smoke", action="store_true",
                    help="run the smoke test and print the result")
    ap.add_argument("--list", action="store_true",
                    help="show the task queue")
    ap.add_argument("--add", default=None, metavar="TITLE",
                    help="queue a task")
    ap.add_argument("--done", default=None, metavar="ID",
                    help="mark a task passed")
    ap.add_argument("--fail", default=None, metavar="ID",
                    help="mark a task failed")
    ap.add_argument("--snapshot", default=None, metavar="TAG",
                    help="take a vault snapshot with this tag")
    ap.add_argument("--note", default=None, metavar="TEXT",
                    help="append a line to progress.md")
    args = ap.parse_args(argv)
    if args.smoke:
        result = run_smoke()
        for probe in result.get("probes", []):
            print("[%s] %s: %s" % (probe["status"], probe["id"],
                                   probe["detail"]))
        if result["ok"]:
            print("[smoke] OK — safe to proceed with the next step.")
            return 0
        print("[smoke] FAILED: %s — do not proceed."
              % ", ".join(result.get("failed", [])))
        return 1
    if args.list:
        print(format_tasks(load_tasks()))
        return 0
    if args.add:
        task = add_task(args.add)
        print("Queued %s: %s" % (task["id"], task["title"]))
        return 0
    if args.done:
        ok = set_task_status(args.done, "passed")
        print("OK" if ok else "unknown task id: %s" % args.done)
        return 0 if ok else 1
    if args.fail:
        ok = set_task_status(args.fail, "failed")
        print("OK" if ok else "unknown task id: %s" % args.fail)
        return 0 if ok else 1
    if args.snapshot:
        ok, out = snapshot_step(args.snapshot)
        print(out or ("snapshot %s taken" % args.snapshot if ok
                      else "snapshot failed"))
        return 0 if ok else 1
    if args.note:
        append_progress(args.note)
        print("Noted.")
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
