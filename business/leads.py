# -*- coding: utf-8 -*-
"""Ramalah — leads pipeline (Zoie item 185).

One pipeline for every lead: Easy Solution buyer, Easy Fashion
customer, Facebook commenter, website-chat visitor.

    capture -> qualify (Karim's own questions) -> score -> book or
    nurture -> auto follow-up if they go quiet -> re-engage after N days

Storage: local SQLite (business/data/leads.db by default; override
with ZAKY_LEADS_DB, e.g. for tests). No cloud, no paid service.

Approval gate (hard rule): Ramalah DRAFTS every outbound follow-up —
into the approval inbox (brain/approval_inbox.py) and, when the lead
has a phone number, into the WhatsApp drafts queue
(channels/whatsapp.py). Karim approves; NOTHING here ever sends.

Honesty rule: with no leads present, list/summary report empty —
never invented numbers. Scores come only from fields the lead
actually gave; missing answers score 0 for that question.

Qualification questions (Karim's own):
  * real_estate (Easy Solution buyer): budget, area, mortgage,
    unit type / unit code.
  * fashion (Easy Fashion customer): size (weight range 60-80 /
    80-100 kg — never M/L), colour, design, governorate.
  * general (Facebook commenter / other): interest, budget.

Scoring (deterministic, documented — change the rules here, in one
place, and the score changes everywhere):
  * phone present .................... +15
  * budget given ..................... +25
  * area given (real estate) ......... +20
  * mortgage answered (real estate) .. +15
  * size given (fashion) ............. +25
  * colour or design given (fashion) . +15
  * governorate given (fashion) ...... +10
  * specific interest ................ +10
  * unit code given .................. +10
Bands: >= 70 hot, 40-69 warm, < 40 cold.

Status machine:
  new -> qualified | nurturing | cold | lost
  qualified -> booked | nurturing | cold | lost
  booked -> won | lost | nurturing
  nurturing -> qualified | booked | cold | lost
  cold -> nurturing | lost
  won / lost are terminal.
"""

import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, os.path.join(_JARVIS_ROOT, "brain"),
           os.path.join(_JARVIS_ROOT, "channels")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEFAULT_DB = os.path.join(_HERE, "data", "leads.db")

STATUSES = ("new", "qualified", "booked", "nurturing", "cold", "won", "lost")
TRANSITIONS = {
    "new": {"qualified", "nurturing", "cold", "lost"},
    "qualified": {"booked", "nurturing", "cold", "lost"},
    "booked": {"won", "lost", "nurturing"},
    "nurturing": {"qualified", "booked", "cold", "lost"},
    "cold": {"nurturing", "lost"},
    "won": set(),
    "lost": set(),
}

# Quiet / re-engagement windows (days). Tunable per call.
DEFAULT_QUIET_DAYS = 3
DEFAULT_REENGAGE_DAYS = 14

_LEAD_FIELDS = ("id", "name", "phone", "channel", "source", "kind",
                "interest", "budget_egp", "area", "mortgage", "size_kg",
                "colour", "design", "governorate", "unit_code", "notes",
                "status", "score", "band", "created_at", "updated_at",
                "last_contact_at", "next_followup_at", "followups_sent",
                "reengaged")


def db_path():
    return os.environ.get("ZAKY_LEADS_DB") or DEFAULT_DB


def _connect(path=None):
    path = path or db_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS leads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT DEFAULT '', phone TEXT DEFAULT '',
        channel TEXT DEFAULT '', source TEXT DEFAULT '',
        kind TEXT DEFAULT 'general',
        interest TEXT DEFAULT '', budget_egp REAL,
        area TEXT DEFAULT '', mortgage TEXT DEFAULT '',
        size_kg TEXT DEFAULT '', colour TEXT DEFAULT '',
        design TEXT DEFAULT '', governorate TEXT DEFAULT '',
        unit_code TEXT DEFAULT '', notes TEXT DEFAULT '',
        status TEXT DEFAULT 'new', score INTEGER DEFAULT 0,
        band TEXT DEFAULT 'cold',
        created_at TEXT DEFAULT '', updated_at TEXT DEFAULT '',
        last_contact_at TEXT DEFAULT '', next_followup_at TEXT DEFAULT '',
        followups_sent INTEGER DEFAULT 0, reengaged INTEGER DEFAULT 0
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS followups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lead_id INTEGER NOT NULL, at TEXT DEFAULT '',
        kind TEXT DEFAULT 'followup', draft_text TEXT DEFAULT '',
        approval_id TEXT DEFAULT '', whatsapp_draft_id TEXT DEFAULT '',
        status TEXT DEFAULT 'drafted'
    )""")
    conn.commit()
    return conn


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _row_to_dict(row):
    return {f: row[f] for f in _LEAD_FIELDS if f in row.keys()}


def score_lead(lead):
    """Score a lead dict -> (score, band, reasons). Pure: no I/O."""
    lead = lead or {}
    score = 0
    reasons = []
    if (lead.get("phone") or "").strip():
        score += 15
        reasons.append("phone +15")
    if lead.get("budget_egp") not in (None, "", 0):
        score += 25
        reasons.append("budget +25")
    kind = (lead.get("kind") or "general").lower()
    if kind == "real_estate":
        if (lead.get("area") or "").strip():
            score += 20
            reasons.append("area +20")
        if (lead.get("mortgage") or "").strip():
            score += 15
            reasons.append("mortgage +15")
    elif kind == "fashion":
        if (lead.get("size_kg") or "").strip():
            score += 25
            reasons.append("size +25")
        if (lead.get("colour") or "").strip() or (lead.get("design") or "").strip():
            score += 15
            reasons.append("colour/design +15")
        if (lead.get("governorate") or "").strip():
            score += 10
            reasons.append("governorate +10")
    if (lead.get("interest") or "").strip():
        score += 10
        reasons.append("interest +10")
    if (lead.get("unit_code") or "").strip():
        score += 10
        reasons.append("unit_code +10")
    band = "hot" if score >= 70 else ("warm" if score >= 40 else "cold")
    return score, band, reasons


def capture_lead(name="", phone="", channel="", source="", kind="general",
                 interest="", budget_egp=None, area="", mortgage="",
                 size_kg="", colour="", design="", governorate="",
                 unit_code="", notes="", path=None):
    """Insert a lead. Returns {"ok": True, "lead": {...}}.

    Dedupes on phone: the same phone + same kind re-opens the existing
    lead (updates last_contact_at) instead of creating a twin.
    """
    kind = (kind or "general").lower()
    if kind not in ("real_estate", "fashion", "general"):
        kind = "general"
    conn = _connect(path)
    try:
        now = _now_iso()
        phone = (phone or "").strip()
        if phone:
            row = conn.execute(
                "SELECT * FROM leads WHERE phone=? AND kind=? "
                "ORDER BY id DESC LIMIT 1", (phone, kind)).fetchone()
            if row:
                lead = _row_to_dict(row)
                conn.execute(
                    "UPDATE leads SET last_contact_at=?, updated_at=? "
                    "WHERE id=?", (now, now, lead["id"]))
                conn.commit()
                lead["last_contact_at"] = now
                lead["updated_at"] = now
                return {"ok": True, "lead": lead, "deduped": True,
                        "note": "Lead already in the pipeline — "
                                "re-opened, no duplicate created."}
        probe = {"phone": phone, "budget_egp": budget_egp, "kind": kind,
                 "area": area, "mortgage": mortgage, "size_kg": size_kg,
                 "colour": colour, "design": design,
                 "governorate": governorate, "interest": interest,
                 "unit_code": unit_code}
        score, band, _reasons = score_lead(probe)
        cur = conn.execute(
            "INSERT INTO leads (name, phone, channel, source, kind, "
            "interest, budget_egp, area, mortgage, size_kg, colour, "
            "design, governorate, unit_code, notes, status, score, band, "
            "created_at, updated_at, last_contact_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (name, phone, channel, source, kind, interest, budget_egp,
             area, mortgage, size_kg, colour, design, governorate,
             unit_code, notes, "new", score, band, now, now, now))
        conn.commit()
        lead = get_lead(cur.lastrowid, path=path, conn=conn)
        try:
            from metrics import record_event  # noqa: E402
            record_event("enquiry", channel or "unknown", lead["id"],
                         "lead captured (%s)" % kind)
        except Exception:
            pass
        return {"ok": True, "lead": lead, "deduped": False}
    finally:
        conn.close()


def get_lead(lead_id, path=None, conn=None):
    own = conn is None
    conn = conn or _connect(path)
    try:
        row = conn.execute("SELECT * FROM leads WHERE id=?",
                           (int(lead_id),)).fetchone()
        return _row_to_dict(row) if row else None
    finally:
        if own:
            conn.close()


def list_leads(status=None, kind=None, limit=50, path=None):
    """Leads, newest first. Empty store -> empty list, never fake data."""
    conn = _connect(path)
    try:
        sql = "SELECT * FROM leads"
        args = []
        clauses = []
        if status:
            clauses.append("status=?")
            args.append(status)
        if kind:
            clauses.append("kind=?")
            args.append(kind)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(max(1, min(int(limit), 200)))
        return [_row_to_dict(r) for r in conn.execute(sql, args)]
    finally:
        conn.close()


def pipeline_summary(path=None):
    """Counts by status + quiet-due + totals. Empty store -> zeros."""
    conn = _connect(path)
    try:
        by_status = {s: 0 for s in STATUSES}
        for row in conn.execute(
                "SELECT status, COUNT(*) c FROM leads GROUP BY status"):
            by_status[row["status"]] = row["c"]
        total = conn.execute("SELECT COUNT(*) c FROM leads").fetchone()["c"]
        return {"ok": True, "total": total, "by_status": by_status,
                "due_followup": len(due_followups(path=path, conn=conn)),
                "due_reengage": len(due_reengagement(path=path, conn=conn)),
                "note": ("No leads in the pipeline yet — capture one "
                         "and it appears here.")
                if total == 0 else ""}
    finally:
        conn.close()


def qualify_lead(lead_id, answers=None, path=None):
    """Apply qualification answers, re-score, maybe promote new->qualified.

    answers: any of budget_egp, area, mortgage, size_kg, colour, design,
    governorate, interest, unit_code, notes. A lead that reaches score
    >= 40 moves new -> qualified automatically; below that it stays
    new (still needs answers).
    """
    answers = answers or {}
    conn = _connect(path)
    try:
        lead = get_lead(lead_id, conn=conn)
        if not lead:
            return {"ok": False, "error": "lead %s not found" % lead_id}
        allowed = ("budget_egp", "area", "mortgage", "size_kg", "colour",
                   "design", "governorate", "interest", "unit_code",
                   "notes", "name", "phone")
        updates = {k: answers[k] for k in allowed if k in answers}
        if updates:
            merged = dict(lead)
            merged.update(updates)
            score, band, reasons = score_lead(merged)
            updates["score"] = score
            updates["band"] = band
            updates["last_contact_at"] = _now_iso()
            updates["updated_at"] = _now_iso()
            if lead["status"] == "new" and score >= 40:
                updates["status"] = "qualified"
            cols = ", ".join("%s=?" % k for k in updates)
            conn.execute("UPDATE leads SET %s WHERE id=?"
                         % cols, list(updates.values()) + [lead_id])
            conn.commit()
        lead = get_lead(lead_id, conn=conn)
        return {"ok": True, "lead": lead,
                "score_reasons": score_lead(lead)[2]}
    finally:
        conn.close()


def set_status(lead_id, new_status, path=None):
    """Move a lead along the status machine. Illegal moves are refused."""
    new_status = (new_status or "").lower()
    if new_status not in STATUSES:
        return {"ok": False, "error": "unknown status: %s" % new_status}
    conn = _connect(path)
    try:
        lead = get_lead(lead_id, conn=conn)
        if not lead:
            return {"ok": False, "error": "lead %s not found" % lead_id}
        cur = lead["status"]
        if new_status != cur and new_status not in TRANSITIONS.get(cur, set()):
            return {"ok": False,
                    "error": "cannot move lead %s from %s to %s"
                             % (lead_id, cur, new_status)}
        conn.execute("UPDATE leads SET status=?, updated_at=? WHERE id=?",
                     (new_status, _now_iso(), lead_id))
        conn.commit()
        return {"ok": True, "lead": get_lead(lead_id, conn=conn)}
    finally:
        conn.close()


def touch_lead(lead_id, path=None):
    """Mark a lead as contacted now (resets the quiet clock)."""
    conn = _connect(path)
    try:
        if not get_lead(lead_id, conn=conn):
            return {"ok": False, "error": "lead %s not found" % lead_id}
        conn.execute("UPDATE leads SET last_contact_at=?, updated_at=?, "
                     "next_followup_at='' WHERE id=?",
                     (_now_iso(), _now_iso(), lead_id))
        conn.commit()
        return {"ok": True, "lead": get_lead(lead_id, conn=conn)}
    finally:
        conn.close()


def _parse_iso(text):
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def due_followups(quiet_days=DEFAULT_QUIET_DAYS, path=None, conn=None):
    """Leads gone quiet: last contact older than quiet_days, still open."""
    own = conn is None
    conn = conn or _connect(path)
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(days=quiet_days)
        out = []
        for row in conn.execute(
                "SELECT * FROM leads WHERE status IN "
                "('new','qualified','nurturing') ORDER BY last_contact_at"):
            lead = _row_to_dict(row)
            last = _parse_iso(lead.get("last_contact_at") or
                              lead.get("created_at") or "")
            if last is None or last <= cutoff:
                out.append(lead)
        return out
    finally:
        if own:
            conn.close()


def due_reengagement(days=DEFAULT_REENGAGE_DAYS, path=None, conn=None):
    """Cold leads quiet for `days`: candidates for a re-engage campaign."""
    own = conn is None
    conn = conn or _connect(path)
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        out = []
        for row in conn.execute(
                "SELECT * FROM leads WHERE status='cold' "
                "ORDER BY last_contact_at"):
            lead = _row_to_dict(row)
            last = _parse_iso(lead.get("last_contact_at") or
                              lead.get("created_at") or "")
            if last is None or last <= cutoff:
                out.append(lead)
        return out
    finally:
        if own:
            conn.close()


def _followup_text(lead, kind):
    name = (lead.get("name") or "").strip() or "حضرتك"
    interest = (lead.get("interest") or "").strip()
    unit = (lead.get("unit_code") or "").strip()
    if kind == "reengage":
        body = ("أهلاً %s، أنا ذكي من Easy Solution — كنا اتكلمنا قبل كده "
                "عن %s. لسه مهتم؟ عندنا جديد ممكن يعجبك، ولو تحب أبعت "
                "تفاصيل قولي." % (name, interest or "العقارات"))
    elif unit:
        body = ("أهلاً %s، أنا ذكي من Easy Solution — بتابع مع حضرتك "
                "بخصوص الوحدة %s%s. تحب نحجز معاينة؟"
                % (name, unit,
                   (" (%s)" % interest) if interest else ""))
    elif (lead.get("kind") or "") == "fashion":
        body = ("أهلاً %s، أنا ذكي من Easy Fashion — حضرتك كنت سألت عن "
                "%s. لسه مهتم؟ المقاسات عندنا بالوزن (60-80 و 80-100 كيلو)، "
                "والدفع عند الاستلام." % (name, interest or "التريننج"))
    else:
        body = ("أهلاً %s، أنا ذكي — بتابع مع حضرتك بخصوص %s. "
                "لسه مهتم؟" % (name, interest or "استفسارك"))
    return body


def draft_followup(lead_id, kind="followup", path=None):
    """Draft (only) a follow-up / re-engagement message for a lead.

    Queues the draft in the approval inbox AND in the WhatsApp drafts
    queue when the lead has a phone. Returns the draft — sends nothing.
    """
    kind = "reengage" if kind == "reengage" else "followup"
    conn = _connect(path)
    try:
        lead = get_lead(lead_id, conn=conn)
        if not lead:
            return {"ok": False, "error": "lead %s not found" % lead_id}
        if lead["status"] in ("won", "lost"):
            return {"ok": False,
                    "error": "lead %s is %s — no follow-up for closed "
                             "leads" % (lead_id, lead["status"])}
        text = _followup_text(lead, kind)
        approval_id = ""
        try:
            from approval_inbox import request_approval  # noqa: E402
            entry = request_approval(
                kind="send",
                title="Follow-up to lead #%s" % lead_id,
                title_ar="متابعة مع العميل #%s" % lead_id,
                summary="Draft %s for %s (%s): %s"
                        % (kind, lead.get("name") or lead_id,
                           lead.get("phone") or "no phone", text),
                summary_ar="مسودة %s لـ %s: %s"
                           % ("إعادة تواصل" if kind == "reengage"
                              else "متابعة",
                              lead.get("name") or lead_id, text),
                payload={"lead_id": lead_id, "kind": kind,
                         "phone": lead.get("phone") or "",
                         "draft_text": text},
                requested_by="leads-pipeline")
            approval_id = entry.get("id", "")
        except Exception as exc:  # noqa: BLE001 — inbox must never block
            approval_id = ""
            _draft_error = str(exc)
        else:
            _draft_error = ""
        wa_draft_id = ""
        if (lead.get("phone") or "").strip():
            try:
                import whatsapp  # noqa: E402
                rec = whatsapp.queue_draft(
                    lead["phone"], "follow-up (%s)" % kind, text)
                wa_draft_id = str(rec.get("id", ""))
            except Exception:  # noqa: BLE001 — WhatsApp queue is optional
                wa_draft_id = ""
        now = _now_iso()
        conn.execute(
            "INSERT INTO followups (lead_id, at, kind, draft_text, "
            "approval_id, whatsapp_draft_id, status) VALUES (?,?,?,?,?,?,?)",
            (lead_id, now, kind, text, approval_id, wa_draft_id, "drafted"))
        conn.execute(
            "UPDATE leads SET followups_sent=followups_sent+1, "
            "next_followup_at='', reengaged=? WHERE id=?",
            (1 if kind == "reengage" else lead.get("reengaged", 0), lead_id))
        conn.commit()
        try:
            from metrics import record_event  # noqa: E402
            record_event("reengagement" if kind == "reengage" else "followup",
                         lead.get("channel") or "unknown", lead_id,
                         "draft queued (approval-gated)")
        except Exception:
            pass
        return {"ok": True, "lead_id": lead_id, "kind": kind,
                "draft_text": text, "approval_id": approval_id,
                "whatsapp_draft_id": wa_draft_id,
                "note": "Draft only — Karim approves in the approval "
                        "inbox / WhatsApp drafts before anything is sent."
                        + ((" (approval inbox unavailable: %s)"
                            % _draft_error) if _draft_error else "")}
    finally:
        conn.close()


def morning_brief_lines(quiet_days=DEFAULT_QUIET_DAYS,
                        reengage_days=DEFAULT_REENGAGE_DAYS, path=None):
    """Arabic lines for the Morning Brief: quiet leads due a follow-up.

    Empty pipeline -> one honest line, never invented leads.
    """
    due = due_followups(quiet_days=quiet_days, path=path)
    cold = due_reengagement(days=reengage_days, path=path)
    summary = pipeline_summary(path=path)
    if summary.get("total", 0) == 0:
        return ["👥 العملاء: لا يوجد عملاء في قائمة المتابعة بعد."]
    lines = ["👥 العملاء: %d عميل (%d جديد، %d مؤهل، %d محجوز)"
             % (summary["total"],
                summary["by_status"].get("new", 0),
                summary["by_status"].get("qualified", 0),
                summary["by_status"].get("booked", 0))]
    if due:
        lines.append("🔔 متابعة مستحقة (%d): %s"
                     % (len(due), ", ".join(
                         "#%s %s" % (d["id"], d.get("name") or d.get("phone") or "?")
                         for d in due[:5])))
    else:
        lines.append("🔔 لا متابعات مستحقة اليوم — كل العملاء تم التواصل معهم قريباً.")
    if cold:
        lines.append("❄️ إعادة تواصل (%d عميل بارد): %s"
                     % (len(cold), ", ".join(
                         "#%s %s" % (d["id"], d.get("name") or "?")
                         for d in cold[:5])))
    return lines


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah leads pipeline (item 185).")
    ap.add_argument("--capture-json", action="store_true",
                    help="read one lead JSON object from stdin, capture it")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--status", default="")
    ap.add_argument("--summary-json", action="store_true")
    ap.add_argument("--due", action="store_true")
    ap.add_argument("--score", type=int, default=0)
    ap.add_argument("--draft-followup", type=int, default=0)
    ap.add_argument("--draft-reengage", type=int, default=0)
    ap.add_argument("--brief", action="store_true")
    args = ap.parse_args(argv)
    if args.capture_json:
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
        allowed = ("name", "phone", "channel", "source", "kind", "interest",
                   "budget_egp", "area", "mortgage", "size_kg", "colour",
                   "design", "governorate", "unit_code", "notes")
        print(json.dumps(capture_lead(**{k: payload[k] for k in allowed
                                         if k in payload}),
                         ensure_ascii=False, indent=2))
        return 0
    if args.list:
        print(json.dumps({"ok": True, "leads": list_leads(
            status=args.status or None)}, ensure_ascii=False, indent=2))
        return 0
    if args.summary_json:
        print(json.dumps(pipeline_summary(), ensure_ascii=False, indent=2))
        return 0
    if args.due:
        print(json.dumps({"ok": True,
                          "due_followup": due_followups(),
                          "due_reengage": due_reengagement()},
                         ensure_ascii=False, indent=2))
        return 0
    if args.score:
        lead = get_lead(args.score)
        if not lead:
            print(json.dumps({"ok": False,
                              "error": "lead %s not found" % args.score},
                             ensure_ascii=False))
            return 1
        s, b, reasons = score_lead(lead)
        print(json.dumps({"ok": True, "lead_id": args.score, "score": s,
                          "band": b, "reasons": reasons},
                         ensure_ascii=False, indent=2))
        return 0
    if args.draft_followup:
        print(json.dumps(draft_followup(args.draft_followup, "followup"),
                         ensure_ascii=False, indent=2))
        return 0
    if args.draft_reengage:
        print(json.dumps(draft_followup(args.draft_reengage, "reengage"),
                         ensure_ascii=False, indent=2))
        return 0
    if args.brief:
        for line in morning_brief_lines():
            print(line)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
