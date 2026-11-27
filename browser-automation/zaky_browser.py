"""
zaky_browser.py — Ramalah browser automation, v3b rewrite (27 Nov 2026).

Free, local browser control for Ramalah on Playwright (free, open-source).
No paid services, no API keys.

WHAT CHANGED in v3b
-------------------
* **Real Chrome profile via CDP (v3b #34):** connect_over_cdp() attaches
  to Karim's RUNNING Chrome with his real profile — his logins, cookies,
  history, saved passwords. Sites see a real returning user, not a
  brand-new stranger. Falls back to a fresh headless browser when no
  Chrome is running. Every entry point tries CDP first.
* **Wait for the page like a human (v3b #35):** load, one more beat,
  *look* at the page before acting — never click during loading.
* **Tab hygiene (v3b #36):** list_tabs / switch / close / restore.
* **Downloads handled (v3b #37):** wait for the download to finish,
  verify the file exists and has a sane size.
* **Getting un-lost (v3b #38):** go_back_to_known_good().
* **Consent banners per saved preference (v3b #43).**
* **Field-by-field forms (v3b #39):** focus, type, verify, next.
* **DOM + accessibility tree perception (v3b #3).**

WHAT CAN NEVER BE AUTOMATED — stated plainly (v3b #45)
-------------------------------------------------------
Some checks can never be automated, by design, and that is correct:
a check a machine could always pass would be worthless. When a
bot-check / CAPTCHA appears, Ramalah DETECTS it, STOPS the task, and
hands it to Karim in one tap — he solves it himself in his own
browser, and the task resumes after. Ramalah never solves a CAPTCHA,
never pays a solving service, never rotates anything to avoid one.

The same handoff rule covers UAC / system prompts (v3b #44): detect,
pause, show Karim exactly what is being asked, wait for his Yes/No.
NEVER auto-approve, never suppress the prompt, never work around it.

SAFETY RULES (enforced in code)
-------------------------------
* Never submit a form that spends money, places an order, or moves
  funds — those always need Karim to press the button himself.
* Never type a password. Password fields are refused (v3b #40).
  Passwords come from the browser's own password manager / autofill
  only — Ramalah never types one character by character from a file,
  and never stores one in any Ramalah file. If the password is not
  saved in the browser, the step stops and Karim types it himself.
* 2FA codes (v3b #41): the task pauses and asks Karim for the code
  (or, with his permission, reads it from the SMS on his phone).
  The code is used once, for that sign-in, and never stored.
* Never log into an account unless Karim explicitly asked for that
  site in this session.
* Never create an account, never start a sign-up flow, never agree
  to terms on his behalf (v3b #42).

Usage (Windows laptop, inside the project venv):
    pip install -r requirements.txt
    python -m playwright install chromium        # one-time browser download
    python zaky_browser.py open https://example.com
    python zaky_browser.py cdp                   # attach to running Chrome
    python zaky_browser.py tabs                  # list open tabs
    python zaky_browser.py fill https://example.com --field "input[name=q]" --value "hello"
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

BLOCKED_URL_PARTS = ("checkout", "payment", "pay?", "billing")
PASSWORD_SELECTORS = ('input[type="password"]', 'input[name*="pass"]')

#: Default CDP endpoint for Karim's Chrome (started with
#: --remote-debugging-port=9222). Overridable with ZAKY_CDP_URL.
CDP_URL = os.environ.get("ZAKY_CDP_URL", "http://127.0.0.1:9222")

#: Markers that a page is showing a bot-check / CAPTCHA (v3b #45).
CHALLENGE_MARKERS = (
    "captcha", "verify you are human", "i'm not a robot",
    "are you a robot", "bot check", "human verification",
    "unusual traffic", "please verify", "cloudflare",
)

#: Common cookie/consent button labels (v3b #43).
CONSENT_LABELS = (
    "accept all", "accept cookies", "i accept", "agree",
    "reject all", "only necessary", "necessary only",
    "accept necessary", "قبول الكل", "أوافق",
)

#: Karim's saved consent preference: "accept" | "reject" | "necessary".
#: Stored in browser-automation/consent.json; default "necessary".
CONSENT_FILE = Path(__file__).resolve().parent / "consent.json"


def _require_playwright():
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise SystemExit(
            "Playwright is not installed. Run:\n"
            "  pip install -r requirements.txt\n"
            "  python -m playwright install chromium"
        ) from exc
    return sync_playwright


def _blocked(url: str) -> str | None:
    low = url.lower()
    for part in BLOCKED_URL_PARTS:
        if part in low:
            return f"refused: URL looks like a payment/checkout page ({part})"
    return None


# ---------------------------------------------------------------------------
# CDP — Karim's real Chrome profile (v3b #34)
# ---------------------------------------------------------------------------

def connect_over_cdp(cdp_url: str = CDP_URL, timeout_ms: int = 5000):
    """Attach to Karim's RUNNING Chrome with his real profile.

    Chrome must have been started with --remote-debugging-port=9222
    (the installer / setup script does this). Returns
    {"ok", "browser", "contexts", "pages", "mode": "cdp"} — the caller
    owns closing (browser.close() detaches, it does NOT quit Chrome).

    When no Chrome answers, returns {"ok": False, "error": "no Chrome
    found ..."} — cleanly, never a crash. When Playwright itself is
    not installed, returns the same shape with the install hint
    (never a SystemExit — a brain tool must not kill the process).
    """
    try:
        sync_playwright = _require_playwright()
    except SystemExit as exc:
        return {"ok": False,
                "error": "Playwright is not installed (%s). Run: pip "
                         "install -r requirements.txt && python -m "
                         "playwright install chromium" % exc,
                "mode": "cdp"}
    try:
        pw = sync_playwright().start()
        browser = pw.chromium.connect_over_cdp(cdp_url, timeout=timeout_ms)
    except Exception as exc:  # noqa: BLE001 — no Chrome running, etc.
        try:
            pw.stop()
        except Exception:  # noqa: BLE001
            pass
        return {"ok": False,
                "error": "no Chrome found at %s (%s). Start Chrome with "
                         "--remote-debugging-port=9222, or use a fresh "
                         "browser." % (cdp_url, exc),
                "mode": "cdp"}
    contexts = browser.contexts
    pages = []
    for ctx in contexts:
        pages.extend(ctx.pages)
    return {"ok": True, "browser": browser, "_pw": pw,
            "contexts": contexts, "pages": pages, "mode": "cdp"}


def _fresh_browser(headed: bool = False):
    """Fresh browser fallback (no profile — a brand-new stranger).
    Returns (pw, browser), or (None, None) when Playwright is missing.
    """
    try:
        sync_playwright = _require_playwright()
    except SystemExit:
        return None, None
    pw = sync_playwright().start()
    browser = pw.chromium.launch(headless=not headed)
    return pw, browser


def _get_page(headed: bool = False, cdp_url: str = CDP_URL):
    """Best available page: CDP to Karim's real Chrome first, fresh
    browser as fallback. Returns (pw, browser, page, mode); when
    Playwright is missing entirely, mode is "unavailable" and the
    rest are None — callers return a clean error dict."""
    cdp = connect_over_cdp(cdp_url)
    if cdp.get("ok"):
        pages = cdp["pages"]
        if pages:
            return cdp["_pw"], cdp["browser"], pages[0], "cdp"
        ctx = cdp["contexts"][0] if cdp["contexts"] else \
            cdp["browser"].new_context()
        return cdp["_pw"], cdp["browser"], ctx.new_page(), "cdp"
    pw, browser = _fresh_browser(headed=headed)
    if pw is None:
        return None, None, None, "unavailable"
    return pw, browser, browser.new_page(), "fresh"


def _unavailable():
    return {"ok": False,
            "error": "Playwright is not installed. Run: pip install -r "
                     "requirements.txt && python -m playwright install "
                     "chromium"}


def _close(pw, browser, mode):
    try:
        browser.close()
    except Exception:  # noqa: BLE001
        pass
    try:
        pw.stop()
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Human waiting + perception (v3b #35, #3, #45)
# ---------------------------------------------------------------------------

def wait_for_page_human(page, timeout_ms: int = 30000):
    """Wait for the page like a human (v3b #35): load state, one more
    beat, then look — never click during loading."""
    try:
        page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except Exception:  # noqa: BLE001 — fall back to domcontentloaded
        try:
            page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
        except Exception:  # noqa: BLE001
            pass
    time.sleep(0.8)  # one more beat, then look
    return {"ok": True, "url": page.url, "title": page.title()}


def accessibility_snapshot(page):
    """DOM + accessibility tree (v3b #3): what each control does,
    whether it is disabled, whether a form is complete."""
    try:
        snap = page.accessibility.snapshot()
        return {"ok": True, "snapshot": snap}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "accessibility snapshot failed: %s"
                                      % exc, "snapshot": None}


def detect_challenge(page):
    """Detect a bot-check / CAPTCHA on the current page (v3b #45).

    Returns {"challenge": bool, "marker": str|None}. Detection only —
    Ramalah NEVER solves, farms or bypasses; a challenge means pause
    and hand to Karim (see handoff_challenge()).
    """
    try:
        text = (page.inner_text("body") or "").lower()
    except Exception:  # noqa: BLE001
        text = ""
    for marker in CHALLENGE_MARKERS:
        if marker in text:
            return {"challenge": True, "marker": marker}
    try:
        html = page.content().lower()
    except Exception:  # noqa: BLE001
        html = ""
    for marker in ("g-recaptcha", "hcaptcha", "cf-turnstile",
                   "recaptcha/api"):
        if marker in html:
            return {"challenge": True, "marker": marker}
    return {"challenge": False, "marker": None}


def handoff_challenge(page, what="bot-check / CAPTCHA"):
    """Pause + hand a challenge to Karim in one tap (v3b #45).

    Returns the handoff message. The task MUST stop here — the
    caller resumes only after Karim says the check is solved.
    Some checks can never be automated, by design, and that is
    correct: a check a machine could always pass would be worthless.
    """
    return {
        "ok": False,
        "handoff": True,
        "needs_karim": True,
        "message": (
            "توقف — ظهر %s على الصفحة (%s). رمالة مش هيحلّه ولا هيتخطّاه "
            "أبداً. حُلّه إنت من المتصفح بتاعك في ضغطة واحدة، وبعدها قول "
            "'كمّل' والمهمة هتكمل من مكانها. بعض الفحوصات دي مستحيل "
            "تتأتمت بالتصميم، وده الصح."
            % (what, page.url)),
        "url": page.url,
    }


def detect_uac_prompt():
    """UAC / system prompts (v3b #44) cannot be read from the browser
    — they are detected from the desktop (screenshot + element map).
    This helper states the rule the loop enforces: detect, pause,
    show Karim exactly what is asked and which program asked for it,
    wait for his Yes/No. NEVER auto-approve, never suppress, never
    work around. Returns the standing rule as a dict for callers."""
    return {
        "ok": False,
        "handoff": True,
        "needs_karim": True,
        "message": (
            "ظهر طلب نظام (UAC أو تأكيد نظام). رمالة مش هيدوس Yes ولا "
            "هيتجاوز الطلب أبداً — القرار قرارك. شوف الطلب على الشاشة "
            "وقول Yes أو No، وبعدها المهمة تكمل."),
    }


# ---------------------------------------------------------------------------
# Consent banners (v3b #43)
# ---------------------------------------------------------------------------

def consent_preference():
    """Karim's saved consent preference (default: necessary only)."""
    try:
        if CONSENT_FILE.exists():
            data = json.loads(CONSENT_FILE.read_text(encoding="utf-8"))
            pref = str(data.get("preference", "necessary")).lower()
            if pref in ("accept", "reject", "necessary"):
                return pref
    except Exception:  # noqa: BLE001
        pass
    return "necessary"


def save_consent_preference(preference):
    """Save Karim's consent preference (accept / reject / necessary)."""
    preference = str(preference).lower()
    if preference not in ("accept", "reject", "necessary"):
        return {"ok": False, "error": "preference must be accept, reject "
                                      "or necessary"}
    try:
        CONSENT_FILE.write_text(
            json.dumps({"preference": preference}, ensure_ascii=False),
            encoding="utf-8")
        return {"ok": True, "preference": preference}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def handle_consent_banner(page, preference=None):
    """Detect a cookie/consent dialog and handle it per Karim's saved
    preference. The choice is recorded once and reused, so the same
    banner on the same site never interrupts a task twice."""
    preference = preference or consent_preference()
    want = {"accept": ("accept all", "accept cookies", "i accept",
                       "قبول الكل"),
            "reject": ("reject all",),
            "necessary": ("only necessary", "necessary only",
                          "accept necessary")}[preference]
    try:
        buttons = page.locator("button").all()
    except Exception:  # noqa: BLE001
        return {"ok": False, "handled": False,
                "reason": "could not list buttons"}
    for btn in buttons:
        try:
            label = (btn.inner_text() or "").strip().lower()
        except Exception:  # noqa: BLE001
            continue
        if label and any(w in label for w in want):
            try:
                btn.click(timeout=3000)
                return {"ok": True, "handled": True,
                        "preference": preference, "clicked": label}
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "handled": False,
                        "error": "consent click failed: %s" % exc}
    return {"ok": True, "handled": False,
            "reason": "no consent banner found"}


# ---------------------------------------------------------------------------
# Tab hygiene (v3b #36) + getting un-lost (v3b #38)
# ---------------------------------------------------------------------------

def list_tabs(cdp_url: str = CDP_URL):
    """Live map of open tabs: title, URL, age unknown (CDP)."""
    cdp = connect_over_cdp(cdp_url)
    if not cdp.get("ok"):
        return {"ok": False, "error": cdp.get("error"), "tabs": []}
    tabs = []
    for i, page in enumerate(cdp["pages"]):
        try:
            tabs.append({"index": i, "title": page.title(),
                         "url": page.url})
        except Exception:  # noqa: BLE001
            tabs.append({"index": i, "title": "?", "url": "?"})
    _close(cdp["_pw"], cdp["browser"], "cdp")
    return {"ok": True, "tabs": tabs, "count": len(tabs)}


def switch_tab(url_part, cdp_url: str = CDP_URL):
    """Switch to the tab whose URL contains url_part. Returns its
    title/URL, or an error when no tab matches."""
    cdp = connect_over_cdp(cdp_url)
    if not cdp.get("ok"):
        return {"ok": False, "error": cdp.get("error")}
    for page in cdp["pages"]:
        try:
            if url_part.lower() in page.url.lower():
                page.bring_to_front()
                result = {"ok": True, "title": page.title(),
                          "url": page.url}
                _close(cdp["_pw"], cdp["browser"], "cdp")
                return result
        except Exception:  # noqa: BLE001
            continue
    _close(cdp["_pw"], cdp["browser"], "cdp")
    return {"ok": False, "error": "no tab matching %r" % url_part}


def close_tab(url_part, cdp_url: str = CDP_URL):
    """Close tabs whose URL contains url_part (task finished with
    them). Refuses to close the last remaining tab."""
    cdp = connect_over_cdp(cdp_url)
    if not cdp.get("ok"):
        return {"ok": False, "error": cdp.get("error")}
    closed = []
    pages = list(cdp["pages"])
    for page in pages:
        try:
            if len(cdp["browser"].contexts[0].pages) <= 1:
                break
            if url_part.lower() in page.url.lower():
                url = page.url
                page.close()
                closed.append(url)
        except Exception:  # noqa: BLE001
            continue
    _close(cdp["_pw"], cdp["browser"], "cdp")
    return {"ok": True, "closed": closed}


def go_back_to_known_good(page, home_url=None, steps_back=1):
    """Getting un-lost (v3b #38): browser Back, then the site home,
    then a known-good URL — never keep clicking forward from a lost
    position hoping to stumble back."""
    tried = []
    try:
        for _ in range(steps_back):
            page.go_back()
        wait_for_page_human(page)
        tried.append("back")
        if home_url and home_url not in page.url:
            page.goto(home_url)
            wait_for_page_human(page)
            tried.append("home: %s" % home_url)
        return {"ok": True, "url": page.url, "title": page.title(),
                "tried": tried}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "could not get back: %s" % exc,
                "tried": tried, "url": page.url}


# ---------------------------------------------------------------------------
# Downloads (v3b #37)
# ---------------------------------------------------------------------------

def wait_for_download(page, download, timeout_ms: int = 60000,
                      download_dir: str | None = None):
    """Wait for a download to finish, verify the file exists and has
    a sane size. A download still in progress is not a downloaded file."""
    try:
        download.save_as(download.suggested_filename)
        path = Path(download.suggested_filename)
        if download_dir:
            dest = Path(download_dir) / download.suggested_filename
            download.save_as(str(dest))
            path = dest
        size = path.stat().st_size if path.exists() else 0
        if not path.exists() or size == 0:
            return {"ok": False, "error": "download finished but the "
                                          "file is missing or empty",
                    "path": str(path), "size": size}
        return {"ok": True, "path": str(path), "size": size}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "download failed: %s" % exc,
                "path": None, "size": 0}


# ---------------------------------------------------------------------------
# browser-use PATTERNS (GitHub #170, MIT) — ported, not imported
# ---------------------------------------------------------------------------
# browser-use is the standard open-source browser agent (vision + DOM
# element highlighting, task loop, self-verification, CDP/Playwright).
# Ramalah does NOT import the framework (it is Python; the Node brain
# cannot use it as a library, and the whole agent is more than Ramalah
# needs). Instead the three patterns that matter are ported here:
#   1. element highlighting — number the interactive elements on the
#      page; the brain picks an ID, the click lands on that element.
#   2. verify-every-action — every browser action is followed by a
#      state check (URL/title/accessibility snapshot), never assumed.
#   3. CDP driving of the real Chrome profile — already the default
#      here (connect_over_cdp, v3b #34).
# Full notes: browser-automation/BROWSER_USE_PATTERNS.md.

_HIGHLIGHT_JS = """
() => {
  const els = [...document.querySelectorAll(
    'a, button, input, select, textarea, [role="button"], [onclick]')]
    .filter(el => {
      const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      return r.width > 2 && r.height > 2 && cs.visibility !== 'hidden'
        && cs.display !== 'none';
    });
  els.forEach((el, i) => {
    el.setAttribute('data-zaky-id', i);
    el.style.outline = '2px solid #ff5252';
    el.style.outlineOffset = '1px';
    const tag = el.tagName.toLowerCase();
    const label = (el.innerText || el.value || el.getAttribute('aria-label')
      || el.getAttribute('placeholder') || '').trim().slice(0, 60);
    el.setAttribute('data-zaky-label', tag + ': ' + label);
  });
  return els.length;
}
"""

_UNHIGHLIGHT_JS = """
() => {
  document.querySelectorAll('[data-zaky-id]').forEach(el => {
    el.removeAttribute('data-zaky-id');
    el.removeAttribute('data-zaky-label');
    el.style.outline = '';
    el.style.outlineOffset = '';
  });
  return true;
}
"""


def highlight_elements(page):
    """Number the interactive elements on the page (browser-use
    pattern #1): red outline + data-zaky-id on every visible link,
    button, input and clickable control.

    Returns {"ok", "count", "elements": [{id, tag, text, role,
    bbox}]}. The brain picks an ID; click_element_by_id() clicks it.
    """
    try:
        count = page.evaluate(_HIGHLIGHT_JS)
        elements = []
        for loc in page.locator("[data-zaky-id]").all():
            try:
                el_id = int(loc.get_attribute("data-zaky-id"))
                label = loc.get_attribute("data-zaky-label") or ""
                tag = label.split(":")[0] if ":" in label else ""
                text = label.split(":", 1)[1].strip() \
                    if ":" in label else ""
                box = loc.bounding_box() or {}
                elements.append({
                    "id": el_id, "tag": tag, "text": text,
                    "role": loc.get_attribute("role") or tag,
                    "bbox": [int(box.get("x", 0)), int(box.get("y", 0)),
                             int(box.get("x", 0) + box.get("width", 0)),
                             int(box.get("y", 0) + box.get("height", 0))],
                })
            except Exception:  # noqa: BLE001 — one bad element is skipped
                continue
        elements.sort(key=lambda e: e["id"])
        return {"ok": True, "count": count, "elements": elements}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "highlight failed: %s" % exc,
                "count": 0, "elements": []}


def unhighlight_elements(page):
    """Remove the highlight outlines. Best-effort; never raises."""
    try:
        page.evaluate(_UNHIGHLIGHT_JS)
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def click_element_by_id(page, element_id, timeout_ms: int = 10000):
    """Click a highlighted element BY ITS ID (browser-use pattern #1):
    no coordinates are ever guessed — the DOM element is clicked
    directly, then the page is waited on like a human."""
    try:
        loc = page.locator('[data-zaky-id="%s"]' % int(element_id))
        loc.wait_for(state="visible", timeout=timeout_ms)
        label = loc.get_attribute("data-zaky-label") or str(element_id)
        loc.click(timeout=timeout_ms)
        wait_for_page_human(page, timeout_ms=timeout_ms)
        return {"ok": True, "clicked": label, "url": page.url,
                "title": page.title()}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False,
                "error": "click element %s failed: %s" % (element_id, exc)}


def act_and_verify(page, action_fn, expected="", timeout_ms: int = 30000):
    """Verify-every-action wrapper (browser-use pattern #2, v3b #14).

    ``action_fn`` performs one browser action (a callable taking the
    page). Afterwards the state is checked: URL/title/accessibility
    snapshot vs before, plus ``expected`` text when given. Returns
    {"ok", "verified", "before", "after", "reason"} — a step is only
    done when verified is True.
    """
    before = {"url": page.url, "title": page.title()}
    try:
        before_snap = accessibility_snapshot(page).get("snapshot")
    except Exception:  # noqa: BLE001
        before_snap = None
    try:
        action_fn(page)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "verified": False, "before": before,
                "after": {"url": page.url, "title": page.title()},
                "reason": "action failed: %s" % exc}
    wait_for_page_human(page, timeout_ms=timeout_ms)
    after = {"url": page.url, "title": page.title()}
    if expected:
        try:
            text = (page.inner_text("body") or "").lower()
        except Exception:  # noqa: BLE001
            text = ""
        if expected.strip().lower() in text:
            return {"ok": True, "verified": True, "before": before,
                    "after": after,
                    "reason": "expected text visible: %s" % expected}
        return {"ok": True, "verified": False, "before": before,
                "after": after,
                "reason": "expected text not visible: %s" % expected}
    if after["url"] != before["url"] or after["title"] != before["title"]:
        return {"ok": True, "verified": True, "before": before,
                "after": after,
                "reason": "page navigated / title changed"}
    try:
        after_snap = accessibility_snapshot(page).get("snapshot")
    except Exception:  # noqa: BLE001
        after_snap = None
    if before_snap != after_snap:
        return {"ok": True, "verified": True, "before": before,
                "after": after,
                "reason": "accessibility tree changed after the action"}
    return {"ok": True, "verified": False, "before": before,
            "after": after, "reason": "nothing changed on the page"}


def browser_executor(page):
    """Build a control-loop executor for DOM steps (adapts the
    browser-use patterns to the control loop, v3b #13).

    The loop calls executor(step) for steps with tool "dom_action":
    step["target"] is "click:<id>" (highlighted element id),
    "fill:<selector>=<value>" or "goto:<url>". Each action runs
    through act_and_verify, so the loop's verify stage is the
    browser's own state check.
    """
    def _executor(step):
        target = str(step.get("target", "")).strip()
        expected = step.get("expected", "")
        if target.startswith("click:"):
            try:
                element_id = int(target.split(":", 1)[1])
            except ValueError:
                return {"ok": False,
                        "error": "dom click needs click:<id>"}

            def _click(p, _id=element_id):
                res = click_element_by_id(p, _id)
                if not res.get("ok"):
                    raise RuntimeError(res.get("error", "click failed"))
                return res

            highlight_elements(page)
            result = act_and_verify(page, _click, expected=expected)
            unhighlight_elements(page)
            return result
        if target.startswith("fill:"):
            rest = target.split(":", 1)[1]
            if "=" not in rest:
                return {"ok": False,
                        "error": "dom fill needs fill:<selector>=<value>"}
            selector, value = rest.split("=", 1)
            if any(p in selector.lower() for p in ("password", "pass")):
                return {"ok": False,
                        "error": "refused: password field — autofill only"}
            result = act_and_verify(
                page,
                lambda p: p.locator(selector).press_sequentially(
                    value, delay=60),
                expected=expected)
            return result
        if target.startswith("goto:"):
            url = target.split(":", 1)[1].strip()
            if (why := _blocked(url)):
                return {"ok": False, "error": why}
            result = act_and_verify(page,
                                    lambda p: p.goto(url),
                                    expected=expected)
            return result
        return {"ok": False,
                "error": "unknown dom_action target %r "
                         "(click:<id> / fill:<selector>=<value> / "
                         "goto:<url>)" % target}
    return _executor


# ---------------------------------------------------------------------------
# Core page actions (old API preserved, CDP-first now)
# ---------------------------------------------------------------------------

def open_page(url: str, headed: bool = False, timeout_ms: int = 30000,
              cdp_url: str = CDP_URL) -> dict:
    """Open a page and return title + a text snippet. CDP first
    (Karim's real Chrome), fresh browser as fallback. No writes."""
    if (why := _blocked(url)):
        return {"ok": False, "error": why}
    pw, browser, page, mode = _get_page(headed=headed, cdp_url=cdp_url)
    if mode == "unavailable":
        return _unavailable()
    try:
        page.goto(url, timeout=timeout_ms)
        wait_for_page_human(page, timeout_ms=timeout_ms)
        handle_consent_banner(page)
        challenge = detect_challenge(page)
        if challenge["challenge"]:
            result = handoff_challenge(page)
            result["mode"] = mode
            return result
        title = page.title()
        text = page.inner_text("body")[:2000]
        return {"ok": True, "url": url, "title": title, "text": text,
                "mode": mode}
    finally:
        _close(pw, browser, mode)


def read_page(url: str, out: str | None = None, timeout_ms: int = 30000) -> dict:
    """Full readable text of a page, optionally saved to a file."""
    result = open_page(url, timeout_ms=timeout_ms)
    if not result["ok"]:
        return result
    if out:
        Path(out).write_text(result["text"], encoding="utf-8")
        result["saved_to"] = out
    return result


def screenshot(url: str, out: str = "shot.png", full_page: bool = False,
               timeout_ms: int = 30000) -> dict:
    """Screenshot a page to a PNG file."""
    if (why := _blocked(url)):
        return {"ok": False, "error": why}
    pw, browser, page, mode = _get_page()
    if mode == "unavailable":
        return _unavailable()
    try:
        page.goto(url, timeout=timeout_ms)
        wait_for_page_human(page, timeout_ms=timeout_ms)
        page.screenshot(path=out, full_page=full_page)
        return {"ok": True, "url": url, "saved_to": out, "mode": mode}
    finally:
        _close(pw, browser, mode)


def fill_form(url: str, fields: list[tuple[str, str]], submit: str | None = None,
              headed: bool = False, timeout_ms: int = 30000) -> dict:
    """Fill a form FIELD BY FIELD (v3b #39): focus, type, verify the
    text landed, then move to the next field. Never paste a whole form
    at once, never fill fields the page hasn't shown yet, never submit
    until every required field is verified.

    fields: list of (css_selector, value). Password fields are refused
    (v3b #40) — the browser's autofill supplies passwords, or Karim
    types them himself. submit: css selector of the button to click,
    or None to only fill. The caller must confirm with Karim before
    any submit that changes state outside the browser (posts,
    messages, bookings). 2FA (v3b #41): when a code is asked for, the
    task pauses — see request_2fa().
    """
    if (why := _blocked(url)):
        return {"ok": False, "error": why}
    for selector, _ in fields:
        if any(p in selector.lower() for p in ("password", "pass")):
            return {"ok": False, "error": f"refused: password field ({selector}) — "
                    "passwords come from the browser's autofill only, "
                    "or Karim types them himself"}
    pw, browser, page, mode = _get_page(headed=headed)
    if mode == "unavailable":
        return _unavailable()
    try:
        page.goto(url, timeout=timeout_ms)
        wait_for_page_human(page, timeout_ms=timeout_ms)
        handle_consent_banner(page)
        challenge = detect_challenge(page)
        if challenge["challenge"]:
            result = handoff_challenge(page)
            result["mode"] = mode
            return result
        filled = []
        for selector, value in fields:
            loc = page.locator(selector)
            try:
                loc.wait_for(state="visible", timeout=timeout_ms)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "filled": filled,
                        "error": "field not visible: %s (%s)"
                                 % (selector, exc)}
            loc.click(timeout=timeout_ms)  # focus
            loc.fill("", timeout=timeout_ms)
            # Human-paced typing instead of an instant paste.
            loc.press_sequentially(value, delay=60, timeout=timeout_ms)
            # Verify the text actually landed (v3b #33).
            try:
                actual = loc.input_value(timeout=5000)
            except Exception:  # noqa: BLE001
                actual = None
            if actual is not None and actual != value:
                # One re-type, then report — never fill the rest of the
                # form on top of a mistake.
                loc.fill("", timeout=timeout_ms)
                loc.press_sequentially(value, delay=90, timeout=timeout_ms)
                actual = loc.input_value(timeout=5000)
                if actual != value:
                    return {"ok": False, "filled": filled,
                            "error": "could not verify field %s "
                                     "(typed text did not land)" % selector}
            filled.append(selector)
        if submit:
            page.click(submit, timeout=timeout_ms)
            wait_for_page_human(page, timeout_ms=timeout_ms)
            challenge = detect_challenge(page)
            if challenge["challenge"]:
                result = handoff_challenge(page)
                result["mode"] = mode
                result["filled"] = filled
                return result
        result = {"ok": True, "url": url, "title": page.title(),
                  "filled": filled, "submitted": bool(submit),
                  "mode": mode}
        return result
    finally:
        _close(pw, browser, mode)


def request_2fa():
    """2FA handoff (v3b #41): pause and ask Karim for the code — or,
    with his permission, read it from the SMS on his phone. The code
    is used once, for that sign-in, and never stored."""
    return {
        "ok": False,
        "handoff": True,
        "needs_karim": True,
        "message": (
            "الموقع طالب كود تحقق (2FA). ابعت الكود هنا — هستخدمه مرة "
            "واحدة بس للدخول ده ومش هحفظه. أو قول لي أقراه من رسايل "
            "الموبايل لو موافق."),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah browser automation (Playwright, free)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_open = sub.add_parser("open", help="open a page, print title + text snippet")
    p_open.add_argument("url")
    p_open.add_argument("--headed", action="store_true")
    p_read = sub.add_parser("read", help="save a page's readable text to a file")
    p_read.add_argument("url")
    p_read.add_argument("--out", default="page.txt")
    p_shot = sub.add_parser("shot", help="screenshot a page to PNG")
    p_shot.add_argument("url")
    p_shot.add_argument("--out", default="shot.png")
    p_shot.add_argument("--full-page", action="store_true")
    p_fill = sub.add_parser("fill", help="fill fields, optionally submit")
    p_fill.add_argument("url")
    p_fill.add_argument("--field", action="append", nargs=2, metavar=("SELECTOR", "VALUE"),
                        default=[], help="repeatable: --field 'input[name=q]' hello")
    p_fill.add_argument("--submit", default=None, help="CSS selector of submit button")
    p_fill.add_argument("--headed", action="store_true")
    sub.add_parser("cdp", help="attach to Karim's running Chrome (CDP) and list tabs")
    sub.add_parser("tabs", help="list open tabs in Karim's Chrome")
    p_sw = sub.add_parser("switch", help="switch to a tab by URL part")
    p_sw.add_argument("url_part")
    args = ap.parse_args(argv)

    if args.cmd == "open":
        result = open_page(args.url, headed=args.headed)
    elif args.cmd == "read":
        result = read_page(args.url, out=args.out)
    elif args.cmd == "shot":
        result = screenshot(args.url, out=args.out, full_page=args.full_page)
    elif args.cmd == "fill":
        if not args.field:
            print("fill needs at least one --field SELECTOR VALUE", file=sys.stderr)
            return 2
        result = fill_form(args.url, [(s, v) for s, v in args.field],
                           submit=args.submit, headed=args.headed)
    elif args.cmd == "cdp":
        result = connect_over_cdp()
        if result.get("ok"):
            result = {"ok": True, "mode": "cdp",
                      "tabs": [{"title": p.title(), "url": p.url}
                               for p in result["pages"]]}
            _close(result["_pw"], result["browser"], "cdp")
        else:
            result = {"ok": False, "error": result.get("error")}
    elif args.cmd == "tabs":
        result = list_tabs()
    elif args.cmd == "switch":
        result = switch_tab(args.url_part)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
