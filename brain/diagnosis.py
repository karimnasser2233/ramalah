#!/usr/bin/env python3
"""diagnosis.py — Ramalah self-diagnosis probes (v3c #101).

Runs BEFORE every self-upgrade cycle so proposals are grounded in
measured state instead of vibes. Each probe returns green / red /
na (not applicable on this machine) plus a one-line fix suggestion
in Arabic.

    python brain/diagnosis.py            # Arabic report on stdout
    python -m brain.diagnosis            # same (from the jarvis root)

    from diagnosis import run_diagnosis  # run_diagnosis(root) -> dict

Probes (all stdlib, never raise, never print a secret):
  brain            GET 127.0.0.1:8000/ — is the brain server answering?
  orb              GET 127.0.0.1:3000/ — is the orb UI answering?
  voice            voice_loop.py process running?
  watcher          receptionist watcher + call agent processes running?
  gateway          Hermes Telegram gateway configured + running?
                   (token presence is checked by NAME only — the value
                   is never read, printed or logged.)
  scheduled_tasks  Windows schtasks entries "Ramalah *" present?
                   (Windows only — "na" anywhere else.)
  disk             free disk space on the jarvis drive.
  keys             free-API key NAMES present in .env / environment?
                   (names only — values are never read.)

Stdlib only. No payments, no accounts, no keys in this file.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent

BRAIN_URL = "http://127.0.0.1:8000/"
ORB_URL = "http://127.0.0.1:3000/"
# Key NAMES only. Values are never read, never printed, never logged.
_KEY_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY",
              "TELEGRAM_BOT_TOKEN")
_DISK_RED_GB = 2.0


def _http_up(url: str, timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _force_utf8() -> None:
    """FIX 2026-11-27: same as doctor.py — the Arabic report crashed
    with UnicodeEncodeError on a non-UTF-8 Windows console."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 — stream can't reconfigure: keep going
            pass


def _process_running(patterns: list[str]) -> dict[str, bool]:
    """True per pattern when a process command line contains it.

    Windows: tasklist shows IMAGE names only — never script names, so
    searching it for "voice_loop.py" always missed (the 27 Nov 2026
    false negatives for the voice loop + receptionist watcher).
    Match the full command line via PowerShell CIM instead, with
    tasklist as a fallback for image-name patterns (e.g. "hermes").
    Anything else: scan /proc cmdlines (Linux) with a pgrep fallback.
    Never raises; unknown platform -> False.
    """
    found = {p: False for p in patterns}
    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Process | "
                 "Select-Object -ExpandProperty CommandLine"],
                capture_output=True, text=True, errors="replace",
                timeout=20)
            text = (proc.stdout or "").lower()
            for pat in patterns:
                if pat.lower() in text:
                    found[pat] = True
            if any(found.values()):
                return found
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            proc = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                text=True, errors="replace", timeout=15)
            text = (proc.stdout or "").lower()
            for pat in patterns:
                if pat.lower() in text:
                    found[pat] = True
            return found
        except (OSError, subprocess.SubprocessError):
            return found
    # Linux / VM: pgrep first, /proc scan as fallback.
    try:
        proc = subprocess.run(["pgrep", "-af", "python"],
                              capture_output=True, text=True, timeout=15)
        text = proc.stdout or ""
        for pat in patterns:
            if pat in text:
                found[pat] = True
        if any(found.values()):
            return found
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc_dir = Path("/proc")
        if proc_dir.is_dir():
            for entry in proc_dir.iterdir():
                if not entry.name.isdigit():
                    continue
                try:
                    cmd = (entry / "cmdline").read_bytes().decode(
                        "utf-8", errors="replace")
                except OSError:
                    continue
                for pat in patterns:
                    if pat in cmd:
                        found[pat] = True
    except OSError:
        pass
    return found


def _probe(name: str, name_ar: str, status: str, detail_ar: str,
           fix_ar: str = "") -> dict:
    return {"id": name, "name_ar": name_ar, "status": status,
            "detail_ar": detail_ar, "fix_ar": fix_ar}


def _probe_brain(root: Path) -> dict:
    if _http_up(BRAIN_URL):
        return _probe("brain", "المخ (brain server)", "green",
                      "المخ بيرد على 127.0.0.1:8000")
    return _probe("brain", "المخ (brain server)", "red",
                  "المخ مش بيرد على 127.0.0.1:8000",
                  "شغّل brain\\zaky-brain.bat من اللابتوب، ولو استمر "
                  "شوف brain\\files.log وآخر سطر خطأ فيه")


def _probe_orb(root: Path) -> dict:
    if _http_up(ORB_URL):
        return _probe("orb", "الواجهة (orb)", "green",
                      "الواجهة بترد على 127.0.0.1:3000")
    return _probe("orb", "الواجهة (orb)", "red",
                  "الواجهة مش بترد على 127.0.0.1:3000",
                  "شغّل orb-ui\\zaky-orb.bat من اللابتوب")


def _probe_voice(root: Path) -> dict:
    running = _process_running(["voice_loop.py"])
    if running["voice_loop.py"]:
        return _probe("voice", "حلقة الصوت (voice loop)", "green",
                      "حلقة الصوت شغالة")
    return _probe("voice", "حلقة الصوت (voice loop)", "red",
                  "حلقة الصوت مش شغالة دلوقتي",
                  "شغّل voice\\zaky-voice.bat من اللابتوب")


def _probe_watcher(root: Path) -> dict:
    # The "watcher pair": the receptionist watcher
    # (calls/zaky_receptionist.py) + the call driver
    # (calls/call_agent.py). Both must be alive for calls to work.
    running = _process_running(["zaky_receptionist.py", "call_agent.py"])
    missing = [p for p, ok in running.items() if not ok]
    if not missing:
        return _probe("watcher", "مراقب المكالمات (watcher pair)", "green",
                      "المراقب وسائق المكالمات شغالين")
    return _probe("watcher", "مراقب المكالمات (watcher pair)", "red",
                  "مش شغال: %s" % ", ".join(missing),
                  "شغّل calls\\zaky-receptionist.bat من اللابتوب")


def _probe_gateway(root: Path) -> dict:
    # Gateway = the Hermes Telegram gateway (@ZakyKarimBot, live since
    # 26 Nov 2026). Configured = a TELEGRAM_BOT_TOKEN name exists in
    # the hermes .env; running = a hermes process is alive.
    token_set = False
    env_path = Path(os.environ.get(
        "LOCALAPPDATA", "")) / "hermes" / ".env" if os.name == "nt" else None
    names_found = set()
    if env_path is not None and env_path.is_file():
        try:
            for line in env_path.read_text(
                    encoding="utf-8", errors="replace").splitlines():
                name = line.split("=", 1)[0].strip()
                if name:
                    names_found.add(name)
        except OSError:
            pass
    if "TELEGRAM_BOT_TOKEN" in names_found or \
            "TELEGRAM_BOT_TOKEN" in os.environ:
        token_set = True
    running = _process_running(["hermes"])
    if token_set and running["hermes"]:
        return _probe("gateway", "بوابة تليجرام (gateway)", "green",
                      "بوابة تليجرام مظبوطة وشغالة")
    if token_set:
        return _probe("gateway", "بوابة تليجرام (gateway)", "red",
                      "التوكن موجود بس عملية hermes مش شغالة",
                      "شغّل بوابة Hermes من اللابتوب (hermes gateway)")
    return _probe("gateway", "بوابة تليجرام (gateway)", "red",
                  "مفيش TELEGRAM_BOT_TOKEN مظبوط",
                  "كمّل إعداد Hermes من اللابتوب — التوكن بيتسجّل هناك، "
                  "مش هنا")


def _probe_scheduled_tasks(root: Path) -> dict:
    if os.name != "nt":
        return _probe("scheduled_tasks", "المهام المجدولة", "na",
                      "مش applicable هنا — المهام المجدولة ويندوز بس",
                      "")
    try:
        proc = subprocess.run(
            ["schtasks", "/query", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=20)
        text = proc.stdout or ""
        want = ["Ramalah Morning Brief", "Ramalah Nightly Review"]
        missing = [t for t in want if t not in text]
        if not missing:
            return _probe("scheduled_tasks", "المهام المجدولة", "green",
                          "مهام الصبح والمراجعة الليلية متسجلة")
        return _probe("scheduled_tasks", "المهام المجدولة", "red",
                      "ناقص: %s" % ", ".join(missing),
                      "شغّل zaky-setup-all.bat كمسؤول (Run as "
                      "administrator) عشان يسجّل المهام")
    except (OSError, subprocess.SubprocessError):
        return _probe("scheduled_tasks", "المهام المجدولة", "red",
                      "مقدرتش أقرأ المهام المجدولة",
                      "افتح Task Scheduler وشوف مهام Ramalah بنفسك")


def _probe_disk(root: Path) -> dict:
    try:
        usage = shutil.disk_usage(str(root))
        free_gb = usage.free / (1024 ** 3)
        if free_gb >= _DISK_RED_GB:
            return _probe("disk", "مساحة القرص", "green",
                          "فاضي %.1f GB" % free_gb)
        return _probe("disk", "مساحة القرص", "red",
                      "فاضي %.1f GB بس — قليل" % free_gb,
                      "شغّل الصيانة الأسبوعية (routines\\"
                      "zaky-maintenance.bat) ونضّف الملفات المؤقتة")
    except OSError:
        return _probe("disk", "مساحة القرص", "red",
                      "مقدرتش أقيس مساحة القرص",
                      "اتأكد إن قرص رمالة متوصّل ومتاح")


def _probe_keys(root: Path) -> dict:
    # Names only — values are never read.
    present: list[str] = []
    missing: list[str] = []
    env_names = set(os.environ)
    dotenv_names: set[str] = set()
    for candidate in (root / ".env", _HERE / ".env",
                      Path(os.environ.get("LOCALAPPDATA", ""))
                      / "hermes" / ".env"):
        try:
            if candidate.is_file():
                for line in candidate.read_text(
                        encoding="utf-8", errors="replace").splitlines():
                    name = line.split("=", 1)[0].strip()
                    if name:
                        dotenv_names.add(name)
        except OSError:
            continue
    have = env_names | dotenv_names
    # FIX 2026-11-27: the Gemini key ships as GOOGLE_API_KEY in the
    # real .env; GEMINI_API_KEY is an accepted alias for the same key.
    # Either name satisfies the Gemini-key requirement (the doctor used
    # to demand GEMINI_API_KEY and report red while GOOGLE_API_KEY was SET).
    gemini_ok = bool({"GOOGLE_API_KEY", "GEMINI_API_KEY"} & have)
    for name in _KEY_NAMES:
        ok = gemini_ok if name == "GEMINI_API_KEY" else name in have
        if ok:
            present.append(name)
        else:
            missing.append(name)
    if not missing:
        return _probe("keys", "المفاتيح المجانية", "green",
                      "كل أسماء المفاتيح موجودة (%d)" % len(present))
    if present:
        return _probe("keys", "المفاتيح المجانية", "red",
                      "ناقص: %s" % ", ".join(missing),
                      "أضف المفاتيح الناقصة من اللابتوب — القيم نفسها "
                      "مبتتكتبش هنا أبداً")
    return _probe("keys", "المفاتيح المجانية", "red",
                  "مفيش أي مفتاح متسجّل",
                  "كمّل إعداد المفاتيح المجانية من اللابتوب "
                  "(Gemini + Groq + Telegram)")


_PROBES = (_probe_brain, _probe_orb, _probe_voice, _probe_watcher,
           _probe_gateway, _probe_scheduled_tasks, _probe_disk,
           _probe_keys)


def run_diagnosis(root: Path | str | None = None) -> dict:
    """Run every probe. Never raises; a probe that errors reports red."""
    root = Path(root) if root is not None else _JARVIS_ROOT
    probes = []
    for fn in _PROBES:
        try:
            probes.append(fn(root))
        except Exception as exc:  # noqa: BLE001 — a probe never kills the run
            probes.append(_probe(fn.__name__.replace("_probe_", ""),
                                 fn.__name__, "red",
                                 "البروب نفسه فشل: %s" % exc,
                                 "شوف ملف brain/diagnosis.py"))
    counts = {"green": 0, "red": 0, "na": 0}
    for probe in probes:
        counts[probe["status"]] = counts.get(probe["status"], 0) + 1
    return {"generated_at": datetime.now(timezone.utc).isoformat(),
            "root": str(root), "probes": probes,
            "green": counts["green"], "red": counts["red"],
            "na": counts["na"],
            "ok": counts["red"] == 0}


def format_report(result: dict) -> str:
    """One plain-Arabic line per probe: green/red + fix per red item."""
    marks = {"green": "[✓]", "red": "[✗]", "na": "[—]"}
    lines = ["تشخيص رمالة — %s" % result["generated_at"][:16].replace("T", " "),
             "أخضر: %d  أحمر: %d  غير applicable: %d" % (
                 result["green"], result["red"], result["na"])]
    for probe in result["probes"]:
        lines.append("%s %s: %s" % (marks[probe["status"]],
                                    probe["name_ar"], probe["detail_ar"]))
        if probe["status"] == "red" and probe["fix_ar"]:
            lines.append("    إصلاح: %s" % probe["fix_ar"])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    _force_utf8()
    import argparse
    ap = argparse.ArgumentParser(
        description="Ramalah diagnosis probes — plain-Arabic health report.")
    ap.add_argument("--root", default=None,
                    help="jarvis root to diagnose (default: this tree)")
    ap.add_argument("--json", action="store_true",
                    help="print the raw JSON instead of the Arabic report")
    args = ap.parse_args(argv)
    # Emergency stop (scope #174): the diagnosis CLI is the first step
    # of the autonomous loop, so a frozen machine does not run it.
    # (run_diagnosis() itself stays callable — the doctor needs it
    # even while frozen, because a health check is not self-improvement.)
    # Loaded by file path so the check works however this script is
    # invoked — as a script or as a module.
    try:
        import importlib.util
        _spec = importlib.util.spec_from_file_location(
            "_zaky_freeze", str(_HERE / "freeze.py"))
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        if _mod.is_frozen():
            print("التشخيص: مجمّد (FROZEN) — التطوير الذاتي متوقف لحد "
                  "ما كريم يفك التجميد "
                  "(python brain/freeze.py --unfreeze).")
            return 0
    except Exception:  # noqa: BLE001 — a missing freeze module = not frozen
        pass
    result = run_diagnosis(args.root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
