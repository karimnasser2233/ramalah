# Ramalah supervisor + action feed + satellites — Batch G README

One place for the three contracts other batches consume. Nothing here
is a secret; nothing here holds a key.

## 1. Process supervisor (`brain/supervisor.py`)

Starts/stops/restarts components with REAL PIDs (state in
`brain/supervisor.json`, heartbeats in `brain/heartbeats/<name>.json`).
Refuses duplicates (checks the recorded PID is alive first). A start
is confirmed by polling the component's health endpoint for up to 10 s.

Components: `brain` (health `:8000/`), `orb` (production `npm start`;
`--allow-dev` falls back to `npm run dev`), `voice`, `gestures`,
`receptionist`, `discord`, `slack`, `alerts`, `calls`, `gateway`
(Hermes gateway via the `hermes` CLI — process-alive probe only).

```text
python brain/supervisor.py status [component]
python brain/supervisor.py start <component> [--allow-dev]
python brain/supervisor.py stop <component>
python brain/supervisor.py restart <component>
python brain/supervisor.py logs <component> [--lines 100]
python brain/supervisor.py tasks                 # Ramalah schtasks (Windows-only)
python brain/supervisor.py task-enable  "Ramalah Morning Brief"
python brain/supervisor.py task-disable "Ramalah Morning Brief"
python brain/supervisor.py watch [--interval 60] # brain-only, 5-min loop
python brain/supervisor.py watchdog [--interval 15] [--once]
```

Dashboard: `GET/POST /api/supervisor` (+ `?action=logs|tasks`).

## 2. Self-healing watchdog (#180)

`watchdog` passes every 15 s over every supervisor-managed component:
a dead recorded PID is restarted within seconds; each component gets at
most **5 restarts per 10 minutes**, then it is left down and Karim gets
ONE Telegram alert (via `brain/zaky_notify.py` when present) — never a
crash loop. Every crash/restart is also emitted to the action feed.

## 3. Live action feed (#178) — THE EMIT FORMAT

File: `brain/action_feed.jsonl`, one JSON object per line, append-only,
capped at 5,000 lines (old lines drop from the head, never edited):

```json
{"ts": "2026-11-27T09:00:00.123456+00:00", "component": "control",
 "action": "gui_click", "detail": "clicked (500, 300)",
 "target": "500,300", "ok": true, "ms": 120}
```

Fields: `ts` (ISO-8601 UTC), `component` (brain|control|voice|team|
supervisor|...), `action` (gui_click|gui_type|run_command|file_write|
tool_call|...), `detail` (short human line, NO secrets), `target`
(optional: path/URL/coords), `ok` (bool), `ms` (optional duration).

Rules for emitters (Batches B/C/F — adopt this):
- Emit with `from action_feed import emit; emit("control", "gui_click", "...")`.
  The import is stdlib-only; `emit()` never raises.
- NEVER log secrets in `detail`/`target` (keys, tokens, passwords,
  wallet addresses). The emitter redacts `key=/token=/password=` patterns
  and any long spaceless token automatically — but do not rely on it:
  do not pass secrets to `emit()` in the first place.
- One line per event, never rewrite history.

Consumers: `GET /api/action-feed?format=json&limit=100` (one-shot) or
`GET /api/action-feed` (SSE — a `data:` line the second an event lands).

## 4. Satellites (#183)

One dashboard, many machines. Pairing reuses the PWA pattern (#158):
dashboard `create-code` → one-time 8-char code (10 min, single use,
SHA-256 hash stored) → satellite runs
`python brain/satellite.py join --main http://<MAIN-IP>:3000 --code XXXX`.
The join exchanges the code for a long shared secret; the main machine
stores it DPAPI-encrypted (`brain/satellite_secrets.enc`), the registry
(`brain/satellites.json`) stores only its hash. Remote calls hit the
satellite's own `/api/supervisor` with header
`x-zaky-satellite-secret`. LAN-only by default — never expose a
satellite to the internet without TLS + reverse proxy.

## 5. scrcpy consumer contract (#168, Batch B — LANDED)

`phone-control/scrcpy.py serve [--port 8765]` runs a localhost-only
endpoint: `GET /status`, `GET /frame.jpg`, `GET /stream.mjpg`
(MJPEG, ~2.5 fps stills), `POST /tap {x,y 0-1000}`.
`/api/phone-stream` proxies `/stream.mjpg`; when the serve endpoint
is not running it answers 503 and every consumer
(`orb-ui/lib/phone-stream.js`, dashboard PiP, VR phone panel) falls
back to `/api/phone` screenshot polling at ~2.5 s and says so.
HONEST LIMIT (B's doc): still frames, NOT live video — the real-time
view is the scrcpy window itself. Touch injection goes through
`/api/phone` (tap/key) — never through the video path.

## 6. Nightly backup scheduler (#152)

`brain/zaky-backup.bat` (patch spec in the Batch G report) runs
`python brain/backup.py backup --to drive --passphrase-stdin` with the
passphrase supplied by the scheduler's stored credential — see the
report for the exact schtasks registration. The backup itself never
contains `.env`/tokens/keys (see `brain/backup.py`).
