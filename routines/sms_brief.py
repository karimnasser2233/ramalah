#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""routines/sms_brief.py — "text me the brief" (v3 #22).

Sends the Morning Brief to Karim as an SMS from his own phone, for
the days Telegram is unavailable. Uses the EXISTING phone SMS path:
the phone sends on its own plan — no new service, no SIM cost, no
paid gateway.

How it sends (in order, first working method wins):
  1. The brain's phone_shell tool path is NOT available to a
     standalone routine, so this routine calls ADB directly — the
     same `adb shell` channel the phone-control module uses.
  2. `adb shell am start -a android.intent.action.SENDTO -d sms:<number>
     --es sms_body "<brief>"` opens the Messages app with the text
     ready, then `adb shell input keyevent 66` (Enter) sends it.
     This needs: phone connected (USB or wireless ADB), screen
     unlocked, Messages as the default SMS app. It is the standard
     no-root ADB way to send an SMS from the phone itself.
  3. On ANY failure: fall back to Telegram (the normal brief route)
     and log "SMS failed: <reason>" — the brief is never silently
     lost. Use --telegram-fallback/--no-telegram-fallback to control
     this; default is ON.

Recipient: KARIM_PHONE in the .env file, else +20 1067608900
(Karim's WhatsApp Business number, from the standing record).
The brief text is capped at 900 chars (multi-part SMS) and built
by routines/morning_brief.py build_brief() — this routine never
re-implements the brief.

HONEST NOTE: SMS sending via ADB intent is UNTESTED on Karim's real
phone (no live run yet). The first run should be watched: if the
Messages app opens but nothing sends, the Enter keyevent needs to
be replaced by a tap on the on-screen send button (coordinates vary
by phone — that is a follow-up, not a silent fix). Run with
--dry-run first: it prints the SMS text and the exact ADB commands
without running them.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent
sys.path.insert(0, str(_JARVIS_ROOT / "routines"))
sys.path.insert(0, str(_JARVIS_ROOT / "brain"))

try:
    from morning_brief import build_brief  # noqa: E402
except Exception:  # noqa: BLE001
    def build_brief():  # type: ignore
        return "الملخص الصباحي غير متاح (morning_brief.py missing)."

try:
    from zaky_notify import send_telegram  # noqa: E402
except Exception:  # noqa: BLE001
    def send_telegram(text: str) -> bool:  # type: ignore
        print("[sms-brief] WARNING: zaky_notify unavailable — "
              "Telegram fallback skipped.", file=sys.stderr)
        return False

DEFAULT_PHONE = "+201067608900"
ADB_WINDOWS = r"C:\platform-tools\adb.exe"
MAX_SMS_CHARS = 900


def _read_dotenv_phone():
    """KARIM_PHONE from the .env file (same place keys live)."""
    for base in (Path.home() / ".config", Path(__file__).resolve().parent):
        pass
    local_app = __import__("os").environ.get("LOCALAPPDATA", "")
    candidates = []
    if local_app:
        candidates.append(Path(local_app) / "hermes" / ".env")
    candidates.append(_JARVIS_ROOT / "brain" / ".env")
    for path in candidates:
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("KARIM_PHONE="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
        except OSError:
            continue
    return ""


def _adb_path():
    if Path(ADB_WINDOWS).exists():
        return ADB_WINDOWS
    return shutil.which("adb")


def _adb_shell(adb, *args, timeout=20):
    proc = subprocess.run([adb, "shell"] + list(args),
                          capture_output=True, timeout=timeout)
    return proc.returncode, proc.stdout.decode(errors="replace"), \
        proc.stderr.decode(errors="replace")


def send_sms_via_adb(adb, number, text):
    """Send one SMS via the SENDTO intent + Enter. Returns (ok, note)."""
    rc, _out, err = _adb_shell(adb, "am", "start", "-a",
                               "android.intent.action.SENDTO",
                               "-d", "sms:%s" % number,
                               "--es", "sms_body", text)
    if rc != 0:
        return False, "SENDTO intent failed (rc=%s): %s" % (rc, err.strip()[:200])
    rc2, _o2, err2 = _adb_shell(adb, "input", "keyevent", "66")
    if rc2 != 0:
        return False, ("Messages app opened but Enter keyevent failed "
                       "(rc=%s): %s — the SMS is drafted on the phone, "
                       "send it by hand." % (rc2, err2.strip()[:200]))
    return True, ("SMS intent sent via ADB (Messages app opened, Enter "
                  "pressed). Verify on the phone — first live run is "
                  "untested; if nothing arrives, the send button needs "
                  "a tap instead of Enter.")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Text Karim the Morning Brief by SMS (v3 #22).")
    ap.add_argument("--to", default="",
                    help="recipient number (default: KARIM_PHONE or +201067608900)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the SMS text + ADB commands, send nothing")
    ap.add_argument("--no-telegram-fallback", action="store_true",
                    help="do NOT fall back to Telegram on SMS failure")
    args = ap.parse_args(argv)

    brief = build_brief()
    sms_text = brief[:MAX_SMS_CHARS]
    number = args.to.strip() or _read_dotenv_phone() or DEFAULT_PHONE
    print("To: %s" % number)
    print("SMS text (%d chars):\n%s" % (len(sms_text), sms_text))

    adb = _adb_path()
    commands = [
        ["adb", "shell", "am", "start", "-a",
         "android.intent.action.SENDTO", "-d", "sms:" + number,
         "--es", "sms_body", sms_text],
        ["adb", "shell", "input", "keyevent", "66"],
    ]
    if args.dry_run:
        print("\n[dry-run] ADB commands that would run:")
        for cmd in commands:
            print("  " + " ".join(cmd))
        return 0
    if not adb:
        print("[sms-brief] ERROR: adb not found (no phone path).",
              file=sys.stderr)
        if not args.no_telegram_fallback:
            ok = send_telegram(brief + "\n\n(SMS failed: adb not found — sent via Telegram.)")
            print("[sms-brief] Telegram fallback: %s" % ("sent" if ok else "FAILED"))
            return 0 if ok else 1
        return 1
    ok, note = send_sms_via_adb(adb, number, sms_text)
    print("[sms-brief] %s" % note)
    if ok:
        print(json.dumps({"ok": True, "via": "sms-adb", "to": number},
                         ensure_ascii=False))
        return 0
    print("[sms-brief] SMS failed.", file=sys.stderr)
    if not args.no_telegram_fallback:
        ok2 = send_telegram(brief + "\n\n(SMS failed — sent via Telegram.)")
        print("[sms-brief] Telegram fallback: %s" % ("sent" if ok2 else "FAILED"))
        return 0 if ok2 else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
