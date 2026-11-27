#!/usr/bin/env python3
"""doctor.py — Ramalah health check / doctor (v3 #151).

First-run + after-update health check. Reuses the diagnosis probes
(brain/diagnosis.py) and adds install-state checks. Plain-Arabic
report: one line per check (green/red), one fix line per red item.

    python brain/doctor.py               # Arabic report on stdout
    python -m brain.doctor               # same (from the jarvis root)

    from doctor import run_doctor        # run_doctor(root) -> dict

Wiring (NOT done here — patch specs in the Batch D report):
  * on launch: brain/zaky-brain.bat runs `python brain/doctor.py`
    once before starting the server and prints the report.
  * after every update: the updater runs the doctor and refuses to
    mark the new version last-good while any check is red.

Windows-only checks degrade to "na" (not applicable) on other
machines — the doctor never crashes because it is not on Windows.

Stdlib only. No payments, no accounts, no keys in this file.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent

sys.path.insert(0, str(_HERE))

try:
    from diagnosis import run_diagnosis  # noqa: E402
except Exception:  # noqa: BLE001 — diagnosis import must never kill doctor
    run_diagnosis = None  # type: ignore


def _check(name_ar: str, status: str, detail_ar: str,
           fix_ar: str = "") -> dict:
    return {"name_ar": name_ar, "status": status,
            "detail_ar": detail_ar, "fix_ar": fix_ar}


def _check_python(root: Path) -> dict:
    if sys.version_info >= (3, 9):
        return _check("بايثون", "green",
                      "بايثون %d.%d.%d" % sys.version_info[:3])
    return _check("بايثون", "red",
                  "بايثون %d.%d — قديم" % sys.version_info[:2],
                  "ثبّت بايثون 3.9 أو أحدث من python.org")


def _check_venv(root: Path) -> dict:
    candidates = [root / ".venv" / "Scripts" / "python.exe",
                  root / ".venv" / "bin" / "python"]
    if any(p.is_file() for p in candidates):
        return _check("البيئة الافتراضية (venv)", "green",
                      "موجودة (.venv)")
    return _check("البيئة الافتراضية (venv)", "red",
                  "مفيش .venv في مجلد رمالة",
                  "شغّل zaky-setup-all.bat — هو اللي بينشئ الـ venv")


def _check_vault(root: Path) -> dict:
    manifest = root / "versions" / "manifest.json"
    if not manifest.is_file():
        return _check("خزنة النسخ (vault)", "red",
                      "مجلد versions/ مش موجود",
                      "انسخ مجلد versions/ من حزمة الإعداد، أو شغّل "
                      "الإعداد من جديد")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        versions = data.get("versions", [])
        last_good = data.get("last_good")
    except (OSError, ValueError):
        return _check("خزنة النسخ (vault)", "red",
                      "manifest.json مش مقروء",
                      "امسح versions/manifest.json وخد نسخة جديدة بـ "
                      "python versions/snapshot.py --tag v1")
    if not versions:
        return _check("خزنة النسخ (vault)", "red",
                      "الخزنة فاضية — مفيش ولا نسخة ولا last-good",
                      "خد نسخة دلوقتي: python versions/snapshot.py "
                      "--tag v1 --mark-last-good")
    if not last_good:
        return _check("خزنة النسخ (vault)", "red",
                      "%d نسخة بس مفيش last-good" % len(versions),
                      "علّم آخر نسخة سليمة: python versions/snapshot.py "
                      "--mark-last-good")
    return _check("خزنة النسخ (vault)", "green",
                  "%d نسخة، آخر نسخة سليمة: %s" % (len(versions), last_good))


def _check_file(root: Path, rel: str, name_ar: str, fix_ar: str) -> dict:
    path = root / rel
    if path.is_file():
        return _check(name_ar, "green", "%s موجود" % rel)
    return _check(name_ar, "red", "%s مش موجود" % rel, fix_ar)


def _check_lessons(root: Path) -> dict:
    path = root / "brain" / "lessons.json"
    if not path.is_file():
        return _check("دروس رمالة (lessons)", "red",
                      "brain/lessons.json مش موجود",
                      "شغّل المراجعة الليلية مرة: python "
                      "brain/nightly_review.py")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        lessons = data.get("lessons", []) if isinstance(data, dict) else []
        rules = data.get("rules", []) if isinstance(data, dict) else []
    except (OSError, ValueError):
        return _check("دروس رمالة (lessons)", "red",
                      "lessons.json مش مقروء",
                      "امسح brain/lessons.json وسيب المراجعة الليلية "
                      "تعيد بناءه")
    return _check("دروس رمالة (lessons)", "green",
                  "%d درس، %d قاعدة دائمة" % (len(lessons), len(rules)))


def _check_self_upgrade_config(root: Path) -> dict:
    path = root / "brain" / "self_upgrade.json"
    if not path.is_file():
        return _check("إعداد التطوير الذاتي", "red",
                      "brain/self_upgrade.json مش موجود",
                      "أعد نسخ ملفات Batch D من حزمة الإعداد")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        mode = data.get("approval_mode", "?")
        if mode not in ("tiered", "autonomous"):
            raise ValueError("approval_mode must be tiered/autonomous")
    except (OSError, ValueError) as exc:
        return _check("إعداد التطوير الذاتي", "red",
                      "self_upgrade.json مش مقروء: %s" % exc,
                      "صلّح الملف أو امسحه وخد نسخة جديدة من الإعداد")
    return _check("إعداد التطوير الذاتي", "green",
                  "وضع الموافقة: %s" % mode)


def _check_last_cycle(root: Path) -> dict:
    path = root / "brain" / "proposals" / "last_cycle.json"
    if not path.is_file():
        return _check("آخر دورة تطوير ليلية", "red",
                      "مفيش أي سجل لدورة ليلية — الدورة لسه مشتغلتش "
                      "ولا مرة",
                      "اتأكد إن مهمة \"Ramalah Nightly Review\" متسجلة "
                      "وبتشتغل 03:00 كل يوم")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        stamp = str(data.get("date") or data.get("generated_at") or "")
        when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        age_h = (datetime.now(timezone.utc) - when).total_seconds() / 3600
    except (OSError, ValueError, TypeError):
        return _check("آخر دورة تطوير ليلية", "red",
                      "سجل آخر دورة مش مقروء",
                      "امسح brain/proposals/last_cycle.json وسيب "
                      "الدورة الليلية تعيد بناءه")
    if age_h > 48:
        return _check("آخر دورة تطوير ليلية", "red",
                      "آخر دورة كانت من %.0f ساعة — الدورة الليلية "
                      "واقفة" % age_h,
                      "اتأكد إن مهمة \"Ramalah Nightly Review\" متسجلة "
                      "وبتشتغل 03:00 كل يوم")
    return _check("آخر دورة تطوير ليلية", "green",
                  "آخر دورة من %.0f ساعة" % age_h)


def run_doctor(root: Path | str | None = None) -> dict:
    """Run diagnosis probes + install-state checks. Never raises."""
    root = Path(root) if root is not None else _JARVIS_ROOT
    checks: list[dict] = []
    if run_diagnosis is not None:
        try:
            diag = run_diagnosis(root)
            for probe in diag["probes"]:
                checks.append(_check(probe["name_ar"], probe["status"],
                                     probe["detail_ar"], probe["fix_ar"]))
        except Exception as exc:  # noqa: BLE001 — diagnosis never kills doctor
            checks.append(_check("التشخيص", "red",
                                 "البروبات فشلت: %s" % exc,
                                 "شوف brain/diagnosis.py"))
    else:
        checks.append(_check("التشخيص", "red",
                             "brain/diagnosis.py مش قابل للاستيراد",
                             "أعد نسخ ملفات Batch D من حزمة الإعداد"))
    for fn in (_check_python, _check_venv, _check_vault, _check_lessons,
               _check_self_upgrade_config, _check_last_cycle):
        try:
            checks.append(fn(root))
        except Exception as exc:  # noqa: BLE001 — a check never kills doctor
            checks.append(_check(fn.__name__, "red",
                                 "الفحص نفسه فشل: %s" % exc, ""))
    checks.append(_check_file(
        root, "brain/zaky-nightly.bat", "مهمة المراجعة الليلية (.bat)",
        "أعد نسخ brain/zaky-nightly.bat من حزمة الإعداد"))
    checks.append(_check_file(
        root, "routines/morning_brief.py", "الملخص الصباحي",
        "أعد نسخ routines/morning_brief.py من حزمة الإعداد"))
    counts = {"green": 0, "red": 0, "na": 0}
    for check in checks:
        counts[check["status"]] = counts.get(check["status"], 0) + 1
    return {"generated_at": datetime.now(timezone.utc).isoformat(),
            "root": str(root), "checks": checks,
            "green": counts["green"], "red": counts["red"],
            "na": counts["na"], "ok": counts["red"] == 0}


def format_report(result: dict) -> str:
    """Plain-Arabic report: one line per check, fix per red item."""
    marks = {"green": "[✓]", "red": "[✗]", "na": "[—]"}
    lines = ["فحص صحة رمالة — %s"
             % result["generated_at"][:16].replace("T", " "),
             "أخضر: %d  أحمر: %d  غير applicable: %d" % (
                 result["green"], result["red"], result["na"])]
    for check in result["checks"]:
        lines.append("%s %s: %s" % (marks[check["status"]],
                                    check["name_ar"], check["detail_ar"]))
        if check["status"] == "red" and check["fix_ar"]:
            lines.append("    إصلاح: %s" % check["fix_ar"])
    if result["ok"]:
        lines.append("كل الفحوصات خضرا — رمالة سليم.")
    else:
        lines.append("فيه %d مشكلة محتاجة إصلاح — شوف سطور «إصلاح» فوق."
                     % result["red"])
    return "\n".join(lines)


def _force_utf8() -> None:
    """FIX 2026-11-27: the Arabic report crashed with UnicodeEncodeError
    when stdout was not UTF-8 (plain `python brain\\doctor.py` on a
    Windows console). Reconfigure the streams so the doctor works
    without `python -X utf8`."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 — stream can't reconfigure: keep going
            pass


def main(argv: list[str] | None = None) -> int:
    _force_utf8()
    import argparse
    ap = argparse.ArgumentParser(
        description="Ramalah health check — plain-Arabic report.")
    ap.add_argument("--root", default=None,
                    help="jarvis root to check (default: this tree)")
    ap.add_argument("--json", action="store_true",
                    help="print the raw JSON instead of the Arabic report")
    args = ap.parse_args(argv)
    result = run_doctor(args.root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
