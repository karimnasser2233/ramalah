#!/usr/bin/env python3
"""honesty_audit.py — weekly honesty audit (v3 #50).

Once a week the audit reads all open tracks and reports hard truths:
what was started vs finished, and which projects are stuck waiting
on a decision ONLY Karim can make — with the decision named, not a
vague nudge.

    python brain/honesty_audit.py          # Arabic report on stdout
    python brain/honesty_audit.py --json   # raw JSON

    from honesty_audit import run_honesty_audit

Sources (all local files, no network):
  * brain/tracks.json       — the open tracks (name, status, dates,
                              blocked_on decision). Seeded from Karim's
                              own stated work; Karim can correct it.
  * brain/tasks.json        — the session-harness queue (pass/fail).
  * brain/proposals/*.json  — self-upgrade proposals still waiting.

A track is "stuck" when its status is "waiting" and it names a
blocked_on decision. The report names the decision and who must
make it. Nothing here sends anything — the report goes to the
Morning Brief (via brain/brief_notes.md when run with --brief).

Stdlib only. No payments, no accounts, no keys in this file.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent

TRACKS_PATH = _HERE / "tracks.json"
TASKS_PATH = _HERE / "tasks.json"
PROPOSALS_DIR = _HERE / "proposals"
BRIEF_NOTES_PATH = _HERE / "brief_notes.md"


def _load_json(path: Path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if data is not None else default
    except (OSError, ValueError):
        return default


def run_honesty_audit(root: Path | str | None = None) -> dict:
    """Read the open tracks and build the honesty report. Never raises."""
    root = Path(root) if root is not None else _JARVIS_ROOT
    tracks_path = root / "brain" / "tracks.json"
    tasks_path = root / "brain" / "tasks.json"
    proposals_dir = root / "brain" / "proposals"
    data = _load_json(tracks_path, {})
    tracks = data.get("tracks", []) if isinstance(data, dict) else []
    tasks = _load_json(tasks_path, {}).get("tasks", [])
    waiting_proposals = 0
    try:
        for path in proposals_dir.glob("proposal-*.json"):
            item = _load_json(path, {})
            if isinstance(item, dict) and item.get("status") in (
                    "needs-review", "needs-approval", "proposed"):
                waiting_proposals += 1
    except OSError:
        pass
    started = len(tracks)
    finished = sum(1 for t in tracks if t.get("status") == "done")
    in_progress = sum(1 for t in tracks
                      if t.get("status") == "in-progress")
    stuck = [t for t in tracks if t.get("status") == "waiting"]
    tasks_passed = sum(1 for t in tasks if t.get("status") == "passed")
    tasks_failed = sum(1 for t in tasks if t.get("status") == "failed")
    tasks_queued = sum(1 for t in tasks if t.get("status") == "queued")
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tracks_started": started,
        "tracks_finished": finished,
        "tracks_in_progress": in_progress,
        "tracks_stuck": len(stuck),
        "stuck": [{"id": t.get("id"), "name_ar": t.get("name_ar"),
                   "name": t.get("name"),
                   "blocked_on": t.get("blocked_on"),
                   "blocked_by": t.get("blocked_by", "Karim"),
                   "since": t.get("since")}
                  for t in stuck],
        "tasks": {"passed": tasks_passed, "failed": tasks_failed,
                  "queued": tasks_queued},
        "proposals_waiting": waiting_proposals,
        "tracks": tracks,
    }


def format_report(result: dict) -> str:
    """Plain-Arabic honesty report."""
    lines = ["التدقيق الأسبوعي الصادق — %s"
             % result["generated_at"][:10],
             "المسارات: بدأنا %d، خلصنا %d، شغالين في %d، واقفين %d."
             % (result["tracks_started"], result["tracks_finished"],
                result["tracks_in_progress"], result["tracks_stuck"]),
             "مهام الجلسة: ناجحة %d، فاشلة %d، منتظرة %d."
             % (result["tasks"]["passed"], result["tasks"]["failed"],
                result["tasks"]["queued"]),
             "مقترحات تطوير منتظرة قرار: %d."
             % result["proposals_waiting"]]
    if result["stuck"]:
        lines.append("")
        lines.append("واقف على قرار من كريم بس:")
        for item in result["stuck"]:
            lines.append("- %s — القرار المطلوب: %s"
                         % (item.get("name_ar") or item.get("name"),
                            item.get("blocked_on") or "غير محدد"))
    else:
        lines.append("مفيش حاجة واقفة على قرار من كريم دلوقتي.")
    return "\n".join(lines)


def append_to_brief(result: dict) -> None:
    """Append the short version to brain/brief_notes.md (Morning Brief
    channel). Never raises."""
    try:
        path = BRIEF_NOTES_PATH
        existing = path.read_text(encoding="utf-8") if path.is_file() \
            else ""
        lines = ["\n## التدقيق الأسبوعي الصادق — %s"
                 % result["generated_at"][:10],
                 "بدأنا %d، خلصنا %d، واقفين %d."
                 % (result["tracks_started"], result["tracks_finished"],
                    result["tracks_stuck"])]
        for item in result["stuck"]:
            lines.append("- واقف: %s — القرار: %s"
                         % (item.get("name_ar") or item.get("name"),
                            item.get("blocked_on") or "غير محدد"))
        path.write_text(existing + "\n".join(lines) + "\n",
                        encoding="utf-8")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Weekly honesty audit — started vs finished, and "
                    "what is stuck waiting on Karim.")
    ap.add_argument("--root", default=None,
                    help="jarvis root (default: this tree)")
    ap.add_argument("--json", action="store_true",
                    help="print the raw JSON instead of the Arabic report")
    ap.add_argument("--brief", action="store_true",
                    help="also append the short version to brief_notes.md")
    args = ap.parse_args(argv)
    result = run_honesty_audit(args.root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result))
    if args.brief:
        append_to_brief(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
