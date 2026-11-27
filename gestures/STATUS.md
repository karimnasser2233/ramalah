# STATUS — gesture control (component 6 of 7)

Date: 26 Nov 2026. Built and tested in a Linux VM (Python 3.12.3, no
webcam). Target: Karim's Windows 11 laptop with built-in webcam.

## What was built

`~/workspace/zaky/gestures/`:

- **`gesture_control.py`** — webcam → MediaPipe HandLandmarker →
  rule-based gesture classifier → debounced JSON events on stdout +
  optional HTTP POST to the orb backend. Modes: `--camera`, `--video`,
  `--image`, `--synthetic`, `--self-test`. Gestures: open palm → WAKE,
  wave → WAKE, pinch → CONFIRM, fist → STOP, point → NEXT,
  peace → NEXT (bonus alias).
- **`airtouch-research.md`** — AirTouch is most likely Neural Lab's
  paid product ($30/month/device, CES 2025); our free MediaPipe
  alternative maps 1:1 to it. Full sources included.
- **`README.md`** — gesture→action table, thresholds, orb UI reactions,
  Windows install + calibration procedure.
- **`requirements.txt`** — `opencv-python`, `mediapipe`, `numpy`.
- **`models/hand_landmarker.task`** — MediaPipe hand model, 7.8 MB,
  downloaded free from Google; auto-downloads on first run if missing.
- **`test_media/`** — test images/video (Wikimedia Commons, public).
- **`.venv/`** — Python venv used for testing in this VM.

## Test results (all run 26 Nov 2026 in this VM)

### 1. Classifier self-test — PASS (5/5)

```
$ .venv/bin/python gesture_control.py --self-test
  PASS: expected=open_palm  got=open_palm  confidence=0.95
  PASS: expected=pinch      got=pinch      confidence=0.99
  PASS: expected=fist       got=fist       confidence=0.95
  PASS: expected=point      got=point      confidence=0.93
  PASS: expected=peace      got=peace      confidence=0.90
self-test: ALL PASS   (exit 0)
```

One real bug found and fixed by this test: the first version read a
fist as a pinch (thumb resting on the curled index finger). The
classifier now requires the index finger to be up for a pinch.

### 2. Real hand detection — PASS on a real photo

```
$ .venv/bin/python gesture_control.py --image test_media/open-palm-left.jpg
{"event": "gesture", "gesture": "open_palm", "action": "WAKE",
 "confidence": 0.95, "handedness": "Left", ...}
```

Source: "Open Palm of the Left Hand, Fingers" (Wikimedia Commons).
MediaPipe detected the hand and the classifier correctly read
**open palm → WAKE**. This is genuine evidence the detection +
classification pipeline works on a real human hand — not just on
synthetic data.

### 3. Video mode — PASS (90/90 frames)

A 6-second test video was generated from the same photo (slow
zoom in/out, `test_media/open-palm-video.mp4`):

```
$ .venv/bin/python gesture_control.py --video test_media/open-palm-video.mp4
{"event": "gesture", "gesture": "open_palm", "action": "WAKE",
 "confidence": 0.95, "handedness": "Right", "frame": 5, ...}
[stats] frames=90 hands_detected=90 events=1 fps=76.4
```

Hand detected in every frame; WAKE fired once at frame 5 (after the
5-frame debounce) and correctly did not re-fire inside the 2 s WAKE
cooldown. (Handedness reads "Right" here because frames are mirrored
by default — expected, documented in README.)

### 4. Synthetic mode — PASS as a negative test

```
$ .venv/bin/python gesture_control.py --synthetic --synthetic-frames 60
[stats] frames=60 hands_detected=0 events=0 fps=75.2
```

Generated frames (moving skin-toned ellipse, no real hand) correctly
produce **zero** detections — the pipeline runs end to end with no
camera and does not hallucinate hands. The classifier self-test also
runs first in this mode.

### 5. HTTP POST to orb backend — PASS

Against a local throwaway HTTP server on `127.0.0.1:8123`:

```
RECEIVED POST /gesture {"event": "gesture", "gesture": "open_palm",
 "action": "WAKE", "confidence": 0.95, ...}
```

`--dry-run` mode also verified: prints `[dry-run] would POST to …`
without sending.

### 6. One honest failure (negative result, kept in the record)

`--image test_media/open-palm.png` ("Marcosticks-Human hand-Wide-open
Flat Palm", Wikimedia Commons) returned `{"event": "no_hand"}`.
That image is a flat, graphic-style hand on a pure white background —
MediaPipe's palm detector did not accept it as a hand. Real webcam
frames (a hand in a room, with depth/shading) are much closer to the
photo that passed, so this is not alarming, but it is a reminder that
the detector needs a real, photographic hand.

## Environment notes (this VM)

- Installed into `.venv`: `mediapipe 1.2.3`, `opencv-python-headless
  5.1.0`, `numpy 2.5.5` (pip resolved the newest versions).
- **MediaPipe 1.x removed the legacy `mp.solutions.hands` API** — the
  script uses the supported Tasks API (`HandLandmarker`). It also uses
  top-level `mediapipe.Image`, which moved in 1.x.
- The VM needed system GL libraries for MediaPipe's native code:
  `sudo apt-get install libegl1 libgles2`. **Windows does not need
  this** — the pip wheels ship what they need.
- MediaPipe prints INFO/WARNING noise to stderr on startup (XNNPACK
  delegate, LiteRT alignment warnings). Harmless; stdout stays clean
  JSON. An earlier MediaPipe shutdown-time exception in
  `HandLandmarker.__del__` was fixed by explicitly calling
  `landmarker.close()`.

## What still needs Karim's laptop (NOT proven here)

1. **Real webcam test** — the binding constraint. Run:
   `python gesture_control.py --camera 0 --show` and hold each gesture.
   Nothing in this VM proves pinch/fist/point work on a live hand;
   only open palm is proven on a real photo, and the other four are
   proven only on synthetic landmarks. This is the honest limit of
   today's testing.
2. **Threshold tuning** — defaults (`PINCH_RATIO_ON 0.35`,
   `EXTENDED_MARGIN 1.08`, debounce 5 frames, cooldowns 1 s / 2 s)
   come from community practice, not from Karim's hand/lighting/
   camera distance. Follow the 5-minute calibration in README.md and
   record the working values here.
3. **Wave detection** — implemented (3 palm-centre reversals in 1.5 s)
   but never triggered in tests (no waving-hand footage). Verify with
   a real wave on the laptop.
4. **Camera permission** — Windows Settings > Privacy & security >
   Camera > "Let desktop apps access your camera" must be On, and no
   other app (Teams/Zoom/Chrome) may hold the webcam. If the script
   says "Could not open camera 0", try `--camera 1` and `--camera 2`.
5. **Orb backend wiring** — the `--http` endpoint
   (`http://127.0.0.1:8000/gesture`) is a contract proposal for the
   orb UI component; no orb backend exists yet to receive it. Until
   then, run without `--http` and read the stdout JSON lines.
6. **Performance on the laptop** — 75+ fps in this VM on a CPU; a
   Windows laptop webcam at 640×480 should be similar, but confirm
   there is no stutter when the orb UI and voice pipeline run at the
   same time. If needed, lower to `--width 480 --height 360`.

## How to run the tests again (in this VM)

```bash
cd ~/workspace/zaky/gestures
.venv/bin/python gesture_control.py --self-test
.venv/bin/python gesture_control.py --image test_media/open-palm-left.jpg
.venv/bin/python gesture_control.py --video test_media/open-palm-video.mp4
.venv/bin/python gesture_control.py --synthetic --synthetic-frames 60
```
