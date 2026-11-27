# -*- coding: utf-8 -*-
"""Ramalah — WhatsApp channel (Cloud API client, Ramalah v2 + v3 #25/#18).

Stdlib only (urllib + http.server). No unofficial WhatsApp libraries
— the official WhatsApp Cloud API only.

HONEST STATUS — READ THIS FIRST: this file is a READY SLOT, not a
live channel. Nothing here works until Karim does the Meta-side
setup, because WhatsApp has no "just a token" path:
  1. Create a Meta developer app at developers.facebook.com, add the
     "WhatsApp" product, and take the temporary (or a permanent)
     access token + the Phone Number ID of the test/business number.
     Meta gives a free test number; a real business number needs a
     Meta Business account and a verified business.
  2. Set a PUBLIC webhook URL. The laptop is not public, so use a
     free Cloudflare Tunnel (cloudflared) pointing at the port this
     stub listens on (default 8000) and paste that public URL as the
     webhook URL in the Meta app, with a verify token of Karim's
     choosing (any random string — it must match WHATSAPP_VERIFY_TOKEN
     in the .env file).
  3. Paste the token + Phone Number ID + verify token in the Ramalah
     dashboard, Keys section ("WhatsApp Business"). The code re-reads
     the .env file on every call, so a pasted key works without a
     restart of anything else.
  4. Run: python channels/whatsapp.py  (or channels/zaky-whatsapp.bat
     if the coordinator adds one) and keep the window + the tunnel
     open while you want Ramalah answering on WhatsApp.
Until those steps are done, is_configured() is False and send_text()
refuses to send anything — deliberately.

What this file does (v2):
  - is_configured() — True only when WHATSAPP_BUSINESS_TOKEN and
    WHATSAPP_PHONE_NUMBER_ID are both present in the .env file.
  - send_text(to, body) — POSTs a text message via the Cloud API.
    Returns "sent <message-id>" or a clear "error: ..." string.
    Never sends when not configured.
  - handle_webhook(body_bytes) — parses an incoming webhook payload,
    takes the first text message (sender + body), calls the brain
    (calls/zaky_brain.py — respond(text, state)) with a per-sender
    conversation state, and returns the reply text. It does NOT send
    anything itself — the caller (the webhook stub below, or any
    other server) sends the returned text with send_text().
  - __main__ webhook stub: GET /webhook verifies hub.verify_token
    against WHATSAPP_VERIFY_TOKEN; POST /webhook parses and replies
    via send_text().

What v3 adds (#25 WhatsApp Business replies, #18 voice notes):
  - Draft-and-approve flow: set WHATSAPP_APPROVAL_MODE=draft in the
    .env file and incoming messages get a DRAFTED reply queued in
    channels/whatsapp_drafts.json for Karim to approve on Telegram
    instead of an automatic reply. Default mode is "auto" (the v2
    behaviour) so existing setups keep working; Karim flips the
    switch when he wants the gate.
  - Voice-note replies: incoming audio messages are downloaded,
    transcribed with faster-whisper (if installed), answered by the
    brain, and — when WHATSAPP_VOICE_REPLIES=1 and Piper is
    installed — replied to as a voice note (Piper TTS -> Cloud API
    audio message). Otherwise the reply is text. Transcription and
    TTS are local and free; both are OPTIONAL and guarded.
  - 1,000-conversation counter: WhatsApp Cloud API gives the first
    1,000 service conversations a month free; beyond that Meta
    charges. This module counts outbound sends per calendar month in
    channels/whatsapp_usage.json and HARD-STOPS at 1,000 — send_text()
    refuses with a clear error instead of silently running up a Meta
    bill. The count is conservative on purpose (one count per
    outbound send, while Meta counts 24-hour conversations, so the
    module stops BEFORE the real allowance is hit, never after).

Keys live ONLY in %LOCALAPPDATA%\\hermes\\.env on the laptop.
Key values are never printed, never logged, never written into any
file. Incoming/outgoing message text is never logged either.

Free: the Cloud API itself is free for the first 1,000 service
conversations a month (Meta's free tier); the test number is free.
No payments.
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

# --- jarvis root + calls/ on sys.path (this file lives in channels/) ---
_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, os.path.join(_JARVIS_ROOT, "calls")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from zoneinfo import ZoneInfo
    _CAIRO = ZoneInfo("Africa/Cairo")
except Exception:  # noqa: BLE001
    _CAIRO = None

_GRAPH_VERSION = "v19.0"
_MAX_BODY = 4000           # WhatsApp text messages cap at 4096 chars
_MAX_STATES = 200          # cap on remembered conversations (oldest dropped)

# v3: free-tier counter + draft queue (local JSON, no credentials in them).
_USAGE_FILE = os.path.join(_HERE, "whatsapp_usage.json")
_DRAFTS_FILE = os.path.join(_HERE, "whatsapp_drafts.json")
FREE_CONVERSATIONS_PER_MONTH = 1000

# Per-sender conversation state dicts (plain dicts — the brain manages
# _zaky_history inside them).
_states = {}

_KEY_LIKE = re.compile(
    r"(EAAC[A-Za-z0-9]{8,}|sk-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{8,}"
    r"|AQ\.[A-Za-z0-9_\-]{8,}|[A-Za-z0-9_\-]{40,})")


def _env_path():
    """%LOCALAPPDATA%\\hermes\\.env — the only place keys live."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return ""
    return os.path.join(local_app, "hermes", ".env")


def _read_dotenv(path=None):
    """KEY=VALUE lines from the .env file, or {} — never raises.

    Re-read on every call on purpose: a key pasted in the dashboard
    works immediately, no restart.
    """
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
    """One var: process env first, then the .env file. Value never logged."""
    val = os.environ.get(name, "").strip()
    if val:
        return val
    return _read_dotenv().get(name, "").strip()


def _looks_like_key(text):
    """True if a string looks like a credential (never echoed/logged)."""
    if not text:
        return False
    if _KEY_LIKE.search(text):
        return True
    if (len(text) > 40 and not any(ch.isspace() for ch in text)
            and any(ch.isalpha() for ch in text)
            and any(ch.isdigit() for ch in text)):
        return True
    return False


def _scrub(text):
    """Remove any key-looking blob from outgoing text. Never raises."""
    try:
        return _KEY_LIKE.sub("[removed]", str(text or ""))
    except Exception:  # noqa: BLE001 — scrubbing must never crash a reply
        return ""


def _now_cairo_iso():
    if _CAIRO is not None:
        return datetime.now(_CAIRO).isoformat(timespec="seconds")
    return datetime.now().isoformat(timespec="seconds")


def _month_key(when=None):
    now = when or datetime.now(_CAIRO) if _CAIRO is not None else datetime.now()
    return now.strftime("%Y-%m")


def is_configured():
    """True only when token + Phone Number ID are both present."""
    return bool(_get_env("WHATSAPP_BUSINESS_TOKEN")
                and _get_env("WHATSAPP_PHONE_NUMBER_ID"))


# ---------------------------------------------------------------------------
# v3 #25/#18 — 1,000 free conversations/month counter (HARD STOP).
# ---------------------------------------------------------------------------

def _load_usage():
    try:
        with open(_USAGE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_usage(data):
    tmp = _USAGE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, _USAGE_FILE)


def usage_this_month():
    """{"month", "used", "limit", "remaining"} for the current month."""
    data = _load_usage()
    month = _month_key()
    used = int((data.get(month) or {}).get("sent", 0))
    return {"month": month, "used": used,
            "limit": FREE_CONVERSATIONS_PER_MONTH,
            "remaining": max(0, FREE_CONVERSATIONS_PER_MONTH - used)}


def _quota_allows():
    """True when another send is within the free allowance."""
    return usage_this_month()["remaining"] > 0


def _count_send():
    """Record one outbound send against this month's counter."""
    data = _load_usage()
    month = _month_key()
    entry = data.setdefault(month, {"sent": 0})
    entry["sent"] = int(entry.get("sent", 0)) + 1
    _save_usage(data)
    return entry["sent"]


def send_text(to, body):
    """Send one WhatsApp text message via the Cloud API.

    Returns "sent <message-id>" on success, or a clear "error: ..."
    string on failure. Never sends when not configured — returns an
    error string instead, and makes no network call at all.
    HARD STOP: refuses when the month's 1,000 free conversations are
    used up — never silently exceeds the free allowance.
    """
    to = str(to or "").strip()
    body = _scrub(body).strip() or "…"
    if len(body) > _MAX_BODY:
        body = body[:_MAX_BODY].rsplit(" ", 1)[0].rstrip() + "…"
    token = _get_env("WHATSAPP_BUSINESS_TOKEN")
    phone_number_id = _get_env("WHATSAPP_PHONE_NUMBER_ID")
    if not _quota_allows():
        return ("error: monthly free allowance reached — %d service "
                "conversations used in %s (Meta free tier: first "
                "1,000/month). Nothing was sent. Wait for next month "
                "or ask Karim what to do — Ramalah never pays Meta."
                % (FREE_CONVERSATIONS_PER_MONTH, _month_key()))
    if not token or not phone_number_id:
        return ("error: WhatsApp not configured — "
                "WHATSAPP_BUSINESS_TOKEN / WHATSAPP_PHONE_NUMBER_ID "
                "not set in the dashboard Keys section")
    if not to:
        return "error: no recipient number given"
    payload = json.dumps({
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body},
    }).encode("utf-8")
    url = ("https://graph.facebook.com/%s/%s/messages"
           % (_GRAPH_VERSION, phone_number_id))
    req = urllib.request.Request(
        url, data=payload, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8", "replace"))
            err = detail.get("error") or {}
            msg = err.get("message") or str(exc)
        except Exception:  # noqa: BLE001 — unparsable error body
            msg = str(exc)
        return "error: WhatsApp API refused the message (%s)" % msg
    except Exception as exc:  # noqa: BLE001 — network down, DNS, timeout…
        return "error: could not reach the WhatsApp API (%s)" % exc
    messages = data.get("messages") or []
    if messages and messages[0].get("id"):
        _count_send()
        return "sent %s" % messages[0]["id"]
    return "error: unexpected WhatsApp API reply (no message id)"


# ---------------------------------------------------------------------------
# v3 #25 — draft-and-approve flow.
# ---------------------------------------------------------------------------

def approval_mode():
    """'draft' when WHATSAPP_APPROVAL_MODE=draft, else 'auto' (v2)."""
    return "draft" if _get_env("WHATSAPP_APPROVAL_MODE").lower() == "draft" else "auto"


def _load_drafts():
    try:
        with open(_DRAFTS_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {"drafts": []}
    except (OSError, ValueError):
        return {"drafts": []}


def _save_drafts(data):
    tmp = _DRAFTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, _DRAFTS_FILE)


def queue_draft(sender, incoming_text, draft_text, kind="text"):
    """Queue a drafted reply for Karim's approval. Nothing is sent."""
    data = _load_drafts()
    drafts = data.setdefault("drafts", [])
    record = {
        "id": len(drafts) + 1,
        "created": _now_cairo_iso(),
        "sender": sender,
        "kind": kind,
        "incoming": (incoming_text or "")[:500],
        "draft_text": (draft_text or "")[:_MAX_BODY],
        "status": "pending",
        "approved_by": "",
    }
    drafts.append(record)
    _save_drafts(data)
    return record


def list_pending_drafts():
    return [d for d in _load_drafts().get("drafts") or []
            if d.get("status") == "pending"]


def approve_draft(draft_id, approver="Karim"):
    """Karim approves a draft. Approval alone sends nothing."""
    data = _load_drafts()
    for d in data.get("drafts") or []:
        if d.get("id") == int(draft_id):
            if d.get("status") != "pending":
                return {"ok": False, "error": "draft %s is %s, not pending"
                        % (draft_id, d.get("status"))}
            d["status"] = "approved"
            d["approved_by"] = approver
            _save_drafts(data)
            return {"ok": True, "draft": d}
    return {"ok": False, "error": "draft %s not found" % draft_id}


def send_approved_draft(draft_id):
    """Send ONLY a draft Karim already approved. Refuses otherwise."""
    data = _load_drafts()
    draft = None
    for d in data.get("drafts") or []:
        if d.get("id") == int(draft_id):
            draft = d
            break
    if draft is None:
        return "error: draft %s not found" % draft_id
    if draft.get("status") != "approved":
        return ("error: draft %s is '%s' — Karim must approve it first. "
                "Nothing was sent." % (draft_id, draft.get("status")))
    result = send_text(draft.get("sender"), draft.get("draft_text") or "")
    if result.startswith("sent "):
        draft["status"] = "sent"
        draft["sent_id"] = result[5:]
        _save_drafts(data)
    return result


# ---------------------------------------------------------------------------
# v3 #18 — voice-note replies (Whisper transcribe -> brain -> Piper TTS).
# Both stages are OPTIONAL and guarded; without them the reply is text.
# ---------------------------------------------------------------------------

def _whisper_available():
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _piper_available():
    import shutil
    return shutil.which("piper") is not None


def transcribe_voice_note(audio_bytes, filename="voice.ogg"):
    """Transcribe a voice note with faster-whisper (local, free).

    Returns {"ok": True, "text": ...} or {"ok": False, "error": ...}.
    Never raises. Without faster-whisper: a clear 'not installed'
    error — the caller then falls back to a text holding reply.
    """
    if not _whisper_available():
        return {"ok": False, "error": "faster-whisper not installed — "
                "voice notes cannot be transcribed on this machine "
                "yet (pip install faster-whisper, free)."}
    try:
        from faster_whisper import WhisperModel
        with tempfile.NamedTemporaryFile(suffix="-" + filename,
                                        delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name
        try:
            model = WhisperModel("base", device="cpu", compute_type="int8")
            segments, _info = model.transcribe(tmp_path, language="ar")
            text = " ".join(s.text for s in segments).strip()
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return {"ok": True, "text": text}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "transcription failed: %s" % exc}


def synthesize_voice_reply(text, voice_model=""):
    """Synthesise reply audio with Piper (local, free).

    Returns {"ok": True, "wav_path": ...} or {"ok": False, "error"}.
    Voice model: PIPER_VOICE_MODEL in .env, else Piper's default
    Arabic voice if installed. Never raises.
    """
    if not _piper_available():
        return {"ok": False, "error": "Piper not installed — voice "
                "replies fall back to text."}
    model = voice_model or _get_env("PIPER_VOICE_MODEL")
    out = os.path.join(tempfile.gettempdir(), "zaky_whatsapp_reply.wav")
    cmd = ["piper", "--output_file", out]
    if model:
        cmd += ["--model", model]
    try:
        proc = subprocess.run(cmd, input=(text or "").encode("utf-8"),
                              capture_output=True, timeout=120)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Piper failed: %s" % exc}
    if proc.returncode != 0 or not os.path.isfile(out):
        return {"ok": False, "error": "Piper failed (exit %s)"
                % proc.returncode}
    return {"ok": True, "wav_path": out}


def _download_media(media_id):
    """Download a media object via the Graph API. (bytes, error)."""
    token = _get_env("WHATSAPP_BUSINESS_TOKEN")
    if not token or not media_id:
        return None, "WhatsApp not configured or no media id"
    try:
        req = urllib.request.Request(
            "https://graph.facebook.com/%s/%s" % (_GRAPH_VERSION, media_id),
            headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=30) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        url = meta.get("url")
        if not url:
            return None, "no media url in Graph reply"
        req2 = urllib.request.Request(
            url, headers={"Authorization": "Bearer " + token})
        with urllib.request.urlopen(req2, timeout=60) as resp2:
            return resp2.read(), ""
    except Exception as exc:  # noqa: BLE001
        return None, "media download failed: %s" % exc


def send_audio(to, wav_path):
    """Send a voice-note reply: upload the wav, then send as audio.

    UNTESTED on a real WhatsApp Business number (no live channel
    yet) — the upload + audio-message calls follow Meta's documented
    flow, but treat the first live send as a test with Karim watching.
    Returns 'sent <id>' or an 'error: ...' string. Hard-stop quota
    applies here too.
    """
    to = str(to or "").strip()
    token = _get_env("WHATSAPP_BUSINESS_TOKEN")
    phone_number_id = _get_env("WHATSAPP_PHONE_NUMBER_ID")
    if not _quota_allows():
        return ("error: monthly free allowance reached (%d in %s). "
                "Nothing was sent." % (FREE_CONVERSATIONS_PER_MONTH, _month_key()))
    if not token or not phone_number_id:
        return "error: WhatsApp not configured"
    if not to or not os.path.isfile(wav_path):
        return "error: no recipient or no audio file"
    boundary = "----zaky-audio-%s" % os.urandom(8).hex()
    with open(wav_path, "rb") as fh:
        audio = fh.read()
    body = (
        ("--%s\r\nContent-Disposition: form-data; name=\"messaging_product\"\r\n\r\nwhatsapp\r\n"
         "--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"reply.wav\"\r\n"
         "Content-Type: audio/wav\r\n\r\n" % (boundary, boundary)).encode("utf-8")
        + audio + ("\r\n--%s--\r\n" % boundary).encode("utf-8"))
    req = urllib.request.Request(
        "https://graph.facebook.com/%s/%s/media" % (_GRAPH_VERSION, phone_number_id),
        data=body, method="POST",
        headers={"Content-Type": "multipart/form-data; boundary=" + boundary,
                 "Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            media = json.loads(resp.read().decode("utf-8"))
        media_id = media.get("id")
        if not media_id:
            return "error: media upload gave no id"
    except Exception as exc:  # noqa: BLE001
        return "error: audio upload failed: %s" % exc
    payload = json.dumps({
        "messaging_product": "whatsapp", "to": to, "type": "audio",
        "audio": {"id": media_id},
    }).encode("utf-8")
    req2 = urllib.request.Request(
        "https://graph.facebook.com/%s/%s/messages" % (_GRAPH_VERSION, phone_number_id),
        data=payload, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req2, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return "error: audio send failed: %s" % exc
    messages = data.get("messages") or []
    if messages and messages[0].get("id"):
        _count_send()
        return "sent %s" % messages[0]["id"]
    return "error: unexpected WhatsApp API reply (no message id)"


def _state_for(sender):
    state = _states.get(sender)
    if state is None:
        if len(_states) >= _MAX_STATES:
            _states.pop(next(iter(_states)))  # drop oldest conversation
        state = {}
        _states[sender] = state
    return state


def _brain_reply(sender, text):
    """One brain call with per-sender state. Never raises."""
    if _looks_like_key(text):
        return ("I won't repeat keys or tokens back — please don't "
                "paste secrets in chat.")
    try:
        import zaky_brain
        reply = zaky_brain.respond(text, _state_for(sender))
    except Exception as exc:  # noqa: BLE001 — brain missing/broken
        print(f"[whatsapp] brain error: {exc}", file=sys.stderr)
        reply = "Sorry — something went wrong on my side. Try again."
    return _scrub(reply).strip() or "…"


def _first_message(payload):
    """(sender, type, text-or-media-id) of the first incoming message."""
    try:
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                value = change.get("value") or {}
                for message in value.get("messages") or []:
                    sender = str(message.get("from") or "").strip()
                    mtype = message.get("type") or ""
                    if mtype == "text":
                        text = str((message.get("text") or {}).get("body") or "").strip()
                        if sender and text:
                            return sender, "text", text
                    elif mtype in ("audio", "voice"):
                        media_id = str((message.get("audio") or {}).get("id") or "")
                        if sender and media_id:
                            return sender, "audio", media_id
    except AttributeError:
        pass
    return "", "", ""


def handle_webhook(body_bytes):
    """Handle one incoming webhook payload; return the reply text.

    Text messages: brain reply (auto mode) or a queued draft
    (draft mode — returns "" so the stub sends nothing).
    Voice notes: transcribe (Whisper) -> brain -> reply text (the
    stub sends it as text, or as audio when WHATSAPP_VOICE_REPLIES=1
    and Piper is installed; see _WebhookHandler.do_POST).
    Returns "" when the payload holds no usable message. The actual
    send is done by the caller via send_text()/send_audio().
    Never raises; never sends anything itself.
    """
    try:
        payload = json.loads(body_bytes.decode("utf-8"))
    except Exception:  # noqa: BLE001 — not JSON at all
        return ""
    sender, mtype, content = _first_message(payload)
    if not sender:
        return ""
    if mtype == "audio":
        audio, err = _download_media(content)
        if audio is None:
            return "Sorry — I couldn't download that voice note (%s)." % err
        result = transcribe_voice_note(audio)
        if not result.get("ok"):
            return ("I got your voice note but can't transcribe it yet "
                    "(%s). Please send it as text." % result.get("error"))
        text = result.get("text") or ""
        if not text:
            return "I heard your voice note but couldn't make out any words."
        reply = _brain_reply(sender, text)
        if approval_mode() == "draft":
            queue_draft(sender, "[voice note] " + text, reply, kind="voice")
            return ""
        return reply
    # Text message.
    reply = _brain_reply(sender, content)
    if approval_mode() == "draft":
        queue_draft(sender, content, reply, kind="text")
        return ""
    return reply


# ---------------------------------------------------------------------------
# Webhook stub (stdlib http.server) — only runs under __main__.
# ---------------------------------------------------------------------------

class _WebhookHandler(BaseHTTPRequestHandler):
    """GET /webhook verifies the token; POST /webhook answers messages."""

    def log_message(self, *args):  # silence default logging (no text logged)
        pass

    def _send(self, code, body, content_type="text/plain"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 — http.server naming
        # Meta verification: ?hub.mode=subscribe
        #   &hub.verify_token=<WHATSAPP_VERIFY_TOKEN>
        #   &hub.challenge=<random>  -> echo the challenge back.
        query = parse_qs(urlparse(self.path).query)
        mode = (query.get("hub.mode") or [""])[0]
        token = (query.get("hub.verify_token") or [""])[0]
        challenge = (query.get("hub.challenge") or [""])[0]
        expected = _get_env("WHATSAPP_VERIFY_TOKEN")
        if (mode == "subscribe" and challenge and expected
                and token == expected):
            self._send(200, challenge)
        else:
            self._send(403, "verification failed")

    def do_POST(self):  # noqa: N802 — http.server naming
        length = int(self.headers.get("Content-Length") or 0)
        body_bytes = self.rfile.read(length) if length > 0 else b""
        reply = handle_webhook(body_bytes)
        if reply:
            # Re-parse the sender (handle_webhook returns text only).
            sender = ""
            try:
                payload = json.loads(body_bytes.decode("utf-8"))
                sender, _mtype, _content = _first_message(payload)
            except Exception:  # noqa: BLE001 — sender unparsable, no reply
                sender = ""
            if sender:
                # Voice-note reply: audio when enabled + Piper present,
                # otherwise the text reply. Draft mode already queued
                # the draft and handle_webhook returned "" — nothing
                # is sent here in that case.
                result = None
                if _get_env("WHATSAPP_VOICE_REPLIES") == "1":
                    synth = synthesize_voice_reply(reply)
                    if synth.get("ok"):
                        result = send_audio(sender, synth["wav_path"])
                if result is None:
                    result = send_text(sender, reply)
                print(f"[whatsapp] reply -> {sender}: {result}",
                      file=sys.stderr)
        elif approval_mode() == "draft":
            print("[whatsapp] draft queued for Karim's approval "
                  "(WHATSAPP_APPROVAL_MODE=draft).", file=sys.stderr)
        self._send(200, "OK")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Ramalah WhatsApp Cloud API webhook stub "
                    "(stdlib http.server). NOT live until Karim creates "
                    "a Meta developer app and sets a public webhook URL "
                    "— see the header comment in this file.")
    parser.add_argument("--host", default="127.0.0.1",
                        help="listen address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000,
                        help="listen port (default 8000)")
    parser.add_argument("--status", action="store_true",
                        help="show config + free-tier usage, then exit")
    args = parser.parse_args(argv)
    if args.status:
        print(json.dumps({
            "configured": is_configured(),
            "approval_mode": approval_mode(),
            "usage": usage_this_month(),
            "pending_drafts": len(list_pending_drafts()),
            "whisper": _whisper_available(),
            "piper": _piper_available(),
        }, ensure_ascii=False, indent=2))
        return 0
    if not _get_env("WHATSAPP_VERIFY_TOKEN"):
        print("WHATSAPP_VERIFY_TOKEN not set — add it in the dashboard "
              "Keys section. The webhook cannot be verified by Meta "
              "without it, so the stub does not start.")
        return 0
    if not is_configured():
        print("[whatsapp] warning: WHATSAPP_BUSINESS_TOKEN / "
              "WHATSAPP_PHONE_NUMBER_ID not set — the stub will run "
              "and verify webhooks, but replies cannot be sent until "
              "those keys are pasted in the dashboard.")
    server = HTTPServer((args.host, args.port), _WebhookHandler)
    print(f"[whatsapp] webhook stub listening on "
          f"http://{args.host}:{args.port}/webhook (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[whatsapp] stopped (Ctrl+C).")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
