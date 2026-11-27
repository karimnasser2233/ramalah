# -*- coding: utf-8 -*-
"""Ramalah — Gmail channel (v3 #19) + triage rules (v3 #20).

Read / search / summarise the inbox, DRAFT replies (never send
without Karim's approval — drafts are created with the Gmail drafts
API, or returned as text for Karim to approve on Telegram), and feed
a daily digest into the Morning Brief.

Auth: shared helper channels/google_auth.py (OAuth, encrypted token
on the device). google-api-python-client is OPTIONAL — this module
imports and runs without it; every public function then returns
{"ok": False, "error": "not installed ..."} instead of crashing.

Approval gate (hard rule): NOTHING is sent from here. send is not
even implemented in this module — a draft is the furthest Ramalah goes,
and Karim approves it on Telegram before anything leaves the inbox.
"""

import base64
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from google_auth import (  # noqa: E402
        GMAIL_SCOPES, get_credentials, google_libs_available, status as auth_status)
except Exception:  # noqa: BLE001 — google_auth itself is stdlib-only
    GMAIL_SCOPES = []
    get_credentials = None  # type: ignore
    google_libs_available = lambda: False  # noqa: E731
    auth_status = lambda: {"ok": False, "connected": False,  # noqa: E731
                           "error": "google_auth helper unavailable"}

try:
    from googleapiclient.discovery import build  # type: ignore
    from googleapiclient.errors import HttpError  # type: ignore
    _GMAIL_LIB = True
except Exception:  # noqa: BLE001 — optional dep
    build = None  # type: ignore
    HttpError = Exception  # type: ignore
    _GMAIL_LIB = False

_RULES_FILE = os.path.join(_HERE, "gmail_rules.json")
_MAX_SNIPPET = 300


def libs_installed():
    return bool(_GMAIL_LIB and google_libs_available())


def _service():
    """Gmail API service, or None (with the reason in _service.error)."""
    if not libs_installed():
        _service.error = ("google-api-python-client not installed — "
                          "pip install google-api-python-client "
                          "google-auth-oauthlib (free). Gmail channel "
                          "is offline until then.")
        return None
    creds = get_credentials(GMAIL_SCOPES) if get_credentials else None
    if creds is None:
        _service.error = ("Gmail not connected — no Google account "
                          "linked yet. Run: python channels/google_auth.py "
                          "--authorize gmail (Karim signs in himself).")
        return None
    try:
        return build("gmail", "v1", credentials=creds)
    except Exception as exc:  # noqa: BLE001
        _service.error = "could not build Gmail client: %s" % exc
        return None


_service.error = ""


def _headers(payload):
    out = {}
    for h in payload.get("headers") or []:
        out[h.get("name", "").lower()] = h.get("value", "")
    return out


def _body_text(payload):
    """Best-effort plain-text body from a Gmail message payload."""
    def _decode(part):
        data = (part.get("body") or {}).get("data") or ""
        if not data:
            return ""
        try:
            return base64.urlsafe_b64decode(data + "==").decode(
                "utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            return ""

    mime = payload.get("mimeType", "")
    if mime == "text/plain":
        return _decode(payload)
    for part in payload.get("parts") or []:
        if part.get("mimeType") == "text/plain":
            return _decode(part)
    for part in payload.get("parts") or []:
        text = _body_text(part)
        if text:
            return text
    return _decode(payload)


def _summarise_text(text, max_chars=600):
    """Local extractive summary: first meaningful lines, no API call."""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith(">")]
    out = " ".join(lines)
    out = re.sub(r"\s+", " ", out).strip()
    if len(out) > max_chars:
        out = out[:max_chars].rsplit(" ", 1)[0].rstrip() + "…"
    return out or "(no readable text)"


def load_rules():
    """Triage rules from gmail_rules.json ({} when missing)."""
    try:
        with open(_RULES_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def triage(message):
    """Apply gmail_rules.json to one message dict.

    Returns the message dict with "triage" added:
    {label, vip, needs_decision, draft_hint}. Pure local rules —
    no model call, no network.
    """
    rules = load_rules()
    sender = (message.get("from") or "").lower()
    subject = message.get("subject") or ""
    tri = {"label": "inbox", "vip": False, "needs_decision": False,
           "draft_hint": ""}
    for rule in rules.get("sender_rules") or []:
        if (rule.get("match") or "").lower() in sender:
            tri["label"] = rule.get("label", tri["label"])
            tri["vip"] = bool(rule.get("vip", tri["vip"]))
            tri["needs_decision"] = bool(
                rule.get("needs_decision", tri["needs_decision"]))
            tri["draft_hint"] = rule.get("draft_hint", tri["draft_hint"])
            break
    for kw in rules.get("needs_decision_keywords") or []:
        if kw.lower() in subject.lower():
            tri["needs_decision"] = True
    for kw in rules.get("vip_keywords") or []:
        if kw.lower() in subject.lower():
            tri["vip"] = True
    message["triage"] = tri
    return message


def list_inbox(query="", max_results=10):
    """Search/list inbox messages (newest first). Offline-safe dict."""
    service = _service()
    if service is None:
        return {"ok": False, "error": _service.error}
    try:
        resp = service.users().messages().list(
            userId="me", q=query or "in:inbox",
            maxResults=max(1, min(int(max_results), 25))).execute()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Gmail list failed: %s" % exc}
    out = []
    for item in resp.get("messages") or []:
        try:
            full = service.users().messages().get(
                userId="me", id=item["id"], format="full").execute()
        except Exception:  # noqa: BLE001
            continue
        headers = _headers(full.get("payload") or {})
        body = _body_text(full.get("payload") or {})
        msg = {
            "id": item["id"],
            "from": headers.get("from", ""),
            "subject": headers.get("subject", ""),
            "date": headers.get("date", ""),
            "snippet": (full.get("snippet") or "")[:_MAX_SNIPPET],
            "summary": _summarise_text(body),
        }
        out.append(triage(msg))
    return {"ok": True, "count": len(out), "messages": out}


def read_message(message_id):
    """Full text of one message (id from list_inbox)."""
    service = _service()
    if service is None:
        return {"ok": False, "error": _service.error}
    try:
        full = service.users().messages().get(
            userId="me", id=str(message_id), format="full").execute()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Gmail read failed: %s" % exc}
    headers = _headers(full.get("payload") or {})
    body = _body_text(full.get("payload") or {})
    return {"ok": True, "message": triage({
        "id": str(message_id),
        "from": headers.get("from", ""),
        "subject": headers.get("subject", ""),
        "date": headers.get("date", ""),
        "body": body,
        "summary": _summarise_text(body, 1200),
    })}


def draft_reply(message_id, reply_text, to=None):
    """Create a Gmail DRAFT reply — NEVER sends.

    Returns {"ok": True, "draft_id": ...} when the API draft was
    created, or {"ok": True, "draft_text": ...} when offline (the
    text is returned for Karim to approve on Telegram instead).
    Sending a draft still needs Karim's yes, in Gmail or on Telegram.
    """
    text = (reply_text or "").strip()
    if not text:
        return {"ok": False, "error": "empty reply text — nothing drafted"}
    service = _service()
    if service is None:
        return {"ok": True, "draft_id": None, "offline": True,
                "draft_text": text,
                "note": "Gmail offline (%s) — draft NOT created in "
                        "Gmail. Approve this text on Telegram and Ramalah "
                        "will create/send it once connected." % _service.error}
    original = read_message(message_id)
    headers = {}
    if original.get("ok"):
        headers = {"from": original["message"].get("from", ""),
                   "subject": original["message"].get("subject", "")}
    to_addr = to or headers.get("from", "")
    subject = headers.get("subject", "")
    if subject and not subject.lower().startswith("re:"):
        subject = "Re: " + subject
    raw = ("To: %s\r\nSubject: %s\r\nContent-Type: text/plain; "
           "charset=utf-8\r\n\r\n%s" % (to_addr, subject, text))
    encoded = base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")
    body = {"message": {"raw": encoded}}
    if str(message_id):
        body["message"]["threadId"] = None  # thread set by Gmail on reply
    try:
        created = service.users().drafts().create(
            userId="me", body=body).execute()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Gmail draft failed: %s" % exc}
    return {"ok": True, "draft_id": created.get("id"),
            "note": "DRAFT created in Gmail — NOT sent. Karim approves "
                    "before anything is sent."}


def daily_digest(max_results=10):
    """One short digest for the Morning Brief (Arabic lines)."""
    result = list_inbox("", max_results=max_results)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error"),
                "lines": ["📧 الإيميل غير متصل — " + str(result.get("error", ""))]}
    msgs = result.get("messages") or []
    if not msgs:
        return {"ok": True, "count": 0, "lines": ["📧 لا رسائل جديدة في الإيميل"]}
    vip = [m for m in msgs if (m.get("triage") or {}).get("vip")]
    need = [m for m in msgs if (m.get("triage") or {}).get("needs_decision")]
    lines = ["📧 الإيميل: %d رسائل جديدة" % len(msgs)]
    if vip:
        lines.append("⭐ مهم: " + "; ".join(
            "%s — %s" % (m.get("from", "?")[:40], m.get("subject", "")[:60])
            for m in vip[:3]))
    if need:
        lines.append("❓ يحتاج قرارك: " + "; ".join(
            m.get("subject", "")[:60] for m in need[:3]))
    for m in msgs[:5]:
        lines.append("• %s — %s" % (m.get("from", "?")[:40],
                                    m.get("subject", "")[:70]))
    return {"ok": True, "count": len(msgs), "vip": len(vip),
            "needs_decision": len(need), "lines": lines}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah Gmail channel (draft-only).")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--query", default="")
    ap.add_argument("--digest", action="store_true")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args(argv)
    if args.status:
        print(json.dumps(auth_status(), ensure_ascii=False, indent=2))
        return 0
    if args.digest:
        print(json.dumps(daily_digest(), ensure_ascii=False, indent=2))
        return 0
    if args.list:
        print(json.dumps(list_inbox(args.query), ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
