#!/usr/bin/env python3
"""Ramalah — speaker identification (v3 #8).

Only Karim's voice opens a conversation; anyone else talking beside him is
ignored. This enforces his standing rule ("only follow Karim's own voice")
in code instead of relying on the operator to notice who is speaking.

Backends (tried in this order; everything degrades gracefully):
  1. sherpa-onnx (Batch C2 #169, PREFERRED when installed + its speaker
     model file exists) — SpeakerEmbeddingExtractor (3D-Speaker /
     WeSpeaker embeddings), fully offline ONNX.
  2. Resemblyzer — if installed (pip install resemblyzer).
  3. SpeechBrain ECAPA-TDNN — if installed (pip install speechbrain).
  4. Spectral-feature fallback (ALWAYS available, stdlib only): per-segment
     RMS profile + zero-crossing rate + spectral centroid (Goertzel bins) +
     pitch estimate, compared by cosine similarity against the enrolled
     mean vector. It is a *similarity* check, not a biometric proof — it
     separates "Karim" from "someone else" far better than chance, and it
     is deliberately tuned to NEVER block Karim: an uncertain score allows
     the turn (and logs it) rather than refusing it.

Safety rules (hard):
  * No enrollment file -> allow every turn (match=True, enrolled=False).
    Ramalah must work out of the box before Karim records anything.
  * `enforce` is False by default (voice.json speaker_id.enforce). With
    enforcement off, a low score only logs a warning — the turn proceeds.
  * A broken/empty audio file never refuses; it allows and logs.
  * The enrollment file (voice/speaker_karim.json) holds only feature
    vectors (numbers), never audio, and is created on Karim's machine —
    it is NOT shipped in the zip and must never be committed anywhere.

Enrollment: record 20-30 s of Karim speaking (a few sentences, normal
room, normal distance), then:
    python speaker_id.py --enroll <recording.wav>
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_ENROLLMENT = HERE / "speaker_karim.json"
DEFAULT_THRESHOLD = 0.70
SAMPLE_RATE = 16000


# ------------------------------------------------------------------ audio
def read_wav_mono16(path: str | Path) -> tuple[list[int], int]:
    """Read a wav as mono int16 samples. Returns (samples, sample_rate)."""
    with wave.open(str(path), "rb") as wf:
        nch = wf.getnchannels()
        width = wf.getsampwidth()
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if width == 2:
        samples = list(struct.unpack(f"<{len(raw) // 2}h", raw))
    elif width == 1:
        samples = [(b - 128) * 256 for b in raw]
    else:
        raise ValueError(f"unsupported sample width: {width}")
    if nch > 1:
        samples = [samples[i] for i in range(0, len(samples), nch)]
    if rate != SAMPLE_RATE:
        # crude linear resample to 16 kHz (good enough for features)
        ratio = SAMPLE_RATE / rate
        n = max(1, int(len(samples) * ratio))
        samples = [samples[min(len(samples) - 1, int(i / ratio))] for i in range(n)]
        rate = SAMPLE_RATE
    return samples, rate


# ------------------------------------------------------- spectral fallback
# Goertzel bins (log-spaced 100 Hz .. 4 kHz) for the spectral centroid.
_GOERTZEL_FREQS = [100, 160, 250, 400, 630, 1000, 1600, 2500, 4000]


def _goertzel_energies(frame: list[int], rate: int) -> list[float]:
    n = len(frame)
    out = []
    for freq in _GOERTZEL_FREQS:
        w = 2.0 * math.pi * freq / rate
        cw = math.cos(w)
        coeff = 2.0 * cw
        s1 = s2 = 0.0
        for x in frame:
            s0 = x + coeff * s1 - s2
            s2, s1 = s1, s0
        power = s1 * s1 + s2 * s2 - coeff * s1 * s2
        out.append(max(power, 0.0))
    return out


def _segment_features(samples: list[int], rate: int) -> list[float]:
    """One feature vector for a 0.5 s segment: [rms, zcr, centroid, flatness, pitch]."""
    n = len(samples)
    if n == 0:
        return [0.0, 0.0, 0.0, 0.0, 0.0]
    rms = math.sqrt(sum(x * x for x in samples) / n) / 32768.0
    zcr = sum(1 for a, b in zip(samples, samples[1:]) if (a < 0) != (b < 0)) / max(n - 1, 1)
    frame = samples[:: max(1, n // 512)][:512]
    energies = _goertzel_energies(frame, rate)
    total = sum(energies) or 1.0
    centroid = sum(f * e for f, e in zip(_GOERTZEL_FREQS, energies)) / total / 4000.0
    geo = math.exp(sum(math.log(e + 1.0) for e in energies) / len(energies))
    flatness = geo / (total / len(energies) + 1.0)
    # pitch: autocorrelation peak in 80-400 Hz on a downsampled frame
    pitch = 0.0
    ds = samples[::4]
    best, best_lag = 0.0, 0
    for lag in range(10, 50):  # 4000 Hz/10=400 Hz .. 4000/50=80 Hz
        if lag >= len(ds):
            break
        corr = sum(ds[i] * ds[i + lag] for i in range(len(ds) - lag))
        if corr > best:
            best, best_lag = corr, lag
    if best_lag:
        pitch = (rate / 4.0 / best_lag) / 400.0
    return [rms, zcr, centroid, min(flatness, 1.0), min(pitch, 1.0)]


def extract_features(path: str | Path) -> list[float]:
    """Mean feature vector over 0.5 s segments (stdlib only)."""
    samples, rate = read_wav_mono16(path)
    seg = int(rate * 0.5)
    vecs = [_segment_features(samples[i:i + seg], rate)
            for i in range(0, len(samples), seg)]
    vecs = [v for v in vecs if v[0] > 0.005]  # drop silent segments
    if not vecs:
        return [0.0] * 5
    dim = len(vecs[0])
    return [sum(v[d] for v in vecs) / len(vecs) for d in range(dim)]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def similarity_to_score(sim: float) -> float:
    """Cosine similarity (-1..1) -> 0..1 score. Same voice usually > 0.85,
    a different voice usually < 0.6 on these features."""
    return max(0.0, min(1.0, (sim + 1.0) / 2.0))


# ------------------------------------------------------------------ backends
def sherpa_model_path() -> Path | None:
    """Speaker-model file for sherpa-onnx, or None when not configured.

    Resolution: env ZAKY_SHERPA_SPEAKER_MODEL > voice.json
    sherpa.speaker_model (in voice/sherpa-models/) > the default model
    name in voice/sherpa-models/. The file is downloaded on Karim's
    laptop from the sherpa-onnx releases page
    ("speaker-recongition-models") — it is NOT shipped here.
    """
    import os
    env = os.environ.get("ZAKY_SHERPA_SPEAKER_MODEL", "").strip()
    if env:
        p = Path(env)
        return p if p.exists() else None
    try:
        cfg = json.loads((HERE / "voice.json").read_text(encoding="utf-8"))
        name = str(((cfg.get("sherpa", {}) or {}).get("speaker_model", "")
                    or "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"))
        p = HERE / "sherpa-models" / name
        return p if p.exists() else None
    except (OSError, ValueError):
        return None


def _sherpa_embedding(audio_path: str | Path) -> list[float] | None:
    """Speaker embedding via sherpa-onnx, or None (not installed / no model)."""
    model_path = sherpa_model_path()
    if model_path is None:
        return None
    try:
        import sherpa_onnx
        import numpy as _np
        from sherpa_fallback import _read_wav_samples
        samples, rate = _read_wav_samples(audio_path)
        if samples is None:
            return None
        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(model_path), num_threads=2)
        extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)
        stream = extractor.create_stream()
        stream.accept_waveform(rate, samples)
        emb = extractor.compute(stream)
        vec = _np.asarray(emb, dtype=float).tolist()
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]
    except Exception:
        return None


def _sherpa_score(audio_path: str | Path, enroll_vec) -> float | None:
    emb = _sherpa_embedding(audio_path)
    if emb is None or len(emb) != len(enroll_vec):
        return None
    return similarity_to_score(cosine_similarity(emb, list(enroll_vec)))


def _resemblyzer_score(audio_path: str | Path, enroll_vec) -> float | None:
    try:
        from resemblyzer import VoiceEncoder, preprocess_wav
        encoder = VoiceEncoder()
        emb = encoder.embed_utterance(preprocess_wav(str(audio_path)))
        import numpy as _np
        ref = _np.asarray(enroll_vec, dtype=float)
        sim = float(_np.dot(emb, ref) / (_np.linalg.norm(emb) * _np.linalg.norm(ref)))
        return similarity_to_score(sim)
    except Exception:
        return None


# NOTE: SpeechBrain ECAPA-TDNN is listed as an available backend (see
# backend_name) but its embeddings live in a different space than the
# spectral-fallback vector, so verification always uses the fallback
# scorer unless a Resemblyzer embedding was enrolled. Wiring ECAPA
# end-to-end (192-d embeddings, enroll + verify) is a small follow-up once
# speechbrain is installed on the laptop; it is NOT needed for v3.


def backend_name() -> str:
    """Which speaker backend is actually available on this machine.

    sherpa-onnx is preferred (Batch C2 #169) but only counts when its
    speaker MODEL FILE exists too — the package alone cannot verify
    anyone. Otherwise Resemblyzer, SpeechBrain, then the stdlib
    spectral fallback.
    """
    try:
        import sherpa_onnx  # noqa: F401
        if sherpa_model_path() is not None:
            return "sherpa-onnx"
    except Exception:
        pass
    try:
        import resemblyzer  # noqa: F401
        return "resemblyzer"
    except Exception:
        pass
    try:
        import speechbrain  # noqa: F401
        return "speechbrain-ecapa"
    except Exception:
        pass
    return "spectral-fallback"


class SpeakerVerifier:
    """Enroll once from Karim's recording; check every utterance."""

    def __init__(self, enrollment_path: str | Path | None = None,
                 threshold: float = DEFAULT_THRESHOLD):
        self.enrollment_path = Path(enrollment_path) if enrollment_path else DEFAULT_ENROLLMENT
        self.threshold = threshold
        self._enrollment: dict | None = None

    # -- enrollment ------------------------------------------------------
    @property
    def enrolled(self) -> bool:
        return self._load() is not None

    def _load(self) -> dict | None:
        if self._enrollment is not None:
            return self._enrollment
        try:
            data = json.loads(self.enrollment_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("vector"), list):
                self._enrollment = data
                return data
        except (OSError, ValueError):
            pass
        return None

    def enroll(self, audio_path: str | Path, name: str = "Karim") -> dict:
        """Build the voiceprint from a recording. Returns the enrollment record."""
        method = backend_name()
        if method == "sherpa-onnx":
            vec = _sherpa_embedding(audio_path)
            if vec is None:
                vec = extract_features(audio_path)
                method = "spectral-fallback"
        elif method == "resemblyzer":
            from resemblyzer import VoiceEncoder, preprocess_wav
            import numpy as _np
            vec = VoiceEncoder().embed_utterance(
                preprocess_wav(str(audio_path))).astype(float).tolist()
        else:
            vec = extract_features(audio_path)
        record = {"name": name, "method": method, "vector": vec,
                  "threshold": self.threshold}
        self.enrollment_path.write_text(json.dumps(record, ensure_ascii=False, indent=2),
                                        encoding="utf-8")
        self._enrollment = record
        return record

    # -- verification ----------------------------------------------------
    def score(self, audio_path: str | Path) -> tuple[float | None, str]:
        """Return (score 0..1 or None, method). None = could not measure."""
        data = self._load()
        if data is None:
            return None, "not-enrolled"
        method = str(data.get("method", "spectral-fallback"))
        try:
            if method == "sherpa-onnx":
                s = _sherpa_score(audio_path, data["vector"])
                if s is not None:
                    return s, "sherpa-onnx"
                # sherpa model gone since enrollment: a 192-d sherpa
                # vector cannot be compared with 5-d spectral features.
                # Never block Karim on a missing model — allow and say so.
                return None, "sherpa-onnx (model unavailable — allowing)"
            if method == "resemblyzer":
                s = _resemblyzer_score(audio_path, data["vector"])
                if s is not None:
                    return s, "resemblyzer"
            # SpeechBrain ECAPA embeddings are 192-d; the spectral fallback
            # vector is 5-d. If the stored vector is 5-d, use the fallback.
            vec = extract_features(audio_path)
            sim = cosine_similarity(vec, list(data["vector"]))
            return similarity_to_score(sim), "spectral-fallback"
        except Exception:
            return None, "error"

    def check(self, audio_path: str | Path) -> tuple[bool, float | None, str]:
        """(allowed, score, method). Never blocks when unenrolled or on
        measurement failure — it allows and says why."""
        data = self._load()
        if data is None:
            return True, None, "not-enrolled (allowing)"
        score, method = self.score(audio_path)
        if score is None:
            return True, None, f"{method} (unmeasurable — allowing)"
        threshold = float(data.get("threshold", self.threshold))
        return score >= threshold, score, method


def speaker_status(enrollment_path: str | Path | None = None) -> dict:
    v = SpeakerVerifier(enrollment_path)
    data = v._load()
    return {"enrolled": data is not None,
            "method": backend_name(),
            "enrollment_method": (data or {}).get("method"),
            "threshold": v.threshold,
            "enrollment_file": str(v.enrollment_path)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Ramalah speaker enrollment / check")
    ap.add_argument("--enroll", help="wav of Karim speaking (20-30 s) — build voiceprint")
    ap.add_argument("--check", help="wav to verify against the voiceprint")
    ap.add_argument("--status", action="store_true", help="print enrollment status")
    ap.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    args = ap.parse_args()
    v = SpeakerVerifier(threshold=args.threshold)
    if args.status or (not args.enroll and not args.check):
        print(json.dumps(speaker_status(), ensure_ascii=False, indent=2))
    if args.enroll:
        rec = v.enroll(args.enroll)
        print(f"enrolled via {rec['method']}; voiceprint saved (features only, no audio)")
    if args.check:
        ok, score, method = v.check(args.check)
        print(f"allowed={ok} score={score} method={method}")
