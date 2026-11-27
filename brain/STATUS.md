# STATUS.md — Brain (Component 1 of 7)

Built 2026-11-26 in `~/workspace/zaky/brain/`. Nothing outside this
folder was touched.

## What was built
- `hermes-install.ps1` — Windows installer wrapper (official Hermes
  installer + `hermes --version` + `hermes doctor` + next steps).
- `config/config.yaml` — model `gemini-3.8-flash`, provider `gemini`,
  Telegram gateway enabled, memory enabled, skills dir set.
- `memory/MEMORY.md`, `memory/USER.md`, `memory/SOUL.md` — pre-filled
  with Karim's facts (Karim Nasser, Easy Solution, Egyptian Arabic +
  English, Windows 11 laptop, Nothing Phone (1), two daughters,
  computer engineer) and the Ramalah persona.
- `telegram-setup.md` — bilingual (Arabic + English) BotFather → `.env`
  → `hermes gateway setup` → first message. No token values anywhere.
- `skills/phone-call.md` + `skills/phone-control.md` — wired to the
  real component CLIs (calls: `call_agent.py --live` via Phone Link +
  VB-Cable, verbatim scripts in `calls/call-flow.md`; phone-control:
  `zaky_phones.py` ADB CLI). First drafted as stubs, rewritten
  2026-11-26 after reading the actual component files. Plus `skills/README.md`.
- `.env.example` (placeholders only), `.gitignore`, `README.md`, this file.
- No password or API key was written into any file. No account or key
  was created. No money involved anywhere.

## What was verified in this VM (Linux, 2026-11-26)
| Check | Method | Result |
|---|---|---|
| Hermes install URL + command | Official Hermes installation guide fetched and read (hermes-agent.nousresearch.com, docs/getting-started/installation) | ✅ The official Windows PowerShell one-liner (the `install.ps1` on the Hermes site — see `$InstallUrl` in `hermes-install.ps1`) is current; Desktop alternative (Store / `.appinstaller`, Win 11 22H2+) confirmed; installer bootstraps uv + Python 3.14 + Node.js + tools; home `%LOCALAPPDATA%\hermes`; post-install commands `hermes model` / `hermes gateway setup` / `hermes doctor` confirmed |
| Gemini free-tier model | Google official pricing page fetched and read (ai.google.dev, Gemini API pricing, crawled 2026-11-26) | ✅ **`gemini-3.8-flash` is Free Tier "Free of charge"** (input/output/caching), "engineered for … autonomous agents"; `gemini-3.6-flash` also free; Gemini 4 Carbon/Argon are paid-only. `gemini-2.0-flash` is retired (June 2026, third-party confirmation) — config does NOT use it. Fallback `gemini-3.5-flash-lite` also free tier |
| Hermes Gemini provider shape | Hermes Gemini docs (via search): native provider `gemini`, base URL `https://generativelanguage.googleapis.com/v1beta`, key env `GOOGLE_API_KEY`/`GEMINI_API_KEY`, native model IDs, no `google/` prefix; config at `~/.hermes/config.yaml` | ✅ Reflected in `config/config.yaml` + `.env.example` |
| Skills match real components | Read `calls/call_agent.py` (argparse + header), `calls/call-flow.md`, `phone-control/README.md` + `WINDOWS_SETUP.md` | ✅ Skills rewritten 2026-11-26 against the real CLIs: calls = `call_agent.py --live` (Phone Link + VB-Cable, brain via `ZAKY_BRAIN_MODULE`, mock fallback, `--simulate` test path, logs in `calls/logs/`); phone-control = `zaky_phones.py` (`list/screen-on/unlock/open-app/tap/type/key/screenshot/notifications/battery`, `phone1` = Nothing Phone 1, `--mock` test mode). No `call.ps1` / `phone-control.ps1` wrapper exists — the skills call the real scripts directly |
| YAML parses | `python3 -c "yaml.safe_load(...)"` on config + both skills' frontmatter blocks | ✅ (see validation run below) |
| No secrets in any file | `grep -r` for `AIza`, real bot-token values, password values | ✅ Only `PASTE_YOUR_...` placeholders; no real keys |
| PowerShell balance check | Python check of `hermes-install.ps1`: balanced `()`, `{}`, `[]`, quotes; `#Requires`, `$ErrorActionPreference` present | ✅ Passed (mechanical only — see limitation) |
| File inventory | `find ~/workspace/zaky/brain -type f` | ✅ 13 files, all inside `brain/` |

### Validation commands run (copy-pasteable)
```bash
python3 -c "import yaml; yaml.safe_load(open('/home/hatch/workspace/zaky/brain/config/config.yaml')); print('config.yaml OK')"
python3 - <<'EOF'
import re, yaml
for f in ['skills/phone-call.md','skills/phone-control.md']:
    t=open('/home/hatch/workspace/zaky/brain/'+f).read()
    fm=re.match(r'---\n(.*?)\n---\n', t, re.S).group(1)
    d=yaml.safe_load(fm); print(f, 'frontmatter OK:', d['name'], d['status'][:20])
EOF
grep -rInE 'AIza|TELEGRAM_BOT_TOKEN=[0-9]|GOOGLE_API_KEY=AIza' ~/workspace/zaky/brain/ || echo "no real secrets"
find ~/workspace/zaky/brain -type f | sort
```

## What was NOT verifiable in this VM (needs Karim's laptop)
- **PowerShell execution.** No `pwsh`/`powershell` exists in this Linux
  VM (`which pwsh powershell` → nothing). The script got a mechanical
  balance check only. First real run must be on the laptop; if PowerShell
  reports a syntax error, paste the exact error back — it is a one-line fix.
- **The installer itself**, `hermes --version`,
  `hermes doctor`, `hermes model`, `hermes gateway setup` — all
  Windows-only; must run on the laptop. (Also note: this VM's tooling
  refuses to fetch the install script URL directly — that is a sandbox
  fetch limitation, not a problem with the URL; the script builds the URL
  at run time on the laptop, and the docs page itself was verified live.)
- **Exact Hermes memory/skills paths on Windows.** Docs confirm the home
  is `%LOCALAPPDATA%\hermes` and the config is `config.yaml` there; the
  README tells Karim to copy memory/skills under it and to use the path
  `hermes doctor` reports if it differs. The `memory:` / `skills:` key
  names in `config.yaml` follow the documented layout, but Hermes'
  schema evolves — run `hermes config check` on the laptop and let the
  wizard rewrite any block it flags, keeping the model + token values.
- **Telegram bot creation** — Karim's step in Telegram (@BotFather).
- **Gemini key** — Karim creates it at Google AI Studio and pastes it
  into `%LOCALAPPDATA%\hermes\.env` himself.

## Exactly what still needs Karim (laptop, in order)
1. Run `.\hermes-install.ps1` in PowerShell; confirm `hermes --version` prints.
2. Create a Gemini API key at Google AI Studio (free tier, **no billing**),
   paste it as `GOOGLE_API_KEY` in `%LOCALAPPDATA%\hermes\.env`.
3. Copy `config\config.yaml` → `%LOCALAPPDATA%\hermes\config.yaml`;
   run `hermes config check` + `hermes doctor`, fix anything flagged.
4. Copy `memory\*.md` and `skills\` into the Hermes home as in README.md.
5. Follow `telegram-setup.md` (BotFather bot → token → user ID → gateway).
6. Run `hermes`, say hello in Arabic; if it answers, the brain is live.
7. Tell the coordinator the result — the skills are wired to the real
   component 2/3 CLIs; the remaining integration piece is the
   Hermes→call_agent brain bridge (`ZAKY_BRAIN_MODULE`), which is
   coordinator scope, plus the laptop runs above.
