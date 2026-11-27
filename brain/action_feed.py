#!/usr/bin/env python3
"""Ramalah live action feed — Batch G #178.

Shared append-only event log: every tool call, click, keystroke batch
and file change Ramalah makes is streamed to the dashboard the second it
happens, with timestamps.

THE EMIT FORMAT (one place — this file; Batches B/C/F adopt it):
  one JSON object per line in brain/action_feed.jsonl:
    {"ts": "<ISO-8601 UTC>", "component": "brain|control|voice|team|supervisor|...",
     "action": "gui_click|gui_type|run_command|file_write|tool_call|...",
     "detail": "<short human-readable line, no secrets>",
     "target": "<optional: file path / URL / coordinates>",
     "ok": true|false, "ms": <optional duration>}
  Rules: append-only, one line per event, never rewrite history;
  NEVER log secrets (keys, tokens, passwords, wallet addresses) in
  `detail` or `target` — the emitter redacts anything that looks like a
  key (long spaceless token, `*_KEY=*`, `token=`, `password=`).
  File is capped (see MAX_LINES): old lines are dropped from the head,
  never edited in place.

Consumers:
  * Dashboard: GET /api/action-feed (SSE stream of new lines, or
    ?format=json for the last N) — the live action feed panel.
  * Other batches emit with:  from action_feed import emit
                               emit("control", "gui_click", "clicked (500, 300)", target="500,300")
  The import is stdlib-only and the emit never raises (a failed write
  is swallowed — the feed must never break the action it reports).

CLI:
    python brain/action_feed.py emit --component control --action gui_click --detail "..."
    python brain/action_feed.py tail [--lines 50] [--follow]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

FEED_PATH = Path(__file__).resolve().parent / "action_feed.jsonl"
MAX_LINES = 5000

_SECRET_RE = re.compile(
    r"(?i)(api[_-]?key|key|token|password|secret|bearer)\s*[:=]\s*\S+"
    r"|[A-Za-z0-9_\-]{32,}"
)


def _redact(text: str) -> str:
    if not text:
        return ""
    redacted = _SECRET_RE.sub("[redacted]", str(text))
    return redacted[:500]


def emit(component: str, action: str, detail: str = "", target: str = "",
         ok: bool = True, ms: int | None = None) -> dict:
    """Append one event. Never raises; returns the event (or {} on failure)."""
    event = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "component": str(component or "zaky"),
        "action": str(action or "event"),
        "detail": _redact(detail),
        "target": _redact(target),
        "ok": bool(ok),
    }
    if ms is not None:
        try:
            event["ms"] = int(ms)
        except Exception:
            pass
    try:
        FEED_PATH.parent.mkdir(parents=True, exist_ok=True)
        with FEED_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        _trim()
    except Exception:
        return {}
    return event


def _trim() -> None:
    try:
        lines = FEED_PATH.read_text(encoding="utf-8").splitlines()
    except Exception:
        return
    if len(lines) > MAX_LINES:
        FEED_PATH.write_text("\n".join(lines[-MAX_LINES:]) + "\n", encoding="utf-8")


def tail(lines: int = 50) -> list[dict]:
    """Last N events, oldest first. Never raises."""
    try:
        raw = FEED_PATH.read_text(encoding="utf-8").splitlines()[-lines:]
    except Exception:
        return []
    out = []
    for line in raw:
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah live action feed (#178)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("emit")
    p.add_argument("--component", required=True)
    p.add_argument("--action", required=True)
    p.add_argument("--detail", default="")
    p.add_argument("--target", default="")
    p = sub.add_parser("tail")
    p.add_argument("--lines", type=int, default=50)
    p.add_argument("--follow", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "emit":
        print(json.dumps(emit(args.component, args.action, args.detail, args.target), ensure_ascii=False))
    else:
        if args.follow:
            seen = 0
            try:
                while True:
                    events = tail(200)
                    for e in events[seen:]:
                        print(json.dumps(e, ensure_ascii=False), flush=True)
                    seen = len(events)
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
        else:
            for e in tail(args.lines):
                print(json.dumps(e, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
