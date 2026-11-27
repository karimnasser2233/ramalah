# brain/tools_impl/ — tool implementations

One file per tool: `brain/tools_impl/<name>.py`, where `<name>`
matches the `name` in `brain/tools.json` or in a
`brain/tool_defs/*.json` definition. The brain and the server pick
new implementations up with **no server change** — drop the file in
and it works on the next turn.

## Contract

Each module exposes exactly one function:

```python
def run(args, ctx):
    """Run the tool.

    args: dict of arguments (already parsed from the model's call).
    ctx:  dict with:
        "brain_dir":   absolute path of the brain/ folder
        "jarvis_root": absolute path of the jarvis folder
        "persona":     "default" | "receptionist" | "outbound"
        "state":       the brain's per-conversation state dict

    Returns {"ok": bool, "result": ..., "error": ...}:
      - success: {"ok": True, "result": <short string or JSON-able value>}
      - failure: {"ok": False, "error": "<plain-language reason>"}
    Never raise: an exception is caught by the dispatcher and turned
    into {"ok": False, "error": ...}. Never return more than ~2000
    characters of result text (the brain truncates anyway).
    """
```

## Rules

- **Stdlib only** unless the tool's own dependency is already a
  documented part of Ramalah (e.g. `openpyxl` for Excel). No new
  network calls to unknown hosts; no paid APIs.
- **Never read `.env` files, keys, tokens or passwords.** Never
  print or return credential material.
- **Stay inside the jarvis folder** for file reads/writes (resolve
  with `os.path.realpath` and refuse paths that escape it), and
  refuse credential-looking filenames (`.env`, `*key*`, `*secret*`,
  `*token*`, `*password*`, `*credential*`).
- **Default persona only** for anything that touches the phone, the
  laptop GUI, the shell, or files. The dispatcher passes the
  persona in `ctx`; a tool that must refuse in `receptionist` /
  `outbound` mode returns `{"ok": False, "error": "tool unavailable
  in <persona> mode"}`.
- **Short, plain results.** One line when possible; the model
  rephrases it for Karim. Arabic is fine.

## How dispatch works

- `brain/zaky_brain_server.py::dispatch_tool(name, args, ctx)` —
  loads the module by file path (fresh import each call, so editing
  a tool applies without restart), calls `run(args, ctx)`,
  normalizes the return value to the `{"ok", "result", "error"}`
  shape. Unknown tool / missing file / bad return shape all become
  `{"ok": False, "error": "unknown tool: <name>"}` (or the import
  error, truncated).
- `calls/zaky_brain.py::_run_tool` calls the same dispatcher as its
  last resort for tool names that are not built-ins.
- `GET /tools` on the brain server lists the merged definitions;
  `POST /tool {"name", "args"}` dispatches one call directly (used
  by the dashboard and other batches).
