# -*- coding: utf-8 -*-
"""Ramalah — unified channel router (v3c #150).

One brain, every channel, shared memory. Every channel delivers
messages to the same brain call (calls/zaky_brain.py — respond())
with a shared per-sender conversation state, one allowlist (who may
command Ramalah on any channel), one approval queue for anything that
needs Karim's yes, and one reply path that respects each channel's
limits.

Channels: Telegram (outbound via brain/zaky_notify.py; inbound via
the Hermes gateway), Discord, Slack, WhatsApp, Messenger (via
channels/facebook_pages.py), Gmail (draft-only — never auto-replies).

Rules:
  * Inbound -> route(channel, sender, text) -> brain reply (or a
    draft, when the channel is in draft mode).
  * Nothing is SENT by the router itself. Each channel adapter owns
    its send step, and the approval queue gates anything that is not
    a direct reply to Karim.
  * Only Karim (allowlisted sender ids) may command Ramalah to act
    (run tools, send things, change settings). Anyone else gets a
    polite refusal and the message is logged, not executed.
  * Per-channel limits are enforced here: Discord 1900 chars,
    WhatsApp 4000 chars, Slack 3500 chars, Telegram 4096 chars.
  * Message text is never logged; only channel/sender-hash/length.

The router does NOT import the channel bots (discord.py, slack-bolt
are optional deps). Adapters register themselves with
register_sender(channel, callable); the bots call route() and use
the returned reply. WhatsApp/Discord/Slack keep their own webhook
loops — the router is the shared brain + policy layer, not a new
server.
"""

import hashlib
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, os.path.join(_JARVIS_ROOT, "calls")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_ALLOWLIST_FILE = os.path.join(_HERE, "router_allowlist.json")
_APPROVAL_FILE = os.path.join(_HERE, "router_approvals.json")

# Per-channel outbound limits (chars). Telegram 4096, WhatsApp 4000,
# Discord 2000 (we use 1900), Slack 40000 (we use 3500 for readability).
_CHANNEL_LIMITS = {
    "telegram": 4096,
    "whatsapp": 4000,
    "discord": 1900,
    "slack": 3500,
    "messenger": 2000,
    "gmail": 0,  # draft-only: no auto-reply, ever
}

# Channels where replies go through the approval queue unless the
# sender is Karim himself. Gmail is always draft-only.
_DRAFT_CHANNELS = {"gmail", "messenger", "facebook"}

_states = {}          # (channel, sender) -> brain state dict
_MAX_STATES = 200
_senders = {}         # channel -> send callable (registered by adapters)


def _sender_hash(channel, sender):
    """Stable, non-reversible id for logs (never log raw sender ids)."""
    raw = ("%s:%s" % (channel, sender)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else default
    except (OSError, ValueError):
        return default


def _save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_allowlist():
    """{"karim": [sender ids], "channels": {channel: [ids]}}.

    Karim's Telegram id is the default owner entry (from
    brain/zaky_notify.py). A sender counts as Karim when it matches
    ANY entry: the global karim list, or the channel's list.
    """
    data = _load_json(_ALLOWLIST_FILE, {})
    if not data:
        data = {"karim": ["1765109376"],
                "channels": {},
                "note": "Only these sender ids may command Ramalah. "
                        "Everyone else gets a polite refusal. Edit "
                        "this file (or the dashboard) to add ids."}
        try:
            _save_json(_ALLOWLIST_FILE, data)
        except OSError:
            pass
    return data


def is_karim(channel, sender):
    """True when this sender may command Ramalah on this channel."""
    data = load_allowlist()
    sender = str(sender or "").strip()
    if not sender:
        return False
    if sender in (data.get("karim") or []):
        return True
    per_channel = (data.get("channels") or {}).get(channel) or []
    return sender in [str(x) for x in per_channel]


def register_sender(channel, fn):
    """Adapter hook: fn(reply_text) sends on that channel."""
    _senders[channel] = fn


def _state_for(channel, sender):
    key = (channel, sender)
    state = _states.get(key)
    if state is None:
        if len(_states) >= _MAX_STATES:
            _states.pop(next(iter(_states)))
        state = {}
        _states[key] = state
    return state


def _truncate(text, channel):
    limit = _CHANNEL_LIMITS.get(channel, 2000)
    if limit and len(text) > limit:
        return text[:limit].rsplit(" ", 1)[0].rstrip() + "…"
    return text


def queue_for_approval(channel, sender, text, draft):
    """One approval-queue entry. Returns the entry (never sends)."""
    data = _load_json(_APPROVAL_FILE, {"pending": []})
    pending = data.setdefault("pending", [])
    entry = {
        "id": len(pending) + 1,
        "channel": channel,
        "sender_hash": _sender_hash(channel, sender),
        "incoming": (text or "")[:500],
        "draft": (draft or "")[:2000],
        "status": "pending",
    }
    pending.append(entry)
    _save_json(_APPROVAL_FILE, data)
    return entry


def list_pending_approvals():
    return [e for e in _load_json(_APPROVAL_FILE, {"pending": []}).get("pending") or []
            if e.get("status") == "pending"]


def route(channel, sender, text, brain_respond=None):
    """Route one inbound message. Returns a result dict.

    {"ok": True, "reply": str, "to_send": bool, "needs_approval": bool,
     "reason": str}
    - to_send False means: do NOT send this text on the channel
      (it is a draft awaiting approval, or a refusal).
    - Gmail always returns needs_approval=True and to_send=False.
    - Non-Karim senders get a polite refusal, never a brain call
      with tools (no acting on strangers' instructions).
    """
    channel = (channel or "").strip().lower()
    text = (text or "").strip()
    if not channel or channel not in _CHANNEL_LIMITS:
        return {"ok": False, "reply": "", "to_send": False,
                "needs_approval": False,
                "reason": "unknown channel: %s" % channel}
    if not text:
        return {"ok": False, "reply": "", "to_send": False,
                "needs_approval": False, "reason": "empty message"}
    if channel == "gmail":
        return {"ok": True, "reply": "", "to_send": False,
                "needs_approval": True,
                "reason": "Gmail is draft-only — use channels/gmail.py "
                          "draft_reply() and Karim approves on Telegram."}
    if not is_karim(channel, sender):
        return {"ok": True,
                "reply": "أهلاً! أنا رمالة، مساعد كريم الشخصي. "
                         "أقدر أساعد كريم بس — لو عندك رسالة ليه، "
                         "سيبها هنا وهوصلهاله.",
                "to_send": True, "needs_approval": False,
                "reason": "sender not in allowlist — polite refusal, "
                          "no brain call, no tools."}
    if brain_respond is None:
        try:
            import zaky_brain
            brain_respond = zaky_brain.respond
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reply": "", "to_send": False,
                    "needs_approval": False,
                    "reason": "brain unavailable: %s" % exc}
    try:
        reply = brain_respond(text, _state_for(channel, sender))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reply": "", "to_send": False,
                "needs_approval": False,
                "reason": "brain error: %s" % exc}
    reply = _truncate(str(reply or "").strip() or "…", channel)
    if channel in _DRAFT_CHANNELS:
        entry = queue_for_approval(channel, sender, text, reply)
        return {"ok": True, "reply": reply, "to_send": False,
                "needs_approval": True, "approval_id": entry["id"],
                "reason": "draft queued for Karim's approval "
                          "(channel %s is draft-gated)." % channel}
    return {"ok": True, "reply": reply, "to_send": True,
            "needs_approval": False, "reason": "routed to brain"}


def send(channel, reply_text):
    """Send via a registered adapter. False when none registered."""
    fn = _senders.get(channel)
    if fn is None:
        return False
    try:
        fn(reply_text)
        return True
    except Exception:  # noqa: BLE001 — a failed send never crashes routing
        return False
