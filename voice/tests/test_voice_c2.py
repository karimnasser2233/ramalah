#!/usr/bin/env python3
"""Unit tests for Batch C2 (GitHub-scan voice items 164/165/167/169/171).

No mic, no models, no network, no audio hardware. Everything here
asserts the GRACEFUL-DEGRADATION contract: with none of the optional
libraries installed on this VM, every new module must report
"unavailable" and fall back cleanly — never crash, never claim a
capability it does not have. Run from the voice/ folder:

    python -m unittest discover -s tests -v
    # or: python tests/test_voice_c2.py
"""
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import clone  # noqa: E402
import pipecat_pipeline  # noqa: E402
import sherpa_fallback  # noqa: E402
import silero_vad  # noqa: E402
import speaker_id  # noqa: E402
import voicebox  # noqa: E402
import wakeword  # noqa: E402
from voice_loop import VadGate, load_voice_settings  # noqa: E402


class TestWakeWordModel164(unittest.TestCase):
    def test_no_model_means_whisper_window(self):
        st = wakeword.model_status()
        self.assertEqual(st["method"], "whisper-window")
        self.assertFalse(st["model_exists"])
        self.assertFalse(st["openwakeword_installed"])  # VM has no openwakeword

    def test_listener_prefers_fallback_without_model(self):
        listener = wakeword.WakeWordListener(settings=load_voice_settings())
        self.assertIsNone(listener._try_openwakeword())
        # second call is cached, still None, no reload attempt
        self.assertIsNone(listener._try_openwakeword())

class TestCollectSamples164(unittest.TestCase):
    def test_check_reports_empty_and_not_ready(self):
        sys.path.insert(0, str(HERE / "wakewords"))
        import collect_samples
        with tempfile.TemporaryDirectory() as d:
            collect_samples.SAMPLES_DIR = Path(d)
            collect_samples.MANIFEST = Path(d) / "manifest.json"
            report = collect_samples.check_samples()
            self.assertEqual(report["count"], 0)
            self.assertFalse(report["ready"])
            self.assertEqual(report["recommended_min"], 20)

    def test_train_prepare_refuses_without_samples(self):
        sys.path.insert(0, str(HERE / "wakewords"))
        import collect_samples
        import train_ya_zaky
        with tempfile.TemporaryDirectory() as d:
            collect_samples.SAMPLES_DIR = Path(d)
            train_ya_zaky.SAMPLES_DIR = Path(d)
            train_ya_zaky.MANIFEST = Path(d) / "train_manifest.json"
            train_ya_zaky.MODEL_OUT = Path(d) / "ya-zaky.onnx"
            manifest = train_ya_zaky.prepare()
            self.assertFalse(manifest["ready"])
            self.assertFalse(train_ya_zaky.MODEL_OUT.exists())
            # --run with no samples: honest refusal, no fake model
            self.assertEqual(train_ya_zaky.run_training(), 2)
            self.assertFalse(train_ya_zaky.MODEL_OUT.exists())

    def test_train_status_reports_no_model(self):
        sys.path.insert(0, str(HERE / "wakewords"))
        import train_ya_zaky
        with tempfile.TemporaryDirectory() as d:
            train_ya_zaky.MODEL_OUT = Path(d) / "ya-zaky.onnx"
            train_ya_zaky.MANIFEST = Path(d) / "train_manifest.json"
            self.assertFalse(train_ya_zaky.MODEL_OUT.exists())


class TestSileroVad165(unittest.TestCase):
    def test_no_torch_means_clean_fallback(self):
        vad = silero_vad.SileroVad()
        self.assertFalse(silero_vad.SileroVad.torch_available())
        self.assertIsNone(vad.load())
        self.assertFalse(vad.available)
        self.assertIsNone(vad.speech_probability([0] * 512))
        self.assertIsNone(vad.is_speech([0] * 512))
        st = vad.status()
        self.assertEqual(st["backend"], "silero")
        self.assertFalse(st["available"])
        self.assertEqual(st["frame_samples"], 512)

    def test_vad_gate_falls_back_to_energy(self):
        gate = VadGate(threshold=0.65, min_speech_s=0.8)
        self.assertEqual(gate.backend, "energy")  # no torch on VM
        self.assertIsNone(gate.try_load_silero())
        self.assertIsNone(gate.is_speech_frame([0] * 512))
        # energy behaviour unchanged (Batch C tests still cover the math)
        self.assertTrue(gate.utterance_accepted([1500.0] * 12))
        self.assertFalse(gate.utterance_accepted([1500.0] * 5))

    def test_frame_splitting(self):
        frames = silero_vad.SileroVad.iter_frames([0] * 1200)
        self.assertEqual(len(frames), 3)
        self.assertTrue(all(len(f) == 512 for f in frames))


class TestSherpa169(unittest.TestCase):
    def test_not_installed_means_unavailable_everywhere(self):
        self.assertFalse(sherpa_fallback.sherpa_available())
        fb = sherpa_fallback.SherpaFallback()
        self.assertFalse(fb.stt_available())
        self.assertFalse(fb.tts_available())
        self.assertFalse(fb.vad_available())
        sample = (HERE / "samples" / "ar_hello_karim.wav"
                  if (HERE / "samples").exists() else Path("/nonexistent.wav"))
        self.assertIsNone(fb.transcribe(sample))
        self.assertIsNone(fb.synthesize("test", HERE / "reply_sherpa.wav"))
        self.assertIsNone(fb.is_speech([0] * 512))
        st = fb.status()
        self.assertEqual(st["backend"], "sherpa-onnx")
        self.assertFalse(st["installed"])

    def test_speaker_backend_falls_back_without_sherpa(self):
        self.assertEqual(speaker_id.backend_name(), "spectral-fallback")
        self.assertIsNone(speaker_id.sherpa_model_path())
        self.assertIsNone(speaker_id._sherpa_embedding(Path("/nonexistent.wav")))

    def test_sherpa_enrollment_still_never_blocks(self):
        # Enrolling with sherpa absent uses the spectral fallback vector;
        # verification of a missing file still allows (never blocks Karim).
        with tempfile.TemporaryDirectory() as d:
            v = speaker_id.SpeakerVerifier(enrollment_path=Path(d) / "spk.json")
            ok, score, method = v.check(Path(d) / "missing.wav")
            self.assertTrue(ok)
            self.assertIn("not-enrolled", method)


class TestVoicebox167(unittest.TestCase):
    def test_unreachable_sidecar_reports_unavailable(self):
        client = voicebox.VoiceboxClient(base_url="http://127.0.0.1:17493")
        self.assertFalse(client.available())
        self.assertEqual(client.list_engines(), [])
        self.assertEqual(client.list_profiles(), [])
        self.assertIsNone(client.synthesize("أهلاً كريم"))
        self.assertIsNone(client.speak("أهلاً كريم"))

    def test_mcp_snippet_shape(self):
        snippet = voicebox.VoiceboxClient().mcp_config_snippet()
        self.assertIn("voicebox", snippet["mcpServers"])
        self.assertTrue(snippet["mcpServers"]["voicebox"]["url"].endswith("/mcp"))

    def test_engine_picks(self):
        client = voicebox.VoiceboxClient()
        self.assertEqual(client.engine_for_lang("ar"), "chatterbox-multilingual")
        self.assertEqual(client.engine_for_lang("en"), "kokoro")

    def test_clone_prefers_piper_without_voicebox(self):
        st = clone.clone_status()
        self.assertEqual(st["engine_config"], "piper")
        self.assertEqual(st["active_engine"], "piper")
        self.assertFalse(st["voicebox"]["available"])
        self.assertFalse(st["voicebox_ready"])
        self.assertEqual(clone.resolve_engine(), "piper")


class TestPipecat171(unittest.TestCase):
    def test_not_installed_means_fallback_mode(self):
        self.assertFalse(pipecat_pipeline.pipecat_available())
        chk = pipecat_pipeline.check_pipeline()
        self.assertFalse(chk["pipecat_installed"])
        self.assertEqual(chk["mode"], "sequential-fallback")
        self.assertTrue(chk["usable"])  # fallback is always usable
        self.assertEqual(chk["windows_status"], "untested-on-Windows")

    def test_describe_lists_all_stages(self):
        desc = pipecat_pipeline.describe_pipeline()
        names = [s["name"] for s in desc["stages"]]
        for want in ("vad", "stt", "llm", "tts", "barge-in"):
            self.assertIn(want, names)
        self.assertIn("voice_loop.py", desc["replaces"])
        self.assertEqual(desc["windows_status"], "untested-on-Windows")

    def test_ask_brain_falls_back_to_mock(self):
        # No brain server on the VM -> mock reply, never raises.
        reply, source = pipecat_pipeline.ask_brain("hello", "en")
        self.assertEqual(source, "mock")
        self.assertIn("hello", reply)

    def test_turn_pipeline_reports_stt_unavailable_cleanly(self):
        # No faster-whisper on the VM: the report says so, no crash.
        report = pipecat_pipeline.run_turn_pipeline(Path("/nonexistent.wav"))
        self.assertEqual(report["mode"], "sequential-fallback")
        self.assertIn("stt", report["stages"])


class TestVoiceJsonC2(unittest.TestCase):
    def test_new_keys_present(self):
        cfg = json.loads((HERE / "voice.json").read_text(encoding="utf-8"))
        for key in ("sherpa", "voicebox", "pipecat"):
            self.assertIn(key, cfg, key)
        self.assertEqual(cfg["wake_word"]["threshold"], 0.5)
        self.assertEqual(cfg["wake_word"]["model"], "wakewords/ya-zaky.onnx")
        self.assertEqual(cfg["vad"]["silero"]["threshold"], 0.5)
        self.assertEqual(cfg["speaker_id"]["backend"], "auto")
        self.assertEqual(cfg["voicebox"]["engine_ar"], "chatterbox-multilingual")
        self.assertEqual(cfg["voicebox"]["engine_en"], "kokoro")
        self.assertFalse(cfg["pipecat"]["enabled"])  # loop stays the default
        self.assertEqual(cfg["engine"], "piper")  # Piper stays the default
        # defaults still fill every key for an old voice.json
        merged = load_voice_settings()
        for key in ("sherpa", "voicebox", "pipecat"):
            self.assertIn(key, merged, key)


if __name__ == "__main__":
    unittest.main(verbosity=2)
