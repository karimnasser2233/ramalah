# Ramalah gesture control — component 6 of 7

Free, local replacement for Luke Cutting's **AirTouch** (Neural Lab's
$30/month webcam-gesture product — see `airtouch-research.md`).
A webcam + Google's MediaPipe HandLandmarker turn hand gestures into
JSON events the orb UI consumes. Everything runs on-device; no cloud,
no account, no payments.

Target machine: **Karim's Windows 11 laptop, built-in webcam.**
Developed and tested in a Linux VM (Python 3.12, no webcam) — see
`STATUS.md` for exactly what was and wasn't proven here.

## Quick start (Windows 11)

```bat
:: 1. Python 3.10+ from python.org (tick "Add python to PATH" during install)
:: 2. Allow camera access: Settings > Privacy & security > Camera >
::    "Let desktop apps access your camera" = On. Close Teams/Zoom/Chrome
::    if they are holding the webcam.
cd C:\path\to\zaky\gestures
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python gesture_control.py --camera 0 --show
```

First run downloads the free hand-tracking model once
(`models/hand_landmarker.task`, 7.8 MB, from Google storage). After
that it works offline. No passwords or API keys anywhere in this
component.

Linux (this VM): same steps, but use `opencv-python-headless` instead
of `opencv-python` if there is no display server, and install the
system GL libraries MediaPipe's native code needs
(`sudo apt-get install libegl1 libgles2`).

## Gesture → action table

| # | Gesture (what Karim does) | `gesture` value | `action` | Orb UI should… |
|---|---|---|---|---|
| 1 | **Open palm** held facing the camera | `open_palm` | `WAKE` | Wake the orb, start listening, show listening state |
| 2 | **Wave** — open palm sweeping left–right | `wave` | `WAKE` | Same as open palm (works at a distance / when the palm is moving) |
| 3 | **Pinch** — thumb tip + index tip together | `pinch` | `CONFIRM` | Confirm / select the highlighted item, like a click |
| 4 | **Fist** — all fingers curled, thumb across | `fist` | `STOP` | Cancel the current action / stop the orb speaking |
| 5 | **Point** — index finger up only | `point` | `NEXT` | Advance to the next item / move highlight (repeatable) |
| 6 | **Peace** — index + middle up (bonus) | `peace` | `NEXT` | Alias for NEXT |

Priority when poses overlap: **pinch > fist > open palm > point > peace**.
A pinch is only recognised when the index finger is up, so a fist with
the thumb resting on the curled index finger is read as a fist, not a
pinch (this exact confusion was caught and fixed during testing).

Also emitted: `{"event": "hand_lost", ...}` when a tracked hand leaves
the frame — the orb can use it to dim the "hand detected" indicator.

## Event format

One JSON object per line on stdout (easy to pipe / parse):

```json
{"event": "gesture", "source": "zaky-gestures", "gesture": "pinch",
 "action": "CONFIRM", "confidence": 0.99, "handedness": "Right",
 "frame": 42, "ts": "2026-11-26T14:24:07.975879+00:00",
 "details": {"pinch_ratio": 0.028, "fingers_extended": 1,
             "thumb_extended": true, "hand_size": 0.18}}
```

With `--http http://127.0.0.1:8000/gesture` the same JSON is POSTed to
the orb backend (default contract: `POST /gesture`, `Content-Type:
application/json`, expect any 2xx). A failed POST is logged to stderr
and never stops the loop. `--dry-run` prints what would be POSTed
without sending — useful for testing.

### How the orb UI should react

- **WAKE** — switch orb to listening, pulse the ring, start the voice
  pipeline (component: voice). Ignore further WAKEs for 2 s.
- **CONFIRM** — act on whatever is currently highlighted or suggested.
  Treat like clicking the orb's primary button.
- **STOP** — cancel the in-flight action, stop speech immediately,
  return orb to idle. This must work even mid-sentence.
- **NEXT** — move the highlight/selection one step. Repeatable: hold
  the point pose and it re-fires at most once per second (cooldown).
- **hand_lost** — hide the hand indicator; do NOT cancel anything.

## Thresholds & tuning

All thresholds are constants at the top of `gesture_control.py` and
overridable by flags where it matters. Defaults were chosen from
MediaPipe community practice; **they still need tuning on Karim's
laptop with his hand, his lighting and his camera distance.**

| Parameter | Default | What it does | If it misbehaves… |
|---|---|---|---|
| `PINCH_RATIO_ON` | 0.35 | Pinch fires when thumb–index distance < 35% of hand size (hand size = wrist→middle-MCP, so distance from camera cancels out) | Pinch fires too easily → lower to 0.30. Pinch never fires → raise to 0.40 |
| `PINCH_RATIO_OFF` | 0.45 | Hysteresis release (not yet wired to a hold state; documented for the future hold-to-drag mode) | — |
| `EXTENDED_MARGIN` | 1.08 | A finger counts as extended when its tip is 8% further from the wrist than its PIP joint | Fingers read as curled when straight → lower to 1.03. Bent fingers read as extended → raise to 1.15 |
| `--debounce-frames` | 5 | A gesture must hold for 5 consecutive frames (~0.17 s at 30 fps) before firing | False triggers → raise to 8. Feels laggy → lower to 3 |
| `--cooldown` | 1.0 s | Min gap between repeated firings of one action | NEXT repeats too fast → raise; too slow → lower |
| `--wake-cooldown` | 2.0 s | Same, for WAKE only | Accidental re-wakes → raise |
| `WAVE_MIN_REVERSALS` | 3 | Palm-centre direction changes within 1.5 s = a wave | Wave never triggers → lower to 2; random WAKEs → raise to 4 |
| `WAVE_MIN_AMPLITUDE` | 0.04 | Min normalised palm travel per wave | Small waves missed → lower to 0.02 |
| `--min-detection-confidence` | 0.5 | MediaPipe palm-detection threshold | Hands missed in poor light → lower to 0.4; false hands → raise to 0.7 |
| `--min-tracking-confidence` | 0.5 | MediaPipe tracking threshold | Jittery tracking → raise to 0.6 |

**Calibration procedure on the laptop (5 minutes):** run with
`--show`, hold each gesture for 3 seconds at normal seating distance
(~50–70 cm from the camera, hand in good light, plain background),
and watch the label. If a gesture flickers between two labels, adjust
the threshold in its row. Note the working values in `STATUS.md`.

## How it works (pipeline)

```
webcam --OpenCV--> frame --MediaPipe HandLandmarker--> 21 landmarks/hand
  --> rule-based classifier (finger states + pinch ratio, all
      normalised by hand size so camera distance doesn't matter)
  --> debounce + wave detector + cooldowns
  --> JSON event on stdout  (+ optional HTTP POST to orb backend)
```

- One hand only (`num_hands=1`): the nearest hand drives the orb, so a
  second person walking past can't hijack it.
- Frames are mirrored (selfie view) by default; `--no-mirror` turns it
  off. Note: mirroring flips the reported handedness label.
- `--show` opens a preview window with the hand skeleton and the live
  gesture label (needs a display; press `q` to quit).
- MediaPipe 1.x removed the old `mp.solutions.hands` API — this uses the
  supported **Tasks API** (`HandLandmarker`, VIDEO/IMAGE running modes).

## Usage

```bat
:: Live webcam (normal use — start this alongside the orb UI)
python gesture_control.py --camera 0 --http http://127.0.0.1:8000/gesture

:: Preview window (calibration)
python gesture_control.py --camera 0 --show

:: A different camera (USB / room camera): try indexes 0, 1, 2…
python gesture_control.py --camera 1 --show

:: Process a recorded video (testing / demos)
python gesture_control.py --video path\to\clip.mp4

:: One still image
python gesture_control.py --image path\to\photo.jpg

:: No camera at all: classifier self-test + generated-frame pipeline test
python gesture_control.py --synthetic
python gesture_control.py --self-test

:: Tune behaviour
python gesture_control.py --camera 0 --debounce-frames 8 --cooldown 0.7
```

## Files

| File | What it is |
|---|---|
| `gesture_control.py` | The whole component: capture, tracking, classification, events |
| `requirements.txt` | `opencv-python`, `mediapipe`, `numpy` |
| `airtouch-research.md` | What AirTouch is, sources, mapping to our free alternative |
| `README.md` | This file |
| `STATUS.md` | What was built, exact test results, what still needs the laptop |
| `models/hand_landmarker.task` | MediaPipe hand model (7.8 MB, auto-downloaded on first run) |
| `test_media/` | Test images/video used in this VM (Wikimedia Commons, public) |
| `.venv/` | Python virtualenv used for testing in this VM |
