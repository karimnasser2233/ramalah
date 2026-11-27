#!/usr/bin/env python3
"""approval_inbox.py — approval inbox (backend) (scope item #179).

All pending approvals (sends, posts, deletes, self-upgrade changes —
payments are NEVER approvable, they are refused outright) in one
queue with one-click Approve/Reject. This mirrors the Telegram
draft-and-approve flow: the same entry can be approved from the
dashboard OR from Telegram, and the decision is recorded once.

    python brain/approval_inbox.py --list
    python brain/approval_inbox.py --approve <id> [--by Karim]
    python brain/approval_inbox.py --reject <id> [--by Karim]
                                    [--reason "..."]

    from approval_inbox import (request_approval, list_pending,
        approve, reject, expire_old, list_approved_pending)

Queue: brain/approvals.jsonl — one JSON object per line (append-only
history; an entry's status changes by appending a NEW line with the
same id — the latest line wins, so the history is never rewritten).
Audit: brain/approval_audit.jsonl — every request/approve/reject/
expiry with timestamp + who.

Entry:
    {"id": "appr-YYYYMMDD-HHMMSS-slug", "kind": "send|post|delete|
      self-upgrade|other", "title": ..., "title_ar": ...,
     "summary": "...", "summary_ar": "...",
     "payload": {...},               # what the action would do
     "requested_by": "self-upgrade|...", "requested_at": ISO,
     "expires_at": ISO,              # default: 72 h after request
     "status": "pending|approved|rejected|expired|applied",
     "decided_by": ..., "decided_at": ISO, "decision_reason": "..."}

Expiry: list_pending() / expire_old() mark entries past expires_at
as "expired" (they can never be approved afterwards — a stale yes
is worse than no yes).

Wiring (in this batch): brain/self_upgrade.py creates an inbox entry
for every HIGH-tier proposal instead of silently waiting, and at the
start of each cycle applies the entries Karim approved since last
time. Batch G renders the dashboard panel (patch spec in the Batch D
report) — this file is the backend only and never touches page.js.

Stdlib only. No payments — a request with kind "payment" is refused.
No accounts, no keys in this file.
"""

from __future__ import annotations

import argparse
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent

DEFAULT_EXPIRY_HOURS = 72
NEVER_APPROVABLE = {"payment", "pay", "purchase", "deposit", "charge"}


def _queue_path(root: Path | None = None) -> Path:
    return (Path(root) / "brain" / "approvals.jsonl") \
        if root is not None else _HERE / "approvals.jsonl"


def _audit_path(root: Path | None = None) -> Path:
    return (Path(root) / "brain" / "approval_audit.jsonl") \
        if root is not None else _HERE / "approval_audit.jsonl"


def _append_jsonl(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _read_all(root: Path | None = None) -> list[dict]:
    """All queue lines, in order. Corrupt lines are skipped."""
    path = _queue_path(root)
    entries: list[dict] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict) and item.get("id"):
                entries.append(item)
    except OSError:
        pass
    return entries


def _latest(root: Path | None = None) -> dict[str, dict]:
    """Latest line per id (the latest line wins)."""
    out: dict[str, dict] = {}
    for entry in _read_all(root):
        out[entry["id"]] = entry
    return out


def _audit(event: str, entry_id: str, by: str = "",
           reason: str = "", root: Path | None = None) -> None:
    """Append one audit line. Never raises."""
    try:
        _append_jsonl(_audit_path(root), {
            "at": datetime.now(timezone.utc).isoformat(),
            "event": event, "id": entry_id, "by": by, "reason": reason})
    except OSError:
        pass


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:30] or "item"


def request_approval(kind: str, title: str, summary: str,
                     payload: dict | None = None, title_ar: str = "",
                     summary_ar: str = "", requested_by: str = "",
                     expires_hours: int = DEFAULT_EXPIRY_HOURS,
                     root: Path | None = None) -> dict:
    """Create a pending approval entry. Returns the entry.

    Raises ValueError for a payment kind — payments are NEVER
    approvable, so they are refused instead of queued.
    """
    if (kind or "").lower() in NEVER_APPROVABLE:
        raise ValueError("payments are never approvable — refused, "
                         "not queued")
    now = datetime.now(timezone.utc)
    entry = {
        "id": "appr-%s-%s" % (now.strftime("%Y%m%d-%H%M%S"),
                              _slugify(title)),
        "kind": kind, "title": str(title)[:200],
        "title_ar": str(title_ar or "")[:200],
        "summary": str(summary)[:1000],
        "summary_ar": str(summary_ar or "")[:1000],
        "payload": payload or {},
        "requested_by": requested_by or "",
        "requested_at": now.isoformat(),
        "expires_at": (now + timedelta(
            hours=expires_hours)).isoformat(),
        "status": "pending",
        "decided_by": "", "decided_at": "", "decision_reason": "",
    }
    _append_jsonl(_queue_path(root), entry)
    _audit("requested", entry["id"], requested_by,
           "%s: %s" % (kind, title[:100]), root)
    return entry


def list_pending(root: Path | None = None) -> list[dict]:
    """Pending entries (expiring the stale ones first)."""
    expire_old(root)
    return [e for e in _latest(root).values()
            if e.get("status") == "pending"]


def list_approved_pending(kind: str | None = None,
                          root: Path | None = None) -> list[dict]:
    """Entries Karim approved but nobody has acted on yet."""
    out = [e for e in _latest(root).values()
           if e.get("status") == "approved"]
    if kind:
        out = [e for e in out if e.get("kind") == kind]
    return out


def get(entry_id: str, root: Path | None = None) -> dict | None:
    """Latest state of one entry, or None when unknown."""
    return _latest(root).get(entry_id)


def _decide(entry_id: str, status: str, by: str, reason: str = "",
            root: Path | None = None) -> dict | None:
    """Approve/reject/expire/apply an entry. Returns the new latest
    state, or None when the id is unknown or not pending."""
    latest = _latest(root)
    entry = latest.get(entry_id)
    if entry is None or entry.get("status") != "pending":
        return None
    now = datetime.now(timezone.utc)
    if status in ("approved", "rejected") and entry.get("expires_at"):
        try:
            expires = datetime.fromisoformat(
                entry["expires_at"].replace("Z", "+00:00"))
            if now > expires:
                return None  # expired entries can never be decided
        except ValueError:
            pass
    new = dict(entry)
    new.update({"status": status,
                "decided_by": by or "",
                "decided_at": now.isoformat(),
                "decision_reason": reason or ""})
    _append_jsonl(_queue_path(root), new)
    _audit(status, entry_id, by, reason, root)
    return new


def approve(entry_id: str, by: str = "Karim", reason: str = "",
            root: Path | None = None) -> dict | None:
    """Approve a pending entry. Returns the entry or None."""
    return _decide(entry_id, "approved", by, reason, root)


def reject(entry_id: str, by: str = "Karim", reason: str = "",
           root: Path | None = None) -> dict | None:
    """Reject a pending entry. Returns the entry or None."""
    return _decide(entry_id, "rejected", by, reason, root)


def mark_applied(entry_id: str, by: str = "self-upgrade",
                 reason: str = "", root: Path | None = None) -> dict | None:
    """Mark an approved entry as applied (consumed). Only approved
    entries can be marked applied."""
    latest = _latest(root)
    entry = latest.get(entry_id)
    if entry is None or entry.get("status") != "approved":
        return None
    new = dict(entry)
    new.update({"status": "applied",
                "decided_by": by or "",
                "decided_at": datetime.now(timezone.utc).isoformat(),
                "decision_reason": reason or ""})
    _append_jsonl(_queue_path(root), new)
    _audit("applied", entry_id, by, reason, root)
    return new


def expire_old(root: Path | None = None) -> list[str]:
    """Mark pending entries past expires_at as expired. Returns the
    expired ids. Never raises."""
    now = datetime.now(timezone.utc)
    expired: list[str] = []
    for entry in list(_latest(root).values()):
        if entry.get("status") != "pending":
            continue
        try:
            expires = datetime.fromisoformat(
                str(entry.get("expires_at") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if now > expires:
            new = dict(entry)
            new.update({"status": "expired",
                        "decided_at": now.isoformat(),
                        "decision_reason": "expired undecided"})
            try:
                _append_jsonl(_queue_path(root), new)
                _audit("expired", entry["id"], "", "", root)
            except OSError:
                continue
            expired.append(entry["id"])
    return expired


def format_pending(entries: list[dict]) -> str:
    """Plain-Arabic one-liners for the pending queue."""
    if not entries:
        return "مفيش موافقات منتظرة."
    lines = ["موافقات منتظرة (%d):" % len(entries)]
    for entry in entries:
        lines.append("- [%s] %s — %s (تنتهي %s)" % (
            entry["id"], entry.get("title_ar") or entry.get("title"),
            entry.get("kind"),
            str(entry.get("expires_at") or "")[:16].replace("T", " ")))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Approval inbox — one queue for every pending "
                    "approval (sends, posts, deletes, self-upgrades).")
    ap.add_argument("--list", action="store_true",
                    help="list pending approvals")
    ap.add_argument("--approve", default=None, metavar="ID",
                    help="approve a pending entry")
    ap.add_argument("--reject", default=None, metavar="ID",
                    help="reject a pending entry")
    ap.add_argument("--by", default="Karim",
                    help="who decided (default: Karim)")
    ap.add_argument("--reason", default="",
                    help="decision reason (recorded in the audit log)")
    ap.add_argument("--expire", action="store_true",
                    help="expire stale pending entries now")
    ap.add_argument("--json", action="store_true",
                    help="print raw JSON")
    args = ap.parse_args(argv)
    if args.list:
        entries = list_pending()
        if args.json:
            print(json.dumps(entries, ensure_ascii=False, indent=2))
        else:
            print(format_pending(entries))
        return 0
    if args.approve:
        entry = approve(args.approve, args.by, args.reason)
        if entry is None:
            print("cannot approve %s (unknown, not pending, or expired)"
                  % args.approve)
            return 1
        print("Approved %s" % args.approve)
        return 0
    if args.reject:
        entry = reject(args.reject, args.by, args.reason)
        if entry is None:
            print("cannot reject %s (unknown, not pending, or expired)"
                  % args.reject)
            return 1
        print("Rejected %s" % args.reject)
        return 0
    if args.expire:
        expired = expire_old()
        print("Expired %d entr(ies): %s" % (len(expired),
                                            ", ".join(expired) or "none"))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
