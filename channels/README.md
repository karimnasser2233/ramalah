# Ramalah Channels — Discord / Slack / WhatsApp

# قنوات رمالة — ديسكورد / سلاك / واتساب

Telegram (@ZakyKarimBot) already works through the Hermes gateway.
These are the **new outbound channels** — same brain
(`calls/zaky_brain.py`), same memory, new places to talk to Zaky.

تيليجرام شغال أصلاً. دي القنوات الجديدة — نفس المخ، نفس الذاكرة،
أماكن جديدة تكلم فيها رمالة.

---

## What each channel does — كل قناة بتعمل إيه

| Channel | File | Behaviour |
|---|---|---|
| **Discord** | `discord_bot.py` | Answers DMs always; in servers answers when mentioned (@Ramalah), plus every message in allowlisted channels (`DISCORD_CHANNELS`). One conversation history per DM / channel. Replies capped at 1900 chars. |
| **Slack** | `slack_bot.py` | Socket Mode (no public URL needed). Answers messages in channels/DMs it is in, replying **in a thread** under the triggering message. One history per channel. |
| **WhatsApp** | `whatsapp.py` | Official **Cloud API only** (stdlib `urllib`). `send_text()` sends, `handle_webhook()` parses an incoming message and returns the brain's reply. A tiny webhook stub runs under `__main__`. **Not live yet — see limits below.** |

All three: keys are read from `%LOCALAPPDATA%\hermes\.env` only,
re-read at every start (WhatsApp re-reads on every call). Key values
are never printed, never logged, never written into any file. If a
channel's keys are missing, its bot prints that and exits 0 — the
bot simply does not run, nothing breaks. Ramalah never echoes
key-looking text back into a chat.

كل القنوات: المفاتيح بتتقرأ من `%LOCALAPPDATA%\hermes\.env` بس.
لو مفاتيح قناة مش موجودة، البوت بيطبع كده وبيخرج — القناة مش
بتشتغل، ومفيش حاجة بتبوظ. رمالة مش بيردد أي حاجة شكلها مفتاح.

---

## Setup — الإعداد

### 1. Discord

1. Go to **discord.com/developers** → New Application → name it Zaky.
2. **Bot → Add Bot.** Under **Privileged Gateway Intents** turn ON
   **MESSAGE CONTENT INTENT** — without it Ramalah cannot read messages.
3. **Bot → Token** → copy the token. Never share it anywhere except
   the dashboard Keys section.
4. **OAuth2 → URL Generator** → scope `bot` → permissions: Send
   Messages, Read Message History → open the URL, pick a server.
5. Paste the token in the dashboard **Keys** section → **Discord bot**
   (`DISCORD_BOT_TOKEN`).
6. Optional: add `DISCORD_CHANNELS=123...,456...` in the `.env` file
   (channel IDs, comma-separated) to let Ramalah answer every message in
   those channels. Developer Mode (Settings → Advanced) → right-click
   a channel → Copy Channel ID.

### 2. Slack

1. Go to **api.slack.com** → Create an App (From scratch) → name it
   Ramalah → pick the workspace.
2. **Socket Mode** → ON. Create an app-level token (name e.g.
   `zaky-socket`, scope `connections:write`) — starts with `xapp-`.
   This is `SLACK_APP_TOKEN`.
3. **OAuth & Permissions** → Bot Token Scopes: add
   `channels:history` and `chat:write`.
4. **Install App** → Install to Workspace → Allow. Copy the **Bot
   User OAuth Token** (starts with `xoxb-`). This is `SLACK_BOT_TOKEN`.
5. Paste **both** tokens in the dashboard **Keys** section → Slack.
6. Invite @Ramalah to a channel (or DM it).

### 3. WhatsApp — needs Karim's Meta setup first

1. Create a Meta developer app at **developers.facebook.com**, add
   the **WhatsApp** product, take the access token + **Phone Number
   ID** (Meta gives a free test number).
2. Set a **public webhook URL**: the laptop is not public, so use a
   free **Cloudflare Tunnel** (`cloudflared`) pointing at port 8000,
   and paste that public URL as the webhook URL in the Meta app,
   with a verify token of your choosing — it must match
   `WHATSAPP_VERIFY_TOKEN` in the `.env` file.
3. Paste token + Phone Number ID + verify token in the dashboard
   **Keys** section → WhatsApp Business.
4. Run `python channels/whatsapp.py` and keep the window + the tunnel
   open while you want Ramalah answering on WhatsApp.

---

## How to start — التشغيل

Double-click the launcher (or start it from the dashboard Control
section). Keep the window open while you want the channel live;
Ctrl+C stops it. Each launcher uses `jarvis\.venv\Scripts\python.exe`
if present, else `python` on PATH.

| Channel | Launcher |
|---|---|
| Discord | `channels\zaky-discord.bat` |
| Slack | `channels\zaky-slack.bat` |
| WhatsApp | `python channels\whatsapp.py` (stub; `--port 8000` default, `--help` for options) |

Install the libraries once (best-effort, from the jarvis venv):

```
.venv\Scripts\python.exe -m pip install -r channels\requirements.txt
```

---

## Honest limits — الحدود بصراحة

- **WhatsApp is NOT live** until Karim creates the Meta developer
  app, gets the token + Phone Number ID, sets a public webhook URL
  (free Cloudflare Tunnel), and pastes the keys. Until then
  `whatsapp.py` is a ready slot — `is_configured()` is False and
  `send_text()` refuses to send. The Cloud API free tier covers the
  first 1,000 service conversations a month; the test number is free.
- **Discord needs the Message Content intent** turned on in the
  developer portal, or the bot stays silent.
- **Slack needs Socket Mode ON** and both tokens (`xoxb-` bot token
  + `xapp-` app token); with only one, the bot does not start.
- **No payments anywhere.** Discord and Slack bots are free; WhatsApp
  Cloud API has the free tier above. No unofficial WhatsApp libraries
  are used (no pywhatkit, no whatsapp-web.js, no Selenium) — Cloud
  API only, so the number cannot be banned for automation.
- Each bot is a separate window/process: closing the window stops
  that channel only. Telegram keeps working regardless.
