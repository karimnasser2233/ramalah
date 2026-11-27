"""
mock_adb.py — a fake ADB transport for testing zaky_phones.py with no phone.

Implements the same BaseTransport interface (list_devices / shell /
screencap) with in-memory state, so the whole phone-control module can be
exercised in this Linux VM where there is no adb binary and no phone.

The mock simulates ONE phone by default (Karim's Nothing Phone 1) and can
simulate up to 3, like Luke's desk setup:
    MockAdbTransport()                                  # phone1 only
    MockAdbTransport(devices=["MOCK1", "MOCK2"])        # two phones

Every shell command the module sends is recorded in `calls` so tests can
assert exactly what was sent (e.g. that type_text escaped spaces as %s).
"""

from __future__ import annotations

import base64
import re

from zaky_phones import BaseTransport, PNG_MAGIC

# A minimal valid 1x1 transparent PNG (base64).
_MINIMAL_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sA"
    "AAAASUVORK5CYII="
)


class MockDevice:
    """In-memory state for one fake phone."""

    def __init__(self, serial: str, name: str = ""):
        self.serial = serial
        self.name = name or serial
        self.state = "device"
        self.screen_on = True
        self.battery_level = 87
        self.battery_status = 2  # charging
        self.current_app: str | None = None
        self.last_tap: tuple[int, int] | None = None
        self.last_swipe: tuple[int, int, int, int, int] | None = None
        self.typed_text: list[str] = []
        self.keyevents: list[str] = []
        self.notifications = [
            {"package": "com.whatsapp", "title": "Noura",
             "text": "New unit posted in Units updated"},
            {"package": "com.google.android.gm", "title": "Gmail",
             "text": "Your order has shipped"},
        ]

    def dumpsys_battery(self) -> str:
        return (
            "Current Battery Service state:\n"
            f"  status: {self.battery_status}\n"
            "  health: 2\n"
            "  present: true\n"
            f"  level: {self.battery_level}\n"
            "  scale: 100\n"
            "  voltage: 4200\n"
            "  temperature: 280\n"
            "  technology: Li-ion\n"
        )

    def dumpsys_notification(self) -> str:
        lines = ["Notification service state:"]
        for n in self.notifications:
            lines.append(
                f"  NotificationRecord(pkg={n['package']} user=0 "
                f"id=1 tag=null key=0|{n['package']}|1|null|1000)"
            )
            lines.append(f"    android.title=String ({n['title']})")
            lines.append(f"    android.text=String ({n['text']})")
        return "\n".join(lines) + "\n"

    def dumpsys_power(self) -> str:
        return (
            "Power Manager State:\n"
            f"  mHoldingDisplaySuspendBlocker={'true' if self.screen_on else 'false'}\n"
            "  mHoldingWakeLockSuspendBlocker=false\n"
            "Display Power: state=ON\n" if self.screen_on else
            "Display Power: state=OFF\n"
        )


class MockAdbTransport(BaseTransport):
    """Fake transport: same interface as the real ones, no hardware."""

    name = "mock"

    def __init__(self, devices: list[str] | None = None):
        serials = devices or ["MOCK1234567890"]
        self.devices: dict[str, MockDevice] = {
            s: MockDevice(serial=s, name=f"phone{i + 1}")
            for i, s in enumerate(serials)
        }
        self.calls: list[tuple[str, str]] = []  # (serial, command) log

    # -- BaseTransport interface -------------------------------------------
    def list_devices(self) -> list[dict[str, str]]:
        return [{"serial": d.serial, "state": d.state} for d in self.devices.values()]

    def shell(self, serial: str, cmd: str) -> str:
        device = self._device(serial)
        self.calls.append((serial, cmd))
        return self._handle(device, cmd)

    def screencap(self, serial: str) -> bytes:
        self._device(serial)
        self.calls.append((serial, "screencap -p"))
        return base64.b64decode(_MINIMAL_PNG_B64)

    # -- internals ----------------------------------------------------------
    def _device(self, serial: str) -> MockDevice:
        try:
            return self.devices[serial]
        except KeyError as exc:
            from zaky_phones import AdbError
            raise AdbError(f"Mock: no device with serial {serial!r}") from exc

    def _handle(self, device: MockDevice, cmd: str) -> str:
        cmd = cmd.strip()

        if cmd.startswith("dumpsys battery"):
            return device.dumpsys_battery()
        if cmd.startswith("dumpsys notification"):
            return device.dumpsys_notification()
        if cmd.startswith("dumpsys power"):
            return device.dumpsys_power()

        if cmd.startswith("input keyevent"):
            m = re.search(r"input keyevent (\d+)", cmd)
            code = m.group(1) if m else cmd.split()[-1]
            device.keyevents.append(code)
            if code == "26":  # power button toggles screen
                device.screen_on = not device.screen_on
            return ""
        if cmd.startswith("input tap"):
            _, _, x, y = cmd.split()
            device.last_tap = (int(x), int(y))
            return ""
        if cmd.startswith("input swipe"):
            parts = cmd.split()
            device.last_swipe = tuple(int(p) for p in parts[2:7])  # type: ignore[assignment]
            return ""
        if cmd.startswith("input text"):
            text = cmd[len("input text"):].strip().replace("%s", " ")
            device.typed_text.append(text)
            return ""
        if cmd.startswith("monkey -p"):
            m = re.search(r"monkey -p (\S+)", cmd)
            if m:
                device.current_app = m.group(1)
            return "Events injected: 1"
        if cmd.startswith("screencap"):
            return ""  # binary path goes through screencap(), not shell()
        # Generic shell passthrough: echo back something plausible.
        return f"mock-output: {cmd}"
