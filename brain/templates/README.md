# brain/templates/ — proposal templates (v3c #109)

The self-upgrade loop used to log every `routine`, `tool` and
`provider-adapter` proposal as skipped ("template not available
yet"). These templates are why those proposals now flow through
the same snapshot → test → deploy chain as code changes.

`{{NAME}}` is replaced with the proposal's slugified name.

| Template | Produces |
|---|---|
| `routine.py.tpl` + `routine.bat.tpl` | `routines/<name>.py` + `routines/zaky-<name>.bat` (scheduled-task bat + Python file + smoke check via py_compile) |
| `tool.json.tpl` + `tool_impl.py.tpl` | `brain/tool_defs/<name>.json` + `brain/tools_impl/<name>.py` (a `tools.json` entry in the Batch A contract shape + the implementing function + its generated test) |
| `provider.json.tpl` | one entry appended to `brain/providers.json` (`providers` list) + a one-token live check that still has to run on Windows |

Rules:

- A template output is never trusted blind: `.py` files are
  py_compiled, `.json` files are parsed, and a generated test runs
  before anything is marked applied.
- A `provider-adapter` proposal is only *staged* by the loop: the
  entry lands in `providers.json`, but the provider joins the live
  fallback chain only after the one-token live check passes on
  Windows (a key must be present and valid-shaped — see the
  `providers.json` notes).
- Never put a real key, token or URL with credentials in a template.
