---
name: browser-automation
description: Use the laptop's browser to open pages, read them, screenshot them, and fill forms — the way Luke's J.A.R.V.I.S. does web tasks. Free (Playwright + Chromium), local, no API keys.
---

# Browser automation — Ramalah skill

Ramalah can drive a real browser on Karim's laptop through
`browser-automation/zaky_browser.py` (Playwright, free). This is how
Luke's J.A.R.V.I.S. does web tasks: open a page, read it, fill a form,
click, screenshot.

## Commands (run from `browser-automation/`)

```powershell
pip install -r requirements.txt
python -m playwright install chromium   # one-time browser download
python zaky_browser.py open https://example.com
python zaky_browser.py read https://example.com --out page.txt
python zaky_browser.py shot https://example.com --out shot.png
python zaky_browser.py fill https://example.com/search --field "input[name=q]" "hello" --submit "button[type=submit]"
```

## What it can do

- `open` — title + first 2000 characters of readable text.
- `read` — full readable text saved to a file (for long pages, summaries, research).
- `shot` — PNG screenshot (full page with `--full-page`).
- `fill` — fill text fields and optionally click submit. Repeat `--field`
  for several fields.

## Hard rules — never break these

1. **No money, ever.** Any URL containing checkout/payment/billing is
   refused by the code. Never place orders, pay, or subscribe.
2. **No passwords.** Password fields are refused by the code. If a site
   needs a login, Karim types the password himself in a headed browser.
3. **Confirm before submitting anything that changes state** — posting,
   messaging, booking, applying, registering. Read first, then ask Karim,
   then submit.
4. **Headless by default.** Use `--headed` only when Karim wants to watch.
5. **One site at a time, say what you did.** After every browser action,
   report the URL, what was read/filled, and the result.

## Typical jobs

- "اقرأ الصفحة دي وقولي فيها إيه" → `read`, then summarise.
- "دور على سعر/خبر/معلومة" → `open` several pages, compare, report.
- "املا الفورم دي" → `fill` without `--submit` first, show Karim the
  filled state (screenshot), then submit only after he confirms.
- "خد سكرين شوت" → `shot`.

## Limits

- Playwright + Chromium must be installed once on the laptop
  (`pip install -r requirements.txt` + `python -m playwright install chromium`).
- Sites with aggressive bot checks may block headless Chromium; retry
  `--headed` or ask Karim to open the page himself.
- The helper runs on the laptop only — it cannot run in this Linux VM
  without a browser installed (no Chromium here).
