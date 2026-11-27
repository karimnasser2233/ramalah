# -*- coding: utf-8 -*-
"""Ramalah — Slack channel (NEW outbound channel, Ramalah v2).

Ramalah answers in Slack via Socket Mode (no public URL needed — the
bot opens one outgoing websocket to Slack). Every reply comes from
the same brain as the phone calls (calls/zaky_brain.py —
respond(text, state)). Replies go in a thread under the message
that triggered them, so channels stay readable.

Setup — do this once, on api.slack.com:
  1. Create an app (From scratch), name it Ramalah, pick Karim's
     workspace.
  2. Socket Mode (left menu): turn it ON. Slack asks for an app-level
     token — name it e.g. "zaky-socket", scope connections:write —
     that token starts with xapp- ; this is SLACK_APP_TOKEN.
  3. OAuth & Permissions: add the Bot Token Scopes
     channels:history (read messages) and chat:write (reply).
  4. Install App -> Install to Workspace -> Allow. Copy the Bot User
     OAuth Token (starts with xoxb-) — this is SLACK_BOT_TOKEN.
  5. Paste BOTH tokens in the Ramalah dashboard, Keys section, under
     "Slack bot" / "Slack app". The bot re-reads the .env file every
     time it starts — no restart of anything else.
  6. Invite @Ramalah to a channel (or DM it) and double-click
     channels/zaky-slack.bat (or run it from the dashboard Control
     section). Keep the window open while you want Ramalah answering.

Keys live ONLY in %LOCALAPPDATA%\\hermes\\.env on the laptop, read
at start. Key values are never printed, never logged, never written
into any file. If either token is not set, this script prints that
and exits 0 — the bot simply does not run, nothing breaks.
If slack-bolt is not installed it prints the pip command and exits 1.

Free: Slack Socket Mode bots cost nothing on a free workspace.
No payments.
"""

import os
import re
import sys

# --- jarvis root + calls/ on sys.path (this file lives in channels/) ---
_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, os.path.join(_JARVIS_ROOT, "calls")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_MAX_REPLY = 3500         # Slack messages allow 40k chars; keep replies short
_MAX_STATES = 200          # cap on remembered conversations (oldest dropped)

_KEY_LIKE = re.compile(
    r"(xox[baprs]-[A-Za-z0-9\-]{8,}|xapp-[A-Za-z0-9\-]{8,}"
    r"|sk-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{8,}|AQ\.[A-Za-z0-9_\-]{8,}"
    r"|[A-Za-z0-9_\-]{40,})")


def _env_path():
    """%LOCALAPPDATA%\\hermes\\.env — the only place keys live."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    if not local_app:
        return ""
    return os.path.join(local_app, "hermes", ".env")


def _read_dotenv(path):
    """KEY=VALUE lines from a .env file, or {} — never raises."""
    out = {}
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
    return _read_dotenv(_env_path()).get(name, "").strip()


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


def _load_brain():
    """Import respond() from calls/zaky_brain.py. Raises on failure."""
    import zaky_brain
    return zaky_brain.respond


def main():
    bot_token = _get_env("SLACK_BOT_TOKEN")
    app_token = _get_env("SLACK_APP_TOKEN")
    missing = [name for name, val in
               (("SLACK_BOT_TOKEN", bot_token),
                ("SLACK_APP_TOKEN", app_token)) if not val]
    if missing:
        print(f"{' and '.join(missing)} not set — add "
              f"{'it' if len(missing) == 1 else 'them'} in the dashboard "
              f"Keys section (Slack). The bot simply does not run.")
        return 0

    try:
        from slack_bolt import App
        from slack_bolt.adapter.socket_mode import SocketModeHandler
    except ImportError:
        print("slack-bolt is not installed. Run:\n"
              "  pip install slack-bolt\n"
              "or: pip install -r channels\\requirements.txt")
        return 1

    try:
        respond = _load_brain()
    except Exception as exc:  # noqa: BLE001 — brain missing = cannot answer
        print(f"Could not load the brain (calls/zaky_brain.py): {exc}")
        return 1

    # One conversation state dict per channel, so the brain keeps
    # separate history per channel/DM. Plain dicts — the brain manages
    # _zaky_history inside them.
    states = {}

    def state_for(key):
        state = states.get(key)
        if state is None:
            if len(states) >= _MAX_STATES:
                states.pop(next(iter(states)))  # drop oldest conversation
            state = {}
            states[key] = state
        return state

    app = App(token=bot_token)

    @app.event("message")
    def on_message(event, say):
        # Ignore bot messages (including our own) and message edits.
        if event.get("bot_id") or event.get("subtype") in (
                "bot_message", "message_changed", "message_deleted"):
            return
        text = (event.get("text") or "").strip()
        if not text:
            return
        channel = event.get("channel", "")
        if _looks_like_key(text):
            say(text="I won't repeat keys or tokens back — please don't "
                     "paste secrets in chat.",
                thread_ts=event.get("ts"))
            return
        try:
            reply = respond(text, state_for(channel or "dm"))
        except Exception as exc:  # noqa: BLE001 — brain never raises, belt+braces
            print(f"[slack] brain error: {exc}", file=sys.stderr)
            reply = "Sorry — something went wrong on my side. Try again."
        reply = _scrub(reply).strip() or "…"
        if len(reply) > _MAX_REPLY:
            reply = reply[:_MAX_REPLY].rsplit(" ", 1)[0].rstrip() + "…"
        try:
            say(text=reply, thread_ts=event.get("ts"))
        except Exception as exc:  # noqa: BLE001 — send failure, stay alive
            print(f"[slack] send failed: {exc}", file=sys.stderr)

    print("[slack] starting in Socket Mode… (Ctrl+C to stop)")
    try:
        SocketModeHandler(app, app_token).start()
    except KeyboardInterrupt:
        print("\n[slack] stopped (Ctrl+C).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
