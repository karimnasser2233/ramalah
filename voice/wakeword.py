#!/usr/bin/env python3
"""Ramalah — wake word (v3 #7).

Passive listening for "يا رمالة" / "Ramalah": a conversation starts ONLY when the
wake word is heard. This is the headline fix for "Ramalah talks by itself".

Backends (tried in this order; everything degrades gracefully):
  1. openWakeWord — if installed AND a custom model file exists at
     voice/wakewords/ya-zaky.onnx (train one from a few samples of Karim
     saying "يا رمالة" — see VOICE_PACKAGE.md). Fast, streaming, no STT cost.
  2. whisper-window — record short (~2.5 s) windows, transcribe with
     faster-whisper, match the text. Slower (a few seconds per window) but
     needs nothing beyond the STT model Ramalah already has.

If neither backend is available (no mic / no STT), the listener reports
itself unavailable and the voice loop falls back to recording one
energy-gated utterance and checking the wake word in its text. It NEVER
crashes the loop for a missing dependency.

Matching is text-based and tolerant: Arabic diacritics/tatweel stripped,
alef forms unified (أ إ آ -> ا), ة -> ه, ى -> ي, Latin lower-cased — so
"يَا ذَكِيّ" and "يا زكي" both match "يا ذكي".
"""

from __future__ import annotations

import json
import re
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent

DEFAULT_PHRASES = ["يا رمالة", "رمالة", "ramalah", "hey ramalah",
                     "يا ذكي", "يا زكي", "zaky", "hey zaky"]  # old phrases kept as aliases

_AR_DIACRITICS = re.compile(r"[\u064b-\u0652\u0670\u0640]")
_ALEF_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي"})


def normalize_phrase(text: str) -> str:
    """Normalize Arabic + Latin text for wake-word matching."""
    if not text:
        return ""
    t = str(text).strip().lower()
    t = _AR_DIACRITICS.sub("", t)
    t = t.translate(_ALEF_MAP)
    t = re.sub(r"\s+", " ", t)
    return t


def contains_wake_word(text: str, phrases=None) -> tuple[bool, str | None]:
    """True + the matched phrase when `text` contains a wake word.

    Pure function — no audio, no imports. The Latin "zaky" match requires a
    word boundary so "zaky" inside another word does not trigger it.
    """
    norm = normalize_phrase(text)
    if not norm:
        return False, None
    for phrase in (phrases if phrases is not None else DEFAULT_PHRASES):
        p = normalize_phrase(phrase)
        if not p:
            continue
        if any("\u0600" <= ch <= "\u06ff" for ch in p):
            if p in norm:
                return True, phrase
        elif re.search(r"\b" + re.escape(p) + r"\b", norm):
            return True, phrase
    return False, None


def load_phrases(settings: dict | None = None) -> list[str]:
    """Wake phrases from voice.json (via settings) or the defaults."""
    try:
        phrases = (settings or {}).get("wake_word", {}).get("phrases")
        if isinstance(phrases, list) and phrases:
            return [str(p) for p in phrases]
    except Exception:
        pass
    try:
        cfg = json.loads((HERE / "voice.json").read_text(encoding="utf-8"))
        phrases = (cfg or {}).get("wake_word", {}).get("phrases")
        if isinstance(phrases, list) and phrases:
            return [str(p) for p in phrases]
    except (OSError, ValueError):
        pass
    return list(DEFAULT_PHRASES)


def model_status(settings: dict | None = None) -> dict:
    """Status of the trained openWakeWord model (Batch C2 #164).

    Pure file/import checks — never loads the model. The model file
    voice/wakewords/ya-zaky.onnx exists only after Karim records
    samples and trains it on his laptop; until then the listener
    uses the whisper-window fallback.
    """
    model_path = HERE / "wakewords" / "ya-zaky.onnx"
    try:
        model_path = HERE / str(
            ((settings or {}).get("wake_word", {}) or {}).get(
                "model", "wakewords/ya-zaky.onnx"))
    except Exception:
        pass
    try:
        import openwakeword  # noqa: F401
        installed = True
    except Exception:
        installed = False
    exists = model_path.exists() and model_path.stat().st_size > 0
    return {
        "method": ("openwakeword" if (installed and exists)
                   else "whisper-window"),
        "model_path": str(model_path),
        "model_exists": exists,
        "model_bytes": model_path.stat().st_size if model_path.exists() else 0,
        "openwakeword_installed": installed,
    }


class WakeWordListener:
    """Passive wake-word listening over short audio windows.

    `transcriber` is a voice_loop.Transcriber (or any object with
    transcribe(path, language=None) -> (text, lang, prob)). `record_fn` is
    injectable for tests: record_fn(seconds) -> wav path | None.
    """

    WINDOW_S = 2.5

    def __init__(self, settings: dict | None = None, transcriber=None,
                 phrases: list[str] | None = None, record_fn=None):
        self.settings = settings or {}
        self.transcriber = transcriber
        self.phrases = phrases or load_phrases(settings)
        self._record_fn = record_fn
        self.method = str((self.settings.get("wake_word", {}) or {}).get("method", "auto"))
        self.threshold = float((self.settings.get("wake_word", {}) or {}).get("threshold", 0.5) or 0.5)
        self._oww_model = None  # openWakeWord model, loaded lazily (cached)
        self._oww_checked = False  # True once _try_openwakeword has decided
        self._warned = False

    # -- openWakeWord backend -------------------------------------------
    def _try_openwakeword(self):
        """Return a cached openWakeWord model if installed + custom model exists.

        Batch C2 #164: the trained model voice/wakewords/ya-zaky.onnx is
        PREFERRED when present; the check is cached so the model is not
        reloaded on every 2.5 s window (the old code re-created it per
        listen_once call).
        """
        if self._oww_checked:
            return self._oww_model
        self._oww_checked = True
        if self.method == "whisper-window":
            return None
        status = model_status(self.settings)
        if not status["model_exists"]:
            return None
        try:
            from openwakeword.model import Model as _OWWModel
            model = _OWWModel(wakeword_models=[status["model_path"]])
            self._oww_model = model
            return model
        except Exception:
            return None

    # -- recording -------------------------------------------------------
    def _record_window(self, seconds: float = WINDOW_S) -> Path | None:
        if self._record_fn is not None:
            return self._record_fn(seconds)
        try:
            import sounddevice as sd
            import numpy as np
        except Exception as exc:
            if not self._warned:
                print(f"[wake] mic unavailable ({exc}); wake-word listening off")
                self._warned = True
            return None
        try:
            from voice_loop import _pick_mic_device
        except Exception:
            _pick_mic_device = None  # type: ignore
        try:
            mic = _pick_mic_device(sd) if _pick_mic_device else None
            data = sd.rec(int(seconds * 16000), samplerate=16000, channels=1,
                          dtype="int16", device=mic)
            sd.wait()
            out = HERE / "_wake_window.wav"
            with wave.open(str(out), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(data.tobytes())
            return out
        except Exception as exc:
            if not self._warned:
                print(f"[wake] recording failed ({exc})")
                self._warned = True
            return None

    # -- one passive step -------------------------------------------------
    def listen_once(self, timeout_s: float | None = None) -> tuple[bool, Path | None]:
        """Listen for one window. Returns (heard, wav_path_or_None).

        The wav is returned when the wake word was heard (the voice loop
        reuses it for the speaker check instead of recording again).
        Never raises.
        """
        if self._try_openwakeword() is not None:
            return self._listen_openwakeword()
        return self._listen_whisper_window()

    def _listen_openwakeword(self) -> tuple[bool, Path | None]:
        # Streaming openWakeWord path: kept deliberately small — the model
        # only exists once Karim records training samples (see
        # VOICE_PACKAGE.md). If streaming fails, fall through to whisper.
        try:
            import sounddevice as sd
            import numpy as np
            mic = None
            try:
                from voice_loop import _pick_mic_device
                mic = _pick_mic_device(sd)
            except Exception:
                pass
            with sd.InputStream(samplerate=16000, channels=1, dtype="int16",
                                blocksize=1280, device=mic) as stream:
                t0 = time.time()
                while time.time() - t0 < 5.0:
                    audio, _ = stream.read(1280)
                    scores = self._oww_model.predict(audio.reshape(-1))
                    if scores and max(scores.values()) > self.threshold:
                        print("[wake] openWakeWord heard 'يا ذكي'")
                        return True, None
            return False, None
        except Exception:
            return self._listen_whisper_window()

    def _listen_whisper_window(self) -> tuple[bool, Path | None]:
        wav = self._record_window()
        if wav is None:
            time.sleep(0.5)
            return False, None
        if self.transcriber is None:
            return False, None
        try:
            text, _lang, _prob = self.transcriber.transcribe(wav)
        except Exception as exc:
            print(f"[wake] transcription failed ({exc})")
            return False, None
        heard, matched = contains_wake_word(text, self.phrases)
        if heard:
            print(f"[wake] heard {matched!r} in {text!r}")
            return True, wav
        return False, None

    def listen(self, timeout_s: float = 60.0) -> tuple[bool, Path | None]:
        """Block (up to timeout_s) until the wake word is heard."""
        t0 = time.time()
        while time.time() - t0 < timeout_s:
            heard, wav = self.listen_once()
            if heard:
                return True, wav
        return False, None


if __name__ == "__main__":
    import sys
    # Text-only self-test: no mic needed.
    tests = [("يا ذكي افتح النور", True), ("يَا ذَكِيّ، ايه الأخبار؟", True),
             ("يا زكي شغل الموسيقى", True), ("Hey Zaky, what time is it?", True),
             ("hello there, how are you", False), ("التلفزيون شغال", False)]
    ok = True
    for text, want in tests:
        got, matched = contains_wake_word(text)
        print(f"{got == want and 'PASS' or 'FAIL'}: {text!r} -> {got} ({matched})")
        ok = ok and got == want
    raise SystemExit(0 if ok else 1)
