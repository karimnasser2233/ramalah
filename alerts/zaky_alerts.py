#!/usr/bin/env python3
"""zaky_alerts.py — Ramalah Proactive Alerts (feature 4).

Watches Karim's laptop + phone and proactively tells him when something
needs attention, via an instant Telegram message + a spoken announcement
on the laptop speakers.

    python zaky_alerts.py              # loop forever, check every 5 min
    python zaky_alerts.py --once       # one check cycle, then exit
    python zaky_alerts.py --interval 60  # check every 60 s (testing)

IMPORTANT — no true phone calls: Ramalah has NO phone number of his own,
so he cannot place a real phone call. A paid number (e.g. Twilio) would
be needed for that, and Karim's rule is no payments, ever. Alerts
therefore go out as an instant Telegram message + a spoken announcement
on the laptop speakers — the fastest free channels available.

Triggers (all local / free, NEVER crash, NEVER false-alert):
  a. phone battery <= 20% while NOT charging (adb dumpsys battery)
  b. missed call on the phone, newer than the last check
     (adb content query on the call log, dumpsys telecom as fallback)
  c. brain server down — 2 failed checks in a row (127.0.0.1:8000)
  d. orb down — 2 failed checks in a row (localhost:3000)

Self-heal (added with the v2 self-improvement piece): when a
component hits 2 failed checks, the watcher restarts it once by
spawning its .bat (brain/zaky-brain.bat, orb-ui/zaky-orb.bat),
rate-limited to at most one restart attempt per component per
10 minutes. If the component is STILL down after 2 restarts, the
watcher rolls back to the last-good version (versions/rollback.py
last-good) and alerts "restored from last-good version". The restart
counter resets as soon as the component comes back up.

Dedup: alerts/state.json holds last-alert timestamps per trigger
(min 30 minutes between repeats of the same trigger) plus the
down-streak counters and the newest missed-call timestamp seen.
If adb / the phone / a parser fails, that check is SKIPPED SILENTLY —
an unparseable source never produces an alert.

Free / local only. Stdlib only. No payments, no new accounts.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9 — not expected on the laptop
    ZoneInfo = None  # type: ignore

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent
sys.path.insert(0, str(_JARVIS_ROOT / "brain"))

try:
    from zaky_notify import send_telegram, speak  # noqa: E402
except Exception:  # noqa: BLE001 — notify must never kill the watcher
    def send_telegram(text: str) -> bool:  # type: ignore
        print("[alerts] WARNING: zaky_notify unavailable — Telegram skipped.",
              file=sys.stderr)
        return False

    def speak(text: str) -> bool:  # type: ignore
        print("[alerts] WARNING: zaky_notify unavailable — speech skipped.",
              file=sys.stderr)
        return False

STATE_PATH = _HERE / "state.json"
CHECK_INTERVAL_S = 300          # 5 minutes between checks
MIN_REPEAT_S = 30 * 60          # min 30 min between repeats, same trigger
BATTERY_LOW_PCT = 20
DOWN_STREAK_TO_ALERT = 2        # alert only after 2 failed checks in a row
BRAIN_URL = "http://127.0.0.1:8000/"
ORB_URL = "http://localhost:3000/"
BRAIN_BAT = _JARVIS_ROOT / "brain" / "zaky-brain.bat"
ORB_BAT = _JARVIS_ROOT / "orb-ui" / "zaky-orb.bat"
ROLLBACK_SCRIPT = _JARVIS_ROOT / "versions" / "rollback.py"
RESTART_MIN_INTERVAL_S = 10 * 60  # min 10 min between restarts, same component
MAX_RESTARTS_BEFORE_ROLLBACK = 2  # still down after 2 restarts -> rollback
ADB_WINDOWS = r"C:\platform-tools\adb.exe"
CAIRO_TZ = "Africa/Cairo"

_BATTERY_STATUS = {1: "unknown", 2: "charging", 3: "discharging",
                   4: "not charging", 5: "full"}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _now_cairo() -> datetime:
    try:
        if ZoneInfo is not None:
            return datetime.now(ZoneInfo(CAIRO_TZ))
    except Exception:
        pass
    return datetime.now()


def _stamp() -> str:
    return _now_cairo().strftime("%H:%M")


def _adb_path() -> str | None:
    if Path(ADB_WINDOWS).exists():
        return ADB_WINDOWS
    return shutil.which("adb")


def _adb_shell(adb: str, *args: str, timeout: int = 15) -> str | None:
    """Run `adb shell ...`, return stdout text, or None on any failure."""
    try:
        proc = subprocess.run([adb, "shell", *args],
                              capture_output=True, timeout=timeout)
        if proc.returncode != 0:
            return None
        return proc.stdout.decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None


def _http_up(url: str, timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except (urllib.error.URLError, OSError, ValueError):
        return False


# ---------------------------------------------------------------------------
# State (alerts/state.json) — created if missing, never crashes on corrupt
# ---------------------------------------------------------------------------
def load_state() -> dict:
    default = {"last_alert": {}, "brain_down_streak": 0,
               "orb_down_streak": 0, "last_missed_call_ts": 0,
               "brain_restarts": 0, "orb_restarts": 0,
               "brain_last_restart": "", "orb_last_restart": ""}
    try:
        if STATE_PATH.is_file():
            data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                default.update(data)
    except (OSError, ValueError) as exc:
        print(f"[alerts] state file unreadable ({exc}); starting fresh.",
              file=sys.stderr)
    return default


def save_state(state: dict) -> None:
    try:
        tmp = STATE_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(STATE_PATH)
    except OSError as exc:
        print(f"[alerts] could not save state: {exc}", file=sys.stderr)


def _throttled(state: dict, key: str) -> bool:
    """True when `key` alerted less than MIN_REPEAT_S ago."""
    last = (state.get("last_alert") or {}).get(key)
    if not last:
        return False
    try:
        prev = datetime.fromisoformat(last)
    except ValueError:
        return False
    now = _now_cairo()
    try:
        return (now - prev).total_seconds() < MIN_REPEAT_S
    except TypeError:  # naive vs aware mix — treat as not throttled
        return False


def _fire(state: dict, key: str, message: str) -> None:
    """Send one alert (Telegram + spoken), record it in state."""
    print(f"[alerts] {message}")
    send_telegram(message)
    speak(message)
    state.setdefault("last_alert", {})[key] = _now_cairo().isoformat()


# ---------------------------------------------------------------------------
# Trigger checks — each returns nothing; all failures skip silently
# ---------------------------------------------------------------------------
def check_battery(state: dict, adb: str | None) -> None:
    """a. Phone battery <= 20% while NOT charging."""
    if not adb:
        return  # no adb / phone — skip silently
    out = _adb_shell(adb, "dumpsys", "battery")
    if not out:
        return
    level, status_code = None, None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("level:"):
            try:
                level = int(line.split(":", 1)[1].strip())
            except ValueError:
                pass
        elif line.startswith("status:"):
            try:
                status_code = int(line.split(":", 1)[1].strip())
            except ValueError:
                pass
    if level is None or level > BATTERY_LOW_PCT:
        return
    # Charging (2) or full (5) at <=20% is not an emergency — the cable
    # is already in. Only alert while discharging / not charging.
    if status_code in (2, 5):
        return
    if _throttled(state, "battery_low"):
        return
    _fire(state, "battery_low",
          f"⚠️ بطارية الموبايل منخفضة: {level}% — وصّل الشاحن. ({_stamp()})")


def _parse_call_log_rows(out: str) -> list[dict]:
    """Parse `content query` rows: 'Row: 0 _id=1, number=..., name=..., date=...'.

    Returns [{'ts': epoch_ms, 'number': str, 'name': str}, ...] — only
    rows with a parseable date. Unparseable output yields [] (skip).
    """
    rows = []
    for line in out.splitlines():
        if "date=" not in line:
            continue
        m_date = re.search(r"\bdate=(\d+)", line)
        if not m_date:
            continue
        m_num = re.search(r"\bnumber=([^,]+)", line)
        m_name = re.search(r"\bname=([^,]+)", line)
        rows.append({
            "ts": int(m_date.group(1)),
            "number": (m_num.group(1).strip() if m_num else "").strip(),
            "name": (m_name.group(1).strip() if m_name else "").strip(),
        })
    return rows


def _parse_telecom_missed(out: str) -> list[dict]:
    """Best-effort fallback: missed-call entries in `dumpsys telecom`.

    Looks for lines mentioning MISSED together with an epoch-millis
    timestamp. The dump format varies by Android version, so anything
    unparseable simply yields no rows (skip silently, never false-alert).
    """
    rows = []
    for line in out.splitlines():
        if "MISS" not in line.upper():
            continue
        m_date = re.search(r"(?:date|time|timestamp)[=: ](\d{13})", line)
        if not m_date:
            continue
        m_num = re.search(r"(?:number|addr)[=: ]([+\d][\d ]{5,})", line)
        rows.append({"ts": int(m_date.group(1)),
                     "number": (m_num.group(1).strip() if m_num else ""),
                     "name": ""})
    return rows


def check_missed_calls(state: dict, adb: str | None) -> None:
    """b. Missed call newer than the last check — alert once per call."""
    if not adb:
        return  # no adb / phone — skip silently
    rows: list[dict] = []
    # Reliable path: the call log, type=3 means MISSED (1=incoming, 2=outgoing).
    out = _adb_shell(adb, "content", "query", "--uri",
                     "content://call_log/calls", "--where", "type=3")
    if out:
        rows = _parse_call_log_rows(out)
    if not rows:
        out2 = _adb_shell(adb, "dumpsys", "telecom")
        if out2:
            rows = _parse_telecom_missed(out2)
    if not rows:
        return  # nothing parseable — skip silently, never false-alert
    last_seen = int(state.get("last_missed_call_ts") or 0)
    newest = max(r["ts"] for r in rows)
    # Always advance the watermark so old calls never alert on startup.
    state["last_missed_call_ts"] = max(last_seen, newest)
    fresh = sorted((r for r in rows if r["ts"] > last_seen),
                   key=lambda r: r["ts"])
    for call in fresh:
        if _throttled(state, "missed_call"):
            return
        who = call["name"] or call["number"] or "رقم غير معروف"
        when = _now_cairo()
        try:
            when = datetime.fromtimestamp(call["ts"] / 1000,
                                          tz=ZoneInfo(CAIRO_TZ) if ZoneInfo else None)
        except Exception:
            pass
        _fire(state, "missed_call",
              f"📞 مكالمة فائتة من {who} — الساعة {when.strftime('%H:%M')}. "
              f"({_stamp()})")


def _spawn_bat(bat: Path) -> bool:
    """Spawn a component's .bat detached (fire-and-forget). Never raises.

    On Windows: `cmd /c start "" <bat>` (a new window, detached from
    this watcher). Anywhere else: Popen with start_new_session=True.
    Returns False when the .bat is missing or the spawn fails.
    """
    if not bat.is_file():
        print(f"[alerts] self-heal: {bat} not found — cannot restart.",
              file=sys.stderr)
        return False
    try:
        if sys.platform == "win32":
            flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                     | getattr(subprocess, "DETACHED_PROCESS", 0))
            subprocess.Popen(["cmd", "/c", "start", "", str(bat)],
                             stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,
                             creationflags=flags)
        else:
            subprocess.Popen([str(bat)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,
                             start_new_session=True)
        return True
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[alerts] self-heal: could not spawn {bat}: {exc}",
              file=sys.stderr)
        return False


def _rollback_last_good() -> bool:
    """Restore the last-good version (versions/rollback.py last-good).
    Never raises; returns False when the script is missing or fails."""
    if not ROLLBACK_SCRIPT.is_file():
        print("[alerts] self-heal: versions/rollback.py not found — "
              "cannot roll back.", file=sys.stderr)
        return False
    try:
        proc = subprocess.run(
            [sys.executable, str(ROLLBACK_SCRIPT), "last-good"],
            capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[alerts] self-heal: rollback failed to run: {exc}",
              file=sys.stderr)
        return False
    if proc.returncode != 0:
        print("[alerts] self-heal: rollback failed: "
              f"{(proc.stdout or '') + (proc.stderr or '')}"[:300],
              file=sys.stderr)
        return False
    return True


def _self_heal(state: dict, comp: str, bat: Path, label: str) -> str:
    """Self-heal step for one component that just hit the down threshold.

    Returns "restarted", "rate-limited", "spawn-failed", "rolled-back"
    or "rollback-failed".
    Restarts are rate-limited (min 10 min apart per component). After
    MAX_RESTARTS_BEFORE_ROLLBACK failed restarts the component is
    rolled back to last-good instead of restarted again. The restart
    counter is reset when the component comes back up (see _check_down).
    """
    restarts = int(state.get(f"{comp}_restarts") or 0)
    if restarts >= MAX_RESTARTS_BEFORE_ROLLBACK:
        print(f"[alerts] self-heal: {label} still down after {restarts} "
              "restarts — rolling back to last-good.", file=sys.stderr)
        state[f"{comp}_restarts"] = 0
        state[f"{comp}_last_restart"] = ""
        if _rollback_last_good():
            return "rolled-back"
        return "rollback-failed"
    last = state.get(f"{comp}_last_restart") or ""
    try:
        prev = datetime.fromisoformat(last) if last else None
    except ValueError:
        prev = None
    if prev is not None:
        try:
            if (_now_cairo() - prev).total_seconds() < RESTART_MIN_INTERVAL_S:
                print(f"[alerts] self-heal: {label} restart rate-limited "
                      "(< 10 min since last attempt).", file=sys.stderr)
                return "rate-limited"
        except TypeError:  # naive vs aware mix — treat as not limited
            pass
    if _spawn_bat(bat):
        state[f"{comp}_restarts"] = restarts + 1
        state[f"{comp}_last_restart"] = _now_cairo().isoformat()
        print(f"[alerts] self-heal: restarted {label} "
              f"(restart {restarts + 1}/{MAX_RESTARTS_BEFORE_ROLLBACK}).")
        return "restarted"
    return "spawn-failed"


def _check_down(state: dict, key: str, url: str, label: str,
                bat: Path, comp: str) -> None:
    """c/d. Alert when a local service fails 2 checks in a row.

    On reaching the threshold the component is self-healed first
    (restart, or rollback to last-good after 2 failed restarts), then
    the normal down alert fires (still 30-min deduped)."""
    streak_key = f"{key}_streak"  # key is "brain_down"/"orb_down"
    if _http_up(url):
        state[streak_key] = 0
        state[f"{comp}_restarts"] = 0  # back up — restart counter resets
        return
    state[streak_key] = int(state.get(streak_key) or 0) + 1
    if state[streak_key] < DOWN_STREAK_TO_ALERT:
        print(f"[alerts] {label} unreachable "
              f"(failure {state[streak_key]}/{DOWN_STREAK_TO_ALERT}) — "
              f"waiting for one more failed check.", file=sys.stderr)
        return
    state[streak_key] = 0  # reset so the next 2 failures re-alert (throttled)
    outcome = _self_heal(state, comp, bat, label)
    if outcome == "rolled-back":
        if _throttled(state, f"{key}_rollback"):
            return
        _fire(state, f"{key}_rollback",
              f"🔄 {label} restored from last-good version — رجع لآخر "
              f"نسخة شغالة بعد فشل التشغيل. ({_stamp()})")
        return
    if outcome == "rollback-failed":
        if _throttled(state, key):
            return
        _fire(state, key,
              f"🔴 {label} متوقف — فشل التشغيل وفشل الرجوع لآخر نسخة. "
              f"تحقق منه. ({_stamp()})")
        return
    if _throttled(state, key):
        return
    _fire(state, key, f"🔴 {label} متوقف — تحقق منه. ({_stamp()})")


def check_cycle(state: dict) -> None:
    """One full check of all triggers. Never raises."""
    adb = _adb_path()
    try:
        check_battery(state, adb)
    except Exception as exc:  # noqa: BLE001 — a check must never kill the loop
        print(f"[alerts] battery check failed: {exc}", file=sys.stderr)
    try:
        check_missed_calls(state, adb)
    except Exception as exc:  # noqa: BLE001
        print(f"[alerts] missed-call check failed: {exc}", file=sys.stderr)
    try:
        _check_down(state, "brain_down", BRAIN_URL, "المخ", BRAIN_BAT, "brain")
    except Exception as exc:  # noqa: BLE001
        print(f"[alerts] brain check failed: {exc}", file=sys.stderr)
    try:
        _check_down(state, "orb_down", ORB_URL, "واجهة رمالة", ORB_BAT, "orb")
    except Exception as exc:  # noqa: BLE001
        print(f"[alerts] orb check failed: {exc}", file=sys.stderr)
    save_state(state)


def main(argv: list[str] | None = None) -> int:
    global STATE_PATH
    ap = argparse.ArgumentParser(
        description="Ramalah Proactive Alerts — Telegram + spoken alerts "
                    "(no true phone calls: Ramalah has no phone number).")
    ap.add_argument("--once", action="store_true",
                    help="run one check cycle, then exit")
    ap.add_argument("--interval", type=int, default=CHECK_INTERVAL_S,
                    help=f"seconds between checks (default {CHECK_INTERVAL_S})")
    ap.add_argument("--state", default=str(STATE_PATH),
                    help="state file path (default alerts/state.json)")
    args = ap.parse_args(argv)

    STATE_PATH = Path(args.state)

    print("[alerts] Ramalah Proactive Alerts started — "
          "Telegram + spoken announcements on the laptop speakers.")
    print("[alerts] (No true phone calls: Ramalah has no phone number of his "
          "own; a real call would need a paid number.)")
    print(f"[alerts] Checking every {args.interval}s. "
          f"State file: {STATE_PATH}. Ctrl+C to stop.")
    state = load_state()
    save_state(state)  # create the file on first run
    try:
        while True:
            check_cycle(state)
            if args.once:
                print("[alerts] --once: one cycle done, exiting.")
                return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\n[alerts] stopped by user.")
        save_state(state)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
