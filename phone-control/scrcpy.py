"""scrcpy.py — live phone screen + touch over ADB (GitHub Top 10 #168).

scrcpy (Genymobile, Apache-2.0, ~155,900 stars) mirrors and controls
an Android device over the same ADB transport Ramalah already uses
(Nothing Phone 1, serial P2226H000067): low-latency video, keyboard /
mouse injection, no root, no app install on the phone.

WHAT THIS MODULE DOES
---------------------
1. Drives the scrcpy BINARY as a subprocess (start/stop/status).
   The binary is NOT bundled: install it on the laptop (see
   scrcpy.md — `winget install Genymobile.scrcpy`), or point
   SCRCPY_BIN at it. When the binary is absent every function reports
   "not installed" cleanly — nothing crashes.
2. Exposes a LOCAL frame/stream endpoint for the orb / VR room
   (Batch G): an stdlib-only MJPEG server on 127.0.0.1:8765 serving
   the phone screen as still frames (adb screencap, ~2–5 fps) plus a
   tap endpoint that maps orb coordinates onto the phone.
   HONEST LIMIT: the MJPEG endpoint is still frames, NOT the live
   low-latency video — that lives in the scrcpy window itself, which
   renders on the laptop. The endpoint is the embeddable fallback
   for the orb/VR; the scrcpy window is the real-time view.

Endpoints (frame server, all localhost-only):
    GET  /status     {"running": bool, "serial": str, "fps": ...}
    GET  /frame.jpg  latest phone screenshot (JPEG)
    GET  /stream.mjpg  MJPEG multipart stream of frames
    POST /tap        {"x": 0-1000, "y": 0-1000} (orb-relative) -> adb tap

CLI:
    python scrcpy.py status
    python scrcpy.py start [--serial P2226H000067] [--no-audio]
    python scrcpy.py stop
    python scrcpy.py serve [--port 8765] [--serial ...]
    python scrcpy.py tap 500 300 [--serial ...]   # orb coords 0-1000

Audio is OFF by default (--no-audio): the calls path already owns
the audio routing (Phone Link + VB-Cable) and a second audio stream
would mix into it.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRCPY_BIN_ENV = "SCRCPY_BIN"
DEFAULT_SERIAL = "P2226H000067"  # Karim's Nothing Phone (1)
DEFAULT_PORT = 8765
FRAME_INTERVAL = 0.4  # ~2.5 fps stills for the orb endpoint

_proc = None
_proc_lock = threading.Lock()
_frame_lock = threading.Lock()
_latest_frame = {"jpeg": None, "ts": 0.0}
_frame_thread = None
_frame_stop = threading.Event()


# ---------------------------------------------------------------------------
# Binary discovery / process control
# ---------------------------------------------------------------------------

def find_scrcpy():
    """Locate the scrcpy binary: $SCRCPY_BIN, PATH, then the usual
    Windows install locations. Returns the path or None."""
    env = os.environ.get(SCRCPY_BIN_ENV, "").strip()
    if env and os.path.isfile(env):
        return env
    found = shutil.which("scrcpy")
    if found:
        return found
    if os.name == "nt":
        for candidate in (
            r"C:\Program Files\scrcpy\scrcpy.exe",
            r"C:\Program Files (x86)\scrcpy\scrcpy.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\scrcpy\scrcpy.exe"),
        ):
            if os.path.isfile(candidate):
                return candidate
    return None


def scrcpy_version(binary=None):
    """scrcpy --version, or {"ok": False, "error": ...}."""
    binary = binary or find_scrcpy()
    if not binary:
        return {"ok": False,
                "error": "scrcpy is not installed — see phone-control/"
                         "scrcpy.md (winget install Genymobile.scrcpy)"}
    try:
        proc = subprocess.run([binary, "--version"], capture_output=True,
                              text=True, timeout=10)
        return {"ok": proc.returncode == 0,
                "version": (proc.stdout or proc.stderr or "").strip()
                           .splitlines()[0] if (proc.stdout or proc.stderr)
                           else "?",
                "binary": binary}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "scrcpy --version failed: %s" % exc}


def is_running():
    """True when the scrcpy subprocess started by this module is alive."""
    with _proc_lock:
        return _proc is not None and _proc.poll() is None


def start(serial=DEFAULT_SERIAL, no_audio=True, max_size=1280,
          bitrate="4M", extra_args=None, binary=None):
    """Start scrcpy mirroring the phone (its own window, live video +
    touch). Returns {"ok", "pid", "serial", "args"} or an error dict.
    Audio is off by default so it never mixes into the calls path.
    """
    global _proc
    binary = binary or find_scrcpy()
    if not binary:
        return {"ok": False,
                "error": "scrcpy is not installed — see phone-control/"
                         "scrcpy.md (winget install Genymobile.scrcpy)"}
    if is_running():
        return {"ok": False, "error": "scrcpy is already running",
                "pid": _proc.pid if _proc else None}
    args = [binary, "--serial", serial, "--window-title",
            "Ramalah — Phone (%s)" % serial, "--max-size", str(max_size),
            "--video-bit-rate", bitrate]
    if no_audio:
        args.append("--no-audio")
    args.extend(extra_args or [])
    try:
        with _proc_lock:
            _proc = subprocess.Popen(
                args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
            pid = _proc.pid
        # Give it a moment: if the phone is not on ADB it exits fast.
        time.sleep(1.0)
        if not is_running():
            return {"ok": False,
                    "error": "scrcpy exited immediately — is the phone "
                             "connected over ADB (serial %s)? Check with: "
                             "adb devices" % serial}
        return {"ok": True, "pid": pid, "serial": serial, "args": args}
    except FileNotFoundError:
        return {"ok": False, "error": "scrcpy binary not found: %s"
                                      % binary}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "could not start scrcpy: %s" % exc}


def stop():
    """Stop the scrcpy subprocess started by this module."""
    global _proc
    with _proc_lock:
        proc, _proc = _proc, None
    if proc is None:
        return {"ok": False, "error": "scrcpy is not running"}
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "could not stop scrcpy: %s" % exc}
    return {"ok": True, "stopped": True}


def status():
    """Status for the dashboard / doctor checks."""
    version = scrcpy_version()
    return {"installed": bool(find_scrcpy()),
            "binary": find_scrcpy(),
            "version": version.get("version") if version.get("ok") else None,
            "running": is_running(),
            "pid": _proc.pid if is_running() and _proc else None,
            "serial": DEFAULT_SERIAL}


# ---------------------------------------------------------------------------
# Frame capture (adb screencap -> JPEG) for the orb endpoint
# ---------------------------------------------------------------------------

def _adb():
    return shutil.which("adb") or "adb"


def _phone_size(serial):
    """Phone screen size in pixels (default 1080x2400, Nothing Phone 1)."""
    try:
        proc = subprocess.run([_adb(), "-s", serial, "shell", "wm size"],
                              capture_output=True, text=True, timeout=10)
        out = proc.stdout or ""
        import re as _re
        m = _re.search(r"(\d+)x(\d+)", out)
        if m:
            return int(m.group(1)), int(m.group(2))
    except Exception:  # noqa: BLE001
        pass
    return 1080, 2400


def capture_frame_jpeg(serial=DEFAULT_SERIAL):
    """One phone screenshot as JPEG bytes (via adb screencap).

    Returns bytes or None. Pillow converts PNG -> JPEG; without Pillow
    the raw PNG bytes are returned instead (still usable as an image).
    """
    try:
        proc = subprocess.run(
            [_adb(), "-s", serial, "exec-out", "screencap", "-p"],
            capture_output=True, timeout=15)
        data = proc.stdout or b""
        if not data.startswith(b"\x89PNG"):
            return None
        try:
            from PIL import Image  # type: ignore
            img = Image.open(io.BytesIO(data)).convert("RGB")
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=80)
            return buf.getvalue()
        except Exception:  # noqa: BLE001 — no Pillow: return the PNG
            return data
    except Exception:  # noqa: BLE001 — adb missing / phone offline
        return None


def _frame_loop(serial):
    while not _frame_stop.is_set():
        jpeg = capture_frame_jpeg(serial)
        if jpeg:
            with _frame_lock:
                _latest_frame["jpeg"] = jpeg
                _latest_frame["ts"] = time.time()
        _frame_stop.wait(FRAME_INTERVAL)


def tap_relative(x, y, serial=DEFAULT_SERIAL):
    """Tap the phone at orb-relative coordinates (0–1000, 0–1000).

    Maps onto real phone pixels via `wm size`, then `adb input tap`.
    Returns {"ok", "at": [px, py]} or an error dict.
    """
    try:
        rx, ry = float(x), float(y)
    except (TypeError, ValueError):
        return {"ok": False, "error": "tap needs numbers 0-1000"}
    if not (0 <= rx <= 1000 and 0 <= ry <= 1000):
        return {"ok": False, "error": "tap coordinates must be 0-1000"}
    width, height = _phone_size(serial)
    px, py = int(rx / 1000.0 * width), int(ry / 1000.0 * height)
    try:
        proc = subprocess.run(
            [_adb(), "-s", serial, "shell",
             "input tap %d %d" % (px, py)],
            capture_output=True, text=True, timeout=10)
        if proc.returncode != 0:
            return {"ok": False,
                    "error": "adb tap failed: %s"
                             % (proc.stderr or "").strip()[:200]}
        return {"ok": True, "at": [px, py], "serial": serial}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "tap failed: %s" % exc}


# ---------------------------------------------------------------------------
# Local frame/stream endpoint (stdlib only, localhost)
# ---------------------------------------------------------------------------

class _FrameHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep the console quiet
        pass

    def _send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/status":
            with _frame_lock:
                ts = _latest_frame["ts"]
            self._send_json({
                "running": True, "serial": self.server.serial,
                "scrcpy_running": is_running(),
                "last_frame_age_s": round(time.time() - ts, 1)
                                    if ts else None,
                "endpoints": ["/frame.jpg", "/stream.mjpg", "/status"],
                "note": "Still frames (~2.5 fps) for the orb/VR. Live "
                        "low-latency video is the scrcpy window itself.",
            })
        elif self.path == "/frame.jpg":
            with _frame_lock:
                jpeg = _latest_frame["jpeg"]
            if not jpeg:
                self._send_json({"ok": False,
                                 "error": "no frame yet — is the phone "
                                          "connected over ADB?"}, code=503)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpeg)))
            self.end_headers()
            self.wfile.write(jpeg)
        elif self.path == "/stream.mjpg":
            self.send_response(200)
            self.send_header("Content-Type",
                             "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            try:
                while True:
                    with _frame_lock:
                        jpeg = _latest_frame["jpeg"]
                    if jpeg:
                        part = (b"--frame\r\nContent-Type: image/jpeg\r\n"
                                b"Content-Length: %d\r\n\r\n" % len(jpeg)
                                + jpeg + b"\r\n")
                        self.wfile.write(part)
                    time.sleep(FRAME_INTERVAL)
            except Exception:  # noqa: BLE001 — client disconnected
                pass
        else:
            self._send_json({"ok": False, "error": "unknown path: %s"
                                                   % self.path}, code=404)

    def do_POST(self):
        if self.path != "/tap":
            self._send_json({"ok": False,
                             "error": "unknown path: %s" % self.path},
                            code=404)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception:  # noqa: BLE001
            self._send_json({"ok": False,
                             "error": "tap needs JSON {x, y} 0-1000"},
                            code=400)
            return
        result = tap_relative(body.get("x"), body.get("y"),
                              serial=self.server.serial)
        self._send_json(result, code=200 if result.get("ok") else 400)


def serve(port=DEFAULT_PORT, serial=DEFAULT_SERIAL, host="127.0.0.1"):
    """Start the frame endpoint (blocking). Starts the adb frame loop
    in a background thread. Localhost only — never expose publicly."""
    global _frame_thread
    _frame_stop.clear()
    _frame_thread = threading.Thread(target=_frame_loop, args=(serial,),
                                     daemon=True)
    _frame_thread.start()
    server = ThreadingHTTPServer((host, port), _FrameHandler)
    server.serial = serial
    print("scrcpy frame endpoint: http://%s:%d/frame.jpg" % (host, port))
    print("stream: http://%s:%d/stream.mjpg — status: /status" % (host, port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        _frame_stop.set()
        server.shutdown()
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Ramalah scrcpy — live phone screen + touch over ADB.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="show scrcpy install + running state")
    p = sub.add_parser("start", help="start scrcpy mirroring")
    p.add_argument("--serial", default=DEFAULT_SERIAL)
    p.add_argument("--no-audio", action="store_true", default=True)
    p.add_argument("--with-audio", action="store_true")
    p.add_argument("--max-size", type=int, default=1280)
    p.add_argument("--bitrate", default="4M")
    sub.add_parser("stop", help="stop scrcpy")
    p = sub.add_parser("serve", help="start the local frame endpoint")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--serial", default=DEFAULT_SERIAL)
    p = sub.add_parser("tap", help="tap at orb-relative 0-1000 coords")
    p.add_argument("x", type=float)
    p.add_argument("y", type=float)
    p.add_argument("--serial", default=DEFAULT_SERIAL)
    args = ap.parse_args(argv)

    if args.cmd == "status":
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "start":
        result = start(serial=args.serial,
                       no_audio=not args.with_audio,
                       max_size=args.max_size, bitrate=args.bitrate)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0 if result.get("ok") else 1
    if args.cmd == "stop":
        result = stop()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 1
    if args.cmd == "serve":
        return serve(port=args.port, serial=args.serial)
    if args.cmd == "tap":
        result = tap_relative(args.x, args.y, serial=args.serial)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
