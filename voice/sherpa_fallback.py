#!/usr/bin/env python3
"""Ramalah — sherpa-onnx offline fallback (Batch C2, item 169; scan #8).

Fully offline STT / TTS / VAD in ONE ONNX runtime, used when the
primary engines are unavailable:

    faster-whisper missing  -> sherpa STT (Whisper model, ONNX)
    Piper missing           -> sherpa TTS (Kokoro / VITS model, ONNX)
    Silero/torch missing    -> sherpa VAD (its own Silero VAD model)

And sherpa is also the PREFERRED speaker-ID backend in speaker_id.py
(SpeakerEmbeddingExtractor — 3D-Speaker / WeSpeaker embeddings).

Install (laptop only, free):
    pip install sherpa-onnx
    # models come from the sherpa-onnx GitHub releases page
    # ("speaker-recongition-models" for the speaker model,
    #  whisper / tts model packs for STT/TTS) — download into
    #  voice/sherpa-models/ (see sherpa_models() below).
    # Nothing is downloaded by importing this module.

Model files are resolved from voice.json "sherpa" (models_dir +
per-task file names) or env ZAKY_SHERPA_MODELS_DIR. Files do NOT
exist in this repo — they are downloaded on Karim's laptop.

Graceful degradation (hard rule): sherpa-onnx not installed, or a
model file missing -> every method returns the "unavailable" answer
(None / False) and NEVER raises. The voice loop keeps working on its
primary engines.
"""

from __future__ import annotations

import json
import os
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_MODELS_DIR = HERE / "sherpa-models"

# Model file names (sherpa-onnx releases; verify on the releases page
# at download time — these are the packs the project publishes).
DEFAULT_SPEAKER_MODEL = "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
DEFAULT_STT_ENCODER = "sherpa-onnx-whisper-base.en-encoder.int8.onnx"  # placeholder name pattern
DEFAULT_STT_DECODER = "sherpa-onnx-whisper-base.en-decoder.int8.onnx"


def models_dir() -> Path:
    env = os.environ.get("ZAKY_SHERPA_MODELS_DIR", "").strip()
    if env:
        return Path(env)
    try:
        cfg = json.loads((HERE / "voice.json").read_text(encoding="utf-8"))
        d = str((cfg.get("sherpa", {}) or {}).get("models_dir", "")).strip()
        if d:
            return HERE / d if not Path(d).is_absolute() else Path(d)
    except (OSError, ValueError):
        pass
    return DEFAULT_MODELS_DIR


def sherpa_available() -> bool:
    """True when the sherpa_onnx package imports. Never raises."""
    try:
        import sherpa_onnx  # noqa: F401
        return True
    except Exception:
        return False


def _read_wav_samples(path: str | Path):
    """Mono 16 kHz float32 samples from a wav (stdlib wave + ffmpeg fallback)."""
    import numpy as np
    try:
        with wave.open(str(path), "rb") as wf:
            nch, width, rate = wf.getnchannels(), wf.getsampwidth(), wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        if width == 2:
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif width == 1:
            samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        else:
            return None, None
        if nch > 1:
            samples = samples.reshape(-1, nch)[:, 0]
        if rate != 16000:
            # crude linear resample to 16 kHz
            idx = (np.arange(int(len(samples) * 16000 / rate)) * rate / 16000).astype(int)
            samples = samples[np.clip(idx, 0, len(samples) - 1)]
        return samples, 16000
    except Exception:
        return None, None


class SherpaFallback:
    """Offline STT/TTS/VAD via sherpa-onnx. Lazy, guarded, never raises
    on construction — availability is reported by status()."""

    def __init__(self, models_dir_path: str | Path | None = None):
        self.models_dir = Path(models_dir_path) if models_dir_path else models_dir()
        self._recognizer = None
        self._tts = None
        self._vad = None
        self._errors: dict[str, str] = {}

    # -- config ----------------------------------------------------------
    def _cfg(self) -> dict:
        try:
            cfg = json.loads((HERE / "voice.json").read_text(encoding="utf-8"))
            return (cfg.get("sherpa", {}) or {}) if isinstance(cfg, dict) else {}
        except (OSError, ValueError):
            return {}

    def _model_path(self, key: str, default: str) -> Path:
        name = str(self._cfg().get(key, "") or default).strip()
        return self.models_dir / name

    # -- STT --------------------------------------------------------------
    def stt_available(self) -> bool:
        return self._get_recognizer() is not None

    def _get_recognizer(self):
        if self._recognizer is not None:
            return self._recognizer
        if not sherpa_available():
            self._errors["stt"] = "sherpa-onnx not installed"
            return None
        try:
            import sherpa_onnx
            cfg = self._cfg()
            encoder = self._model_path("stt_encoder", DEFAULT_STT_ENCODER)
            decoder = self._model_path("stt_decoder", DEFAULT_STT_DECODER)
            tokens = self._model_path("stt_tokens", "tokens.txt")
            missing = [str(p) for p in (encoder, decoder, tokens) if not p.exists()]
            if missing:
                self._errors["stt"] = "missing model files: " + ", ".join(missing)
                return None
            recognizer = sherpa_onnx.OfflineRecognizer.from_whisper(
                encoder=str(encoder), decoder=str(decoder),
                tokens=str(tokens), language=str(cfg.get("stt_language", "ar")),
                task="transcribe", num_threads=2)
            self._recognizer = recognizer
            return recognizer
        except Exception as exc:
            self._errors["stt"] = str(exc)
            return None

    def transcribe(self, audio_path: str | Path) -> dict | None:
        """Offline STT. Returns {"text","lang"} or None if unavailable."""
        rec = self._get_recognizer()
        samples, rate = _read_wav_samples(audio_path)
        if rec is None or samples is None:
            return None
        try:
            stream = rec.create_stream()
            stream.accept_waveform(rate, samples)
            rec.decode_stream(stream)
            text = str(stream.result.text or "").strip()
            return {"text": text, "lang": str(self._cfg().get("stt_language", "ar"))}
        except Exception as exc:
            self._errors["stt"] = str(exc)
            return None

    # -- TTS --------------------------------------------------------------
    def tts_available(self) -> bool:
        return self._get_tts() is not None

    def _get_tts(self):
        if self._tts is not None:
            return self._tts
        if not sherpa_available():
            self._errors["tts"] = "sherpa-onnx not installed"
            return None
        try:
            import sherpa_onnx
            cfg = self._cfg()
            model = self._model_path("tts_model", "")
            if not str(cfg.get("tts_model", "")).strip() or not model.exists():
                self._errors["tts"] = ("no TTS model configured — set "
                                       "sherpa.tts_model in voice.json "
                                       "(Kokoro/VITS pack from sherpa-onnx releases)")
                return None
            tts_cfg = sherpa_onnx.OfflineTtsConfig(
                model=sherpa_onnx.OfflineTtsModelConfig(
                    kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                        model=str(model), voices=str(
                            self._model_path("tts_voices", "voices.bin")))),
                rule_fsts="", max_num_sentences=1)
            tts = sherpa_onnx.OfflineTts(tts_cfg)
            self._tts = tts
            return tts
        except Exception as exc:
            self._errors["tts"] = str(exc)
            return None

    def synthesize(self, text: str, out_path: str | Path, lang: str = "ar") -> Path | None:
        """Offline TTS to wav. Returns the path or None if unavailable."""
        tts = self._get_tts()
        if tts is None or not str(text or "").strip():
            return None
        try:
            audio = tts.generate(str(text), sid=0, speed=1.0)
            if audio is None or getattr(audio, "samples", None) is None:
                return None
            import numpy as np
            samples = (np.asarray(audio.samples, dtype=np.float32) * 32767.0
                       ).astype(np.int16)
            out = Path(out_path)
            with wave.open(str(out), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(int(getattr(audio, "sample_rate", 22050) or 22050))
                wf.writeframes(samples.tobytes())
            return out
        except Exception as exc:
            self._errors["tts"] = str(exc)
            return None

    # -- VAD --------------------------------------------------------------
    def vad_available(self) -> bool:
        return self._get_vad() is not None

    def _get_vad(self):
        if self._vad is not None:
            return self._vad
        if not sherpa_available():
            self._errors["vad"] = "sherpa-onnx not installed"
            return None
        try:
            import sherpa_onnx
            model = self._model_path("vad_model", "silero_vad.onnx")
            if not model.exists():
                self._errors["vad"] = f"missing VAD model: {model}"
                return None
            vad_cfg = sherpa_onnx.VadModelConfig(
                silero_vad=sherpa_onnx.SileroVadModelConfig(
                    model=str(model), threshold=0.5,
                    min_silence_duration=0.25, min_speech_duration=0.25,
                    max_speech_duration=5.0, window_size=512),
                sample_rate=16000, num_threads=1)
            self._vad = sherpa_onnx.VoiceActivityDetector(vad_cfg, buffer_size_in_seconds=30)
            return self._vad
        except Exception as exc:
            self._errors["vad"] = str(exc)
            return None

    def is_speech(self, samples) -> bool | None:
        """True/False for a chunk of int16/float samples, None if unavailable."""
        vad = self._get_vad()
        if vad is None:
            return None
        try:
            import numpy as np
            arr = np.asarray(samples, dtype=np.float32)
            if arr.dtype == np.int16 or (len(arr) and abs(float(arr[0])) > 1.5):
                arr = arr.astype(np.float32) / 32768.0
            vad.accept_waveform(arr)
            return bool(vad.is_speech())
        except Exception:
            return None

    # -- status ------------------------------------------------------------
    def status(self) -> dict:
        return {
            "backend": "sherpa-onnx",
            "installed": sherpa_available(),
            "models_dir": str(self.models_dir),
            "stt_available": self.stt_available(),
            "tts_available": self.tts_available(),
            "vad_available": self.vad_available(),
            "errors": dict(self._errors),
        }


_default: SherpaFallback | None = None


def get_sherpa_fallback() -> SherpaFallback:
    global _default
    if _default is None:
        _default = SherpaFallback()
    return _default


def sherpa_status() -> dict:
    return get_sherpa_fallback().status()


if __name__ == "__main__":
    print(json.dumps(sherpa_status(), ensure_ascii=False, indent=2))
    print("NOTE: on this VM sherpa-onnx is expected to be missing — "
          "all three engines report unavailable and the primaries "
          "(faster-whisper / Piper / Silero) stay in charge.")
