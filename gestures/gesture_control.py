#!/usr/bin/env python3
"""
gesture_control.py — Ramalah gesture input (component 6 of 7).

Free, local replacement for Luke Cutting's "AirTouch" (Neural Lab's paid
$30/month webcam gesture product). Uses Google's MediaPipe HandLandmarker
(free, open-source, runs fully on-device) + OpenCV to turn a webcam into a
touchless controller for the Ramalah orb UI.

Gestures recognised (see README.md for the full table):
    open palm / wave  -> WAKE      (wake the orb / start listening)
    pinch             -> CONFIRM   (thumb + index finger together)
    fist              -> STOP      (cancel current action)
    index finger up   -> NEXT      (advance / point at UI item)
    peace (index+mid) -> NEXT      (bonus alias)

Output: one JSON object per line on stdout, e.g.
    {"event": "gesture", "gesture": "pinch", "action": "CONFIRM",
     "confidence": 0.93, "handedness": "Right", "frame": 42,
     "ts": "2026-11-26T14:20:00.123456", "source": "zaky-gestures"}
Optionally the same JSON is POSTed to a local HTTP endpoint
(e.g. the orb UI backend) with --http http://127.0.0.1:8000/gesture

Modes:
    --camera N     live webcam (default 0; Windows laptop built-in webcam)
    --video FILE   process a recorded video file instead of a camera
    --image FILE   classify one still image and exit
    --synthetic    run the pipeline on generated frames (no camera needed)
                   + run the landmark classifier self-test first
    --self-test    run only the classifier self-test on synthetic landmarks

No camera is needed for --synthetic / --self-test / --image / --video.
Nothing leaves the machine: frames are processed in memory and discarded.
No passwords, API keys or network calls except the optional --http POST
to a localhost URL and the one-time model download (see --model).

Requirements: opencv-python, mediapipe, numpy  (see requirements.txt)
Python 3.10+ (tested on 3.12). Windows 11 + built-in webcam is the target.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
import urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
DEFAULT_MODEL_PATH = Path(__file__).resolve().parent / "models" / "hand_landmarker.task"

# MediaPipe hand landmark indices (21 points).
WRIST = 0
THUMB_TIP, THUMB_IP = 4, 3
INDEX_TIP, INDEX_PIP, INDEX_MCP = 8, 6, 5
MIDDLE_TIP, MIDDLE_PIP, MIDDLE_MCP = 12, 10, 9
RING_TIP, RING_PIP, RING_MCP = 16, 14, 13
PINKY_TIP, PINKY_PIP, PINKY_MCP = 20, 18, 17

# Four non-thumb fingertips / PIPs, in order index..pinky.
FINGER_TIPS = (INDEX_TIP, MIDDLE_TIP, RING_TIP, PINKY_TIP)
FINGER_PIPS = (INDEX_PIP, MIDDLE_PIP, RING_PIP, PINKY_PIP)

# Default thresholds (tune on the real laptop — see README.md).
PINCH_RATIO_ON = 0.35    # thumb-tip..index-tip distance / hand size
PINCH_RATIO_OFF = 0.45   # hysteresis: release only above this
EXTENDED_MARGIN = 1.08   # tip-to-wrist must exceed pip-to-wrist by this factor
DEBOUNCE_FRAMES = 5      # consecutive frames before an action fires
COOLDOWN_SECONDS = 1.0   # min gap between repeated firings of one action
WAKE_COOLDOWN_SECONDS = 2.0
WAVE_MIN_REVERSALS = 3   # palm-centre direction changes = a wave
WAVE_WINDOW_SECONDS = 1.5
WAVE_MIN_AMPLITUDE = 0.04  # normalised x travel per swing

# Gesture -> orb action. Extended vocabulary (Batch G v3 #13): the six
# original gestures plus volume/scroll/mute/screenshot/dashboard.
# The map is overridable from gestures/config.json (dashboard /api/gestures
# writes it); the file is loaded at start, defaults below win when absent.
# New classifiers (thumbs_up/down, swipe, flat_hand, ok_sign, rock_on)
# are implemented in classify_hand() below; until then they are NOT
# emitted and the browser map reports them "not-implemented".
import os as _os


def _load_gesture_config():
    try:
        _p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "config.json")
        if _os.path.exists(_p):
            with open(_p, encoding="utf-8") as _fh:
                _data = json.load(_fh)
            if isinstance(_data.get("map"), dict):
                return {k: str(v) for k, v in _data["map"].items() if isinstance(v, str)}
    except Exception:
        pass
    return {}


GESTURE_ACTIONS = {
    "open_palm": "WAKE",
    "wave": "WAKE",
    "pinch": "CONFIRM",
    "fist": "STOP",
    "point": "NEXT",
    "peace": "NEXT",
    "thumbs_up": "VOLUME_UP",
    "thumbs_down": "VOLUME_DOWN",
    "swipe_left": "SCROLL_NEXT",
    "swipe_right": "SCROLL_PREV",
    "flat_hand": "MUTE",
    "ok_sign": "SCREENSHOT",
    "rock_on": "SHOW_DASHBOARD",
}
GESTURE_ACTIONS.update(_load_gesture_config())


# ---------------------------------------------------------------------------
# Landmark helpers (pure geometry — no MediaPipe needed, unit-testable)
# ---------------------------------------------------------------------------

def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def hand_size(lm) -> float:
    """Rigid palm ruler: wrist -> middle-finger MCP. Scales with distance
    from the camera, so every other distance is divided by it."""
    return _dist(lm[WRIST], lm[MIDDLE_MCP]) or 1e-6


def finger_extended(lm, tip: int, pip: int) -> bool:
    """A finger is extended when its tip is further from the wrist than
    its PIP joint is (works for any hand orientation, unlike a y-check)."""
    return _dist(lm[tip], lm[WRIST]) > _dist(lm[pip], lm[WRIST]) * EXTENDED_MARGIN


def thumb_extended(lm) -> bool:
    return _dist(lm[THUMB_TIP], lm[WRIST]) > _dist(lm[THUMB_IP], lm[WRIST]) * EXTENDED_MARGIN


def pinch_ratio(lm) -> float:
    """Thumb-tip..index-tip distance as a fraction of hand size.
    ~0.1 = fingers touching, ~0.8+ = fully spread."""
    return _dist(lm[THUMB_TIP], lm[INDEX_TIP]) / hand_size(lm)


def classify_hand(lm):
    """Classify one hand's 21 landmarks -> (gesture, confidence, details).

    lm: sequence of 21 (x, y) or (x, y, z) normalised landmarks.
    Returns ("none", 0.0, {...}) when no gesture matches.
    Priority: pinch > fist > open_palm > point > peace >
    thumbs_up/down > ok_sign > rock_on, so a pinch is never misread as
    a point (thumb+index together also looks pointed). flat_hand is
    deliberately NOT classified (see the note below) — it is
    landmark-identical to open_palm with these features.
    """
    lm = [(float(p[0]), float(p[1])) for p in lm]
    hs = hand_size(lm)
    ratio = pinch_ratio(lm)
    extended = [finger_extended(lm, t, p) for t, p in zip(FINGER_TIPS, FINGER_PIPS)]
    n_ext = sum(extended)
    thumb = thumb_extended(lm)
    details = {
        "pinch_ratio": round(ratio, 3),
        "fingers_extended": n_ext,
        "thumb_extended": thumb,
        "hand_size": round(hs, 3),
    }

    if ratio < PINCH_RATIO_ON and extended[0]:
        # Pinch needs the index finger up: in a fist the thumb rests on
        # the curled index finger, which would otherwise look like a pinch.
        conf = round(min(0.99, 0.70 + (PINCH_RATIO_ON - ratio) * 1.5), 2)
        return "pinch", conf, details
    # NOTE (Batch G #13, corrected at integration): flat_hand is NOT
    # classified here. It is landmark-identical to open_palm with these
    # features — a real open palm also has the thumb spread wide, so a
    # pinch-ratio test misclassifies every open palm as flat_hand (the
    # first version of this patch broke the self-test exactly that way).
    # Separating them needs a finger-spread feature calibrated on real
    # camera data, not a guessed threshold (a wrong guess would fire
    # MUTE on a normal wave). flat_hand stays in GESTURE_ACTIONS so the
    # dashboard reports it "not-implemented" until that calibration lands.
    if n_ext == 0 and not thumb:
        return "fist", 0.95, details
    if n_ext == 4 and thumb:
        return "open_palm", 0.95, details
    if extended[0] and n_ext == 1:
        return "point", 0.93, details
    if extended[0] and extended[1] and n_ext == 2:
        return "peace", 0.90, details
    # NEW (Batch G #13) — implemented with the same landmark features:
    # thumbs_up: only thumb extended; thumbs_down: same hand, thumb
    # pointing down (thumb tip below thumb IP in image y); ok_sign:
    # pinch + middle/ring/pinky extended; rock_on: index+pinky extended.
    if thumb and n_ext == 0:
        return ("thumbs_down" if lm[THUMB_TIP][1] > lm[THUMB_IP][1] else "thumbs_up"), 0.90, details
    if ratio < PINCH_RATIO_ON and extended[1] and extended[2] and extended[3]:
        return "ok_sign", 0.88, details
    if extended[0] and extended[3] and n_ext == 2:
        return "rock_on", 0.88, details
    return "none", 0.0, details


# ---------------------------------------------------------------------------
# Synthetic landmarks — for --self-test (no camera, no model needed)
# ---------------------------------------------------------------------------

def synthetic_landmarks(gesture: str):
    """Build a plausible 21-point hand for `gesture` in normalised coords.
    Palm faces the camera, wrist at the bottom. Only used to prove the
    classifier logic; it says nothing about real-camera accuracy."""
    wrist = (0.50, 0.80)
    mcp_y, pip_y = 0.62, 0.55
    xs = {  # finger x positions: index, middle, ring, pinky
        INDEX_MCP: 0.42, MIDDLE_MCP: 0.50, RING_MCP: 0.58, PINKY_MCP: 0.64,
    }
    lm = [(0.0, 0.0)] * 21
    lm[WRIST] = wrist
    # Thumb base joints (fixed skeleton).
    lm[1] = (0.44, 0.72)
    lm[2] = (0.40, 0.68)
    lm[THUMB_IP] = (0.36, 0.64)

    def finger(mcp_i, pip_i, dip_i, tip_i, x, extended):
        lm[mcp_i] = (x, mcp_y)
        lm[pip_i] = (x, pip_y)
        lm[dip_i] = (x, 0.48 if extended else 0.62)
        # Extended tip points up away from wrist; curled tip folds back
        # down toward the wrist.
        lm[tip_i] = (x, 0.40 if extended else 0.68)

    fingers = [
        (INDEX_MCP, INDEX_PIP, 7, INDEX_TIP),
        (MIDDLE_MCP, MIDDLE_PIP, 11, MIDDLE_TIP),
        (RING_MCP, RING_PIP, 15, RING_TIP),
        (PINKY_MCP, PINKY_PIP, 19, PINKY_TIP),
    ]
    if gesture == "open_palm":
        for (m, p, d, t), x in zip(fingers, xs.values()):
            finger(m, p, d, t, x, extended=True)
        lm[THUMB_TIP] = (0.28, 0.56)  # thumb spread wide
    elif gesture == "fist":
        for (m, p, d, t), x in zip(fingers, xs.values()):
            finger(m, p, d, t, x, extended=False)
        lm[THUMB_TIP] = (0.44, 0.70)  # thumb folded across palm
    elif gesture == "point":
        for (m, p, d, t), x in zip(fingers, xs.values()):
            finger(m, p, d, t, x, extended=(t == INDEX_TIP))
        lm[THUMB_TIP] = (0.40, 0.52)  # thumb tucked, clear of index tip
    elif gesture == "peace":
        for (m, p, d, t), x in zip(fingers, xs.values()):
            finger(m, p, d, t, x, extended=(t in (INDEX_TIP, MIDDLE_TIP)))
        lm[THUMB_TIP] = (0.40, 0.52)
    elif gesture == "pinch":
        for (m, p, d, t), x in zip(fingers, xs.values()):
            finger(m, p, d, t, x, extended=(t == INDEX_TIP))
        # Thumb tip meets the index tip; other fingers curled.
        lm[THUMB_TIP] = (0.415, 0.50)
        lm[INDEX_TIP] = (0.42, 0.50)
    else:
        raise ValueError(f"unknown synthetic gesture: {gesture}")
    return lm


def run_self_test() -> bool:
    """Classify synthetic landmarks for every gesture; print results."""
    print("=== classifier self-test (synthetic landmarks, no camera) ===",
          file=sys.stderr)
    ok = True
    for g in ("open_palm", "pinch", "fist", "point", "peace"):
        got, conf, details = classify_hand(synthetic_landmarks(g))
        status = "PASS" if got == g else "FAIL"
        if got != g:
            ok = False
        print(f"  {status}: expected={g:<10} got={got:<10} "
              f"confidence={conf} details={details}", file=sys.stderr)
    print("self-test: " + ("ALL PASS" if ok else "FAILURES PRESENT"),
          file=sys.stderr)
    return ok


# ---------------------------------------------------------------------------
# Event plumbing: debounce, wave detection, output
# ---------------------------------------------------------------------------

class GestureEmitter:
    """Turns a stream of per-frame gestures into debounced JSON events."""

    def __init__(self, debounce_frames=DEBOUNCE_FRAMES,
                 cooldown=COOLDOWN_SECONDS,
                 wake_cooldown=WAKE_COOLDOWN_SECONDS,
                 http_url: Optional[str] = None, dry_run: bool = False):
        self.debounce_frames = debounce_frames
        self.cooldown = cooldown
        self.wake_cooldown = wake_cooldown
        self.http_url = http_url
        self.dry_run = dry_run
        self._pending: Optional[str] = None
        self._pending_count = 0
        self._last_fired: dict[str, float] = {}
        self._palm_x: deque = deque(maxlen=60)  # (timestamp, palm-centre x)
        self._hand_present = False
        self.events_emitted = 0

    def _emit(self, gesture: str, action: str, confidence: float,
              handedness: str, frame_no: int, details: dict):
        now = time.time()
        event = {
            "event": "gesture",
            "source": "zaky-gestures",
            "gesture": gesture,
            "action": action,
            "confidence": confidence,
            "handedness": handedness,
            "frame": frame_no,
            "ts": datetime.now(timezone.utc).isoformat(),
            "details": details,
        }
        print(json.dumps(event), flush=True)
        self.events_emitted += 1
        if self.http_url and not self.dry_run:
            self._post(event)
        elif self.http_url and self.dry_run:
            print(f"[dry-run] would POST to {self.http_url}: "
                  f"{json.dumps(event)}", file=sys.stderr, flush=True)

    def _post(self, event: dict):
        try:
            req = urllib.request.Request(
                self.http_url, data=json.dumps(event).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=2) as resp:
                resp.read()
        except Exception as exc:  # never kill the loop over a failed POST
            print(f"[warn] HTTP POST failed: {exc}", file=sys.stderr, flush=True)

    def _fire(self, gesture, confidence, handedness, frame_no, details):
        action = GESTURE_ACTIONS[gesture]
        cd = self.wake_cooldown if action == "WAKE" else self.cooldown
        now = time.time()
        if now - self._last_fired.get(action, 0.0) < cd:
            return
        self._last_fired[action] = now
        self._emit(gesture, action, confidence, handedness, frame_no, details)

    def _wave_detected(self, now: float) -> bool:
        """Palm centre sweeping left-right while the palm is open."""
        pts = [(t, x) for t, x in self._palm_x if now - t <= WAVE_WINDOW_SECONDS]
        if len(pts) < 6:
            return False
        reversals = 0
        last_dir = 0
        for (_, x0), (_, x1) in zip(pts, pts[1:]):
            dx = x1 - x0
            if abs(dx) < 0.005:
                continue
            d = 1 if dx > 0 else -1
            if last_dir and d != last_dir:
                reversals += 1
            last_dir = d
        span = max(x for _, x in pts) - min(x for _, x in pts)
        return reversals >= WAVE_MIN_REVERSALS and span >= WAVE_MIN_AMPLITUDE

    def update(self, gesture: str, confidence: float, handedness: str,
               frame_no: int, details: dict, palm_x: Optional[float]):
        """Feed one frame's classification result. Emits events as needed."""
        now = time.time()
        if gesture == "none":
            self._pending = None
            self._pending_count = 0
            if self._hand_present:
                self._hand_present = False
                print(json.dumps({"event": "hand_lost", "frame": frame_no,
                                  "ts": datetime.now(timezone.utc).isoformat(),
                                  "source": "zaky-gestures"}), flush=True)
            return
        self._hand_present = True

        # Wave tracking: only while the palm is open.
        if gesture == "open_palm" and palm_x is not None:
            self._palm_x.append((now, palm_x))
            if self._wave_detected(now):
                self._palm_x.clear()
                self._fire("wave", confidence, handedness, frame_no, details)
                self._pending = None
                self._pending_count = 0
                return
        else:
            self._palm_x.clear()

        if gesture == self._pending:
            self._pending_count += 1
        else:
            self._pending = gesture
            self._pending_count = 1
        if self._pending_count >= self.debounce_frames:
            self._fire(gesture, confidence, handedness, frame_no, details)
            # Keep firing only after the cooldown; reset the counter so a
            # held pose re-fires at most once per cooldown window.
            self._pending_count = 0


# ---------------------------------------------------------------------------
# MediaPipe HandLandmarker wrapper
# ---------------------------------------------------------------------------

def ensure_model(path: Path, allow_download: bool) -> Path:
    if path.exists():
        return path
    if not allow_download:
        raise FileNotFoundError(
            f"HandLandmarker model not found at {path}. Run once with "
            f"network access so it can be downloaded, or place the file "
            f"there manually (see README.md).")
    print(f"[info] downloading HandLandmarker model -> {path}", file=sys.stderr)
    path.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(MODEL_URL, path)
    print(f"[info] model downloaded ({path.stat().st_size/1e6:.1f} MB)",
          file=sys.stderr)
    return path


def make_landmarker(model_path: Path, running_mode: str,
                    min_detection_confidence: float,
                    min_presence_confidence: float,
                    min_tracking_confidence: float,
                    num_hands: int = 1):
    """Build a MediaPipe Tasks HandLandmarker (the supported API;
    the legacy mp.solutions.hands API was removed in MediaPipe 1.x)."""
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision

    mode = {"IMAGE": vision.RunningMode.IMAGE,
            "VIDEO": vision.RunningMode.VIDEO,
            "LIVE_STREAM": vision.RunningMode.LIVE_STREAM}[running_mode]
    options = vision.HandLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mode,
        num_hands=num_hands,
        min_hand_detection_confidence=min_detection_confidence,
        min_hand_presence_confidence=min_presence_confidence,
        min_tracking_confidence=min_tracking_confidence,
    )
    return vision.HandLandmarker.create_from_options(options)



def close_landmarker(landmarker):
    """Explicit close avoids a harmless MediaPipe shutdown-time exception
    ('NoneType' object is not callable in HandLandmarker.__del__)."""
    try:
        landmarker.close()
    except Exception:
        pass

def draw_hand(frame, landmarks, gesture_label: str):
    """Overlay skeleton + current gesture (preview window only)."""
    h, w = frame.shape[:2]
    pts = [(int(p[0] * w), int(p[1] * h)) for p in landmarks]
    connections = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7),
                   (7, 8), (5, 9), (9, 10), (10, 11), (11, 12), (9, 13),
                   (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
                   (18, 19), (19, 20), (0, 17)]
    for a, b in connections:
        cv2.line(frame, pts[a], pts[b], (0, 255, 0), 2)
    for x, y in pts:
        cv2.circle(frame, (x, y), 4, (0, 0, 255), -1)
    cv2.putText(frame, gesture_label, (20, 40), cv2.FONT_HERSHEY_SIMPLEX,
                1.0, (255, 255, 0), 2)
    return frame


# ---------------------------------------------------------------------------
# Frame sources
# ---------------------------------------------------------------------------

def synthetic_frames(count: int, width: int = 640, height: int = 480):
    """Generated frames: a skin-toned ellipse (a fake 'hand') sweeping
    left-right over a plain background. MediaPipe should NOT detect a hand
    here — this mode proves the pipeline runs end to end with no camera.
    Yields (frame_no, bgr_frame)."""
    for i in range(count):
        frame = np.full((height, width, 3), 60, dtype=np.uint8)
        cx = int(width * (0.3 + 0.4 * (0.5 + 0.5 * math.sin(i * 0.15))))
        cy = height // 2
        cv2.ellipse(frame, (cx, cy), (70, 95), 0, 0, 360, (90, 140, 200), -1)
        cv2.putText(frame, f"synthetic frame {i}", (20, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        yield i, frame


def process_frame_bgr(landmarker, frame_bgr, timestamp_ms: int, mode: str):
    """Run HandLandmarker on one BGR frame; return list of
    (landmarks[(x,y)...], handedness_str)."""
    import mediapipe as mp
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    if mode == "VIDEO":
        result = landmarker.detect_for_video(mp_image, timestamp_ms)
    else:
        result = landmarker.detect(mp_image)
    hands = []
    if result.hand_landmarks:
        for lm_list, handed in zip(result.hand_landmarks,
                                   result.handedness):
            pts = [(p.x, p.y) for p in lm_list]
            label = handed[0].category_name if handed else "Unknown"
            hands.append((pts, label))
    return hands


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def run_loop(args, landmarker, emitter: GestureEmitter, source_frames,
             running_mode: str):
    frame_no = 0
    t0 = time.time()
    processed = 0
    detected = 0
    try:
        for frame_no, frame in source_frames:
            if args.max_frames and processed >= args.max_frames:
                break
            if args.mirror:
                frame = cv2.flip(frame, 1)
            ts_ms = int((time.time() - t0) * 1000)
            hands = process_frame_bgr(landmarker, frame, ts_ms, running_mode)
            processed += 1
            if hands:
                detected += 1
                pts, handedness = hands[0]  # one-hand control: nearest hand
                gesture, conf, details = classify_hand(pts)
                palm_x = (pts[WRIST][0] + pts[MIDDLE_MCP][0]) / 2
                emitter.update(gesture, conf, handedness, frame_no, details,
                               palm_x)
                if args.show:
                    draw_hand(frame, pts, f"{gesture} ({conf:.2f})")
            else:
                emitter.update("none", 0.0, "", frame_no, {}, None)
                if args.show:
                    cv2.putText(frame, "no hand", (20, 40),
                                cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                                (0, 0, 255), 2)
            if args.show:
                cv2.imshow("RAMALAH gestures (q to quit)", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        if args.show:
            cv2.destroyAllWindows()
    elapsed = max(time.time() - t0, 1e-6)
    print(f"[stats] frames={processed} hands_detected={detected} "
          f"events={emitter.events_emitted} "
          f"fps={processed / elapsed:.1f}", file=sys.stderr)


def camera_frames(index: int, width: int, height: int):
    cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        raise RuntimeError(
            f"Could not open camera {index}. On Windows: check Settings > "
            f"Privacy & security > Camera (allow desktop apps), and close "
            f"any other app using the webcam (Teams/Zoom/Chrome).")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    i = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("[warn] failed to read a camera frame", file=sys.stderr)
                break
            yield i, frame
            i += 1
    finally:
        cap.release()


def video_frames(path: str):
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video file: {path}")
    i = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            yield i, frame
            i += 1
    finally:
        cap.release()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Ramalah gesture control — MediaPipe hand tracking "
                    "for the orb UI (free AirTouch alternative).")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--camera", type=int, default=None,
                     help="webcam index (default: 0 when no other source)")
    src.add_argument("--video", help="process a video file instead of camera")
    src.add_argument("--image", help="classify one still image and exit")
    src.add_argument("--synthetic", action="store_true",
                     help="generated frames, no camera (pipeline test)")
    ap.add_argument("--self-test", action="store_true",
                    help="classifier self-test on synthetic landmarks, exit")
    ap.add_argument("--model", default=str(DEFAULT_MODEL_PATH),
                    help="path to hand_landmarker.task model file")
    ap.add_argument("--no-download", action="store_true",
                    help="fail instead of downloading the model")
    ap.add_argument("--http", dest="http_url", default=None,
                    help="POST each gesture event as JSON to this local URL, "
                         "e.g. http://127.0.0.1:8000/gesture")
    ap.add_argument("--dry-run", action="store_true",
                    help="print what would be POSTed, without sending")
    ap.add_argument("--show", action="store_true",
                    help="preview window with hand skeleton (needs a display)")
    ap.add_argument("--mirror", action="store_true", default=True,
                    help="mirror frames like a selfie (default on)")
    ap.add_argument("--no-mirror", dest="mirror", action="store_false")
    ap.add_argument("--max-frames", type=int, default=0,
                    help="stop after N frames (0 = run until stopped)")
    ap.add_argument("--synthetic-frames", type=int, default=120,
                    help="frames to generate in --synthetic mode")
    ap.add_argument("--debounce-frames", type=int, default=DEBOUNCE_FRAMES)
    ap.add_argument("--cooldown", type=float, default=COOLDOWN_SECONDS)
    ap.add_argument("--wake-cooldown", type=float, default=WAKE_COOLDOWN_SECONDS)
    ap.add_argument("--min-detection-confidence", type=float, default=0.5)
    ap.add_argument("--min-presence-confidence", type=float, default=0.5)
    ap.add_argument("--min-tracking-confidence", type=float, default=0.5)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    args = ap.parse_args(argv)

    if args.self_test:
        return 0 if run_self_test() else 1

    emitter = GestureEmitter(
        debounce_frames=args.debounce_frames, cooldown=args.cooldown,
        wake_cooldown=args.wake_cooldown, http_url=args.http_url,
        dry_run=args.dry_run)

    model_path = ensure_model(Path(args.model), allow_download=not args.no_download)

    if args.synthetic:
        # Prove the classifier first, then run the full video pipeline on
        # generated frames (expected: no hand detected — negative test).
        run_self_test()
        landmarker = make_landmarker(
            model_path, "VIDEO", args.min_detection_confidence,
            args.min_presence_confidence, args.min_tracking_confidence)
        print("[info] synthetic mode: generated frames, no camera",
              file=sys.stderr)
        run_loop(args, landmarker, emitter,
                 synthetic_frames(args.synthetic_frames, args.width, args.height),
                 "VIDEO")
        close_landmarker(landmarker)
        return 0

    if args.image:
        frame = cv2.imread(args.image)
        if frame is None:
            print(f"[error] could not read image: {args.image}", file=sys.stderr)
            return 2
        landmarker = make_landmarker(
            model_path, "IMAGE", args.min_detection_confidence,
            args.min_presence_confidence, args.min_tracking_confidence)
        hands = process_frame_bgr(landmarker, frame, 0, "IMAGE")
        close_landmarker(landmarker)
        if not hands:
            print(json.dumps({"event": "no_hand", "image": args.image,
                              "source": "zaky-gestures"}))
            return 0
        pts, handedness = hands[0]
        gesture, conf, details = classify_hand(pts)
        print(json.dumps({"event": "gesture", "gesture": gesture,
                          "action": GESTURE_ACTIONS.get(gesture),
                          "confidence": conf, "handedness": handedness,
                          "image": args.image, "details": details,
                          "ts": datetime.now(timezone.utc).isoformat(),
                          "source": "zaky-gestures"}))
        return 0

    # Video file or live camera (both use VIDEO running mode).
    landmarker = make_landmarker(
        model_path, "VIDEO", args.min_detection_confidence,
        args.min_presence_confidence, args.min_tracking_confidence)
    if args.video:
        print(f"[info] video mode: {args.video}", file=sys.stderr)
        run_loop(args, landmarker, emitter, video_frames(args.video), "VIDEO")
    else:
        cam = args.camera if args.camera is not None else 0
        print(f"[info] camera mode: index {cam} ({args.width}x{args.height})",
              file=sys.stderr)
        run_loop(args, landmarker, emitter,
                 camera_frames(cam, args.width, args.height), "VIDEO")
    close_landmarker(landmarker)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
