#!/usr/bin/env python3
"""Ramalah — train the "يا ذكي" openWakeWord model (Batch C2, item 164).

Turns Karim's recorded samples (voice/wakewords/samples/, collected
by collect_samples.py) into the trained model file
voice/wakewords/ya-zaky.onnx that wakeword.py loads at runtime.

WHAT THIS SCRIPT ACTUALLY DOES (honest scope):
  1. --prepare (always works, no training libs needed): validates the
     positive clips, writes voice/wakewords/train_manifest.json
     (positives + counts + the exact training command to run), and
     reports what is still missing.
  2. --run (laptop only): if a working openWakeWord training entry
     point is present on the machine, runs it against the manifest;
     otherwise it prints the exact manual steps and exits WITHOUT
     pretending training happened.

WHY --run may refuse: the official openWakeWord training notebook
(Colab) has been reported bit-rotted since 2023-2025, and a wake-word
model needs THOUSANDS of negative examples (other speech / music /
noise) plus augmentation — Karim's ~20 positive clips are only one
side of the data. The reliable local route in 2026 is the community
trainer (github.com/nibor1896/custom-wakeword-trainer — local,
Windows / Python 3.13, produces a standard <phrase>.onnx) or the
official repo's train.py if it runs on the laptop. This script tries
the official entry point first and falls back to printing the
community-trainer steps — it NEVER writes a fake .onnx file.

The trained model is created ON KARIM'S LAPTOP and lives only there:
voice/wakewords/ya-zaky.onnx is NOT shipped in the zip, and this
script refuses to create a placeholder file.

Runtime note: openWakeWord inference also needs its two generic
feature models (melspectrogram.onnx, embedding_model.onnx); the
openwakeword package downloads them on first use of Model() — that
happens on the laptop at runtime, not here.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent  # voice/wakewords/
SAMPLES_DIR = HERE / "samples"
MANIFEST = HERE / "train_manifest.json"
MODEL_OUT = HERE / "ya-zaky.onnx"

MIN_POSITIVES = 20
TRAINER_REPO = "https://github.com/nibor1896/custom-wakeword-trainer"


def prepare() -> dict:
    """Validate positives and write the training manifest. Never raises."""
    from collect_samples import check_samples  # same dir
    report = check_samples()
    manifest = {
        "wake_word": "ya-zaky",
        "phrases": ["يا ذكي", "يا زكي"],
        "positives_dir": str(SAMPLES_DIR),
        "positive_count": report["count"],
        "min_positives_recommended": MIN_POSITIVES,
        "ready": report["count"] >= MIN_POSITIVES and not report["problems"],
        "problems": report["problems"],
        "output_model": str(MODEL_OUT),
        "negatives": ("NOT from Karim — the trainer supplies them: "
                      "thousands of other-speech / music / noise clips, "
                      "plus augmentation (noise, pitch shift, room echo)."),
        "manual_steps": [
            "1. pip install openwakeword (laptop only)",
            "2. Clone the trainer: git clone " + TRAINER_REPO,
            "3. Point it at voice/wakewords/samples/ as the positives",
            "4. Train, then copy the resulting ya-zaky.onnx to voice/wakewords/",
            "5. Restart the voice loop — wakeword.py prefers the trained model",
        ],
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    return manifest


def _find_official_train() -> list[str] | None:
    """Return a runnable official training command, or None.

    Tries, in order: `python -m openwakeword.train` (module present?),
    and a cloned openWakeWord repo's train.py next to this script.
    Only returns a command whose entry point actually exists.
    """
    try:
        import openwakeword.train  # noqa: F401
        return [sys.executable, "-m", "openwakeword.train"]
    except Exception:
        pass
    for cand in (HERE / "openwakeword" / "train.py",
                 HERE.parent / "openwakeword" / "train.py",
                 Path.home() / "openWakeWord" / "openwakeword" / "train.py"):
        if cand.exists():
            return [sys.executable, str(cand)]
    return None


def run_training() -> int:
    """Attempt the official training run. Returns an exit code.

    0 = a model file now exists at ya-zaky.onnx (verify size > 0).
    2 = training is not runnable on this machine (steps printed).
    1 = the training command ran but failed (its output is shown).
    """
    manifest = prepare()
    if not manifest["ready"]:
        print("[train] NOT READY — positives missing or invalid:")
        for p in manifest["problems"]:
            print("  -", p)
        print(f"[train] Need >= {MIN_POSITIVES} good clips in {SAMPLES_DIR}.")
        print("[train] Run: python collect_samples.py  (then --prepare again)")
        return 2
    if MODEL_OUT.exists() and MODEL_OUT.stat().st_size > 0:
        print(f"[train] model already exists: {MODEL_OUT} "
              f"({MODEL_OUT.stat().st_size} bytes). Delete it to retrain.")
        return 0
    cmd = _find_official_train()
    if cmd is None:
        print("[train] No runnable openWakeWord training entry point found "
              "on this machine.")
        print("[train] The official Colab notebook is reported bit-rotted; "
              "use the local community trainer instead:")
        print(f"[train]   git clone {TRAINER_REPO}")
        print("[train]   Follow its README — positives are "
              f"{SAMPLES_DIR}, output goes to {MODEL_OUT}.")
        print("[train] Manifest (positives + steps) written to "
              f"{MANIFEST}. NOTHING was trained in this run.")
        return 2
    print(f"[train] running official trainer: {' '.join(cmd)}")
    print("[train] (this can take a long time and needs the trainer's "
          "negative dataset — watch its output; Ctrl+C aborts safely)")
    proc = subprocess.run(cmd)
    if proc.returncode != 0:
        print(f"[train] trainer exited with code {proc.returncode}. "
              "See its output above; the community trainer is the fallback.")
        return 1
    if MODEL_OUT.exists() and MODEL_OUT.stat().st_size > 0:
        print(f"[train] DONE: {MODEL_OUT} "
              f"({MODEL_OUT.stat().st_size} bytes). Restart the voice loop.")
        return 0
    print("[train] trainer finished but no model appeared at "
          f"{MODEL_OUT} — copy the trainer's output .onnx there manually.")
    return 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description="Prepare / run openWakeWord training for 'يا ذكي'")
    ap.add_argument("--prepare", action="store_true",
                    help="validate samples + write train_manifest.json (no training)")
    ap.add_argument("--run", action="store_true",
                    help="prepare, then run the trainer if one is runnable here")
    ap.add_argument("--status", action="store_true",
                    help="report whether a trained model exists")
    args = ap.parse_args()
    if args.status or not (args.prepare or args.run):
        print(json.dumps({
            "model_path": str(MODEL_OUT),
            "model_exists": MODEL_OUT.exists() and MODEL_OUT.stat().st_size > 0,
            "model_bytes": MODEL_OUT.stat().st_size if MODEL_OUT.exists() else 0,
            "manifest": json.loads(MANIFEST.read_text(encoding="utf-8"))
            if MANIFEST.exists() else None,
        }, ensure_ascii=False, indent=2))
        raise SystemExit(0)
    if args.run:
        raise SystemExit(run_training())
    manifest = prepare()
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    print("\n[train] manifest written. Next: python train_ya_zaky.py --run "
          "(laptop) — or follow manual_steps in the manifest.")
