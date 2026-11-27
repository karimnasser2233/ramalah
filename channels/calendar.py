# -*- coding: utf-8 -*-
"""Ramalah — Google Calendar channel (v3 #21).

Read Google Calendar, build a meeting-prep card before each call
(who, what, last contact, open items), and send reminders. A call
never starts cold again.

READ-ONLY scope (calendar.readonly). Auth: shared helper
channels/google_auth.py (OAuth, encrypted token on the device).
google-api-python-client is OPTIONAL — this module imports and runs
without it; public functions then return a clear "not connected" /
"not installed" dict instead of crashing.
"""

import json
import os
import sys
from datetime import datetime, timedelta

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from google_auth import (  # noqa: E402
        CALENDAR_SCOPES, get_credentials, google_libs_available,
        status as auth_status)
except Exception:  # noqa: BLE001
    CALENDAR_SCOPES = []
    get_credentials = None  # type: ignore
    google_libs_available = lambda: False  # noqa: E731
    auth_status = lambda: {"ok": False, "connected": False,  # noqa: E731
                           "error": "google_auth helper unavailable"}

try:
    from googleapiclient.discovery import build  # type: ignore
    _CAL_LIB = True
except Exception:  # noqa: BLE001 — optional dep
    build = None  # type: ignore
    _CAL_LIB = False

try:
    from zoneinfo import ZoneInfo
    _CAIRO = ZoneInfo("Africa/Cairo")
except Exception:  # noqa: BLE001
    _CAIRO = None


def libs_installed():
    return bool(_CAL_LIB and google_libs_available())


def _service():
    if not libs_installed():
        _service.error = ("google-api-python-client not installed — "
                          "pip install google-api-python-client "
                          "google-auth-oauthlib (free). Calendar is "
                          "offline until then.")
        return None
    creds = get_credentials(CALENDAR_SCOPES) if get_credentials else None
    if creds is None:
        _service.error = ("Calendar not connected — no Google account "
                          "linked yet. Run: python channels/google_auth.py "
                          "--authorize calendar (Karim signs in himself).")
        return None
    try:
        return build("calendar", "v3", credentials=creds)
    except Exception as exc:  # noqa: BLE001
        _service.error = "could not build Calendar client: %s" % exc
        return None


_service.error = ""


def _now_cairo():
    if _CAIRO is not None:
        return datetime.now(_CAIRO)
    return datetime.now()


def _fmt_event(ev):
    start = (ev.get("start") or {}).get("dateTime") or (ev.get("start") or {}).get("date", "")
    end = (ev.get("end") or {}).get("dateTime") or (ev.get("end") or {}).get("date", "")
    attendees = [a.get("email", "") for a in ev.get("attendees") or []]
    return {
        "id": ev.get("id", ""),
        "summary": ev.get("summary", "(no title)"),
        "start": start,
        "end": end,
        "location": ev.get("location", ""),
        "description": (ev.get("description") or "")[:500],
        "attendees": attendees,
        "link": ev.get("htmlLink", ""),
    }


def list_events(days=7, max_results=20, calendar_id="primary"):
    """Upcoming events for the next `days` days. Offline-safe dict."""
    service = _service()
    if service is None:
        return {"ok": False, "error": _service.error}
    now = _now_cairo()
    try:
        resp = service.events().list(
            calendarId=calendar_id,
            timeMin=now.isoformat(),
            timeMax=(now + timedelta(days=days)).isoformat(),
            maxResults=max(1, min(int(max_results), 50)),
            singleEvents=True, orderBy="startTime").execute()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Calendar list failed: %s" % exc}
    return {"ok": True, "count": len(resp.get("items") or []),
            "events": [_fmt_event(ev) for ev in resp.get("items") or []]}


def meeting_prep(event):
    """A meeting-prep card for one event dict (from list_events).

    Pure local assembly — who, when, where, attendees, description.
    'Last contact / open items' lines are filled by the brain when it
    has memory of the attendee; here they are explicit placeholders
    so the card never invents a history (honest 'not stored' rule).
    """
    ev = event if isinstance(event, dict) else {}
    who = ", ".join(ev.get("attendees") or []) or "لا ضيوف مسجّلين"
    return {
        "ok": True,
        "card": {
            "title": ev.get("summary", "(no title)"),
            "when": "%s → %s" % (ev.get("start", "?"), ev.get("end", "?")),
            "where": ev.get("location", "") or "غير محدد",
            "who": who,
            "about": (ev.get("description") or "")[:500] or "لا وصف",
            "last_contact": "غير مسجّل — اسأل رمالة عن آخر تواصل مع الضيف",
            "open_items": "غير مسجّل — راجع مهام كريم المفتوحة قبل المكالمة",
            "link": ev.get("link", ""),
        },
    }


def reminders(days=1):
    """Short Arabic reminder lines for events in the next `days` days."""
    result = list_events(days=days, max_results=10)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error"),
                "lines": ["📅 التقويم غير متصل — " + str(result.get("error", ""))]}
    events = result.get("events") or []
    if not events:
        return {"ok": True, "count": 0,
                "lines": ["📅 لا اجتماعات في الـ %d يوم القادمة" % days]}
    lines = ["📅 اجتماعاتك القادمة (%d):" % len(events)]
    for ev in events:
        when = (ev.get("start") or "")[:16].replace("T", " ")
        lines.append("• %s — %s" % (when, ev.get("summary", "")))
    return {"ok": True, "count": len(events), "lines": lines,
            "events": events}


def today_brief_lines():
    """Reminder lines for the Morning Brief (today only)."""
    return reminders(days=1)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah Google Calendar channel (read-only).")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--reminders", action="store_true")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args(argv)
    if args.status:
        print(json.dumps(auth_status(), ensure_ascii=False, indent=2))
        return 0
    if args.reminders:
        print(json.dumps(reminders(days=args.days), ensure_ascii=False, indent=2))
        return 0
    if args.list:
        print(json.dumps(list_events(days=args.days), ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
