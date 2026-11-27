# Ramalah business package — leads pipeline, bookings, metrics

Zoie items **185 / 187 / 189**. Local-first, $0/month, stdlib-only
Python. No paid services, no telephony, no ads, no Shopify.

## Files

| File | What it does |
| --- | --- |
| `business/leads.py` | Leads pipeline (185): capture → qualify → score → status machine → quiet-detection → approval-gated follow-up drafts. SQLite `business/data/leads.db` (env `ZAKY_LEADS_DB`). |
| `business/bookings.py` | Booking engine (187): parse "Saturday 11:00" (Arabic + English) → calendar conflict check → create event → WhatsApp confirmation draft → morning reminder → outcome back into the lead. SQLite `business/data/bookings.db` (env `ZAKY_BOOKINGS_DB`). |
| `business/metrics.py` | Business metrics (189): SQLite event log, aggregates today/7d/30d, first-reply latency. `business/data/metrics.db` (env `ZAKY_METRICS_DB`). |
| `business/data/` | Runtime SQLite files (created on first use — not shipped, never committed). |

`brain/business.py` is separate: the older read-only Easy Solution
units / Easy Fashion orders reader. This package is the pipeline.

## The approval gate (never auto-send)

Every outbound message Ramalah drafts — follow-up, re-engagement,
booking confirmation — goes into the approval inbox
(`brain/approval_inbox.py`) and, when the lead has a phone, into the
WhatsApp drafts queue (`channels/whatsapp.py`). Karim approves;
nothing in this package ever sends a message.

## Honesty rules

- Empty store → empty lists and zero counts with a plain "no data
  yet" note. Never invented numbers.
- Scores come only from fields the lead actually gave.
- A booking is only "confirmed" when a real calendar event exists.
  Without the calendar write scope it is saved as
  `needs_calendar_consent` and reported as failed — never faked.

## Calendar write consent (one-time, Karim)

The current Google login is **read-only** (`calendar.readonly`).
Creating events needs `https://www.googleapis.com/auth/calendar.events`.
Until Karim re-authorises (see the patch spec in
`docs/batch-h-patch-specs.md` for `channels/google_auth.py`),
`book_viewing` fails cleanly with the exact steps and the booking
stays local. Ramalah never sees his Google password — consent happens
on Google's own screen.

## CLI

```bat
python business\leads.py --summary-json
python business\leads.py --due
python business\leads.py --draft-followup 3
python business\bookings.py --parse "السبت 11"
python business\bookings.py --today
python business\metrics.py --summary-json
```

## Brain tools

`leads_capture`, `leads_list`, `leads_score`, `leads_followup`,
`book_viewing`, `list_bookings`, `booking_outcome`, `metrics_summary`
— defs in `brain/tool_defs/`, impls in `brain/tools_impl/`
(`run(args, ctx) -> {"ok","result","error"}`).

## Dashboard / Morning Brief

- `GET /api/metrics` and `GET /api/leads` (orb-ui) proxy these
  modules; the dashboard patch spec (Batch G owns `page.js`) adds
  the Business metrics + Leads pipeline sections.
- Morning Brief patch spec adds `leads.morning_brief_lines()` and
  `bookings.bookings_today_lines()` to `routines/morning_brief.py`.
