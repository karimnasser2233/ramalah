# -*- coding: utf-8 -*-
"""Ramalah — video assembly upgrades (v3 #37).

Silence cut, auto-captions from the Whisper transcript, thumbnail
from the best frame — on top of the existing Shorts pipeline.

NOTE: the existing "Last 10 Seconds" Shorts assembly pipeline lives
OUTSIDE the jarvis tree (Karim's laptop / workspace video tooling).
This module is the reusable, free, local implementation of the three
upgrades so any pipeline — including a future in-tree one — can call
them. It does NOT replace or move the existing pipeline.

Free tech: ffmpeg (silence cut + thumbnails), faster-whisper
(transcript for captions), Pillow (title overlay). ffmpeg is
REQUIRED for silence cut / thumbnails; faster-whisper and Pillow
are OPTIONAL and guarded — without them the function returns a
clear 'not installed' error instead of crashing.
"""

import json
import os
import shutil
import subprocess

_HERE = os.path.dirname(os.path.abspath(__file__))


def ffmpeg_available():
    return shutil.which("ffmpeg") is not None


def _run(cmd, timeout=600):
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return False, "ffmpeg run failed: %s" % exc
    if proc.returncode != 0:
        return False, "ffmpeg exit %s: %s" % (
            proc.returncode,
            proc.stderr.decode("utf-8", "replace")[-500:])
    return True, ""


def silence_cut(in_path, out_path, silence_db=-35, min_silence=0.5):
    """Remove silent stretches with ffmpeg silenceremove.

    silence_db: silence threshold in dB (default -35). min_silence:
    minimum silence duration in seconds to cut.
    """
    if not ffmpeg_available():
        return {"ok": False, "error": "ffmpeg not installed — silence "
                "cut needs ffmpeg (free, winget install ffmpeg)."}
    if not os.path.isfile(in_path):
        return {"ok": False, "error": "file not found: %s" % in_path}
    filt = ("silenceremove=start_periods=1:start_threshold=%ddB:"
            "start_silence=%s:stop_periods=-1:stop_threshold=%ddB:"
            "stop_silence=%s" % (silence_db, min_silence, silence_db, min_silence))
    ok, err = _run(["ffmpeg", "-y", "-i", in_path, "-af", filt,
                    "-c:v", "copy", out_path])
    if not ok:
        return {"ok": False, "error": err}
    return {"ok": True, "path": os.path.abspath(out_path)}


def transcribe_to_srt(in_path, srt_path, language="ar"):
    """Whisper transcript -> .srt captions file (faster-whisper).

    The .srt can be burned in with burn_captions() or used as a
    sidecar subtitle file by the Shorts pipeline.
    """
    try:
        from faster_whisper import WhisperModel  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "faster-whisper not installed — "
                "pip install faster-whisper (free, local)."}
    if not os.path.isfile(in_path):
        return {"ok": False, "error": "file not found: %s" % in_path}
    try:
        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, _info = model.transcribe(in_path, language=language)
        lines = []
        for i, seg in enumerate(segments, start=1):
            def _ts(t):
                h, m = int(t // 3600), int((t % 3600) // 60)
                s, ms = int(t % 60), int((t % 1) * 1000)
                return "%02d:%02d:%02d,%03d" % (h, m, s, ms)
            lines.append("%d\n%s --> %s\n%s\n" % (
                i, _ts(seg.start), _ts(seg.end), seg.text.strip()))
        os.makedirs(os.path.dirname(os.path.abspath(srt_path)) or ".",
                    exist_ok=True)
        with open(srt_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "transcription failed: %s" % exc}
    return {"ok": True, "path": os.path.abspath(srt_path),
            "segments": len(lines)}


def burn_captions(in_path, srt_path, out_path, font_size=24):
    """Burn .srt captions into the video (ffmpeg subtitles filter)."""
    if not ffmpeg_available():
        return {"ok": False, "error": "ffmpeg not installed."}
    if not os.path.isfile(in_path):
        return {"ok": False, "error": "file not found: %s" % in_path}
    if not os.path.isfile(srt_path):
        return {"ok": False, "error": "captions file not found: %s" % srt_path}
    style = ("force_style='FontSize=%d,PrimaryColour=&HFFFFFF&,"
             "OutlineColour=&H000000&,BorderStyle=1,Outline=2'"
             % font_size)
    filt = "subtitles=%s:%s" % (srt_path.replace(":", "\\:"), style)
    ok, err = _run(["ffmpeg", "-y", "-i", in_path, "-vf", filt,
                    "-c:a", "copy", out_path])
    if not ok:
        return {"ok": False, "error": err}
    return {"ok": True, "path": os.path.abspath(out_path)}


def best_frame_thumbnail(in_path, out_path, title="", at_seconds=None):
    """Thumbnail from the best frame + title overlay.

    Picks a frame ~1/3 into the video by default (usually past the
    cold open), or at `at_seconds`. Title overlay via Pillow when
    available; without Pillow the frame is saved plain.
    """
    if not ffmpeg_available():
        return {"ok": False, "error": "ffmpeg not installed."}
    if not os.path.isfile(in_path):
        return {"ok": False, "error": "file not found: %s" % in_path}
    duration = 0.0
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration", "-of", "json", in_path],
            capture_output=True, timeout=30)
        duration = float(json.loads(proc.stdout.decode("utf-8")).get("format", {}).get("duration") or 0)
    except Exception:  # noqa: BLE001
        duration = 0.0
    second = at_seconds if at_seconds is not None else max(1.0, duration / 3.0)
    tmp_frame = os.path.join(os.path.dirname(os.path.abspath(out_path)),
                             "_thumb_frame.jpg")
    ok, err = _run(["ffmpeg", "-y", "-ss", str(second), "-i", in_path,
                    "-frames:v", "1", tmp_frame])
    if not ok:
        return {"ok": False, "error": err}
    try:
        from PIL import Image, ImageDraw  # noqa: PLC0415
        img = Image.open(tmp_frame).convert("RGB")
        if title:
            draw = ImageDraw.Draw(img)
            draw.rectangle([0, img.height - 60, img.width, img.height],
                           fill=(0, 0, 0))
            draw.text((12, img.height - 48), str(title)[:60],
                      fill=(255, 255, 255))
        img.save(out_path)
    except Exception:  # noqa: BLE001 — Pillow missing: keep plain frame
        shutil.copyfile(tmp_frame, out_path)
    try:
        os.unlink(tmp_frame)
    except OSError:
        pass
    return {"ok": True, "path": os.path.abspath(out_path),
            "at_seconds": second}


def probe(in_path):
    """Duration / resolution probe (ffprobe). Offline-safe."""
    if not ffmpeg_available():
        return {"ok": False, "error": "ffmpeg not installed."}
    if not os.path.isfile(in_path):
        return {"ok": False, "error": "file not found: %s" % in_path}
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "stream=width,height,codec_type", "-show_entries",
             "format=duration", "-of", "json", in_path],
            capture_output=True, timeout=30)
        return {"ok": True, "info": json.loads(proc.stdout.decode("utf-8"))}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "ffprobe failed: %s" % exc}
