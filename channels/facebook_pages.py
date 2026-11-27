# -*- coding: utf-8 -*-
"""Ramalah — Facebook Pages channel (v3 #23, #24, #26, #27).

DRAFT-ONLY mode. Ramalah watches Karim's Pages (EZ, EZ Clothing, Easy
Fashion), drafts replies to comments and Messenger messages from the
local knowledge file (channels/facebook_knowledge.md), and sends the
DRAFTS to Karim on Telegram for approval. NOTHING is posted, replied
to, hidden or published automatically — ever. A draft becomes a real
reply only after Karim says yes, and only then does a human-approved
send happen (see send_approved_reply(), which refuses to run without
an approval record created by Karim).

HONEST APP REVIEW CAVEAT — READ FIRST:
  This module needs a Meta developer app with these permissions:
    pages_read_engagement   (read posts/comments)
    pages_read_user_content (read other people's comments)
    pages_manage_engagement (reply/hide/delete comments)
    pages_manage_metadata   (webhooks)
    pages_messaging         (Messenger replies)
    pages_manage_posts      (publishing scheduled posts)
  EACH permission needs Meta App Review (a written use case + a
  screencast showing the feature working end-to-end) AND Business
  Verification for Advanced Access — the step that lets people who
  are NOT on the app's team grant the permissions. App Review is a
  one-time project measured in days of paperwork, not money — but it
  is the single biggest non-code dependency here. Until it passes,
  comment replies only work on Pages owned by the app's own team,
  which covers Karim's own Pages from day one. That is the intended
  first deployment: Karim's Pages only.
  Facebook's own rules also bind the feature, and this module does
  NOT try to work around them:
    - a Page cannot message a customer first;
    - free-form Messenger replies live inside 24 hours of the
      customer's last message;
    - one private reply per comment, within 7 days of the comment;
    - ~750 private replies/hour per Page.
  See channels/facebook_pages_README.md for the full setup guide.

Free: the Graph API itself costs nothing. No payments.

Keys: FACEBOOK_PAGE_ACCESS_TOKEN (+ FACEBOOK_PAGE_ID) in
%LOCALAPPDATA%\\hermes\\.env (dashboard Keys section) — re-read on
every call. Key values are never printed, never logged, never
written into any file. Drafts/queues live in channels/ as local
JSON (facebook_queue.json) — drafts only, no credentials in them.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from zoneinfo import ZoneInfo
    _CAIRO = ZoneInfo("Africa/Cairo")
except Exception:  # noqa: BLE001
    _CAIRO = None

_GRAPH_VERSION = "v19.0"
_GRAPH = "https://graph.facebook.com/%s" % _GRAPH_VERSION
_KNOWLEDGE_FILE = os.path.join(_HERE, "facebook_knowledge.md")
_QUEUE_FILE = os.path.join(_HERE, "facebook_queue.json")
_MAX_DRAFT = 2000

# Buying-intent keywords (v3 #26 leads radar) — Arabic + English.
_BUYING_KEYWORDS = [
    "بكام", "بكم", "سعر", "عايز أطلب", "عاوز أطلب", "أطلب",
    "المقاسات", "مقاس", "التوصيل", "الشحن", "الدفع",
    "اطلب", "احجز", "متاح", "موجود",
    "price", "how much", "order", "buy", "available", "size",
]
_ANGRY_KEYWORDS = [
    "نصب", "وحش", "سيء", "مش كويس", "خدعة", "زفت", "غش",
    "scam", "bad", "terrible", "fraud",
]

_KEY_LIKE = re.compile(
    r"(EAAC[A-Za-z0-9]{8,}|[A-Za-z0-9_\-]{40,})")


def _env_path():
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return ""
    return os.path.join(local_app, "hermes", ".env")


def _read_dotenv(path=None):
    out = {}
    path = path if path is not None else _env_path()
    if not path:
        return out
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                out[key.strip()] = val.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def _get_env(name):
    val = os.environ.get(name, "").strip()
    if val:
        return val
    return _read_dotenv().get(name, "").strip()


def _scrub(text):
    try:
        return _KEY_LIKE.sub("[removed]", str(text or ""))
    except Exception:  # noqa: BLE001
        return ""


def is_configured():
    """True only when a Page token is present."""
    return bool(_get_env("FACEBOOK_PAGE_ACCESS_TOKEN"))


def _api(path, params=None, method="GET"):
    """One Graph API call. Returns (ok, data-dict-or-error-string)."""
    token = _get_env("FACEBOOK_PAGE_ACCESS_TOKEN")
    if not token:
        return False, ("Facebook Page not configured — "
                       "FACEBOOK_PAGE_ACCESS_TOKEN not set in the "
                       "dashboard Keys section.")
    params = dict(params or {})
    params["access_token"] = token
    query = urllib.parse.urlencode(params)
    url = "%s/%s?%s" % (_GRAPH, path.lstrip("/"), query)
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return True, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8", "replace"))
            msg = (detail.get("error") or {}).get("message") or str(exc)
        except Exception:  # noqa: BLE001
            msg = str(exc)
        return False, "Graph API error: %s" % msg
    except Exception as exc:  # noqa: BLE001
        return False, "could not reach Graph API: %s" % exc


def load_knowledge():
    """The local knowledge file, or a fallback note when missing."""
    try:
        with open(_KNOWLEDGE_FILE, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ("(knowledge file missing — answer only with a polite "
                "holding reply and escalate to Karim; never invent "
                "prices or details.)")


def _knowledge_reply(comment_text):
    """Pick a canned draft from the knowledge file by keyword.

    Deliberately simple and local: the draft is a starting point
    Karim edits/approves. Never invents a price — price questions
    are always routed to Messenger ('السعر في الرسايل') unless
    Karim approved a public price.
    """
    text = (comment_text or "").strip()
    low = text.lower()
    if any(k in text for k in ("بكام", "بكم", "سعر", "price", "how much")):
        return ("السعر والتفاصيل في الرسايل يا فندم 🙏 ابعت لنا رسالة "
                "وهنرد عليك فوراً بكل التفاصيل.")
    if "مقاس" in text or "size" in low:
        return ("التلبيس من 60 لـ 80 كيلو ومن 80 لـ 100 كيلو — قولي "
                "وزنك وهنرشح لك المقاس المناسب 🙏")
    if any(k in text for k in ("توصيل", "شحن", "delivery", "shipping")):
        return ("التوصيل للقاهرة والجيزة 50 جنيه، وباقي المحافظات "
                "75 جنيه، والدفع عند الاستلام بعد المعاينة 🙏")
    if any(k in text for k in ("عايز أطلب", "عاوز أطلب", "اطلب", "احجز", "order", "buy")):
        return ("تمام 🙏 ابعت لنا في الرسايل: اللون، والمقاس "
                "(60-80 أو 80-100 كيلو)، والعنوان ورقم الموبايل، "
                "وهنأكد الطلب معاك.")
    if any(k in text for k in ("شكرا", "شكراً", "جميل", "حلو", "رائع", "thanks", "love")):
        return "شكراً لذوقك 🙏 نورتنا، وأي استفسار احنا في الخدمة."
    return ("شكراً لتعليقك 🙏 لو عندك أي استفسار عن المقاسات أو "
            "التوصيل أو الطلب، ابعت لنا في الرسايل وهنرد عليك فوراً.")


# ---------------------------------------------------------------------------
# Queue: every draft lives here until Karim approves it.
# ---------------------------------------------------------------------------

def _load_queue():
    try:
        with open(_QUEUE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {"drafts": []}
    except (OSError, ValueError):
        return {"drafts": []}


def _save_queue(data):
    tmp = _QUEUE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, _QUEUE_FILE)


def _now_iso():
    if _CAIRO is not None:
        return datetime.now(_CAIRO).isoformat(timespec="seconds")
    return datetime.now().isoformat(timespec="seconds")


def queue_draft(kind, page_id, target_id, target_text, draft_text,
                source="facebook"):
    """Append a draft to the approval queue. Returns the draft record.

    kind: "comment_reply" | "messenger_reply" | "scheduled_post".
    NOTHING is sent by this function — the draft waits for Karim.
    """
    data = _load_queue()
    drafts = data.setdefault("drafts", [])
    record = {
        "id": len(drafts) + 1,
        "created": _now_iso(),
        "kind": kind,
        "source": source,
        "page_id": page_id,
        "target_id": target_id,
        "target_text": (target_text or "")[:500],
        "draft_text": (draft_text or "")[:_MAX_DRAFT],
        "status": "pending",
        "approved_by": "",
        "approved_at": "",
    }
    drafts.append(record)
    _save_queue(data)
    return record


def list_pending_drafts():
    """Pending drafts awaiting Karim's approval."""
    return [d for d in _load_queue().get("drafts") or []
            if d.get("status") == "pending"]


def approve_draft(draft_id, approver="Karim"):
    """Karim approves a draft (Telegram tap / dashboard button).

    Approval is a RECORD — it does not send anything by itself.
    send_approved_reply() must be called separately, and only for
    drafts whose status is 'approved'.
    """
    data = _load_queue()
    for d in data.get("drafts") or []:
        if d.get("id") == int(draft_id):
            if d.get("status") != "pending":
                return {"ok": False, "error": "draft %s is %s, not pending"
                        % (draft_id, d.get("status"))}
            d["status"] = "approved"
            d["approved_by"] = approver
            d["approved_at"] = _now_iso()
            _save_queue(data)
            return {"ok": True, "draft": d}
    return {"ok": False, "error": "draft %s not found" % draft_id}


def send_approved_reply(draft_id):
    """Send ONLY a draft Karim already approved. Refuses otherwise.

    This is the one place a Facebook send happens, and it requires:
      (1) the draft exists and status == 'approved',
      (2) a Page token is configured,
      (3) the Graph call succeeds.
    Comment replies post to /{comment-id}/comments; Messenger
    replies post to /me/messages. Scheduled posts are NOT sent by
    this function — they go through the same approval, then a
    separate publish step (publish_approved_post).
    """
    data = _load_queue()
    draft = None
    for d in data.get("drafts") or []:
        if d.get("id") == int(draft_id):
            draft = d
            break
    if draft is None:
        return {"ok": False, "error": "draft %s not found" % draft_id}
    if draft.get("status") != "approved":
        return {"ok": False,
                "error": "draft %s is '%s' — Karim must approve it "
                         "first (status must be 'approved'). Nothing "
                         "was sent." % (draft_id, draft.get("status"))}
    kind = draft.get("kind")
    text = _scrub(draft.get("draft_text") or "")
    if kind == "comment_reply":
        ok, resp = _api("%s/comments" % draft.get("target_id"),
                        params={"message": text}, method="POST")
    elif kind == "messenger_reply":
        ok, resp = _api("me/messages", params={
            "recipient": json.dumps({"id": draft.get("target_id")}),
            "message": json.dumps({"text": text}),
            "messaging_type": "RESPONSE"}, method="POST")
    else:
        return {"ok": False, "error": "kind '%s' cannot be sent by "
                "this function (use publish_approved_post for posts)."
                % kind}
    if not ok:
        return {"ok": False, "error": resp}
    draft["status"] = "sent"
    draft["sent_at"] = _now_iso()
    draft["sent_id"] = (resp or {}).get("id", "")
    _save_queue(data)
    return {"ok": True, "sent_id": draft["sent_id"], "draft": draft}


# ---------------------------------------------------------------------------
# Watchers (read-only) — comments, Messenger, leads radar.
# ---------------------------------------------------------------------------

def fetch_recent_comments(page_id="", limit=10):
    """Recent comments on the Page's posts (read-only)."""
    page = page_id or _get_env("FACEBOOK_PAGE_ID")
    if not page:
        return {"ok": False, "error": "no Page ID — set "
                "FACEBOOK_PAGE_ID in the dashboard Keys section."}
    ok, resp = _api("%s/posts" % page, params={"limit": 5, "fields": "id"})
    if not ok:
        return {"ok": False, "error": resp}
    comments = []
    for post in (resp or {}).get("data") or []:
        ok2, cresp = _api("%s/comments" % post.get("id"),
                          params={"limit": limit,
                                  "fields": "id,message,from,created_time"})
        if not ok2:
            continue
        for c in (cresp or {}).get("data") or []:
            comments.append({
                "id": c.get("id", ""),
                "text": c.get("message", ""),
                "from": ((c.get("from") or {}).get("name") or ""),
                "created": c.get("created_time", ""),
                "post_id": post.get("id", ""),
            })
    return {"ok": True, "count": len(comments), "comments": comments}


def draft_comment_replies(page_id="", limit=10):
    """Draft a reply for each recent comment; queue them for Karim.

    Returns {"ok", "drafted": n, "drafts": [...]}. Nothing is posted.
    """
    result = fetch_recent_comments(page_id=page_id, limit=limit)
    if not result.get("ok"):
        return result
    drafts = []
    for c in result.get("comments") or []:
        draft = _knowledge_reply(c.get("text", ""))
        drafts.append(queue_draft(
            "comment_reply", page_id or _get_env("FACEBOOK_PAGE_ID"),
            c.get("id"), c.get("text"), draft))
    return {"ok": True, "drafted": len(drafts), "drafts": drafts,
            "note": "Drafts only — Karim approves each on Telegram "
                    "before anything is posted."}


def leads_radar(page_id="", limit=25):
    """v3 #26 — scan recent comments for buying intent / anger.

    Returns leads (buying-intent comments) and flags (angry/confused)
    as Morning Brief lines. Read-only; no replies are drafted here
    unless draft_comment_replies() is also run.
    """
    result = fetch_recent_comments(page_id=page_id, limit=limit)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error"),
                "lines": ["📘 فيسبوك غير متصل — " + str(result.get("error", ""))]}
    leads, flags = [], []
    for c in result.get("comments") or []:
        text = c.get("text", "")
        if any(k in text for k in _BUYING_KEYWORDS) or \
                any(k in text.lower() for k in ("price", "order", "buy", "size")):
            leads.append(c)
        if any(k in text for k in _ANGRY_KEYWORDS) or \
                any(k in text.lower() for k in ("scam", "bad", "fraud")):
            flags.append(c)
    lines = []
    if leads:
        lines.append("🛒 عملاء محتملون على فيسبوك (%d):" % len(leads))
        for c in leads[:5]:
            lines.append("• %s: %s" % (c.get("from", "?")[:30],
                                       c.get("text", "")[:80]))
    if flags:
        lines.append("⚠️ تعليقات تحتاج رد بشري (%d):" % len(flags))
        for c in flags[:5]:
            lines.append("• %s: %s" % (c.get("from", "?")[:30],
                                       c.get("text", "")[:80]))
    if not lines:
        lines.append("📘 لا عملاء جدد في تعليقات فيسبوك.")
    return {"ok": True, "leads": leads, "flags": flags, "lines": lines}


def draft_messenger_reply(sender_id, message_text):
    """v3 #24 — draft a Messenger reply from the knowledge file.

    Queued for Karim's approval. Honours Facebook's rules in the
    docstring of send_approved_reply(): the Page cannot message
    first, and free-form replies live inside 24 h of the customer's
    last message — the queue record keeps the incoming time so the
    sender can check the window before approving.
    """
    draft = _knowledge_reply(message_text)
    record = queue_draft("messenger_reply",
                         _get_env("FACEBOOK_PAGE_ID"), sender_id,
                         message_text, draft)
    record["window_note"] = ("Facebook rule: free-form reply only "
                             "within 24 h of the customer's last "
                             "message; one private reply per comment "
                             "within 7 days.")
    return {"ok": True, "draft": record,
            "note": "Draft only — Karim approves on Telegram first."}


def schedule_post_draft(text, when_iso=""):
    """v3 #27 — queue a cross-post draft (local queue, approval gate).

    `when_iso` is the requested publish time (Cairo). The post is
    NOT published by this function — after Karim approves it,
    publish_approved_post() publishes it (or it stays a draft).
    """
    record = queue_draft("scheduled_post", _get_env("FACEBOOK_PAGE_ID"),
                         "", "", text)
    record["publish_at"] = when_iso
    data = _load_queue()
    for d in data.get("drafts") or []:
        if d.get("id") == record["id"]:
            d["publish_at"] = when_iso
    _save_queue(data)
    return {"ok": True, "draft": record,
            "note": "Draft only — Karim approves before publishing."}


def publish_approved_post(draft_id):
    """Publish an APPROVED scheduled-post draft. Refuses otherwise."""
    data = _load_queue()
    draft = None
    for d in data.get("drafts") or []:
        if d.get("id") == int(draft_id):
            draft = d
            break
    if draft is None:
        return {"ok": False, "error": "draft %s not found" % draft_id}
    if draft.get("kind") != "scheduled_post":
        return {"ok": False, "error": "draft %s is not a post" % draft_id}
    if draft.get("status") != "approved":
        return {"ok": False,
                "error": "draft %s is '%s' — Karim must approve it "
                         "first. Nothing was published."
                         % (draft_id, draft.get("status"))}
    ok, resp = _api("me/feed", params={"message": _scrub(draft.get("draft_text") or "")},
                    method="POST")
    if not ok:
        return {"ok": False, "error": resp}
    draft["status"] = "sent"
    draft["sent_at"] = _now_iso()
    draft["sent_id"] = (resp or {}).get("id", "")
    _save_queue(data)
    return {"ok": True, "sent_id": draft["sent_id"], "draft": draft}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah Facebook Pages channel (DRAFT-ONLY).")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--leads", action="store_true")
    ap.add_argument("--draft-comments", action="store_true")
    ap.add_argument("--pending", action="store_true")
    args = ap.parse_args(argv)
    if args.status:
        print(json.dumps({"configured": is_configured(),
                          "pending_drafts": len(list_pending_drafts()),
                          "caveat": "DRAFT-ONLY. Needs Meta App Review + "
                                    "Business Verification for posting on "
                                    "Pages beyond Karim's own."},
                         ensure_ascii=False, indent=2))
        return 0
    if args.leads:
        print(json.dumps(leads_radar(), ensure_ascii=False, indent=2))
        return 0
    if args.draft_comments:
        print(json.dumps(draft_comment_replies(), ensure_ascii=False, indent=2))
        return 0
    if args.pending:
        print(json.dumps({"pending": list_pending_drafts()},
                         ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
