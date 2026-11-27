#!/usr/bin/env python3
"""Ramalah — wake-word training-data collection (Batch C2, item 164; scan #5).

Records Karim saying "يا ذكي" / "يا زكي" a few dozen times, in short
clips, so a custom openWakeWord model (voice/wakewords/ya-zaky.onnx)
can be trained on his machine. This script ONLY collects the samples —
it does not train anything (training is train_ya_zaky.py).

What Karim does (about 5 minutes, quiet room, normal distance):
    python collect_samples.py
    # the script shows a phrase, waits for Enter, records ~2 s, repeats.
    # Say each phrase naturally — a little faster, a little slower,
    # a little louder, a little quieter. Variety beats perfection.

Output: voice/wakewords/samples/ya-zaky_001.wav ... (16 kHz, mono,
16-bit) + voice/wakewords/samples/manifest.json (phrase, file,
duration, recorded_at). The training script reads the manifest.

No mic / no sounddevice? The script prints the prompts and the
recording spec instead — record on the phone (Voice Recorder app,
16 kHz mono if it offers it, else any wav) and copy the files into
voice/wakewords/samples/ named ya-zaky_NNN.wav, then run
    python collect_samples.py --check
to validate them.

Honest scope: openWakeWord training ALSO needs a large set of
negative examples (other speech / noise) — those do NOT come from
Karim; the training script fetches/builds them from the trainer's
own dataset. Karim's clips are only the POSITIVE side.
"""

from __future__ import annotations

import argparse
import json
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent  # voice/wakewords/
SAMPLES_DIR = HERE / "samples"
MANIFEST = SAMPLES_DIR / "manifest.json"

SAMPLE_RATE = 16000
CLIP_SECONDS = 2.0

# Prompts, in order. The mix matters: "يا ذكي" is the phrase, "يا زكي"
# is the common mispronunciation Karim himself uses, and the bare
# "ذكي" clips teach the model the word without the "يا" prefix.
PROMPTS = [
    "يا ذكي", "يا ذكي", "يا ذكي", "يا ذكي", "يا ذكي",
    "يا زكي", "يا زكي", "يا زكي",
    "يا ذكي افتح النور", "يا ذكي ايه الأخبار",
    "يا ذكي شغل الموسيقى", "يا زكي اسمع",
    "يا ذكي", "يا ذكي", "يا ذكي",
    "يا زكي", "يا زكي",
    "يا ذكي قولي الوقت", "يا ذكي افتح التليفون",
    "يا ذكي", "يا ذكي",
]

MIN_CLIPS_RECOMMENDED = 20


def _next_index() -> int:
    existing = sorted(SAMPLES_DIR.glob("ya-zaky_*.wav"))
    if not existing:
        return 1
    try:
        return max(int(p.stem.split("_")[-1]) for p in existing) + 1
    except ValueError:
        return len(existing) + 1


def _record_clip(seconds: float = CLIP_SECONDS) -> Path | None:
    """Record one clip from the real mic. Returns the wav path or None."""
    try:
        import sounddevice as sd
        import numpy as np
    except Exception as exc:
        print(f"[collect] sounddevice unavailable ({exc}) — "
              "record on the phone instead (see --help / README).")
        return None
    try:
        from voice_loop import _pick_mic_device
        mic = _pick_mic_device(sd)
    except Exception:
        mic = None
    data = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE,
                  channels=1, dtype="int16", device=mic)
    sd.wait()
    idx = _next_index()
    out = SAMPLES_DIR / f"ya-zaky_{idx:03d}.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(data.tobytes())
    return out


def _load_manifest() -> dict:
    try:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_manifest(entries: list[dict]) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(
        {"phrase": "يا ذكي / يا زكي", "sample_rate": SAMPLE_RATE,
         "clip_seconds": CLIP_SECONDS, "samples": entries},
        ensure_ascii=False, indent=2), encoding="utf-8")


def check_samples() -> dict:
    """Validate the samples dir. Returns a report dict (never raises)."""
    entries: list[dict] = []
    problems: list[str] = []
    for wav in sorted(SAMPLES_DIR.glob("ya-zaky_*.wav")):
        try:
            with wave.open(str(wav), "rb") as wf:
                dur = wf.getnframes() / wf.getframerate()
                entry = {"file": wav.name, "seconds": round(dur, 2),
                         "channels": wf.getnchannels(),
                         "sample_rate": wf.getframerate()}
            if wf.getframerate() != SAMPLE_RATE:
                problems.append(f"{wav.name}: sample rate "
                                f"{wf.getframerate()} != 16000 (will be resampled)")
            if dur < 0.5 or dur > 4.0:
                problems.append(f"{wav.name}: duration {dur:.1f}s outside 0.5-4 s")
            entries.append(entry)
        except Exception as exc:
            problems.append(f"{wav.name}: unreadable ({exc})")
    total = len(entries)
    return {
        "samples_dir": str(SAMPLES_DIR),
        "count": total,
        "recommended_min": MIN_CLIPS_RECOMMENDED,
        "ready": total >= MIN_CLIPS_RECOMMENDED and not problems,
        "samples": entries,
        "problems": problems,
    }


def collect(count: int | None = None, auto: bool = False) -> dict:
    """Interactive collection. `count` limits how many prompts to record."""
    prompts = PROMPTS if count is None else PROMPTS[:count]
    manifest = _load_manifest()
    entries = list(manifest.get("samples", []))
    print(f"[collect] {len(prompts)} clips, ~{CLIP_SECONDS:.0f}s each. "
          "Quiet room, normal voice, normal distance from the mic.")
    print("[collect] After each prompt: press Enter, then say it once.\n")
    for i, phrase in enumerate(prompts, 1):
        if not auto:
            input(f"[{i}/{len(prompts)}] Say:  {phrase}   (Enter to record…) ")
        else:
            print(f"[{i}/{len(prompts)}] Say:  {phrase}")
            time.sleep(0.5)
        path = _record_clip()
        if path is None:
            print("[collect] recording failed — stopping. "
                  "Record the rest on the phone and copy them in.")
            break
        entries.append({"file": path.name, "phrase": phrase,
                        "seconds": CLIP_SECONDS,
                        "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S")})
        _save_manifest(entries)
        print(f"    saved {path.name}")
    report = check_samples()
    print(f"\n[collect] {report['count']} clips total "
          f"(recommended minimum: {MIN_CLIPS_RECOMMENDED}).")
    if report["count"] < MIN_CLIPS_RECOMMENDED:
        print("[collect] Not enough yet — run again to add more, or copy "
              "phone recordings in and run --check.")
    else:
        print("[collect] Ready for training: python train_ya_zaky.py --prepare")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description="Record 'يا ذكي' wake-word samples for openWakeWord training")
    ap.add_argument("--count", type=int, default=None,
                    help="record only this many prompts (default: all)")
    ap.add_argument("--auto", action="store_true",
                    help="no Enter key between clips (0.5 s pause instead)")
    ap.add_argument("--check", action="store_true",
                    help="validate existing samples, record nothing")
    ap.add_argument("--list-prompts", action="store_true",
                    help="print the prompt list and exit")
    args = ap.parse_args()
    if args.list_prompts:
        for i, p in enumerate(PROMPTS, 1):
            print(f"{i:2d}. {p}")
        raise SystemExit(0)
    if args.check:
        print(json.dumps(check_samples(), ensure_ascii=False, indent=2))
        raise SystemExit(0)
    collect(count=args.count, auto=args.auto)
