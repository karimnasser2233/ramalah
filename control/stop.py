"""stop.py — stop hotkey + kill switch (v3b #47).

A global hotkey (Ctrl+Alt+Z) freezes all control activity the instant
Karim presses it, plus a stop-flag file the control loop reads before
EVERY action. The dashboard/orb STOP button writes the same file, so
all three paths share one flag.

The flag file lives next to this module (control/stop.flag). Its
presence means STOP. Deleting it (or calling clear_stop()) resumes.
The listener is pynput-based and guarded: on a machine without
pynput it simply does nothing and the file-based flag still works.
"""

from __future__ import annotations

import os
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
STOP_FLAG = os.path.join(_HERE, "stop.flag")

_listener = None
_listener_lock = threading.Lock()


def stop_path():
    """Absolute path of the stop-flag file."""
    return STOP_FLAG


def is_stopped():
    """True when a stop has been requested (flag file exists)."""
    return os.path.exists(STOP_FLAG)


def request_stop(reason=""):
    """Freeze all control activity. Writes the flag file. Never raises."""
    try:
        with open(STOP_FLAG, "w", encoding="utf-8") as fh:
            fh.write(reason or "stop requested")
    except Exception:  # noqa: BLE001 — a failed write must not crash
        pass
    return True


def clear_stop():
    """Resume control activity (remove the flag file). Never raises."""
    try:
        if os.path.exists(STOP_FLAG):
            os.remove(STOP_FLAG)
    except Exception:  # noqa: BLE001
        pass
    return True


def start_hotkey_listener():
    """Start the global Ctrl+Alt+Z listener (pynput, guarded).

    Returns True when the listener is running, False when pynput is
    unavailable (the flag file still works — dashboard/orb STOP uses
    it directly). Safe to call twice; the second call is a no-op.
    """
    global _listener
    with _listener_lock:
        if _listener is not None:
            return True
        try:
            from pynput import keyboard  # type: ignore
        except Exception:  # noqa: BLE001 — pynput not installed
            return False

        def _on_press(key):
            try:
                if key == keyboard.KeyCode.from_char("z"):
                    # pynput's GlobalHotKeys handles the modifiers;
                    # this callback only fires for the full combo.
                    request_stop("Ctrl+Alt+Z pressed")
            except Exception:  # noqa: BLE001
                pass

        try:
            _listener = keyboard.GlobalHotKeys(
                {"<ctrl>+<alt>+z": lambda: request_stop(
                    "Ctrl+Alt+Z pressed")})
            _listener.start()
            return True
        except Exception:  # noqa: BLE001
            _listener = None
            return False


def stop_listener():
    """Stop the hotkey listener if it is running. Never raises."""
    global _listener
    with _listener_lock:
        if _listener is not None:
            try:
                _listener.stop()
            except Exception:  # noqa: BLE001
                pass
            _listener = None
    return True
