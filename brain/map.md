# Brain map — where every fact lives (v3 #4)

The brain loads this file at start. It is the single index of every
memory, lessons and agent file and what lives in it.

## HARD RULE — never invent a fact

**If a fact is not in a mapped file below (or in the live conversation
itself), say "not stored" instead of inventing it.** Never guess a
price, a number, a date, a commitment, a phone number or a wallet
address. An honest "not stored" is always better than a confident
invention. This rule is also in the brain system prompt
(`calls/zaky_brain.py`, `_SYSTEM`).

## Memory — what Karim told Ramalah

| File | What lives in it |
|---|---|
| `brain/memory.json` | Long-term facts about Karim: `{"facts": [{"text", "added", "source"}]}`. Loaded into the system prompt every turn (up to 15 most recent). Written by `remember_fact`, read by `recall_facts`. |
| `brain/memory/MEMORY.md` | Long-term memory starter (Hermes location on the laptop). The curated human-readable memory; Hermes adds to it as it learns. |
| `brain/memory/SOUL.md` | Ramalah's persona and tone. |
| `brain/memory/USER.md` | Who Karim is, what to call him, what he cares about. |
| `brain/history.json` | Last 30 orb-chat exchanges (`{"user", "zaky", "at"}`), persisted by `brain/zaky_brain_server.py` so the orb remembers the chat across restarts. |
| `calls/messages.json` | Call/message history for the calls surface. |
| `brain/greeting.json` | The greeting line Ramalah uses on first contact. |

## Lessons — what Ramalah learned from its own mistakes

| File | What lives in it |
|---|---|
| `brain/lessons.json` | Lessons from the nightly review (up to 10 texts). Loaded into the system prompt every turn. Written by `brain/nightly_review.py` (03:00). **Note: this file does not exist yet in the dev tree — until the nightly review writes it, there are no stored lessons.** |
| `brain/proposals/log.json` | Self-upgrade proposals: what the loop proposed, applied, skipped and why. |
| `brain/proposals/config.json` | Self-upgrade loop on/off switch. |

## Team — the four agents

| File | What lives in it |
|---|---|
| `brain/team.py` | Delegation code (loads an agent JSON, runs it through the brain with only its tools allowed). |
| `brain/agents/scout.json` | Scout — researcher: web search, file reads. Tools: `web_search, read_file, get_time, get_weather`. |
| `brain/agents/tom.json` | Tom — developer: code, commands, laptop GUI. Tools: `read_file, write_file, run_command, gui_* , open_program`. |
| `brain/agents/eva.json` | Eva — content: posts, scripts, drafts (teaser rule, sizes by weight). Tools: `write_file, read_file, get_time`. |
| `brain/agents/sarah.json` | Sarah — support: messages, call summaries, memory. Tools: `remember_fact, recall_facts, phone_battery, phone_screenshot, read_file, get_time`. |
| `brain/team/log.json` | Delegation log (last 50: time, agent, task, result summary). |
| `brain/roster.json` | Team roster with per-agent models (Sherif/Mazen/Mo'men/Ahmed + Scout/Verifier/Scheduler/Translator). Read by `brain/routing.py`. **Naming note: team.py uses short ids (scout/tom/eva/sarah); the roster uses the display names Karim knows — the mapping is not settled in code, see the Batch A report.** |

## Brain configuration — models, tools, routing, quotas

| File | What lives in it |
|---|---|
| `brain/providers.json` | Universal provider registry (18 providers): base URLs, adapters, free-tier model IDs, key shapes, daily budgets. Verified 27 Nov 2026. Never contains real keys. |
| `brain/model.json` | Primary model + fallback chain: Gemini flash-lite → Groq gpt-oss-120b → Cloudflare → OpenRouter :free → Ollama local. |
| `brain/tools.json` | Shared machine-readable tool list (name + Arabic/English descriptions + purpose + triggers). The dashboard renders its Tools section from it. |
| `brain/tool_defs/` | Extra tool definitions (one JSON array per file). Merged with `tools.json` by the server — new tools are picked up with no server change. See `brain/tool_defs/README.md`. |
| `brain/tools_impl/` | Tool implementations: `brain/tools_impl/<name>.py` exposing `run(args, ctx)`. See `brain/tools_impl/README.md`. |
| `brain/routing.py` | Confidence gate (0.8), advisor moments, per-tool/per-agent model assignment, top-3 tool router. |
| `brain/usage_log.py` + `brain/usage.json` | Every provider call logged in daily buckets; per-provider budgets; quota gates (soft 80%, hard 100%). `get_usage_summary()` feeds the dashboard. |
| `brain/semantic_cache.py` + `brain/semantic_cache.db` | SQLite cache of verified answers (Ollama embeddings when available, local hash fallback otherwise). |
| `brain/model_radar.py` + `brain/model_radar_report.json` | Weekly live model-list check (OpenRouter :free + Groq docs) vs pinned IDs; retired/new models reported for the Nightly Review. |
| `brain/channels.json` | Messaging/voice CHANNELS (WhatsApp Business, ElevenLabs, Twilio) — NOT models, never in the LLM chain. Twilio is PAID and unused. |
| `brain/config/config.yaml` | Hermes Agent configuration (copy to `%LOCALAPPDATA%\hermes\config.yaml` on the laptop). Default model gemini-3.5-flash-lite (tested live 26 Nov 2026). |
| `brain/skills/` | Hermes skills (Markdown): `phone-call.md`, `phone-control.md`, `browser-automation.md` + README. |
| `brain/zaky_brain_server.py` | Brain HTTP server (127.0.0.1:8000): `/chat`, `/tools`, `/tool`, `/health`. Loads the merged tool registry. |
| `brain/zaky_notify.py` | Telegram notifications to Karim. |

## Calls / phone / voice — what lives where

| File | What lives in it |
|---|---|
| `calls/zaky_brain.py` | The real brain: provider chain, tool calling, memory, lessons, team delegation. |
| `calls/zaky_receptionist.py` | Call receptionist (answers for Karim, screens callers). |
| `calls/call_agent.py` | Live call agent (Phone Link + VB-Cable audio). |
| `calls/audio-routing.md` | Audio routing notes (VB-Cable / second cable / echo). |
| `calls/call-flow.md` | Call flow documentation. |
| `calls/phone-link-setup.md` | Phone Link pairing setup. |
| `calls/twilio-fallback.md` | Why Twilio is NOT used (no Egyptian numbers, card after trial). |
| `calls/SECOND_CABLE.md` | Second virtual cable plan (echo fix). |
| `calls/STATUS.md` | Calls surface status. |
| `calls/tests/` | Stubbed brain/call tests (no real keys, no real network). |

## Files that exist only in the staging tree (`jarvis-setup-all/`)

These are in the zip tree but not (yet) in the dev tree; the map
covers them so the brain does not claim they do not exist.

| File | What lives in it |
|---|---|
| `brain/nightly_review.py` | 03:00 nightly review: writes lessons, proposals. |
| `brain/self_upgrade.py` | Self-upgrade loop (propose → test → snapshot → apply). |
| `brain/backup.py` | Whole-state backup/export. |
| `brain/baseline.py`, `brain/diagnosis.py`, `brain/doctor.py` | Diagnostics / health probes. |
| `brain/migrate.py`, `brain/privacy.py`, `brain/supervisor.py` | Migration, privacy, process supervision. |
| `brain/zaky_files.py` | Older `write_file` implementation (superseded by the inline version in `calls/zaky_brain.py`). |
| `brain/files.log` | Brain file-operation log. |
| `brain/self_upgrade.json` | Self-upgrade loop state. |
| `README-SETUP.md` | Setup-tree readme (Arabic), incl. the fallback-chain description. |

## What is NOT stored anywhere (do not invent these)

- No API keys, tokens or passwords are stored in any mapped file.
  Keys live ONLY in `%LOCALAPPDATA%\hermes\.env` / `brain\.env` on
  the laptop (never in the repo, never in the zip).
- No wallet addresses, seed phrases or payment details.
- No prices, commitments or decisions except the ones written in
  `brain/memory.json` / `brain/memory/MEMORY.md` / the conversation
  itself. If it is not there, the answer is "not stored".
