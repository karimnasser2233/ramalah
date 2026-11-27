---
name: phone-control
description: >
  Control Karim's Nothing Phone (1) from the laptop: open apps, tap,
  type, read the screen, send WhatsApp messages. Trigger when Karim
  asks Ramalah to do something on the phone ("افتح واتساب", "ابعت رسالة
  لفلان على واتساب", "شوف الإشعارات"). Uses ADB via the phone-control
  component (component 3). Needs the phone paired over USB/Wi-Fi ADB.
version: 0.2.0
status: wired to component 3 — uses phone-control/zaky_phones.py (ADB)
---

# phone-control skill

## Purpose
Let Ramalah operate Karim's Nothing Phone (1) from the laptop — the
"hands" of the system — while the brain (this component) decides what
to do. All control goes through Android Debug Bridge (ADB), a free
developer tool. No cloud service, no paid app, no screen-mirroring
subscription. Full setup + safety rules live in
`~/workspace/zaky/phone-control/` (`WINDOWS_SETUP.md`, `SAFETY.md`).

## When to trigger
- "افتح واتساب وابعت رسالة لـ…" / "open WhatsApp and message …"
- "شوف آخر إشعار" / "what's on my screen?" / "البطارية كام؟"
- "افتح تطبيق …" / "open the … app"
- Do NOT trigger for: phone calls (use the phone-call skill),
  anything needing Karim's fingerprint/face unlock or PIN (can't be
  done remotely — say so), or actions on someone else's phone.

## Inputs the skill needs (ask if missing — never guess)
| Field | Meaning | Example |
|---|---|---|
| `action` | What to do | `open_app` / `tap` / `type` / `send_whatsapp` / `screenshot` / `notifications` / `battery` |
| `app` | App package or friendly name | `com.whatsapp` / "WhatsApp" |
| `target` | Who/what the action is about | contact or chat name |
| `text` | Exact text to type/send (Karim's words, don't rewrite) | "السلام عليكم…" |
| `confirm` | For any SEND: Karim confirmed the exact text (yes/no) | must be `yes` |

**Confirmation is mandatory for sending anything.** Ramalah shows the exact
message + recipient and waits for "تمام / ابعت / yes". Reading the screen,
checking battery/notifications, or opening an app needs no confirmation;
sending does. **Screenshot first, then tap** — never tap blind: take a
screenshot, look at where things are, then tap.

## How it works (real interface — component 3, already built)
Component 3 is `~/workspace/zaky/phone-control/` — `zaky_phones.py`
(module + CLI), `mock_adb.py`, `devices.json` config, 17 tests.

From `~/workspace/zaky/phone-control/` on the laptop (venv active,
`pip install -r requirements.txt` done, phone authorised — see
`WINDOWS_SETUP.md`):

```bash
python zaky_phones.py list                                        # is the phone visible?
python zaky_phones.py --device phone1 battery                     # battery level + status
python zaky_phones.py --device phone1 screenshot shot.png         # PNG of the screen
python zaky_phones.py --device phone1 notifications               # recent notifications
python zaky_phones.py --device phone1 screen-on                   # wake the screen
python zaky_phones.py --device phone1 unlock                      # wake + swipe up (swipe-only locks; NO PIN bypass)
python zaky_phones.py --device phone1 open-app com.whatsapp       # launch an app by package
python zaky_phones.py --device phone1 tap 540 1200                # tap at coordinates
python zaky_phones.py --device phone1 type "exact text here"      # type text (spaces handled)
python zaky_phones.py --device phone1 key 66                      # keyevent (66 = Enter, 4 = Back, 3 = Home)
python zaky_phones.py --device phone1 swipe 540 1800 540 800 300  # swipe gesture
python zaky_phones.py --mock list                                 # test mode, no phone needed
```

- Device is `phone1` = Nothing Phone (1), 1080×2400, configured in
  `devices.json` (copy of `devices.example.json` with the real serial
  from `adb devices`). Up to 3 phones supported (`phone1`–`phone3`).
- Python API (for scripts): `from zaky_phones import PhoneController` —
  `ctrl.get("phone1").screen_on() / .unlock() / .open_app() / .tap() /
  .type_text() / .screenshot() / .get_battery() / .dump_notifications()`.
- **WhatsApp send has no single command** — it is a sequence:
  `open-app com.whatsapp` → `screenshot` (find the chat) → `tap` the chat
  → `tap` the message box → `type "<exact text>"` → `key 66` (send).
  Confirm the exact text + recipient with Karim BEFORE the `key 66`.
- If the phone is not visible (`list` shows nothing): tell Karim to
  check USB / wireless ADB (same Wi-Fi, Wireless debugging on) — see
  `phone-control/WINDOWS_SETUP.md` §5. The first authorisation needs
  his physical tap on the phone ("Allow USB debugging") — Ramalah can
  never enable it by itself.

## Safety rules (enforced in code by component 3 — see SAFETY.md)
- Only Karim's own phone (Nothing Phone 1). Never touch another device.
- Never unlock past a PIN/password/pattern — `unlock` is swipe-only.
- Never read passwords / OTP codes off the screen and never repeat them.
- Never send a message Karim did not approve word-for-word.
- Never delete, uninstall, wipe, or factory-reset anything; no root;
  no banking apps; no stored credentials. Raw `shell` commands go
  through the component's safety denylist.
- Keep the phone on the same Wi-Fi as the laptop for wireless ADB,
  or use USB. No paid remote-access tool.
