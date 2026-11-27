"""uia.py — structured Windows control via UI Automation (GitHub #173).

Pattern taken from windows-computer-use-mcp (MIT, ~58 stars,
sandraschi/windows-computer-use-mcp): find a window, read its
controls, click a NAMED button, type into a NAMED field — structured
control from the accessibility tree, alongside vision-based control.

STATUS: reference implementation, NOT a load-bearing dependency.
* The repo is tiny (58 stars) — verify on the real laptop before
  depending on it; Ramalah treats it as the pattern, not the library.
* pywinauto / uiautomation are optional here. When neither is
  installed (Linux VM, or a bare Windows box) every function degrades
  gracefully to {"ok": False, "available": False} — the perception
  chain then falls back to vision (OmniParser) and OCR.
* Where UIA works, clicks are exact and cheap; where it does not,
  vision is the fallback. UIA is FIRST in the element-map chain
  (see control/perception.py element_map()), vision second.

Windows-only behaviour; on any other OS the module imports fine and
reports unavailable.
"""

from __future__ import annotations

import os

# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------

def is_available():
    """True when a UIA backend (pywinauto) is importable on Windows."""
    if os.name != "nt":
        return False, "UIA is Windows-only"
    try:
        import pywinauto  # type: ignore  # noqa: F401
        return True, "pywinauto available"
    except Exception:  # noqa: BLE001
        return False, ("pywinauto is not installed — "
                       "pip install pywinauto (optional)")


def _desktop():
    """pywinauto Desktop(backend='uia'), or None."""
    try:
        from pywinauto import Desktop  # type: ignore
        return Desktop(backend="uia")
    except Exception:  # noqa: BLE001
        return None


def _bounds(info):
    try:
        r = info.rectangle
        return [r.left, r.top, r.right, r.bottom]
    except Exception:  # noqa: BLE001
        return []


# ---------------------------------------------------------------------------
# Structured control — the MCP-tool surface, as plain functions
# ---------------------------------------------------------------------------

def find_window(title_part):
    """Find a top-level window whose title contains title_part.

    Returns {"ok", "available", "window": {"title", "bounds"}} or an
    error dict. Never raises.
    """
    available, detail = is_available()
    if not available:
        return {"ok": False, "available": False, "error": detail}
    desktop = _desktop()
    if desktop is None:
        return {"ok": False, "available": False,
                "error": "could not open the UIA desktop"}
    try:
        for win in desktop.windows(top_level_only=True):
            try:
                name = win.element_info.name or ""
            except Exception:  # noqa: BLE001
                continue
            if title_part.lower() in name.lower():
                return {"ok": True, "available": True,
                        "window": {"title": name,
                                   "bounds": _bounds(win.element_info)}}
        return {"ok": False, "available": True,
                "error": "no window matching %r" % title_part}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "available": True, "error": str(exc)}


def list_controls(window_title):
    """Read a window's controls: every named control with role, text
    and bounds. This is the structured element map for one window."""
    available, detail = is_available()
    if not available:
        return {"ok": False, "available": False, "error": detail,
                "controls": []}
    found = find_window(window_title)
    if not found.get("ok"):
        return {"ok": False, "available": True,
                "error": found.get("error", "window not found"),
                "controls": []}
    desktop = _desktop()
    controls = []
    try:
        for win in desktop.windows(top_level_only=True):
            try:
                if (win.element_info.name or "") != \
                        found["window"]["title"]:
                    continue
            except Exception:  # noqa: BLE001
                continue
            for child in win.descendants():
                try:
                    ci = child.element_info
                    name = (ci.name or "").strip()
                    if not name:
                        continue
                    controls.append({
                        "text": name[:200],
                        "role": ci.control_type or "element",
                        "bounds": _bounds(ci),
                        "source": "uia",
                    })
                except Exception:  # noqa: BLE001
                    continue
                if len(controls) > 500:
                    break
            break
        return {"ok": True, "available": True,
                "window": found["window"], "controls": controls}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "available": True, "error": str(exc),
                "controls": []}


def _find_control(window_title, name_part, role=None):
    """Locate one named control inside a window (or None + reason)."""
    listed = list_controls(window_title)
    if not listed.get("ok"):
        return None, listed.get("error", "window not found")
    for ctrl in listed["controls"]:
        if name_part.lower() not in ctrl["text"].lower():
            continue
        if role and role.lower() not in ctrl["role"].lower():
            continue
        return ctrl, None
    return None, "no control %r in window %r" % (name_part, window_title)


def click_named(window_title, name_part, role=None):
    """Click a NAMED button/control — by name, never by a remembered
    coordinate. Returns {"ok", "clicked": {...}} or an error dict."""
    available, detail = is_available()
    if not available:
        return {"ok": False, "available": False, "error": detail}
    ctrl, error = _find_control(window_title, name_part, role=role)
    if ctrl is None:
        return {"ok": False, "available": True, "error": error}
    bounds = ctrl.get("bounds") or []
    if len(bounds) < 4:
        return {"ok": False, "available": True,
                "error": "control %r has no bounds" % name_part}
    centre = ((bounds[0] + bounds[2]) // 2,
              (bounds[1] + bounds[3]) // 2)
    # The click itself goes through the human layer (curved path,
    # hover-pause) — UIA only supplies the target.
    try:
        import human_input  # type: ignore
    except Exception:  # noqa: BLE001
        human_input = None
    if human_input is None:
        return {"ok": False, "available": True,
                "error": "human_input module unavailable",
                "target": centre}
    result = human_input.click_at(centre[0], centre[1])
    return {"ok": bool(result.get("ok")), "available": True,
            "clicked": {"name": ctrl["text"], "role": ctrl["role"],
                        "at": list(centre)},
            "error": result.get("error")}


def type_into_named(window_title, name_part, text, role=None):
    """Type into a NAMED field: click it to focus, verify focus,
    type with the human rhythm. Passwords are refused here — the
    browser's autofill or Karim types them (v3b #40)."""
    available, detail = is_available()
    if not available:
        return {"ok": False, "available": False, "error": detail}
    low_name = str(name_part or "").lower()
    if "password" in low_name or "pass" in low_name:
        return {"ok": False, "available": True,
                "error": "refused: password field — passwords come from "
                         "the browser's autofill only, or Karim types "
                         "them himself"}
    ctrl, error = _find_control(window_title, name_part, role=role)
    if ctrl is None:
        return {"ok": False, "available": True, "error": error}
    bounds = ctrl.get("bounds") or []
    if len(bounds) < 4:
        return {"ok": False, "available": True,
                "error": "field %r has no bounds" % name_part}
    centre = ((bounds[0] + bounds[2]) // 2,
              (bounds[1] + bounds[3]) // 2)
    try:
        import human_input  # type: ignore
    except Exception:  # noqa: BLE001
        human_input = None
    if human_input is None:
        return {"ok": False, "available": True,
                "error": "human_input module unavailable"}
    clicked = human_input.click_at(centre[0], centre[1])
    if not clicked.get("ok"):
        return {"ok": False, "available": True,
                "error": clicked.get("error", "could not focus field")}
    typed = human_input.type_text(str(text), human_mode=True,
                                  safe_text=True)
    return {"ok": bool(typed.get("ok")), "available": True,
            "field": {"name": ctrl["text"], "role": ctrl["role"]},
            "chars": typed.get("chars", 0),
            "error": typed.get("error")}


def uia_elements():
    """All top-level windows + named controls, as element-map entries
    (the UIA-first source for control/perception.element_map)."""
    available, detail = is_available()
    if not available:
        return {"ok": False, "available": False, "error": detail,
                "elements": []}
    desktop = _desktop()
    if desktop is None:
        return {"ok": False, "available": False,
                "error": "could not open the UIA desktop", "elements": []}
    elements = []
    try:
        for win in desktop.windows(top_level_only=True):
            try:
                info = win.element_info
                elements.append({
                    "role": "window", "text": (info.name or "")[:200],
                    "bounds": _bounds(info), "source": "uia"})
                for child in win.descendants():
                    try:
                        ci = child.element_info
                        name = (ci.name or "").strip()
                        if not name:
                            continue
                        elements.append({
                            "role": ci.control_type or "element",
                            "text": name[:200], "bounds": _bounds(ci),
                            "source": "uia"})
                    except Exception:  # noqa: BLE001
                        continue
                    if len(elements) > 300:
                        break
            except Exception:  # noqa: BLE001
                continue
            if len(elements) > 300:
                break
        return {"ok": True, "available": True, "elements": elements}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "available": True, "error": str(exc),
                "elements": []}


def status():
    """One-line status for the dashboard / doctor checks."""
    available, detail = is_available()
    return {"available": available, "detail": detail,
            "windows_only": True,
            "reference": "windows-computer-use-mcp (MIT) — pattern only, "
                         "not a load-bearing dependency; verify on a real "
                         "laptop before depending on it."}
