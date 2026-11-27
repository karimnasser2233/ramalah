# SAFETY.md — Phone Control Safety Rules

Ramalah controls Karim's Android phone(s) over ADB. ADB is powerful
enough to wipe a phone, so this component has hard limits — enforced in
code (`zaky_phones.py`, `BLOCKED_SHELL_PATTERNS` / `BLOCKED_PACKAGES`),
not just written here.

## What the scripts WILL do

- **List** attached devices (`adb devices` equivalent).
- **Screen on / off** — power keyevent only.
- **Unlock by swipe** — a swipe-up gesture that dismisses a *swipe-only*
  lock screen. If the phone has a PIN / pattern / password / fingerprint,
  Karim enters it himself. Ramalah never stores, asks for, or enters
  lock-screen credentials.
- **Open apps** by package name (`monkey -p <package> ...`).
- **Tap / swipe / type text / send keyevents** — normal UI automation.
- **Screenshot** — save a PNG of the current screen.
- **Read notifications** — `dumpsys notification` (read-only).
- **Read battery** — `dumpsys battery` (read-only).
- **Run a raw shell command** — only if it passes the denylist below.

## What the scripts will NEVER do

| Forbidden action | How it is blocked |
|---|---|
| Factory reset / wipe data | `shell()` refuses any command containing `factory reset`, `wipe data`, `recovery --wipe` |
| Uninstall any app (system apps included) | `shell()` refuses `pm uninstall`; `pm disable-user` also refused |
| Wipe an app's data | `shell()` refuses `pm clear` |
| Delete files destructively | `shell()` refuses `rm -rf /`, `rm -rf /*`, `mkfs`, `dd if=` |
| Bootloader / recovery / fastboot | `shell()` refuses `reboot bootloader`, `reboot recovery`, `fastboot` |
| Root escalation | `shell()` refuses `su` |
| Open banking apps | `open_app()` refuses any package whose name contains `bank`/`banking`, plus any package listed in `BLOCKED_PACKAGES` |
| Touch banking apps in any other way | Same rule: no banking package is ever launched, tapped into, or scripted |
| Store passwords / API keys | No credential is stored anywhere in this component; ADB authorisation uses the phone's own RSA prompt (see WINDOWS_SETUP.md) |

## Rules for adding new commands

1. If a new command can delete, wipe, uninstall, disable, or reset
   anything, do **not** add it. Ask Karim first.
2. If a new app package is needed, check it is not a banking/finance app
   before adding it to any automation. When in doubt, add it to
   `BLOCKED_PACKAGES` in `zaky_phones.py` instead.
3. `type_text()` strips characters outside `[A-Za-z0-9 .,!?@_:/-]` so typed
   text cannot inject shell commands.
4. The raw `shell` command exists for debugging only. Routine automations
   should use the named functions (`tap`, `open_app`, …), never raw shell.

## If something goes wrong

- Unplug the USB cable (or turn off wireless debugging) — that instantly
  cuts Ramalah off from the phone.
- On the phone: Settings → Developer options → **Revoke USB debugging
  authorisations** removes the laptop's access entirely.
- No command in this component runs without the phone being unlocked and
  authorised first; nothing here can bypass the lock screen.
