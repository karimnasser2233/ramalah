"""perception.py — the brain sees the screen (v3b #1–6, v3 #11).

Every control action starts here: a fresh screenshot that is actually
*read*, an element map (Windows UI Automation, OCR fallback), state
diffing after each action, desktop context (mouse, focus, foreground
window), and a vision hook (local Ollama vision model when available,
else a text element summary).

FIX for the old gap: screenshot() here — and the rewritten
gui_screenshot/screenshot — return BOTH the file path AND a
description of what is on screen. The brain never clicks blind again.

Platform behaviour:
* Windows: UI Automation via pywinauto/uiautomation when installed,
  pywin32 for foreground window/focus; Tesseract OCR as fallback.
* Linux / VM: Pillow + a stub element map, so the module imports and
  is testable with no display. Screenshots fall back to a generated
  placeholder PNG (labelled as such) instead of crashing.
All optional imports are guarded; nothing here raises at import time.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
_SHOTS_DIR = os.path.join(_HERE, "shots")


# ---------------------------------------------------------------------------
# Screenshot + description
# ---------------------------------------------------------------------------

def _placeholder_png(path, label="no display — placeholder screenshot"):
    """Create a small labelled PNG with Pillow so tests and dry-runs
    always have a real image file to work with."""
    try:
        from PIL import Image, ImageDraw  # type: ignore
    except Exception:  # noqa: BLE001
        with open(path, "wb") as fh:
            fh.write(b"")
        return path
    img = Image.new("RGB", (1280, 800), (24, 28, 36))
    draw = ImageDraw.Draw(img)
    draw.text((40, 380), label, fill=(220, 220, 220))
    draw.text((40, 410), "Ramalah perception placeholder — taken on a machine "
                         "with no display.", fill=(150, 150, 150))
    img.save(path, "PNG")
    return path


def take_screenshot(path=None):
    """Capture the screen. Returns {"ok", "path", "size", "placeholder"}.

    Uses pyautogui when available; on a headless machine a labelled
    Pillow placeholder PNG is written instead — never a crash.
    """
    os.makedirs(_SHOTS_DIR, exist_ok=True)
    if not path:
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(_SHOTS_DIR, "shot_%s.png" % stamp)
    try:
        import pyautogui  # type: ignore
        pyautogui.screenshot(path)
        size = os.path.getsize(path)
        return {"ok": True, "path": path, "size": size,
                "placeholder": False}
    except Exception:  # noqa: BLE001 — no display / not installed
        _placeholder_png(path)
        return {"ok": True, "path": path,
                "size": os.path.getsize(path) if os.path.exists(path) else 0,
                "placeholder": True}


def _describe_with_ollama(path, model="moondream2", timeout=30):
    """Ask a local Ollama vision model to describe a screenshot.

    Returns the description string, or None when Ollama is not
    available / has no vision model. Never raises.
    """
    try:
        import base64
        with open(path, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode()
        payload = json.dumps({
            "model": model,
            "prompt": "Describe this computer screenshot briefly: what "
                      "application/window is visible, what are the main "
                      "buttons, fields and text? Answer in one paragraph.",
            "images": [b64], "stream": False,
        }).encode()
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode())
        text = (data.get("response") or "").strip()
        return text or None
    except Exception:  # noqa: BLE001 — Ollama not running / no model
        return None


def describe_screenshot(path, use_vision=True):
    """Describe a screenshot in words.

    Tries the local vision model first (Ollama moondream2/llava);
    falls back to the element-map text summary; on a headless machine
    says so plainly. Returns {"ok", "description", "source"} where
    source is "ollama-vision" | "element-map" | "placeholder".
    """
    if not path or not os.path.exists(path):
        return {"ok": False, "error": "no screenshot file: %s" % path,
                "description": "", "source": "none"}
    if use_vision:
        text = _describe_with_ollama(path)
        if text:
            return {"ok": True, "description": text,
                    "source": "ollama-vision"}
    elements = element_map(path)
    if elements.get("ok") and elements.get("elements"):
        lines = []
        for el in elements["elements"][:25]:
            label = el.get("text") or el.get("role") or "?"
            lines.append("%s: %s" % (el.get("role", "element"), label))
        return {"ok": True,
                "description": "Screen elements visible: "
                               + "; ".join(lines),
                "source": "element-map"}
    if elements.get("placeholder"):
        return {"ok": True,
                "description": "Placeholder screenshot — no real display "
                               "on this machine, so nothing to describe.",
                "source": "placeholder"}
    return {"ok": True,
            "description": "Screenshot captured; no vision model and no "
                           "readable elements available.",
            "source": "element-map"}


def screenshot_with_description(path=None, use_vision=True):
    """The fixed gui_screenshot contract: BOTH path AND description.

    Returns {"ok", "path", "description", "source", "placeholder"}.
    """
    shot = take_screenshot(path)
    if not shot.get("ok"):
        return {"ok": False, "error": "screenshot failed",
                "path": None, "description": "", "source": "none",
                "placeholder": False}
    desc = describe_screenshot(shot["path"], use_vision=use_vision)
    return {"ok": True, "path": shot["path"],
            "description": desc.get("description", ""),
            "source": desc.get("source", "none"),
            "placeholder": shot.get("placeholder", False)}


# ---------------------------------------------------------------------------
# Element map (v3b #2)
# ---------------------------------------------------------------------------

def _uia_elements():
    """Windows UI Automation element list via control/uia.py
    (GitHub #173, UIA-first layer), or None when UIA is unavailable."""
    try:
        import uia as _uia  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    try:
        result = _uia.uia_elements()
    except Exception:  # noqa: BLE001
        return None
    if not result.get("ok"):
        return None
    elements = result.get("elements") or []
    return elements if elements else None


def _omniparser_elements(path):
    """OmniParser vision elements (GitHub #166, optional), or None.

    Only runs when OmniParser is actually installed; otherwise None
    so the chain falls through to OCR. Never raises.
    """
    try:
        import omniparser as _omni  # type: ignore
    except Exception:  # noqa: BLE001 — adapter not on the path
        # The adapter lives in brain/perception/ — add it to the path.
        try:
            _root = os.path.dirname(os.path.dirname(
                os.path.abspath(__file__)))
            _pdir = os.path.join(_root, "brain", "perception")
            if _pdir not in sys.path:
                sys.path.insert(0, _pdir)
            import omniparser as _omni  # type: ignore
        except Exception:  # noqa: BLE001
            return None
    try:
        result = _omni.parse_screenshot(path)
    except Exception:  # noqa: BLE001
        return None
    if not result.get("ok"):
        return None
    elements = result.get("elements") or []
    return elements if elements else None


def _ocr_elements(path):
    """Tesseract OCR word boxes from a screenshot, or None."""
    try:
        import subprocess as sp  # noqa: F811
        out = sp.run(["tesseract", path, "stdout", "--psm", "11", "tsv"],
                     capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            return None
        elements = []
        lines = (out.stdout or "").splitlines()
        for line in lines[1:]:
            parts = line.split("\t")
            if len(parts) < 12 or not parts[11].strip():
                continue
            try:
                x, y = int(parts[6]), int(parts[7])
                w, h = int(parts[8]), int(parts[9])
            except ValueError:
                continue
            elements.append({"role": "text", "text": parts[11].strip(),
                             "bounds": [x, y, x + w, y + h]})
        return elements
    except Exception:  # noqa: BLE001 — tesseract missing
        return None


def element_map(screenshot_path=None):
    """Structured inventory of the screen: every identifiable element
    with text, role and bounds (v3b #2).

    Chain (first hit wins): UIA structured (GitHub #173) -> OmniParser
    vision (GitHub #166, only when installed) -> Tesseract OCR ->
    stub. UIA is exact and cheap where it works; vision is the
    fallback where UIA is blind.
    Linux/VM: a stub map (empty elements + placeholder flag) so the
    module imports and callers can test the pipeline.
    Returns {"ok", "elements": [...], "source", "placeholder"}.
    """
    elements = _uia_elements()
    if elements is not None:
        return {"ok": True, "elements": elements, "source": "uia",
                "placeholder": False}
    if screenshot_path and os.path.exists(screenshot_path):
        omni = _omniparser_elements(screenshot_path)
        if omni is not None:
            return {"ok": True, "elements": omni,
                    "source": "omniparser", "placeholder": False}
        ocr = _ocr_elements(screenshot_path)
        if ocr is not None:
            return {"ok": True, "elements": ocr, "source": "ocr",
                    "placeholder": False}
    return {"ok": True, "elements": [], "source": "stub",
            "placeholder": True,
            "note": "No UI Automation / OmniParser / OCR available on "
                    "this machine; element map is empty."}


def find_element(elements, text=None, role=None):
    """Find elements by (case-insensitive substring) text and/or role.
    Returns a list of matches; coordinates are the last resort."""
    text = (text or "").strip().lower()
    role = (role or "").strip().lower()
    out = []
    for el in elements or []:
        if text and text not in (el.get("text") or "").lower():
            continue
        if role and role not in (el.get("role") or "").lower():
            continue
        out.append(el)
    return out


def element_center(element):
    """Centre (x, y) of an element's bounds, or None."""
    b = (element or {}).get("bounds")
    if not b or len(b) < 4:
        return None
    return ((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)


# ---------------------------------------------------------------------------
# State diffing (v3b #4)
# ---------------------------------------------------------------------------

def image_diff(before_path, after_path):
    """Compare two screenshots; describe what changed in words.

    Returns {"ok", "changed": bool, "changed_fraction": float,
    "description": str}. Uses Pillow + numpy when available, else a
    byte-hash comparison. A 'nothing changed' result is the trigger
    for retry-differently, never for clicking the same spot harder.
    """
    for p in (before_path, after_path):
        if not p or not os.path.exists(p):
            return {"ok": False, "error": "missing screenshot: %s" % p,
                    "changed": False, "changed_fraction": 0.0,
                    "description": "could not compare — missing image"}
    try:
        from PIL import Image  # type: ignore
        import numpy as np  # type: ignore
        a = np.asarray(Image.open(before_path).convert("L")
                       .resize((320, 200)))
        b = np.asarray(Image.open(after_path).convert("L")
                       .resize((320, 200)))
        diff = (abs(a.astype(int) - b.astype(int)) > 25)
        frac = float(diff.mean())
        changed = frac > 0.005
        if not changed:
            desc = "nothing changed on screen"
        elif frac > 0.4:
            desc = "the screen changed completely (new page/window)"
        elif frac > 0.1:
            desc = "a large part of the screen changed (dialog or navigation)"
        else:
            desc = "a small part of the screen changed (a control or text updated)"
        return {"ok": True, "changed": changed,
                "changed_fraction": round(frac, 4), "description": desc}
    except Exception:  # noqa: BLE001 — numpy/Pillow missing
        ha = hashlib.sha256(open(before_path, "rb").read()).hexdigest()
        hb = hashlib.sha256(open(after_path, "rb").read()).hexdigest()
        changed = ha != hb
        return {"ok": True, "changed": changed,
                "changed_fraction": 1.0 if changed else 0.0,
                "description": "screen changed" if changed
                               else "nothing changed on screen"}


# ---------------------------------------------------------------------------
# Desktop context (v3b #5, #6)
# ---------------------------------------------------------------------------

def desktop_context():
    """Live desktop state: mouse position, foreground window, focus.

    Windows: pywin32 when available. Elsewhere: mouse position from
    pyautogui when present, everything else reported as unknown.
    Returns {"ok", "mouse": [x, y], "foreground_window": str|None,
    "foreground_app": str|None, "source": str}.
    """
    mouse = [0, 0]
    try:
        import pyautogui  # type: ignore
        mouse = list(pyautogui.position())
    except Exception:  # noqa: BLE001
        pass
    if os.name == "nt":
        try:
            import win32gui  # type: ignore
            hwnd = win32gui.GetForegroundWindow()
            title = win32gui.GetWindowText(hwnd)
            return {"ok": True, "mouse": mouse,
                    "foreground_window": title or None,
                    "foreground_app": title or None,
                    "source": "pywin32"}
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, "mouse": mouse, "foreground_window": None,
            "foreground_app": None, "source": "limited",
            "note": "Foreground window needs pywin32 on Windows."}


def open_windows():
    """Titles of open top-level windows (Windows only, pywin32)."""
    if os.name != "nt":
        return {"ok": True, "windows": [],
                "note": "Window enumeration is Windows-only."}
    try:
        import win32gui  # type: ignore
        titles = []

        def _cb(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                t = win32gui.GetWindowText(hwnd)
                if t:
                    titles.append(t)
        win32gui.EnumWindows(_cb, None)
        return {"ok": True, "windows": titles}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc), "windows": []}


# ---------------------------------------------------------------------------
# Vision tool entry point (v3 #11 — brain tool perceive_screen)
# ---------------------------------------------------------------------------

def perceive_screen(use_vision=True):
    """One call the brain uses: screenshot + description + element
    map + desktop context, in a single dict."""
    shot = screenshot_with_description(use_vision=use_vision)
    ctx = desktop_context()
    elements = element_map(shot.get("path"))
    return {"ok": shot.get("ok", False),
            "path": shot.get("path"),
            "description": shot.get("description", ""),
            "description_source": shot.get("source", "none"),
            "placeholder": shot.get("placeholder", False),
            "mouse": ctx.get("mouse"),
            "foreground_window": ctx.get("foreground_window"),
            "elements": elements.get("elements", []),
            "element_source": elements.get("source", "stub"),
            "element_count": len(elements.get("elements", []))}
