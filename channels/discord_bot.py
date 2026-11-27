# -*- coding: utf-8 -*-
"""Ramalah — Discord channel (NEW outbound channel, Ramalah v2).

Ramalah answers on Discord: in direct messages, when mentioned in a
server, and in a configured allowlist of channel IDs. Every reply
comes from the same brain as the phone calls
(calls/zaky_brain.py — respond(text, state)).

Setup — do this once, on discord.com/developers:
  1. Create an application, then a Bot under it (Bot -> Add Bot).
  2. Under Bot -> Privileged Gateway Intents, turn ON
     "MESSAGE CONTENT INTENT" — without it Ramalah cannot read what
     people write, and will stay silent.
  3. Copy the bot token (Bot -> Token -> Reset Token if needed).
     NEVER share it or paste it anywhere except the dashboard Keys
     section (step 5) — it is a password for the bot.
  4. Invite the bot: OAuth2 -> URL Generator -> scope "bot" ->
     Bot Permissions: Send Messages, Read Message History ->
     copy the URL, open it, pick a server. (Or use the ready
     invite link the Discord developer portal builds for you.)
  5. Paste the token in the Ramalah dashboard, Keys section, under
     "Discord bot" (DISCORD_BOT_TOKEN). The bot re-reads the .env
     file every time it starts — no restart of anything else.
  6. Double-click channels/zaky-discord.bat (or run it from the
     dashboard Control section). Keep the window open while you
     want Ramalah answering on Discord.

Optional allowlist: add DISCORD_CHANNELS in the .env file as a
comma-separated list of channel IDs (e.g. DISCORD_CHANNELS=
123456789012345678,987654321098765432) to let Ramalah answer every
message in those channels, not only mentions. In DMs Ramalah always
answers; in servers without the allowlist it answers only when
mentioned (@Ramalah). To find a channel ID: Discord Settings ->
Advanced -> Developer Mode ON, then right-click a channel ->
Copy Channel ID.

Keys live ONLY in %LOCALAPPDATA%\\hermes\\.env on the laptop, read
at start. Key values are never printed, never logged, never written
into any file. If DISCORD_BOT_TOKEN is not set, this script prints
that and exits 0 — the bot simply does not run, nothing breaks.
If discord.py is not installed it prints the pip command and exits 1.

Free: Discord bots cost nothing. No payments, no accounts beyond
the free Discord developer application.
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

_MAX_REPLY = 1900          # Discord message limit is 2000; stay under it
_MAX_STATES = 200          # cap on remembered conversations (oldest dropped)

# A token-looking blob: a long spaceless string mixing letters+digits,
# or a known key prefix. Used ONLY to scrub outgoing text — Ramalah must
# never echo anything that looks like a key back to a chat.
_KEY_LIKE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{8,}|AQ\.[A-Za-z0-9_\-]{8,}"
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
    token = _get_env("DISCORD_BOT_TOKEN")
    if not token:
        print("DISCORD_BOT_TOKEN not set — add it in the dashboard "
              "Keys section (Discord bot). The bot simply does not run.")
        return 0

    try:
        import discord
    except ImportError:
        print("discord.py is not installed. Run:\n"
              "  pip install -U discord.py\n"
              "or: pip install -r channels\\requirements.txt")
        return 1

    try:
        respond = _load_brain()
    except Exception as exc:  # noqa: BLE001 — brain missing = cannot answer
        print(f"Could not load the brain (calls/zaky_brain.py): {exc}")
        return 1

    allowed_channels = set()
    raw_channels = _get_env("DISCORD_CHANNELS")
    if raw_channels:
        for part in raw_channels.split(","):
            part = part.strip()
            if part.isdigit():
                allowed_channels.add(int(part))

    # One conversation state dict per conversation, so the brain keeps
    # separate history per DM / server channel. Plain dicts — the brain
    # manages _zaky_history inside them.
    states = {}

    def state_for(key):
        state = states.get(key)
        if state is None:
            if len(states) >= _MAX_STATES:
                states.pop(next(iter(states)))  # drop oldest conversation
            state = {}
            states[key] = state
        return state

    intents = discord.Intents.default()
    intents.message_content = True  # needs MESSAGE CONTENT INTENT enabled
    client = discord.Client(intents=intents)

    @client.event
    async def on_ready():
        print(f"[discord] logged in as {client.user} — listening "
              f"(DMs + mentions"
              + (f" + {len(allowed_channels)} allowlisted channels"
                 if allowed_channels else "") + ")")

    @client.event
    async def on_message(message):
        # Never answer ourselves or other bots.
        if message.author.bot or message.author.id == client.user.id:
            return
        text = (message.content or "").strip()
        if not text:
            return
        is_dm = message.guild is None
        mentioned = client.user in message.mentions
        in_allowlist = message.channel.id in allowed_channels
        if not (is_dm or mentioned or in_allowlist):
            return
        # Strip the @mention out of the text before the brain sees it.
        if mentioned:
            text = text.replace(f"<@{client.user.id}>", "").replace(
                f"<@!{client.user.id}>", "").strip()
            if not text:
                text = "مرحبا"
        if _looks_like_key(text):
            await message.channel.send(
                "I won't repeat keys or tokens back — please don't "
                "paste secrets in chat.")
            return
        key = ("dm", message.author.id) if is_dm else (
            "ch", message.guild.id if message.guild else 0,
            message.channel.id)
        try:
            reply = respond(text, state_for(key))
        except Exception as exc:  # noqa: BLE001 — brain never raises, belt+braces
            print(f"[discord] brain error: {exc}", file=sys.stderr)
            reply = "Sorry — something went wrong on my side. Try again."
        reply = _scrub(reply).strip() or "…"
        if len(reply) > _MAX_REPLY:
            reply = reply[:_MAX_REPLY].rsplit(" ", 1)[0].rstrip() + "…"
        try:
            await message.channel.send(reply)
        except Exception as exc:  # noqa: BLE001 — send failure, stay alive
            print(f"[discord] send failed: {exc}", file=sys.stderr)

    print("[discord] starting… (Ctrl+C to stop)")
    try:
        client.run(token)
    except KeyboardInterrupt:
        print("\n[discord] stopped (Ctrl+C).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
