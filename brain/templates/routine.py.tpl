#!/usr/bin/env python3
"""{{NAME}} — Zaky routine (generated from brain/templates/routine.py.tpl).

A scheduled routine: does one small job, prints one line of result,
never crashes the scheduler, never sends anything, never spends
anything. Stdlib only.

    python routines/{{NAME}}.py
    python routines/{{NAME}}.py --dry-run   # report only, change nothing
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent


def run(dry_run: bool = False) -> dict:
    """Do the routine's job. Returns {"ok": bool, "detail": str}."""
    # TODO (generated template): replace this body with the routine's
    # real work. Keep it small, stdlib-only, and honest: report what
    # actually happened, never what was hoped.
    return {"ok": True,
            "detail": "routine {{NAME}} ran (template body — fill me in)"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Zaky routine {{NAME}}.")
    ap.add_argument("--dry-run", action="store_true",
                    help="report only, change nothing")
    args = ap.parse_args(argv)
    result = run(dry_run=args.dry_run)
    print("[{{NAME}}] %s" % result["detail"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
