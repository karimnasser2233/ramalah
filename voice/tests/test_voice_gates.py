#!/usr/bin/env python3
"""Unit tests for the v3 voice package — no mic, no models, no audio hardware.

Covers: wake-word gate logic, quiet-hours logic (fake datetimes), conversation
timeout, echo gate, VAD min-speech, speaker fallback, clone fallback path,
echo measurement math + cable verification. Run from the voice/ folder:

    python -m unittest discover -s tests -v
    # or: python tests/test_voice_gates.py
"""
import json
import math
import os
import struct
import sys
import tempfile
import unittest
import wave
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "calls"))

import clone  # noqa: E402
import speaker_id  # noqa: E402
import wakeword  # noqa: E402
from voice_loop import (  # noqa: E402
    DEFAULT_VOICE_SETTINGS, VadGate, VoiceGate, in_quiet_hours,
    load_voice_settings,
)

try:
    import echo  # noqa: E402
except Exception:
    echo = None  # calls/echo.py importable in both trees; skip if absent


def _dt(h, m=0):
    return datetime(2026, 11, 27, h, m)


def _sine_wav(path, freq=200.0, seconds=3.0, rate=16000):
    frames = bytearray()
    for i in range(int(seconds * rate)):
        v = int(12000 * math.sin(2 * math.pi * freq * i / rate)
                + 4000 * math.sin(2 * math.pi * freq * 2 * i / rate))
        frames += struct.pack("<h", max(-32768, min(32767, v)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(frames))


class TestQuietHours(unittest.TestCase):
    def test_overnight_wrap(self):
        self.assertTrue(in_quiet_hours("22:00", "07:00", _dt(23, 30)))
        self.assertTrue(in_quiet_hours("22:00", "07:00", _dt(3, 0)))
        self.assertTrue(in_quiet_hours("22:00", "07:00", _dt(6, 59)))
        self.assertFalse(in_quiet_hours("22:00", "07:00", _dt(7, 0)))
        self.assertFalse(in_quiet_hours("22:00", "07:00", _dt(12, 0)))
        self.assertFalse(in_quiet_hours("22:00", "07:00", _dt(21, 59)))

    def test_daytime_range(self):
        self.assertTrue(in_quiet_hours("01:00", "05:00", _dt(3, 0)))
        self.assertFalse(in_quiet_hours("01:00", "05:00", _dt(6, 0)))

    def test_bad_config_never_blocks(self):
        self.assertFalse(in_quiet_hours("xx", "07:00", _dt(23, 0)))
        self.assertFalse(in_quiet_hours("22:00", "22:00", _dt(23, 0)))

    def test_gate_respects_enabled_flag(self):
        s = load_voice_settings()
        s["quiet_hours"] = {"enabled": False, "start": "22:00", "end": "07:00"}
        self.assertFalse(VoiceGate(s).is_quiet_hours(_dt(23, 0)))


class TestCombinedRule(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.gate = VoiceGate(load_voice_settings(), here=self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_wake_word_no_speech(self):
        ok, reason = self.gate.may_speak(wake_heard=False, now=_dt(12, 0))
        self.assertFalse(ok)
        self.assertEqual(reason, "no wake word")

    def test_wake_word_daytime_speaks(self):
        ok, reason = self.gate.may_speak(wake_heard=True, now=_dt(12, 0))
        self.assertTrue(ok)
        self.assertEqual(reason, "ok")

    def test_wake_word_wakes_quiet_hours(self):
        # wake word overrides quiet hours (spec: auto-sleeps UNLESS woken)
        ok, _ = self.gate.may_speak(wake_heard=True, now=_dt(23, 0))
        self.assertTrue(ok)

    def test_quiet_hours_without_wake_blocks(self):
        ok, reason = self.gate.may_speak(wake_heard=False, now=_dt(23, 0))
        self.assertFalse(ok)
        self.assertEqual(reason, "quiet hours")

    def test_muted_blocks_everything(self):
        self.gate.set_muted(True)
        ok, reason = self.gate.may_speak(wake_heard=True, now=_dt(12, 0))
        self.assertFalse(ok)
        self.assertEqual(reason, "muted")
        # push-to-talk does NOT override mute
        ok, _ = self.gate.may_speak(wake_heard=True, now=_dt(12, 0), push_to_talk=True)
        self.assertFalse(ok)

    def test_push_to_talk_overrides_wake_and_quiet(self):
        ok, _ = self.gate.may_speak(wake_heard=False, now=_dt(23, 0), push_to_talk=True)
        self.assertTrue(ok)

    def test_speaker_enforcement(self):
        s = load_voice_settings()
        s["speaker_id"] = {"enabled": True, "enforce": True, "threshold": 0.7}
        gate = VoiceGate(s, here=self.tmp.name)
        ok, reason = gate.may_speak(wake_heard=True, speaker_ok=False, now=_dt(12, 0))
        self.assertFalse(ok)
        self.assertEqual(reason, "speaker is not Karim")
        # enforcement OFF (the default): a stranger score only warns, never blocks
        ok, _ = self.gate.may_speak(wake_heard=True, speaker_ok=False, now=_dt(12, 0))
        self.assertTrue(ok)

    def test_echo_gate_blocks_while_speaking(self):
        from voice_loop import TTS_PLAYING
        TTS_PLAYING.set()
        try:
            ok, reason = self.gate.may_speak(wake_heard=True, now=_dt(12, 0))
            self.assertFalse(ok)
            self.assertIn("echo gate", reason)
            self.assertFalse(self.gate.mic_allowed())
            # push-to-talk overrides the echo gate
            ok, _ = self.gate.may_speak(wake_heard=True, now=_dt(12, 0), push_to_talk=True)
            self.assertTrue(ok)
        finally:
            TTS_PLAYING.clear()
        self.assertTrue(self.gate.mic_allowed())

    def test_mute_flag_file_roundtrip(self):
        self.assertFalse(self.gate.is_muted())
        self.assertTrue(self.gate.set_muted(True))
        self.assertTrue((Path(self.tmp.name) / ".muted").exists())
        self.assertFalse(self.gate.set_muted(False))
        self.assertFalse((Path(self.tmp.name) / ".muted").exists())

    def test_timeout(self):
        self.assertTrue(self.gate.conversation_timed_out(1000.0, now_ts=1030.0))
        self.assertTrue(self.gate.conversation_timed_out(1000.0, now_ts=1035.0))
        self.assertFalse(self.gate.conversation_timed_out(1000.0, now_ts=1010.0))


class TestWakeWord(unittest.TestCase):
    def test_arabic_variants(self):
        for text in ("يا ذكي افتح النور", "يَا ذَكِيّ، ايه الأخبار؟",
                     "يا زكي شغل الموسيقى", "يا ذكى اسمع"):
            heard, matched = wakeword.contains_wake_word(text)
            self.assertTrue(heard, text)
            self.assertIsNotNone(matched)

    def test_latin(self):
        self.assertTrue(wakeword.contains_wake_word("Hey Zaky, what time is it?")[0])
        self.assertTrue(wakeword.contains_wake_word("zaky")[0])

    def test_no_false_positives(self):
        for text in ("hello there", "التلفزيون شغال", "", "ذكي بس مش يا"):
            self.assertFalse(wakeword.contains_wake_word(text)[0], text)


class TestVad(unittest.TestCase):
    def test_min_speech_length(self):
        vad = VadGate(threshold=0.65, min_speech_s=0.8)
        # 0.5 s of loud speech -> rejected (TV mumble / half-word)
        self.assertFalse(vad.utterance_accepted([1500.0] * 5))
        # 1.2 s of loud speech -> accepted
        self.assertTrue(vad.utterance_accepted([1500.0] * 12))
        # loud blip surrounded by quiet -> rejected
        self.assertFalse(vad.utterance_accepted([100.0] * 20 + [1500.0] * 3 + [100.0] * 20))

    def test_threshold_stricter_than_old_500(self):
        vad = VadGate(threshold=0.65)
        self.assertGreater(vad.rms_floor, 500.0)
        self.assertFalse(vad.is_speech_rms(500.0))
        self.assertTrue(vad.is_speech_rms(2000.0))


class TestSpeakerFallback(unittest.TestCase):
    def test_enroll_and_verify_same_vs_different(self):
        with tempfile.TemporaryDirectory() as d:
            a = Path(d) / "a.wav"
            b = Path(d) / "b.wav"  # same voice (same pitch)
            c = Path(d) / "c.wav"  # different voice (different pitch)
            _sine_wav(a, freq=180.0)
            _sine_wav(b, freq=180.0)
            _sine_wav(c, freq=420.0)
            v = speaker_id.SpeakerVerifier(enrollment_path=Path(d) / "spk.json")
            v.enroll(a)
            ok_same, score_same, _ = v.check(b)
            ok_diff, score_diff, _ = v.check(c)
            self.assertIsNotNone(score_same)
            self.assertGreater(score_same, score_diff)
            self.assertTrue(ok_same)

    def test_not_enrolled_never_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            v = speaker_id.SpeakerVerifier(enrollment_path=Path(d) / "none.json")
            ok, score, method = v.check(Path(d) / "x.wav")
            self.assertTrue(ok)
            self.assertIsNone(score)
            self.assertIn("not-enrolled", method)


class TestCloneFallback(unittest.TestCase):
    def test_status_without_xtts(self):
        st = clone.clone_status()
        self.assertFalse(st["xtts_available"])  # VM has no TTS package
        self.assertEqual(st["active_engine"], "piper")
        self.assertEqual(clone.resolve_engine(), "piper")

    def test_enroll_test_approve_flow(self):
        with tempfile.TemporaryDirectory() as d:
            # point enrollment/approval at the tmp dir — never touch the real files
            old_enroll, old_approval = clone.ENROLL_FILE, clone.APPROVAL_FILE
            clone.ENROLL_FILE = Path(d) / "clone_enrollment.json"
            clone.APPROVAL_FILE = Path(d) / "clone_approved.json"
            try:
                wav = Path(d) / "karim.wav"
                _sine_wav(wav, freq=200.0, seconds=35.0)
                # too short -> refused
                short = Path(d) / "short.wav"
                _sine_wav(short, freq=200.0, seconds=3.0)
                with self.assertRaises(ValueError):
                    clone.enroll(short)
                rec = clone.enroll(wav)
                self.assertEqual(rec["status"], "pending_approval")
                # enrollment alone does NOT activate xtts (no approval, no XTTS)
                self.assertEqual(clone.resolve_engine(), "piper")
            finally:
                clone.ENROLL_FILE, clone.APPROVAL_FILE = old_enroll, old_approval


@unittest.skipIf(echo is None, "calls/echo.py not importable")
class TestEcho(unittest.TestCase):
    def test_echo_math(self):
        self.assertEqual(echo.echo_percent(1000.0, 20.0), 2.0)
        self.assertEqual(echo.echo_percent(1000.0, 610.0), 61.0)
        self.assertEqual(echo.echo_verdict(2.0)["level"], "good")
        self.assertEqual(echo.echo_verdict(61.0)["level"], "bad")

    def test_verify_without_hardware(self):
        r = echo.verify_second_cable(devices=[])
        self.assertEqual(r["verdict"], "none")

    def test_verify_mixed_single_cable(self):
        r = echo.verify_second_cable(devices=[
            {"name": "CABLE Output", "inputs": 2, "outputs": 0}])
        self.assertEqual(r["verdict"], "mixed")

    def test_verify_separated_two_cables(self):
        r = echo.verify_second_cable(devices=[
            {"name": "CABLE Output", "inputs": 2, "outputs": 0},
            {"name": "CABLE-A Output", "inputs": 2, "outputs": 0}])
        self.assertEqual(r["verdict"], "separated")

    def test_verify_voicemeeter(self):
        r = echo.verify_second_cable(devices=[
            {"name": "Voicemeeter Output (VB-Audio Voicemeeter VAIO)", "inputs": 8, "outputs": 0},
            {"name": "Voicemeeter Aux Output (VB-Audio Voicemeeter AUX)", "inputs": 8, "outputs": 0}])
        self.assertEqual(r["verdict"], "separated")

    def test_resample_rates(self):
        tone = echo.sine_tone_bytes(1000, 0.1, 22050)
        out = echo.resample_pcm16(tone, 22050, 16000)
        self.assertAlmostEqual(len(out) / len(tone), 16000 / 22050, delta=0.01)
        self.assertEqual(echo.check_sample_rates()["piper_rate_hz"], 22050)


class TestConfig(unittest.TestCase):
    def test_voice_json_has_all_keys(self):
        cfg = json.loads((HERE / "voice.json").read_text(encoding="utf-8"))
        for key in ("ar", "en", "engine", "wake_word", "push_to_talk", "vad",
                    "speaker_id", "quiet_hours", "timeout_s", "mute", "echo_gate"):
            self.assertIn(key, cfg, key)
        self.assertEqual(cfg["engine"], "piper")  # Piper stays the default
        self.assertEqual(cfg["timeout_s"], 30)
        self.assertEqual(cfg["vad"]["min_speech_s"], 0.8)


if __name__ == "__main__":
    unittest.main(verbosity=2)
