# brain/tool_defs/ — extra tool definitions

Drop a JSON file here to add a tool to Ramalah's brain **with no server
change**. The server (`brain/zaky_brain_server.py`) loads
`brain/tools.json` PLUS every `*.json` file in this directory on
every `GET /tools` call and merges them; the brain
(`calls/zaky_brain.py`) adds the same defs to the model's tool list
the same way. A tool also needs its implementation — see
`brain/tools_impl/README.md` — or the model will see a tool it
cannot run.

## File shape

Each file holds either a **JSON array** of tool definitions or a
**single definition object** (one tool per file — both shapes are
accepted; the single-object shape is what the other batches
already use). One tool:

```json
{
  "name": "make_excel",
  "description_en": "Create a formatted .xlsx spreadsheet from a description.",
  "description_ar": "إنشاء جدول إكسل منسق من وصف.",
  "purpose": "Create and edit Excel spreadsheets",
  "triggers": ["excel", "spreadsheet", "جدول", "إكسل", "xlsx", "price list"],
  "parameters": {
    "type": "OBJECT",
    "properties": {
      "description": {"type": "STRING", "description": "What the sheet should contain"}
    },
    "required": ["description"]
  }
}
```

Fields:

- `name` (required): snake_case, unique. Must match the
  implementation file `brain/tools_impl/<name>.py`.
- `description_en` / `description_ar` (required): what the tool
  does. The model sees the English description.
- `purpose` (recommended): one-line purpose, used by the tool
  router (`brain/routing.py` `route_tools`) to pick the top-3
  candidates. Defs without it still merge and still run — the
  router just scores them on name/description only.
- `triggers` (recommended): trigger words/phrases (English +
  Arabic) the router matches against the user's request. Same
  as `purpose`: optional for merging, useful for routing.
- `parameters` (optional but recommended): Gemini-style JSON Schema
  (`type: OBJECT`, `properties`, `required`). The brain converts it
  to OpenAI/Anthropic format automatically. Without it the tool
  takes no arguments.

## Rules

- **First definition wins.** If a name already exists in
  `tools.json` or an earlier file (alphabetical order), the later
  duplicate is skipped silently (never an override — a typo must
  not silently replace a built-in tool).
- **No keys, no credentials.** A tool def never contains secrets.
  Implementations must never read `.env` files or print keys.
- **Tools are allowlisted, never arbitrary shell.** A def only
  *declares* a tool; the implementation decides what it may do.
  Destructive actions stay behind the same denylist as the
  built-ins (no format/diskpart/Windows wipe).
- **Persona rules apply.** Phone-control, file-write and delegation
  tools are default-persona only; the brain enforces that, not the
  def file.
- Files that are not `*.json`, or contain invalid JSON / a
  non-array non-object, are skipped silently (the brain logs
  nothing — a bad def must never break a turn).
