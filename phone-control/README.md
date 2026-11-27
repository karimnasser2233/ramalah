# Phone Control — Ramalah component 4 of 7

Control Android phones over ADB from the laptop, Luke-style: screen,
apps, taps, swipes, typing, screenshots, notifications, battery.
Karim starts with **one** phone (Nothing Phone 1); the design supports
**up to 3** phones, like Luke's desk setup.

## Files

| File | What it is |
|---|---|
| `zaky_phones.py` | The module + CLI. Transports, `Phone`, `PhoneController`, safety denylists |
| `mock_adb.py` | Fake ADB transport — same interface, no phone needed |
| `test_phone_control.py` | 17 tests against the mock (plain runner + pytest) |
| `requirements.txt` | `adb-shell`, `pure-python-adb`, `pillow`, `pytest` |
| `devices.example.json` | Example config — copy to `devices.json`, fill in real serials |
| `WINDOWS_SETUP.md` | Install platform-tools, USB debugging, first authorisation, wireless ADB |
| `SAFETY.md` | What the scripts will / will never do |
| `STATUS.md` | Build status, test results, what still needs Karim's laptop + phone |

## Quick start (on Karim's Windows 11 laptop)

```powershell
# 1. One-time setup — see WINDOWS_SETUP.md for the full steps
#    (install platform-tools, enable USB debugging, authorise the laptop)

# 2. Create a venv and install deps
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 3. Copy the config and put in the real serial from `adb devices`
copy devices.example.json devices.json

# 4. Check the phone is visible, then try it
python zaky_phones.py list
python zaky_phones.py --device phone1 battery
python zaky_phones.py --device phone1 screenshot shot.png
```

## CLI reference

```
python zaky_phones.py [--device phone1|serial] [--config devices.json] [--mock] <command>

list                          List ADB-visible devices
screen-on / screen-off        Power key (screen on/off)
unlock                        Wake + swipe up (swipe-only lock screens; no PIN bypass)
open-app <package>            Launch an app, e.g. com.spotify.music
tap <x> <y>                   Tap at coordinates
swipe <x1> <y1> <x2> <y2> [ms]  Swipe gesture
type <text>                   Type text (spaces handled)
key <code>                    Keyevent: 26 power, 3 home, 4 back, 82 menu, 66 enter
screenshot <path>             Save a PNG screenshot
notifications                 Dump recent notifications
battery                       Battery level + status
shell <cmd>                   Raw shell (safety denylist applies)
```

`--mock` runs everything against the fake transport — no phone needed.
Useful for testing and for demos: `python zaky_phones.py --mock list`.

## Python API

```python
from zaky_phones import PhoneController
from mock_adb import MockAdbTransport   # or omit transport for real ADB

ctrl = PhoneController(transport=MockAdbTransport())  # real: PhoneController()
phone = ctrl.get("phone1")          # friendly name from devices.json, or a serial
phone.screen_on()
phone.unlock()
phone.open_app("com.spotify.music")
phone.tap(540, 1200)
phone.type_text("hello world")
phone.screenshot("shot.png")
print(phone.get_battery())          # {'level': 87, 'status': 'charging', ...}
for n in phone.dump_notifications():
    print(n["package"], n["title"], n["text"])
```

## Transports (how the module talks ADB)

1. **System `adb`** (default when `adb` is on PATH) — the recommended route
   on Windows; `platform-tools` provides it.
2. **pure-python-adb** — talks to a running `adb server` on port 5037.
3. **adb-shell** — direct TCP connection for wireless debugging
   (`AdbShellTransport(host, port)`); no adb server needed.
4. **Mock** — `mock_adb.MockAdbTransport`, for tests only.

## 3-phone architecture

`PhoneController` is a registry keyed by friendly name, capped at 3 phones
(`MAX_PHONES = 3`). Each phone is one `Phone` object sharing one transport.

**Adding phone 2 / phone 3:**

1. Plug the new phone in (or pair it over wireless ADB) and run
   `adb devices` to get its serial.
2. Add an entry to `devices.json`:
   ```json
   {"serial": "<new serial>", "name": "phone2", "model": "<model>"}
   ```
3. Use it: `python zaky_phones.py --device phone2 battery`
   or in Python: `ctrl.get("phone2")`.

No code changes are needed — the limit is the registry cap, and the
friendly names (`phone1` / `phone2` / `phone3`) are just config.

Screen size defaults to 1080×2400 (Nothing Phone 1). For a different
phone, pass `width`/`height` when creating the `Phone`
(`PhoneController.add_phone(..., width=..., height=...)`) so the unlock
swipe lands in the right place.

## Testing (no phone needed)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python test_phone_control.py        # plain runner
pytest test_phone_control.py -v     # or pytest
```

## Safety

See `SAFETY.md`. Short version: no factory reset, no uninstalls
(including system apps), no data wipes, no root, no banking apps, no
stored credentials. The denylists are enforced in code.
