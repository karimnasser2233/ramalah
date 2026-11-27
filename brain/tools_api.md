# Ramalah tool layer — Agent Tools API architecture (design doc, #161)

Source of the design: xAI's **Agent Tools API** (week of 21 Nov 2026,
Responses API): one declared tool surface, the model deciding when
to call each capability across parallel multi-turn loops,
server-side execution where possible, an MCP bridge for third-party
tools. Ramalah copies the **architecture**, not the provider: no xAI
API, no account, no payment. The execution runs on Ramalah's free
providers (Gemini/Groq function calling) with free tools.

## The shape (implemented in brain/tool_orchestrator.py)

```
user question
  -> run_loop()                        # ONE orchestration loop
  -> pick_tool() / brain function call # the model decides the tool
  -> execute(tool, args)               # server-side (local) execution
  -> result fed back to the model      # multi-turn, up to 8 turns
  -> "FINAL:" answer                   # or the last tool result
```

`pick_tool()` is the deterministic keyword fallback; the brain's
own function-calling replaces it as soon as the brain prompt
includes the surface (see "Wiring into the brain" below). The loop
never exceeds `MAX_TURNS = 8`; a failed tool returns an error
result, never a crash; every turn is logged in the returned dict.

## Tool mapping (xAI -> Ramalah free equivalent)

| xAI tool (paid) | Ramalah equivalent | Cost | Notes |
|---|---|---|---|
| `web_search` — $5/1,000 calls | existing brain `web_search` (free web search); stdlib DuckDuckGo-lite fallback in the orchestrator | $0 | Top-5 results, same shape |
| `x_search` — $5/1,000 posts, $10/1,000 profiles | `brain/x_trends.py` — X trends/topics via web search | $0 | Weaker than real-time X data (see x-trends.md); closes part of the gap for free. The paid tool is NOT used. |
| `code_execution` / `code_interpreter` — $5/1,000 calls | local sandboxed `python -c` | $0 | Denylist blocks os/sys/subprocess/network/file writes; 10 s timeout; runs in the jarvis tree only |
| `file_search` / `collections_search` — $2.50/1,000 calls | local file search over the jarvis tree | $0 | No vector store; plain text search, capped at 30 hits |
| `mcp` — token-based only | remote-MCP client stub (JSON-RPC 2.0 `tools/call` over HTTP POST) | $0 | Single-call stub, not a full client (no initialize handshake). No MCP server is configured by default; a call with no server returns a clear error. Registered MCP tool sources are listed below — the stub is the transport, the sources below are what it can talk to once a batch wires them in |
| `image_generation` (per-image) | NOT in this loop | — | Paid everywhere; Pollinations Flux remains the free image lane, outside the loop |
| `shell` (developer-side) | NOT in this loop | — | `run_command` already exists as a brain tool with its own denylist; it is not re-exposed here |

## Registered MCP tool sources (design reference — #173, total build 184)

The `mcp` entry above is the transport. These two sources are
REGISTERED here as the tool sources the orchestrator may call once
their owning batch wires them in. This section is architecture
only — no code in this batch connects to either source, no server
is started, no account is created.

### (a) windows-computer-use-mcp — structured Windows control via MCP

- **Source:** https://github.com/sandraschi/windows-computer-use-mcp
  (scan #20, MIT, ~58 stars, last push 2026-11-20).
- **What it is:** an MCP server exposing Windows UI Automation
  (pywinauto/UIA) as tools — find a window, read its controls,
  click a named button, type into a named field.
- **Why it matters to Ramalah:** the missing layer in v3b — structured
  control (real control names from the accessibility tree)
  alongside vision-based control (OmniParser). Where UIA works,
  clicks are exact and cheap; where it doesn't, fall back to
  vision. This is the "element map" (v3b #2) done properly on
  Windows.
- **Owner: Batch B** — Batch B owns the actual integration (running
  the server, wiring its tools into the orchestrator surface,
  verifying on the real laptop). This batch owns only this
  architecture reference.
- **Caveat (from the scan):** tiny repo (58 stars) — verify it on
  the real laptop before depending on it; treat as a reference
  implementation of the UIA→MCP bridge, not a load-bearing
  dependency. If it fails verification, the orchestrator keeps
  working: the `mcp` tool returns a clear error and the loop falls
  back to the existing `gui_click`/`gui_type` tools.
- **Wiring shape (for Batch B):** the MCP server runs as a local
  sidecar on the laptop; the orchestrator calls it through
  `execute("mcp", {"server_url": <local MCP endpoint>, "tool":
  <uia tool name>, "arguments": {...}})`; each UIA tool it exposes
  gets one entry in `TOOL_SURFACE` (name, description, parameters)
  so the brain can pick it like any other tool. No credentials, no
  network beyond localhost.

### (b) Voicebox MCP server (`voicebox_speak`) — the voice-tool source

- **Source:** https://github.com/jamiepine/voicebox (scan #2, MIT,
  ~61,000 stars, last push 2026-11-25, very active).
- **What it is:** a local-first AI voice studio — clone a voice from
  seconds of audio, 8 TTS engines (Qwen3-TTS, Chatterbox
  Multilingual, Kokoro…), 23 languages including Arabic, global
  dictation hotkey, and an MCP server (`voicebox_speak`) so any
  agent can speak in a cloned voice; Tauri desktop app with Windows
  MSI builds.
- **Why it matters to Ramalah:** the fastest route to approved
  addition #3 (Ramalah's own cloned voice, Egyptian dialect, local +
  free) — call its REST/MCP API from the brain as a sidecar instead
  of building cloning from scratch. Chatterbox Multilingual covers
  Arabic. It also de-risks the v4 Tauri shell (living proof a Tauri
  + local-AI-voice app ships on Windows).
- **Owner: Batch C** — Batch C owns the voice integration (running
  Voicebox, wiring `voicebox_speak` into the voice pipeline,
  verifying the cloned voice). This batch owns only this
  architecture reference.
- **Wiring shape (for Batch C):** Voicebox runs as a local sidecar;
  the orchestrator calls it through `execute("mcp",
  {"server_url": <local Voicebox MCP endpoint>, "tool":
  "voicebox_speak", "arguments": {"text": ..., "voice": ...}})`; the
  voice tool gets one entry in `TOOL_SURFACE` so the brain can pick
  it when a reply should be spoken in the cloned voice. Piper
  remains the fallback TTS when Voicebox is not running. No
  credentials, no network beyond localhost, no voice data leaves
  the machine.

## The declared surface (single source of truth)

`tool_orchestrator.TOOL_SURFACE` — a list of `{name, description,
parameters}`. The brain prompt, the dashboard, and the loop all read
this one list. Adding a tool = one entry here + one branch in
`execute()`. Nothing else in the codebase keeps a second copy of
the surface (the old 23-tool `tools.json` list is Batch A's merge
target — this surface is the new shape it should converge to).

## Wiring into the brain (patch — Batch A owns tools.json/server)

1. In `calls/zaky_brain.py`, after the tool declarations are built,
   add the orchestrator surface to the model prompt: "You have these
   server-side tools: <TOOL_SURFACE as JSON>. To use one, reply with
   `TOOL: <name> <json args>` on its own line; Ramalah executes it and
   returns the result, then you answer."
2. In the brain's tool-call handler, route `TOOL:` lines through
   `tool_orchestrator.execute()` and feed the result back as a new
   user turn (max 8 turns — reuse `run_loop()` instead of hand-rolling
   the loop).
3. Dashboard: show `tool_orchestrator.surface()` in the Tools section
   with per-tool call counts (log each `execute()` call with tool
   name + ok/failed to the usage log when v3c #145 lands).

## What is deliberately NOT copied

- xAI's billing (per-call prices) — everything here is $0.
- `live_search` (retired at xAI) and `tool_search` (alpha, account-
  restricted) — not part of the surface.
- Server-side execution on xAI's infrastructure — execution here is
  local, on Karim's machine (local-first rule).
- The `grok-4.1 Fast` pairing in the announcement — that model ID
  was retired 15 May 2026; nothing in this design references it.

## Verification

- `python brain/tool_orchestrator.py --surface` prints the surface.
- `python brain/tool_orchestrator.py --ask "احسب 12*8"` runs one
  loop turn through `code_execution` (sandboxed).
- `python brain/tool_orchestrator.py --ask "ترندات X اليوم"` runs
  one loop turn through `x_search` (stubbed search in tests; live
  web search on the laptop only).
- MCP stub: `execute("mcp", {"server_url": "", ...})` returns a
  clear "no MCP server configured" error — never a silent failure.
