#!/usr/bin/env python3
"""
zaky_receptionist.py — Ramalah AI Receptionist (watcher + conversation driver).

Watches Karim's Nothing Phone 1 for INCOMING calls (adb dumpsys) and,
when policy allows, answers with `adb shell input keyevent 5`
(KEYCODE_CALL), talks to the caller through the EXISTING call_agent
audio pipeline (VB-Cable / Phone Link — STT faster-whisper, brain
zaky_brain persona="receptionist", TTS Piper), takes a message, hangs
up with keyevent 6, saves the message to calls/messages.json, and
notifies Karim instantly on Telegram + spoken on the laptop speakers.

    python zaky_receptionist.py                  # loop forever (3 s poll)
    python zaky_receptionist.py --once           # one poll cycle (tests)
    python zaky_receptionist.py --adb adb        # adb binary / path

Config — calls/receptionist.json (created with defaults if missing,
reloaded on EVERY poll cycle so the dashboard toggle takes effect
without a restart):
    {"enabled": true, "mode": "all", "allowlist": [],
     "quiet_hours": null,
     "screening": {"enabled": false,
                   "greeting": "أهلاً، ده رمالة مساعد كريم. مين حضرتك وبتتصل بخصوص إيه؟",
                   "max_seconds": 45},
     "greeting": "أهلاً، ده رمالة، مساعد كريم الشخصي. كريم مش متاح دلوقتي — ممكن آخد رسالة؟"}
Screening (off by default): when enabled, an unknown caller is asked
one question first (who they are / what about); only callers who
actually answer get the full conversation — the rest are saved as a
screened message and the call ends.
Modes: "all" (answer every incoming call), "allowlist" (only numbers
whose last 9 digits match an allowlist entry after stripping spaces /
dashes / +), "off" / enabled=false (do nothing). quiet_hours, when
set, is {"start": "23:00", "end": "07:00"} — overnight ranges wrap
midnight; no call is answered during quiet hours.

Safety rules (hard):
  * Only RINGING incoming calls trigger an answer. OFFHOOK without a
    prior RINGING is ignored; outgoing calls are never answered.
  * NEVER answer the same call twice: answered keys (number +
    first-seen time) live in calls/receptionist-state.json, and the
    current ringing event is kept there until a poll sees IDLE.
  * If the answer keyevent fails, log and skip the call — no retry loop.
  * This module NEVER crashes on a parse / IO / adb failure: every poll
    cycle is wrapped, failures log to stderr, and the loop continues.

Injection points for tests (module attributes — set them before
calling poll_once()/main(); all default to None = real behaviour):
  * RECORD_FN(device) -> bytes (PCM) or str (already-transcribed text)
  * TRANSCRIBE_FN(wav_path) -> str
  * SPEAK_FN(text) -> None
  * BRAIN_FN(text, state) -> str   (replaces the loaded brain entirely)
  When all three audio functions are set, no sounddevice / Piper /
  Whisper is needed at all. The conversation leg itself lives in
  call_agent.run_receptionist_conversation — this watcher only passes
  the injected callables through to it.
  The Telegram/speech notify goes through the zaky_notify MODULE
  (zaky_notify.send_telegram / zaky_notify.speak), so a test can
  monkeypatch those attributes; no network is ever hit in tests.

Free / local only. Stdlib + already-installed deps. No payments, no
new accounts, no secrets in code or logs (the caller number is never
printed to stdout — it appears only in calls/messages.json and in the
Telegram message to Karim, both local to Karim).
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
except Exception:  # noqa: BLE001 — notify must never kill the watcher
    class _NoNotify:  # fallback stubs (same "never raise" contract)
        @staticmethod
        def send_telegram(text: str) -> bool:
            print("[receptionist] WARNING: zaky_notify unavailable — "
                  "Telegram skipped.", file=sys.stderr)
            return False

        @staticmethod
        def speak(text: str) -> bool:
            print("[receptionist] WARNING: zaky_notify unavailable — "
                  "speech skipped.", file=sys.stderr)
            return False

    zaky_notify = _NoNotify()  # type: ignore

# ---------------------------------------------------------------------------
# Test injection points (see module docstring). None = real behaviour.
# ---------------------------------------------------------------------------
RECORD_FN = None
TRANSCRIBE_FN = None
SPEAK_FN = None
BRAIN_FN = None

DEFAULT_CONFIG_PATH = _HERE / "receptionist.json"
DEFAULT_STATE_PATH = _HERE / "receptionist-state.json"
DEFAULT_MESSAGES_PATH = _HERE / "messages.json"
POLL_INTERVAL_S = 3
MAX_CALL_SECONDS = 300
CAIRO_TZ = "Africa/Cairo"
ADB_WINDOWS = r"C:\platform-tools\adb.exe"

DEFAULT_CONFIG = {
    "enabled": True,
    "mode": "all",
    "allowlist": [],
    "quiet_hours": None,
    "screening": {
        "enabled": False,
        "greeting": ("أهلاً، ده رمالة مساعد كريم. مين حضرتك "
                     "وبتتصل بخصوص إيه؟"),
        "max_seconds": 45,
    },
    "greeting": ("أهلاً، ده رمالة، مساعد كريم الشخصي. كريم مش متاح "
                 "دلوقتي — ممكن آخد رسالة؟"),
}
MAX_ANSWERED_KEYS = 100


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _log(msg: str) -> None:
    print(f"[receptionist] {msg}")


def _now_cairo() -> datetime:
    try:
        if ZoneInfo is not None:
            return datetime.now(ZoneInfo(CAIRO_TZ))
    except Exception:
        pass
    return datetime.now()


def _now_iso() -> str:
    return _now_cairo().isoformat(timespec="seconds")


def _norm_number(number: str) -> str:
    """Digits only, last 9 digits — for allowlist comparison."""
    digits = re.sub(r"\D", "", str(number or ""))
    return digits[-9:] if digits else ""


# ---------------------------------------------------------------------------
# Config / state / messages files (never raise)
# ---------------------------------------------------------------------------
def load_config(path: Path) -> dict:
    """Read config, creating it with defaults when missing. Never raises."""
    cfg = dict(DEFAULT_CONFIG)
    try:
        if not path.is_file():
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False,
                                           indent=2), encoding="utf-8")
                _log(f"created default config: {path}")
            except OSError as exc:
                print(f"[receptionist] could not create config {path}: "
                      f"{exc}", file=sys.stderr)
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
    except (OSError, ValueError) as exc:
        print(f"[receptionist] config unreadable ({exc}); using defaults.",
              file=sys.stderr)
    return cfg


def load_state(path: Path) -> dict:
    default: dict = {"answered_keys": [], "ringing": None}
    try:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                default.update(data)
    except (OSError, ValueError) as exc:
        print(f"[receptionist] state unreadable ({exc}); starting fresh.",
              file=sys.stderr)
    if not isinstance(default.get("answered_keys"), list):
        default["answered_keys"] = []
    return default


def save_state(path: Path, state: dict) -> None:
    try:
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        print(f"[receptionist] could not save state: {exc}", file=sys.stderr)


def append_message(path: Path, entry: dict) -> bool:
    """Append one entry to the messages list (atomic). Never raises."""
    try:
        messages: list = []
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                messages = data
        messages.append(entry)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(messages, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(path)
        return True
    except (OSError, ValueError) as exc:
        print(f"[receptionist] could not save message: {exc}",
              file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
# Policy — enabled / mode / allowlist / quiet hours
# ---------------------------------------------------------------------------
def _in_quiet_hours(quiet: dict | None, now: datetime | None = None) -> bool:
    """True when `now` falls inside quiet_hours. Overnight ranges wrap."""
    if not isinstance(quiet, dict):
        return False
    try:
        start = str(quiet.get("start") or "").strip()
        end = str(quiet.get("end") or "").strip()
        sh, sm = (int(p) for p in start.split(":"))
        eh, em = (int(p) for p in end.split(":"))
    except (ValueError, AttributeError):
        return False
    now = now or _now_cairo()
    cur = now.hour * 60 + now.minute
    s = sh * 60 + sm
    e = eh * 60 + em
    if s == e:
        return False
    if s < e:
        return s <= cur < e
    return cur >= s or cur < e  # overnight wrap, e.g. 23:00–07:00


def policy_allows(config: dict, number: str) -> tuple[bool, str]:
    """Return (allowed, reason). Never raises."""
    if not config.get("enabled", True):
        return False, "disabled in config"
    mode = str(config.get("mode") or "all").strip().lower()
    if mode == "off":
        return False, "mode is off"
    if _in_quiet_hours(config.get("quiet_hours")):
        return False, "quiet hours"
    if mode == "allowlist":
        allowed = {_norm_number(n) for n in
                   (config.get("allowlist") or [])}
        if _norm_number(number) not in allowed or not _norm_number(number):
            return False, "number not in allowlist"
    elif mode != "all":
        return False, f"unknown mode {mode!r}"
    return True, "policy allows"


# ---------------------------------------------------------------------------
# ADB — never raises; returns None on any failure
# ---------------------------------------------------------------------------
def _adb_shell(adb: str, *args: str, timeout: int = 15) -> str | None:
    try:
        proc = subprocess.run([adb, "shell", *args],
                              capture_output=True, timeout=timeout)
        if proc.returncode != 0:
            return None
        return proc.stdout.decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None


def _adb_keyevent(adb: str, code: int) -> bool:
    """`adb shell input keyevent <code>` — True when adb exits 0."""
    try:
        proc = subprocess.run([adb, "shell", "input", "keyevent", str(code)],
                              capture_output=True, timeout=15)
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _default_adb() -> str:
    if os.name == "nt" and Path(ADB_WINDOWS).exists():
        return ADB_WINDOWS
    return shutil.which("adb") or "adb"


# ---------------------------------------------------------------------------
# Call-state parsing — dumpsys telecom (primary), telephony.registry
# (fallback). Garbage / empty output yields IDLE, never a crash.
# ---------------------------------------------------------------------------
def _parse_telecom(out: str) -> tuple[str, str, str | None]:
    """Return (state, number, call_time_iso_or_None).

    state is RINGING / OFFHOOK / IDLE. The dump format varies by Android
    version, so parsing is deliberately broad: any "state=RINGING" (or
    "state: RINGING") line counts, and the number is the first tel: URI
    (or number=/handle= line) in the dump. An answered call reports
    "state: ACTIVE" in the telecom dump — that counts as OFFHOOK here
    (same as call_out.py's parser).
    """
    if not out:
        return "IDLE", "", None
    state = "IDLE"
    if re.search(r"state\s*[=:]\s*RINGING", out, re.I):
        state = "RINGING"
    elif re.search(r"state\s*[=:]\s*(OFFHOOK|ACTIVE|DIALING|HOLDING)",
                   out, re.I):
        # An answered call shows as ACTIVE in the telecom dump (the
        # telephony OFFHOOK state), not OFFHOOK — the outbound caller
        # (call_out.py) already matches ACTIVE; the watcher did not, so
        # every answered inbound call looked IDLE and the conversation
        # ended right after the greeting (26 Nov 2026).
        state = "OFFHOOK"
    number = ""
    m = re.search(r"tel:(\+?[\d][\d\s\-]{5,})", out)
    if not m:
        m = re.search(r"(?:number|handle)\s*[=:]\s*(\+?[\d][\d\s\-]{5,})",
                      out, re.I)
    if m:
        number = re.sub(r"[\s\-]", "", m.group(1))
    call_time = None
    m_time = re.search(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})", out)
    if m_time:
        call_time = m_time.group(1).replace(" ", "T")
    return state, number, call_time


def _parse_registry(out: str) -> tuple[str, str]:
    """telephony.registry fallback: mCallState 1=RINGING, 2=OFFHOOK, 0=IDLE."""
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


def get_call_state(adb: str) -> tuple[str, str, str | None]:
    """Current call state from the phone. Never raises."""
    try:
        out = _adb_shell(adb, "dumpsys", "telecom")
        if out:
            state, number, call_time = _parse_telecom(out)
            if state != "IDLE" or "RINGING" in out.upper():
                return state, number, call_time
            # telecom returned a dump with no call at all — trust it.
            if "Call" in out or "call" in out.lower():
                return state, number, call_time
        out2 = _adb_shell(adb, "dumpsys", "telephony.registry")
        if out2:
            state, number = _parse_registry(out2)
            return state, number, None
    except Exception as exc:  # noqa: BLE001 — parse must never kill polling
        print(f"[receptionist] call-state check failed: {exc}",
              file=sys.stderr)
    return "IDLE", "", None


# ---------------------------------------------------------------------------
# Conversation leg — delegates to call_agent (lazy import: the watcher
# must keep polling even on a machine without sounddevice)
# ---------------------------------------------------------------------------
def _make_respond_fn(call_agent):
    """Build the brain respond callable (shared by conversation + screening)."""
    if BRAIN_FN is not None:
        return BRAIN_FN
    try:
        base = call_agent.load_brain()
    except Exception as exc:  # noqa: BLE001 — fall back to the mock
        print(f"[receptionist] brain load failed ({exc}); using mock.",
              file=sys.stderr)
        base = call_agent.mock_respond

    def respond_fn(text: str, state: dict) -> str:
        try:
            return base(text, state, persona="receptionist")
        except TypeError:
            # Brain without a persona parameter (e.g. the mock).
            return base(text, state)

    return respond_fn


def _run_conversation(adb: str, config: dict, caller_number: str):
    """Answer-side conversation. Returns (state, transcript). Never raises."""
    greeting = str(config.get("greeting") or
                   DEFAULT_CONFIG["greeting"])
    try:
        import call_agent
    except Exception as exc:  # noqa: BLE001 — no audio stack, no conversation
        print(f"[receptionist] call_agent unavailable ({exc}) — "
              f"cannot talk to the caller.", file=sys.stderr)
        return {}, []
    respond_fn = _make_respond_fn(call_agent)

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
            max_seconds=MAX_CALL_SECONDS,
            is_call_active=is_call_active,
            lang="ar",
            record_fn=RECORD_FN,
            transcribe_fn=TRANSCRIBE_FN,
            speak_fn=SPEAK_FN)
        return state, transcript
    except Exception as exc:  # noqa: BLE001 — a failed call must not kill
        print(f"[receptionist] conversation failed: {exc}", file=sys.stderr)
        return {}, []


# ---------------------------------------------------------------------------
# After the call — save the message, notify Karim
# ---------------------------------------------------------------------------
def _build_summary(call_state: dict, transcript: list) -> tuple[str, str]:
    """Return (caller_name, summary) from brain state, else transcript."""
    name = str(call_state.get("name") or "").strip()
    message = str(call_state.get("message") or "").strip()
    if name and message:
        return name, f"{name}: {message}"
    if message:
        return name, message
    if name:
        return name, f"{name} — لم يترك رسالة"
    caller_lines = [t.get("text", "") for t in transcript
                    if t.get("speaker") == "CALLER" and t.get("text")]
    if caller_lines:
        return "", " ".join(caller_lines[:2])
    return "", "لم يترك رسالة"


def _finish_call(messages_path: Path, caller_number: str,
                 call_state: dict, transcript: list) -> None:
    """Save the message + Telegram + spoken summary. Never raises."""
    name, summary = _build_summary(call_state, transcript)
    now = _now_cairo()
    entry = {
        "time": now.isoformat(timespec="seconds"),
        "caller_number": caller_number,
        "caller_name": name,
        "summary": summary,
        "transcript": transcript,
    }
    if append_message(messages_path, entry):
        _log("message saved to messages.json")
    else:
        _log("WARNING: message could not be saved")
    telegram_text = (f"📞 مكالمة واردة — {caller_number} الساعة "
                     f"{now.strftime('%H:%M')}: {summary}")
    # Batch F: richer summary via brain/call_summary.py (extractive
    # bullets + action items -> brain/tasks.json). Falls back to the
    # plain summary above when unavailable.
    try:
        import call_summary
        result = call_summary.summarise(transcript,
                                        caller_number=caller_number)
        if result.get("ok") and result.get("telegram_text"):
            telegram_text = result["telegram_text"]
    except Exception as exc:  # noqa: BLE001 — summary is best-effort
        print(f"[receptionist] call summary unavailable ({exc}) — "
              f"using plain summary.", file=sys.stderr)
    try:
        if zaky_notify.send_telegram(telegram_text):
            _log("Telegram summary sent to Karim")
        else:
            _log("WARNING: Telegram summary not sent (see stderr)")
    except Exception as exc:  # noqa: BLE001 — notify must never crash
        print(f"[receptionist] Telegram send failed: {exc}", file=sys.stderr)
    try:
        zaky_notify.speak(telegram_text)
    except Exception as exc:  # noqa: BLE001
        print(f"[receptionist] speak failed: {exc}", file=sys.stderr)


def _hang_up(adb: str) -> None:
    """Hang up if the caller is still on the line. Never raises."""
    try:
        if get_call_state(adb)[0] != "IDLE":
            if _adb_keyevent(adb, 6):  # KEYCODE_ENDCALL
                _log("hung up")
            else:
                _log("WARNING: hangup keyevent failed")
    except Exception as exc:  # noqa: BLE001
        print(f"[receptionist] hangup check failed: {exc}", file=sys.stderr)


def _run_screening(adb: str, config: dict, caller_number: str):
    """One-question gate before the full conversation.

    Returns (passed, transcript). A caller who actually speaks (or
    whose name the brain captured) passes; silence / hangup fails.
    Never raises — any failure passes the call through to the full
    conversation rather than dropping it.
    """
    screening = config.get("screening") or {}
    greeting = str(screening.get("greeting")
                   or config.get("greeting")
                   or DEFAULT_CONFIG["greeting"])
    try:
        max_s = int(screening.get("max_seconds") or 45)
    except (TypeError, ValueError):
        max_s = 45
    try:
        import call_agent
    except Exception as exc:  # noqa: BLE001 — no audio stack, no gate
        print(f"[receptionist] screening: call_agent unavailable ({exc}) "
              f"— passing through.", file=sys.stderr)
        return True, []
    respond_fn = _make_respond_fn(call_agent)

    def is_call_active() -> bool:
        try:
            return get_call_state(adb)[0] != "IDLE"
        except Exception:
            return True

    try:
        state, transcript = call_agent.run_receptionist_conversation(
            respond_fn,
            os.environ.get("ZAKY_CALL_INPUT_DEVICE",
                           call_agent.DEFAULT_INPUT_DEVICE),
            os.environ.get("ZAKY_CALL_OUTPUT_DEVICE",
                           call_agent.DEFAULT_OUTPUT_DEVICE),
            greeting,
            max_seconds=max_s,
            is_call_active=is_call_active,
            lang="ar",
            record_fn=RECORD_FN,
            transcribe_fn=TRANSCRIBE_FN,
            speak_fn=SPEAK_FN)
    except Exception as exc:  # noqa: BLE001 — screening must not drop calls
        print(f"[receptionist] screening failed ({exc}) — passing through.",
              file=sys.stderr)
        return True, []
    caller_spoke = any(
        t.get("speaker") == "CALLER" and (t.get("text") or "").strip()
        for t in transcript if isinstance(t, dict))
    name = str(state.get("name") or "").strip()
    return bool(caller_spoke or name), transcript


def _finish_screening(messages_path: Path, caller_number: str,
                      transcript: list) -> None:
    """Save a screened-out call as a message + notify Karim. Never raises."""
    name, summary = _build_summary({}, transcript)
    now = _now_cairo()
    entry = {
        "time": now.isoformat(timespec="seconds"),
        "caller_number": caller_number,
        "caller_name": name,
        "summary": summary,
        "transcript": transcript,
        "screened": True,
    }
    if append_message(messages_path, entry):
        _log("screened call saved to messages.json")
    else:
        _log("WARNING: screened call could not be saved")
    telegram_text = (f"📞 مكالمة اتفحصت — {caller_number} الساعة "
                     f"{now.strftime('%H:%M')}: {summary} "
                     f"(ما كملتش المكالمة)")
    try:
        if zaky_notify.send_telegram(telegram_text):
            _log("Telegram screening note sent to Karim")
        else:
            _log("WARNING: Telegram screening note not sent (see stderr)")
    except Exception as exc:  # noqa: BLE001
        print(f"[receptionist] Telegram screening send failed: {exc}",
              file=sys.stderr)


# ---------------------------------------------------------------------------
# One poll cycle
# ---------------------------------------------------------------------------
def poll_once(adb: str, config_path: Path, state_path: Path,
              messages_path: Path) -> None:
    """One watcher cycle. Never raises."""
    try:
        config = load_config(config_path)
        state = load_state(state_path)
        call_state, number, call_time = get_call_state(adb)

        if call_state != "RINGING":
            # Call ended (or never started): clear the ringing record so
            # the next call from the same number gets a fresh key.
            if state.get("ringing") is not None:
                state["ringing"] = None
                save_state(state_path, state)
            return

        number = number or "unknown"
        ringing = state.get("ringing")
        if not isinstance(ringing, dict) or ringing.get("number") != number:
            ringing = {"number": number,
                       "first_seen": call_time or _now_iso()}
            state["ringing"] = ringing
            save_state(state_path, state)
        key = f"{number}|{ringing['first_seen']}"
        answered = state.get("answered_keys") or []
        if key in answered:
            _log("incoming call already answered — skipping")
            return

        allowed, reason = policy_allows(config, number)
        if not allowed:
            _log(f"incoming call — not answering ({reason})")
            return

        _log("incoming call — answering")
        if not _adb_keyevent(adb, 5):  # KEYCODE_CALL
            _log("WARNING: answer keyevent failed — skipping this call")
            return
        # Mark answered BEFORE the conversation: the call was picked up
        # even if the audio leg then fails, so it must never re-answer.
        answered.append(key)
        state["answered_keys"] = answered[-MAX_ANSWERED_KEYS:]
        save_state(state_path, state)
        time.sleep(2)  # let the call audio settle

        # Smart screening (Batch F): when enabled, ask one question
        # first — only callers who actually answer get the full
        # conversation; the rest are saved as a screened message.
        screening = config.get("screening") or {}
        if screening.get("enabled"):
            passed, screen_transcript = _run_screening(adb, config, number)
            if not passed:
                _finish_screening(messages_path, number, screen_transcript)
                _hang_up(adb)
                return

        call_brain_state, transcript = _run_conversation(adb, config, number)

        _hang_up(adb)

        _finish_call(messages_path, number, call_brain_state, transcript)
    except Exception as exc:  # noqa: BLE001 — the watcher NEVER crashes
        print(f"[receptionist] poll cycle failed: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Ramalah AI Receptionist — answer Karim's incoming "
                    "calls, take a message, notify him on Telegram.")
    ap.add_argument("--once", action="store_true",
                    help="run one poll cycle, then exit (tests)")
    ap.add_argument("--adb", default=None,
                    help="adb binary/path (default: "
                         "C:\\platform-tools\\adb.exe on Windows, else "
                         "`adb` on PATH)")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG_PATH),
                    help="config file (default calls/receptionist.json)")
    ap.add_argument("--state", default=str(DEFAULT_STATE_PATH),
                    help="state file (default calls/receptionist-state.json)")
    ap.add_argument("--messages", default=str(DEFAULT_MESSAGES_PATH),
                    help="messages file (default calls/messages.json)")
    ap.add_argument("--interval", type=int, default=POLL_INTERVAL_S,
                    help=f"seconds between polls (default {POLL_INTERVAL_S})")
    args = ap.parse_args(argv)

    # Single-instance guard (v4): the 27 Nov diagnosis found the
    # receptionist running twice (venv + system python). A second
    # instance exits instead of polling twice. (brain/ is on sys.path
    # already — see the imports at the top of this file.)
    from single_instance import SingleInstance
    _guard = SingleInstance("ramalah-receptionist.lock")
    if not _guard.acquire():
        _log(f"already running (PID {_guard.holder_pid()}) — "
             "not starting a second receptionist.")
        return 0

    adb = args.adb or _default_adb()
    config_path = Path(args.config)
    state_path = Path(args.state)
    messages_path = Path(args.messages)

    _log("Ramalah Receptionist started — watching for incoming calls.")
    _log(f"adb: {adb} | config: {config_path} | poll every "
         f"{args.interval}s. Ctrl+C to stop.")
    # Create the config with defaults on first run (dashboard reads it).
    load_config(config_path)
    try:
        while True:
            poll_once(adb, config_path, state_path, messages_path)
            if args.once:
                _log("--once: one cycle done, exiting.")
                return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        _log("stopped by user.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
