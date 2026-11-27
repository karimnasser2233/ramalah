#!/usr/bin/env python3
"""Fake-adb simulation tests for OUTBOUND calls (calls/call_out.py).

Runs the dialer IN-PROCESS with:
  * a stub `adb` (tests/fake_adb.py) returning canned dumpsys outputs,
    and recording every invocation (dial intent, keyevents) to a log —
    NO change to fake_adb.py was needed: the dial
    (`shell am start -a android.intent.action.CALL -d tel:...`) falls
    through to its generic "anything else -> exit 0" branch and is
    recorded in the log like any other invocation.
  * injected record/transcribe/speak callables (no sounddevice / Piper /
    Whisper needed),
  * a stubbed brain (fixed script — no Gemini, no network),
  * stubbed zaky_notify.send_telegram / speak (captured, never sent).

Scenarios:
  A. Full outbound call — dial tel:+201111111111 -> DIALING -> ACTIVE ->
     scripted callee conversation (outbound greeting mentions the
     purpose) -> hangup (keyevent 6) -> messages.json entry
     (direction outbound + purpose + transcript) + Telegram text.
  B. No-answer, early IDLE — DIALING -> IDLE: outcome "no_answer",
     conversation never starts, exits promptly, no keyevent 6 needed.
  C. No-answer, timeout — DIALING forever with --wait-seconds 4: the
     30 s cap mechanism is proven (exits after ~4 s, not 30),
     keyevent 6 cancels the still-dialing call.
  D. Emergency number 122 — rejected BEFORE any adb call (exit 2,
     zero stub invocations).
  E. Dial failure — bogus adb path: outcome "dial_failed", exit 1.
  F. validate_number table — valid / emergency / short / letters /
     formatting cases.
  G. Brain tool — _run_tool("phone_call", ...): "122" refused with no
     subprocess spawned; a valid number spawns Popen once and returns
     immediately (< 2 s, no waiting).
  H. Brain outbound persona — system prompt differs, phone-control
     tools + phone_call refused/filtered, default persona unchanged.

Run:  python tests/test_call_out.py
Exit code 0 = all PASS.
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CALLS = HERE.parent
sys.path.insert(0, str(CALLS))
sys.path.insert(0, str(CALLS.parent / "brain"))

import call_out  # noqa: E402
import zaky_brain  # noqa: E402
import zaky_notify  # noqa: E402

DIALING = (
    "Calls:\n"
    "  Call [id=1, state=DIALING, created=2026-11-26T12:00:00]:\n"
    "    mHandle=tel:+201111111111\n"
)
ACTIVE = (
    "Calls:\n"
    "  Call [id=1, state=ACTIVE, created=2026-11-26T12:00:00]:\n"
    "    mHandle=tel:+201111111111\n"
)
IDLE = "Calls:\n  (none)\n"

NUMBER = "+201111111111"
PURPOSE = "متابعة الشقة في الشيخ زايد"

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}"
          + (f" — {detail}" if detail else ""))


class Harness:
    """Temp dir + stub adb + injected audio/brain/notify for one scenario."""

    def __init__(self, telecom_seq, caller_lines, purpose=PURPOSE):
        self.tmp = Path(tempfile.mkdtemp(prefix="zaky_callout_test_"))
        self.messages_path = self.tmp / "messages.json"
        self.messages_path.write_text("[]", encoding="utf-8")
        script = {"telecom": telecom_seq,
                  "registry": "mCallState=0\nmCallIncomingNumber=\n"}
        self.script_path = self.tmp / "adb_script.json"
        self.script_path.write_text(json.dumps(script), encoding="utf-8")
        self.count_path = self.tmp / "adb_count.txt"
        self.count_path.write_text("0", encoding="utf-8")
        self.log_path = self.tmp / "adb_log.txt"
        self.log_path.write_text("", encoding="utf-8")
        self.env = dict(os.environ)
        self.env.update({
            "FAKE_ADB_LOG": str(self.log_path),
            "FAKE_ADB_SCRIPT": str(self.script_path),
            "FAKE_ADB_COUNT": str(self.count_path),
        })
        self.purpose = purpose
        # Injected conversation leg.
        self.caller_lines = list(caller_lines)
        self.spoken = []
        call_out.RECORD_FN = lambda device: b"\x00\x00" * 160
        call_out.TRANSCRIBE_FN = lambda wav: (
            self.caller_lines.pop(0) if self.caller_lines else "")
        call_out.SPEAK_FN = lambda text: self.spoken.append(text)
        call_out.BRAIN_FN = self._fake_brain
        # Captured notify (no network).
        self.telegram_texts = []
        self.spoken_notify = []
        self._orig_telegram = zaky_notify.send_telegram
        self._orig_speak = zaky_notify.speak
        zaky_notify.send_telegram = lambda t: (
            self.telegram_texts.append(t), True)[1]
        zaky_notify.speak = lambda t: (
            self.spoken_notify.append(t), True)[1]
        self.adb = str(HERE / "fake_adb.py")

    def _fake_brain(self, text, state):
        if "مع السلامة" in text:
            state["ended"] = True
            return "مع السلامة."
        if "محمد" in text:
            state["name"] = "محمد"
            state["message"] = "اتفقنا نكمل بكرة"
            return "تمام يا محمد، اتفقنا نكمل بكرة."
        return "ممكن تعيد اللي قولته؟"

    def run(self, number=NUMBER, extra_args=None):
        old = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        try:
            started = time.monotonic()
            rc = call_out.main(
                [number, self.purpose, "--adb", self.adb,
                 "--messages", str(self.messages_path)]
                + (extra_args or []))
            elapsed = time.monotonic() - started
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        return rc, elapsed

    def adb_log(self):
        return self.log_path.read_text(encoding="utf-8")

    def adb_invocations(self):
        return [ln for ln in self.adb_log().splitlines() if ln.strip()]

    def keyevents(self, code):
        return self.adb_log().count(f"keyevent {code}")

    def messages(self):
        return json.loads(self.messages_path.read_text(encoding="utf-8"))

    def restore(self):
        zaky_notify.send_telegram = self._orig_telegram
        zaky_notify.speak = self._orig_speak
        call_out.RECORD_FN = call_out.TRANSCRIBE_FN = None
        call_out.SPEAK_FN = None
        call_out.BRAIN_FN = None


def scenario_a():
    """Full outbound call: dial -> ACTIVE -> conversation -> hangup."""
    h = Harness([DIALING, DIALING, ACTIVE, ACTIVE, ACTIVE, ACTIVE],
                ["أنا محمد، تمام، اتفقنا نكمل بكرة", "مع السلامة"])
    try:
        rc, elapsed = h.run()
        check("A1 exit code 0", rc == 0, f"rc={rc}")
        log = h.adb_log()
        check("A2 dial intent recorded with right tel: URI",
              "adb shell am start -a android.intent.action.CALL "
              "-d tel:+201111111111" in log,
              f"log={h.adb_invocations()!r}")
        check("A3 hangup keyevent 6 recorded at end",
              h.keyevents(6) == 1, f"keyevent 6 count={h.keyevents(6)}")
        msgs = h.messages()
        check("A4 one message saved", len(msgs) == 1,
              f"messages={len(msgs)}")
        if msgs:
            m = msgs[0]
            check("A5 direction outbound", m.get("direction") == "outbound",
                  f"direction={m.get('direction')!r}")
            check("A6 purpose saved", m.get("purpose") == PURPOSE,
                  f"purpose={m.get('purpose')!r}")
            check("A7 dialed number saved",
                  m.get("caller_number") == NUMBER,
                  f"caller_number={m.get('caller_number')!r}")
            check("A8 outcome connected", m.get("outcome") == "connected",
                  f"outcome={m.get('outcome')!r}")
            check("A9 callee name captured", m.get("caller_name") == "محمد",
                  f"caller_name={m.get('caller_name')!r}")
            check("A10 summary has name + agreement",
                  "محمد" in (m.get("summary") or "")
                  and "اتفقنا نكمل بكرة" in (m.get("summary") or ""),
                  f"summary={m.get('summary')!r}")
            check("A11 transcript has callee lines",
                  any(t.get("speaker") == "CALLER"
                      and "محمد" in t.get("text", "")
                      for t in m.get("transcript", [])),
                  f"transcript={m.get('transcript')!r}")
            check("A12 transcript first Ramalah line is the outbound greeting "
                  "and mentions the purpose",
                  m.get("transcript") and
                  m["transcript"][0].get("speaker") == "RAMALAH" and
                  PURPOSE in m["transcript"][0].get("text", ""),
                  f"first={m['transcript'][0] if m.get('transcript') else None!r}")
        check("A13 Telegram summary captured",
              len(h.telegram_texts) == 1, f"telegram={h.telegram_texts!r}")
        if h.telegram_texts:
            check("A14 Telegram text format",
                  h.telegram_texts[0].startswith(
                      "📞 اتصال صادر إلى +201111111111 الساعة ")
                  and "محمد" in h.telegram_texts[0],
                  h.telegram_texts[0])
        check("A15 greeting spoken first and mentions the purpose",
              h.spoken and PURPOSE in h.spoken[0]
              and h.spoken[0].startswith("أهلاً، ده رمالة"),
              f"spoken={h.spoken!r}")
        print("\n--- Scenario A transcript (simulated outbound call) ---")
        for t in (msgs[0].get("transcript", []) if msgs else []):
            print(f"  {t['speaker']}: {t['text']}")
        print(f"  saved message: {msgs[0] if msgs else None}")
        print(f"  telegram: {h.telegram_texts[0] if h.telegram_texts else None}")
        print(f"  adb log: {h.adb_invocations()!r}")
        print("--- end scenario A ---\n")
    finally:
        h.restore()


def scenario_b():
    """No-answer, early IDLE: DIALING -> IDLE, no conversation."""
    h = Harness([DIALING, DIALING, IDLE, IDLE], [])
    try:
        rc, elapsed = h.run()
        check("B1 exit code 0 (no-answer is not an error)", rc == 0,
              f"rc={rc}")
        check("B2 exits promptly (< 35 s)", elapsed < 35,
              f"elapsed={elapsed:.1f}s")
        check("B3 dial was attempted", "tel:+201111111111" in h.adb_log())
        check("B4 conversation never started (nothing spoken)",
              h.spoken == [], f"spoken={h.spoken!r}")
        check("B5 no hangup needed (already IDLE)",
              h.keyevents(6) == 0, f"keyevent 6 count={h.keyevents(6)}")
        msgs = h.messages()
        check("B6 outcome no_answer recorded", len(msgs) == 1
              and msgs[0].get("outcome") == "no_answer",
              f"messages={msgs!r}")
        if msgs:
            check("B7 entry still has direction + purpose",
                  msgs[0].get("direction") == "outbound"
                  and msgs[0].get("purpose") == PURPOSE,
                  f"entry={msgs[0]!r}")
        check("B8 Telegram no-answer text captured",
              len(h.telegram_texts) == 1
              and h.telegram_texts[0].startswith(
                  "📞 اتصال صادر — +201111111111: لم يرد"),
              f"telegram={h.telegram_texts!r}")
        print(f"  scenario B telegram: "
              f"{h.telegram_texts[0] if h.telegram_texts else None}")
        print(f"  scenario B entry: {msgs[0] if msgs else None}\n")
    finally:
        h.restore()


def scenario_c():
    """No-answer, timeout: DIALING forever, --wait-seconds 4.

    Proves the wait cap is absolute without waiting the full 30 s.
    """
    h = Harness([DIALING] * 20, [])
    try:
        rc, elapsed = h.run(extra_args=["--wait-seconds", "4"])
        check("C1 exit code 0", rc == 0, f"rc={rc}")
        check("C2 exits at the cap (~4 s, well under 35 s)",
              3.0 <= elapsed < 10,
              f"elapsed={elapsed:.1f}s")
        check("C3 conversation never started", h.spoken == [],
              f"spoken={h.spoken!r}")
        check("C4 still-dialing call cancelled with keyevent 6",
              h.keyevents(6) == 1, f"keyevent 6 count={h.keyevents(6)}")
        msgs = h.messages()
        check("C5 outcome no_answer recorded", len(msgs) == 1
              and msgs[0].get("outcome") == "no_answer",
              f"messages={msgs!r}")
        check("C6 Telegram no-answer text captured",
              len(h.telegram_texts) == 1
              and "لم يرد" in h.telegram_texts[0],
              f"telegram={h.telegram_texts!r}")
    finally:
        h.restore()


def scenario_d():
    """Emergency number 122 — rejected before ANY adb call."""
    h = Harness([DIALING, ACTIVE], [])
    try:
        rc, elapsed = h.run(number="122", extra_args=[])
        check("D1 exit code 2 (invalid number)", rc == 2, f"rc={rc}")
        check("D2 ZERO adb invocations (never dialed)",
              h.adb_invocations() == [],
              f"invocations={h.adb_invocations()!r}")
        check("D3 no message saved", h.messages() == [])
        check("D4 no Telegram sent", h.telegram_texts == [],
              f"telegram={h.telegram_texts!r}")
    finally:
        h.restore()


def scenario_e():
    """Dial failure — bogus adb path: outcome dial_failed, exit 1."""
    h = Harness([DIALING, ACTIVE], [])
    try:
        old = {k: os.environ.get(k) for k in h.env}
        os.environ.update(h.env)
        try:
            rc = call_out.main(
                [NUMBER, PURPOSE, "--adb", "/nonexistent/adb-xyz",
                 "--messages", str(h.messages_path)])
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        check("E1 exit code 1 (dial failed)", rc == 1, f"rc={rc}")
        msgs = h.messages()
        check("E2 outcome dial_failed recorded", len(msgs) == 1
              and msgs[0].get("outcome") == "dial_failed",
              f"messages={msgs!r}")
        check("E3 Telegram dial-failed text captured",
              len(h.telegram_texts) == 1
              and "فشل الاتصال" in h.telegram_texts[0],
              f"telegram={h.telegram_texts!r}")
    finally:
        h.restore()


def scenario_f():
    """validate_number table."""
    cases = [
        ("+201111111111", True, "+201111111111"),
        ("01111111111", True, "01111111111"),
        ("+20 111 111 1111", True, "+201111111111"),
        ("0111-111-1111", True, "01111111111"),
        ("(011) 11111111", True, "01111111111"),
        ("122", False, None),
        ("911", False, None),
        ("112", False, None),
        ("123", False, None),
        ("180", False, None),
        ("999", False, None),
        ("+122", False, None),
        ("0111", False, None),
        ("12345", False, None),
        ("abc123456789", False, None),
        ("01111abc111", False, None),
        ("", False, None),
        ("+20111111111111111", False, None),  # 17 digits, over the limit
    ]
    for raw, want_ok, want_norm in cases:
        ok, val = call_out.validate_number(raw)
        if want_ok:
            check(f"F validate {raw!r} -> valid {want_norm!r}",
                  ok and val == want_norm, f"got ({ok}, {val!r})")
        else:
            check(f"F validate {raw!r} -> rejected",
                  not ok, f"got ({ok}, {val!r})")


def scenario_g():
    """Brain tool phone_call: refusal without spawning; valid spawns
    Popen once and returns immediately (no waiting)."""
    with mock.patch("subprocess.Popen") as popen:
        result = zaky_brain._run_tool(
            "phone_call", {"number": "122", "purpose": "x"})
        check("G1 emergency 122 refused by the brain tool",
              ("can't call" in result or "مش هقدر" in result),
              f"result={result!r}")
        check("G2 refusal spawns NO subprocess", popen.call_count == 0,
              f"Popen calls={popen.call_count}")
    with mock.patch("subprocess.Popen") as popen:
        popen.return_value = mock.MagicMock()
        started = time.monotonic()
        result = zaky_brain._run_tool(
            "phone_call",
            {"number": "+201111111111", "purpose": "متابعة الشقة"})
        elapsed = time.monotonic() - started
        check("G3 valid number returns immediately (< 2 s, no waiting)",
              elapsed < 2, f"elapsed={elapsed:.2f}s")
        check("G4 Popen called exactly once", popen.call_count == 1,
              f"Popen calls={popen.call_count}")
        if popen.call_count == 1:
            cmd = popen.call_args[0][0]
            check("G5 Popen runs call_out.py with the number + purpose",
                  any(str(a).endswith("call_out.py") for a in cmd)
                  and "+201111111111" in cmd
                  and "متابعة الشقة" in cmd,
                  f"cmd={cmd!r}")
            check("G6 Popen is detached (start_new_session on POSIX)",
                  popen.call_args[1].get("start_new_session") is True,
                  f"kwargs={popen.call_args[1]!r}")
        check("G7 return text confirms the call (Arabic purpose)",
              "بتصل" in result and "+201111111111" in result,
              f"result={result!r}")


def scenario_h():
    """Brain outbound persona checks (no network)."""
    p_out = zaky_brain._system_prompt(persona="outbound")
    p_def = zaky_brain._system_prompt(persona="default")
    p_recv = zaky_brain._system_prompt(persona="receptionist")
    check("H1 outbound system prompt differs from default",
          p_out != p_def and "calling on Karim's behalf" in p_out)
    check("H2 outbound prompt differs from receptionist prompt",
          p_out != p_recv)
    check("H3 outbound prompt forbids private info / promises",
          "NEVER reveal private info" in p_out
          and "NEVER promise money" in p_out)
    check("H4 _run_tool refuses phone_lock in outbound persona",
          zaky_brain._run_tool("phone_lock", {}, persona="outbound")
          == "tool unavailable in outbound mode")
    check("H5 _run_tool refuses phone_call in outbound persona "
          "(no nested dials mid-call)",
          zaky_brain._run_tool(
              "phone_call", {"number": NUMBER, "purpose": "x"},
              persona="outbound") == "tool unavailable in outbound mode")
    check("H6 _run_tool refuses phone_call in receptionist persona",
          zaky_brain._run_tool(
              "phone_call", {"number": NUMBER, "purpose": "x"},
              persona="receptionist")
          == "tool unavailable in receptionist mode")
    names_out = [d["name"] for d in
                 zaky_brain._outbound_tool_declarations()]
    check("H7 outbound declarations exclude phone tools + phone_call",
          not ({"phone_lock", "phone_unlock", "phone_open_app",
                "phone_call"} & set(names_out))
          and "get_time" in names_out, f"tools={names_out}")
    names_def = [d["name"] for d in zaky_brain._TOOL_DECLARATIONS]
    check("H8 default declarations include phone_call + phone tools",
          "phone_call" in names_def and "phone_lock" in names_def,
          f"tools={names_def}")
    check("H9 receptionist declarations unchanged (phone tools excluded, "
          "phone_call excluded too)",
          "phone_lock" not in [d["name"] for d in
                               zaky_brain._receptionist_tool_declarations()]
          and "phone_call" not in [d["name"] for d in
                                   zaky_brain._receptionist_tool_declarations()])
    st = {}
    reply = zaky_brain.respond("أنا محمد، اتفقنا نكمل بكرة", st,
                               persona="outbound")
    check("H10 respond(persona='outbound') works without a key "
          "(fallback, no crash)", isinstance(reply, str) and bool(reply),
          f"reply={reply!r}")
    st2 = {}
    reply2 = zaky_brain.respond("أنا محمد، اتفقنا نكمل بكرة", st2)
    check("H11 default persona respond() unchanged (same fallback)",
          reply2 == reply, f"default={reply2!r} outbound={reply!r}")
    tools = json.loads(
        (CALLS.parent / "brain" / "tools.json").read_text(encoding="utf-8"))
    names_json = [t["name"] for t in tools]
    check("H12 brain/tools.json lists phone_call with ar+en descriptions",
          "phone_call" in names_json
          and all("description_ar" in t and "description_en" in t
                  for t in tools if t["name"] == "phone_call"),
          f"tools.json names={names_json}")


def main():
    print("== Ramalah OUTBOUND call fake-adb simulation ==\n")
    scenario_a()
    scenario_b()
    scenario_c()
    scenario_d()
    scenario_e()
    scenario_f()
    scenario_g()
    scenario_h()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed.")
    if failed:
        print("FAILED:")
        for name, _ok, detail in failed:
            print(f"  - {name} {detail}")
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
