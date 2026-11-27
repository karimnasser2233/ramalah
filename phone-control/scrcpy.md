# scrcpy — live phone screen + touch (GitHub Top 10 #168)

[scrcpy](https://github.com/Genymobile/scrcpy) (Apache-2.0, ~155,900
stars) mirrors and controls an Android device over ADB/USB or Wi-Fi:
low-latency video, keyboard/mouse injection, no root, no app install
on the phone. It slots in beside `zaky_phones.py` on the same ADB
transport — Karim's Nothing Phone (1), serial `P2226H000067`.

## Install (Karim's laptop, Windows)

```powershell
winget install Genymobile.scrcpy
```

Or set `SCRCPY_BIN` to the binary path. The binary is **not**
bundled in the zip. Without it, `phone-control/scrcpy.py` reports
"not installed" and nothing crashes.

## Use

```powershell
python phone-control\scrcpy.py status
python phone-control\scrcpy.py start --serial P2226H000067
python phone-control\scrcpy.py stop
```

Or double-click `phone-control\scrcpy-launcher.bat` (starts scrcpy +
the frame endpoint together).

Audio is **off by default** (`--no-audio`): the calls path already
owns audio routing (Phone Link + VB-Cable) and a second audio stream
would mix into it. Use `--with-audio` only when no call is running.

## Local stream / frame endpoint (for the orb / VR room — Batch G)

`phone-control/scrcpy.py serve [--port 8765]` starts a localhost-only
HTTP server (stdlib only, no dependencies):

| Endpoint | What it is |
|---|---|
| `GET /status` | JSON: running state, serial, last-frame age, endpoint list |
| `GET /frame.jpg` | Latest phone screenshot (JPEG still) |
| `GET /stream.mjpg` | MJPEG multipart stream of still frames (~2.5 fps) |
| `POST /tap` `{"x": 0-1000, "y": 0-1000}` | Tap the phone at orb-relative coordinates |

**Honest limit:** the endpoint serves *still frames* (adb screencap,
~2–5 fps), NOT live low-latency video. The live video is the scrcpy
window itself on the laptop. The endpoint is the embeddable fallback
for the orb/VR room; the scrcpy window is the real-time view. Do not
present the MJPEG stream as real-time video.

The server binds `127.0.0.1` only — never expose it publicly.

## Orb / VR embedding (Batch G notes)

- Embed `<img src="http://127.0.0.1:8765/stream.mjpg">` for the live
  stills, or poll `/frame.jpg`.
- Map a tap on the displayed image to 0–1000 coordinates and
  `POST /tap` — the server converts to phone pixels via `wm size`.
- Show the scrcpy window state from `/status` (`scrcpy_running`).
- If the phone disconnects, `/frame.jpg` returns 503 with a plain
  message — show "phone not connected", not a broken image.
