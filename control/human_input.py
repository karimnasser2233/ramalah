"""human_input.py — the human hands of Ramalah (v3b #24–32).

Bézier curved mouse paths with acceleration/deceleration + a small random
bow, overshoot-and-correct for small targets, Fitts's-law timing,
hover-pause before click, variable double-click interval, arced drags
with grab/release pauses + drop verification, variable typing rhythm
(fast bursts, slower on numbers/unfamiliar strings, longer pause after
comma/space), rare typo + backspace correction (human mode ONLY — never
passwords, codes or URLs), natural key holds (60–120 ms), and the
shortcuts a human would use (Ctrl+L, Ctrl+F, Ctrl+W, Alt+Tab, Win+D).

DRY-RUN / SAFETY
---------------
* pyautogui and pynput are imported lazily inside guarded try/except
  blocks. If neither is available (e.g. this Linux VM, or a machine
  without a display) every function degrades to DRY-RUN: it logs the
  intended action and returns a dry-run result instead of moving a
  real mouse. The module therefore imports and is testable anywhere.
* DRY-RUN is forced by env ZAKY_DRY_RUN=1, or by passing dry_run=True,
  or automatically when no driver is importable.
* pyautogui FAILSAFE stays ON: shoving the mouse into the top-left
  corner aborts any in-flight action. Never turn it off.
* Typo injection is OFF unless human_mode=True AND the caller says the
  text is safe (safe_text=True). Passwords, codes and URLs must be
  typed with human_mode=False / safe_text=False — the caller decides,
  the default is safe.

Pure-math helpers (bezier_point, fitts_duration, sample_typing_delay,
typing_plan) have no driver dependency at all, so unit tests can run
them on any machine.
"""

from __future__ import annotations

import math
import os
import random
import time

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

#: Set ZAKY_DRY_RUN=1 to force dry-run (no real mouse/keyboard ever).
DRY_RUN_ENV = "ZAKY_DRY_RUN"

#: Characters after which a human pauses a little longer.
_PAUSE_AFTER = {",": 1.8, ".": 2.2, ";": 1.8, ":": 1.6, " ": 1.3,
                "\n": 2.5, "?": 2.2, "!": 2.2}

#: Adjacent keys on a QWERTY row — used only for the rare human-mode typo.
_ADJACENT = {
    "a": "qwsz", "b": "vghn", "c": "xdfv", "d": "serfcx", "e": "wsdr",
    "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "i": "ujko", "j": "huiknm",
    "k": "jiolm", "l": "kop", "m": "njk", "n": "bhjm", "o": "iklp",
    "p": "ol", "q": "wa", "r": "edft", "s": "awedxz", "t": "rfgy",
    "u": "yhji", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu",
    "z": "asx",
}

#: How often a typo is injected in human mode (approx. 1 per N chars).
TYPO_EVERY_CHARS = 400

#: Hover pause before a click, sampled uniformly in this range (seconds).
HOVER_PAUSE_RANGE = (0.08, 0.25)

#: Double-click interval, sampled uniformly in this range (seconds).
DOUBLE_CLICK_RANGE = (0.15, 0.30)

#: Natural key-hold duration, sampled uniformly (seconds).
KEY_HOLD_RANGE = (0.06, 0.12)

#: Fitts's-law constants (seconds): MT = a + b * log2(D/W + 1).
FITTS_A = 0.12
FITTS_B = 0.10

#: Shortcuts a human reaches for, by intent.
SHORTCUTS = {
    "address_bar": ("ctrl", "l"),
    "find": ("ctrl", "f"),
    "close_tab": ("ctrl", "w"),
    "switch_window": ("alt", "tab"),
    "show_desktop": ("win", "d"),
    "copy": ("ctrl", "c"),
    "paste": ("ctrl", "v"),
    "undo": ("ctrl", "z"),
    "select_all": ("ctrl", "a"),
    "new_tab": ("ctrl", "t"),
    "refresh": ("ctrl", "r"),
    "save": ("ctrl", "s"),
}


def is_dry_run(dry_run=None):
    """True when actions must only be logged, never executed."""
    if dry_run is not None:
        return bool(dry_run)
    return os.environ.get(DRY_RUN_ENV, "").strip() in ("1", "true", "yes")


def _log_dry(action, detail):
    """Dry-run record: one line to stderr-free stdout is too noisy, so we
    keep an in-memory trail the caller can read via dry_run_log()."""
    _DRY_LOG.append({"action": action, "detail": detail,
                     "t": time.time()})


_DRY_LOG: list = []


def dry_run_log():
    """Return (and clear) the recorded dry-run actions."""
    out = list(_DRY_LOG)
    _DRY_LOG.clear()
    return out


# ---------------------------------------------------------------------------
# Pure math — no driver needed, unit-testable anywhere
# ---------------------------------------------------------------------------

def bezier_point(p0, p1, p2, p3, t):
    """One point on a cubic Bézier curve at parameter t in [0, 1]."""
    u = 1.0 - t
    x = (u ** 3 * p0[0] + 3 * u * u * t * p1[0]
         + 3 * u * t * t * p2[0] + t ** 3 * p3[0])
    y = (u ** 3 * p0[1] + 3 * u * u * t * p1[1]
         + 3 * u * t * t * p2[1] + t ** 3 * p3[1])
    return (x, y)


def bezier_path(start, end, steps=24, bow=0.0, rng=None):
    """Curved path from start to end.

    The control points bow the path sideways by ``bow`` pixels (a small
    random bow when bow=0 and an rng is given). Returns a list of
    (x, y) points, start and end included. The caller paces the points
    with an ease-in-out profile for acceleration/deceleration.
    """
    rng = rng or random
    dx, dy = end[0] - start[0], end[1] - start[1]
    dist = math.hypot(dx, dy)
    if dist < 1:
        return [tuple(start), tuple(end)]
    if bow == 0.0:
        bow = rng.uniform(-0.08, 0.08) * dist
    # Perpendicular unit vector, for the sideways bow.
    px, py = -dy / dist, dx / dist
    # Control points at 1/3 and 2/3 along, bowed in opposite directions
    # so the path curves out and back (a hand does not draw a straight
    # line, but it does not wander either).
    c1 = (start[0] + dx / 3.0 + px * bow, start[1] + dy / 3.0 + py * bow)
    c2 = (end[0] - dx / 3.0 - px * bow * 0.6,
          end[1] - dy / 3.0 - py * bow * 0.6)
    return [bezier_point(start, c1, c2, end, i / steps)
            for i in range(steps + 1)]


def _ease_in_out(t):
    """Smoothstep: slow at both ends, fast in the middle (a hand's
    acceleration/deceleration profile)."""
    return t * t * (3 - 2 * t)


def fitts_duration(start, end, target_width=20.0):
    """Movement time in seconds from Fitts's law.

    MT = a + b * log2(D/W + 1), clamped to a human range. Big, nearby
    targets are fast; small, distant targets are slow and careful.
    """
    dist = math.hypot(end[0] - start[0], end[1] - start[1])
    w = max(1.0, float(target_width or 20.0))
    mt = FITTS_A + FITTS_B * math.log2(dist / w + 1.0)
    return max(0.12, min(1.5, mt))


def sample_hover_pause(rng=None):
    """Hover/settle pause before a click, 80–250 ms (v3b #27)."""
    return (rng or random).uniform(*HOVER_PAUSE_RANGE)


def sample_double_click_interval(rng=None):
    """Variable double-click interval, 150–300 ms (v3b #28)."""
    return (rng or random).uniform(*DOUBLE_CLICK_RANGE)


def sample_key_hold(rng=None):
    """Natural key-hold duration, 60–120 ms (v3b #32)."""
    return (rng or random).uniform(*KEY_HOLD_RANGE)


def sample_typing_delay(char, prev_char="", rng=None):
    """Inter-key delay for one character (seconds).

    Fast bursts on familiar letters, slower on digits and unfamiliar
    strings, longer pause after a comma/space/punctuation. Returns a
    delay sampled from a small distribution, never a fixed interval.
    """
    rng = rng or random
    base = rng.uniform(0.03, 0.09)
    if char.isdigit():
        base *= 1.8
    elif not char.isalnum() and char not in " .,!?;:'\"-":
        base *= 1.6  # unfamiliar symbols are typed slower
    elif char.isupper():
        base *= 1.3  # shift key costs a beat
    if prev_char in _PAUSE_AFTER:
        base *= _PAUSE_AFTER[prev_char]
    if char == " ":
        base *= 1.15
    return max(0.015, min(0.6, base))


def typing_plan(text, rng=None):
    """Plan the typing of ``text``: a list of (char, delay_before_it)
    plus optional typo-correction steps.

    Pure function — no driver, no side effects — so tests can assert
    on the rhythm without touching a keyboard.
    """
    rng = rng or random
    plan = []
    prev = ""
    for ch in str(text):
        plan.append((ch, sample_typing_delay(ch, prev, rng=rng)))
        prev = ch
    return plan


def typo_position(text, rng=None):
    """Pick where (if anywhere) a rare human-mode typo lands, or None.

    Roughly one typo per TYPO_EVERY_CHARS characters. Never called for
    passwords/codes/URLs — the caller enforces that, not this helper.
    """
    rng = rng or random
    text = str(text)
    if len(text) < 60:
        return None
    if rng.random() > len(text) / float(TYPO_EVERY_CHARS):
        return None
    candidates = [i for i, ch in enumerate(text)
                  if ch.lower() in _ADJACENT]
    if not candidates:
        return None
    return rng.choice(candidates)


def typo_replacement(char, rng=None):
    """A realistic wrong key for ``char`` (an adjacent key)."""
    options = _ADJACENT.get(char.lower(), "")
    if not options:
        return char
    wrong = (rng or random).choice(options)
    return wrong.upper() if char.isupper() else wrong


# ---------------------------------------------------------------------------
# Drivers (guarded imports — never raise at import time)
# ---------------------------------------------------------------------------

def _driver():
    """Return a pyautogui module, or None when unavailable (dry-run)."""
    try:
        import pyautogui  # type: ignore
    except Exception:  # noqa: BLE001 — not installed / no display
        return None
    try:
        pyautogui.FAILSAFE = True
    except Exception:  # noqa: BLE001
        pass
    return pyautogui


def _mouse_position():
    """Current mouse position, or (0, 0) when no driver is present."""
    pg = _driver()
    if pg is None:
        return (0, 0)
    try:
        return tuple(pg.position())
    except Exception:  # noqa: BLE001
        return (0, 0)


def _sleep(seconds, dry_run):
    if not dry_run and seconds > 0:
        time.sleep(seconds)


# ---------------------------------------------------------------------------
# Human mouse actions
# ---------------------------------------------------------------------------

def move_mouse(end, start=None, target_width=20.0, dry_run=None,
               rng=None):
    """Move the mouse to ``end`` along a curved, eased Bézier path.

    Duration follows Fitts's law (distance + target size). In dry-run
    the path is computed and logged but the mouse never moves.
    Returns {"ok": bool, "path": [(x, y), ...], "duration": float,
    "dry_run": bool}.
    """
    rng = rng or random
    dry = is_dry_run(dry_run)
    start = tuple(start) if start is not None else _mouse_position()
    end = (float(end[0]), float(end[1]))
    duration = fitts_duration(start, end, target_width)
    steps = max(8, min(40, int(duration * 60)))
    path = bezier_path(start, end, steps=steps, rng=rng)
    if dry:
        _log_dry("move_mouse", {"from": start, "to": end,
                                "duration": round(duration, 3),
                                "points": len(path)})
        return {"ok": True, "path": path, "duration": duration,
                "dry_run": True}
    pg = _driver()
    if pg is None:
        _log_dry("move_mouse", {"from": start, "to": end,
                                "duration": round(duration, 3)})
        return {"ok": True, "path": path, "duration": duration,
                "dry_run": True}
    try:
        # Ease-in-out pacing: slow start, fast middle, slow landing.
        for i, (x, y) in enumerate(path):
            t = i / max(1, len(path) - 1)
            pg.moveTo(x, y)
            if i < len(path) - 1:
                # Sleep proportional to the eased segment length.
                seg = (_ease_in_out((i + 1) / len(path))
                       - _ease_in_out(i / len(path)))
                time.sleep(max(0.001, seg * duration))
        return {"ok": True, "path": path, "duration": duration,
                "dry_run": False}
    except Exception as exc:  # noqa: BLE001 — pyautogui FailSafe etc.
        return {"ok": False, "error": "mouse move failed: %s" % exc,
                "path": path, "duration": duration, "dry_run": False}


def click_at(x, y, target_width=20.0, button="left", dry_run=None,
             rng=None, verify=None):
    """Human click: curved move, hover-pause, press, optional verify.

    Small targets (target_width < ~24 px) get an overshoot-and-correct:
    the mouse lands a few pixels past the centre and corrects back in
    a short second movement, the way a hand aims at something small.
    ``verify`` is an optional callable returning True when the click
    had the expected effect (v3b #14); its result is reported, never
    assumed.
    """
    rng = rng or random
    dry = is_dry_run(dry_run)
    target = (float(x), float(y))
    overshoot = None
    if target_width and float(target_width) < 24:
        # Overshoot 3–7 px past the centre, then correct back.
        start = _mouse_position()
        dx, dy = target[0] - start[0], target[1] - start[1]
        dist = math.hypot(dx, dy) or 1.0
        over = rng.uniform(3.0, 7.0)
        overshoot = (target[0] + dx / dist * over,
                     target[1] + dy / dist * over)
        move = move_mouse(overshoot, start=start,
                          target_width=target_width, dry_run=dry, rng=rng)
        if not move["ok"]:
            return move
        _sleep(rng.uniform(0.02, 0.06), dry)
        move = move_mouse(target, start=overshoot,
                          target_width=target_width, dry_run=dry, rng=rng)
        if not move["ok"]:
            return move
    else:
        move = move_mouse(target, target_width=target_width,
                          dry_run=dry, rng=rng)
        if not move["ok"]:
            return move
    _sleep(sample_hover_pause(rng), dry)  # hover, settle, then press
    if dry:
        _log_dry("click", {"at": target, "button": button,
                           "overshoot": overshoot is not None})
        return {"ok": True, "x": x, "y": y, "dry_run": True,
                "overshoot": overshoot is not None, "verified": None}
    pg = _driver()
    if pg is None:
        return {"ok": True, "x": x, "y": y, "dry_run": True,
                "overshoot": overshoot is not None, "verified": None}
    try:
        pg.click(x=int(target[0]), y=int(target[1]), button=button)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "click failed: %s" % exc,
                "x": x, "y": y}
    verified = None
    if verify is not None:
        try:
            verified = bool(verify())
        except Exception:  # noqa: BLE001 — a failed check is a result
            verified = False
    return {"ok": True, "x": x, "y": y, "dry_run": False,
            "overshoot": overshoot is not None, "verified": verified}


def double_click_at(x, y, target_width=20.0, dry_run=None, rng=None):
    """Double-click with a variable 150–300 ms interval (v3b #28)."""
    rng = rng or random
    dry = is_dry_run(dry_run)
    first = click_at(x, y, target_width=target_width, dry_run=dry, rng=rng)
    if not first.get("ok"):
        return first
    interval = sample_double_click_interval(rng)
    _sleep(interval, dry)
    if dry:
        _log_dry("double_click", {"at": (x, y), "interval": round(interval, 3)})
        return {"ok": True, "x": x, "y": y, "interval": interval,
                "dry_run": True}
    pg = _driver()
    if pg is None:
        return {"ok": True, "x": x, "y": y, "interval": interval,
                "dry_run": True}
    try:
        pg.click(x=int(x), y=int(y))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "double-click failed: %s" % exc,
                "x": x, "y": y}
    return {"ok": True, "x": x, "y": y, "interval": interval,
            "dry_run": False}


def drag(start, end, duration=None, dry_run=None, rng=None, verify=None):
    """Arced drag with a grab pause at the start, a release pause at
    the end, and optional drop verification (v3b #28)."""
    rng = rng or random
    dry = is_dry_run(dry_run)
    start = (float(start[0]), float(start[1]))
    end = (float(end[0]), float(end[1]))
    if duration is None:
        duration = max(0.4, fitts_duration(start, end, 40.0) * 1.6)
    path = bezier_path(start, end, steps=24, rng=rng)
    if dry:
        _log_dry("drag", {"from": start, "to": end,
                          "duration": round(duration, 3)})
        return {"ok": True, "from": start, "to": end,
                "duration": duration, "dry_run": True, "verified": None}
    pg = _driver()
    if pg is None:
        return {"ok": True, "from": start, "to": end,
                "duration": duration, "dry_run": True, "verified": None}
    try:
        pg.moveTo(*start)
        _sleep(rng.uniform(0.12, 0.25), dry)  # grab pause
        pg.mouseDown()
        for i, (px, py) in enumerate(path[1:], start=1):
            pg.moveTo(px, py)
            time.sleep(duration / max(1, len(path) - 1))
        _sleep(rng.uniform(0.08, 0.18), dry)  # release pause
        pg.mouseUp()
    except Exception as exc:  # noqa: BLE001
        try:
            pg.mouseUp()
        except Exception:  # noqa: BLE001
            pass
        return {"ok": False, "error": "drag failed: %s" % exc,
                "from": start, "to": end}
    verified = None
    if verify is not None:
        try:
            verified = bool(verify())
        except Exception:  # noqa: BLE001
            verified = False
    return {"ok": True, "from": start, "to": end, "duration": duration,
            "dry_run": False, "verified": verified}


def scroll(amount, chunks=None, dry_run=None, rng=None):
    """Scroll like a reader (v3b #29): uneven wheel chunks (2–5 lines)
    with pauses, never one long smooth sweep to the bottom. Positive
    ``amount`` scrolls up, negative scrolls down (pyautogui sign).
    """
    rng = rng or random
    dry = is_dry_run(dry_run)
    remaining = int(amount)
    if chunks is None:
        chunks = []
        left = abs(remaining)
        while left > 0:
            take = min(left, rng.randint(2, 5))
            chunks.append(take if remaining > 0 else -take)
            left -= take
    if dry:
        _log_dry("scroll", {"amount": amount, "chunks": chunks})
        return {"ok": True, "amount": amount, "chunks": chunks,
                "dry_run": True}
    pg = _driver()
    if pg is None:
        return {"ok": True, "amount": amount, "chunks": chunks,
                "dry_run": True}
    try:
        for chunk in chunks:
            pg.scroll(chunk)
            time.sleep(rng.uniform(0.15, 0.6))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "scroll failed: %s" % exc,
                "amount": amount}
    return {"ok": True, "amount": amount, "chunks": chunks,
            "dry_run": False}


# ---------------------------------------------------------------------------
# Human keyboard actions
# ---------------------------------------------------------------------------

def type_text(text, human_mode=True, safe_text=True, dry_run=None,
              rng=None):
    """Type with a variable human rhythm (v3b #30).

    ``human_mode`` enables the sampled rhythm; with human_mode=False
    the text is typed at a steady (but still unhurried) pace.
    ``safe_text`` must be False for passwords, codes and URLs — then
    NO typo is ever injected and the rhythm stays regular. The rare
    typo + backspace correction (v3b #31) only fires when human_mode
    AND safe_text are both True.
    Returns {"ok": bool, "chars": int, "typos": int, "dry_run": bool}.
    """
    rng = rng or random
    dry = is_dry_run(dry_run)
    text = str(text or "")
    if not text:
        return {"ok": False, "error": "cannot type — empty text",
                "chars": 0, "typos": 0, "dry_run": dry}
    plan = typing_plan(text, rng=rng) if human_mode else \
        [(ch, 0.05) for ch in text]
    typo_at = typo_position(text, rng=rng) \
        if (human_mode and safe_text) else None
    typos = 0
    if dry:
        _log_dry("type", {"chars": len(text), "human_mode": human_mode,
                          "safe_text": safe_text,
                          "typo_at": typo_at})
        return {"ok": True, "chars": len(text),
                "typos": 1 if typo_at is not None else 0, "dry_run": True}
    pg = _driver()
    if pg is None:
        return {"ok": True, "chars": len(text),
                "typos": 1 if typo_at is not None else 0, "dry_run": True}
    try:
        for i, (ch, delay) in enumerate(plan):
            time.sleep(delay)
            if typo_at is not None and i == typo_at:
                wrong = typo_replacement(ch, rng=rng)
                pg.typewrite(wrong)
                time.sleep(rng.uniform(0.15, 0.4))  # notice the mistake
                pg.press("backspace")
                time.sleep(rng.uniform(0.08, 0.2))
                typos += 1
            pg.typewrite(ch)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "typing failed: %s" % exc,
                "chars": len(text), "typos": typos, "dry_run": False}
    return {"ok": True, "chars": len(text), "typos": typos,
            "dry_run": False}


def press_hotkey(*keys, hold=None, dry_run=None, rng=None):
    """Press a shortcut with natural key holds (v3b #32).

    Modifier keys go down first, the main key is held 60–120 ms, then
    everything releases in reverse order — the way a hand does it.
    ``keys`` may be given as separate args or one "ctrl+l" string.
    """
    rng = rng or random
    dry = is_dry_run(dry_run)
    parts = []
    for k in keys:
        parts.extend([p.strip().lower() for p in str(k).split("+")
                      if p.strip()])
    if not parts:
        return {"ok": False, "error": "cannot press hotkey — no keys given",
                "dry_run": dry}
    hold = hold if hold is not None else sample_key_hold(rng)
    if dry:
        _log_dry("hotkey", {"keys": parts, "hold": round(hold, 3)})
        return {"ok": True, "keys": "+".join(parts), "hold": hold,
                "dry_run": True}
    # Prefer pynput for real holds; fall back to pyautogui.hotkey.
    try:
        from pynput.keyboard import Controller, Key  # type: ignore
        _KEYMAP = {"ctrl": Key.ctrl, "alt": Key.alt, "shift": Key.shift,
                   "win": Key.cmd, "cmd": Key.cmd, "tab": Key.tab,
                   "enter": Key.enter, "esc": Key.esc, "space": Key.space,
                   "backspace": Key.backspace, "delete": Key.delete,
                   "up": Key.up, "down": Key.down, "left": Key.left,
                   "right": Key.right, "home": Key.home, "end": Key.end,
                   "pageup": Key.page_up, "pagedown": Key.page_down,
                   "f1": Key.f1, "f2": Key.f2, "f3": Key.f3, "f4": Key.f4,
                   "f5": Key.f5, "f6": Key.f6, "f7": Key.f7, "f8": Key.f8,
                   "f9": Key.f9, "f10": Key.f10, "f11": Key.f11,
                   "f12": Key.f12}
        kb = Controller()
        mapped = [_KEYMAP.get(p, p) for p in parts]
        for k in mapped:
            kb.press(k)
            time.sleep(0.02)
        time.sleep(hold)
        for k in reversed(mapped):
            kb.release(k)
        return {"ok": True, "keys": "+".join(parts), "hold": hold,
                "dry_run": False}
    except Exception:  # noqa: BLE001 — pynput missing: use pyautogui
        pg = _driver()
        if pg is None:
            return {"ok": True, "keys": "+".join(parts), "hold": hold,
                    "dry_run": True}
        try:
            pg.hotkey(*parts)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "hotkey failed: %s" % exc,
                    "keys": "+".join(parts), "dry_run": False}
        return {"ok": True, "keys": "+".join(parts), "hold": hold,
                "dry_run": False}


def shortcut(name, dry_run=None, rng=None):
    """Press a named human shortcut: address_bar, find, close_tab,
    switch_window, show_desktop, copy, paste, undo, select_all,
    new_tab, refresh, save (v3b #32)."""
    keys = SHORTCUTS.get(str(name or "").strip().lower())
    if not keys:
        return {"ok": False, "error": "unknown shortcut: %s" % name,
                "dry_run": is_dry_run(dry_run)}
    return press_hotkey(*keys, dry_run=dry_run, rng=rng)
