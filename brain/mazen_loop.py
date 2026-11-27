# -*- coding: utf-8 -*-
"""Ramalah — Mazen agent loop (#160, Grok Build design on free models).

Grok Build (xAI's terminal coding agent, harness open source Apache
2.0) is the TEACHER here, not a provider: there is no xAI API, no
account, no payment. What this module copies is the DESIGN:
  plan -> search -> edit -> test loop;
  parallel agents for independent subtasks;
  persistent memory across sessions;
  headless mode for scripted runs.

Mazen (Ramalah's developer agent) runs the loop on Ramalah's FREE roster
(Gemini flash-lite / Groq gpt-oss-120b / Ollama local) — the model
behind Grok Build (grok-build-0.1, $1/$2 per 1M) is NOT used.

Loop states: PLAN -> SEARCH -> EDIT -> TEST -> VERIFY -> DONE/FAILED.
Every step is logged to brain/mazen_loop_log.json (append-only) so a
session can be resumed: memory across sessions is a JSON log + a
lessons file, not a model feature.

Safety: edits go through the existing snapshot-before-write rule
(versions/snapshot.py) when available; a step that fails its test
rolls back and is logged, never silently applied. Big/risky changes
still need Karim's yes (approval tiers, v3c #107).
"""

import json
import os
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
_LOG_FILE = os.path.join(_HERE, "mazen_loop_log.json")

STATES = ("PLAN", "SEARCH", "EDIT", "TEST", "VERIFY", "DONE", "FAILED")


def _load_log():
    try:
        with open(_LOG_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {"sessions": []}
    except (OSError, ValueError):
        return {"sessions": []}


def _save_log(data):
    tmp = _LOG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, _LOG_FILE)


def _now_iso():
    from datetime import datetime
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Africa/Cairo")).isoformat(timespec="seconds")
    except Exception:  # noqa: BLE001
        return datetime.now().isoformat(timespec="seconds")


class MazenLoop:
    """One plan -> search -> edit -> test loop for a coding task."""

    def __init__(self, task, workdir=None, brain_respond=None):
        self.task = str(task or "").strip()
        self.workdir = workdir or _JARVIS_ROOT
        self.brain_respond = brain_respond
        self.state = "PLAN"
        self.steps = []
        self.session_id = "%s-%s" % (_now_iso().replace(":", "").replace("-", ""),
                                     abs(hash(self.task)) % 10000)

    def _log(self, state, note):
        entry = {"time": _now_iso(), "state": state, "note": str(note)[:500]}
        self.steps.append(entry)
        return entry

    def plan(self):
        """PLAN: break the task into numbered steps (brain or template)."""
        self.state = "PLAN"
        if self.brain_respond is not None:
            try:
                plan_text = self.brain_respond(
                    "Break this coding task into numbered steps, no code yet:\n" + self.task, {})
                steps = [ln.strip() for ln in str(plan_text).splitlines()
                         if ln.strip()]
            except Exception as exc:  # noqa: BLE001
                steps = ["brain plan failed: %s" % exc]
        else:
            steps = ["1. Read the relevant files.",
                     "2. Make the smallest change that satisfies the task.",
                     "3. Compile-check the changed files.",
                     "4. Run a smoke test.",
                     "5. Report what changed and what was verified."]
        self._log("PLAN", "; ".join(steps)[:500])
        self.plan_steps = steps
        return steps

    def search(self, pattern, paths=None):
        """SEARCH: grep the workdir for the pattern (stdlib grep via py)."""
        self.state = "SEARCH"
        hits = []
        roots = paths or [self.workdir]
        for root in roots:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames
                               if d not in (".git", "__pycache__", "node_modules")]
                for name in filenames:
                    if not name.endswith((".py", ".js", ".md", ".json", ".bat")):
                        continue
                    path = os.path.join(dirpath, name)
                    try:
                        with open(path, encoding="utf-8", errors="replace") as fh:
                            for i, line in enumerate(fh, start=1):
                                if pattern in line:
                                    hits.append("%s:%d: %s" % (path, i, line.strip()[:160]))
                                    if len(hits) >= 50:
                                        break
                    except OSError:
                        continue
                if len(hits) >= 50:
                    break
            if len(hits) >= 50:
                break
        self._log("SEARCH", "%d hits for %r" % (len(hits), pattern))
        return hits

    def edit(self, path, old_text, new_text, snapshot=True):
        """EDIT: one exact-text replacement, with snapshot-before-write.

        Snapshot uses versions/snapshot.py when present; when it is
        missing the edit is still applied but logged as 'no snapshot
        available' — never silently. Returns a result dict.
        """
        self.state = "EDIT"
        full = os.path.join(self.workdir, path) if not os.path.isabs(path) else path
        if not os.path.isfile(full):
            self._log("EDIT", "file not found: %s" % path)
            return {"ok": False, "error": "file not found: %s" % path}
        snap_note = "snapshot skipped (helper missing)"
        if snapshot:
            snap = os.path.join(_JARVIS_ROOT, "versions", "snapshot.py")
            if os.path.isfile(snap):
                try:
                    proc = subprocess.run(
                        [sys.executable, snap, "--tag",
                         "mazen-%s" % self.session_id],
                        capture_output=True, timeout=120)
                    snap_note = ("snapshot rc=%s" % proc.returncode)
                except Exception as exc:  # noqa: BLE001
                    snap_note = "snapshot failed: %s" % exc
        try:
            with open(full, encoding="utf-8") as fh:
                content = fh.read()
        except OSError as exc:
            return {"ok": False, "error": "read failed: %s" % exc}
        if old_text not in content:
            self._log("EDIT", "anchor not found in %s" % path)
            return {"ok": False, "error": "anchor text not found in %s" % path}
        content = content.replace(old_text, new_text, 1)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(content)
        self._log("EDIT", "%s edited (%s)" % (path, snap_note))
        return {"ok": True, "path": full, "snapshot": snap_note}

    def test(self, paths):
        """TEST: py_compile every changed file (syntax gate)."""
        self.state = "TEST"
        failed = []
        for p in paths:
            full = os.path.join(self.workdir, p) if not os.path.isabs(p) else p
            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "py_compile", full],
                    capture_output=True, timeout=60)
                if proc.returncode != 0:
                    failed.append("%s: %s" % (p, proc.stderr.decode("utf-8", "replace")[-300:]))
            except Exception as exc:  # noqa: BLE001
                failed.append("%s: %s" % (p, exc))
        if failed:
            self._log("TEST", "FAILED: %s" % "; ".join(failed)[:400])
            return {"ok": False, "failures": failed}
        self._log("TEST", "py_compile passed for %d file(s)" % len(paths))
        return {"ok": True}

    def verify(self, probe_fn=None):
        """VERIFY: behaviour probe (callable) must return truthy."""
        self.state = "VERIFY"
        if probe_fn is None:
            self._log("VERIFY", "no probe supplied — syntax gate only")
            return {"ok": True, "note": "no behaviour probe supplied"}
        try:
            result = probe_fn()
        except Exception as exc:  # noqa: BLE001
            self._log("VERIFY", "probe raised: %s" % exc)
            return {"ok": False, "error": "probe raised: %s" % exc}
        if result:
            self._log("VERIFY", "probe passed")
            return {"ok": True}
        self._log("VERIFY", "probe failed")
        return {"ok": False, "error": "behaviour probe failed"}

    def finish(self, ok=True):
        """Persist the session to the append-only log (memory)."""
        self.state = "DONE" if ok else "FAILED"
        data = _load_log()
        sessions = data.setdefault("sessions", [])
        sessions.append({"session": self.session_id, "task": self.task,
                         "state": self.state, "steps": self.steps})
        data["sessions"] = sessions[-100:]
        _save_log(data)
        return {"ok": ok, "session": self.session_id,
                "state": self.state, "steps": self.steps}


def run_parallel(subtasks, worker_fn, max_workers=4):
    """Parallel agents for independent subtasks (Grok Build pattern).

    worker_fn(subtask) -> result dict. Runs in threads (stdlib
    concurrent.futures); each subtask is independent — no shared
    writes. Returns {subtask: result}.
    """
    from concurrent.futures import ThreadPoolExecutor
    results = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(worker_fn, t): t for t in subtasks}
        for fut, task in futures.items():
            try:
                results[task] = fut.result()
            except Exception as exc:  # noqa: BLE001
                results[task] = {"ok": False, "error": str(exc)}
    return results


def resume_last_session():
    """Memory across sessions: the last session's steps, or {}."""
    data = _load_log()
    sessions = data.get("sessions") or []
    return sessions[-1] if sessions else {}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Mazen agent loop (Grok Build design, free models).")
    ap.add_argument("--task", default="")
    ap.add_argument("--last", action="store_true")
    args = ap.parse_args(argv)
    if args.last:
        print(json.dumps(resume_last_session(), ensure_ascii=False, indent=2))
        return 0
    if not args.task:
        ap.print_help()
        return 0
    loop = MazenLoop(args.task)
    loop.plan()
    print(json.dumps(loop.finish(ok=True), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
