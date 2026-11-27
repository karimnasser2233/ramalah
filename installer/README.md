# Ramalah installer — what is built where

Ramalah is fully open source (MIT) and free — every feature, no license
key, no activation, no account, no payment card. There is no license
system anymore: the old `license/` directory was deleted in the v4
rebrand, and nothing in this installer asks for or checks a key.

## The plain truth

**The `.exe` must be built on a Windows machine.** PyInstaller cannot
cross-compile from Linux, and Inno Setup runs on Windows only. Nothing
in this repo produces a Windows `.exe` from the Linux VM — the VM
authors the installer *sources* (this folder), and a real Windows
machine (or the free GitHub Actions `windows-latest` runner, see
`.github/workflows/windows-ci.yml`) compiles them.

## What is built on Windows

1. `installer/build_windows.ps1` — the exact steps, in order:
   venv → `pip install -r installer/requirements.txt` → `npm run build`
   (orb UI) → `pyinstaller installer/ramalah.spec` → bundle portable Node
   → Inno Setup (`installer/ramalah.iss`) → smoke test.
2. Output: `dist/RamalahSetup-4.0.0.exe` (installer) + `dist/Ramalah/` (the
   frozen app, also shipped as a portable ZIP).
3. The installer: wizard pages, license agreement (the MIT license text),
   install location, Start Menu + desktop shortcuts, "launch Ramalah"
   checkbox, uninstaller, registers the scheduled tasks (Brain, Orb,
   Morning Brief, Nightly Review), installs the VC++ redistributable
   silently **if** the file `vc_redist.x64.exe` was placed next to the
   installer (download it free from Microsoft — it is not bundled here).

## What is in the repo (and never in the installer)

- No API keys, no tokens, no passwords — every user brings their own
  free keys via the first-run wizard (`orb-ui/app/wizard/`).
- No license key of any kind — there is nothing to mint, ship, or enter.
- `.env`, `memory.json`, `history.json`, `calls/messages.json` are
  created **only-if-missing** on first run; they are never shipped.
- The updater verifies releases by SHA-256 over HTTPS from GitHub
  Releases; an Ed25519 signature is verified only if a release-signing
  key is present at `updater/public_key.pem` (optional, not required,
  and unrelated to any license).

## Code signing (honest picture, v3 Part B §f)

The first release is **unsigned** — Windows SmartScreen will warn and
the user clicks "More info → Run anyway". The free path to a signed
build is SignPath Foundation (needs the project open source under an
OSI license, in a public GitHub repo, built in GitHub Actions CI, with
a prior release). The download page says the unsigned status plainly.
