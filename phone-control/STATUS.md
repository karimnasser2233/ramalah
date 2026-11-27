# STATUS — Phone Control (Ramalah component 4 of 7)

**Built:** 26 Nov 2026, in `~/workspace/zaky/phone-control/`
**State:** Complete and mock-tested. **Not live-tested against a real phone**
— there is no `adb` binary and no phone in this Linux VM, so all tests
run against the mock transport. Real-hardware verification still needs
Karim's laptop + Nothing Phone 1 (see "Still needs Karim" below).

## What was built

- `zaky_phones.py` — module + CLI. Three real transports (system `adb`,
  pure-python-adb, adb-shell for wireless TCP) plus the mock. Functions:
  `list_devices`, `screen_on`/`screen_off`, `unlock` (swipe only),
  `open_app`, `tap`, `swipe`, `type_text`, `keyevent`, `screenshot` (PNG
  validated), `dump_notifications`, `get_battery`, `shell` (denylist
  enforced). `PhoneController` registry capped at 3 phones; `devices.json`
  maps serial → friendly name (`phone1`/`phone2`/`phone3`).
- `mock_adb.py` — fake ADB transport with the same interface, in-memory
  phone state (screen, battery 87%, 2 notifications, tap/swipe/text log),
  valid 1×1 PNG screenshots.
- `test_phone_control.py` — 17 tests, runnable as `python
  test_phone_control.py` (plain PASS/FAIL runner) or `pytest`.
- `requirements.txt` — `adb-shell`, `pure-python-adb`, `pillow`, `pytest`.
- `devices.example.json` — example config, placeholder serials only.
- `WINDOWS_SETUP.md` — platform-tools install (official Google link),
  Developer Options → USB debugging path for Nothing Phone / stock
  Android, RSA authorisation prompt, wireless ADB pairing (Android 11+).
- `SAFETY.md` — what the scripts will / will never do (no factory reset,
  no uninstalls incl. system apps, no data wipes, no root, no banking apps,
  no stored credentials). Denylists enforced in code.
- `README.md` — CLI reference, Python API, transports, 3-phone architecture.
- `.venv/` — Python 3.12 venv with the requirements installed (70 MB).

## Test commands and results (this VM)

```bash
cd ~/workspace/zaky/phone-control
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt     # exit 0
.venv/bin/python test_phone_control.py
.venv/bin/python -m pytest test_phone_control.py -q
```

Plain runner output (final run):

```
phone-control mock test suite
========================================
PASS  list_devices
PASS  multi_device_list
PASS  screen_off_and_on
PASS  unlock_swipes_up
PASS  open_app
PASS  open_app_blocks_banking
PASS  tap_and_swipe
PASS  type_text_escapes_spaces
PASS  keyevent
PASS  screenshot_is_valid_png
PASS  dump_notifications
PASS  get_battery
PASS  shell_blocklist
PASS  shell_allows_safe_command
PASS  controller_max_three_phones
PASS  config_load_and_resolve
PASS  unknown_serial_raises
========================================
17 passed, 0 failed, 17 total
```

pytest: `17 passed in 0.03s` (also 17/17).

CLI smoke test against the mock — all behaved as expected:

```
$ python zaky_phones.py --mock list
MOCK1234567890	device	(phone1)
$ python zaky_phones.py --mock --device phone1 battery
Battery: 87% (charging)
$ python zaky_phones.py --mock --device phone1 notifications
[com.whatsapp] Noura — New unit posted in Units updated
[com.google.android.gm] Gmail — Your order has shipped
$ python zaky_phones.py --mock --device phone1 screenshot /tmp/mock-shot.png
Saved screenshot to /tmp/mock-shot.png        # verified: PNG image data, 1 x 1
$ python zaky_phones.py --mock --device phone1 open-app com.example.bankapp
ERROR: Refused to open 'com.example.bankapp': looks like a banking app. ... (exit 1)
$ python zaky_phones.py --mock --device phone1 shell "pm uninstall com.foo"
ERROR: Refused dangerous shell command (matches 'pm uninstall'): ... (exit 1)
```

Without adb / without a server, `python zaky_phones.py list` fails
cleanly (exit 1, one-line error, no traceback):
`ERROR: Cannot reach the adb server on 127.0.0.1:5037. Is adb running?
Start it with 'adb start-server'.`

## Bugs found by testing (fixed)

1. `screen_on()` sent `input keyevent 26` blindly — keyevent 26 *toggles*,
   so it could turn the screen off. Now checks `is_screen_on()` first.
2. Mock parsed the keyevent code as the last token of the command, which
   broke on chained commands. Now regex-parses `input keyevent (\d+)`.
3. CLI `--device phone1` didn't resolve against the mock transport (mock
   serial is `MOCK1234567890`). Mock mode now registers its devices as
   `phone1`/`phone2`/… in the config, so friendly names work.
4. Transport errors raised as a *different* `AdbError` class object when
   the file runs as `__main__` (dual-module import), escaping the narrow
   `except AdbError`. CLI now catches broadly at the top level and prints
   a one-line `ERROR:`; ppadb connection failures are translated to
   `AdbError` with a "start adb server" hint.

## Still needs Karim's laptop + phone

1. **Install platform-tools on the Windows 11 laptop** — download from
   https://developer.android.com/tools/adb, extract to
   `C:\platform-tools`, add to PATH (full steps in `WINDOWS_SETUP.md`).
2. **Enable Developer Options → USB debugging** on the Nothing Phone 1
   (Settings → About phone → tap Build number 7×, then Settings →
   System → Developer options → USB debugging).
3. **First connect + authorise:** plug in USB, run `adb devices`, accept
   the "Allow USB debugging?" prompt on the phone (tick "Always allow"),
   confirm the device shows as `device`.
4. **Configure:** copy `devices.example.json` to `devices.json`, replace
   the placeholder serial with the real one from `adb devices`.
5. **Verify live:** `python zaky_phones.py list`,
   `python zaky_phones.py --device phone1 battery`,
   `python zaky_phones.py --device phone1 screenshot shot.png`.
   (Optional: wireless ADB pairing — steps in `WINDOWS_SETUP.md` §5.)
6. No payments, no passwords, no API keys anywhere in this component —
   nothing to set up on that front.

## Known limitations

- `unlock()` only dismisses a swipe-only lock screen. A PIN/pattern/
  password must be entered by Karim — by design, never automated.
- `dump_notifications()` parses `dumpsys notification` best-effort; the
  format varies by Android version, so on the real phone the first live
  run should be eyeballed against the phone's notification shade.
- `is_screen_on()` relies on `dumpsys power` fields that vary by Android
  version; same live-check caveat.
- `AdbShellTransport` (wireless TCP) is implemented but untested against
  real hardware — it needs the wireless pairing in step 5 above.
