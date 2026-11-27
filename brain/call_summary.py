# -*- coding: utf-8 -*-
"""Ramalah — call summaries + action items (v3 #16).

After every call the transcript is summarised and action items are
extracted into the task queue, then sent to Karim on Telegram. A
10-minute call becomes three bullet points and two tasks — nothing
discussed on a call is lost because nobody wrote it down.

Local-first summarisation: an extractive summary (first caller
lines + keyword-based action-item extraction) runs with NO model
call, so summaries work offline. When a brain_respond callable is
supplied, it is used to polish the summary — the extractive result
is always the fallback, never an invented summary.

Task queue: brain/tasks.json (append-only list of
{time, source, text, done}). The Nightly Review reads it; nothing
here deletes tasks.
"""

import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
_TASKS_FILE = os.path.join(_HERE, "tasks.json")

_ACTION_KEYWORDS = [
    "لازم", "هعمل", "هكلم", "هبعت", "هجيب", "اتفقنا", "موعد",
    "بكرة", "الأسبوع", "call back", "will send", "tomorrow",
    "follow up", "اتصل", "راجع", "ابعت",
]


def _now_iso():
    from datetime import datetime
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Africa/Cairo")).isoformat(timespec="seconds")
    except Exception:  # noqa: BLE001
        return datetime.now().isoformat(timespec="seconds")


def _load_tasks():
    try:
        with open(_TASKS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {"tasks": []}
    except (OSError, ValueError):
        return {"tasks": []}


def _save_tasks(data):
    tmp = _TASKS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, _TASKS_FILE)


def add_task(text, source="call"):
    """Append one action item to the task queue. Returns the entry."""
    data = _load_tasks()
    tasks = data.setdefault("tasks", [])
    entry = {"id": len(tasks) + 1, "time": _now_iso(),
             "source": source, "text": str(text)[:300], "done": False}
    tasks.append(entry)
    _save_tasks(data)
    return entry


def list_open_tasks():
    return [t for t in _load_tasks().get("tasks") or []
            if not t.get("done")]


def extract_action_items(transcript):
    """Keyword-based action-item extraction from a transcript.

    transcript: list of {"speaker": "CALLER"/"RAMALAH", "text": ...}
    or a plain string. Returns a list of action-item strings.
    Extractive only — lines that contain an action keyword; the
    caller decides which ones are real tasks.
    """
    if isinstance(transcript, str):
        lines = [ln.strip() for ln in transcript.splitlines() if ln.strip()]
    else:
        lines = []
        for turn in transcript or []:
            if isinstance(turn, dict):
                text = str(turn.get("text") or "").strip()
                if text:
                    lines.append(text)
            elif isinstance(turn, str) and turn.strip():
                lines.append(turn.strip())
    items = []
    for line in lines:
        low = line.lower()
        if any(k in line for k in _ACTION_KEYWORDS) or \
                any(k in low for k in ("call back", "will send", "tomorrow", "follow up")):
            if line not in items:
                items.append(line)
    return items[:10]


def summarise(transcript, caller_number="", brain_respond=None):
    """Summarise a call transcript + extract action items.

    Returns {"ok", "summary", "bullets", "action_items", "telegram_text"}.
    Extractive summary is always computed first; when brain_respond
    is given it polishes the bullets (fallback = extractive).
    Action items are added to the task queue (brain/tasks.json).
    Nothing is SENT here — the caller sends telegram_text to Karim.
    """
    if isinstance(transcript, str):
        lines = [ln.strip() for ln in transcript.splitlines() if ln.strip()]
        turns = [{"speaker": "?", "text": ln} for ln in lines]
    else:
        turns = list(transcript or [])
        lines = [str(t.get("text") or "").strip() for t in turns
                 if isinstance(t, dict) and str(t.get("text") or "").strip()]
    caller_lines = [str(t.get("text") or "").strip() for t in turns
                    if isinstance(t, dict) and t.get("speaker") == "CALLER"
                    and str(t.get("text") or "").strip()]
    summary_source = caller_lines or lines
    bullets = [" ".join(summary_source[:2])[:300]] if summary_source else []
    if len(summary_source) > 2:
        bullets.append("… (%d جملة أخرى في المكالمة)" % (len(summary_source) - 2))
    if brain_respond is not None and lines:
        try:
            polished = brain_respond(
                "Summarise this call transcript in 3 short Arabic bullet "
                "points, no invented facts:\n" + "\n".join(lines[:20]), {})
            polished_lines = [ln.strip("- •\t ") for ln in str(polished).splitlines()
                              if ln.strip()]
            if polished_lines:
                bullets = polished_lines[:5]
        except Exception:  # noqa: BLE001 — polish failure keeps extractive
            pass
    action_items = extract_action_items(turns)
    added = [add_task(item, source="call:%s" % (caller_number or "?"))
             for item in action_items]
    who = (" — %s" % caller_number) if caller_number else ""
    telegram_text = "📞 ملخص مكالمة%s:\n" % who
    telegram_text += "\n".join("• %s" % b for b in bullets) if bullets else "• لم يترك رسالة"
    if added:
        telegram_text += "\n\n✅ مهام مستخرجة (%d):\n" % len(added)
        telegram_text += "\n".join("• %s" % t["text"] for t in added)
    return {"ok": True, "summary": "\n".join(bullets),
            "bullets": bullets, "action_items": action_items,
            "tasks_added": added, "telegram_text": telegram_text}


def summarise_file(path, caller_number="", brain_respond=None):
    """Summarise a transcript file (JSON list or plain text)."""
    if not os.path.isfile(path):
        return {"ok": False, "error": "file not found: %s" % path}
    try:
        with open(path, encoding="utf-8") as fh:
            raw = fh.read()
        try:
            transcript = json.loads(raw)
        except ValueError:
            transcript = raw
    except OSError as exc:
        return {"ok": False, "error": "read failed: %s" % exc}
    return summarise(transcript, caller_number=caller_number,
                     brain_respond=brain_respond)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah call summaries (v3 #16).")
    ap.add_argument("--file", default="")
    ap.add_argument("--caller", default="")
    args = ap.parse_args(argv)
    if args.file:
        print(json.dumps(summarise_file(args.file, caller_number=args.caller),
                         ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
