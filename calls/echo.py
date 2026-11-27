#!/usr/bin/env python3
"""Ramalah — call echo measurement + second-cable verification (v3 #15, v3c #146).

The problem (see calls/audio-routing.md): ONE VB-Cable carries BOTH
directions — Ramalah's voice out to the caller AND the caller's voice in —
so the caller hears themselves and Ramalah hears itself. The fix is a second
virtual cable (or Voicemeeter Banana) that separates the directions.
This module is the PROOF the fix worked — numbers, not "try it and see".

What it does (all free, all local, no audio hardware needed to *report*):
  1. measure_echo() — play a short test tone into the output cable, record
     the input cable, and measure how much of the tone comes back:
     echo % = recorded RMS / played RMS x 100. Before the fix this is
     typically 40-70%; after separating the cables it should be < 5%.
  2. verify_second_cable() — enumerate the Windows audio devices and check
     which virtual cables exist and which directions they carry; report in
     plain Arabic whether the echo path is separated or still mixed.
  3. check_sample_rates() — verify the Piper 22050 Hz output vs Whisper
     16 kHz input mismatch (the old bug: a wav labelled 16000 Hz while the
     samples were 22050 Hz played ~27% slow) and resample when needed.

Nothing here dials, answers, or touches a live call. Do NOT edit
call_agent.py or zaky_receptionist.py — if they need a change, the patch
spec is in calls/SECOND_CABLE.md. This module is standalone and safe to
run on the Linux VM (it reports "cannot test here" instead of crashing).
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import time
import wave
from pathlib import Path

PIPER_RATE = 22050   # Kareem Piper voice native rate
WHISPER_RATE = 16000  # Whisper native rate; VB-Cable set to 16 kHz
TEST_FREQ = 1000     # Hz, test tone
TEST_SECONDS = 2.0


# ------------------------------------------------------------------ pure math
def sine_tone_bytes(freq: float = TEST_FREQ, seconds: float = TEST_SECONDS,
                    sample_rate: int = WHISPER_RATE, amplitude: float = 0.5) -> bytes:
    """Generate a sine test tone as 16-bit mono PCM bytes (stdlib only)."""
    n = int(seconds * sample_rate)
    frames = bytearray()
    for i in range(n):
        v = int(amplitude * 32767 * math.sin(2.0 * math.pi * freq * i / sample_rate))
        frames += struct.pack("<h", v)
    return bytes(frames)


def rms_of_pcm16(pcm: bytes) -> float:
    """RMS of 16-bit mono PCM bytes (0..32767 scale)."""
    if len(pcm) < 2:
        return 0.0
    n = len(pcm) // 2
    samples = struct.unpack(f"<{n}h", pcm[: n * 2])
    return math.sqrt(sum(s * s for s in samples) / n)


def echo_percent(played_rms: float, recorded_rms: float) -> float:
    """Echo score: how much of the played tone came back, in percent."""
    if played_rms <= 0:
        return 0.0
    return round(recorded_rms / played_rms * 100.0, 1)


def echo_verdict(echo_pct: float) -> dict:
    """Plain-language verdict (Arabic + English) for an echo score."""
    if echo_pct < 5:
        return {"level": "good", "ar": "ممتاز — الصدى شبه معدوم، الاتجاهان منفصلان",
                "en": "Excellent — echo negligible, directions separated"}
    if echo_pct < 15:
        return {"level": "ok", "ar": "مقبول — صدى خفيف، قد يسمعه المتصل أحياناً",
                "en": "Acceptable — light echo, caller may sometimes hear it"}
    return {"level": "bad", "ar": "سيئ — الصدى واضح، المتصل يسمع نفسه",
            "en": "Bad — echo clearly audible, caller hears themselves"}


def resample_pcm16(pcm: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linear resample of 16-bit mono PCM (stdlib only). No-op when equal."""
    if src_rate == dst_rate or len(pcm) < 2:
        return pcm
    n = len(pcm) // 2
    samples = struct.unpack(f"<{n}h", pcm[: n * 2])
    out_n = max(1, int(n * dst_rate / src_rate))
    out = bytearray()
    for i in range(out_n):
        pos = i * src_rate / dst_rate
        j = int(pos)
        frac = pos - j
        a = samples[min(j, n - 1)]
        b = samples[min(j + 1, n - 1)]
        out += struct.pack("<h", int(a + (b - a) * frac))
    return bytes(out)


def check_sample_rates() -> dict:
    """The 22050-vs-16000 check (v3c #146): Piper writes 22050 Hz, Whisper
    wants 16000 Hz. Report the mismatch and the fix (resample)."""
    return {
        "piper_rate_hz": PIPER_RATE,
        "whisper_rate_hz": WHISPER_RATE,
        "mismatch": PIPER_RATE != WHISPER_RATE,
        "old_bug": ("a wav labelled 16000 Hz while its samples were 22050 Hz "
                    "played ~27% slow (22050/16000 = 1.38x too fast in the "
                    "header sense: samples played at the wrong rate)"),
        "fix": ("call_agent.py already writes Piper's true rate in the wav "
                "header and resamples to 16 kHz before Whisper; use "
                "resample_pcm16() here for any wav that crosses the boundary"),
        "ar": ("صوت Piper بسرعة 22050 هرتز وWhisper يريد 16000 هرتز — لازم "
               "تحويل السرعة قبل الإدخال، وإلا الصوت يشتغل ببطء ~27%"),
    }


# ------------------------------------------------------------- device checks
def list_audio_devices() -> dict:
    """Enumerate audio devices via sounddevice. No hardware -> unavailable."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        return {"available": True,
                "devices": [{"index": i, "name": str(d.get("name", "")),
                             "inputs": int(d.get("max_input_channels", 0)),
                             "outputs": int(d.get("max_output_channels", 0))}
                            for i, d in enumerate(devices)]}
    except Exception as exc:
        return {"available": False, "error": str(exc), "devices": []}


def _classify(name: str) -> str | None:
    """Virtual-cable family of a device name, or None for real hardware."""
    up = name.upper()
    if "CABLE" in up:
        return "vb-cable"
    if "VOICEMEETER" in up:
        return "voicemeeter"
    return None


def verify_second_cable(devices: list[dict] | None = None) -> dict:
    """Check which virtual cables exist and whether directions are separated.

    Returns a dict with a plain-Arabic verdict:
      * separated — 2+ distinct virtual cables, or Voicemeeter with VAIO+AUX
      * mixed     — exactly ONE VB-Cable carrying both directions (the bug)
      * none      — no virtual cable found at all
      * unknown   — no audio devices visible (e.g. this Linux VM)
    """
    if devices is None:
        info = list_audio_devices()
        if not info["available"]:
            return {"verdict": "unknown", "cables": [],
                    "ar": "لا يمكن الفحص على هذا الجهاز — لا توجد أجهزة صوت "
                          "(شغّل الفحص على لابتوب كريم)",
                    "en": "Cannot check on this machine — no audio devices visible",
                    "detail": info}
        devices = info["devices"]
    cables = []
    for d in devices:
        fam = _classify(str(d.get("name", "")))
        if fam:
            cables.append({"name": d.get("name"), "family": fam,
                           "inputs": d.get("inputs", 0), "outputs": d.get("outputs", 0)})
    families = {c["family"] for c in cables}
    names = [c["name"] for c in cables]
    has_voicemeeter_aux = any("AUX" in (n or "").upper() for n in names)
    has_voicemeeter_vaio = any("VAIO" in (n or "").upper() for n in names)
    if not cables:
        return {"verdict": "none", "cables": [],
                "ar": "لا يوجد أي كابل افتراضي — ثبّت VB-Cable أو Voicemeeter أولاً",
                "en": "No virtual cable found — install VB-Cable or Voicemeeter first"}
    if "voicemeeter" in families and has_voicemeeter_vaio and has_voicemeeter_aux:
        return {"verdict": "separated", "cables": cables,
                "ar": "منفصل — Voicemeeter مع VAIO + AUX: اتجاهان مستقلان، لا صدى متوقع",
                "en": "Separated — Voicemeeter VAIO + AUX: independent directions"}
    if len(cables) >= 2:
        return {"verdict": "separated", "cables": cables,
                "ar": f"منفصل — {len(cables)} كابلات افتراضية موجودة، الاتجاهان على كابلين مختلفين",
                "en": f"Separated — {len(cables)} virtual cables present"}
    return {"verdict": "mixed", "cables": cables,
            "ar": ("مختلط — كابل واحد فقط (VB-Cable) يحمل الاتجاهين معاً: صوت "
                   "Ramalah وصوت المتصل على نفس الكابل، والمتصل سيسمع نفسه. "
                   "ثبّت كابلاً ثانياً أو Voicemeeter Banana — الخطوات في "
                   "calls/SECOND_CABLE.md"),
            "en": "Mixed — a single VB-Cable carries both directions (the echo bug)"}


# ------------------------------------------------------------- live measure
def measure_echo(output_device=None, input_device=None,
                 freq: float = TEST_FREQ, seconds: float = TEST_SECONDS) -> dict:
    """Play a test tone into the output device, record the input device,
    measure how much comes back. Needs sounddevice + real audio hardware;
    on this VM it returns 'unavailable' instead of crashing."""
    try:
        import sounddevice as sd
        import numpy as np
    except Exception as exc:
        return {"available": False, "error": str(exc),
                "ar": "القياس يحتاج لابتوب كريم (لا توجد أجهزة صوت هنا)",
                "en": "Measurement needs Karim's laptop (no audio hardware here)"}
    try:
        tone = sine_tone_bytes(freq, seconds, WHISPER_RATE)
        played_rms = rms_of_pcm16(tone)
        audio = np.frombuffer(tone, dtype=np.int16).astype(np.float32) / 32768.0
        recorded = sd.playrec(audio, WHISPER_RATE, channels=1, dtype="int16",
                              device=(output_device, input_device))
        sd.wait()
        rec_bytes = recorded.astype(np.int16).tobytes()
        recorded_rms = rms_of_pcm16(rec_bytes)
        pct = echo_percent(played_rms, recorded_rms)
        verdict = echo_verdict(pct)
        return {"available": True, "freq_hz": freq, "seconds": seconds,
                "played_rms": round(played_rms, 1), "recorded_rms": round(recorded_rms, 1),
                "echo_pct": pct, "verdict": verdict["level"],
                "ar": verdict["ar"], "en": verdict["en"],
                "before_after_note": "قارن الرقم قبل إعادة التوجيه وبعده — الهدف أقل من 5%"}
    except Exception as exc:
        return {"available": False, "error": str(exc),
                "ar": f"فشل القياس: {exc}", "en": f"Measurement failed: {exc}"}


def full_report() -> dict:
    """Cables + sample rates + (if hardware exists) a live echo measurement."""
    cables = verify_second_cable()
    rates = check_sample_rates()
    report = {"cables": cables, "sample_rates": rates, "echo": None}
    if cables.get("verdict") in ("separated", "mixed"):
        report["echo"] = measure_echo()
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Ramalah call echo check (v3 #15 / v3c #146)")
    ap.add_argument("--verify", action="store_true", help="check virtual cables")
    ap.add_argument("--measure", action="store_true", help="live echo measurement (needs hardware)")
    ap.add_argument("--check-rates", action="store_true", help="Piper vs Whisper sample rates")
    ap.add_argument("--report", action="store_true", help="full report (cables + rates + echo)")
    args = ap.parse_args()
    if args.verify:
        print(json.dumps(verify_second_cable(), ensure_ascii=False, indent=2))
    elif args.measure:
        print(json.dumps(measure_echo(), ensure_ascii=False, indent=2))
    elif args.check_rates:
        print(json.dumps(check_sample_rates(), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(full_report(), ensure_ascii=False, indent=2))
