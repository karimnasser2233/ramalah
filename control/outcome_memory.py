"""outcome_memory.py — learning from outcomes (v3b #19, #20, #22, #49).

SQLite store (control/outcomes.db, local only) with three tables:

* outcomes — site/app + goal + approach + worked/failed, so the next
  run of the same goal starts with the approach that worked last
  time (v3b #19).
* timing — measured response times per site/app/action; replaces
  fixed sleeps with learned waits (v3b #22).
* activity — the full activity log (v3b #49): every control action
  with time, intent, target and result; JSONL mirror in
  control/actions.log is kept for the existing readers.

No secrets are ever stored here: typed text is logged by length
only, exactly like the existing actions.log convention.
"""

from __future__ import annotations

import datetime
import json
import os
import sqlite3

_HERE = os.path.dirname(os.path.abspath(__file__))
_DB_PATH = os.path.join(_HERE, "outcomes.db")
_JSONL_PATH = os.path.join(_HERE, "actions.log")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS outcomes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    site TEXT NOT NULL,
    goal TEXT NOT NULL,
    approach TEXT NOT NULL,
    worked INTEGER NOT NULL,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS timing (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    site TEXT NOT NULL,
    action TEXT NOT NULL,
    seconds REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    action TEXT NOT NULL,
    intent TEXT,
    target TEXT,
    ok INTEGER NOT NULL,
    result TEXT
);
CREATE INDEX IF NOT EXISTS idx_outcomes_site_goal
    ON outcomes(site, goal);
CREATE INDEX IF NOT EXISTS idx_timing_site_action
    ON timing(site, action);
CREATE INDEX IF NOT EXISTS idx_activity_ts ON activity(ts);
"""


def _now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _connect():
    os.makedirs(_HERE, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH)
    conn.executescript(_SCHEMA)
    conn.commit()
    return conn


def db_path():
    return _DB_PATH


# ---------------------------------------------------------------------------
# Activity log (v3b #49) — SQLite + JSONL, local, searchable
# ---------------------------------------------------------------------------

def record_activity(action, intent="", target="", ok=True, result=""):
    """Log one control action (time, intent, target, result).

    Typed text must be passed as "<N chars>" by the caller — never
    the raw text. Never raises.
    Returns the row id, or None on failure.
    """
    entry = {"timestamp": _now_iso(), "action": action,
             "intent": intent or "", "target": target or "",
             "ok": bool(ok), "result": str(result)[:500]}
    try:
        conn = _connect()
        cur = conn.execute(
            "INSERT INTO activity (ts, action, intent, target, ok, result)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (entry["timestamp"], entry["action"], entry["intent"],
             entry["target"], 1 if entry["ok"] else 0, entry["result"]))
        conn.commit()
        row_id = cur.lastrowid
        conn.close()
    except Exception:  # noqa: BLE001 — logging must never crash an action
        row_id = None
    try:
        with open(_JSONL_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass
    return row_id


def search_activity(query="", action="", limit=50):
    """Search the activity log (newest first). Returns a list of dicts."""
    try:
        conn = _connect()
        sql = ("SELECT ts, action, intent, target, ok, result FROM activity")
        clauses, params = [], []
        if action:
            clauses.append("action = ?")
            params.append(action)
        if query:
            clauses.append("(intent LIKE ? OR target LIKE ? OR result LIKE ?)")
            params.extend(["%%%s%%" % query] * 3)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, int(limit)))
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        return [{"ts": r[0], "action": r[1], "intent": r[2],
                 "target": r[3], "ok": bool(r[4]), "result": r[5]}
                for r in rows]
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------------------
# Outcome memory (v3b #19)
# ---------------------------------------------------------------------------

def record_outcome(site, goal, approach, worked, detail=""):
    """Record whether an approach worked for a site+goal."""
    try:
        conn = _connect()
        conn.execute(
            "INSERT INTO outcomes (ts, site, goal, approach, worked, detail)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (_now_iso(), site or "", goal or "", approach or "",
             1 if worked else 0, str(detail)[:500]))
        conn.commit()
        conn.close()
        return True
    except Exception:  # noqa: BLE001
        return False


def best_approach(site, goal):
    """The approach with the best success rate for this site+goal,
    or None when nothing is recorded yet. The planner starts here."""
    try:
        conn = _connect()
        row = conn.execute(
            "SELECT approach, SUM(worked), COUNT(*) FROM outcomes "
            "WHERE site = ? AND goal = ? GROUP BY approach "
            "ORDER BY SUM(worked) DESC, COUNT(*) DESC LIMIT 1",
            (site or "", goal or "")).fetchone()
        conn.close()
        if not row or row[2] == 0:
            return None
        return {"approach": row[0], "successes": row[1],
                "attempts": row[2]}
    except Exception:  # noqa: BLE001
        return None


def outcome_history(site="", goal="", limit=20):
    """Recent outcomes, newest first."""
    try:
        conn = _connect()
        sql = ("SELECT ts, site, goal, approach, worked, detail "
               "FROM outcomes")
        clauses, params = [], []
        if site:
            clauses.append("site = ?")
            params.append(site)
        if goal:
            clauses.append("goal = ?")
            params.append(goal)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(max(1, int(limit)))
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        return [{"ts": r[0], "site": r[1], "goal": r[2],
                 "approach": r[3], "worked": bool(r[4]), "detail": r[5]}
                for r in rows]
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------------------
# Timing calibration (v3b #22) — learned waits, not fixed sleeps
# ---------------------------------------------------------------------------

def record_timing(site, action, seconds):
    """Record how long an action actually took on a site/app."""
    try:
        conn = _connect()
        conn.execute(
            "INSERT INTO timing (ts, site, action, seconds)"
            " VALUES (?, ?, ?, ?)",
            (_now_iso(), site or "", action or "", float(seconds)))
        conn.commit()
        conn.close()
        return True
    except Exception:  # noqa: BLE001
        return False


def calibrated_wait(site, action, default=2.0, percentile=90):
    """Learned wait for a site+action: the recorded p90 (or the
    median when few samples exist), clamped to [0.5, 15] seconds.
    Falls back to ``default`` when nothing is recorded yet."""
    try:
        conn = _connect()
        rows = conn.execute(
            "SELECT seconds FROM timing WHERE site = ? AND action = ? "
            "ORDER BY seconds",
            (site or "", action or "")).fetchall()
        conn.close()
        values = [r[0] for r in rows if r[0] is not None]
        if not values:
            return float(default)
        if len(values) < 3:
            values.sort()
            wait = values[len(values) // 2]
        else:
            idx = min(len(values) - 1,
                      int(len(values) * percentile / 100.0))
            wait = sorted(values)[idx]
        return max(0.5, min(15.0, float(wait) * 1.2))
    except Exception:  # noqa: BLE001
        return float(default)
