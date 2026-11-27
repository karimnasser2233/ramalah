#!/usr/bin/env python3
"""Ramalah — Silero VAD wrapper (Batch C2, item 165; scan #7, MIT).

Real speech boundaries in 30 ms frames, replacing energy-threshold
guessing as the PRIMARY voice-activity detector. The energy VAD in
voice_loop.VadGate stays as the fallback when Silero is unavailable.

Model: snakers4/silero-vad, loaded via torch.hub (CPU, ~1 MB ONNX under
the hood; torch itself is the heavy part — CPU-only wheel is enough).
The model is downloaded ONCE on first use, into torch.hub's cache dir,
on KARIM'S LAPTOP ONLY — never on this VM, never automatically by
importing this module.

    pip install torch --index-url https://download.pytorch.org/whl/cpu
    # then, on first use, torch.hub downloads silero-vad (~1 MB)

Frames: Silero works on 512-sample chunks at 16 kHz (= 32 ms, the
"30 ms frame" of the scan). Feed it int16 mono audio; it returns a
speech probability 0..1 per frame. Threshold default 0.5 (the scan's
recommendation; voice.json vad.silero.threshold overrides it).

Graceful degradation (hard rule): no torch installed -> every function
here returns the "unavailable" answer and NEVER raises. The caller
(VadGate) then uses the energy VAD. Nothing in the voice loop may
crash because Silero is missing.
"""

from __future__ import annotations

import os
from pathlib import Path

SAMPLE_RATE = 16000
FRAME_SAMPLES = 512          # 32 ms at 16 kHz (Silero's native frame)
DEFAULT_THRESHOLD = 0.5

# torch.hub cache location (env override respected by torch itself).
# Kept local to the voice folder when ZAKY_TORCH_HOME is set; otherwise
# torch's default cache (~/.cache/torch) is used.
MODEL_REPO = "snakers4/silero-vad"
MODEL_NAME = "silero_vad"


class SileroVad:
    """Thin wrapper around a torch.hub Silero VAD model.

    Constructed WITHOUT loading anything; call load() (or just use
    is_speech(), which loads lazily). All methods are safe to call when
    the model is unavailable — they report unavailable instead of raising.
    """

    def __init__(self, threshold: float = DEFAULT_THRESHOLD):
        self.threshold = float(threshold)
        self._model = None
        self._tried = False
        self._error: str | None = None

    # -- availability ---------------------------------------------------
    @staticmethod
    def torch_available() -> bool:
        try:
            import torch  # noqa: F401
            return True
        except Exception:
            return False

    @property
    def available(self) -> bool:
        """True only when the model actually loaded."""
        return self.load() is not None

    @property
    def load_error(self) -> str | None:
        return self._error

    def load(self):
        """Load (once) and return the Silero model, or None. Never raises."""
        if self._model is not None:
            return self._model
        if self._tried:
            return None
        self._tried = True
        try:
            import torch
            model, _utils = torch.hub.load(
                MODEL_REPO, MODEL_NAME, onnx=False, trust_repo=False)
            model.eval()
            self._model = model
            return model
        except Exception as exc:  # no torch / no network / bad cache
            self._error = str(exc)
            self._model = None
            return None

    # -- per-frame speech probability ------------------------------------
    def speech_probability(self, frame) -> float | None:
        """Speech probability 0..1 for ONE 512-sample int16 frame.

        `frame` may be a list of ints, bytes, or a numpy int16 array.
        Returns None when Silero is unavailable or the frame is unusable.
        """
        model = self.load()
        if model is None:
            return None
        try:
            import numpy as np
            import torch
            if isinstance(frame, (bytes, bytearray)):
                arr = np.frombuffer(bytes(frame), dtype=np.int16)
            else:
                arr = np.asarray(frame, dtype=np.int16)
            if len(arr) != FRAME_SAMPLES:
                # Silero wants exact frames; pad/truncate defensively.
                if len(arr) < FRAME_SAMPLES:
                    arr = np.pad(arr, (0, FRAME_SAMPLES - len(arr)))
                else:
                    arr = arr[:FRAME_SAMPLES]
            audio = torch.from_numpy(arr.astype("float32") / 32768.0)
            with torch.no_grad():
                prob = model(audio, SAMPLE_RATE)
            return float(prob.item() if hasattr(prob, "item") else prob)
        except Exception:
            return None

    def is_speech(self, frame, threshold: float | None = None) -> bool | None:
        """True/False per frame, or None when Silero is unavailable."""
        prob = self.speech_probability(frame)
        if prob is None:
            return None
        return prob >= (self.threshold if threshold is None else float(threshold))

    # -- helpers over longer audio ---------------------------------------
    @staticmethod
    def iter_frames(samples) -> list:
        """Split int16 mono samples into 512-sample frames (last one padded)."""
        try:
            import numpy as np
            arr = np.asarray(samples, dtype=np.int16)
        except Exception:
            arr = list(samples or [])
        frames = []
        for i in range(0, len(arr), FRAME_SAMPLES):
            chunk = arr[i:i + FRAME_SAMPLES]
            if len(chunk) < FRAME_SAMPLES:
                try:
                    import numpy as np
                    chunk = np.pad(chunk, (0, FRAME_SAMPLES - len(chunk)))
                except Exception:
                    chunk = list(chunk) + [0] * (FRAME_SAMPLES - len(chunk))
            frames.append(chunk)
        return frames

    def speech_seconds(self, samples, threshold: float | None = None) -> float | None:
        """Total seconds of speech in `samples`, or None if unavailable."""
        if self.load() is None:
            return None
        total = 0.0
        for frame in self.iter_frames(samples):
            if self.is_speech(frame, threshold):
                total += FRAME_SAMPLES / SAMPLE_RATE
        return total

    def status(self) -> dict:
        return {
            "backend": "silero",
            "available": self.available,
            "torch_available": self.torch_available(),
            "threshold": self.threshold,
            "frame_samples": FRAME_SAMPLES,
            "sample_rate": SAMPLE_RATE,
            "error": self._error,
        }


# One shared instance for the voice loop (VadGate uses it).
_default: SileroVad | None = None


def get_silero_vad(threshold: float = DEFAULT_THRESHOLD) -> SileroVad:
    """Shared SileroVad instance (loads lazily, never raises)."""
    global _default
    if _default is None:
        _default = SileroVad(threshold=threshold)
    return _default


def load_silero_vad(threshold: float = DEFAULT_THRESHOLD):
    """Return a loaded Silero model, or None (energy fallback). Never raises."""
    return get_silero_vad(threshold).load()


def silero_status(threshold: float = DEFAULT_THRESHOLD) -> dict:
    return get_silero_vad(threshold).status()


if __name__ == "__main__":
    import json
    print(json.dumps(silero_status(), ensure_ascii=False, indent=2))
    print("torch available:", SileroVad.torch_available())
    print("NOTE: on this VM torch is expected to be missing — "
          "the energy VAD is the fallback. Install torch (CPU wheel) "
          "on Karim's laptop to activate Silero.")
