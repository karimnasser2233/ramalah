#!/usr/bin/env python3
"""morning_brief.py — Ramalah Morning Brief (feature 1).

Builds a short Arabic morning brief for Karim and delivers it via
Telegram AND spoken aloud on the laptop speakers (default: both).

    python morning_brief.py               # Telegram + speak
    python morning_brief.py --telegram    # Telegram only
    python morning_brief.py --speak       # speak only
    python morning_brief.py --dry-run     # print the brief, send nothing

The brief covers: date/day (Africa/Cairo), weather in Cairo (wttr.in,
free, no key), phone battery + charging (ADB), brain health
(127.0.0.1:8000), orb status (localhost:3000).

Free / local only. Stdlib only. Every external call is wrapped in
try/except with a graceful fallback line — a missing service never
stops the brief. Run daily at 06:00 via schtasks (see
routines/zaky-morning-brief.bat; the installer registers the task).
"""

from __future__ import annotations

import argparse
import json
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
except Exception:  # noqa: BLE001 — notify must never kill the brief
    def send_telegram(text: str) -> bool:  # type: ignore
        print("[brief] WARNING: zaky_notify unavailable — Telegram skipped.",
              file=sys.stderr)
        return False

    def speak(text: str) -> bool:  # type: ignore
        print("[brief] WARNING: zaky_notify unavailable — speech skipped.",
              file=sys.stderr)
        return False

CAIRO_TZ = "Africa/Cairo"
WTTR_URL = "https://wttr.in/Cairo?format=j1"
BRAIN_URL = "http://127.0.0.1:8000/"
ORB_URL = "http://localhost:3000/"
ADB_WINDOWS = r"C:\platform-tools\adb.exe"

_AR_WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس",
                "الجمعة", "السبت", "الأحد"]
_AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
              "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

_BATTERY_STATUS = {1: "غير معروف", 2: "بيشحن", 3: "بيفضى",
                   4: "مش بيشحن", 5: "مشحون بالكامل"}

# --- Batch F + D additions -------------------------------------------------
# Brief archive + delivery log + failed marker (F), brief_notes /
# changes.md sections + nightly staleness warning (D). All of it is
# best-effort: any failure here must never stop the brief itself.
_BRIEF_ARCHIVE_DIR = _HERE / "brief_archive"
_BRIEF_LOG_PATH = _HERE / "brief_delivery.log"
_BRIEF_FAILED_PATH = _HERE / "brief_failed.txt"
_BRAIN_DIR = _JARVIS_ROOT / "brain"
_BRIEF_NOTES_PATH = _BRAIN_DIR / "brief_notes.md"
_CHANGES_PATH = _BRAIN_DIR / "changes.md"
_LESSONS_PATH = _BRAIN_DIR / "lessons.json"
_NIGHTLY_STALE_HOURS = 36


def _section_from_md(path: Path, max_lines: int = 5) -> list[str] | None:
    """First `## ` section's content lines of a markdown file.

    The intro prose above the first section heading is skipped, so a
    file that only has its header/intro (no notes yet) returns None.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    lines: list[str] = []
    in_section = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            if in_section:
                break
            in_section = True
            continue
        if not in_section or not line or line.startswith("#"):
            continue
        lines.append(line)
        if len(lines) >= max_lines:
            break
    return lines or None


def _nightly_staleness_line(now: datetime) -> str | None:
    """Warn when the nightly review has not run recently (Batch D)."""
    try:
        data = json.loads(_LESSONS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    updated = data.get("updated") if isinstance(data, dict) else None
    if not updated:
        return "⚠️ المراجعة الليلية لسه ما اشتغلتش ولا مرة"
    try:
        upd = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
    except ValueError:
        return None
    if upd.tzinfo is not None:
        upd = upd.replace(tzinfo=None)
    age_h = (now.replace(tzinfo=None) - upd).total_seconds() / 3600
    if age_h > _NIGHTLY_STALE_HOURS:
        return (f"⚠️ المراجعة الليلية متأخرة — آخر تشغيل من "
                f"{int(age_h)} ساعة")
    return None


def archive_brief(brief: str, now: datetime) -> Path | None:
    """Save today's brief to routines/brief_archive/YYYY-MM-DD.md."""
    try:
        _BRIEF_ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        path = _BRIEF_ARCHIVE_DIR / (now.strftime("%Y-%m-%d") + ".md")
        path.write_text(brief + "\n", encoding="utf-8")
        return path
    except OSError as exc:
        print(f"[brief] archive failed: {exc}", file=sys.stderr)
        return None


def log_delivery(channel: str, ok: bool) -> None:
    """Append one delivery line to routines/brief_delivery.log."""
    try:
        with _BRIEF_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(f"{_now_cairo().isoformat(timespec='seconds')} "
                     f"{channel} {'OK' if ok else 'FAIL'}\n")
    except OSError:
        pass


def _send_telegram_with_retry(brief: str, attempts: int = 3) -> bool:
    """Telegram send with up to 3 attempts (10 s apart)."""
    for i in range(attempts):
        if send_telegram(brief):
            return True
        if i < attempts - 1:
            time.sleep(10)
    return False


def _mark_failed(failed: bool, reason: str = "") -> None:
    """Write/remove routines/brief_failed.txt (Batch F).

    A leftover file tells the dashboard/doctor the last brief never
    reached Telegram; it is cleared on the next successful send.
    """
    try:
        if failed:
            _BRIEF_FAILED_PATH.write_text(
                f"{_now_cairo().isoformat(timespec='seconds')} {reason}\n",
                encoding="utf-8")
        elif _BRIEF_FAILED_PATH.exists():
            _BRIEF_FAILED_PATH.unlink()
    except OSError:
        pass


def _now_cairo() -> datetime:
    """Current time in Africa/Cairo (falls back to local time)."""
    try:
        if ZoneInfo is not None:
            return datetime.now(ZoneInfo(CAIRO_TZ))
    except Exception:
        pass
    return datetime.now()


def _date_line(now: datetime) -> str:
    day = _AR_WEEKDAYS[now.weekday()]
    month = _AR_MONTHS[now.month - 1]
    return f"{day} {now.day} {month} {now.year}"


def _weather_line() -> str:
    """Cairo weather from wttr.in (free, no key). Falls back gracefully."""
    try:
        req = urllib.request.Request(WTTR_URL, headers={"User-Agent": "zaky/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        cur = (data.get("current_condition") or [{}])[0]
        temp = cur.get("temp_C")
        feels = cur.get("FeelsLikeC")
        desc = ((cur.get("weatherDesc") or [{}])[0] or {}).get("value", "")
        humidity = cur.get("humidity")
        if temp is None:
            return "الطقس غير متاح"
        parts = [f"الطقس في القاهرة: {temp}°م"]
        if desc:
            parts.append(desc)
        if feels:
            parts.append(f"الإحساس {feels}°م")
        if humidity:
            parts.append(f"الرطوبة {humidity}%")
        return "، ".join(parts)
    except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
        print(f"[brief] weather unavailable: {exc}", file=sys.stderr)
        return "الطقس غير متاح"


def _adb_path() -> str | None:
    """platform-tools adb on the laptop; `adb` from PATH elsewhere."""
    if Path(ADB_WINDOWS).exists():
        return ADB_WINDOWS
    return shutil.which("adb")


def _phone_battery_line() -> str:
    """Battery level + charging state via `adb shell dumpsys battery`."""
    adb = _adb_path()
    if not adb:
        return "الموبايل غير متصل"
    try:
        proc = subprocess.run(
            [adb, "shell", "dumpsys", "battery"],
            capture_output=True, timeout=15)
        if proc.returncode != 0:
            return "الموبايل غير متصل"
        level, status = None, ""
        for line in proc.stdout.decode(errors="replace").splitlines():
            line = line.strip()
            if line.startswith("level:"):
                try:
                    level = int(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
            elif line.startswith("status:"):
                try:
                    status = _BATTERY_STATUS.get(
                        int(line.split(":", 1)[1].strip()), "")
                except ValueError:
                    status = ""
        if level is None:
            return "الموبايل غير متصل"
        if status:
            return f"بطارية الموبايل: {level}% ({status})"
        return f"بطارية الموبايل: {level}%"
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[brief] phone battery unavailable: {exc}", file=sys.stderr)
        return "الموبايل غير متصل"


def _http_up(url: str, timeout: float = 3.0) -> bool:
    """True when an HTTP GET to `url` returns any response."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except (urllib.error.URLError, OSError, ValueError):
        return False


def build_brief() -> str:
    """Assemble the brief. Never raises — every section has a fallback."""
    now = _now_cairo()
    lines = [
        "☀️ صباح الخير يا كريم! ده ملخص الصبح من رمالة:",
        f"📅 {_date_line(now)} — الساعة {now.strftime('%H:%M')}",
        f"🌤️ {_weather_line()}",
        f"📱 {_phone_battery_line()}",
        "🧠 المخ شغال" if _http_up(BRAIN_URL) else "🧠 المخ متوقف",
        "🟢 الواجهة شغالة" if _http_up(ORB_URL) else "🔴 الواجهة متوقفة",
    ]
    lines.extend(_business_brief_lines())
    notes = _section_from_md(_BRIEF_NOTES_PATH, max_lines=5)
    if notes:
        lines.append("📝 ملاحظات من رمالة: " + "؛ ".join(notes))
    changes = _section_from_md(_CHANGES_PATH, max_lines=3)
    if changes:
        lines.append("🔧 آخر تغيير عمله رمالة: " + "؛ ".join(changes))
    stale = _nightly_staleness_line(now)
    if stale:
        lines.append(stale)
    return "\n".join(lines)


def _business_brief_lines() -> list[str]:
    """Leads due a follow-up + today's viewings (items 185/187).

    Guarded: any failure returns [] so the brief never breaks.
    """
    out: list[str] = []
    try:
        sys.path.insert(0, str(_JARVIS_ROOT / "business"))
        import leads  # noqa: E402
        import bookings  # noqa: E402
        out.extend(leads.morning_brief_lines())
        out.extend(bookings.bookings_today_lines())
    except Exception as exc:  # noqa: BLE001
        print(f"[brief] business lines unavailable: {exc}", file=sys.stderr)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah Morning Brief — daily 06:00 brief for Karim.")
    ap.add_argument("--telegram", action="store_true", help="send via Telegram")
    ap.add_argument("--speak", action="store_true", help="speak aloud on the laptop speakers")
    ap.add_argument("--dry-run", action="store_true", help="print the brief, send nothing")
    args = ap.parse_args(argv)

    brief = build_brief()
    print(brief)

    if args.dry_run:
        print("\n[dry-run] nothing sent, nothing spoken.")
        return 0

    archive_brief(brief, _now_cairo())

    do_telegram = args.telegram or (not args.telegram and not args.speak)
    do_speak = args.speak or (not args.telegram and not args.speak)

    ok_tg, ok_sp = True, True
    if do_telegram:
        ok_tg = _send_telegram_with_retry(brief)
        log_delivery("telegram", ok_tg)
        _mark_failed(not ok_tg, "telegram failed after 3 attempts")
        print(f"[brief] Telegram: {'sent' if ok_tg else 'FAILED (see stderr)'}")
    if do_speak:
        ok_sp = speak(brief)
        log_delivery("speak", ok_sp)
        print(f"[brief] Speech: {'spoken' if ok_sp else 'FAILED (see stderr)'}")
    return 0 if (ok_tg and ok_sp) else 1


if __name__ == "__main__":
    raise SystemExit(main())
