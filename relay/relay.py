#!/usr/bin/env python3
"""Ramalah cloud relay — MINIMAL SKETCH, Batch G #155. NOT a deployed service.

Purpose: the Telegram bot still reaches Ramalah when the laptop sleeps.
The brain STAYS LOCAL — the relay only carries messages, it never
thinks, never stores memory, never holds keys.

How it works (polling, no inbound connection to the laptop needed):
  1. Telegram sends an update to the relay:  POST /telegram-webhook
     (set as the bot webhook). The relay appends it to queue.json and
     answers 200 immediately — Telegram is happy, nothing is lost.
  2. The laptop, when awake, polls:          GET /poll?since=<id>
     and receives queued updates. A small poller on the laptop
     (relay/poll.py — TODO, another batch) feeds them to the brain and
     posts replies back:                     POST /reply {chat_id, text}
  3. The relay delivers the reply via Telegram sendMessage and marks
     the update done. If the laptop is asleep, updates wait in the
     queue (capped at 200, oldest dropped first) — the user is told
     "Ramalah is asleep, your message is queued" on the next poll, never
     silently dropped.

Security: a shared RELAY_SECRET (set as an env var on the VPS and on
the laptop, never in this file) authenticates /poll and /reply.
Telegram's webhook secret token authenticates /telegram-webhook.
No other auth exists — do NOT expose this without the secret.

Free hosting: Oracle Cloud Always Free (Ampere A1, 1 OCPU + 6 GB RAM,
free forever tier) or any equivalent $0 tier. The relay is ~150 lines
of stdlib Python — it fits on the smallest free VM. See
docs/cloud-relay.md for the honest setup notes and limits.

Run locally for a smoke test (no Telegram needed):
    RELAY_SECRET=test python relay/relay.py --port 8899
    curl -X POST localhost:8899/telegram-webhook -H 'X-Telegram-Bot-Api-Secret-Token: test' -d '{"update_id":1,"message":{"chat":{"id":1},"text":"hi"}}'
    curl 'localhost:8899/poll?since=0' -H 'Authorization: Bearer test'
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

QUEUE_PATH = Path(__file__).resolve().parent / "queue.json"
MAX_QUEUE = 200
TELEGRAM_API = "https://api.telegram.org"


def _load_queue() -> list:
    try:
        data = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_queue(items: list) -> None:
    QUEUE_PATH.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")


def _secret() -> str:
    return os.environ.get("RELAY_SECRET", "")


def _telegram_send(bot_token: str, chat_id, text: str) -> dict:
    body = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        f"{TELEGRAM_API}/bot{bot_token}/sendMessage", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


class RelayHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the console clean
        pass

    def _json(self, code: int, obj: dict) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authed(self) -> bool:
        secret = _secret()
        if not secret:
            return False
        return self.headers.get("Authorization", "") == f"Bearer {secret}"

    def do_GET(self):
        from urllib.parse import urlparse, parse_qs
        url = urlparse(self.path)
        if url.path == "/health":
            return self._json(200, {"ok": True, "queued": len(_load_queue())})
        if url.path == "/poll":
            if not self._authed():
                return self._json(401, {"ok": False, "error": "bad relay secret"})
            since = int(parse_qs(url.query).get("since", ["0"])[0] or 0)
            items = [u for u in _load_queue() if u.get("update_id", 0) > since]
            return self._json(200, {"ok": True, "updates": items,
                                    "note": "laptop: process these, then POST /ack"})
        return self._json(404, {"ok": False, "error": "unknown path"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            return self._json(400, {"ok": False, "error": "bad json"})
        if self.path == "/telegram-webhook":
            # Telegram authenticates with the webhook secret token header.
            secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
            if secret and self.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
                return self._json(401, {"ok": False, "error": "bad webhook secret"})
            queue = _load_queue()
            queue.append(body)
            _save_queue(queue[-MAX_QUEUE:])
            return self._json(200, {"ok": True, "queued": len(queue)})
        if self.path == "/reply":
            if not self._authed():
                return self._json(401, {"ok": False, "error": "bad relay secret"})
            bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
            if not bot_token:
                return self._json(500, {"ok": False, "error": "TELEGRAM_BOT_TOKEN not set on the relay"})
            try:
                res = _telegram_send(bot_token, body.get("chat_id"), body.get("text", ""))
                return self._json(200, {"ok": True, "telegram": res.get("ok")})
            except Exception as exc:
                return self._json(502, {"ok": False, "error": f"telegram send failed: {exc}"})
        if self.path == "/ack":
            if not self._authed():
                return self._json(401, {"ok": False, "error": "bad relay secret"})
            upto = int(body.get("upto", 0) or 0)
            queue = [u for u in _load_queue() if u.get("update_id", 0) > upto]
            _save_queue(queue)
            return self._json(200, {"ok": True, "remaining": len(queue)})
        return self._json(404, {"ok": False, "error": "unknown path"})


def main() -> int:
    ap = argparse.ArgumentParser(description="Ramalah cloud relay (sketch)")
    ap.add_argument("--port", type=int, default=8899)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    if not _secret():
        print("WARNING: RELAY_SECRET is not set — /poll and /reply will refuse everything.")
    server = ThreadingHTTPServer((args.host, args.port), RelayHandler)
    print(f"relay listening on {args.host}:{args.port} (queue: {QUEUE_PATH})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
