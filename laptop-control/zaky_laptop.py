"""Ramalah laptop control — full GUI + shell control of Karim's own laptop.

v3b rewrite (27 Nov 2026): every mouse/keyboard action now runs
through control/human_input.py — Bézier curved paths, Fitts's-law
timing, hover-pause, variable double-click, arced drags, variable
typing rhythm — instead of the old instant moveTo + fixed 0.02 s
typing. screenshot() now returns BOTH the path AND a description of
what is on screen (the old "path only" gap is fixed). New actions:
double_click, drag, scroll. run_command gained the v3 #29 sandbox
(temp working dir by default, dry-run mode, command logged BEFORE
it runs) on top of the destruction denylist.

Enabled by Karim's explicit order (26 Nov 2026): "make it evolvable
and able to control the whole device". The ONLY denylist is
irreversible device destruction (see is_blocked): format, diskpart
clean, wiping C:\\Windows, deleting C:\\ itself. Everything else is
allowed — Karim owns the decision. Every action is logged to
control/actions.log (JSON line) AND to the SQLite activity log
(control/outcomes.db, searchable).

pyautogui/pynput are imported LAZILY inside human_input with guarded
try/except, so this module imports fine on machines where they are
not installed — GUI calls then run in DRY-RUN (logged, no real mouse)
instead of crashing the import.

Used two ways (single implementation):
  * brain tools in calls/zaky_brain.py (run_command, gui_click, ...),
  * control/zaky_control_cli.py — the CLI the dashboard control route
    spawns (one JSON object on stdout per call).
"""

import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.dirname(_HERE)
_CONTROL_DIR = os.path.join(_JARVIS_ROOT, "control")
_ACTIONS_LOG = os.path.join(_CONTROL_DIR, "actions.log")
_SCREENSHOT_DIR = os.path.join(_HERE, "screenshots")

for _p in (_CONTROL_DIR,):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# --- Denylist: irreversible device destruction ONLY -------------------------
# Karim's order: this is the single remaining restriction. It exists
# because these commands kill the device itself, not out of caution.
_BLOCKED_BASENAMES = ("format", "diskpart")
_WINDOWS_DIR = re.compile(r"(?i)(^|[\s\"'])(c:\\windows)(\\|$)")
_ROOT_DELETE = re.compile(
    r"(?i)\b(rd|rmdir|del|erase|remove-item|ri)\b[^&|;]*"
    r"(\s/(s|q)\s+)?(c:\\windows|c:\\)(\s|$|\"|')")


def _now_cairo_iso():
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Africa/Cairo")
    except Exception:  # noqa: BLE001 — tzdata missing on some Windows boxes
        tz = datetime.timezone(datetime.timedelta(hours=2))
    return datetime.datetime.now(tz).isoformat(timespec="seconds")


def _human_input():
    """Lazy import of control/human_input.py (or None). Never raises."""
    try:
        import human_input  # type: ignore
        return human_input
    except Exception:  # noqa: BLE001
        return None


def log_action(tool, inputs, result):
    """Append one action to control/actions.log + the SQLite activity
    log (v3b #49). Never raises. Typed text is logged by length only
    (it may be a password)."""
    safe_inputs = {}
    for key, value in (inputs or {}).items():
        if key == "text":
            safe_inputs[key] = "<%d chars>" % len(str(value or ""))
        else:
            safe_inputs[key] = value
    try:
        os.makedirs(os.path.dirname(_ACTIONS_LOG), exist_ok=True)
        entry = {
            "time": _now_cairo_iso(),
            "tool": tool,
            "inputs": safe_inputs,
            "result": str(result)[:500],
        }
        with open(_ACTIONS_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — logging must never break an action
        pass
    try:
        import outcome_memory  # type: ignore
        outcome_memory.record_activity(
            tool, intent="", target=json.dumps(safe_inputs,
                                               ensure_ascii=False)[:200],
            ok=True, result=str(result)[:500])
    except Exception:  # noqa: BLE001
        pass


def is_blocked(cmd):
    """True + reason if cmd is a device-destruction command, else False.

    Rules (case-insensitive):
      * `format` (any drive) — wipes a disk.
      * `diskpart` with `clean` — wipes a disk.
      * deleting/wiping C:\\Windows or C:\\ itself (rd/del/Remove-Item).
    Everything else (including admin commands, installs, uninstalls of
    normal programs) is allowed.
    """
    text = str(cmd or "")
    low = text.lower()
    first = low.strip().split(None, 1)[0] if low.strip() else ""
    first = first.strip("\"'").rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    first = first[:-4] if first.endswith(".exe") else first
    if first in _BLOCKED_BASENAMES:
        if first == "diskpart" and "clean" not in low:
            return False, ""  # plain diskpart (list disk etc.) is fine
        return True, "device-destruction command (%s) is blocked" % first
    if "diskpart" in low and "clean" in low:
        return True, "device-destruction command (diskpart clean) is blocked"
    if _WINDOWS_DIR.search(text) and re.search(
            r"(?i)\b(rd|rmdir|del|erase|remove-item|ri|format)\b", text):
        return True, "wiping C:\\Windows is blocked"
    if _ROOT_DELETE.search(text):
        return True, "deleting C:\\Windows or C:\\ is blocked"
    return False, ""


# ---------------------------------------------------------------------------
# Screenshots — path AND description (v3b #1 fix)
# ---------------------------------------------------------------------------

def screenshot():
    """Full-screen screenshot -> {"ok", "path", "description",
    "description_source", "placeholder"}.

    The old version returned the path only — the brain clicked blind.
    Now the description comes with it (local vision model when
    Ollama is available, else an element summary).
    """
    try:
        import perception  # type: ignore
    except Exception:  # noqa: BLE001
        perception = None
    if perception is not None:
        os.makedirs(_SCREENSHOT_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = os.path.join(_SCREENSHOT_DIR, "shot_%s.png" % stamp)
        result = perception.screenshot_with_description(path)
        log_action("gui_screenshot", {},
                   "%s | %s" % (result.get("path"),
                                result.get("description", "")[:200]))
        return {"ok": result.get("ok", False), "path": result.get("path"),
                "description": result.get("description", ""),
                "description_source": result.get("source", "none"),
                "placeholder": result.get("placeholder", False)}
    # Fallback: pyautogui directly, description unavailable.
    try:
        import pyautogui  # type: ignore
    except Exception:  # noqa: BLE001
        return {"ok": False,
                "error": "pyautogui not installed — run pip install pyautogui",
                "path": None, "description": "",
                "description_source": "none", "placeholder": False}
    try:
        os.makedirs(_SCREENSHOT_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path = os.path.join(_SCREENSHOT_DIR, "shot_%s.png" % stamp)
        pyautogui.screenshot(path)
        log_action("gui_screenshot", {}, path)
        return {"ok": True, "path": path,
                "description": "screenshot taken; no perception module "
                               "available to describe it",
                "description_source": "none", "placeholder": False}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "screenshot failed: %s" % exc,
                "path": None, "description": "",
                "description_source": "none", "placeholder": False}


# ---------------------------------------------------------------------------
# Human mouse / keyboard — via control/human_input.py (v3b #24–32)
# ---------------------------------------------------------------------------

def click(x, y, target_width=20):
    """Human click: curved Bézier move, hover-pause, then press.
    Small targets get overshoot-and-correct."""
    hi = _human_input()
    if hi is None:
        return {"ok": False,
                "error": "human_input module unavailable"}
    result = hi.click_at(int(x), int(y), target_width=target_width)
    log_action("gui_click", {"x": int(x), "y": int(y)},
               "clicked (dry_run=%s)" % result.get("dry_run"))
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "click failed")}
    return {"ok": True, "x": int(x), "y": int(y),
            "dry_run": result.get("dry_run", False),
            "overshoot": result.get("overshoot", False),
            "verified": result.get("verified")}


def double_click(x, y, target_width=20):
    """Double-click with a variable 150–300 ms interval (v3b #28)."""
    hi = _human_input()
    if hi is None:
        return {"ok": False,
                "error": "human_input module unavailable"}
    result = hi.double_click_at(int(x), int(y),
                                target_width=target_width)
    log_action("gui_double_click", {"x": int(x), "y": int(y)},
               "double-clicked (interval=%s)" % result.get("interval"))
    if not result.get("ok"):
        return {"ok": False,
                "error": result.get("error", "double-click failed")}
    return {"ok": True, "x": int(x), "y": int(y),
            "interval": result.get("interval"),
            "dry_run": result.get("dry_run", False)}


def drag(x1, y1, x2, y2):
    """Arced drag with grab/release pauses + drop verification
    (v3b #28)."""
    hi = _human_input()
    if hi is None:
        return {"ok": False,
                "error": "human_input module unavailable"}
    result = hi.drag((int(x1), int(y1)), (int(x2), int(y2)))
    log_action("gui_drag", {"from": [int(x1), int(y1)],
                            "to": [int(x2), int(y2)]},
               "dragged (dry_run=%s)" % result.get("dry_run"))
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "drag failed")}
    return {"ok": True, "from": [int(x1), int(y1)],
            "to": [int(x2), int(y2)],
            "dry_run": result.get("dry_run", False),
            "verified": result.get("verified")}


def scroll(amount):
    """Scroll like a reader: uneven 2–5 line chunks with pauses
    (v3b #29). Negative = down, positive = up."""
    hi = _human_input()
    if hi is None:
        return {"ok": False,
                "error": "human_input module unavailable"}
    result = hi.scroll(int(amount))
    log_action("gui_scroll", {"amount": int(amount)},
               "scrolled (chunks=%s)" % result.get("chunks"))
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "scroll failed")}
    return {"ok": True, "amount": int(amount),
            "chunks": result.get("chunks"),
            "dry_run": result.get("dry_run", False)}


def type_text(text, human_mode=True, safe_text=True):
    """Type with a variable human rhythm (v3b #30).

    human_mode=False types steadily. safe_text MUST be False for
    passwords/codes/URLs — then no typo is ever injected (v3b #31).
    Text content is never logged (length only)."""
    hi = _human_input()
    if hi is None:
        return {"ok": False,
                "error": "human_input module unavailable"}
    result = hi.type_text(str(text), human_mode=human_mode,
                          safe_text=safe_text)
    log_action("gui_type", {"text": str(text)},
               "typed %d chars (typos=%s)" % (result.get("chars", 0),
                                              result.get("typos", 0)))
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "type failed")}
    return {"ok": True, "chars": result.get("chars", 0),
            "typos": result.get("typos", 0),
            "dry_run": result.get("dry_run", False)}


def hotkey(keys):
    """Press a key combination with natural key holds (v3b #32),
    e.g. 'ctrl+c' or 'alt+tab'. Named shortcuts ('address_bar',
    'find', 'close_tab', 'switch_window', 'show_desktop') also work."""
    hi = _human_input()
    if hi is None:
        return {"ok": False,
                "error": "human_input module unavailable"}
    name = str(keys or "").strip().lower()
    if name in hi.SHORTCUTS:
        result = hi.shortcut(name)
    else:
        parts = [p.strip().lower() for p in str(keys).split("+")
                 if p.strip()]
        if not parts:
            return {"ok": False, "error": "no keys given"}
        result = hi.press_hotkey(*parts)
    log_action("gui_hotkey", {"keys": str(keys)}, "pressed")
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "hotkey failed")}
    return {"ok": True, "keys": str(keys),
            "dry_run": result.get("dry_run", False)}


def run_program(name):
    """Run any program by name or path (detached). Denylist applies."""
    target = str(name or "").strip()
    if not target:
        return {"ok": False, "error": "no program given"}
    blocked, reason = is_blocked(target)
    if blocked:
        return {"ok": False, "error": reason}
    base = target.strip("\"'").rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    base = base[:-4] if base.lower().endswith(".exe") else base
    if base.lower() in _BLOCKED_BASENAMES:
        return {"ok": False,
                "error": "device-destruction program (%s) is blocked" % base}
    if _WINDOWS_DIR.search(target) and base.lower() in _BLOCKED_BASENAMES:
        return {"ok": False, "error": "device-destruction program is blocked"}
    try:
        if os.name == "nt":
            proc = subprocess.Popen(target, shell=True,
                                    stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        else:
            proc = subprocess.Popen([target], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        # PID is recorded so one-click Undo (#181) can terminate ONLY
        # this process — never a blanket taskkill by name.
        log_action("open_program", {"name": target},
                   "started (pid=%s)" % proc.pid)
        try:
            import undo as _undo  # type: ignore
            _undo.record_journal(
                action="program_opened", target=target,
                intent="opened program %s" % target,
                inverse={"kind": "close_pid", "pid": proc.pid},
                extra={"pid": proc.pid})
        except Exception:  # noqa: BLE001 — journaling never breaks work
            pass
        return {"ok": True, "started": target, "pid": proc.pid}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "could not start %s: %s" % (target, exc)}


def run_command(cmd, timeout=120, cwd=None, dry_run=False):
    """Run a shell command (generic run_command tool). Denylist applies.

    v3 #29 sandbox: runs in a TEMP working directory by default
    (``cwd`` overrides it), the command is LOGGED BEFORE it runs, and
    ``dry_run=True`` reports what would run without running it.
    Windows: via cmd. POSIX: via the shell. Timeout 120 s. Output
    truncated to 4000 chars.
    """
    text = str(cmd or "").strip()
    if not text:
        return {"ok": False, "error": "no command given"}
    blocked, reason = is_blocked(text)
    if blocked:
        log_action("run_command", {"cmd": text}, "BLOCKED: " + reason)
        return {"ok": False, "error": reason}
    # Log BEFORE running (v3 #29) — the record exists even if the
    # command hangs or crashes the process.
    log_action("run_command", {"cmd": text, "cwd": cwd or "<temp>",
                               "dry_run": bool(dry_run)},
               "about to run (timeout=%ss)" % timeout)
    if dry_run:
        return {"ok": True, "dry_run": True, "returncode": None,
                "stdout": "", "stderr": "",
                "would_run": text, "cwd": cwd or "<temp working dir>"}
    workdir = cwd
    _tmp = None
    if workdir is None:
        _tmp = tempfile.TemporaryDirectory(prefix="zaky_cmd_")
        workdir = _tmp.name
    try:
        proc = subprocess.run(text, shell=True, capture_output=True,
                              text=True, timeout=timeout, cwd=workdir)
        out = (proc.stdout or "") + (proc.stderr or "")
        result = {"ok": True, "returncode": proc.returncode,
                  "stdout": (proc.stdout or "")[:4000],
                  "stderr": (proc.stderr or "")[:4000],
                  "cwd": workdir}
        log_action("run_command", {"cmd": text},
                   "rc=%s %s" % (proc.returncode, out[:200].strip()))
        return result
    except subprocess.TimeoutExpired:
        log_action("run_command", {"cmd": text}, "timeout after 120s")
        return {"ok": False, "error": "command timed out after 120s"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "command failed: %s" % exc}
    finally:
        if _tmp is not None:
            try:
                _tmp.cleanup()
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    print("zaky_laptop: use control/zaky_control_cli.py or the brain tools.",
          file=sys.stderr)
    sys.exit(2)
