# Ramalah MCP server (item 186)

Let Claude, ChatGPT and Cursor read and act on Ramalah's data with
scoped, revocable access. Free, local, MIT SDK (optional).

## What it exposes

| Tool | Scope | What it does |
| --- | --- | --- |
| `zaky_read_memory` | `read:memory` | Facts from `brain/memory.json` |
| `zaky_list_units` | `read:units` | Easy Solution units (local file only; honest "no data" when absent) |
| `zaky_list_orders` | `read:orders` | Easy Fashion orders (local file only) |
| `zaky_list_leads` | `read:leads` | Leads pipeline (item 185) |
| `zaky_metrics` | `read:metrics` | Business metrics summary (item 189) |
| `zaky_draft_followup` | `write:draft` | **Draft only** a follow-up — goes to Karim's approval inbox. Never sends. |

No direct sends, no deletes, no file writes outside the draft queue.
A token without a scope simply cannot call that tool — the server
returns a clear "scope not granted" error.

## Install (on Karim's laptop, Windows)

No dependency is required: the built-in stdio transport is stdlib
only. For the official SDK transports (FastMCP):

```bat
pip install mcp
```

Free, MIT licence. See `mcp/requirements.txt`.

## Tokens — issue / revoke

Tokens are shown **once** at issue time and stored only as SHA-256
hashes in `mcp/tokens.json`. A lost token cannot be recovered —
revoke it and issue a new one.

```bat
python mcp\zaky_mcp_server.py --issue-token --name cursor --scopes read:memory,read:units,read:leads
python mcp\zaky_mcp_server.py --list-tokens
python mcp\zaky_mcp_server.py --revoke-token tok-xxxx
```

## Claude Desktop (Windows)

Add to `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "zaky": {
      "command": "python",
      "args": ["C:\\zaky\\mcp\\zaky_mcp_server.py"],
      "env": { "ZAKY_MCP_SCOPES": "read:memory,read:units,read:orders,read:leads,read:metrics" }
    }
  }
}
```

Adjust `C:\zaky` to the real install path. Restart Claude Desktop.
No `write:draft` scope unless Karim wants Claude to be able to
queue follow-up drafts (they still need his approval in the inbox).

## Cursor

Settings → MCP → Add new global MCP server, same command/args as
above, or in `.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "zaky": {
      "command": "python",
      "args": ["C:\\zaky\\mcp\\zaky_mcp_server.py"],
      "env": { "ZAKY_MCP_SCOPES": "read:memory,read:units,read:leads" }
    }
  }
}
```

## ChatGPT (developer mode)

ChatGPT's MCP support needs a reachable HTTP endpoint. Run the HTTP
transport on the laptop and expose it only via the free relay / a
tunnel Karim controls (never expose the port directly):

```bat
python mcp\zaky_mcp_server.py --transport http --port 8765
```

Every HTTP call needs `Authorization: Bearer <token>` — a token
issued with `--issue-token`. Without a valid token the server
answers 401. `GET /health` is the only unauthenticated route.

## HTTP transport (local only)

```bat
python mcp\zaky_mcp_server.py --transport http --port 8765
```

- `POST /mcp` — JSON-RPC 2.0 (`initialize`, `tools/list`,
  `tools/call`, `ping`). Bearer token required.
- `GET /health` — `{"ok": true, ...}`.

The HTTP transport binds `127.0.0.1` only — it is not reachable
from the internet on its own. That is deliberate: the laptop brain
is not publicly reachable (see `website/chat-widget.md`).

## Dashboard

The dashboard patch spec in `docs/batch-h-patch-specs.md` adds an
"MCP access" section (token list, scopes, revoke) to
`orb-ui/app/dashboard/page.js` — Batch G owns that file.

## Verification (VM-tested)

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"zaky_list_leads","arguments":{}}}' \
  | python3 mcp/zaky_mcp_server.py
```

Without the `mcp` package installed, `--transport sdk` prints a
clear "not installed" message and exits 1 — the stdio fallback
above keeps working.
