"""Ramalah full device control — laptop GUI + shell + phone (ADB).

Part of the Ramalah v2 package (jarvis-setup-all/control/). Imported by the
brain (calls/zaky_brain.py) as plain functions; also runnable as a CLI:

    python zaky_control.py --action gui_click --x 500 --y 300
    python zaky_control.py --action gui_type --text "hello"
    python zaky_control.py --action gui_hotkey --keys "ctrl,c"
    python zaky_control.py --action gui_screenshot
    python zaky_control.py --action run_command --cmd "dir"
    python zaky_control.py --action open_program --program notepad
    python zaky_control.py --action phone_shell --cmd "dumpsys battery"
    python zaky_control.py --action phone_sms --limit 10
    python zaky_control.py --action phone_notifications --limit 10

Environment: Karim's laptop runs Windows 11, Python 3.12 venv at
jarvis/.venv, ADB at C:\\platform-tools\\adb.exe, phone = Nothing
Phone (1). On any other OS the same code falls back to "adb" on PATH
and to PATH lookup for programs.

Safety — pyautogui FAILSAFE stays ON (default True, set explicitly
below): moving the mouse hard into the top-left corner of the screen
aborts any in-flight pyautogui action. That is the emergency stop for
GUI control; do not turn it off.

Safety — destruction denylist: run_command() and phone_shell() REFUSE
(and never run) only the irreversible device-destruction patterns in
_is_denied() — format commands, diskpart+clean, deleting C:\\Windows,
and uninstalling Microsoft/Windows system packages via wmic/dism.
Everything else is allowed: Karim explicitly removed the banking-app
refusal and wants full control, so there is no other blocklist here.
Matching is case-insensitive, on the whitespace-normalized command.

Logging: every action (success, refusal, or failure) appends ONE JSON
line to control/actions.log (timestamp ISO, action, args summarized
WITHOUT any password/key-looking values, ok true/false). A logging
failure never crashes the action.

Style: stdlib only + pyautogui (lazy import, graceful failure if
missing). No function here ever raises — failures come back as short
plain Arabic+English message strings. No secrets, no keys, no
payments, no network calls except adb/local. No fake values.
"""

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
_LOG_PATH = os.path.join(_HERE, "actions.log")
_SHOTS_DIR = os.path.join(_HERE, "shots")

_MAX_OUT = 2000       # cap on any command/tool output returned
_MAX_SMS_SNIPPET = 200  # max chars of one SMS body shown
_MAX_TITLE = 100      # max chars of one notification title shown

# ---------------------------------------------------------------------------
# Logging (never crashes the action)
# ---------------------------------------------------------------------------

_SENSITIVE_KEYS = ("password", "passwd", "pwd", "secret", "token",
                   "api_key", "apikey", "auth", "credential", "private_key")
_CRED_RE = re.compile(
    r"(password|passwd|pwd|token|api[-_]?key|secret)\s*[:=]\s*\S+",
    re.I)


def _summarize_args(args):
    """Summarize args for the log: truncate, redact credential-looking
    values. gui_type text is logged by length only — typed text may be
    a password, so its content never reaches the log."""
    out = {}
    for key, value in (args or {}).items():
        k = str(key)
        if k.lower() in _SENSITIVE_KEYS:
            out[k] = "<redacted>"
            continue
        if k == "text":
            # Typed text may contain a password — length only.
            out[k] = "<%d chars>" % len(str(value or ""))
            continue
        if isinstance(value, str):
            value = _CRED_RE.sub(r"\1=<redacted>", value)
            out[k] = value[:120]
        elif isinstance(value, (list, tuple)):
            out[k] = [str(v)[:40] for v in value][:10]
        else:
            out[k] = value
    return out


def _log(action, args, ok):
    """Append one JSON line to control/actions.log. Never raises."""
    try:
        os.makedirs(_HERE, exist_ok=True)
        entry = {
            "timestamp": datetime.datetime.now(
                datetime.timezone.utc).isoformat(),
            "action": action,
            "args": _summarize_args(args),
            "ok": bool(ok),
        }
        with open(_LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — logging must never crash an action
        pass


# ---------------------------------------------------------------------------
# Destruction denylist (run_command + phone_shell share it)
# ---------------------------------------------------------------------------

def _normalize(cmd):
    """Lowercase + collapse whitespace, for case-insensitive matching."""
    return re.sub(r"\s+", " ", str(cmd or "").strip().lower())


def _denied_reason(cmd):
    """Return a short refusal reason if cmd matches a destruction
    pattern, else None. Only the patterns below are refused."""
    n = _normalize(cmd)
    # 1. format commands, e.g. "format C:" / "format C: /fs:ntfs"
    if re.search(r"\bformat\s+[a-z]:", n) or \
            re.search(r"\bformat\s+/fs:", n) or \
            re.search(r"\bmkfs\b", n):
        return "format commands are refused"
    # 2. diskpart with clean (wipes a whole disk)
    if "diskpart" in n and re.search(r"\bclean\b", n):
        return "diskpart clean is refused"
    # 3. deleting C:\Windows (rm / rd / del / Remove-Item / erase)
    if re.search(
            r"\b(rm|rd|del|erase|rmdir|remove-item)\b"
            r"[^&|;]*c:[/\\]windows\b", n):
        return "deleting C:\\Windows is refused"
    # 4. uninstalling Microsoft/Windows system packages via wmic/dism
    if "uninstall" in n and ("wmic" in n or "dism" in n) and \
            ("microsoft" in n or "windows" in n):
        return "uninstalling Microsoft/Windows system packages is refused"
    if "dism" in n and "remove-package" in n and \
            ("microsoft" in n or "windows" in n):
        return "removing Microsoft/Windows system packages is refused"
    # --- Android-side destruction (phone_shell only in practice, but the
    # same check runs for both so a destructive string is refused
    # wherever it appears) ---
    if re.search(r"\brm\s+(-[a-z]*r[a-z]*\s+|--recursive\s+)"
                 r"/?(system|data|vendor|boot|product)?\s*$", n) or \
            re.search(r"\brm\s+-[a-z]*rf[a-z]*\s+/(system|data|vendor|"
                      r"boot|product|)\s*($|[;&])", n):
        return "recursive delete of Android system paths is refused"
    if re.search(r"\brm\s+-[a-z]*rf[a-z]*\s+/\s*($|[;&])", n):
        return "recursive delete of / is refused"
    if re.search(r"\bdd\b.*\bof=/dev/block\b", n):
        return "writing raw disk blocks is refused"
    return None


# ---------------------------------------------------------------------------
# pyautogui (lazy import, graceful failure if missing)
# ---------------------------------------------------------------------------

def _human_input():
    """Lazy import of control/human_input.py (or None). Never raises."""
    try:
        import human_input  # type: ignore
        return human_input
    except Exception:  # noqa: BLE001
        return None


def _pyautogui():
    """Import pyautogui lazily; return None (not raise) if missing.

    FAILSAFE stays True (the default): shoving the mouse into the
    top-left corner aborts pyautogui. Documented here so nobody
    "fixes" it to False.
    """
    try:
        import pyautogui
    except Exception:  # noqa: BLE001 — pyautogui not installed
        return None
    pyautogui.FAILSAFE = True
    return pyautogui


def _cap(text):
    return str(text or "")[:_MAX_OUT]


# ---------------------------------------------------------------------------
# Laptop GUI control
# ---------------------------------------------------------------------------

def gui_click(x, y, target_width=20):
    """Human click: curved Bézier move, hover-pause, then press
    (v3b #24–27). Small targets get overshoot-and-correct."""
    try:
        x, y = int(x), int(y)
    except (TypeError, ValueError):
        _log("gui_click", {"x": x, "y": y}, False)
        return "cannot click — x and y must be numbers"
    hi = _human_input()
    if hi is None:
        _log("gui_click", {"x": x, "y": y}, False)
        return "click unavailable (human_input module not found)"
    result = hi.click_at(x, y, target_width=target_width)
    _log("gui_click", {"x": x, "y": y}, bool(result.get("ok")))
    if not result.get("ok"):
        return "click failed (%s)" % result.get("error", "unknown")
    return "clicked (%d, %d) — تم النقر" % (x, y)


def gui_double_click(x, y, target_width=20):
    """Double-click with a variable 150–300 ms interval (v3b #28)."""
    try:
        x, y = int(x), int(y)
    except (TypeError, ValueError):
        _log("gui_double_click", {"x": x, "y": y}, False)
        return "cannot double-click — x and y must be numbers"
    hi = _human_input()
    if hi is None:
        _log("gui_double_click", {"x": x, "y": y}, False)
        return "double-click unavailable (human_input module not found)"
    result = hi.double_click_at(x, y, target_width=target_width)
    _log("gui_double_click", {"x": x, "y": y}, bool(result.get("ok")))
    if not result.get("ok"):
        return "double-click failed (%s)" % result.get("error", "unknown")
    return "double-clicked (%d, %d) — تم النقر المزدوج" % (x, y)


def gui_drag(x1, y1, x2, y2):
    """Arced drag with grab/release pauses + drop verification
    (v3b #28)."""
    try:
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
    except (TypeError, ValueError):
        _log("gui_drag", {"from": (x1, y1), "to": (x2, y2)}, False)
        return "cannot drag — coordinates must be numbers"
    hi = _human_input()
    if hi is None:
        _log("gui_drag", {"from": (x1, y1), "to": (x2, y2)}, False)
        return "drag unavailable (human_input module not found)"
    result = hi.drag((x1, y1), (x2, y2))
    _log("gui_drag", {"from": (x1, y1), "to": (x2, y2)},
         bool(result.get("ok")))
    if not result.get("ok"):
        return "drag failed (%s)" % result.get("error", "unknown")
    return "dragged (%d, %d) -> (%d, %d) — تم السحب" % (x1, y1, x2, y2)


def gui_scroll(amount):
    """Scroll like a reader: uneven 2–5 line chunks with pauses
    (v3b #29). Negative = down, positive = up."""
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        _log("gui_scroll", {"amount": amount}, False)
        return "cannot scroll — amount must be a number"
    hi = _human_input()
    if hi is None:
        _log("gui_scroll", {"amount": amount}, False)
        return "scroll unavailable (human_input module not found)"
    result = hi.scroll(amount)
    _log("gui_scroll", {"amount": amount}, bool(result.get("ok")))
    if not result.get("ok"):
        return "scroll failed (%s)" % result.get("error", "unknown")
    return "scrolled %d lines — تم التمرير" % amount


def gui_type(text, human_mode=True, safe_text=True):
    """Type with a variable human rhythm (v3b #30).

    safe_text MUST be False for passwords/codes/URLs — then no typo
    is ever injected (v3b #31). Typed content is never logged."""
    text = str(text or "")
    if not text:
        _log("gui_type", {"text": text}, False)
        return "cannot type — empty text"
    hi = _human_input()
    if hi is None:
        _log("gui_type", {"text": text}, False)
        return "typing unavailable (human_input module not found)"
    result = hi.type_text(text, human_mode=human_mode,
                          safe_text=safe_text)
    _log("gui_type", {"text": text}, bool(result.get("ok")))
    if not result.get("ok"):
        return "typing failed (%s)" % result.get("error", "unknown")
    return "typed %d characters — تمت الكتابة" % len(text)


def gui_hotkey(*keys):
    """Press a hotkey with natural key holds (v3b #32), e.g.
    gui_hotkey("ctrl", "c"). Named shortcuts ("address_bar", "find",
    "close_tab", "switch_window", "show_desktop") also work."""
    keys = [str(k).strip().lower() for k in keys
            if str(k or "").strip()]
    if not keys:
        _log("gui_hotkey", {"keys": keys}, False)
        return "cannot press hotkey — no keys given"
    hi = _human_input()
    if hi is None:
        _log("gui_hotkey", {"keys": keys}, False)
        return "hotkey unavailable (human_input module not found)"
    joined = "+".join(keys)
    if joined in hi.SHORTCUTS:
        result = hi.shortcut(joined)
    else:
        result = hi.press_hotkey(*keys)
    _log("gui_hotkey", {"keys": keys}, bool(result.get("ok")))
    if not result.get("ok"):
        return "hotkey failed (%s)" % result.get("error", "unknown")
    return "pressed %s" % "+".join(keys)


def gui_screenshot_info(path=None):
    """Screenshot returning BOTH path AND description (v3b #1 fix):
    {"ok", "path", "description", "source", "placeholder"}."""
    try:
        import perception  # type: ignore
    except Exception:  # noqa: BLE001
        perception = None
    if perception is not None:
        if path:
            out_path = str(path)
            parent = os.path.dirname(os.path.abspath(out_path))
            os.makedirs(parent, exist_ok=True)
        else:
            os.makedirs(_SHOTS_DIR, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            out_path = os.path.join(_SHOTS_DIR, "shot_%s.png" % stamp)
        result = perception.screenshot_with_description(out_path)
        _log("gui_screenshot", {"path": out_path},
             bool(result.get("ok")))
        return result
    # Fallback: pyautogui directly, description unavailable.
    pg = _pyautogui()
    if pg is None:
        _log("gui_screenshot", {"path": path}, False)
        return {"ok": False, "path": None, "description": "",
                "source": "none", "placeholder": False,
                "error": "screenshot unavailable (pyautogui not installed)"}
    try:
        if path:
            out_path = str(path)
            parent = os.path.dirname(os.path.abspath(out_path))
            os.makedirs(parent, exist_ok=True)
        else:
            os.makedirs(_SHOTS_DIR, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            out_path = os.path.join(
                _SHOTS_DIR, "shot_%s.png" % stamp)
        pg.screenshot(out_path)
    except Exception as exc:  # noqa: BLE001 — never crash the brain
        _log("gui_screenshot", {"path": path}, False)
        return {"ok": False, "path": None, "description": "",
                "source": "none", "placeholder": False,
                "error": "screenshot failed (%s)" % exc}
    _log("gui_screenshot", {"path": out_path}, True)
    return {"ok": True, "path": out_path,
            "description": "screenshot taken; no perception module "
                           "available to describe it",
            "source": "none", "placeholder": False}


def gui_screenshot(path=None):
    """Screenshot. Returns a short string with BOTH the file path AND
    a description of what is on screen (v3b #1 fix for the old
    'path only' return). Callers needing the structured form should
    use gui_screenshot_info()."""
    info = gui_screenshot_info(path)
    if not info.get("ok"):
        return "screenshot failed (%s)" % info.get(
            "error", "unknown error")
    desc = (info.get("description") or "").strip()
    if desc:
        return "screenshot saved to %s\n%s" % (info["path"], desc)
    return "screenshot saved to %s" % info["path"]


# ---------------------------------------------------------------------------
# Laptop shell + programs
# ---------------------------------------------------------------------------

def run_command(cmd, timeout=30, cwd=None, dry_run=False):
    """Run a shell command; return stdout+stderr (capped at 2000 chars)
    plus the exit code. Refused destruction patterns are never run.

    v3 #29 sandbox: runs in a TEMP working directory by default
    (``cwd`` overrides it), the command is LOGGED BEFORE it runs, and
    ``dry_run=True`` reports what would run without running it."""
    cmd = str(cmd or "").strip()
    if not cmd:
        _log("run_command", {"cmd": cmd}, False)
        return "cannot run — empty command"
    reason = _denied_reason(cmd)
    if reason:
        _log("run_command", {"cmd": cmd}, False)
        return "refused: %s" % reason
    # Log BEFORE running (v3 #29) — the record exists even if the
    # command hangs or crashes the process.
    _log("run_command", {"cmd": cmd, "cwd": cwd or "<temp>",
                         "dry_run": bool(dry_run)}, True)
    if dry_run:
        return ("dry-run — would run in %s (not executed):\n%s"
                % (cwd or "<temp working dir>", cmd))
    workdir = cwd
    _tmp = None
    if workdir is None:
        _tmp = tempfile.TemporaryDirectory(prefix="zaky_cmd_")
        workdir = _tmp.name
    try:
        proc = subprocess.run(cmd, shell=True, capture_output=True,
                              text=True, timeout=timeout, cwd=workdir)
    except subprocess.TimeoutExpired:
        _log("run_command", {"cmd": cmd}, False)
        return "command timed out after %s seconds" % timeout
    except Exception as exc:  # noqa: BLE001 — never crash the brain
        _log("run_command", {"cmd": cmd}, False)
        return "command failed (%s)" % exc
    finally:
        if _tmp is not None:
            try:
                _tmp.cleanup()
            except Exception:  # noqa: BLE001
                pass
    combined = ((proc.stdout or "") + (proc.stderr or "")).strip()
    _log("run_command", {"cmd": cmd}, proc.returncode == 0)
    return "exit %d\n%s" % (proc.returncode, _cap(combined))


_COMMON_PROGRAMS = {
    "notepad": "notepad.exe",
    "calc": "calc.exe",
    "calculator": "calc.exe",
    "chrome": "chrome.exe",
    "code": "code.exe",
    "vscode": "code.exe",
    "explorer": "explorer.exe",
}


def open_program(name):
    """Start a program by common name (notepad, calc, chrome, code,
    explorer) or full path. Windows: Start-Process via powershell,
    detached. Other OS: PATH lookup, detached."""
    name = str(name or "").strip()
    if not name:
        _log("open_program", {"program": name}, False)
        return "cannot open — no program name given"
    target = _COMMON_PROGRAMS.get(name.lower(), name)
    try:
        if os.name == "nt":
            flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                     | getattr(subprocess, "DETACHED_PROCESS", 0))
            subprocess.Popen(
                ["powershell", "-NoProfile", "-Command",
                 "Start-Process", "-FilePath", target],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=flags)
        else:
            resolved = target
            if not os.path.isfile(resolved):
                found = shutil.which(resolved)
                if found:
                    resolved = found
            subprocess.Popen(
                [resolved], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
    except FileNotFoundError:
        _log("open_program", {"program": name}, False)
        return "could not open %s (not found)" % name
    except Exception as exc:  # noqa: BLE001 — never crash the brain
        _log("open_program", {"program": name}, False)
        return "could not open %s (%s)" % (name, exc)
    _log("open_program", {"program": name}, True)
    return "opened %s — تم الفتح" % name


# ---------------------------------------------------------------------------
# Phone (ADB) — Nothing Phone (1)
# ---------------------------------------------------------------------------

def _adb_path():
    """ADB binary: C:\\platform-tools\\adb.exe on Windows, else 'adb'."""
    if os.name == "nt":
        return r"C:\platform-tools\adb.exe"
    return "adb"


def _run_adb(argv, timeout=30):
    """Run adb with argv; return (ok, stdout, error-short). Never raises."""
    try:
        proc = subprocess.run([_adb_path()] + list(argv),
                              capture_output=True, text=True,
                              timeout=timeout)
    except FileNotFoundError:
        return (False, "", "adb not found")
    except subprocess.TimeoutExpired:
        return (False, "", "adb timed out")
    except Exception as exc:  # noqa: BLE001 — never crash the brain
        return (False, "", str(exc))
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "adb error").strip()
        return (False, proc.stdout or "",
                err.splitlines()[0] if err else "adb error")
    return (True, proc.stdout or "", "")


def phone_shell(cmd):
    """Run an adb shell command on the connected phone. Output capped
    at 2000 chars. The same destruction denylist applies to the shell
    string — refused commands are never sent to the phone."""
    cmd = str(cmd or "").strip()
    if not cmd:
        _log("phone_shell", {"cmd": cmd}, False)
        return "cannot run — empty command"
    reason = _denied_reason(cmd)
    if reason:
        _log("phone_shell", {"cmd": cmd}, False)
        return "refused: %s" % reason
    ok, out, err = _run_adb(["shell", cmd])
    if not ok:
        _log("phone_shell", {"cmd": cmd}, False)
        return "phone shell unavailable (%s)" % err
    _log("phone_shell", {"cmd": cmd}, True)
    return _cap(out.strip()) or "(no output)"


def phone_sms_read(limit=10):
    """Read the phone SMS inbox via adb content query. Returns
    'from | date | snippet' lines, bodies truncated to ~200 chars each.
    If the query fails (permissions), returns 'unavailable' — never
    crashes, never dumps full message bodies."""
    try:
        limit = max(1, min(50, int(limit or 10)))
    except (TypeError, ValueError):
        limit = 10
    ok, out, err = _run_adb([
        "shell", "content", "query",
        "--uri", "content://sms/inbox",
        "--projection", "address:body:date",
        "--sort", "date DESC"])
    if not ok or not (out or "").strip():
        _log("phone_sms", {"limit": limit}, False)
        return "SMS unavailable (%s)" % (err or "no SMS returned")
    lines = []
    for raw in out.splitlines():
        if len(lines) >= limit:
            break
        m_addr = re.search(r"address=([^,]*?)(?:, body=|, date=|$)",
                           raw)
        m_body = re.search(r"body=(.*?)(?:, date=|$)", raw)
        m_date = re.search(r"date=(\d+)", raw)
        if m_addr is None and m_body is None:
            continue
        address = (m_addr.group(1).strip() if m_addr else "?") or "?"
        body = (m_body.group(1).strip() if m_body else "")
        body = re.sub(r"\s+", " ", body)[:_MAX_SMS_SNIPPET]
        when = "?"
        if m_date:
            try:
                when = datetime.datetime.fromtimestamp(
                    int(m_date.group(1)) / 1000).strftime(
                        "%Y-%m-%d %H:%M")
            except (ValueError, OSError, OverflowError):
                when = "?"
        lines.append("%s | %s | %s" % (address, when, body))
    if not lines:
        _log("phone_sms", {"limit": limit}, False)
        return "SMS unavailable (could not parse inbox)"
    _log("phone_sms", {"limit": limit}, True)
    return _cap("\n".join(lines))


def phone_notifications_read(limit=10, package=None):
    """Most recent phone notifications via `adb shell dumpsys
    notification`, best-effort parse of titles/packages. Returns short
    'package | title' lines, or 'unavailable' — never crashes."""
    try:
        limit = max(1, min(50, int(limit or 10)))
    except (TypeError, ValueError):
        limit = 10
    ok, out, err = _run_adb(["shell", "dumpsys", "notification"])
    if not ok or not (out or "").strip():
        _log("phone_notifications", {"limit": limit,
                                     "package": package}, False)
        return "notifications unavailable (%s)" % (err or "no data")
    records = []
    current = None
    for raw in out.splitlines():
        line = raw.strip()
        m_pkg = re.search(r"\bpkg=([A-Za-z0-9._]+)", line)
        if m_pkg:
            current = {"package": m_pkg.group(1), "title": ""}
            records.append(current)
            continue
        m_title = re.search(r"android\.title=(.+)$", line)
        if m_title and current is not None and not current["title"]:
            title = re.sub(r"\s+", " ", m_title.group(1)).strip()
            current["title"] = title[:_MAX_TITLE]
    if package:
        records = [r for r in records
                   if r["package"] == str(package).strip()]
    lines = []
    for rec in records[:limit]:
        lines.append("%s | %s" % (
            rec["package"], rec["title"] or "(no title)"))
    if not lines:
        _log("phone_notifications", {"limit": limit,
                                     "package": package}, False)
        return "notifications unavailable (could not parse any)"
    _log("phone_notifications", {"limit": limit,
                                 "package": package}, True)
    return _cap("\n".join(lines))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

_ACTIONS = ("gui_click", "gui_double_click", "gui_drag", "gui_scroll",
            "gui_type", "gui_hotkey", "gui_screenshot",
            "run_command", "open_program", "phone_shell",
            "phone_sms", "phone_sms_read",
            "phone_notifications", "phone_notifications_read")


def _is_failure(result):
    """CLI exit code: 1 for refusal / unavailable / failure strings,
    and for run_command with a non-zero exit code."""
    text = str(result or "").strip().lower()
    if text.startswith(("refused:", "unavailable", "cannot ",
                        "could not ", "failed", "command failed",
                        "command timed out", "click failed",
                        "typing failed", "hotkey failed",
                        "screenshot failed", "sms unavailable",
                        "notifications unavailable",
                        "phone shell unavailable")):
        return True
    m = re.match(r"exit (\d+)", text)
    if m and int(m.group(1)) != 0:
        return True
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Ramalah device control — laptop GUI/shell + phone (ADB).")
    parser.add_argument("--action", required=True, choices=_ACTIONS,
                        help="action to run")
    parser.add_argument("--x", type=int, default=None,
                        help="x coordinate (gui_click)")
    parser.add_argument("--y", type=int, default=None,
                        help="y coordinate (gui_click)")
    parser.add_argument("--text", default=None,
                        help="text to type (gui_type)")
    parser.add_argument("--keys", default=None,
                        help='hotkey keys, comma-separated, e.g. "ctrl,c"')
    parser.add_argument("--cmd", default=None,
                        help="shell command (run_command / phone_shell)")
    parser.add_argument("--program", default=None,
                        help="program name or path (open_program)")
    parser.add_argument("--package", default=None,
                        help="Android package filter (phone_notifications)")
    parser.add_argument("--path", default=None,
                        help="screenshot output path (gui_screenshot)")
    parser.add_argument("--x2", type=int, default=None,
                        help="end x (gui_drag)")
    parser.add_argument("--y2", type=int, default=None,
                        help="end y (gui_drag)")
    parser.add_argument("--amount", type=int, default=None,
                        help="scroll amount, lines (gui_scroll)")
    parser.add_argument("--dry-run", action="store_true",
                        help="report what would run (run_command)")
    parser.add_argument("--limit", type=int, default=10,
                        help="max items (phone_sms / phone_notifications)")
    args = parser.parse_args(argv)

    if args.action == "gui_click":
        if args.x is None or args.y is None:
            print("cannot click — --x and --y are required")
            return 1
        result = gui_click(args.x, args.y)
    elif args.action == "gui_double_click":
        if args.x is None or args.y is None:
            print("cannot double-click — --x and --y are required")
            return 1
        result = gui_double_click(args.x, args.y)
    elif args.action == "gui_drag":
        if None in (args.x, args.y, args.x2, args.y2):
            print("cannot drag — --x --y --x2 --y2 are required")
            return 1
        result = gui_drag(args.x, args.y, args.x2, args.y2)
    elif args.action == "gui_scroll":
        if args.amount is None:
            print("cannot scroll — --amount is required")
            return 1
        result = gui_scroll(args.amount)
    elif args.action == "gui_type":
        result = gui_type(args.text or "")
    elif args.action == "gui_hotkey":
        keys = [k.strip() for k in (args.keys or "").split(",")
                if k.strip()]
        result = gui_hotkey(*keys)
    elif args.action == "gui_screenshot":
        result = gui_screenshot(args.path)
    elif args.action == "run_command":
        result = run_command(args.cmd or "", dry_run=args.dry_run)
    elif args.action == "open_program":
        result = open_program(args.program or "")
    elif args.action == "phone_shell":
        result = phone_shell(args.cmd or "")
    elif args.action in ("phone_sms", "phone_sms_read"):
        result = phone_sms_read(args.limit)
    elif args.action in ("phone_notifications", "phone_notifications_read"):
        result = phone_notifications_read(args.limit, args.package)
    else:  # argparse choices guard this, but never crash
        print("unknown action: %s" % args.action)
        return 1
    print(result)
    return 1 if _is_failure(result) else 0


if __name__ == "__main__":
    sys.exit(main())
