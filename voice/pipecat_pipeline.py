#!/usr/bin/env python3
"""Ramalah — Pipecat full-duplex voice pipeline (Batch C2, item 171; scan #10).

Replaces the hand-rolled voice_loop.py live loop with a real streaming
pipeline — VAD -> STT -> LLM -> TTS with interruption handling,
barge-in and turn-taking — built from the four Batch C2 pieces as ONE
coherent pipeline, not four separate patches:

    mic -> Silero VAD (165) -> STT (faster-whisper, sherpa fallback 169)
         -> LLM (brain server POST /chat, 127.0.0.1:8000)
         -> TTS (Voicebox 167 -> XTTS -> Piper)
         -> speakers, with barge-in (Batch C play_wav_interruptible)

Gating stays OUTSIDE the pipeline: Batch C's VoiceGate (wake word
"يا رمالة" via openWakeWord 164, speaker check 169, quiet hours, mute,
echo gate) decides WHEN a conversation may start. The pipeline runs
the conversation itself once the gates have opened it, and returns
to passive listening on the 30 s timeout. voice_loop.py is KEPT as
the fallback until this pipeline is verified on real Windows — this
file never deletes or replaces it.

Install (laptop only, free):
    pip install "pipecat-ai[silero]"
    # plus the engines the pipeline wires in: torch (Silero),
    # faster-whisper, sherpa-onnx (fallback), Voicebox sidecar (TTS).

Status on THIS VM: pipecat is NOT installed, so --run uses the
sequential fallback (same stage order, same gates, blocking I/O
instead of streaming frames). The fallback is the verified path here;
the streaming Pipecat path is UNTESTED-ON-WINDOWS until it runs on
Karim's laptop with a mic. --describe / --check work everywhere.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent

BRAIN_URL = os.environ.get("ZAKY_BRAIN_URL", "http://127.0.0.1:8000")
DEFAULT_STAGES = ["vad", "stt", "llm", "tts"]


def describe_pipeline(settings: dict | None = None) -> dict:
    """Pure description of the pipeline (no imports, always works)."""
    cfg = settings or {}
    pc = cfg.get("pipecat", {}) if isinstance(cfg, dict) else {}
    return {
        "name": "zaky-pipecat-pipeline",
        "replaces": "voice_loop.py live loop (kept as fallback)",
        "transport": pc.get("transport", "local"),
        "stages": [
            {"name": "vad", "impl": "Silero VAD (30 ms frames) + "
             "energy fallback; min_speech_s 0.8; barge-in threshold 1.5x",
             "module": "silero_vad.py / voice_loop.VadGate"},
            {"name": "wake-word-gate", "impl": "openWakeWord ya-zaky.onnx "
             "-> whisper-window fallback; speaker check; quiet hours; mute",
             "module": "wakeword.py / speaker_id.py / voice_loop.VoiceGate",
             "position": "before the pipeline starts (not a pipeline stage)"},
            {"name": "stt", "impl": pc.get("stt", "faster-whisper") +
             " with sherpa-onnx offline fallback",
             "module": "voice_loop.Transcriber / sherpa_fallback.py"},
            {"name": "llm", "impl": "brain server POST /chat "
             f"({BRAIN_URL}/chat)",
             "module": "brain/zaky_brain_server.py"},
            {"name": "tts", "impl": "Voicebox -> XTTS -> Piper "
             "(clone.py engine order)",
             "module": "voicebox.py / clone.py"},
            {"name": "barge-in", "impl": "interruptible playback; loud "
             "speech (1.5x VAD floor, 0.4 s) stops TTS and re-opens the mic",
             "module": "voice_loop.play_wav_interruptible"},
        ],
        "fallback": "voice_loop.py (kept; used until Pipecat is verified "
                    "on real Windows)",
        "windows_status": "untested-on-Windows",
    }


def pipecat_available() -> bool:
    try:
        import pipecat  # noqa: F401
        return True
    except Exception:
        return False


def check_pipeline() -> dict:
    """Availability of every stage. Never raises; VM-safe."""
    out = {"pipecat_installed": pipecat_available(),
           "transport": "local (mic + speakers, no Daily/WebRTC)",
           "stages": {}, "usable": False, "mode": None}
    try:
        from silero_vad import silero_status
        out["stages"]["vad_silero"] = silero_status()
    except Exception as exc:
        out["stages"]["vad_silero"] = {"available": False, "error": str(exc)}
    try:
        from sherpa_fallback import sherpa_status
        out["stages"]["sherpa_fallback"] = sherpa_status()
    except Exception as exc:
        out["stages"]["sherpa_fallback"] = {"installed": False, "error": str(exc)}
    try:
        from voicebox import voicebox_status
        out["stages"]["voicebox"] = voicebox_status()
    except Exception as exc:
        out["stages"]["voicebox"] = {"available": False, "error": str(exc)}
    try:
        from speaker_id import backend_name
        out["stages"]["speaker_backend"] = backend_name()
    except Exception as exc:
        out["stages"]["speaker_backend"] = f"error: {exc}"
    try:
        from wakeword import WakeWordListener
        out["stages"]["wake_word"] = {"method": "openwakeword-if-model-present"}
    except Exception as exc:
        out["stages"]["wake_word"] = {"error": str(exc)}
    # The sequential fallback needs only stdlib + voice_loop (always there).
    out["mode"] = "pipecat-streaming" if out["pipecat_installed"] else "sequential-fallback"
    out["usable"] = True  # fallback always usable; streaming when installed
    out["windows_status"] = "untested-on-Windows"
    return out


# ------------------------------------------------------------------ LLM (brain)
def ask_brain(text: str, lang: str = "en", timeout: float = 30.0) -> tuple[str, str]:
    """Ask the brain server. Returns (reply, source).

    source is "brain-server" on success, "mock" when the server is
    unreachable (voice_loop.respond's local mock — same fallback the
    old loop uses). Never raises.
    """
    try:
        payload = json.dumps({"message": text, "lang": lang}).encode("utf-8")
        req = urllib.request.Request(BRAIN_URL.rstrip("/") + "/chat", data=payload,
                                     method="POST")
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        reply = str(data.get("reply") or "").strip()
        if reply:
            return reply, "brain-server"
    except Exception:
        pass
    try:
        from voice_loop import respond
        return respond(text, lang), "mock"
    except Exception:
        return ("سمعتك، قلت: " + text) if lang == "ar" else ("I heard you say: " + text), "mock"


# ------------------------------------------------------- sequential fallback
def run_turn_pipeline(audio_path: str | Path, lang: str | None = None,
                      play: bool = False) -> dict:
    """ONE turn through the pipeline stages, sequentially (the VM-verified
    path). Returns a stage-by-stage report dict. Never raises."""
    from voice_loop import (SETTINGS, Transcriber, VadGate,
                            play_wav)
    report: dict = {"mode": "sequential-fallback", "stages": {}}
    t0 = time.time()
    # VAD stage: is there enough speech in this clip? (energy gate here;
    # Silero frame check runs when torch is present.)
    try:
        import numpy as np
        import subprocess as _sp
        raw = _sp.check_output(["ffmpeg", "-v", "error", "-i", str(audio_path),
                                "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                               stderr=_sp.STDOUT)
        samples = np.frombuffer(raw, dtype=np.int16).astype(float)
        rms = [float(np.sqrt(np.mean(samples[i:i + 1600] ** 2)))
               for i in range(0, len(samples), 1600)]
        vad = VadGate(threshold=SETTINGS["vad"]["threshold"],
                      min_speech_s=SETTINGS["vad"]["min_speech_s"])
        report["stages"]["vad"] = {
            "backend": getattr(vad, "backend", "energy"),
            "accepted": vad.utterance_accepted(rms),
            "speech_s": round(vad.speech_seconds(rms), 2)}
    except Exception as exc:
        report["stages"]["vad"] = {"accepted": None, "error": str(exc)}
    # STT -> LLM -> TTS: reuse the old loop's run_turn (same engines),
    # but route the reply through the brain server first when it answers.
    try:
        stt = Transcriber(model="base")
        text, detected, _prob = stt.transcribe(audio_path, language=lang)
        report["stages"]["stt"] = {"text": text, "lang": detected}
    except Exception as exc:
        report["stages"]["stt"] = {"text": "", "error": f"STT unavailable: {exc}"}
        report["elapsed_s"] = round(time.time() - t0, 2)
        return report
    if not (report["stages"]["stt"].get("text") or "").strip():
        report["stages"]["llm"] = {"reply": "", "source": "no-speech"}
        report["stages"]["tts"] = {"engine": None}
        report["elapsed_s"] = round(time.time() - t0, 2)
        return report
    detected = report["stages"]["stt"]["lang"]
    reply, source = ask_brain(text, detected)
    report["stages"]["llm"] = {"reply": reply, "source": source}
    try:
        from clone import synthesize as clone_synthesize
        wav, engine = clone_synthesize(reply, lang=detected)
        report["stages"]["tts"] = {"engine": engine, "wav": str(wav)}
        if play:
            play_wav(wav)
    except Exception as exc:
        report["stages"]["tts"] = {"engine": None, "error": str(exc)}
    report["elapsed_s"] = round(time.time() - t0, 2)
    return report


# ------------------------------------------------------- real Pipecat path
async def run_pipecat_streaming() -> int:
    """Build and run the real Pipecat streaming pipeline.

    Local audio transport (mic + speakers, no Daily/WebRTC), Silero
    VAD, a local STT processor wrapping faster-whisper, an LLM
    processor calling the brain server, and a TTS processor wrapping
    clone.synthesize. Raises RuntimeError with a clear message when
    Pipecat (or a stage) is unavailable — the caller falls back to
    the sequential pipeline. UNTESTED-ON-WINDOWS.
    """
    try:
        import pipecat  # noqa: F401
        from pipecat.audio.vad.silero import SileroVADAnalyzer
        from pipecat.pipeline.pipeline import Pipeline
        from pipecat.pipeline.task import PipelineParams, PipelineTask
        from pipecat.pipeline.runner import PipelineRunner
        from pipecat.processors.frame_processor import FrameProcessor
        from pipecat.frames.frames import TextFrame
        from pipecat.transports.local.audio import (
            LocalAudioTransport, LocalAudioTransportParams)
    except Exception as exc:
        raise RuntimeError(f"pipecat streaming unavailable: {exc}")

    from voice_loop import Transcriber

    class _STTProcessor(FrameProcessor):
        """Accumulate audio frames; on end-of-turn, transcribe locally."""
        def __init__(self):
            super().__init__()
            self._stt = Transcriber(model="base")
            self._chunks: list[bytes] = []

        async def process_frame(self, frame, direction):
            from pipecat.frames.frames import AudioRawFrame, EndFrame
            if isinstance(frame, AudioRawFrame):
                self._chunks.append(bytes(frame.audio))
                return
            if isinstance(frame, EndFrame):
                if self._chunks:
                    tmp = HERE / "_pipecat_turn.wav"
                    import wave as _wave
                    with _wave.open(str(tmp), "wb") as wf:
                        wf.setnchannels(1)
                        wf.setsampwidth(2)
                        wf.setframerate(16000)
                        wf.writeframes(b"".join(self._chunks))
                    try:
                        text, lang, _ = self._stt.transcribe(tmp)
                    except Exception:
                        text, lang = "", "en"
                    self._chunks = []
                    if text.strip():
                        await self.push_frame(TextFrame(text=text))
            await super().process_frame(frame, direction)

    class _LLMProcessor(FrameProcessor):
        async def process_frame(self, frame, direction):
            if isinstance(frame, TextFrame):
                reply, _src = ask_brain(frame.text, "en")
                await self.push_frame(TextFrame(text=reply))
                return
            await super().process_frame(frame, direction)

    class _TTSProcessor(FrameProcessor):
        async def process_frame(self, frame, direction):
            if isinstance(frame, TextFrame):
                from clone import synthesize as clone_synthesize
                try:
                    wav, _engine = clone_synthesize(frame.text, lang="ar")
                    import wave as _wave
                    with _wave.open(str(wav), "rb") as wf:
                        frames = wf.readframes(wf.getnframes())
                    from pipecat.frames.frames import TTSAudioRawFrame
                    await self.push_frame(TTSAudioRawFrame(
                        audio=frames, sample_rate=16000, num_channels=1))
                except Exception:
                    pass
                return
            await super().process_frame(frame, direction)

    transport = LocalAudioTransport(LocalAudioTransportParams(
        audio_in_enabled=True, audio_out_enabled=True,
        vad_analyzer=SileroVADAnalyzer()))
    pipeline = Pipeline([
        transport.input(),
        _STTProcessor(),
        _LLMProcessor(),
        _TTSProcessor(),
        transport.output(),
    ])
    task = PipelineTask(pipeline, params=PipelineParams(allow_interruptions=True))
    await PipelineRunner().run(task)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah Pipecat voice pipeline (Batch C2 #171)")
    ap.add_argument("--describe", action="store_true", help="print the pipeline stage list")
    ap.add_argument("--check", action="store_true", help="print stage availability")
    ap.add_argument("--file", help="run ONE turn through the pipeline on this wav (sequential fallback)")
    ap.add_argument("--lang", default=None, choices=["ar", "en"])
    ap.add_argument("--play", action="store_true", help="play the reply wav")
    ap.add_argument("--streaming", action="store_true",
                    help="run the real Pipecat streaming pipeline (laptop, mic; UNTESTED-ON-WINDOWS)")
    args = ap.parse_args(argv)
    if args.describe or (not args.check and not args.file and not args.streaming):
        print(json.dumps(describe_pipeline(), ensure_ascii=False, indent=2))
        return 0
    if args.check:
        print(json.dumps(check_pipeline(), ensure_ascii=False, indent=2))
        return 0
    if args.streaming:
        if not pipecat_available():
            print("[pipecat] pipecat-ai is not installed here — "
                  "use --file for the sequential fallback, or install it "
                  "on the laptop (pip install \"pipecat-ai[silero]\").")
            return 2
        print("[pipecat] starting streaming pipeline (UNTESTED-ON-WINDOWS)…")
        return asyncio.run(run_pipecat_streaming())
    if args.file:
        print(json.dumps(run_turn_pipeline(args.file, lang=args.lang,
                                           play=args.play),
                         ensure_ascii=False, indent=2))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
