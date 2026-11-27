#!/usr/bin/env python3
"""nightly_review.py — Ramalah nightly self-review (feature: self-improvement).

Runs once a night (03:00, via brain/zaky-nightly.bat). Reads the recent
conversation history, the recent control actions, and the current
proposal statuses, asks the brain for up to 10 short durable lessons
(what worked, what failed, what to do differently), and MERGES them
into brain/lessons.json.

LESSONS ACCUMULATE (v3c #110, v3 #39) — this file NEVER overwrites
lessons.json. Each lesson carries source + date + a "seen" count:
a lesson seen for the second time is PROMOTED to a permanent rule
in lessons.json ("rules") and surfaced in brain/brief_notes.md so
the next Morning Brief shows it to Karim. Old lessons are capped
(100 kept, oldest non-rule first) — nothing learned is silently
discarded after one night, which is what the old version did.

    python brain/nightly_review.py          # full nightly review
    python brain/nightly_review.py --help   # usage

Testing: set ZAKY_LESSONS_PATH to a temp file to test accumulation
without touching the real lessons.json.

Safety: if the brain call fails or returns nothing usable, the previous
lessons.json is left untouched and the script exits 0 with a clear
message. This script never crashes and never writes secrets — the
review prompt contains only conversation/action summaries, never keys.
Stdlib only. No payments, no new accounts.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent
sys.path.insert(0, str(_JARVIS_ROOT))
sys.path.insert(0, str(_JARVIS_ROOT / "calls"))

try:
    from zaky_brain import respond  # noqa: E402
except Exception as exc:  # noqa: BLE001 — brain import must never kill the run
    respond = None  # type: ignore
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None

HISTORY_PATH = _HERE / "history.json"
ACTIONS_PATH = _JARVIS_ROOT / "control" / "actions.log"
PROPOSALS_DIR = _HERE / "proposals"
# Test override: ZAKY_LESSONS_PATH points at a temp file so the
# accumulation logic can be tested without touching real lessons.
LESSONS_PATH = Path(os.environ.get("ZAKY_LESSONS_PATH") or
                    str(_HERE / "lessons.json"))
BRIEF_NOTES_PATH = _HERE / "brief_notes.md"
MAX_TURNS = 30
MAX_ACTION_LINES = 100
MAX_LESSONS = 10
MAX_LESSON_LEN = 300
# Lessons accumulate (v3c #110): at most this many stored lessons;
# oldest non-rule lessons drop first. Rules never drop.
MAX_STORED_LESSONS = 100
# A correction seen this many times becomes a permanent rule (v3 #39).
PROMOTE_AFTER_SEEN = 2

# Replies that mean "the brain could not answer" — never parse lessons
# out of a fallback/acknowledgement line.
_UNUSABLE_REPLIES = {
    "الشبكة قطعت شوية، ممكن تعيد اللي قولته؟",
    "Sorry, I didn't catch that — could you repeat it?",
    "تمام، عملتها.",
    "Done.",
    "شكراً لاتصالك، مع السلامة.",
    "Thanks for calling, goodbye.",
}


def _load_history() -> list[dict]:
    """Last MAX_TURNS exchanges from brain/history.json. Never raises."""
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        data = data.get("exchanges")
    if not isinstance(data, list):
        return []
    out = []
    for item in data[-MAX_TURNS:]:
        if isinstance(item, dict) and str(item.get("user") or "").strip():
            out.append({
                "user": str(item.get("user")),
                "zaky": str(item.get("zaky") or ""),
                "at": str(item.get("at") or ""),
            })
    return out


def _load_actions() -> list[str]:
    """Last MAX_ACTION_LINES lines of control/actions.log (may not exist)."""
    try:
        lines = ACTIONS_PATH.read_text(encoding="utf-8",
                                        errors="replace").splitlines()
    except OSError:
        return []
    return [ln.strip() for ln in lines[-MAX_ACTION_LINES:] if ln.strip()]


def _load_proposal_statuses() -> dict:
    """Count of proposals per status. Never raises."""
    counts: dict[str, int] = {}
    try:
        files = sorted(PROPOSALS_DIR.glob("proposal-*.json"))
    except OSError:
        return counts
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            status = str(data.get("status") or "proposed")
        except (OSError, ValueError):
            status = "unreadable"
        counts[status] = counts.get(status, 0) + 1
    return counts


def _load_previous_lessons() -> list[dict]:
    """Existing lessons.json contents (for preservation on failure).

    Understands both the old schema (plain {"text","source","date"})
    and the new one (adds "seen" count; file also carries "rules").
    Old entries without a count are treated as seen once.
    """
    try:
        data = json.loads(LESSONS_PATH.read_text(encoding="utf-8"))
        lessons = data.get("lessons") if isinstance(data, dict) else None
        if isinstance(lessons, list):
            out = []
            for lesson in lessons:
                if isinstance(lesson, dict) and str(
                        lesson.get("text") or "").strip():
                    entry = dict(lesson)
                    entry.setdefault("seen", 1)
                    out.append(entry)
            return out
    except (OSError, ValueError):
        pass
    return []


def _load_rules() -> list[dict]:
    """Permanent rules already promoted in lessons.json."""
    try:
        data = json.loads(LESSONS_PATH.read_text(encoding="utf-8"))
        rules = data.get("rules") if isinstance(data, dict) else None
        if isinstance(rules, list):
            return [r for r in rules
                    if isinstance(r, dict) and str(r.get("text") or "").strip()]
    except (OSError, ValueError):
        pass
    return []


def _merge_lessons(new_texts: list[str]) -> tuple[int, list[str]]:
    """APPEND new lessons to lessons.json — never overwrite (v3c #110).

    Same text twice (case-insensitive) bumps its "seen" count instead
    of duplicating it. A lesson seen PROMOTE_AFTER_SEEN times becomes
    a permanent rule in the file's "rules" list. Returns
    (total_stored, newly_promoted_rule_texts).
    """
    today = date.today().isoformat()
    stored = _load_previous_lessons()
    rules = _load_rules()
    by_key = {str(l.get("text") or "").lower(): l for l in stored}
    rule_keys = {str(r.get("text") or "").lower() for r in rules}
    promoted: list[str] = []
    for text in new_texts:
        key = text.lower()
        if key in by_key:
            entry = by_key[key]
            entry["seen"] = int(entry.get("seen") or 1) + 1
            entry["date"] = today
        else:
            entry = {"text": text, "source": "nightly-review",
                     "date": today, "seen": 1}
            stored.append(entry)
            by_key[key] = entry
        if int(entry.get("seen") or 1) >= PROMOTE_AFTER_SEEN \
                and key not in rule_keys:
            rules.append({"text": entry["text"],
                          "source": "nightly-review",
                          "date": today,
                          "seen": int(entry.get("seen") or 1),
                          "promoted": today})
            rule_keys.add(key)
            promoted.append(entry["text"])
    # Cap stored lessons (oldest non-rule first); rules never drop.
    if len(stored) > MAX_STORED_LESSONS:
        stored = stored[-MAX_STORED_LESSONS:]
    payload = {
        "updated": datetime.now(timezone.utc).isoformat(),
        "lessons": stored,
        "rules": rules,
    }
    tmp = LESSONS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    tmp.replace(LESSONS_PATH)
    return len(stored), promoted


def _surface_promoted_rules(promoted: list[str]) -> None:
    """Write newly promoted rules to brain/brief_notes.md so the next
    Morning Brief surfaces them to Karim for approval (v3 #39)."""
    if not promoted:
        return
    try:
        existing = BRIEF_NOTES_PATH.read_text(encoding="utf-8") \
            if BRIEF_NOTES_PATH.is_file() else ""
        lines = ["\n## قواعد جديدة من المراجعة الليلية — %s"
                 % date.today().isoformat(),
                 "رمالة لاحظ نفس التصحيح مرتين، فبقى قاعدة دائمة "
                 "(راجعها يا كريم):"]
        for text in promoted:
            lines.append("- %s" % text)
        BRIEF_NOTES_PATH.write_text(existing + "\n".join(lines) + "\n",
                                    encoding="utf-8")
    except OSError:
        pass


def _save_lessons(lessons: list[str]) -> tuple[int, list[str]]:
    """Kept name for compatibility — merges (appends), never overwrites."""
    return _merge_lessons(lessons)


def _build_prompt(history: list[dict], actions: list[str],
                  statuses: dict) -> str:
    """Review prompt: history + actions + proposal statuses, in English
    (the brain answers in the language of the prompt; lessons are stored
    in English so they are durable across personas)."""
    lines = [
        "You are reviewing Ramalah's own recent work so Ramalah can improve "
        "itself. This is a private self-review, not a user conversation.",
        "",
        "Recent conversation turns (last %d):" % len(history),
    ]
    if history:
        for turn in history:
            lines.append("- Karim: %s" % turn["user"][:300])
            if turn["zaky"]:
                lines.append("  Ramalah: %s" % turn["zaky"][:300])
    else:
        lines.append("(no conversation history available)")
    lines.append("")
    lines.append("Recent control actions (last %d):" % len(actions))
    if actions:
        lines.extend("- %s" % a[:200] for a in actions)
    else:
        lines.append("(no actions log available)")
    lines.append("")
    if statuses:
        lines.append("Self-improvement proposals so far: " +
                     ", ".join("%s: %d" % (k, v)
                               for k, v in sorted(statuses.items())))
    else:
        lines.append("No self-improvement proposals yet.")
    lines.append("")
    lines.append(
        "Write up to %d short, durable lessons — one per line, no "
        "numbering, no bullets, no preamble, no headings. Each lesson "
        "is one concrete sentence: what worked, what failed, or what to "
        "do differently next time (e.g. 'Verify in YouTube Studio "
        "before treating a verification as done'). Skip anything "
        "uncertain. If there is nothing worth learning, reply with the "
        "single word NONE." % MAX_LESSONS)
    return "\n".join(lines)


_BULLET_RE = re.compile(r"^\s*(?:[-*•\d]+[.)\]]?\s*)+")


def _parse_lessons(reply: str) -> list[str]:
    """One lesson per line: strip numbering/bullets, drop empties and
    the NONE sentinel, dedupe (case-insensitive), cap length and count."""
    if not reply or not reply.strip():
        return []
    if reply.strip() in _UNUSABLE_REPLIES:
        return []
    seen: set[str] = set()
    lessons: list[str] = []
    for raw in reply.splitlines():
        text = _BULLET_RE.sub("", raw).strip()
        text = text.strip(" \t\"'").strip()
        if not text or text.upper() == "NONE":
            continue
        # Skip preamble/headings, not lessons.
        if text.endswith(":") and len(text) < 80:
            continue
        if len(text) > MAX_LESSON_LEN:
            text = text[:MAX_LESSON_LEN].rstrip() + "…"
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        lessons.append(text)
        if len(lessons) >= MAX_LESSONS:
            break
    return lessons


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Ramalah nightly self-review — asks the brain for up to "
                    "10 durable lessons from recent history and writes "
                    "brain/lessons.json.")
    ap.parse_args(argv)

    # Emergency stop (scope #174): a frozen machine runs nothing
    # autonomous — lessons are not merged, nothing is written.
    # (Loaded by file path so the check works however this script is
    # invoked — as a script or as a module.)
    try:
        import importlib.util
        _spec = importlib.util.spec_from_file_location(
            "_zaky_freeze", str(_HERE / "freeze.py"))
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        if _mod.is_frozen():
            print("[nightly-review] FROZEN — التطوير الذاتي مجمّد، "
                  "المراجعة الليلية مش هتشتغل لحد ما كريم يفك التجميد "
                  "(python brain/freeze.py --unfreeze).")
            return 0
    except Exception:  # noqa: BLE001 — a missing freeze module = not frozen
        pass

    if respond is None:
        print(f"[nightly-review] brain unavailable ({_IMPORT_ERROR}); "
              "keeping previous lessons.json untouched.")
        return 0

    history = _load_history()
    actions = _load_actions()
    statuses = _load_proposal_statuses()
    prompt = _build_prompt(history, actions, statuses)
    try:
        reply = respond(prompt, {}, persona="default")
    except Exception as exc:  # noqa: BLE001 — never crash the nightly run
        print(f"[nightly-review] brain call failed ({exc}); keeping "
              "previous lessons.json untouched.")
        return 0
    if not reply or not str(reply).strip():
        print("[nightly-review] brain returned nothing usable; keeping "
              "previous lessons.json untouched.")
        return 0
    lessons = _parse_lessons(str(reply))
    if not lessons:
        print("[nightly-review] no usable lessons in the brain reply "
              "(empty / NONE / fallback); keeping previous lessons.json "
              "untouched.")
        return 0
    try:
        total, promoted = _save_lessons(lessons)
    except OSError as exc:
        print(f"[nightly-review] could not write lessons.json ({exc}); "
              "previous file untouched.")
        return 0
    _surface_promoted_rules(promoted)
    print(f"[nightly-review] merged {len(lessons)} new lesson(s) into "
          f"brain/lessons.json (total stored: {total}).")
    if promoted:
        print(f"[nightly-review] promoted {len(promoted)} rule(s) to "
              "permanent rules (seen twice) — surfaced in the next "
              "Morning Brief.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
