# Browser automation — Ramalah (component 7 of 7)

Free, local browser control for Ramalah on Karim's Windows 11 laptop:
open pages, read them, screenshot them, fill forms. Built on
**Playwright + Chromium** (free, open-source). No paid services, no keys.

## Install (one time, on the laptop)

```powershell
cd browser-automation
pip install -r requirements.txt
python -m playwright install chromium
```

## Use

```powershell
python zaky_browser.py open https://example.com
python zaky_browser.py read https://example.com --out page.txt
python zaky_browser.py shot https://example.com --out shot.png
python zaky_browser.py fill https://example.com/search --field "input[name=q]" "hello" --submit "button[type=submit]"
```

See `../brain/skills/browser-automation.md` for the full Hermes skill
(what Ramalah may do, and the hard rules).

## Safety

- Payment/checkout/billing URLs are refused by the code.
- Password fields are refused by the code — Karim types passwords himself.
- Any form submit that changes state (post, message, booking, apply)
  needs Karim's confirmation first (the skill doc says so; the code does
  not enforce the confirmation — the agent must).
- Headless by default; `--headed` only when Karim wants to watch.

## Status (26 Nov 2026, Linux VM)

- `zaky_browser.py` written; `py_compile` passes.
- **Not live-tested here:** this VM has no Playwright and no Chromium
  installed, and installing a browser here was out of scope. First live
  run must be on Karim's laptop (`open https://example.com` is the smoke
  test — it should print the page title).
- The module imports cleanly without Playwright installed (the import is
  lazy); the error message tells the user exactly what to install.
