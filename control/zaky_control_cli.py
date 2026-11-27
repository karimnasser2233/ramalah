"""Ramalah control CLI — the dashboard's hands on the laptop + phone.

One JSON object on stdout per call; exit 0 on ok, 1 on error (still
JSON). Used by orb-ui/app/api/control/route.js (POST {action, ...}).

  python control/zaky_control_cli.py <action> [args...]

Actions: screenshot | run-program <name> | run-command <cmd...>
        | click <x> <y> | type <text> | hotkey <k1+k2+...>
        | phone-shell <cmd...> | phone-sms [count]
        | phone-notifications [count]

Laptop actions run through laptop-control/zaky_laptop.py (single
implementation shared with the brain tools). Phone actions run adb
shell via the receptionist's helpers (lazy import — this CLI never
imports zaky_brain, so it stays light for the dashboard). The same
device-destruction denylist applies here as in the brain tools.
Every action is logged to control/actions.log.
"""

import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.dirname(_HERE)
_LAPTOP_DIR = os.path.join(_JARVIS_ROOT, "laptop-control")
_CALLS_DIR = os.path.join(_JARVIS_ROOT, "calls")

for _p in (_LAPTOP_DIR, _CALLS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

ACTIONS = ("screenshot", "run-program", "run-command", "click", "type",
           "hotkey", "phone-shell", "phone-sms", "phone-notifications")


def _emit(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(code)


def _adb():
    """(adb_path, shell_fn) from the receptionist module, or (None, None)."""
    try:
        import zaky_receptionist as zr
        return zr._default_adb(), zr._adb_shell
    except Exception:  # noqa: BLE001 — receptionist module unavailable
        return None, None


def _phone_shell(cmd):
    import zaky_laptop as zl
    blocked, reason = zl.is_blocked(cmd)
    if blocked:
        zl.log_action("phone_shell", {"cmd": cmd}, "BLOCKED: " + reason)
        return {"ok": False, "error": reason}
    adb, shell = _adb()
    if adb is None:
        return {"ok": False, "error": "adb helpers unavailable"}
    out = shell(adb, cmd, timeout=30)
    if out is None:
        return {"ok": False, "error": "adb shell failed (phone not connected?)"}
    zl.log_action("phone_shell", {"cmd": cmd}, out[:200].strip())
    return {"ok": True, "output": out[:4000]}


def _phone_sms(count=5):
    import zaky_laptop as zl
    adb, shell = _adb()
    if adb is None:
        return {"ok": False, "error": "adb helpers unavailable"}
    try:
        count = max(1, min(20, int(count)))
    except (TypeError, ValueError):
        count = 5
    out = shell(adb, "content query --uri content://sms/inbox "
                     "--projection address --projection body "
                     "--projection date", timeout=20)
    if out is None:
        return {"ok": False, "error": "could not read SMS (phone not connected?)"}
    messages = []
    for line in (out or "").splitlines():
        m = re.search(r"address=([^,]+),\s*body=(.*?),\s*date=(\d+)", line)
        if m:
            messages.append({"from": m.group(1).strip(),
                             "body": m.group(2).strip()[:300],
                             "date": m.group(3)})
        if len(messages) >= count:
            break
    zl.log_action("phone_sms", {"count": count},
                  "%d messages read" % len(messages))
    return {"ok": True, "messages": messages}


def _phone_notifications(count=5):
    import zaky_laptop as zl
    adb, shell = _adb()
    if adb is None:
        return {"ok": False, "error": "adb helpers unavailable"}
    try:
        count = max(1, min(20, int(count)))
    except (TypeError, ValueError):
        count = 5
    out = shell(adb, "dumpsys notification", timeout=20)
    if out is None:
        return {"ok": False,
                "error": "could not read notifications (phone not connected?)"}
    notes = []
    pkg = "?"
    for line in (out or "").splitlines():
        line = line.strip()
        m = re.match(r"NotificationRecord\(.*?pkg=([A-Za-z0-9._]+)", line)
        if m:
            pkg = m.group(1)
            continue
        m = re.match(r"android\.title=String \((.*)\)", line)
        title = m.group(1) if m else ""
        m = re.match(r"android\.text=String \((.*)\)", line)
        text = m.group(1) if m else ""
        if title or text:
            notes.append({"app": pkg, "title": title[:200],
                          "text": text[:300]})
        if len(notes) >= count:
            break
    zl.log_action("phone_notifications", {"count": count},
                  "%d notifications read" % len(notes))
    return {"ok": True, "notifications": notes}


def main(argv):
    if len(argv) < 2 or argv[1] not in ACTIONS:
        _emit({"ok": False,
               "error": "usage: zaky_control_cli.py <%s> [args...]"
                        % "|".join(ACTIONS)}, 1)
    action = argv[1]
    args = argv[2:]
    try:
        import zaky_laptop as zl
    except Exception as exc:  # noqa: BLE001
        _emit({"ok": False, "error": "laptop module unavailable: %s" % exc}, 1)
    if action == "screenshot":
        res = zl.screenshot()
    elif action == "run-program":
        res = zl.run_program(" ".join(args))
    elif action == "run-command":
        res = zl.run_command(" ".join(args))
    elif action == "click":
        if len(args) < 2:
            _emit({"ok": False, "error": "click needs <x> <y>"}, 1)
        try:
            res = zl.click(int(args[0]), int(args[1]))
        except ValueError:
            _emit({"ok": False, "error": "click needs integer <x> <y>"}, 1)
    elif action == "type":
        res = zl.type_text(" ".join(args))
    elif action == "hotkey":
        res = zl.hotkey(" ".join(args))
    elif action == "phone-shell":
        res = _phone_shell(" ".join(args))
    elif action == "phone-sms":
        res = _phone_sms(args[0] if args else 5)
    elif action == "phone-notifications":
        res = _phone_notifications(args[0] if args else 5)
    else:  # pragma: no cover — guarded by the allowlist above
        res = {"ok": False, "error": "unknown action"}
    _emit(res, 0 if res.get("ok") else 1)


if __name__ == "__main__":
    main(sys.argv)
