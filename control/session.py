"""session.py — session replay (v3b #18).

Every control session is recorded under control/sessions/<id>/:
screenshots before/after each action, the action itself, the stated
intent, and the outcome — as one session.json plus the PNG files.
When a task fails, the recording replays step by step to find the
exact moment it went wrong.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import uuid

_HERE = os.path.dirname(os.path.abspath(__file__))
_SESSIONS_DIR = os.path.join(_HERE, "sessions")


def sessions_dir():
    return _SESSIONS_DIR


class SessionRecorder:
    """Records one control session to control/sessions/<id>/."""

    def __init__(self, goal="", session_id=None):
        self.session_id = session_id or uuid.uuid4().hex[:12]
        self.goal = goal or ""
        self.started = datetime.datetime.now(datetime.timezone.utc)
        self.dir = os.path.join(_SESSIONS_DIR, self.session_id)
        os.makedirs(self.dir, exist_ok=True)
        self.steps = []
        self._save()

    def _meta(self):
        return {"session_id": self.session_id, "goal": self.goal,
                "started": self.started.isoformat(),
                "steps": self.steps}

    def _save(self):
        try:
            with open(os.path.join(self.dir, "session.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(self._meta(), fh, ensure_ascii=False, indent=2)
        except Exception:  # noqa: BLE001 — recording must never crash work
            pass

    def record_step(self, action, intent="", before_path=None,
                    after_path=None, outcome="", ok=None):
        """Record one step. Screenshot paths are copied into the
        session dir (before_###.png / after_###.png) so the replay is
        self-contained."""
        n = len(self.steps) + 1
        entry = {"n": n, "action": action, "intent": intent or "",
                 "outcome": outcome or "", "ok": ok,
                 "ts": datetime.datetime.now(
                     datetime.timezone.utc).isoformat()}
        for label, src in (("before", before_path), ("after", after_path)):
            if src and os.path.isfile(src):
                dest_name = "%s_%03d.png" % (label, n)
                try:
                    shutil.copy2(src, os.path.join(self.dir, dest_name))
                    entry[label + "_shot"] = dest_name
                except Exception:  # noqa: BLE001
                    entry[label + "_shot"] = None
            else:
                entry[label + "_shot"] = None
        self.steps.append(entry)
        self._save()
        return entry

    def finish(self, outcome=""):
        self._save()
        return {"session_id": self.session_id, "dir": self.dir,
                "steps": len(self.steps), "outcome": outcome}


def list_sessions():
    """Session ids, newest first."""
    if not os.path.isdir(_SESSIONS_DIR):
        return []
    return sorted((d for d in os.listdir(_SESSIONS_DIR)
                   if os.path.isdir(os.path.join(_SESSIONS_DIR, d))),
                  reverse=True)


def load_session(session_id):
    """Load a recorded session (meta + steps), or None."""
    path = os.path.join(_SESSIONS_DIR, session_id, "session.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return None
