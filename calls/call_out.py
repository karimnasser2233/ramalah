#!/usr/bin/env python3
"""
call_out.py — Ramalah OUTBOUND dialer (Karim's own phone, his own number).

Dials a number from Karim's Nothing Phone 1 via adb, waits for the call
to connect, talks to the callee through the EXISTING call_agent audio
pipeline (VB-Cable / Phone Link — STT faster-whisper, brain zaky_brain
persona="outbound", TTS Piper), hangs up, saves the outcome to
calls/messages.json, and notifies Karim on Telegram + spoken on the
laptop speakers.

    python call_out.py <number> <purpose>
    python call_out.py +201111111111 "متابعة الشقة في الشيخ زايد"
    python call_out.py 01111111111 "تأكيد موعد" --adb C:\\platform-tools\\adb.exe

Flow:
  1. Validate the number FIRST (validate_number) — invalid / emergency
     numbers exit 2 WITHOUT any adb call.
  2. Dial: `adb shell am start -a android.intent.action.CALL -d tel:<n>`
     (adb failure -> outcome "dial_failed", exit 1).
  3. Wait up to 30 s (poll every 2 s) for the call to become ACTIVE /
     OFFHOOK. If it goes back to IDLE, or the 30 s cap hits, the outcome
     is "no_answer" / "busy" / "unreachable" (best effort from the dump;
     "no_answer" when the dump cannot distinguish) — recorded + Telegram
     ("📞 اتصال صادر — <number>: لم يرد / مشغول"), keyevent 6 if the
     phone is still ringing/dialing, exit 0. Never blocks forever.
  4. Conversation (ACTIVE only): call_agent.run_receptionist_conversation
     with persona="outbound", purpose-based Arabic greeting, 5-minute cap,
     is_call_active = dumpsys state not IDLE. Ends on goodbye / hangup /
     timeout; a polite closing is spoken unless already hung up.
  5. Hang up with `adb shell input keyevent 6` if still connected.
  6. Record to calls/messages.json:
     {"direction": "outbound", "time": "Cairo ISO",
      "caller_number": "<dialed>", "caller_name": "<callee if captured>",
      "purpose": "<purpose>", "outcome": "connected|no_answer|busy|"
      "unreachable|dial_failed", "summary": "...", "transcript": [...]}
     (same shape as inbound entries, plus direction + purpose + outcome;
     inbound entries have no direction field — the dashboard treats a
     missing direction as inbound). Telegram summary:
     "📞 اتصال صادر إلى <number> الساعة <HH:MM>: <summary>".

Safety rules (hard):
  * NEVER dials emergency numbers (112, 122, 123, 180, 911, 999),
    short service numbers (< 9 digits), or anything with letters.
  * NEVER crashes: every adb / IO / conversation failure logs to stderr
    and the script exits cleanly (2 = bad number, 1 = dial failed,
    0 = everything else, including no-answer).
  * The callee's number is never printed to stdout — it appears only in
    calls/messages.json and in the Telegram message to Karim.

Reuse (from calls/zaky_receptionist.py — same package, same patterns):
  * append_message / _now_cairo / _adb_shell / _adb_keyevent /
    _default_adb / _parse_registry are imported from it when available
    (local fallbacks below if that import ever fails).
  * Call-state parsing extends its _parse_telecom with the outgoing
    states ACTIVE and DIALING, which the inbound watcher never sees.

Injection points for tests (module attributes — set them before
calling main(); all default to None = real behaviour):
  * RECORD_FN(device) -> bytes (PCM) or str (already-transcribed text)
  * TRANSCRIBE_FN(wav_path) -> str
  * SPEAK_FN(text) -> None
  * BRAIN_FN(text, state) -> str   (replaces the loaded brain entirely)
  When all three audio functions are set, no sounddevice / Piper /
  Whisper is needed at all. The Telegram/speech notify goes through the
  zaky_notify MODULE (zaky_notify.send_telegram / zaky_notify.speak), so
  a test can monkeypatch those attributes; no network is ever hit in
  tests.

Free / local only. Stdlib + already-installed deps. No payments, no
new accounts, no secrets in code or logs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9 — not expected on the laptop
    ZoneInfo = None  # type: ignore

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent
sys.path.insert(0, str(_HERE))            # calls/ — call_agent, zaky_brain
sys.path.insert(0, str(_JARVIS_ROOT / "brain"))  # brain/ — zaky_notify

try:
    import zaky_notify  # noqa: E402
except Exception:  # noqa: BLE001 — notify must never kill the dialer
    class _NoNotify:  # fallback stubs (same "never raise" contract)
        @staticmethod
        def send_telegram(text: str) -> bool:
            print("[call-out] WARNING: zaky_notify unavailable — "
                  "Telegram skipped.", file=sys.stderr)
            return False

        @staticmethod
        def speak(text: str) -> bool:
            print("[call-out] WARNING: zaky_notify unavailable — "
                  "speech skipped.", file=sys.stderr)
            return False

    zaky_notify = _NoNotify()  # type: ignore

# Reuse the receptionist's adb / file helpers (same package). Fallbacks
# below keep this module working even if that import ever fails.
try:
    from zaky_receptionist import (  # noqa: E402
        _adb_keyevent,
        _adb_shell,
        _default_adb,
        _now_cairo,
        _parse_registry,
        append_message,
    )
except Exception:  # noqa: BLE001 — fall back to local copies
    def _now_cairo() -> datetime:  # type: ignore[no-redef]
        try:
            if ZoneInfo is not None:
                return datetime.now(ZoneInfo("Africa/Cairo"))
        except Exception:
            pass
        return datetime.now()

    def append_message(path: Path, entry: dict) -> bool:  # type: ignore[no-redef]
        try:
            messages: list = []
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    messages = data
            messages.append(entry)
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(messages, ensure_ascii=False,
                                      indent=2), encoding="utf-8")
            tmp.replace(path)
            return True
        except (OSError, ValueError) as exc:
            print(f"[call-out] could not save message: {exc}",
                  file=sys.stderr)
            return False

    def _adb_shell(adb: str, *args: str, timeout: int = 15):  # type: ignore[no-redef]
        try:
            proc = subprocess.run([adb, "shell", *args],
                                  capture_output=True, timeout=timeout)
            if proc.returncode != 0:
                return None
            return proc.stdout.decode(errors="replace")
        except (OSError, subprocess.SubprocessError):
            return None

    def _adb_keyevent(adb: str, code: int) -> bool:  # type: ignore[no-redef]
        try:
            proc = subprocess.run(
                [adb, "shell", "input", "keyevent", str(code)],
                capture_output=True, timeout=15)
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _default_adb() -> str:  # type: ignore[no-redef]
        if os.name == "nt" and Path(
                r"C:\platform-tools\adb.exe").exists():
            return r"C:\platform-tools\adb.exe"
        return shutil.which("adb") or "adb"

    def _parse_registry(out: str):  # type: ignore[no-redef]
        if not out:
            return "IDLE", ""
        m = re.search(r"mCallState=(\d)", out)
        code = int(m.group(1)) if m else 0
        state = {1: "RINGING", 2: "OFFHOOK"}.get(code, "IDLE")
        number = ""
        m_num = re.search(r"mCallIncomingNumber=(\+?[\d][\d\s\-]{5,})", out)
        if m_num:
            number = re.sub(r"[\s\-]", "", m_num.group(1))
        return state, number


# ---------------------------------------------------------------------------
# Test injection points (see module docstring). None = real behaviour.
# ---------------------------------------------------------------------------
RECORD_FN = None
TRANSCRIBE_FN = None
SPEAK_FN = None
BRAIN_FN = None

DEFAULT_MESSAGES_PATH = _HERE / "messages.json"
MAX_CALL_SECONDS = 300
WAIT_ACTIVE_SECONDS = 30
WAIT_POLL_SECONDS = 2

# Emergency numbers — exact match after stripping, never dialed.
EMERGENCY_NUMBERS = {"112", "122", "123", "180", "911", "999"}

_OUTCOME_LABELS = {
    "connected": "تم الاتصال",
    "no_answer": "لم يرد",
    "busy": "مشغول",
    "unreachable": "تعذّر الوصول",
    "dial_failed": "فشل الاتصال",
}

_NUMBER_RE = re.compile(r"^\+?\d{9,15}$")


def _log(msg: str) -> None:
    print(f"[call-out] {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Number validation — import-safe (no side effects on import); imported
# by zaky_brain.py's phone_call tool, so keep it that way.
# ---------------------------------------------------------------------------
def validate_number(number) -> tuple[bool, str]:
    """Validate a dial target. Returns (ok, normalized_or_error).

    Normalised form: spaces / dashes / brackets stripped, leading +
    kept when present. Accepts Egyptian mobiles (01XXXXXXXXX) and
    international numbers (+...), 9-15 digits. Rejects emergency
    numbers (exact match: 112, 122, 123, 180, 911, 999), anything under
    9 digits, and anything containing letters.
    """
    raw = str(number or "")
    if re.search(r"[A-Za-z]", raw):
        return False, "number contains letters"
    cleaned = re.sub(r"[\s\-\(\)\[\]]", "", raw)
    digits = cleaned.lstrip("+")
    if digits in EMERGENCY_NUMBERS:
        return False, "emergency number — never dialed"
    if not _NUMBER_RE.match(cleaned):
        if len(digits) < 9:
            return False, "number too short (need at least 9 digits)"
        return False, "invalid number format"
    return True, cleaned


# ---------------------------------------------------------------------------
# ADB — dial, hangup, call-state polling
# ---------------------------------------------------------------------------
def _dial(adb: str, number: str) -> bool:
    """`adb shell am start -a android.intent.action.CALL -d tel:<n>`.

    True when adb exits 0. Never raises.
    """
    try:
        proc = subprocess.run(
            [adb, "shell", "am", "start", "-a",
             "android.intent.action.CALL", "-d", f"tel:{number}"],
            capture_output=True, timeout=15)
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[call-out] dial adb call failed: {exc}", file=sys.stderr)
        return False


def _parse_telecom_out(out: str) -> tuple[str, str, str]:
    """Parse a `dumpsys telecom` dump for an OUTGOING call.

    Returns (state, number, hint) where state is ACTIVE / OFFHOOK /
    DIALING / RINGING / IDLE and hint is "busy" / "unreachable" / "".
    Adapted from zaky_receptionist._parse_telecom, extended with ACTIVE
    and DIALING — outgoing-call states the inbound watcher never sees.
    Garbage / empty output yields IDLE, never a crash.
    """
    if not out:
        return "IDLE", "", ""
    if re.search(r"state\s*[=:]\s*ACTIVE", out, re.I):
        state = "ACTIVE"
    elif re.search(r"state\s*[=:]\s*OFFHOOK", out, re.I):
        state = "OFFHOOK"
    elif re.search(r"state\s*[=:]\s*DIALING", out, re.I):
        state = "DIALING"
    elif re.search(r"state\s*[=:]\s*RINGING", out, re.I):
        state = "RINGING"
    else:
        state = "IDLE"
    number = ""
    m = re.search(r"tel:(\+?[\d][\d\s\-]{5,})", out)
    if not m:
        m = re.search(r"(?:number|handle)\s*[=:]\s*(\+?[\d][\d\s\-]{5,})",
                      out, re.I)
    if m:
        number = re.sub(r"[\s\-]", "", m.group(1))
    low = out.lower()
    hint = ""
    if "busy" in low:
        hint = "busy"
    elif "unreachable" in low or "not reachable" in low:
        hint = "unreachable"
    return state, number, hint


def get_call_state(adb: str) -> tuple[str, str, str]:
    """Current call state from the phone: (state, number, hint). Never raises."""
    try:
        out = _adb_shell(adb, "dumpsys", "telecom")
        if out:
            return _parse_telecom_out(out)
        out2 = _adb_shell(adb, "dumpsys", "telephony.registry")
        if out2:
            state, number = _parse_registry(out2)
            return state, number, ""
    except Exception as exc:  # noqa: BLE001 — polling must never crash
        print(f"[call-out] call-state check failed: {exc}", file=sys.stderr)
    return "IDLE", "", ""


def _wait_for_active(adb: str, timeout_s: int = WAIT_ACTIVE_SECONDS,
                     poll_s: int = WAIT_POLL_SECONDS) -> tuple[str, str]:
    """Wait for the dialed call to connect.

    Returns (outcome, hint): outcome is "active" (ACTIVE / OFFHOOK seen),
    "ended" (call went back to IDLE before connecting), or "timeout"
    (still dialing/ringing when the cap hit). The timeout cap is
    absolute — this function never runs longer than timeout_s plus one
    poll. Never raises.
    """
    deadline = time.monotonic() + max(1, timeout_s)
    seen_non_idle = False
    last_hint = ""
    while time.monotonic() < deadline:
        try:
            state, _number, hint = get_call_state(adb)
        except Exception:  # noqa: BLE001 — transient adb failure: keep waiting
            state, hint = "IDLE", ""
        if hint:
            last_hint = hint
        if state in ("ACTIVE", "OFFHOOK"):
            return "active", last_hint
        if state != "IDLE":
            seen_non_idle = True
        elif seen_non_idle:
            return "ended", last_hint
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(poll_s, remaining))
    return "timeout", last_hint


def _outcome_from_hint(hint: str) -> str:
    """Best-effort outcome from the dump hint; "no_answer" by default."""
    if hint == "busy":
        return "busy"
    if hint == "unreachable":
        return "unreachable"
    return "no_answer"


# ---------------------------------------------------------------------------
# Conversation leg — delegates to call_agent (lazy import: the dialer
# must keep working even on a machine without sounddevice)
# ---------------------------------------------------------------------------
def _build_greeting(purpose: str) -> str:
    if purpose.strip():
        return ("أهلاً، ده رمالة، مساعد كريم الشخصي. كريم طلب مني أكلمك "
                f"عشان {purpose.strip()}.")
    return ("أهلاً، ده رمالة، مساعد كريم الشخصي. كريم طلب مني أكلمك "
            "عشان موضوع عايز يتابعه معاك.")


def _run_conversation(adb: str, purpose: str, max_seconds: int):
    """Outbound conversation leg. Returns (state, transcript). Never raises."""
    greeting = _build_greeting(purpose)
    try:
        import call_agent
    except Exception as exc:  # noqa: BLE001 — no audio stack, no conversation
        print(f"[call-out] call_agent unavailable ({exc}) — "
              f"cannot talk to the callee.", file=sys.stderr)
        return {}, []
    if BRAIN_FN is not None:
        respond_fn = BRAIN_FN
    else:
        try:
            base = call_agent.load_brain()
        except Exception as exc:  # noqa: BLE001 — fall back to the mock
            print(f"[call-out] brain load failed ({exc}); using mock.",
                  file=sys.stderr)
            base = call_agent.mock_respond

        def respond_fn(text: str, state: dict) -> str:
            try:
                return base(text, state, persona="outbound")
            except TypeError:
                # Brain without a persona parameter (e.g. the mock).
                return base(text, state)

    def is_call_active() -> bool:
        try:
            return get_call_state(adb)[0] != "IDLE"
        except Exception:
            return True  # transient adb failure: assume still connected

    try:
        state, transcript = call_agent.run_receptionist_conversation(
            respond_fn,
            os.environ.get("ZAKY_CALL_INPUT_DEVICE",
                           call_agent.DEFAULT_INPUT_DEVICE),
            os.environ.get("ZAKY_CALL_OUTPUT_DEVICE",
                           call_agent.DEFAULT_OUTPUT_DEVICE),
            greeting,
            max_seconds=max_seconds,
            is_call_active=is_call_active,
            lang="ar",
            record_fn=RECORD_FN,
            transcribe_fn=TRANSCRIBE_FN,
            speak_fn=SPEAK_FN)
        return state, transcript
    except Exception as exc:  # noqa: BLE001 — a failed call must not crash
        print(f"[call-out] conversation failed: {exc}", file=sys.stderr)
        return {}, []


# ---------------------------------------------------------------------------
# After the call — save the outcome, notify Karim
# ---------------------------------------------------------------------------
def _build_summary(call_state: dict, transcript: list, purpose: str,
                   outcome: str) -> tuple[str, str]:
    """Return (callee_name, summary) from brain state, else transcript."""
    name = str(call_state.get("name") or "").strip()
    message = str(call_state.get("message") or "").strip()
    if name and message:
        return name, f"{name}: {message}"
    if message:
        return name, message
    caller_lines = [t.get("text", "") for t in transcript
                    if t.get("speaker") == "CALLER" and t.get("text")]
    if name and caller_lines:
        return name, f"{name}: {' '.join(caller_lines[:2])}"
    if caller_lines:
        return name, " ".join(caller_lines[:2])
    if name:
        return name, f"{name} — {purpose or _OUTCOME_LABELS[outcome]}"
    return "", (f"{purpose} — {_OUTCOME_LABELS[outcome]}"
                if purpose else _OUTCOME_LABELS[outcome])


def _finish(messages_path: Path, number: str, purpose: str, outcome: str,
            call_state: dict, transcript: list) -> None:
    """Save the messages.json entry + Telegram + spoken summary. Never raises."""
    if outcome == "connected":
        name, summary = _build_summary(call_state, transcript, purpose,
                                       outcome)
    else:
        name, summary = "", (f"{purpose} — {_OUTCOME_LABELS[outcome]}"
                             if purpose else _OUTCOME_LABELS[outcome])
    now = _now_cairo()
    entry = {
        "direction": "outbound",
        "time": now.isoformat(timespec="seconds"),
        "caller_number": number,
        "caller_name": name,
        "purpose": purpose,
        "outcome": outcome,
        "summary": summary,
        "transcript": transcript,
    }
    if append_message(messages_path, entry):
        _log("outcome saved to messages.json")
    else:
        _log("WARNING: outcome could not be saved")
    if outcome == "connected":
        telegram_text = (f"📞 اتصال صادر إلى {number} الساعة "
                         f"{now.strftime('%H:%M')}: {summary}")
    else:
        telegram_text = (f"📞 اتصال صادر — {number}: "
                         f"{_OUTCOME_LABELS[outcome]}")
    try:
        if zaky_notify.send_telegram(telegram_text):
            _log("Telegram summary sent to Karim")
        else:
            _log("WARNING: Telegram summary not sent (see stderr)")
    except Exception as exc:  # noqa: BLE001 — notify must never crash
        print(f"[call-out] Telegram send failed: {exc}", file=sys.stderr)
    try:
        zaky_notify.speak(telegram_text)
    except Exception as exc:  # noqa: BLE001
        print(f"[call-out] speak failed: {exc}", file=sys.stderr)


def _hangup_if_connected(adb: str) -> None:
    """keyevent 6 when the phone is still in a call. Never raises."""
    try:
        if get_call_state(adb)[0] != "IDLE":
            if _adb_keyevent(adb, 6):  # KEYCODE_ENDCALL
                _log("hung up")
            else:
                _log("WARNING: hangup keyevent failed")
    except Exception as exc:  # noqa: BLE001
        print(f"[call-out] hangup check failed: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Ramalah outbound dialer — call a number from Karim's "
                    "own phone, talk with the outbound brain persona, "
                    "record the outcome.")
    ap.add_argument("number", help="number to dial, e.g. +201111111111 "
                    "or 01111111111")
    ap.add_argument("purpose", nargs="?", default="",
                    help="why Karim wants this call (spoken in the greeting)")
    ap.add_argument("--adb", default=None,
                    help="adb binary/path (default: "
                         "C:\\platform-tools\\adb.exe on Windows, else "
                         "`adb` on PATH)")
    ap.add_argument("--config", default=None,
                    help="accepted for launcher parity; currently unused")
    ap.add_argument("--messages", default=str(DEFAULT_MESSAGES_PATH),
                    help="messages file (default calls/messages.json)")
    ap.add_argument("--wait-seconds", type=int,
                    default=WAIT_ACTIVE_SECONDS,
                    help=f"seconds to wait for ACTIVE before giving up "
                         f"(default {WAIT_ACTIVE_SECONDS}; test hook)")
    ap.add_argument("--max-seconds", type=int, default=MAX_CALL_SECONDS,
                    help=f"conversation cap in seconds "
                         f"(default {MAX_CALL_SECONDS})")
    args = ap.parse_args(argv)

    # 1. Validate FIRST — no adb call happens for a bad number.
    ok, normalized_or_error = validate_number(args.number)
    if not ok:
        print(f"[call-out] ERROR: invalid number {args.number!r}: "
              f"{normalized_or_error} — not dialing.", file=sys.stderr)
        return 2
    number = normalized_or_error
    purpose = (args.purpose or "").strip()
    adb = args.adb or _default_adb()
    messages_path = Path(args.messages)

    try:
        # 2. Dial.
        _log("dialing…")
        if not _dial(adb, number):
            _log("dial failed (adb error)")
            _finish(messages_path, number, purpose, "dial_failed", {}, [])
            return 1

        # 3. Wait for the call to connect (30 s cap, absolute).
        outcome, hint = _wait_for_active(adb,
                                         timeout_s=args.wait_seconds)
        if outcome != "active":
            result = _outcome_from_hint(hint)
            _log(f"call not answered ({result})")
            # Still ringing/dialing: cancel cleanly.
            _hangup_if_connected(adb)
            _finish(messages_path, number, purpose, result, {}, [])
            return 0

        # 4. Connected — talk.
        _log("call connected — starting conversation")
        call_state, transcript = _run_conversation(adb, purpose,
                                                   args.max_seconds)

        # 5. Hang up if still connected.
        _hangup_if_connected(adb)

        # 6. Record + notify.
        _finish(messages_path, number, purpose, "connected",
                call_state, transcript)
        return 0
    except Exception as exc:  # noqa: BLE001 — the dialer NEVER crashes
        print(f"[call-out] unexpected error: {exc}", file=sys.stderr)
        try:
            _hangup_if_connected(adb)
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
