# Website chat widget (item 188)

Live AI chat on the EASY pages that answers and captures leads into
the pipeline (item 185). File: `website/chat-widget.js` — vanilla JS,
no dependencies, no tracking, no keys.

## Install (on the EASY pages, Vercel)

Add before `</body>` on the Easy Solution landing page and the Easy
Fashion store (same snippet works on both):

```html
<script src="chat-widget.js"></script>
<script>
  window.ZAKY_WIDGET = {
    endpoint: '',               // chat endpoint (see below)
    leadsEndpoint: '/api/leads',
    whatsapp: '201067608900'    // Easy WhatsApp number
  };
</script>
```

A patch spec for `website/index.html` is in
`docs/batch-h-patch-specs.md` — note that file is the **Ramalah product
page** in this repo, not the EASY landing pages (those live on
Vercel). The same `<script>` include belongs on the EASY pages.

## Honesty rule — the widget must NOT fake live chat

The EASY pages are **static on Vercel** and the laptop brain is
**not publicly reachable**. So:

1. The widget POSTs the visitor's question to a configurable
   endpoint — default the orb's `/api/chat` when reachable, else the
   free relay from item 155 when it exists (set
   `window.ZAKY_WIDGET.endpoint` to the relay URL).
2. The endpoint gets 8 seconds. On any failure the widget says so
   plainly (Arabic/English): *"الذكاء الاصطناعي غير متصل الآن"* —
   and switches to **lead-capture mode**.
3. Lead-capture mode collects name / phone / interest, stores the
   lead in `localStorage` (`zaky_widget_leads`), best-effort POSTs
   it to `/api/leads` (the orb route, when reachable), and offers a
   WhatsApp deep-link to +20 1067608900 with the interest prefilled.
4. Built-in static answers cover the facts that never change:
   suits (2,500 EGP, COD, shipping Cairo/Giza 50 / other 75,
   sizes by weight 60–80 / 80–100 kg, colours black / off-white /
   burgundy / brown), units (verified resale, Zayed / 6 October /
   New Cairo — budget + area → referral to WhatsApp), shipping.
   Anything else goes to the endpoint, or to lead capture.

The widget never claims Ramalah answered when he did not, and never
invents a unit, a price, or an availability.

## Lead flow

Visitor → widget (lead-capture mode) → `POST /api/leads`
(`orb-ui/app/api/leads/route.js`) → `business/leads.py --capture-json`
→ pipeline (status `new`, scored). Karim sees the lead in the
dashboard Leads section and in the Morning Brief. Follow-up is a
DRAFT (approval-gated, item 185) — never auto-sent.

## API route

`orb-ui/app/api/leads/route.js`:
- `POST /api/leads` — `{name, phone, interest, channel, kind, ...}`
  → validates (name or phone required, phone digits only) → proxies
  to `business/leads.py --capture-json` via stdin → returns the
  captured lead or a clear error.
- `GET /api/leads` — pipeline summary (counts by status, quiet-due
  leads) for the dashboard.

## Verification (VM)

```bash
node --check website/chat-widget.js
```
