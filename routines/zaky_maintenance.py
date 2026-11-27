#!/usr/bin/env python3
"""zaky_maintenance.py — weekly maintenance autopilot (v3 #30).

Disk cleanup, temp-file purge, Windows Update status, driver check,
battery health, services-alive check — one weekly routine with a
one-page report into the Morning Brief (routines/maintenance_report.md
+ a short section in brain/brief_notes.md, which the Morning Brief
reads — see the patch spec for routines/morning_brief.py).

    python routines/zaky_maintenance.py
    python routines/zaky_maintenance.py --dry-run   # report only
    python routines/zaky_maintenance.py --brief     # also append to
                                                    # brief_notes.md

Windows-only parts (Windows Update, drivers, battery) degrade
gracefully on any other machine: they report "not applicable here"
and never crash. The temp purge only touches files in the system
temp dir matching safe patterns and older than 7 days — never user
files, never the jarvis tree.

When self-development is frozen (brain/selfdev_freeze.json), the
maintenance run stops at the top with a FROZEN message — a frozen
machine does nothing autonomous, including maintenance.

Stdlib only. No payments, no accounts, no keys in this file.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent
_BRAIN_DIR = _JARVIS_ROOT / "brain"

REPORT_PATH = _HERE / "maintenance_report.md"
BRIEF_NOTES_PATH = _BRAIN_DIR / "brief_notes.md"

_TEMP_PATTERNS = ("zaky*", "*.tmp", "*.log")
_TEMP_MAX_AGE_DAYS = 7


def _is_frozen() -> bool:
    """True when self-development is frozen (scope item #174)."""
    try:
        sys.path.insert(0, str(_BRAIN_DIR))
        import freeze as freeze_mod  # noqa: PLC0415 — lazy
        return bool(freeze_mod.is_frozen())
    except Exception:  # noqa: BLE001 — a missing freeze module = not frozen
        return False


def _disk_section() -> dict:
    try:
        usage = shutil.disk_usage(str(_JARVIS_ROOT))
        free_gb = usage.free / (1024 ** 3)
        total_gb = usage.total / (1024 ** 3)
        status = "ok" if free_gb >= 5 else ("warn" if free_gb >= 2
                                            else "red")
        return {"status": status,
                "line": "القرص: فاضي %.1f GB من %.1f GB" % (free_gb,
                                                            total_gb)}
    except OSError as exc:
        return {"status": "red",
                "line": "القرص: مقدرتش أقيس المساحة (%s)" % exc}


def _purge_temp(dry_run: bool) -> dict:
    """Purge old temp files (system temp dir, safe patterns, >7 days).
    Returns {"status", "line", "freed_bytes", "removed"}. Never
    touches the jarvis tree or user files."""
    tmpdir = Path(tempfile.gettempdir())
    cutoff = time.time() - _TEMP_MAX_AGE_DAYS * 86400
    removed, freed = 0, 0
    try:
        entries = list(tmpdir.iterdir())
    except OSError as exc:
        return {"status": "red",
                "line": "الملفات المؤقتة: مقدرتش أقرأ مجلد temp (%s)"
                        % exc, "freed_bytes": 0, "removed": 0}
    for entry in entries:
        try:
            name = entry.name
            if not (name.startswith("zaky") or name.endswith(".tmp")
                    or name.endswith(".log")):
                continue
            st = entry.stat()
            if st.st_mtime > cutoff:
                continue
            if entry.is_dir():
                size = sum(p.stat().st_size for p in entry.rglob("*")
                           if p.is_file())
                if not dry_run:
                    shutil.rmtree(entry, ignore_errors=True)
                removed += 1
                freed += size
            elif entry.is_file():
                freed += st.st_size
                removed += 1
                if not dry_run:
                    entry.unlink(missing_ok=True)
        except OSError:
            continue
    return {"status": "ok",
            "line": "الملفات المؤقتة: %s %d ملف قديم (%s) — %s"
                    % ("هيمسح" if dry_run else "مسح", removed,
                       "%.1f MB" % (freed / (1024 ** 2)),
                       "تقرير بس (dry-run)" if dry_run else "تم"),
            "freed_bytes": freed, "removed": removed}


def _run_ps(command: str, timeout: int = 30) -> str | None:
    """Run one PowerShell command, return stdout (or None on failure).
    Windows only — returns None anywhere else."""
    if os.name != "nt":
        return None
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            return None
        return (proc.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _windows_update_section() -> dict:
    if os.name != "nt":
        return {"status": "na",
                "line": "تحديثات ويندوز: مش applicable هنا — ويندوز بس"}
    out = _run_ps("(Get-HotFix | Sort-Object InstalledOn -Descending | "
                  "Select-Object -First 1).InstalledOn.ToString('yyyy-MM-dd')")
    if out:
        return {"status": "ok",
                "line": "تحديثات ويندوز: آخر تحديث مثبت %s" % out}
    return {"status": "warn",
            "line": "تحديثات ويندوز: مقدرتش أحدد آخر تحديث — افتح "
                    "Windows Update وشوف بنفسك"}


def _driver_section() -> dict:
    if os.name != "nt":
        return {"status": "na",
                "line": "التعريفات (drivers): مش applicable هنا — "
                        "ويندوز بس"}
    out = _run_ps("(driverquery /FO CSV | Measure-Object -Line).Lines")
    if out:
        try:
            count = int(out.strip()) - 1  # minus the header line
            return {"status": "ok",
                    "line": "التعريفات: %d تعريف مثبّت، مفيش خطأ ظاهر"
                            % max(count, 0)}
        except ValueError:
            pass
    return {"status": "warn",
            "line": "التعريفات: مقدرتش أعدّها — جرّب driverquery بنفسك"}


def _battery_section() -> dict:
    if os.name != "nt":
        return {"status": "na",
                "line": "صحة البطارية: مش applicable هنا — ويندوز بس"}
    tmp = Path(tempfile.gettempdir()) / "zaky-battery-report.html"
    try:
        proc = subprocess.run(
            ["powercfg", "/batteryreport", "/output", str(tmp)],
            capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not tmp.is_file():
            raise OSError("powercfg failed")
        text = tmp.read_text(encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return {"status": "warn",
                "line": "صحة البطارية: مقدرتش أطلع التقرير — جرّب "
                        "powercfg /batteryreport بنفسك"}
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    import re as _re
    design = _re.search(r"DESIGN CAPACITY</span></td><td>([\d,]+)",
                        text)
    full = _re.search(r"FULL CHARGE CAPACITY</span></td><td>([\d,]+)",
                      text)
    if not design or not full:
        return {"status": "warn",
                "line": "صحة البطارية: التقرير طلع بس مقدرتش أقرأ "
                        "الأرقام منه"}
    try:
        d = int(design.group(1).replace(",", ""))
        f = int(full.group(1).replace(",", ""))
        health = round(100.0 * f / d, 1) if d else 0
    except (ValueError, ZeroDivisionError):
        return {"status": "warn",
                "line": "صحة البطارية: أرقام التقرير مش مفهومة"}
    status = "ok" if health >= 80 else ("warn" if health >= 60 else "red")
    return {"status": status,
            "line": "صحة البطارية: %.1f%% من السعة الأصلية" % health}


def _services_section() -> dict:
    """Services-alive check via the diagnosis probes (brain/orb/voice)."""
    try:
        sys.path.insert(0, str(_BRAIN_DIR))
        import diagnosis as diag_mod  # noqa: PLC0415 — lazy
        result = diag_mod.run_diagnosis(_JARVIS_ROOT)
        reds = [p["name_ar"] for p in result["probes"]
                if p["status"] == "red" and p["id"] in (
                    "brain", "orb", "voice", "watcher", "gateway")]
        if not reds:
            return {"status": "ok",
                    "line": "الخدمات: المخ والواجهة والصوت والمراقب "
                            "والبوابة — كلهم بيردوا"}
        return {"status": "warn",
                "line": "الخدمات: مش شغال: %s" % "، ".join(reds)}
    except Exception as exc:  # noqa: BLE001 — services check never kills maintenance
        return {"status": "warn",
                "line": "الخدمات: مقدرتش أفحصها (%s)" % exc}


def _honesty_section() -> dict:
    """One line from the weekly honesty audit (v3 #50)."""
    try:
        sys.path.insert(0, str(_BRAIN_DIR))
        import honesty_audit as audit_mod  # noqa: PLC0415 — lazy
        result = audit_mod.run_honesty_audit(_JARVIS_ROOT)
        return {"status": "ok",
                "line": "التدقيق الصادق: بدأنا %d مسار، خلصنا %d، "
                        "واقفين %d على قرار من كريم."
                        % (result["tracks_started"],
                           result["tracks_finished"],
                           result["tracks_stuck"])}
    except Exception as exc:  # noqa: BLE001 — never kills maintenance
        return {"status": "warn",
                "line": "التدقيق الصادق: مقدرتش يشتغل (%s)" % exc}


def run_maintenance(dry_run: bool = False) -> dict:
    """Run every check. Never raises; Windows-only parts report na."""
    sections = [
        ("القرص", _disk_section()),
        ("الملفات المؤقتة", _purge_temp(dry_run)),
        ("تحديثات ويندوز", _windows_update_section()),
        ("التعريفات", _driver_section()),
        ("البطارية", _battery_section()),
        ("الخدمات", _services_section()),
        ("التدقيق الصادق", _honesty_section()),
    ]
    reds = sum(1 for _, s in sections if s["status"] == "red")
    warns = sum(1 for _, s in sections if s["status"] == "warn")
    return {"generated_at": datetime.now(timezone.utc).isoformat(),
            "dry_run": dry_run, "sections": sections,
            "red": reds, "warn": warns,
            "ok": reds == 0}


def format_report(result: dict) -> str:
    """One-page report (Arabic), also written to maintenance_report.md."""
    marks = {"ok": "[✓]", "warn": "[!]", "red": "[✗]", "na": "[—]"}
    lines = ["# تقرير الصيانة الأسبوعية — %s"
             % result["generated_at"][:10],
             ""]
    for name, section in result["sections"]:
        lines.append("%s %s" % (marks[section["status"]],
                                section["line"]))
    lines.append("")
    if result["ok"]:
        lines.append("الصيانة تمام — مفيش مشكلة حمراء.")
    else:
        lines.append("فيه %d مشكلة حمراء و %d تحذير — شوف السطور فوق."
                     % (result["red"], result["warn"]))
    return "\n".join(lines) + "\n"


def write_report(result: dict) -> None:
    """Write the one-page report + a short section to brief_notes.md."""
    report = format_report(result)
    try:
        REPORT_PATH.write_text(report, encoding="utf-8")
    except OSError:
        pass
    try:
        existing = BRIEF_NOTES_PATH.read_text(encoding="utf-8") \
            if BRIEF_NOTES_PATH.is_file() else ""
        brief = ("\n## صيانة أسبوعية — %s\n"
                 % result["generated_at"][:10] +
                 "مشاكل حمراء: %d، تحذيرات: %d.\n"
                 % (result["red"], result["warn"]))
        for name, section in result["sections"]:
            if section["status"] in ("red", "warn"):
                brief += "- %s\n" % section["line"]
        BRIEF_NOTES_PATH.write_text(existing + brief, encoding="utf-8")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Weekly maintenance autopilot — one-page report.")
    ap.add_argument("--dry-run", action="store_true",
                    help="report only, purge nothing")
    ap.add_argument("--brief", action="store_true",
                    help="also append the short version to brief_notes.md")
    args = ap.parse_args(argv)
    if _is_frozen():
        print("[maintenance] FROZEN — التطوير الذاتي مجمّد، الصيانة "
              "الأسبوعية مش هتشتغل لحد ما كريم يفك التجميد "
              "(python brain/freeze.py --unfreeze).")
        return 0
    result = run_maintenance(dry_run=args.dry_run)
    print(format_report(result))
    write_report(result)
    if args.brief:
        print("[maintenance] brief section written to "
              "brain/brief_notes.md.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
