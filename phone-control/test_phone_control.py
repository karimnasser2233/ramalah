"""
test_phone_control.py — tests for zaky_phones.py against the mock transport.

Run either way (no phone, no adb binary needed):
    python test_phone_control.py        # plain runner, prints PASS/FAIL
    pytest test_phone_control.py -v     # pytest runner

Every test uses MockAdbTransport, so the suite is safe to run anywhere.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from zaky_phones import (  # noqa: E402
    AdbError,
    BlockedAppError,
    BlockedCommandError,
    Phone,
    PhoneController,
    load_devices,
    resolve_device,
)
from mock_adb import MockAdbTransport  # noqa: E402

MOCK_SERIAL = "MOCK1234567890"


def make_phone(**kwargs) -> tuple[Phone, MockAdbTransport]:
    transport = MockAdbTransport()
    phone = Phone(serial=MOCK_SERIAL, name="phone1", transport=transport, **kwargs)
    return phone, transport


# ---------------------------------------------------------------------------
# Tests (each is also a pytest test function)
# ---------------------------------------------------------------------------

def test_list_devices():
    t = MockAdbTransport()
    devices = t.list_devices()
    assert len(devices) == 1
    assert devices[0]["serial"] == MOCK_SERIAL
    assert devices[0]["state"] == "device"


def test_multi_device_list():
    t = MockAdbTransport(devices=["MOCK1", "MOCK2", "MOCK3"])
    assert len(t.list_devices()) == 3
    assert [d["serial"] for d in t.list_devices()] == ["MOCK1", "MOCK2", "MOCK3"]


def test_screen_off_and_on():
    phone, _ = make_phone()
    assert phone.is_screen_on() is True
    phone.screen_off()
    assert phone.is_screen_on() is False
    phone.screen_on()
    assert phone.is_screen_on() is True


def test_unlock_swipes_up():
    phone, transport = make_phone()
    phone.screen_off()
    phone.unlock()
    assert phone.is_screen_on() is True
    swipes = [c for _, c in transport.calls if c.startswith("input swipe")]
    assert len(swipes) == 1
    # swipe goes upward: start y > end y
    parts = swipes[0].split()
    assert int(parts[3]) > int(parts[5])


def test_open_app():
    phone, transport = make_phone()
    phone.open_app("com.spotify.music")
    assert transport.devices[MOCK_SERIAL].current_app == "com.spotify.music"
    assert any("monkey -p com.spotify.music" in c for _, c in transport.calls)


def test_open_app_blocks_banking():
    phone, _ = make_phone()
    for pkg in ("com.example.bankapp", "com.mybank.mobile", "com.chase.bank"):
        try:
            phone.open_app(pkg)
        except BlockedAppError:
            pass
        else:
            raise AssertionError(f"open_app({pkg!r}) should have been blocked")


def test_tap_and_swipe():
    phone, transport = make_phone()
    phone.tap(540, 1200)
    assert transport.devices[MOCK_SERIAL].last_tap == (540, 1200)
    phone.swipe(540, 1800, 540, 800, 300)
    assert transport.devices[MOCK_SERIAL].last_swipe == (540, 1800, 540, 800, 300)


def test_type_text_escapes_spaces():
    phone, transport = make_phone()
    phone.type_text("hello world")
    assert transport.devices[MOCK_SERIAL].typed_text == ["hello world"]
    assert any("input text hello%sworld" in c for _, c in transport.calls)


def test_keyevent():
    phone, transport = make_phone()
    phone.keyevent(3)  # HOME
    assert transport.devices[MOCK_SERIAL].keyevents == ["3"]


def test_screenshot_is_valid_png():
    phone, _ = make_phone()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "shot.png"
        saved = phone.screenshot(path)
        data = saved.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(data) > 0


def test_dump_notifications():
    phone, _ = make_phone()
    notes = phone.dump_notifications()
    assert len(notes) == 2
    assert notes[0]["package"] == "com.whatsapp"
    assert notes[0]["title"] == "Noura"
    assert "Units updated" in notes[0]["text"]


def test_get_battery():
    phone, _ = make_phone()
    battery = phone.get_battery()
    assert battery["level"] == 87
    assert battery["status"] == "charging"


def test_shell_blocklist():
    phone, _ = make_phone()
    for bad in (
        "pm uninstall com.example.app",
        "recovery --wipe_data",
        "rm -rf /",
        "svc power shutdown; factory reset",
        "pm clear com.whatsapp",
    ):
        try:
            phone.shell(bad)
        except BlockedCommandError:
            pass
        else:
            raise AssertionError(f"shell({bad!r}) should have been blocked")


def test_shell_allows_safe_command():
    phone, _ = make_phone()
    out = phone.shell("dumpsys battery")
    assert "level: 87" in out


def test_controller_max_three_phones():
    controller = PhoneController(transport=MockAdbTransport(
        devices=["MOCK1", "MOCK2", "MOCK3"]))
    controller.add_phone("MOCK1", name="phone1")
    controller.add_phone("MOCK2", name="phone2")
    controller.add_phone("MOCK3", name="phone3")
    assert len(controller.phones) == 3
    try:
        controller.add_phone("MOCK4", name="phone4")
    except AdbError:
        pass
    else:
        raise AssertionError("4th phone should have been refused")


def test_config_load_and_resolve(tmp_path=None):
    cfg_path = Path(tempfile.mkdtemp()) / "devices.json"
    cfg_path.write_text(json.dumps({
        "devices": [
            {"serial": "ABC123", "name": "phone1", "model": "Nothing Phone (1)"},
            {"serial": "DEF456", "name": "phone2"},
        ]
    }), encoding="utf-8")
    configs = load_devices(cfg_path)
    assert len(configs) == 2
    assert resolve_device("phone1", configs) == "ABC123"
    assert resolve_device("phone2", configs) == "DEF456"
    # Unknown identifier passes through as a raw serial.
    assert resolve_device("XYZ999", configs) == "XYZ999"
    # Missing file -> empty list, no crash.
    assert load_devices(Path(tempfile.mkdtemp()) / "nope.json") == []


def test_unknown_serial_raises():
    phone = Phone(serial="NOT_A_DEVICE", name="ghost",
                  transport=MockAdbTransport())
    try:
        phone.get_battery()
    except AdbError:
        pass
    else:
        raise AssertionError("Unknown serial should raise AdbError")


# ---------------------------------------------------------------------------
# Plain runner: `python test_phone_control.py`
# ---------------------------------------------------------------------------

TESTS = [
    ("list_devices", test_list_devices),
    ("multi_device_list", test_multi_device_list),
    ("screen_off_and_on", test_screen_off_and_on),
    ("unlock_swipes_up", test_unlock_swipes_up),
    ("open_app", test_open_app),
    ("open_app_blocks_banking", test_open_app_blocks_banking),
    ("tap_and_swipe", test_tap_and_swipe),
    ("type_text_escapes_spaces", test_type_text_escapes_spaces),
    ("keyevent", test_keyevent),
    ("screenshot_is_valid_png", test_screenshot_is_valid_png),
    ("dump_notifications", test_dump_notifications),
    ("get_battery", test_get_battery),
    ("shell_blocklist", test_shell_blocklist),
    ("shell_allows_safe_command", test_shell_allows_safe_command),
    ("controller_max_three_phones", test_controller_max_three_phones),
    ("config_load_and_resolve", test_config_load_and_resolve),
    ("unknown_serial_raises", test_unknown_serial_raises),
]


def main() -> int:
    passed, failed = 0, 0
    print("phone-control mock test suite")
    print("=" * 40)
    for name, fn in TESTS:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 — report, don't crash the suite
            failed += 1
            print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
        else:
            passed += 1
            print(f"PASS  {name}")
    print("=" * 40)
    print(f"{passed} passed, {failed} failed, {len(TESTS)} total")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
