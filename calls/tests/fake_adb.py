#!/usr/bin/env python3
"""Fake `adb` for receptionist tests — a drop-in `adb` binary stand-in.

Usage (the test harness sets these env vars):
  FAKE_ADB_LOG     — file every invocation is appended to (one line each)
  FAKE_ADB_SCRIPT  — JSON file: {"telecom": [out1, out2, ...],
                                 "registry": "mCallState=0 ..."}
                     Each `shell dumpsys telecom` call pops the next entry;
                     once exhausted, the LAST entry repeats.
  FAKE_ADB_COUNT   — counter file (created/updated by this script)

Behaviour:
  * `shell dumpsys telecom`  -> next scripted telecom output
  * `shell dumpsys telephony.registry` -> FAKE_ADB_SCRIPT["registry"]
  * `shell input keyevent N` -> recorded in the log, exit 0
  * anything else            -> empty output, exit 0

The scripted outputs live in calls/tests/fake_adb_outputs.json (written
by the test harness per scenario). No network, no real device.
"""

import json
import os
import sys

LOG = os.environ.get("FAKE_ADB_LOG", "")
SCRIPT = os.environ.get("FAKE_ADB_SCRIPT", "")
COUNT = os.environ.get("FAKE_ADB_COUNT", "")


def _log(line: str) -> None:
    if LOG:
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def _load_script() -> dict:
    try:
        with open(SCRIPT, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _count() -> int:
    try:
        with open(COUNT, encoding="utf-8") as fh:
            return int(fh.read().strip() or "0")
    except (OSError, ValueError):
        return 0


def _set_count(n: int) -> None:
    if COUNT:
        with open(COUNT, "w", encoding="utf-8") as fh:
            fh.write(str(n))


def main() -> int:
    args = sys.argv[1:]
    _log("adb " + " ".join(args))
    if len(args) >= 3 and args[0] == "shell" and args[1] == "dumpsys":
        if args[2] == "telecom":
            script = _load_script()
            seq = script.get("telecom") or [""]
            n = _count()
            _set_count(n + 1)
            sys.stdout.write(seq[min(n, len(seq) - 1)])
            return 0
        if args[2] == "telephony.registry":
            script = _load_script()
            sys.stdout.write(script.get("registry", "mCallState=0\n"))
            return 0
    if len(args) >= 4 and args[:3] == ["shell", "input", "keyevent"]:
        return 0  # keyevent recorded in the log; pretend it worked
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
