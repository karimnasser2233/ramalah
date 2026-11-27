# skills/ — starter Hermes skills for Ramalah

Copy this whole folder to the Hermes skills directory on the laptop
(`%LOCALAPPDATA%\hermes\skills\`, see `config/config.yaml`) so Hermes
loads them. Hermes reads the `---` frontmatter (name, description,
trigger) and the Markdown body (instructions).

## Skills in this folder

| Skill | File | Status | Hands off to |
|---|---|---|---|
| `phone-call` | `phone-call.md` | **Wired** — real interface, tested path exists | Component 2: `~/workspace/zaky/calls/` (`call_agent.py --live`) |
| `phone-control` | `phone-control.md` | **Wired** — real interface, 17 tests in component 3 | Component 3: `~/workspace/zaky/phone-control/` (`zaky_phones.py`) |

Both skills call components that already exist. They were first written
as stubs (components assumed missing); on 2026-11-26 they were rewritten
against the real files. If a component's CLI changes, update the skill
file here to match — the skill is the contract, the component is the truth.

## Interface each skill uses

### phone-call → component 2 (calls)
- **Dial:** Microsoft Phone Link on the laptop (or phone-control taps).
  `call_agent.py` never dials itself.
- **Talk:** `python call_agent.py --live --lang ar --caller-name "<name>"`
  from `~/workspace/zaky/calls/` (venv + free VB-Cable; audio on
  "CABLE Output" in / "CABLE Input" out). Behaviour + verbatim scripts:
  `calls/call-flow.md`. Logs (text only) in `calls/logs/`.
- **Brain plug:** `RAMALAH_BRAIN_MODULE=<module with respond(text, state)
  -> str>` — until that Hermes bridge module exists, the built-in mock
  brain answers from the call-flow scripts.
- **Test without hardware:** `call_agent.py --simulate --caller-lines
  <script.txt> --out-wav replies.wav`.
- Mandatory: Karim confirms name + number + purpose/message before any dial.

### phone-control → component 3 (phone-control)
- **CLI:** `python zaky_phones.py --device phone1 <command>` from
  `~/workspace/zaky/phone-control/` (venv + `pip install -r
  requirements.txt`; phone authorised per `WINDOWS_SETUP.md`).
- Commands: `list`, `screen-on/off`, `unlock` (swipe-only, no PIN
  bypass), `open-app <package>`, `tap <x> <y>`, `swipe …`, `type
  <text>`, `key <code>`, `screenshot <path>`, `notifications`, `battery`.
- **WhatsApp send** is a sequence (no single command): open
  `com.whatsapp` → screenshot → tap chat → tap box → type exact text →
  `key 66`. Confirm exact text + recipient with Karim first.
- **Test without hardware:** add `--mock` (fake ADB transport).
- Mandatory: screenshot before tapping; Karim confirms exact text +
  recipient before anything is sent; ADB pairing needs his physical tap.

## Adding a real skill later
1. Copy one of these files as a template; keep the frontmatter fields.
2. Give it a short `name` (lowercase, dashes) and a one-line `description`
   that says WHEN it triggers — Hermes uses that line to pick the skill.
3. Write the body as steps + safety rules, not prose. State what to ask
   for, what never to guess, and what to do when the tool is missing.
4. Never put a secret, a password, or a real phone number in a skill file.
