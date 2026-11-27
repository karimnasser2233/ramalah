#!/usr/bin/env python3
"""Fake-adb simulation tests for the AI Receptionist (calls/zaky_receptionist.py).

Runs the watcher IN-PROCESS with:
  * a stub `adb` (tests/fake_adb.py) returning canned dumpsys outputs,
  * injected record/transcribe/speak callables (no sounddevice / Piper /
    Whisper needed),
  * a stubbed brain (fixed script — no Gemini, no network),
  * stubbed zaky_notify.send_telegram / speak (captured, never sent).

Scenarios:
  A. Full call — RINGING +201111111111 -> answer (keyevent 5) ->
     scripted caller ("أنا أحمد..." then "مع السلامة") -> hangup
     (keyevent 6) -> messages.json entry + Telegram text captured.
  B. Allowlist mode blocks a non-listed number (no keyevent 5).
  C. enabled=false does nothing (no keyevent 5).
  D. Same ringing event run twice -> answered only once (no 2nd keyevent 5).
  E. Garbage dumpsys output -> no crash, no answer, poll continues.
  F. Brain unit checks — receptionist persona: phone-control tools are
     refused by _run_tool and filtered from the Gemini declarations,
     while the default persona keeps them.

Run:  python tests/test_receptionist.py
Exit code 0 = all PASS.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CALLS = HERE.parent
sys.path.insert(0, str(CALLS))
sys.path.insert(0, str(CALLS.parent / "brain"))

import zaky_brain  # noqa: E402
import zaky_notify  # noqa: E402
import zaky_receptionist as rec  # noqa: E402

RINGING = (
    "Calls:\n"
    "  Call [id=1, state=RINGING, created=2026-11-26T12:00:00]:\n"
    "    mHandle=tel:+201111111111\n"
)
IDLE = "Calls:\n  (none)\n"
GARBAGE = "garbage $$$ not a dump \x00\x01\x02\n"

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}"
          + (f" — {detail}" if detail else ""))


class Harness:
    """Temp dir + stub adb + injected audio/brain/notify for one scenario."""

    def __init__(self, config, telecom_seq, caller_lines):
        self.tmp = Path(tempfile.mkdtemp(prefix="zaky_recv_test_"))
        self.config_path = self.tmp / "receptionist.json"
        self.state_path = self.tmp / "receptionist-state.json"
        self.messages_path = self.tmp / "messages.json"
        self.config_path.write_text(json.dumps(config, ensure_ascii=False),
                                    encoding="utf-8")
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
        # Injected conversation leg.
        self.caller_lines = list(caller_lines)
        self.spoken = []
        rec.RECORD_FN = lambda device: b"\x00\x00" * 160
        rec.TRANSCRIBE_FN = lambda wav: (
            self.caller_lines.pop(0) if self.caller_lines else "")
        rec.SPEAK_FN = lambda text: self.spoken.append(text)
        rec.BRAIN_FN = self._fake_brain
        # Captured notify (no network).
        self.telegram_texts = []
        self.spoken_notify = []
        self._orig_telegram = zaky_notify.send_telegram
        self._orig_speak = zaky_notify.speak
        zaky_notify.send_telegram = lambda t: (
            self.telegram_texts.append(t), True)[1]
        zaky_notify.speak = lambda t: (
            self.spoken_notify.append(t), True)[1]
        # Stub adb: the fake_adb.py script itself (executable, shebang),
        # passed as the --adb argument.
        self.adb = str(HERE / "fake_adb.py")

    def _fake_brain(self, text, state):
        if "أحمد" in text:
            state["name"] = "أحمد"
            state["message"] = "عايز كريم في شغل، قوله يكلمني"
            return "تمام يا أحمد، سجّلت رسالتك. في حاجة تانية؟"
        if "مع السلامة" in text:
            state["ended"] = True
            return "مع السلامة."
        return "ممكن تعيد اللي قولته؟"

    def run_once(self):
        # subprocess env for the stub adb comes from os.environ, so set
        # the FAKE_ADB_* vars there for the duration of the run.
        old = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        try:
            rec.main(["--once", "--adb", self.adb,
                      "--config", str(self.config_path),
                      "--state", str(self.state_path),
                      "--messages", str(self.messages_path)])
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def adb_log(self):
        return self.log_path.read_text(encoding="utf-8")

    def keyevents(self, code):
        return self.adb_log().count(f"keyevent {code}")

    def messages(self):
        return json.loads(self.messages_path.read_text(encoding="utf-8"))

    def restore(self):
        zaky_notify.send_telegram = self._orig_telegram
        zaky_notify.speak = self._orig_speak
        rec.RECORD_FN = rec.TRANSCRIBE_FN = rec.SPEAK_FN = None
        rec.BRAIN_FN = None


def base_config(**over):
    cfg = {"enabled": True, "mode": "all", "allowlist": [],
           "quiet_hours": None,
           "greeting": "أهلاً، ده رمالة، مساعد كريم الشخصي. "
                       "كريم مش متاح دلوقتي — ممكن آخد رسالة؟"}
    cfg.update(over)
    return cfg


def scenario_a():
    """Full call: answer -> scripted conversation -> hangup -> message."""
    h = Harness(base_config(),
                [RINGING, RINGING, RINGING, RINGING, IDLE],
                ["أنا أحمد، عايز كريم في شغل، قوله يكلمني", "مع السلامة"])
    try:
        h.run_once()
        check("A1 answer keyevent 5 sent", h.keyevents(5) == 1,
              f"keyevent 5 count={h.keyevents(5)}")
        check("A2 hangup keyevent 6 sent", h.keyevents(6) == 1,
              f"keyevent 6 count={h.keyevents(6)}")
        msgs = h.messages()
        check("A3 one message saved", len(msgs) == 1,
              f"messages={len(msgs)}")
        if msgs:
            m = msgs[0]
            check("A4 caller number saved",
                  m.get("caller_number") == "+201111111111",
                  f"caller_number={m.get('caller_number')!r}")
            check("A5 caller name captured", m.get("caller_name") == "أحمد",
                  f"caller_name={m.get('caller_name')!r}")
            check("A6 summary has name+message",
                  "أحمد" in (m.get("summary") or "")
                  and "عايز كريم في شغل" in (m.get("summary") or ""),
                  f"summary={m.get('summary')!r}")
            check("A7 transcript has caller lines",
                  any(t.get("speaker") == "CALLER"
                      and "أحمد" in t.get("text", "")
                      for t in m.get("transcript", [])),
                  f"transcript={m.get('transcript')!r}")
        check("A8 Telegram summary captured", len(h.telegram_texts) == 1,
              f"telegram={h.telegram_texts!r}")
        if h.telegram_texts:
            check("A9 Telegram text format",
                  h.telegram_texts[0].startswith("📞 مكالمة واردة — "
                                                 "+201111111111 الساعة ")
                  and "أحمد" in h.telegram_texts[0],
                  h.telegram_texts[0])
        check("A10 greeting spoken first",
              h.spoken and h.spoken[0].startswith("أهلاً، ده رمالة"),
              f"spoken={h.spoken!r}")
        print("\n--- Scenario A transcript (simulated call) ---")
        for t in (msgs[0].get("transcript", []) if msgs else []):
            print(f"  {t['speaker']}: {t['text']}")
        print(f"  saved message: {msgs[0] if msgs else None}")
        print(f"  telegram: {h.telegram_texts[0] if h.telegram_texts else None}")
        print("--- end scenario A ---\n")
    finally:
        h.restore()


def scenario_b():
    """Allowlist mode blocks a non-listed number."""
    h = Harness(base_config(mode="allowlist",
                            allowlist=["+201000000000"]),
                [RINGING, IDLE], ["أنا أحمد"])
    try:
        h.run_once()
        check("B1 allowlist blocks non-listed number (no keyevent 5)",
              h.keyevents(5) == 0, f"keyevent 5 count={h.keyevents(5)}")
        check("B2 no message saved", h.messages() == [])
    finally:
        h.restore()


def scenario_c():
    """enabled=false does nothing."""
    h = Harness(base_config(enabled=False),
                [RINGING, IDLE], ["أنا أحمد"])
    try:
        h.run_once()
        check("C1 disabled config: no keyevent 5", h.keyevents(5) == 0,
              f"keyevent 5 count={h.keyevents(5)}")
        check("C2 disabled config: no message", h.messages() == [])
    finally:
        h.restore()


def scenario_d():
    """Same ringing event twice -> answered only once."""
    h = Harness(base_config(),
                [RINGING, RINGING, RINGING, RINGING, IDLE],
                ["أنا أحمد، عايز كريم في شغل، قوله يكلمني", "مع السلامة"])
    try:
        h.run_once()
        first5 = h.keyevents(5)
        # Replay the SAME ringing event (fresh adb counter, same state).
        h.count_path.write_text("0", encoding="utf-8")
        h.caller_lines = ["أنا أحمد، عايز كريم في شغل، قوله يكلمني",
                          "مع السلامة"]
        h.run_once()
        check("D1 first run answered once", first5 == 1,
              f"first keyevent 5 count={first5}")
        check("D2 second run did NOT answer again",
              h.keyevents(5) == 1,
              f"total keyevent 5 count={h.keyevents(5)}")
        check("D3 still exactly one message", len(h.messages()) == 1,
              f"messages={len(h.messages())}")
    finally:
        h.restore()


def scenario_e():
    """Garbage dumpsys output -> no crash, no answer."""
    h = Harness(base_config(), [GARBAGE, GARBAGE], [])
    try:
        h.run_once()  # would raise if the watcher crashed
        check("E1 garbage dumpsys: no crash, no keyevent 5",
              h.keyevents(5) == 0, f"keyevent 5 count={h.keyevents(5)}")
        check("E2 garbage dumpsys: no message", h.messages() == [])
    finally:
        h.restore()


def scenario_f():
    """Brain persona checks (no network)."""
    check("F1 _run_tool refuses phone_lock in receptionist persona",
          zaky_brain._run_tool("phone_lock", {},
                               persona="receptionist")
          == "tool unavailable in receptionist mode")
    check("F2 _run_tool refuses phone_unlock in receptionist persona",
          zaky_brain._run_tool("phone_unlock", {},
                               persona="receptionist")
          == "tool unavailable in receptionist mode")
    check("F3 _run_tool refuses phone_open_app in receptionist persona",
          zaky_brain._run_tool("phone_open_app", {"package": "com.x"},
                               persona="receptionist")
          == "tool unavailable in receptionist mode")
    names = [d["name"] for d in
             zaky_brain._receptionist_tool_declarations()]
    check("F4 receptionist declarations exclude phone tools",
          not ({"phone_lock", "phone_unlock", "phone_open_app"} & set(names))
          and "get_time" in names, f"tools={names}")
    check("F5 default declarations still include phone tools",
          "phone_lock" in [d["name"] for d in zaky_brain._TOOL_DECLARATIONS])
    st = {}
    reply = zaky_brain.respond("أنا أحمد، عايز كريم", st,
                               persona="receptionist")
    check("F6 respond(persona='receptionist') works without a key "
          "(fallback, no crash)", isinstance(reply, str) and bool(reply),
          f"reply={reply!r}")
    st2 = {}
    reply2 = zaky_brain.respond("أنا أحمد، عايز كريم", st2)
    check("F7 default persona respond() unchanged (same fallback)",
          reply2 == reply, f"default={reply2!r} receptionist={reply!r}")
    p = zaky_brain._system_prompt(persona="receptionist")
    check("F8 receptionist system prompt differs from default",
          p != zaky_brain._system_prompt(persona="default")
          and "unavailable" in p)
    check("F9 quiet hours overnight wrap (23:00-07:00, 02:00 in range)",
          rec._in_quiet_hours({"start": "23:00", "end": "07:00"},
                              __import__("datetime").datetime(2026, 11, 26,
                                                            2, 0)))
    check("F10 quiet hours daytime out of range (12:00 not in range)",
          not rec._in_quiet_hours({"start": "23:00", "end": "07:00"},
                                  __import__("datetime").datetime(2026, 11, 26,
                                                                12, 0)))


def main():
    print("== Ramalah Receptionist fake-adb simulation ==\n")
    scenario_a()
    scenario_b()
    scenario_c()
    scenario_d()
    scenario_e()
    scenario_f()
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
