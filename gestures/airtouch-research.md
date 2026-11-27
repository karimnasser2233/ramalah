# AirTouch research — what Luke uses, and our free alternative

Researched 26 Nov 2026. Sources are linked at the bottom.

## 1. What "AirTouch" is

The name is ambiguous — there are at least three different things called
AirTouch, and Luke never links the one he uses. The evidence points to
**Neural Lab's AirTouch** as the most likely match for what Luke describes.

### a) AirTouch by Neural Lab — most likely what Luke uses

- **What it is:** commercial gesture-control software. A standard RGB
  webcam (or room camera) tracks 3D hand movements and eye gaze; gestures
  are mapped to mouse, keyboard and touch input at OS level, so it drives
  any app without integration.
- **Luke's description matches it exactly:** in his Jarvis breakdown
  video he says he uses "a tool called AirTouch, which lets him use room
  cameras or a webcam to interact with the UI through gestures."
- **Specs (vendor claims):** 9 gestures out of the box, up to 15 with
  customisation; ~50 ms latency; Windows 10+, Linux, Android 11+;
  5-minute install; patented "intent detection" to ignore stray hands.
- **Price: $30/month per device for individuals ($300/month for
  companies).** This is the problem for us: Karim's rule is **no payments
  anywhere**, so the real AirTouch is out.
- Shown at CES 2025 (Venetian Expo, booth #62242).

### b) AirTouch for Mac (airtouchapp.com) — a different product

- A macOS-only (Apple Silicon, Sonoma+) app by a small independent team:
  10 gestures, cursor control + pinch-to-click, on-device processing
  ("21 landmarks, not one pixel"), still in beta at time of writing.
- Not what Luke uses (his setup is Windows), and not usable on Karim's
  Windows 11 laptop.

### c) AirTouch, the 2010 research system (Schlegel et al., SUNY Buffalo)

- The original academic use of the name: a vision-based system that
  creates a "virtual interaction plane in the air" between user and
  display, tracking hands/fingers like a multitouch surface without
  touching it. Published IEEE 2010. Interesting as prior art, not a
  product.

### d) Lookalikes (not AirTouch, but the same idea, free)

- **Air RAMALAH** (aeoaistudio.com, open source): webcam + MediaPipe,
  draw letters in the air with the index finger to launch apps.
- **adewaskar/zaky** (GitHub): browser-based Ramalah clone using
  MediaPipe Hands in TypeScript — pinch with hysteresis thresholds,
  pose settle times, One Euro filter smoothing. Closest in spirit to
  what we built, but browser-side; ours is a Python process so it can
  feed any orb backend.
- **RAMALAH Gesture Control Virtual Mouse** (fazeshrestha009, GitHub):
  MediaPipe + voice assistant, gestures drive mouse/scroll/volume.

## 2. What Luke uses it for

From his breakdown video (Facebook Reel, 19 Aug 2026):

| Luke's stack piece | Role |
|---|---|
| Next.js app (Claude Design) | The glowing circular orb UI on his monitor |
| **AirTouch** | Hand/finger tracking via room cameras or webcam → interact with the orb UI through gestures |
| Hermes (agentic harness) | Connects an LLM to the computer, gives it tool access |
| Python automation | Controls the three Android phones on his desk (on/off) |
| Hermes voice (+ optional ElevenLabs layer) | Voice output |
| Voice commands | Primary control; gestures are the secondary, visual channel |

So in Luke's system gestures are **not** the main input — voice is.
Gestures are the "reach out and touch the orb" interaction: wake it,
confirm something, dismiss something. Our mapping below copies that
role, not a full mouse replacement.

## 3. Our alternative: MediaPipe HandLandmarker (this folder)

Same capability, $0, fully local, no account:

| AirTouch (Neural Lab) | This component (`gesture_control.py`) |
|---|---|
| Paid, $30/mo/device | Free, open source (Apache 2.0) |
| Proprietary hand model | Google MediaPipe HandLandmarker, 21 landmarks/hand, on-device CPU (XNNPACK delegate) |
| Room camera or webcam | Any webcam — Karim's laptop built-in camera, or a USB/room camera via `--camera N` |
| 9–15 gestures, custom mapping | 5 gestures now (open palm, wave, pinch, fist, point + peace alias); rule-based classifier, easy to extend |
| Intent detection (patented) | Debounce (5 frames) + per-action cooldown + pinch hysteresis — same idea, simpler |
| Maps to OS mouse/keyboard | Emits JSON events (stdout + optional HTTP POST) for the orb UI backend to consume |
| ~50 ms latency | ~13 ms/frame measured in this VM (75 fps on synthetic frames; real hand video 76 fps) — model inference is the same order |
| Cloud account / installer | `pip install -r requirements.txt`, model auto-downloads once (7.8 MB, free, from Google) |

**What we deliberately do NOT copy:** OS-level mouse emulation
(PyAutoGUI-style cursor control) and gaze tracking. The orb UI only
needs discrete gesture events, and cursor emulation would fight with
Karim's real mouse. If a future component wants a virtual cursor, the
index-fingertip landmark is already in the pipeline — see README.md.

## 4. Gesture → action mapping (summary; full table in README.md)

| Gesture (what Karim does) | Event | Orb action |
|---|---|---|
| Open palm held up | `open_palm` → `WAKE` | Wake orb, start listening |
| Wave (palm sweeping side to side) | `wave` → `WAKE` | Same as open palm |
| Thumb + index finger together | `pinch` → `CONFIRM` | Confirm / select the highlighted item |
| Closed fist | `fist` → `STOP` | Cancel current action / stop speaking |
| Index finger up (point) | `point` → `NEXT` | Advance to next item / point at UI element |
| Peace sign (index + middle) | `peace` → `NEXT` | Alias for NEXT |

## 5. Sources

- Luke Cutting Jarvis stack breakdown (Facebook Reel, 19 Aug 2026):
  https://www.facebook.com/reel/1755711642248110/
- Engadget, "Neural Lab's AirTouch brings gesture control to Windows and
  Android devices with just a webcam" (CES 2025):
  https://www.engadget.com/computing/accessories/neural-labs-airtouch-brings-gesture-control-to-windows-and-android-devices-with-just-a-webcam-180031750.html
- Neural Lab, "The Best Gesture Control Software in 2026":
  https://neural-lab.com/blog/best-gesture-control-software
- Neural Lab AirTouch product page:
  https://neural-lab-com.agentsite.network/content/gesture-control/index.html
- Digitimes, CES 2025 AirTouch announcement:
  https://www.digitimes.com/news/a20241230PR203/ces-2025-gesture-recognition-technology.html
- AirTouch for Mac: https://airtouchapp.com/
- Air RAMALAH (open-source MediaPipe gesture assistant):
  https://aeoaistudio.com/articles/air-zaky-gesture-controlled-desktop
- adewaskar/zaky hand-tracking subsystem (DeepWiki):
  https://deepwiki.com/adewaskar/zaky/4-hand-tracking-and-gesture-input
- Schlegel et al., "AirTouch: Interacting with computer systems at a
  distance" (IEEE 2010):
  https://www.academia.edu/12707087/AirTouch_Interacting_with_computer_systems_at_a_distance
- MediaPipe HandLandmarker docs: https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker
- Pinch normalisation technique (why distances are ratios, not pixels):
  https://www.avivashishta.com/blog/pinch-time-travel-scrub-video-with-your-fingers-mediapipe
