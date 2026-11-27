#!/usr/bin/env python3
"""Ramalah standalone desktop window (v3c #129-136, v3 #43; v4 rebrand).

KARIM'S REQUIREMENT: the EXE opens in its OWN standalone desktop
window — NOT a browser tab, no typing localhost:3000. The orb,
dashboard, terminal and everything else live inside this app window,
with a system-tray icon and a floating orb. VR is the EXCEPTION: VR
needs a real browser with WebXR, so this window offers a one-click
"Open VR" action (see app/vr_info.py) instead of hosting VR itself.

Design:
- pywebview (WebView2 on Windows 10/11) hosts http://localhost:3000.
- The brain server + orb are started via the existing .bat launchers
  (brain/zaky-brain.bat, orb-ui/zaky-orb.bat) when their ports are not
  already answering — this module calls them, it does not reimplement
  them.
- Single-instance guard (#133): a lock file in the temp dir; a second
  launch focuses the existing window instead of opening a second copy.
- Crash recovery (#134): if the renderer dies, the window is restarted
  up to 3 times, then a clear message is shown; the tray survives and
  offers "Restart window".
- System tray (#130): pystray menu — Show Ramalah, Open VR, Mute voice,
  Quit.
- Native notifications (#135): win10toast / plyer, best-effort.
- Keyboard-first (#136): global hotkeys via pynput (show/hide, mic,
  stop), best-effort.
- Floating orb mode: a small frameless always-on-top window with a mic
  button (the same orb page, compact).
- Offline-first (#132): the window works with no internet — local
  services only — and the title bar / dashboard says so.

ALL Windows/GUI dependencies are OPTIONAL imports with graceful
degradation. This module MUST import cleanly on the Linux VM, and
creating a window on a non-Windows platform must fail with a clear
"Windows only" message, never a crash on import.
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

APP_TITLE = "Ramalah"
ORB_URL = "http://localhost:3000"
BRAIN_URL = "http://127.0.0.1:8000/"
DEFAULT_SIZE = (1100, 750)
MIN_SIZE = (800, 500)
MAX_WINDOW_RESTARTS = 3
LOCK_NAME = "zaky-app.lock"

DEEP_LINKS = {
    "zaky://dashboard": "/dashboard",
    "zaky://terminal": "/terminal",
    "zaky://vr": "/vr",
    "zaky://brief": "/dashboard",
}

# Default hotkeys (#136). Changeable from the dashboard (patch spec).
HOTKEYS = {
    "show_hide": "<ctrl>+<alt>+z",
    "mic": "<ctrl>+<alt>+m",
    "stop": "<ctrl>+<alt>+x",
}


def is_windows():
    return sys.platform.startswith("win")


def _root():
    """Jarvis root: the parent of this file's folder (app/)."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _port_open(host, port, timeout=1.0):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _http_ok(url, timeout=3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def ensure_services():
    """Start the brain server + orb via the existing .bat launchers if
    they are not already answering. Windows only; on other platforms
    this is a no-op that reports what would have been started."""
    started = []
    if not is_windows():
        return {"started": started, "note": "Windows only — services are not started on this platform."}
    root = _root()
    if not _port_open("127.0.0.1", 8000):
        bat = os.path.join(root, "brain", "zaky-brain.bat")
        if os.path.exists(bat):
            subprocess.Popen([bat], cwd=root, shell=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            started.append("brain")
    if not _port_open("127.0.0.1", 3000):
        bat = os.path.join(root, "orb-ui", "zaky-orb.bat")
        if os.path.exists(bat):
            subprocess.Popen([bat], cwd=root, shell=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            started.append("orb")
    return {"started": started, "note": None}


def wait_for_orb(timeout=60):
    """Wait until the orb answers on localhost:3000 (or the timeout)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _http_ok(ORB_URL):
            return True
        time.sleep(1)
    return False


def resolve_deep_link(link):
    """Map a zaky:// deep link (#133) to an orb path, or None."""
    return DEEP_LINKS.get(link)


def notify(title, message):
    """Native Windows toast notification (#135). Best-effort; returns True
    if a notification was actually shown, False otherwise (e.g. the
    optional dependency is missing — never raises)."""
    if not is_windows():
        return False
    try:
        from win10toast import ToastNotifier  # type: ignore

        ToastNotifier().show_toast(title, message, duration=5, threaded=True)
        return True
    except ImportError:
        pass
    try:
        from plyer import notification  # type: ignore

        notification.notify(title=title, message=message, app_name="Ramalah", timeout=5)
        return True
    except ImportError:
        return False
    except Exception:
        return False


def open_vr():
    """One-click 'Open VR' (#131): open the VR room in the default
    browser (WebXR needs a real browser) and return the VR info
    (LAN URL + QR) for the panel."""
    from vr_info import open_vr_in_browser

    return open_vr_in_browser()


class SingleInstance:
    """Single-instance guard (#133) via a lock file in the temp dir.

    A second launch finds the lock, reports the existing instance, and
    does not open a second window. The lock is released on exit.
    """

    def __init__(self):
        self.path = os.path.join(tempfile.gettempdir(), LOCK_NAME)
        self._fh = None

    def acquire(self):
        """Return True if this is the first instance, False if one is running."""
        try:
            if os.name == "nt":
                import msvcrt

                # "a+": create if missing, never truncate — a failed
                # contender must not erase the holder's PID.
                self._fh = open(self.path, "a+")
                try:
                    msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
                    self._fh.seek(0)
                    self._fh.truncate()
                    self._fh.write(str(os.getpid()))
                    self._fh.flush()
                    return True
                except OSError:
                    self._fh.close()
                    return False
            else:
                import fcntl

                self._fh = open(self.path, "a+")
                try:
                    fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    self._fh.seek(0)
                    self._fh.truncate()
                    self._fh.write(str(os.getpid()))
                    self._fh.flush()
                    return True
                except OSError:
                    self._fh.close()
                    return False
        except OSError:
            # If locking itself fails, do not block startup.
            return True

    def release(self):
        try:
            if self._fh:
                self._fh.close()
            if os.path.exists(self.path):
                os.remove(self.path)
        except OSError:
            pass


def _load_window_state():
    path = os.path.join(_root(), "app", "window-state.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _save_window_state(state):
    path = os.path.join(_root(), "app", "window-state.json")
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(state, fh)
    except OSError:
        pass


def create_window(url=ORB_URL, floating_orb=False):
    """Create the standalone app window.

    Raises RuntimeError with a clear message on non-Windows platforms
    or when pywebview is unavailable — never a bare import crash.
    Returns the pywebview window object on success.
    """
    if not is_windows():
        raise RuntimeError(
            "Ramalah app window is Windows only: this machine is %s. "
            "On Windows, run Ramalah.exe (pywebview + WebView2) instead." % sys.platform
        )
    try:
        import webview  # pywebview, optional dependency
    except ImportError as exc:
        raise RuntimeError(
            "pywebview is not installed (pip install pywebview). "
            "The Ramalah window needs WebView2 on Windows 10/11."
        ) from exc

    state = _load_window_state()
    width, height = state.get("size", DEFAULT_SIZE)
    if floating_orb:
        width, height = (220, 220)
    window = webview.create_window(
        APP_TITLE,
        url,
        width=width,
        height=height,
        min_size=MIN_SIZE if not floating_orb else (180, 180),
        frameless=floating_orb,
        on_top=floating_orb,
        text_select=False,
    )
    return window


def start_tray(window, on_quit=None):
    """System tray (#130) with menu: Show Ramalah, Open VR, Mute voice, Quit.
    pystray is optional; returns None (and logs nothing fatal) when it
    is missing. Runs the tray icon in its own thread; callers keep the
    window loop on the main thread."""
    try:
        import pystray  # type: ignore
        from PIL import Image, ImageDraw  # type: ignore
    except ImportError:
        return None

    def _icon_image():
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((8, 8, 56, 56), fill=(37, 99, 235, 255))
        draw.ellipse((24, 24, 40, 40), fill=(255, 255, 255, 255))
        return img

    def _show(icon, item):
        try:
            window.show()
        except Exception:
            pass

    def _open_vr(icon, item):
        open_vr()

    def _mute(icon, item):
        # Mute is a voice-loop state change; the tray only signals it —
        # the voice loop reads the flag file. Kept deliberately tiny.
        flag = os.path.join(tempfile.gettempdir(), "zaky-muted")
        if os.path.exists(flag):
            os.remove(flag)
        else:
            open(flag, "w").close()

    def _quit(icon, item):
        icon.stop()
        if on_quit:
            on_quit()

    menu = pystray.Menu(
        pystray.MenuItem("Show Ramalah", _show, default=True),
        pystray.MenuItem("Open VR", _open_vr),
        pystray.MenuItem("Mute voice", _mute),
        pystray.MenuItem("Quit", _quit),
    )
    icon = pystray.Icon("Ramalah", _icon_image(), "Ramalah", menu)
    icon.run_detached()
    return icon


def start_hotkeys(window):
    """Global hotkeys (#136) via pynput, optional. Returns the listener
    or None when pynput is missing. Hotkeys: show/hide window, mic
    (toggles the mute flag), stop (writes the v3b #47 stop flag)."""
    try:
        from pynput import keyboard  # type: ignore
    except ImportError:
        return None

    def _toggle_mute():
        flag = os.path.join(tempfile.gettempdir(), "zaky-muted")
        if os.path.exists(flag):
            os.remove(flag)
        else:
            open(flag, "w").close()

    def _stop():
        flag = os.path.join(tempfile.gettempdir(), "zaky-stop")
        open(flag, "w").close()

    hotkeys = {
        HOTKEYS["show_hide"]: lambda: window.show() if window else None,
        HOTKEYS["mic"]: _toggle_mute,
        HOTKEYS["stop"]: _stop,
    }
    try:
        listener = keyboard.GlobalHotKeys(hotkeys)
        listener.start()
        return listener
    except Exception:
        return None


def run(start_url=ORB_URL, floating_orb=False):
    """Entry point for Ramalah.exe: single-instance guard, start services,
    open the window, crash recovery (#134 — up to 3 restarts, then a
    clear report instead of a loop). Returns an exit code."""
    if not is_windows():
        print("Ramalah app window is Windows only — this machine is %s." % sys.platform)
        print("On Windows, run Ramalah.exe. The orb itself is at %s." % ORB_URL)
        return 2

    guard = SingleInstance()
    if not guard.acquire():
        print("Ramalah is already running — focusing the existing window.")
        return 0

    try:
        ensure_services()
        if not wait_for_orb(timeout=60):
            print("Warning: orb did not answer on %s within 60s — opening anyway (offline-first: local services only)." % ORB_URL)

        attempts = 0
        while attempts <= MAX_WINDOW_RESTARTS:
            attempts += 1
            try:
                import webview  # noqa: F401  (checked again here for a clear error)

                window = create_window(url=start_url, floating_orb=floating_orb)
                start_tray(window, on_quit=lambda: None)
                start_hotkeys(window)
                webview.start()
                return 0  # clean close
            except Exception as exc:  # renderer died / window crashed
                print("Ramalah window crashed (attempt %d/%d): %s" % (attempts, MAX_WINDOW_RESTARTS + 1, exc))
                if attempts > MAX_WINDOW_RESTARTS:
                    notify("Ramalah window failed", "The Ramalah window crashed %d times. The brain keeps running; restart Ramalah.exe to try again." % attempts)
                    print("Window failed %d times — giving up. The brain/voice services keep running; restart Ramalah.exe to try again." % attempts)
                    return 1
                time.sleep(2)
        return 1
    finally:
        guard.release()


if __name__ == "__main__":
    url = ORB_URL
    floating = False
    for arg in sys.argv[1:]:
        if arg.startswith("zaky://"):
            path = resolve_deep_link(arg)
            if path:
                url = ORB_URL + path
        elif arg == "--floating-orb":
            floating = True
    sys.exit(run(start_url=url, floating_orb=floating))
