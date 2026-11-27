# Ramalah Self-Improvement Proposals — مقترحات تطوير زاكي لنفسه

Every night at 03:00 Ramalah reviews its own work (`brain/nightly_review.py`)
and proposes 1–3 improvements to itself (`brain/self_upgrade.py`). Each
proposal is one JSON file in this folder: `proposal-YYYYMMDD-HHMMSS-<slug>.json`.

كل ليلة الساعة ٣ الفجر زاكي بيراجع شغله وبيقترح ١–٣ تحسينات لنفسه. كل اقتراح
ملف JSON في المجلد ده.

## Proposal JSON schema

```json
{
  "id": "proposal-20261127-030001-better-greeting",
  "title": "Short English title",
  "title_ar": "عنوان قصير بالعربي",
  "description": "One or two sentences: what it improves and why.",
  "files": ["brain/greeting.json"],
  "change": "The exact new full file content (safe files) or the exact edit (code files).",
  "status": "proposed",
  "created": "2026-11-27T03:00:01",
  "applied_at": "2026-11-27T03:00:05",
  "error": "Why it failed / why it needs review (only when status is failed or needs-review)."
}
```

## Statuses — الحالات

| status | Meaning |
|---|---|
| `proposed` | Written by the brain, not yet processed. |
| `applied` | Applied automatically (see `applied_at`). |
| `failed` | Apply/verify failed — rolled back to last-good; see `error`. |
| `needs-review` | Needs Karim to look at it — never auto-applied. |
| `needs-approval` | HIGH risk tier — waiting on Karim's yes in the approval inbox (`brain/approvals.jsonl`); see `approval_id`. |

## Batch D fields — حقول جديدة (27 Nov 2026)

- `score`: `{"value": 1-5, "feasibility": 1-5, "risk": 1-5, "score": value × feasibility ÷ risk, "formula": "value x feasibility / risk"}` — transparent, recomputable.
- `tier`: `low` (auto-apply + report) / `medium` (apply + snapshot + report) / `high` (ask Karim first) / `never` (blocked files). Config in `brain/self_upgrade.json` (`approval_mode`: `tiered` default, `autonomous` collapses every tier to report-after-the-fact — Karim's 26 Nov fully-autonomous order, one line to switch).
- `kind`: `safe` / `code` / `routine` / `tool` / `provider-adapter` / `diagnose` (a diagnosis finding — recorded, classified, never blindly edited).
- `failure_class`: `config` / `code` / `environment` / `network` / `provider` / `user-action` / `unknown` — the class decides the fix path.
- `approval_id`: the approval-inbox entry for a `needs-approval` proposal.
- `backlog.json`: proposals that lost the top-3 cut — re-read by the Nightly Review, not lost.
- `last_cycle.json`: one-line proof the last nightly cycle executed (proposals / applied / failed / needs-review / needs-approval). If it is missing two nights running, the Morning Brief says so.
- `log.json`: every proposal outcome appended (old dev-tree contract).

## Emergency stop — إيقاف طارئ

`brain/selfdev_freeze.json` (`{"frozen": true}`) freezes ALL
self-improvement: self-upgrade, nightly lessons, diagnosis CLI,
proposal generation, maintenance autopilot. Nothing autonomous runs
until Karim unfreezes it (`python brain/freeze.py --unfreeze`, or
Telegram `/unfreeze`, or the dashboard button). Every freeze/unfreeze
is logged in `brain/freeze_log.jsonl`.

## Pause flag — إيقاف مؤقت

`paused.json` controls the nightly upgrade pass:

```json
{"paused": false}
```

- `{"paused": true}` → `self_upgrade.py` prints `paused — skipping` and
  does nothing (the nightly review still runs and still writes lessons).
- Toggle it from the dashboard (Proposals section) or by editing this file.
- `{"paused": true}` → مفيش أي اقتراح هيتطبّق الليلة دي.

## Safety rules — قواعد الأمان (never bypassed)

1. **Never touch `.env`, keys, or user-data files** (`memory.json`,
   `history.json`, `messages.json`, anything with `key`/`token`/`secret`
   in the name). A proposal touching them is marked `needs-review` and
   never applied. — ممنوع تماماً المساس بملفات المفاتيح أو بيانات المستخدم.
2. **Safe files only** (`.json` / `.md` / `.css` / `.txt`) are applied by
   plain file write. `.json` content is validated before writing.
3. **Code files** (`.py` / `.js` / `.bat`) are applied ONLY after a
   version snapshot (`versions/snapshot.py --tag <proposal-id>`), and
   only when the `change` text is real file content (Python must compile,
   JS is checked with `node --check` — if node is missing the proposal
   is marked `needs-review` instead of applied). After applying, every
   changed file is verified (`.py` → `py_compile`, `.js` → `node --check`)
   and the brain health check (`GET http://127.0.0.1:8000/`) must pass.
   **Any failure → automatic rollback** (`versions/rollback.py last-good`),
   proposal marked `failed`, and the run continues with the next proposal.
4. **Vague change text** (too short, or a general instruction instead of
   concrete content) → `needs-review`, never applied.
5. Nothing here ever runs a payment, sends a key, or leaves the laptop.
