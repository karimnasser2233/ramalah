# -*- coding: utf-8 -*-
"""Ramalah — business metrics (Zoie item 189).

The BUSINESS numbers — response time, enquiries/day, viewings booked,
orders, re-engaged leads, per-channel volume. (Ramalah's #42 shows
provider quota; this is the business side.)

Storage: local SQLite event log (business/data/metrics.db by default;
override with ZAKY_METRICS_DB). Every enquiry, reply, booking, order,
follow-up and re-engagement is one event with timestamp + channel +
lead id. Aggregates for today / 7d / 30d are computed from the log —
never from memory, never invented.

Response time = first-reply latency: a "reply" event carries
latency_seconds (seconds between the inbound enquiry and Ramalah's first
reply, recorded by the channel that handled it). The average here is
over recorded latencies only; with none recorded it says so plainly
instead of guessing.

Honesty rule: an empty log reports zeros with a "no events recorded
yet" note — never fake numbers.
"""

import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(_HERE, "data", "metrics.db")

EVENT_KINDS = ("enquiry", "reply", "booking", "order", "followup",
               "reengagement", "viewing_showed", "viewing_no_show",
               "viewing_rescheduled", "lead_won", "lead_lost")


def db_path():
    return os.environ.get("ZAKY_METRICS_DB") or DEFAULT_DB


def _connect(path=None):
    path = path or db_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts TEXT DEFAULT '', kind TEXT DEFAULT '',
        channel TEXT DEFAULT '', lead_id INTEGER,
        detail TEXT DEFAULT '', latency_seconds REAL
    )""")
    conn.commit()
    return conn


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def record_event(kind, channel="", lead_id=None, detail="",
                 latency_seconds=None, path=None):
    """Append one business event. Returns {"ok": True, "id": ...}."""
    if kind not in EVENT_KINDS:
        return {"ok": False, "error": "unknown event kind: %s" % kind}
    conn = _connect(path)
    try:
        cur = conn.execute(
            "INSERT INTO events (ts, kind, channel, lead_id, detail, "
            "latency_seconds) VALUES (?,?,?,?,?,?)",
            (_now_iso(), kind, channel or "", lead_id, detail or "",
             latency_seconds))
        conn.commit()
        return {"ok": True, "id": cur.lastrowid}
    finally:
        conn.close()


def _counts(conn, since_iso):
    out = {k: 0 for k in EVENT_KINDS}
    for row in conn.execute(
            "SELECT kind, COUNT(*) c FROM events WHERE ts>=? GROUP BY kind",
            (since_iso,)):
        out[row["kind"]] = row["c"]
    return out


def _per_channel(conn, since_iso):
    out = {}
    for row in conn.execute(
            "SELECT channel, kind, COUNT(*) c FROM events WHERE ts>=? "
            "GROUP BY channel, kind", (since_iso,)):
        ch = row["channel"] or "unknown"
        out.setdefault(ch, {})
        out[ch][row["kind"]] = row["c"]
    return out


def _response_time(conn, since_iso):
    rows = conn.execute(
        "SELECT latency_seconds FROM events WHERE ts>=? AND kind='reply' "
        "AND latency_seconds IS NOT NULL", (since_iso,)).fetchall()
    lat = [r["latency_seconds"] for r in rows
           if r["latency_seconds"] is not None]
    if not lat:
        return {"avg_seconds": None, "count": 0,
                "note": "no first-reply latency recorded yet"}
    return {"avg_seconds": round(sum(lat) / len(lat), 1), "count": len(lat),
            "note": ""}


def _enquiries_per_day(conn, days):
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    series = {}
    for i in range(days):
        day = (datetime.now(timezone.utc) - timedelta(days=i)).date().isoformat()
        series[day] = 0
    for row in conn.execute(
            "SELECT substr(ts,1,10) d, COUNT(*) c FROM events "
            "WHERE ts>=? AND kind='enquiry' GROUP BY d", (since,)):
        if row["d"] in series:
            series[row["d"]] = row["c"]
    return [{"date": d, "enquiries": series[d]}
            for d in sorted(series)]


def aggregates(days=7, path=None):
    """Counts + per-channel + response time for the last `days` days."""
    conn = _connect(path)
    try:
        since = (datetime.now(timezone.utc)
                 - timedelta(days=days)).isoformat()
        return {"days": days, "counts": _counts(conn, since),
                "per_channel": _per_channel(conn, since),
                "response_time": _response_time(conn, since),
                "enquiries_per_day": _enquiries_per_day(conn, days)}
    finally:
        conn.close()


def summary(path=None):
    """Today / 7d / 30d aggregates + totals. Empty log -> zeros + note."""
    conn = _connect(path)
    try:
        total = conn.execute("SELECT COUNT(*) c FROM events").fetchone()["c"]
        out = {"ok": True, "total_events": total,
               "today": aggregates(days=1, path=path),
               "last_7d": aggregates(days=7, path=path),
               "last_30d": aggregates(days=30, path=path)}
        if total == 0:
            out["note"] = ("No business events recorded yet — counts are "
                           "0 until the first enquiry, reply, booking or "
                           "order is logged. Nothing here is estimated.")
        return out
    finally:
        conn.close()


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah business metrics (item 189).")
    ap.add_argument("--record-json", action="store_true",
                    help="read one event JSON object from stdin, record it")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--summary-json", action="store_true")
    ap.add_argument("--days", type=int, default=7)
    args = ap.parse_args(argv)
    if args.record_json:
        try:
            payload = json.load(sys.stdin)
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": "bad JSON: %s" % exc},
                             ensure_ascii=False))
            return 1
        if not isinstance(payload, dict):
            print(json.dumps({"ok": False, "error": "expected a JSON object"},
                             ensure_ascii=False))
            return 1
        print(json.dumps(record_event(
            payload.get("kind", ""),
            payload.get("channel", ""),
            payload.get("lead_id"),
            payload.get("detail", ""),
            payload.get("latency_seconds")), ensure_ascii=False, indent=2))
        return 0
    if args.summary or args.summary_json:
        print(json.dumps(summary(), ensure_ascii=False, indent=2))
        return 0
    if args.days:
        print(json.dumps(aggregates(days=args.days), ensure_ascii=False,
                         indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
