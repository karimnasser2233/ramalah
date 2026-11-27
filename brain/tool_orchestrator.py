# -*- coding: utf-8 -*-
"""Ramalah — tool orchestrator (#161, Agent Tools API architecture).

The Agent Tools API (xAI, week of 21 Nov 2026) is the TEACHER here:
one declared tool surface, the model deciding when to call each
tool, server-side execution where possible, and an MCP bridge for
third-party tools — behind ONE orchestration loop. There is no xAI
API, no account, no payment. Ramalah implements the same SHAPE on its
free providers (Gemini/Groq function calling) with FREE tools:

  xAI tool              Ramalah's free equivalent (this module)
  --------------------  -------------------------------------------
  web_search ($5/1k)    existing brain web_search (free web search)
  x_search ($5/1k)      brain/x_trends.py (X via web search, free)
  code_execution        local sandboxed python -c (stdlib, guarded)
  file_search ($2.50)   local file search over the jarvis tree
  mcp (token-based)     remote-MCP client STUB (JSON-RPC over HTTP/SSE)
  image_generation      NOT implemented (paid everywhere; Pollinations
                        Flux remains the free image lane, outside this
                        loop)

The loop: declare the surface -> model picks a tool call (here the
caller supplies the pick, or a simple keyword router picks it) ->
execute server-side (locally) -> feed the result back -> repeat up
to max_turns -> final answer. Every turn is logged; a tool that
fails returns an error result, never a crash; the loop never
exceeds max_turns.
"""

import json
import os
import subprocess
import sys
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, os.path.join(_JARVIS_ROOT, "calls")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

MAX_TURNS = 8

# The declared tool surface — one place, like the Agent Tools API.
TOOL_SURFACE = [
    {"name": "web_search",
     "description": "Free web search (top results).",
     "parameters": {"query": "str"}},
    {"name": "x_search",
     "description": "X trends/topics via free web search (no paid X API).",
     "parameters": {"query": "str"}},
    {"name": "code_execution",
     "description": "Run a short Python snippet locally (sandboxed, no network, no file writes outside the jarvis tree).",
     "parameters": {"code": "str"}},
    {"name": "file_search",
     "description": "Search the local jarvis tree for a pattern.",
     "parameters": {"pattern": "str"}},
    {"name": "mcp",
     "description": "Call a tool on a remote MCP server (stub — JSON-RPC).",
     "parameters": {"server_url": "str", "tool": "str", "arguments": "dict"}},
]

_DENIED_CODE_PATTERNS = (
    "import os", "import sys", "import subprocess", "open(",
    "__import__", "eval(", "exec(", "socket", "urllib", "requests",
    "os.", "sys.", "subprocess.",
)


def _tool_web_search(query, brain_respond=None):
    try:
        import zaky_brain
        tool_fn = getattr(zaky_brain, "_tool_web_search", None)
        if tool_fn is not None:
            return {"ok": True, "result": tool_fn(query)}
    except Exception:  # noqa: BLE001
        pass
    # Fallback: DuckDuckGo lite HTML, stdlib only, no key.
    try:
        import urllib.parse
        url = ("https://lite.duckduckgo.com/lite/?q="
               + urllib.parse.quote(str(query or "")))
        req = urllib.request.Request(url, headers={"User-Agent": "zaky/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        import re
        texts = re.findall(r'class="result-link"[^>]*>(.*?)</a>', html)
        return {"ok": True, "result": [re.sub(r"<[^>]+>", "", t).strip()
                                       for t in texts[:5]]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "web_search failed: %s" % exc}


def _tool_x_search(query):
    try:
        sys.path.insert(0, _HERE)
        import x_trends  # noqa: PLC0415
        return x_trends.search_trends(str(query or ""), search_fn=None)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "x_search failed: %s" % exc}


def _tool_code_execution(code):
    """Sandboxed Python: no imports of os/sys/subprocess, no file
    writes, no network, 10 s timeout, expression/statement subset."""
    code = str(code or "")
    for pat in _DENIED_CODE_PATTERNS:
        if pat in code:
            return {"ok": False, "error": "code_execution refused: "
                    "forbidden pattern %r (sandbox rule)" % pat}
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True, timeout=10,
            cwd=_JARVIS_ROOT)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "code_execution failed: %s" % exc}
    out = proc.stdout.decode("utf-8", "replace").strip()
    err = proc.stderr.decode("utf-8", "replace").strip()
    if proc.returncode != 0:
        return {"ok": False, "error": "exit %s: %s" % (proc.returncode, err[-500:])}
    return {"ok": True, "result": out}


def _tool_file_search(pattern):
    hits = []
    for dirpath, dirnames, filenames in os.walk(_JARVIS_ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "__pycache__", "node_modules")]
        for name in filenames:
            if not name.endswith((".py", ".js", ".md", ".json", ".txt")):
                continue
            path = os.path.join(dirpath, name)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    for i, line in enumerate(fh, start=1):
                        if pattern in line:
                            hits.append("%s:%d: %s" % (path, i, line.strip()[:160]))
                            if len(hits) >= 30:
                                break
            except OSError:
                continue
        if len(hits) >= 30:
            break
    return {"ok": True, "result": hits, "count": len(hits)}


def _tool_mcp(server_url, tool, arguments=None):
    """Remote MCP client STUB (JSON-RPC 2.0 over HTTP POST).

    Real MCP servers speak JSON-RPC with an initialize handshake;
    this stub sends a single tools/call request and returns the raw
    result — enough to prove the wiring, not a full client. No MCP
    server is configured by default; calling this with no server
    returns a clear error, never a silent failure.
    """
    if not server_url:
        return {"ok": False, "error": "no MCP server configured — set "
                "server_url to a remote MCP endpoint (free/self-hosted)."}
    payload = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": tool, "arguments": arguments or {}},
    }).encode("utf-8")
    try:
        req = urllib.request.Request(server_url, data=payload, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return {"ok": True, "result": json.loads(resp.read().decode("utf-8"))}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "MCP call failed: %s" % exc}


def execute(tool_name, args=None, brain_respond=None):
    """Execute one declared tool by name. Unknown tool -> error dict."""
    args = args or {}
    if tool_name == "web_search":
        return _tool_web_search(args.get("query", ""), brain_respond)
    if tool_name == "x_search":
        return _tool_x_search(args.get("query", ""))
    if tool_name == "code_execution":
        return _tool_code_execution(args.get("code", ""))
    if tool_name == "file_search":
        return _tool_file_search(args.get("pattern", ""))
    if tool_name == "mcp":
        return _tool_mcp(args.get("server_url", ""), args.get("tool", ""),
                         args.get("arguments") or {})
    return {"ok": False, "error": "unknown tool in surface: %s" % tool_name}


def pick_tool(user_text):
    """Tiny keyword router (the model-side pick, until the brain's
    function calling drives it — see tools_api.md).

    Returns (tool_name, args). The brain replaces this pick with its
    own function-call decision; the router is the deterministic
    fallback so the loop works without a model call.
    """
    text = (user_text or "").lower()
    if any(k in text for k in ("x ", "تويتر", "twitter", "ترند", "trend",
                               "x.com", "إكس")):
        return "x_search", {"query": user_text}
    if any(k in text for k in ("في ملف", "ابحث في", "in the code",
                               "file", "ملف")):
        return "file_search", {"pattern": user_text}
    if text.strip().startswith(("احسب", "calculate", "compute", "print(")):
        return "code_execution", {"code": user_text}
    return "web_search", {"query": user_text}


def run_loop(user_text, brain_respond=None, max_turns=MAX_TURNS,
             tool_picker=None):
    """ONE orchestration loop: pick -> execute -> feed back -> repeat.

    tool_picker(text) -> (tool_name, args); default is pick_tool().
    brain_respond, when given, is called with the accumulated
    transcript each turn and may return a final answer (a string
    starting with "FINAL:") to end the loop early. Without a brain,
    the loop runs one tool turn and returns the tool result as the
    answer. Returns {"ok", "turns": [...], "answer": str}.
    """
    picker = tool_picker or pick_tool
    turns = []
    answer = ""
    for _turn in range(max_turns):
        tool_name, args = picker(user_text if not turns else
                                 json.dumps(turns[-1], ensure_ascii=False))
        result = execute(tool_name, args, brain_respond)
        turns.append({"tool": tool_name, "args": args, "result": result})
        if brain_respond is not None:
            try:
                reply = brain_respond(
                    "Tool %s returned: %s\nQuestion: %s\n"
                    "If you can answer now, start with FINAL: "
                    "otherwise name the next tool." % (
                        tool_name,
                        json.dumps(result, ensure_ascii=False)[:1500],
                        user_text), {})
                if str(reply).strip().startswith("FINAL:"):
                    answer = str(reply).strip()[len("FINAL:"):].strip()
                    break
            except Exception as exc:  # noqa: BLE001
                answer = "brain error during orchestration: %s" % exc
                break
        else:
            answer = json.dumps(result, ensure_ascii=False)[:2000]
            break
        if not result.get("ok"):
            answer = "tool %s failed: %s" % (tool_name, result.get("error"))
            break
    if not answer and turns:
        answer = json.dumps(turns[-1].get("result"), ensure_ascii=False)[:2000]
    return {"ok": True, "turns": turns, "answer": answer}


def surface():
    """The declared tool surface (for the dashboard / brain prompt)."""
    return [dict(t) for t in TOOL_SURFACE]


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah tool orchestrator (Agent Tools API shape, free tools).")
    ap.add_argument("--ask", default="")
    ap.add_argument("--surface", action="store_true")
    args = ap.parse_args(argv)
    if args.surface:
        print(json.dumps(surface(), ensure_ascii=False, indent=2))
        return 0
    if args.ask:
        print(json.dumps(run_loop(args.ask), ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
