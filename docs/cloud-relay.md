# Ramalah cloud relay — design + honest setup notes (Batch G #155)

## The problem

The Telegram bot talks to Ramalah through the laptop. When the laptop
sleeps, the bot goes quiet — messages sent at night get no reply until
morning. The relay fixes the *reachability*, not the brain: a tiny
always-on server that holds Telegram messages until the laptop wakes up
and collects them.

## What it is

`relay/relay.py` — ~200 lines of Python stdlib, no dependencies, no
database (a JSON queue file). Three endpoints:

| Endpoint | Who calls it | What it does |
|---|---|---|
| `POST /telegram-webhook` | Telegram (bot webhook) | Appends the update to the queue, answers 200 |
| `GET /poll?since=<id>` | The laptop, when awake | Returns queued updates |
| `POST /reply {chat_id, text}` | The laptop | Sends the reply via Telegram |
| `POST /ack {upto: <id>}` | The laptop | Drops delivered updates from the queue |
| `GET /health` | Anyone | Queue length, uptime check |

The laptop-side poller (`relay/poll.py`) is a TODO for another batch:
a loop that polls the relay every 30 s, feeds updates to the brain,
posts replies back, and acks. The relay sketch is complete and
smoke-testable on its own (see its header); the poller is the missing
half and is marked as such.

## What it can and cannot do

CAN: receive Telegram messages while the laptop sleeps; queue up to 200
updates (oldest dropped first, loudly logged); deliver replies once the
laptop wakes; tell Telegram "received" instantly so nothing bounces.

CANNOT: think for the laptop — no brain, no memory, no model calls run
on the relay; answer while the laptop sleeps (replies wait for the
laptop, by design); see Karim's keys (the relay holds only the Telegram
bot token, as an env var, never in a file); work without an account —
someone has to own the free VM.

## Setup (Karim's steps — a free cloud account is required)

1. **Oracle Cloud Always Free** (or any equivalent $0 tier): create an
   account, launch the free Ampere A1 VM (1 OCPU, 6 GB RAM — free
   forever tier). This needs Karim's email + a card *on file* for
   identity verification — Oracle's free tier does not charge it, but
   the card-on-file step conflicts with Karim's no-payments rule, so
   this is HIS call: if he will not put a card on file anywhere, the
   relay cannot be hosted on Oracle. Alternatives with no card: a
   free-tier VM that needs no card is rare — Fly.io / Railway free
   tiers also ask for a card at signup. Honest answer: **there is no
   well-known free host that both stays up 24/7 and never asks for a
   card.** If the card rule stands, the relay stays a design until a
   card-free host is found; the laptop + Telegram still work while the
   laptop is awake.
2. On the VM: `python3 relay/relay.py --host 0.0.0.0 --port 8899` behind
   a reverse proxy or firewall rule opening that port; set env vars
   `RELAY_SECRET` (long random string, shared with the laptop),
   `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`.
3. In Telegram: `setWebhook` to `https://<vm>/telegram-webhook` with
   the secret token. The existing bot keeps working from the laptop
   while it is awake — the relay only adds the queue.
4. On the laptop: set `RELAY_SECRET` + relay URL, run the poller
   (TODO) at logon.

## Cost

$0/month on Oracle Always Free (VM + egress inside the free allowance).
The relay uses a few MB of RAM and almost no CPU; Telegram messages are
tiny. If Oracle ever ends the free tier, the relay is portable stdlib
Python — move it anywhere in minutes.

## Security notes

- The relay never sees a passphrase, an API key, or memory. The only
  credential on it is the Telegram bot token (env var).
- Queue file holds raw Telegram updates (message text). On a shared VM
  that is a privacy consideration: the queue is capped at 200 and
  acked (deleted) as soon as the laptop collects it.
- `/poll`, `/reply`, `/ack` require `Authorization: Bearer <RELAY_SECRET>`.
  Without the secret the relay refuses everything.
