# -*- coding: utf-8 -*-
"""Ramalah — booking engine (Zoie item 187).

"Book a viewing for unit #X on Saturday 11:00" — end to end:
parse the day/time (Arabic + English) -> conflict check against
Google Calendar (channels/calendar.py, read-only) -> create the
event -> WhatsApp confirmation (DRAFT only, Karim approves) ->
morning-of reminder via the Morning Brief feed -> outcome logged
(showed / no-show / rescheduled) back into the lead (item 185).

CALENDAR WRITE — READ THIS FIRST. The current Google auth
(channels/google_auth.py) holds the READ-ONLY scope
(calendar.readonly). Creating an event needs the write scope
(https://www.googleapis.com/auth/calendar.events), which is a step
up: Karim must re-run the OAuth consent ONCE and tick the new scope.
Until he does, create_booking() FAILS CLEANLY: it records the
booking locally as "needs_calendar_consent" with the exact consent
steps, drafts NO confirmation, and returns ok=False. It NEVER
silently pretends the booking exists on the calendar.

No paid services, no telephony, no ads. Local SQLite store
(business/data/bookings.db; override with ZAKY_BOOKINGS_DB).
"""

import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, os.path.join(_JARVIS_ROOT, "brain"),
           os.path.join(_JARVIS_ROOT, "channels"),
           os.path.join(_JARVIS_ROOT, "business")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEFAULT_DB = os.path.join(_HERE, "data", "bookings.db")
DEFAULT_DURATION_MIN = 60

CALENDAR_WRITE_SCOPE = "https://www.googleapis.com/auth/calendar.events"
CONSENT_STEPS = (
    "Calendar write is not authorised yet — the current Google login "
    "is read-only. Karim, once, on the laptop: run "
    "`python channels/google_auth.py --authorize calendar-write` "
    "(after the Batch H patch adds that option) and approve the "
    "Google Calendar write permission on Google's own consent screen. "
    "Ramalah never sees your Google password. Until then this booking "
    "stays saved locally as 'needs_calendar_consent' — nothing was "
    "put on the calendar and no confirmation was sent.")

_AR_DAYS = {"السبت": 5, "الأحد": 6, "الاحد": 6, "الاثنين": 0,
            "الثلاثاء": 1, "الأربعاء": 2, "الاربعاء": 2,
            "الخميس": 3, "الجمعة": 4}
_EN_DAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
            "friday": 4, "saturday": 5, "sunday": 6}
_AR_WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس",
                "الجمعة", "السبت", "الأحد"]

try:
    from zoneinfo import ZoneInfo
    _CAIRO = ZoneInfo("Africa/Cairo")
except Exception:  # noqa: BLE001
    _CAIRO = None

OUTCOMES = ("showed", "no_show", "rescheduled", "cancelled")
_BOOKING_FIELDS = ("id", "lead_id", "unit_code", "title", "start",
                   "end", "status", "calendar_event_id", "outcome",
                   "notes", "created_at")


def db_path():
    return os.environ.get("ZAKY_BOOKINGS_DB") or DEFAULT_DB


def _connect(path=None):
    path = path or db_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lead_id INTEGER, unit_code TEXT DEFAULT '',
        title TEXT DEFAULT '', start TEXT DEFAULT '',
        end TEXT DEFAULT '', status TEXT DEFAULT 'pending',
        calendar_event_id TEXT DEFAULT '', outcome TEXT DEFAULT '',
        notes TEXT DEFAULT '', created_at TEXT DEFAULT ''
    )""")
    conn.commit()
    return conn


def _now_cairo():
    if _CAIRO is not None:
        return datetime.now(_CAIRO)
    return datetime.now()


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _row_to_dict(row):
    return {f: row[f] for f in _BOOKING_FIELDS if f in row.keys()}


def parse_when(text, now=None):
    """Parse "Saturday 11:00" / "السبت 11" / "tomorrow 18:30" / ISO date.

    Returns {"ok": True, "start": iso, "end": iso, "label": "..."} or
    {"ok": False, "error": ...}. Times are Africa/Cairo. A weekday in
    the past (or today with the time already passed) means NEXT week.
    """
    raw = (text or "").strip()
    low = raw.lower()
    now = now or _now_cairo()
    # --- time: HH:MM, HH, with am/pm or صباحاً/مساءً ---
    hour = None
    minute = 0
    m = re.search(r"(\d{1,2})[:.](\d{2})", raw)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
    else:
        m = re.search(r"(\d{1,2})", raw)
        if m:
            hour = int(m.group(1))
    if hour is None or not (0 <= hour <= 23) or not (0 <= minute <= 59):
        return {"ok": False,
                "error": "no time found in %r — say e.g. 'Saturday 11:00' "
                         "or 'السبت 11'" % raw}
    if re.search(r"(pm|مساء|مساءً|م\b)", low):
        if hour < 12:
            hour += 12
    elif re.search(r"(am|صباحا|صباحاً|ص\b)", low):
        if hour == 12:
            hour = 0
    # --- day ---
    day = now.date()
    label_day = None
    if re.search(r"tomorrow|بكرة|غداً|غدا", low):
        day = day + timedelta(days=1)
        label_day = "tomorrow"
    elif re.search(r"today|اليوم|النهاردة|النهارده", low):
        label_day = "today"
    else:
        target = None
        for name, num in _AR_DAYS.items():
            if name in raw:
                target = num
                label_day = name
                break
        if target is None:
            for name, num in _EN_DAYS.items():
                if name in low:
                    target = num
                    label_day = name
                    break
        if target is not None:
            delta = (target - day.weekday()) % 7
            candidate = datetime(day.year, day.month, day.day,
                                 hour, minute)
            if delta == 0 and candidate <= now.replace(second=0,
                                                       microsecond=0):
                delta = 7
            day = day + timedelta(days=delta)
        else:
            m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
            if m:
                try:
                    day = datetime(int(m.group(1)), int(m.group(2)),
                                   int(m.group(3))).date()
                    label_day = day.isoformat()
                except ValueError:
                    return {"ok": False,
                            "error": "bad date in %r" % raw}
            elif label_day is None:
                return {"ok": False,
                        "error": "no day found in %r — say e.g. "
                                 "'Saturday 11:00' or 'السبت 11'" % raw}
    start = datetime(day.year, day.month, day.day, hour, minute)
    if _CAIRO is not None and start.tzinfo is None:
        start = start.replace(tzinfo=_CAIRO)
    end = start + timedelta(minutes=DEFAULT_DURATION_MIN)
    label = "%s %d/%d %02d:%02d" % (
        label_day or _AR_WEEKDAYS[start.weekday()], start.day,
        start.month, hour, minute)
    return {"ok": True, "start": start.isoformat(), "end": end.isoformat(),
            "label": label}


def _parse_event_window(ev):
    def _get(when):
        try:
            return datetime.fromisoformat(str(when).replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None
    return _get(ev.get("start")), _get(ev.get("end"))


def check_conflict(start_iso, end_iso):
    """Conflict check against Google Calendar (read-only list).

    Returns {"ok": True, "conflict": bool, "events": [...]} or
    {"ok": False, "error": ...} when the calendar is unreachable —
    never a silent "free".
    """
    try:
        import calendar as cal_channel  # noqa: E402
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "calendar channel unavailable: %s" % exc}
    try:
        start = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
        end = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
    except ValueError as exc:
        return {"ok": False, "error": "bad booking window: %s" % exc}
    days = max(1, (start.date() - _now_cairo().date()).days + 2)
    result = cal_channel.list_events(days=days, max_results=50)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "calendar list failed")}
    clashes = []
    for ev in result.get("events") or []:
        es, ee = _parse_event_window(ev)
        if es is None:
            continue
        if ee is None:
            ee = es + timedelta(minutes=DEFAULT_DURATION_MIN)
        if es < end and start < ee:
            clashes.append(ev)
    return {"ok": True, "conflict": bool(clashes), "events": clashes}


def _calendar_write_available():
    """True only when the write scope is in google_auth AND libs exist."""
    try:
        import google_auth  # noqa: E402
    except Exception:  # noqa: BLE001
        return False, "google_auth helper unavailable"
    scopes = getattr(google_auth, "CALENDAR_WRITE_SCOPES", None)
    if not scopes:
        return False, CONSENT_STEPS
    if not getattr(google_auth, "google_libs_available", lambda: False)():
        return False, ("google-api-python-client not installed — "
                       "pip install google-api-python-client "
                       "google-auth-oauthlib (free).")
    return True, ""


def _create_calendar_event(title, start_iso, end_iso, description=""):
    """Create the Google Calendar event. Returns event dict or error."""
    ok, err = _calendar_write_available()
    if not ok:
        return {"ok": False, "error": err}
    try:
        import google_auth  # noqa: E402
        from googleapiclient.discovery import build  # type: ignore
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "calendar libs unavailable: %s" % exc}
    creds = google_auth.get_credentials(google_auth.CALENDAR_WRITE_SCOPES)
    if creds is None:
        return {"ok": False, "error": CONSENT_STEPS}
    try:
        service = build("calendar", "v3", credentials=creds)
        ev = service.events().insert(
            calendarId="primary",
            body={"summary": title,
                  "description": description or "",
                  "start": {"dateTime": start_iso,
                            "timeZone": "Africa/Cairo"},
                  "end": {"dateTime": end_iso,
                          "timeZone": "Africa/Cairo"}}).execute()
        return {"ok": True, "event_id": ev.get("id", ""),
                "link": ev.get("htmlLink", "")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Calendar create failed: %s" % exc}


def create_booking(when_text, lead_id=None, unit_code="", title="",
                   notes="", path=None):
    """Book a viewing. Conflict-checked; calendar write is consent-gated.

    Success -> booking status 'confirmed' + WhatsApp confirmation DRAFT
    queued (approval-gated, never sent). No write scope -> ok=False,
    booking saved as 'needs_calendar_consent', no confirmation drafted.
    Calendar unreachable -> ok=False, booking saved as
    'needs_calendar_check'. Nothing is ever silently skipped.
    """
    parsed = parse_when(when_text)
    if not parsed.get("ok"):
        return parsed
    title = title or ("Viewing%s" % (" — unit %s" % unit_code if unit_code else ""))
    conn = _connect(path)
    try:
        cur = conn.execute(
            "INSERT INTO bookings (lead_id, unit_code, title, start, end, "
            "status, notes, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (lead_id, unit_code, title, parsed["start"], parsed["end"],
             "pending", notes or "", _now_iso()))
        conn.commit()
        booking_id = cur.lastrowid
    except Exception:
        conn.close()
        raise
    try:
        conflict = check_conflict(parsed["start"], parsed["end"])
    except Exception as exc:  # noqa: BLE001
        conflict = {"ok": False, "error": str(exc)}
    if not conflict.get("ok"):
        # Calendar unreachable: the request is NOT lost — it is saved as
        # needs_calendar_check and reported as failed. Ramalah will not
        # guess the slot is free, and no confirmation is drafted.
        conn.execute("UPDATE bookings SET status=? WHERE id=?",
                     ("needs_calendar_check", booking_id))
        conn.commit()
        conn.close()
        return {"ok": False, "booking_id": booking_id,
                "status": "needs_calendar_check",
                "when": parsed["label"],
                "error": conflict.get("error"),
                "note": "Booking NOT confirmed — the calendar could not "
                        "be checked, so Ramalah will not guess it is free. "
                        "The request is saved; retry once the calendar "
                        "is connected."}
    if conflict.get("conflict"):
        conn.execute("UPDATE bookings SET status=? WHERE id=?",
                     ("conflict", booking_id))
        conn.commit()
        conn.close()
        return {"ok": False, "booking_id": booking_id,
                "status": "conflict",
                "error": "conflict with existing event(s)",
                "events": conflict.get("events"),
                "note": "Pick another time — the calendar already has "
                        "something at %s." % parsed["label"]}
    try:
        created = _create_calendar_event(
            title, parsed["start"], parsed["end"],
            "Booked by Ramalah. Lead #%s. Unit %s."
            % (lead_id or "-", unit_code or "-"))
        if not created.get("ok"):
            conn.execute("UPDATE bookings SET status=? WHERE id=?",
                         ("needs_calendar_consent", booking_id))
            conn.commit()
            return {"ok": False, "booking_id": booking_id,
                    "status": "needs_calendar_consent",
                    "when": parsed["label"],
                    "error": created.get("error")}
        conn.execute("UPDATE bookings SET status=?, calendar_event_id=? "
                     "WHERE id=?",
                     ("confirmed", created.get("event_id", ""), booking_id))
        conn.commit()
        booking = get_booking(booking_id, conn=conn)
        # Confirmation DRAFT only — Karim approves before it is sent.
        draft = None
        lead_phone = ""
        if lead_id:
            try:
                from leads import get_lead  # noqa: E402
                lead = get_lead(lead_id)
                lead_phone = (lead or {}).get("phone") or ""
            except Exception:
                lead_phone = ""
        if lead_phone:
            try:
                import whatsapp  # noqa: E402
                rec = whatsapp.queue_draft(
                    lead_phone, "booking confirmation",
                    "تم حجز المعاينة ✅\n%s\n%s\nلو حابب تغيّر المعاد رد "
                    "علينا." % (title, parsed["label"]))
                draft = {"whatsapp_draft_id": str(rec.get("id", ""))}
            except Exception:  # noqa: BLE001
                draft = None
        try:
            from metrics import record_event  # noqa: E402
            record_event("booking", "calendar", lead_id,
                         "viewing booked: %s" % parsed["label"])
        except Exception:
            pass
        return {"ok": True, "booking": booking,
                "confirmation_draft": draft,
                "note": "Booked on the calendar. Confirmation is a DRAFT "
                        "only — Karim approves it in the WhatsApp drafts "
                        "queue before anything is sent."}
    finally:
        conn.close()


def get_booking(booking_id, path=None, conn=None):
    own = conn is None
    conn = conn or _connect(path)
    try:
        row = conn.execute("SELECT * FROM bookings WHERE id=?",
                           (int(booking_id),)).fetchone()
        return _row_to_dict(row) if row else None
    finally:
        if own:
            conn.close()


def list_bookings(status=None, limit=50, path=None):
    """Bookings, soonest first. Empty store -> empty list."""
    conn = _connect(path)
    try:
        sql = "SELECT * FROM bookings"
        args = []
        if status:
            sql += " WHERE status=?"
            args.append(status)
        sql += " ORDER BY start LIMIT ?"
        args.append(max(1, min(int(limit), 200)))
        return [_row_to_dict(r) for r in conn.execute(sql, args)]
    finally:
        conn.close()


def bookings_today_lines(path=None):
    """Morning-of reminder lines for the Morning Brief (today's viewings)."""
    today = _now_cairo().date().isoformat()
    todays = [b for b in list_bookings(status="confirmed", path=path)
              if (b.get("start") or "")[:10] == today]
    if not todays:
        return []
    lines = ["📅 معاينات اليوم (%d):" % len(todays)]
    for b in todays:
        when = (b.get("start") or "")[11:16]
        lines.append("• %s — %s (وحدة %s)"
                     % (when, b.get("title") or "معاينة",
                        b.get("unit_code") or "؟"))
    lines.append("تذكير: أكّد مع العميل قبل المعاينة بساعة.")
    return lines


def record_outcome(booking_id, outcome, note="", path=None):
    """Log showed / no-show / rescheduled / cancelled back into the lead."""
    outcome = (outcome or "").lower()
    if outcome not in OUTCOMES:
        return {"ok": False, "error": "unknown outcome: %s (use %s)"
                % (outcome, "/".join(OUTCOMES))}
    conn = _connect(path)
    try:
        booking = get_booking(booking_id, conn=conn)
        if not booking:
            return {"ok": False, "error": "booking %s not found" % booking_id}
        conn.execute("UPDATE bookings SET outcome=?, status=? WHERE id=?",
                     (outcome,
                      "done" if outcome in ("showed", "no_show")
                      else ("cancelled" if outcome == "cancelled"
                            else "confirmed"),
                      booking_id))
        conn.commit()
        lead_id = booking.get("lead_id")
        if lead_id:
            try:
                from leads import set_status, get_lead  # noqa: E402
                lead = get_lead(lead_id)
                if lead:
                    if outcome == "no_show":
                        set_status(lead_id, "nurturing")
                    elif outcome == "cancelled":
                        set_status(lead_id, "lost")
                    elif outcome == "showed":
                        pass  # stays booked until the deal closes (won)
            except Exception:
                pass
        try:
            from metrics import record_event  # noqa: E402
            kind = {"showed": "viewing_showed",
                    "no_show": "viewing_no_show",
                    "rescheduled": "viewing_rescheduled"}.get(outcome)
            if kind:
                record_event(kind, "calendar", lead_id,
                             "booking #%s: %s %s"
                             % (booking_id, outcome, note or ""))
        except Exception:
            pass
        return {"ok": True, "booking": get_booking(booking_id, conn=conn)}
    finally:
        conn.close()


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah booking engine (item 187).")
    ap.add_argument("--parse", default="")
    ap.add_argument("--book-json", action="store_true",
                    help="read {when, lead_id, unit_code, title, notes} from stdin")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--status", default="")
    ap.add_argument("--today", action="store_true")
    ap.add_argument("--outcome", nargs=2, metavar=("ID", "OUTCOME"),
                    help="record outcome: --outcome 3 showed")
    args = ap.parse_args(argv)
    if args.parse:
        print(json.dumps(parse_when(args.parse), ensure_ascii=False, indent=2))
        return 0
    if args.book_json:
        try:
            payload = json.load(sys.stdin)
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": "bad JSON: %s" % exc},
                             ensure_ascii=False))
            return 1
        if not isinstance(payload, dict) or not payload.get("when"):
            print(json.dumps({"ok": False,
                              "error": "expected {when, ...} JSON"},
                             ensure_ascii=False))
            return 1
        print(json.dumps(create_booking(
            payload.get("when", ""), payload.get("lead_id"),
            payload.get("unit_code", ""), payload.get("title", ""),
            payload.get("notes", "")), ensure_ascii=False, indent=2))
        return 0
    if args.list:
        print(json.dumps({"ok": True, "bookings": list_bookings(
            status=args.status or None)}, ensure_ascii=False, indent=2))
        return 0
    if args.today:
        lines = bookings_today_lines()
        print("\n".join(lines) if lines else "لا معاينات اليوم.")
        return 0
    if args.outcome:
        print(json.dumps(record_outcome(int(args.outcome[0]),
                                        args.outcome[1]),
                         ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
