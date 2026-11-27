"""
zaky_phones.py — Ramalah phone control (component 4 of 7).

Controls up to 3 Android phones over ADB, exactly like Luke Cutting's
desk-phone setup, but starting with Karim's single phone:
    phone1 = Nothing Phone (1)  (Windows 11 laptop is the host)

Transports (in priority order, first available wins):
  1. system `adb` binary  (platform-tools — the recommended route on Windows)
  2. pure-python-adb (ppadb) — talks to a running `adb server`
  3. adb-shell — direct USB/TCP device connection, no adb server needed

A mock transport (mock_adb.py) implements the same interface so the whole
module can be tested with no phone attached.

Safety: see SAFETY.md. shell() refuses dangerous commands, open_app()
refuses banking apps, and nothing here can factory-reset, uninstall a
system app, or wipe data.

Usage (CLI):
    python zaky_phones.py list
    python zaky_phones.py --device phone1 battery
    python zaky_phones.py --device phone1 screen-off
    python zaky_phones.py --device phone1 unlock
    python zaky_phones.py --device phone1 open-app com.spotify.music
    python zaky_phones.py --device phone1 tap 540 1200
    python zaky_phones.py --device phone1 swipe 540 1800 540 800
    python zaky_phones.py --device phone1 type "hello world"
    python zaky_phones.py --device phone1 key 26
    python zaky_phones.py --device phone1 screenshot shot.png
    python zaky_phones.py --device phone1 notifications
    python zaky_phones.py --device phone1 shell "dumpsys battery"
    python zaky_phones.py --mock list          # test mode, no phone needed

Config: devices.json maps serial -> friendly name (see devices.example.json).
    {"devices": [{"serial": "ABC123", "name": "phone1", "model": "..."}]}
--device accepts either the friendly name or the raw serial.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

__all__ = [
    "AdbError",
    "BlockedCommandError",
    "BlockedAppError",
    "Phone",
    "PhoneController",
    "SystemAdbTransport",
    "PpadbTransport",
    "AdbShellTransport",
    "list_devices",
    "load_devices",
    "resolve_device",
    "BLOCKED_SHELL_PATTERNS",
    "BLOCKED_PACKAGES",
    "PNG_MAGIC",
]

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

# ---------------------------------------------------------------------------
# Safety denylists (see SAFETY.md — these are enforced in code, not just docs)
# ---------------------------------------------------------------------------

# Substrings that make a raw shell() command refuse to run. Case-insensitive.
BLOCKED_SHELL_PATTERNS = [
    "factory reset",          # factory reset / wipe
    "wipe data",
    "recovery --wipe",
    "pm uninstall",           # never uninstall anything (system apps included)
    "pm disable-user",        # disabling system packages is out of scope
    "pm clear",               # wiping an app's data
    "rm -rf /",               # destructive filesystem removal
    "rm -rf /*",
    "mkfs",
    "dd if=",
    "reboot bootloader",      # bootloader / fastboot territory
    "reboot recovery",
    "fastboot",
    "su ",                    # root escalation
    "su\n",
]

# Packages open_app() will never launch. Banking apps are never touched by
# Ramalah — add a package name here if Karim ever installs a banking app
# he wants explicitly protected. The substring rule below ("bank") covers
# most banking apps generically.
BLOCKED_PACKAGES = {
    # Examples of the *kind* of package that is blocked (not installed apps):
    # "com.bankofamerica", "com.chase.mobile", ...
    # Left intentionally empty: the "bank" substring rule does the work,
    # and Karim adds exact package names here if a specific app must be
    # protected. See SAFETY.md.
}

BANK_SUBSTRINGS = ("bank", "banking")

# Friendly app names -> Android package names (v3c #148). Karim says
# "open WhatsApp", not a package name. Add entries here as needed.
FRIENDLY_APPS = {
    "whatsapp": "com.whatsapp",
    "whatsapp business": "com.whatsapp.w4b",
    "telegram": "org.telegram.messenger",
    "chrome": "com.android.chrome",
    "youtube": "com.google.android.youtube",
    "maps": "com.google.android.apps.maps",
    "gmail": "com.google.android.gm",
    "spotify": "com.spotify.music",
    "camera": "com.android.camera",
    "settings": "com.android.settings",
    "facebook": "com.facebook.katana",
    "instagram": "com.instagram.android",
    "messenger": "com.facebook.orca",
    "photos": "com.google.android.apps.photos",
    "drive": "com.google.android.apps.docs",
    "sheets": "com.google.android.apps.docs.editors.sheets",
    "phone": "com.google.android.dialer",
    "messages": "com.google.android.apps.messaging",
    "clock": "com.google.android.deskclock",
    "play store": "com.android.vending",
}


def resolve_app_name(name: str) -> str:
    """Friendly app name -> package name. A package name passes
    through unchanged."""
    key = str(name or "").strip().lower()
    if "." in key and " " not in key:
        return key  # already a package name
    if key in FRIENDLY_APPS:
        return FRIENDLY_APPS[key]
    raise BlockedAppError(
        f"Unknown app name {name!r}. Known apps: "
        + ", ".join(sorted(FRIENDLY_APPS))
        + " — or pass the full package name.")


# ---------------------------------------------------------------------------
# Wireless ADB pairing (v3c #147)
# ---------------------------------------------------------------------------

WIRELESS_PAIRING_GUIDE = [
    "On the phone: Settings → Developer options → Wireless debugging → ON.",
    "Tap 'Pair device with pairing code' — the phone shows an IP address, "
    "a pairing PORT (different from the connect port) and a 6-digit code.",
    "On the laptop: adb pair <phone-ip>:<pairing-port> <6-digit-code>.",
    "Then: adb connect <phone-ip>:<connect-port> (the port shown on the "
    "Wireless debugging main screen, usually 5555 or a 5-digit port).",
    "Verify: adb devices — the phone appears as <ip>:<port> device.",
]

#: The known failure when the pairing code screen has expired or the
#: ports are mixed up: adb answers "protocol fault (couldn't read
#: status)". It means: re-open the pairing screen for a fresh code.
PROTOCOL_FAULT_HINT = (
    "adb answered 'protocol fault'. This almost always means the "
    "pairing code expired (the code screen times out fast) or the "
    "pairing port was mixed up with the connect port. Fix: on the "
    "phone, close and re-open 'Pair device with pairing code' for a "
    "fresh 6-digit code, then pair again immediately. Both devices "
    "must be on the same Wi-Fi.")


def wireless_pairing_guide():
    """Step-by-step wireless pairing instructions (Arabic + English)."""
    return {"steps": list(WIRELESS_PAIRING_GUIDE),
            "note": "The pairing code is single-use and expires quickly — "
                    "pair within seconds of the phone showing it."}


class AdbError(Exception):
    """Any failure talking to a phone / the adb server."""


class BlockedCommandError(AdbError):
    """Raised when a requested shell command hits the safety denylist."""


class BlockedAppError(AdbError):
    """Raised when open_app() is asked to launch a blocked (banking) app."""


def check_shell_safe(cmd: str) -> None:
    """Raise BlockedCommandError if cmd matches a denylisted pattern."""
    lowered = cmd.lower()
    for pattern in BLOCKED_SHELL_PATTERNS:
        if pattern in lowered:
            raise BlockedCommandError(
                f"Refused dangerous shell command (matches {pattern!r}): {cmd!r}. "
                "See SAFETY.md."
            )


def check_app_allowed(package: str) -> None:
    """Raise BlockedAppError if the package is a banking / blocked app."""
    lowered = package.lower()
    if lowered in BLOCKED_PACKAGES:
        raise BlockedAppError(f"Refused to open blocked package {package!r}. See SAFETY.md.")
    if any(sub in lowered for sub in BANK_SUBSTRINGS):
        raise BlockedAppError(
            f"Refused to open {package!r}: looks like a banking app. "
            "Ramalah never touches banking apps. See SAFETY.md."
        )


# ---------------------------------------------------------------------------
# Transports — every transport implements this interface
# ---------------------------------------------------------------------------

class BaseTransport:
    """Interface all transports (real + mock) implement."""

    name = "base"

    def list_devices(self) -> list[dict[str, str]]:
        """Return [{'serial': ..., 'state': 'device'|'offline'|...}, ...]."""
        raise NotImplementedError

    def shell(self, serial: str, cmd: str) -> str:
        """Run `cmd` on the phone, return stdout as text."""
        raise NotImplementedError

    def screencap(self, serial: str) -> bytes:
        """Return a PNG screenshot as raw bytes."""
        raise NotImplementedError


class SystemAdbTransport(BaseTransport):
    """Uses the system `adb` binary (platform-tools). Recommended on Windows."""

    name = "system-adb"

    def __init__(self, adb: str = "adb", timeout: int = 30):
        self.adb = adb
        self.timeout = timeout

    def _run(self, args: list[str], binary: bool = False) -> str | bytes:
        try:
            proc = subprocess.run(
                [self.adb, *args],
                capture_output=True,
                timeout=self.timeout,
            )
        except FileNotFoundError as exc:
            raise AdbError(
                f"'{self.adb}' not found. Install platform-tools — see "
                "WINDOWS_SETUP.md."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise AdbError(f"adb timed out after {self.timeout}s: {args}") from exc
        if proc.returncode != 0:
            err = proc.stderr.decode(errors="replace").strip()
            raise AdbError(f"adb {' '.join(args)} failed: {err or proc.stdout.decode(errors='replace')}")
        return proc.stdout if binary else proc.stdout.decode(errors="replace")

    def list_devices(self) -> list[dict[str, str]]:
        out = self._run(["devices"])
        devices = []
        for line in str(out).splitlines()[1:]:  # skip "List of devices attached"
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) >= 2:
                devices.append({"serial": parts[0], "state": parts[1]})
        return devices

    def shell(self, serial: str, cmd: str) -> str:
        return str(self._run(["-s", serial, "shell", cmd]))

    def screencap(self, serial: str) -> bytes:
        data = self._run(["-s", serial, "exec-out", "screencap", "-p"], binary=True)
        if not isinstance(data, bytes) or not data.startswith(PNG_MAGIC):
            raise AdbError("screencap did not return a valid PNG")
        return data


class PpadbTransport(BaseTransport):
    """pure-python-adb (ppadb): talks to a running `adb server` (port 5037).

    Needs platform-tools' `adb` server running (`adb start-server`), but no
    adb binary on PATH for the Python process itself.
    """

    name = "pure-python-adb"

    def __init__(self, host: str = "127.0.0.1", port: int = 5037):
        try:
            from ppadb.client import Client as AdbClient
        except ImportError as exc:
            raise AdbError(
                "pure-python-adb is not installed. pip install pure-python-adb "
                "(see requirements.txt)."
            ) from exc
        self._client = AdbClient(host=host, port=port)

    def _device(self, serial: str):
        device = self._client.device(serial)
        if device is None:
            raise AdbError(f"No device with serial {serial!r} on the adb server.")
        return device

    def list_devices(self) -> list[dict[str, str]]:
        try:
            return [{"serial": d.serial, "state": "device"} for d in self._client.devices()]
        except Exception as exc:  # noqa: BLE001 — ppadb raises RuntimeError
            raise AdbError(
                "Cannot reach the adb server on 127.0.0.1:5037. Is adb "
                f"running? Start it with `adb start-server`. ({exc})"
            ) from exc

    def shell(self, serial: str, cmd: str) -> str:
        return self._device(serial).shell(cmd)

    def screencap(self, serial: str) -> bytes:
        data = self._device(serial).screencap()
        if not data.startswith(PNG_MAGIC):
            raise AdbError("screencap did not return a valid PNG")
        return data


class AdbShellTransport(BaseTransport):
    """adb-shell: direct TCP connection to a phone (wireless debugging).

    Only usable for wireless ADB (adb-shell supports USB too, but TCP is the
    practical path here). Each call opens a fresh connection to host:port.
    For USB, prefer SystemAdbTransport or PpadbTransport.
    """

    name = "adb-shell"

    def __init__(self, host: str, port: int = 5555, rsa_keys: list[str] | None = None):
        try:
            from adb_shell.adb_device import AdbDeviceTcp
            from adb_shell.auth.sign_pythonrsa import PythonRSASigner
        except ImportError as exc:
            raise AdbError("adb-shell is not installed. pip install adb-shell") from exc
        self.host, self.port = host, port
        self._AdbDeviceTcp = AdbDeviceTcp
        self._PythonRSASigner = PythonRSASigner
        self._rsa_keys = rsa_keys or []

    def _connect(self):
        device = self._AdbDeviceTcp(self.host, self.port, default_transport_timeout_s=10.0)
        signers = []
        for key_path in self._rsa_keys:
            with open(key_path, "rb") as f:
                priv = f.read()
            pub_path = key_path + ".pub"
            pub = Path(pub_path).read_bytes() if Path(pub_path).exists() else b""
            signers.append(self._PythonRSASigner(pub, priv))
        device.connect(rsa_keys=signers or None, auth_timeout_s=10.0)
        return device

    def list_devices(self) -> list[dict[str, str]]:
        # adb-shell has no device enumeration; the configured host:port is the device.
        try:
            dev = self._connect()
            dev.close()
            return [{"serial": f"{self.host}:{self.port}", "state": "device"}]
        except Exception as exc:  # noqa: BLE001 — connectivity probe
            return [{"serial": f"{self.host}:{self.port}", "state": f"offline ({exc})"}]

    def shell(self, serial: str, cmd: str) -> str:
        dev = self._connect()
        try:
            return dev.shell(cmd) or ""
        finally:
            dev.close()

    def screencap(self, serial: str) -> bytes:
        dev = self._connect()
        try:
            data = dev.shell("screencap -p", decode=False)
        finally:
            dev.close()
        if not isinstance(data, bytes) or not data.startswith(PNG_MAGIC):
            raise AdbError("screencap did not return a valid PNG")
        return data


def default_transport() -> BaseTransport:
    """Pick the best available real transport: system adb, else ppadb."""
    if shutil.which("adb"):
        return SystemAdbTransport()
    try:
        return PpadbTransport()
    except AdbError:
        raise AdbError(
            "No ADB transport available: install platform-tools "
            "(see WINDOWS_SETUP.md) or pip install pure-python-adb."
        )


# ---------------------------------------------------------------------------
# Config: devices.json (serial -> friendly name)
# ---------------------------------------------------------------------------

@dataclass
class DeviceConfig:
    serial: str
    name: str
    model: str = ""
    notes: str = ""


def load_devices(config_path: str | Path = "devices.json") -> list[DeviceConfig]:
    """Load devices.json. Returns [] if the file does not exist."""
    path = Path(config_path)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    devices = []
    for entry in data.get("devices", []):
        devices.append(DeviceConfig(
            serial=entry["serial"],
            name=entry["name"],
            model=entry.get("model", ""),
            notes=entry.get("notes", ""),
        ))
    return devices


def resolve_device(identifier: str, configs: list[DeviceConfig]) -> str:
    """Resolve a friendly name (phone1) or a raw serial to a serial.

    If the identifier matches a configured friendly name, return its serial.
    Otherwise assume it already is a serial and return it unchanged.
    """
    for cfg in configs:
        if cfg.name == identifier:
            return cfg.serial
    return identifier


# ---------------------------------------------------------------------------
# Phone — one controlled device
# ---------------------------------------------------------------------------

@dataclass
class Phone:
    serial: str
    name: str = ""
    transport: BaseTransport = field(default_factory=default_transport)
    width: int = 1080   # default screen size (Nothing Phone 1 is 1080x2400)
    height: int = 2400

    def __post_init__(self) -> None:
        if not self.name:
            self.name = self.serial

    # -- low level ---------------------------------------------------------
    def shell(self, cmd: str) -> str:
        """Run a shell command on the phone (safety denylist enforced)."""
        check_shell_safe(cmd)
        return self.transport.shell(self.serial, cmd)

    # -- power / screen ----------------------------------------------------
    def screen_on(self) -> str:
        # Keyevent 26 (power) TOGGLES the screen, so only send it when the
        # screen is actually off — otherwise we'd turn it off by mistake.
        if self.is_screen_on():
            return "screen already on"
        return self.shell("input keyevent 26")

    def screen_off(self) -> str:
        if not self.is_screen_on():
            return "screen already off"
        return self.shell("input keyevent 26")

    def is_screen_on(self) -> bool:
        out = self.shell("dumpsys power")
        m = re.search(r"mHoldingDisplaySuspendBlocker=(\w+)", out)
        if m:
            return m.group(1).lower() == "true"
        # Fallback: newer Android reports Display Power state
        m = re.search(r"Display Power: state=(\w+)", out)
        return bool(m and m.group(1).upper() in ("ON", "DOZE"))

    def unlock(self) -> str:
        """Wake + swipe up to dismiss the lock screen (no PIN/pattern bypass).

        NOTE: this only swipes away a swipe-to-unlock screen. If the phone
        has a PIN/pattern/password, Karim must enter it himself — Ramalah
        never stores or enters lock credentials. See SAFETY.md.
        """
        self.screen_on()
        x = self.width // 2
        return self.shell(
            f"input swipe {x} {int(self.height * 0.8)} {x} {int(self.height * 0.3)} 300"
        )

    # -- apps / input ------------------------------------------------------
    def open_app(self, package: str) -> str:
        """Launch an app by package name (banking apps refused)."""
        check_app_allowed(package)
        return self.shell(
            f"monkey -p {package} -c android.intent.category.LAUNCHER 1"
        )

    def open_app_by_name(self, name: str) -> str:
        """Launch an app by FRIENDLY name ('whatsapp', 'telegram',
        'chrome', ...) — v3c #148. Banking apps are still refused."""
        package = resolve_app_name(name)
        return self.open_app(package)

    def expand_notifications(self) -> str:
        """Pull down the notification shade."""
        return self.shell("cmd statusbar expand-notifications")

    def collapse_notifications(self) -> str:
        """Close the notification shade."""
        return self.shell("cmd statusbar collapse")

    def notification_at(self, index: int):
        """The notification at ``index`` from dump_notifications(),
        or None."""
        notes = self.dump_notifications()
        try:
            idx = int(index)
        except (TypeError, ValueError):
            return None
        if 0 <= idx < len(notes):
            return notes[idx]
        return None

    def open_notification(self, index: int) -> str:
        """Act on a notification: open the app that posted it
        (v3c #148). Notification content actions (reply buttons etc.)
        are not automated — opening the app lets Karim act himself."""
        note = self.notification_at(index)
        if note is None:
            raise AdbError(f"No notification at index {index}.")
        package = (note.get("package") or "").strip()
        if not package:
            raise AdbError("That notification has no package to open.")
        return self.open_app(package)

    def dismiss_notification(self, index: int) -> str:
        """Dismiss one notification (best-effort, via the system
        notification command). Returns the raw result; when the
        platform refuses, the error is reported, not hidden."""
        note = self.notification_at(index)
        if note is None:
            raise AdbError(f"No notification at index {index}.")
        package = (note.get("package") or "").strip()
        if not package:
            raise AdbError("That notification has no package to dismiss.")
        # `cmd notification cancel` needs tag+id; dumpsys gives the
        # key as package/tag/id — parse it when present.
        key = note.get("key", "")
        parts = key.split("/") if key else []
        tag, nid = "", ""
        if len(parts) >= 3:
            tag, nid = parts[1], parts[2]
        if tag and nid:
            return self.shell(
                f"cmd notification cancel {package} {tag} {nid}")
        # Fallback: open the shade so Karim can swipe it away himself.
        self.expand_notifications()
        return ("could not dismiss automatically (no notification id "
                "in the dump) — the shade is open, swipe it away")

    def tap(self, x: int, y: int) -> str:
        return self.shell(f"input tap {int(x)} {int(y)}")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> str:
        return self.shell(
            f"input swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(duration_ms)}"
        )

    def type_text(self, text: str) -> str:
        """Type text. Spaces are %-escaped for `input text`; other shell-unsafe
        characters are stripped to avoid command injection."""
        safe = re.sub(r"[^A-Za-z0-9 .,!?@_:/-]", "", text)
        escaped = safe.replace(" ", "%s")
        return self.shell(f"input text {escaped}")

    def keyevent(self, keycode: int | str) -> str:
        return self.shell(f"input keyevent {keycode}")

    # -- info ---------------------------------------------------------------
    def screenshot(self, path: str | Path) -> Path:
        """Save a PNG screenshot to `path`. Raises AdbError if not a PNG."""
        data = self.transport.screencap(self.serial)
        if not data.startswith(PNG_MAGIC):
            raise AdbError("Screenshot data is not a valid PNG.")
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return out

    def dump_notifications(self) -> list[dict[str, str]]:
        """Return recent notifications as [{'package','title','text'}, ...].

        Parsed best-effort from `dumpsys notification`; the raw dump is
        returned under the 'raw' key of the first item when parsing finds
        nothing (so callers can still inspect it).
        """
        out = self.shell("dumpsys notification")
        notes: list[dict[str, str]] = []
        # dumpsys notification lists records like:
        #   NotificationRecord(pkg=com.foo ... )
        # followed by content lines. This parser is intentionally lenient.
        current: dict[str, str] = {}
        for line in out.splitlines():
            line = line.strip()
            m = re.match(r"NotificationRecord\(.*?pkg=(\S+)", line)
            if m:
                if current:
                    notes.append(current)
                current = {"package": m.group(1), "title": "", "text": ""}
                m_key = re.search(r"key=([^\s\)]+)", line)
                if m_key:
                    current["key"] = m_key.group(1)
                continue
            m = re.match(r"android\.title=String \((.*)\)", line)
            if m and current:
                current["title"] = m.group(1)
                continue
            m = re.match(r"android\.text=String \((.*)\)", line)
            if m and current:
                current["text"] = m.group(1)
        if current:
            notes.append(current)
        if not notes:
            notes.append({"package": "", "title": "", "text": "", "raw": out})
        return notes

    def get_battery(self) -> dict[str, Any]:
        """Return {'level': int, 'status': str, 'raw': str} from dumpsys battery."""
        out = self.shell("dumpsys battery")
        level, status = None, ""
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("level:"):
                try:
                    level = int(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
            elif line.startswith("status:"):
                try:
                    status = _BATTERY_STATUS.get(int(line.split(":", 1)[1].strip()), line)
                except ValueError:
                    status = line
        return {"level": level, "status": status, "raw": out}


_BATTERY_STATUS = {
    1: "unknown", 2: "charging", 3: "discharging",
    4: "not charging", 5: "full",
}


# ---------------------------------------------------------------------------
# Controller — the multi-phone registry (Luke runs 3; Karim starts with 1)
# ---------------------------------------------------------------------------

class PhoneController:
    """Holds up to 3 phones by friendly name; resolves names via devices.json."""

    MAX_PHONES = 3

    def __init__(self, transport: BaseTransport | None = None,
                 config_path: str | Path | None = None):
        self.transport = transport or default_transport()
        self.configs: list[DeviceConfig] = (
            load_devices(config_path) if config_path else []
        )
        self.phones: dict[str, Phone] = {}

    def add_phone(self, identifier: str, name: str | None = None,
                  width: int = 1080, height: int = 2400) -> Phone:
        """Register a phone by friendly name or serial. Max 3 phones."""
        if len(self.phones) >= self.MAX_PHONES and identifier not in self.phones:
            raise AdbError(f"Already at the {self.MAX_PHONES}-phone limit.")
        serial = resolve_device(identifier, self.configs)
        phone = Phone(serial=serial, name=name or identifier,
                      transport=self.transport, width=width, height=height)
        self.phones[phone.name] = phone
        return phone

    def get(self, identifier: str) -> Phone:
        if identifier in self.phones:
            return self.phones[identifier]
        return self.add_phone(identifier)

    def list_devices(self) -> list[dict[str, str]]:
        """Devices actually visible to ADB right now (serial + state)."""
        return self.transport.list_devices()


def list_devices(transport: BaseTransport | None = None) -> list[dict[str, str]]:
    return (transport or default_transport()).list_devices()


def pair_wireless(host: str, pairing_port: int, code: str,
                  connect_port: int | None = None,
                  adb: str = "adb") -> dict:
    """Wireless ADB pairing wizard, step by step (v3c #147).

    The phone shows, on its Wireless debugging → 'Pair device with
    pairing code' screen: an IP, a PAIRING port and a 6-digit code.
    This runs ``adb pair <host>:<pairing-port> <code>`` and then
    ``adb connect <host>:<connect-port>`` (the port on the main
    Wireless debugging screen — when omitted, the pairing port + 1
    is NOT assumed; the caller must give it, or the wizard reports
    'paired, now connect' with the instruction).

    The known 'protocol fault' failure is handled gracefully: one
    retry after `adb kill-server`, then a plain-language explanation
    (fresh code, same Wi-Fi, don't mix the two ports) instead of a
    traceback. Returns {"ok", "steps": [...], "connected": bool,
    "next": str}.
    """
    host = str(host or "").strip()
    code = str(code or "").strip()
    steps = []
    if not host or not code or not pairing_port:
        return {"ok": False, "connected": False, "steps": steps,
                "next": "Need: phone IP, the pairing port from the "
                        "'Pair device with pairing code' screen, and "
                        "the 6-digit code. See wireless_pairing_guide()."}
    if not re.fullmatch(r"\d{6}", code):
        return {"ok": False, "connected": False, "steps": steps,
                "next": "The pairing code must be exactly 6 digits — "
                        "check the phone's pairing screen."}

    def _run(argv):
        try:
            proc = subprocess.run([adb, *argv], capture_output=True,
                                  text=True, timeout=30)
            return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
        except FileNotFoundError:
            return -1, "adb not found — install platform-tools (see WINDOWS_SETUP.md)."
        except subprocess.TimeoutExpired:
            return -1, "adb timed out"

    def _pair_once():
        return _run(["pair", "%s:%s" % (host, pairing_port), code])

    rc, out = _pair_once()
    steps.append({"step": "adb pair %s:%s" % (host, pairing_port),
                  "rc": rc, "output": out.strip()[:300]})
    if rc != 0 and "protocol fault" in out.lower():
        # Known failure: the code screen expired, or the ports were
        # mixed up. One retry after killing the server, then explain.
        _run(["kill-server"])
        rc, out = _pair_once()
        steps.append({"step": "retry after adb kill-server",
                      "rc": rc, "output": out.strip()[:300]})
    if rc != 0:
        hint = PROTOCOL_FAULT_HINT if "protocol fault" in out.lower() \
            else ("Pairing failed: %s" % out.strip()[:300])
        return {"ok": False, "connected": False, "steps": steps,
                "next": hint}
    if connect_port is None:
        return {"ok": True, "connected": False, "steps": steps,
                "next": "Paired. Now connect: adb connect "
                        "<phone-ip>:<connect-port> — the port shown on "
                        "the phone's main Wireless debugging screen — "
                        "then check with: adb devices."}
    rc, out = _run(["connect", "%s:%s" % (host, connect_port)])
    steps.append({"step": "adb connect %s:%s" % (host, connect_port),
                  "rc": rc, "output": out.strip()[:300]})
    if rc != 0 or "connected" not in out.lower():
        return {"ok": False, "connected": False, "steps": steps,
                "next": "Paired, but connect failed (%s). Check the "
                        "connect port on the phone's Wireless debugging "
                        "screen and that both devices share the same "
                        "Wi-Fi." % out.strip()[:200]}
    return {"ok": True, "connected": True, "steps": steps,
            "next": "Wireless ADB connected — %s:%s. Verify with: "
                    "adb devices." % (host, connect_port)}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="zaky_phones.py",
        description="Ramalah phone control — ADB control of up to 3 Android phones.",
    )
    p.add_argument("--device", "-d", default="phone1",
                   help="Friendly name (phone1) or serial. Default: phone1")
    p.add_argument("--config", default="devices.json",
                   help="Path to devices.json (default: devices.json)")
    p.add_argument("--mock", action="store_true",
                   help="Use the mock transport (no phone needed, for testing)")
    p.add_argument("--adb-host", default="127.0.0.1")
    p.add_argument("--adb-port", type=int, default=5037)
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="List ADB-visible devices")
    sub.add_parser("screen-on", help="Turn the screen on")
    sub.add_parser("screen-off", help="Turn the screen off")
    sub.add_parser("unlock", help="Wake + swipe up to dismiss swipe lock screen")
    sub.add_parser("notifications", help="Dump recent notifications")
    sub.add_parser("battery", help="Show battery level/status")

    a = sub.add_parser("open-app", help="Launch an app by package name")
    a.add_argument("package")
    a = sub.add_parser("open-app-name", help="Launch an app by friendly name (whatsapp, telegram, chrome, ...)")
    a.add_argument("name")
    a = sub.add_parser("pair-wireless", help="Wireless ADB pairing wizard (needs the phone's 6-digit pairing code)")
    a.add_argument("host", help="phone IP, e.g. 192.168.1.5")
    a.add_argument("pairing_port", type=int, help="pairing port from the phone's pairing-code screen")
    a.add_argument("code", help="6-digit pairing code from the phone")
    a.add_argument("--connect-port", type=int, default=None, help="connect port from the Wireless debugging screen")
    a = sub.add_parser("pair-guide", help="Print the wireless pairing steps")
    a = sub.add_parser("notify", help="Act on a notification: open <n> | dismiss <n>")
    a.add_argument("action", choices=("open", "dismiss"))
    a.add_argument("index", type=int)
    a = sub.add_parser("tap", help="Tap at x y")
    a.add_argument("x", type=int); a.add_argument("y", type=int)
    a = sub.add_parser("swipe", help="Swipe x1 y1 x2 y2 [duration_ms]")
    a.add_argument("x1", type=int); a.add_argument("y1", type=int)
    a.add_argument("x2", type=int); a.add_argument("y2", type=int)
    a.add_argument("duration_ms", type=int, nargs="?", default=300)
    a = sub.add_parser("type", help="Type text")
    a.add_argument("text")
    a = sub.add_parser("key", help="Send a keyevent code (e.g. 26 power, 3 home, 4 back)")
    a.add_argument("keycode")
    a = sub.add_parser("screenshot", help="Save a PNG screenshot")
    a.add_argument("path")
    a = sub.add_parser("shell", help="Run a raw shell command (safety denylist applies)")
    a.add_argument("cmd")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.mock:
        from mock_adb import MockAdbTransport
        transport: BaseTransport = MockAdbTransport()
        # The mock's devices are named phone1/phone2/... — register them so
        # --device phone1 resolves to the mock serial (MOCK1234567890).
        configs = [DeviceConfig(serial=d.serial, name=d.name, model="Mock Android")
                   for d in transport.devices.values()]
    elif shutil.which("adb"):
        transport = SystemAdbTransport()
        configs = load_devices(args.config) if Path(args.config).exists() else []
    else:
        try:
            transport = PpadbTransport(host=args.adb_host, port=args.adb_port)
        except AdbError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        configs = load_devices(args.config) if Path(args.config).exists() else []

    controller = PhoneController(transport=transport)
    controller.configs = configs

    if args.command == "list":
        try:
            devices = controller.list_devices()
        except Exception as exc:  # noqa: BLE001 — CLI top level, see note below
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if not devices:
            print("No devices attached.")
        for d in devices:
            friendly = next((c.name for c in configs if c.serial == d["serial"]), "")
            print(f"{d['serial']}\t{d['state']}" + (f"\t({friendly})" if friendly else ""))
        return 0

    if args.command == "pair-wireless":
        result = pair_wireless(args.host, args.pairing_port, args.code,
                               connect_port=args.connect_port)
        for s in result["steps"]:
            print(f"[{s['step']}] rc={s['rc']}: {s['output']}")
        print(result["next"])
        return 0 if result["ok"] else 1

    phone = controller.get(args.device)
    cmd = args.command
    try:
        if cmd == "screen-on":
            print(phone.screen_on())
        elif cmd == "screen-off":
            print(phone.screen_off())
        elif cmd == "unlock":
            print(phone.unlock())
        elif cmd == "open-app":
            print(phone.open_app(args.package))
        elif cmd == "open-app-name":
            print(phone.open_app_by_name(args.name))
        elif cmd == "pair-guide":
            for i, step in enumerate(wireless_pairing_guide()["steps"], 1):
                print(f"{i}. {step}")
            print(wireless_pairing_guide()["note"])
        elif cmd == "notify":
            if args.action == "open":
                print(phone.open_notification(args.index))
            else:
                print(phone.dismiss_notification(args.index))
        elif cmd == "tap":
            print(phone.tap(args.x, args.y))
        elif cmd == "swipe":
            print(phone.swipe(args.x1, args.y1, args.x2, args.y2, args.duration_ms))
        elif cmd == "type":
            print(phone.type_text(args.text))
        elif cmd == "key":
            print(phone.keyevent(args.keycode))
        elif cmd == "screenshot":
            path = phone.screenshot(args.path)
            print(f"Saved screenshot to {path}")
        elif cmd == "notifications":
            for n in phone.dump_notifications():
                print(f"[{n.get('package', '')}] {n.get('title', '')} — {n.get('text', '')}")
        elif cmd == "battery":
            b = phone.get_battery()
            print(f"Battery: {b['level']}% ({b['status']})")
        elif cmd == "shell":
            print(phone.shell(args.cmd))
    except Exception as exc:  # noqa: BLE001 — CLI top level: report, don't traceback.
        # Broad catch is deliberate: when this file runs as __main__, the
        # AdbError class imported by mock_adb (as `zaky_phones`) is a
        # different class object from __main__.AdbError, so a narrow
        # `except AdbError` would miss it. All transport errors land here.
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
