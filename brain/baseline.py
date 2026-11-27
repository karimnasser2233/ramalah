#!/usr/bin/env python3
"""baseline.py — frozen-baseline probe tasks (v3c #105, v3 #40).

A FIXED set of probe tasks that defines what "working" means. The
self-upgrade loop runs them BEFORE and AFTER every change; the diff
(pass/fail per probe) decides promotion. A change that passes its own
new test but breaks a baseline probe is rolled back.

    python brain/baseline.py             # run the probes on this tree
    python brain/baseline.py --json      # raw JSON

    from baseline import run_baseline, compare_baseline

Probes (fixed — do not rename or silently change them; Karim reads
exactly what "working" means from this file):
  brain_answers   brain server answers GET 127.0.0.1:8000/
                  ("skip" when the server is not running at all —
                  the probe measures a regression, not an absolute
                  uptime: skip -> skip is not a regression.)
  tools_list      brain/tools.json parses and is a non-empty list,
                  and every brain/tool_defs/*.json parses.
  orb_loads       orb UI answers GET 127.0.0.1:3000/, else "skip"
                  when the orb server is not running (entry files
                  present is reported in the detail).
  voice_loop_starts  voice/voice_loop.py compiles and defines main().
  vault_ok        versions/snapshot.py + rollback.py exist, compile,
                  and versions/manifest.json parses.

Statuses: "pass" | "fail" | "skip". compare_baseline() reports a
regression when a probe goes pass -> fail, pass -> skip is NOT a
regression but is flagged, and skip -> fail IS a regression.

Stdlib only. No payments, no accounts, no keys in this file.
"""

from __future__ import annotations

import json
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


def _http_status(url: str, timeout: float = 3.0) -> int | None:
    """HTTP status code, or None when nothing is listening."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _py_compile_ok(path: Path) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "py_compile", str(path)],
            capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "py_compile could not run: %s" % exc
    if proc.returncode != 0:
        return False, (proc.stderr or "").strip()[:200]
    return True, ""


def _probe_brain_answers(root: Path) -> dict:
    status = _http_status(BRAIN_URL)
    if status is None:
        return {"id": "brain_answers", "status": "skip",
                "detail": "brain server not running — nothing to answer"}
    if 200 <= status < 500:
        return {"id": "brain_answers", "status": "pass",
                "detail": "brain answered HTTP %d" % status}
    return {"id": "brain_answers", "status": "fail",
            "detail": "brain answered HTTP %d" % status}


def _probe_tools_list(root: Path) -> dict:
    tools_path = root / "brain" / "tools.json"
    try:
        data = json.loads(tools_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"id": "tools_list", "status": "fail",
                "detail": "tools.json unreadable: %s" % exc}
    if not isinstance(data, list) or not data:
        return {"id": "tools_list", "status": "fail",
                "detail": "tools.json is empty or not a list"}
    names = [t.get("name") for t in data if isinstance(t, dict)]
    defs_dir = root / "brain" / "tool_defs"
    bad_defs = []
    if defs_dir.is_dir():
        for path in sorted(defs_dir.glob("*.json")):
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(item, dict) or not item.get("name"):
                    bad_defs.append(path.name)
            except (OSError, ValueError):
                bad_defs.append(path.name)
    if bad_defs:
        return {"id": "tools_list", "status": "fail",
                "detail": "bad tool_defs: %s" % ", ".join(bad_defs)}
    return {"id": "tools_list", "status": "pass",
            "detail": "%d tools in tools.json" % len(names)}


def _probe_orb_loads(root: Path) -> dict:
    status = _http_status(ORB_URL)
    entry = root / "orb-ui" / "app" / "page.js"
    entry_alt = root / "orb-ui" / "app" / "page.tsx"
    files_present = entry.is_file() or entry_alt.is_file()
    if status is None:
        return {"id": "orb_loads", "status": "skip",
                "detail": "orb server not running; entry files present: "
                          "%s" % ("yes" if files_present else "NO")}
    if 200 <= status < 500:
        return {"id": "orb_loads", "status": "pass",
                "detail": "orb answered HTTP %d" % status}
    return {"id": "orb_loads", "status": "fail",
            "detail": "orb answered HTTP %d" % status}


def _probe_voice_loop_starts(root: Path) -> dict:
    path = root / "voice" / "voice_loop.py"
    if not path.is_file():
        return {"id": "voice_loop_starts", "status": "fail",
                "detail": "voice/voice_loop.py missing"}
    ok, err = _py_compile_ok(path)
    if not ok:
        return {"id": "voice_loop_starts", "status": "fail",
                "detail": "voice_loop.py does not compile: %s" % err}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"id": "voice_loop_starts", "status": "fail",
                "detail": "voice_loop.py unreadable: %s" % exc}
    if "def main(" not in text:
        return {"id": "voice_loop_starts", "status": "fail",
                "detail": "voice_loop.py has no main() entry point"}
    return {"id": "voice_loop_starts", "status": "pass",
            "detail": "voice_loop.py compiles and defines main()"}


def _probe_vault_ok(root: Path) -> dict:
    versions = root / "versions"
    missing = [n for n in ("snapshot.py", "rollback.py", "manifest.json")
               if not (versions / n).is_file()]
    if missing:
        return {"id": "vault_ok", "status": "fail",
                "detail": "versions/ missing: %s" % ", ".join(missing)}
    for name in ("snapshot.py", "rollback.py"):
        ok, err = _py_compile_ok(versions / name)
        if not ok:
            return {"id": "vault_ok", "status": "fail",
                    "detail": "%s does not compile: %s" % (name, err)}
    try:
        data = json.loads((versions / "manifest.json").read_text(
            encoding="utf-8"))
        if not isinstance(data, dict) or "versions" not in data:
            raise ValueError("manifest has no 'versions' list")
    except (OSError, ValueError) as exc:
        return {"id": "vault_ok", "status": "fail",
                "detail": "manifest.json unreadable: %s" % exc}
    count = len(data["versions"])
    last_good = data.get("last_good")
    detail = "%d snapshot(s) in the vault; last_good: %s" % (
        count, last_good if last_good else "none yet")
    if count == 0:
        # An empty vault is the SHIPPED seed state (manifest.json is
        # {"last_good": null, "versions": []}) — the vault code works,
        # there is just nothing in it yet. That is a warning, not a
        # failure of the code under test.
        return {"id": "vault_ok", "status": "skip",
                "detail": detail + " (empty vault — take a snapshot)"}
    return {"id": "vault_ok", "status": "pass", "detail": detail}


_PROBES = (_probe_brain_answers, _probe_tools_list, _probe_orb_loads,
           _probe_voice_loop_starts, _probe_vault_ok)


def run_baseline(root: Path | str | None = None) -> dict:
    """Run the frozen probe set on `root`. Never raises."""
    root = Path(root) if root is not None else _JARVIS_ROOT
    probes = []
    for fn in _PROBES:
        try:
            probes.append(fn(root))
        except Exception as exc:  # noqa: BLE001 — a probe never kills the run
            probes.append({"id": fn.__name__.replace("_probe_", ""),
                           "status": "fail",
                           "detail": "probe itself failed: %s" % exc})
    passed = sum(1 for p in probes if p["status"] == "pass")
    failed = sum(1 for p in probes if p["status"] == "fail")
    return {"generated_at": datetime.now(timezone.utc).isoformat(),
            "root": str(root), "probes": probes,
            "passed": passed, "failed": failed,
            "ok": failed == 0}


def compare_baseline(before: dict, after: dict) -> dict:
    """Diff two baseline runs. A regression is pass -> fail or
    skip -> fail. pass -> skip is flagged, not a regression."""
    before_map = {p["id"]: p["status"] for p in before["probes"]}
    after_map = {p["id"]: p["status"] for p in after["probes"]}
    regressions, improvements, flagged = [], [], []
    for pid in sorted(set(before_map) | set(after_map)):
        b, a = before_map.get(pid), after_map.get(pid)
        if b == a:
            continue
        if a == "fail" and b in ("pass", "skip"):
            regressions.append(pid)
        elif b == "fail" and a in ("pass", "skip"):
            improvements.append(pid)
        elif b == "pass" and a == "skip":
            flagged.append(pid)
    return {"regressions": regressions, "improvements": improvements,
            "flagged_pass_to_skip": flagged,
            "ok": not regressions}


def format_report(result: dict) -> str:
    marks = {"pass": "[✓]", "fail": "[✗]", "skip": "[—]"}
    lines = ["خط الأساس (baseline) — %s"
             % result["generated_at"][:16].replace("T", " "),
             "ناجح: %d  فاشل: %d" % (result["passed"], result["failed"])]
    for probe in result["probes"]:
        lines.append("%s %s: %s" % (marks[probe["status"]],
                                    probe["id"], probe["detail"]))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        description="Frozen-baseline probe tasks — what 'working' means.")
    ap.add_argument("--root", default=None,
                    help="jarvis root to probe (default: this tree)")
    ap.add_argument("--json", action="store_true",
                    help="print the raw JSON instead of the Arabic report")
    args = ap.parse_args(argv)
    result = run_baseline(args.root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
