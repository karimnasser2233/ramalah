"""Ramalah brain HTTP server — the live backend for the orb UI.

Listens on 127.0.0.1:8000. The orb's Next.js route POST /api/chat
proxies here when BRAIN_URL=http://localhost:8000/chat (see
orb-ui/PROTOCOL.md), and the UI shows mode "live" instead of "demo".

    POST /chat   {"message": "...", "lang": "ar"|"en"}
              -> {"reply": "...", "state": "speaking"}
    GET  /      -> {"ok": true}  (health check)
    GET  /tools -> the merged tool definitions (see below)
    POST /tool  {"name": "...", "args": {...}}
              -> {"ok": true, "result": ..., "error": null}
                 or {"ok": false, "result": null, "error": "..."}

The reply comes from the same real brain as the call agent:
calls/zaky_brain.py (Gemini gemini-3.5-flash-lite, key read at runtime
from %LOCALAPPDATA%\\hermes\\.env). Conversation history is kept in
one state dict, so the orb remembers the chat, and persisted to
brain/history.json on every turn (last 30 exchanges) so it survives
a restart. Stdlib only — no deps.

Tool registry (v3 #5 / tool-def merge contract):
  * The canonical tool list is brain/tools.json PLUS every
    brain/tool_defs/*.json (each a JSON array of tool defs, or a
    single def object — both shapes are accepted, first
    definition wins on a name collision) with name /
    description_en / description_ar / purpose / triggers /
    parameters. First definition wins on a name collision — a
    later duplicate never replaces a built-in.
  * Tool code lives in brain/tools_impl/<name>.py modules exposing
    run(args, ctx) -> {"ok": bool, "result": ..., "error": ...},
    with ctx = {"brain_dir", "jarvis_root", "persona", "state"}.
    Stdlib only; stay inside the jarvis folder; refuse credential
    filenames. The full contract is in brain/tool_defs/README.md
    and brain/tools_impl/README.md.
  * The merge/dispatch implementation lives in calls/zaky_brain.py
    (merged_tool_defs / dispatch_impl_tool) — the brain is the
    low-level module, this server wraps it and exposes it on HTTP
    so other batches need no server change to add a tool: drop a
    def file + an impl module in and both GET /tools and POST /tool
    (and the brain's own _run_tool) pick it up.
"""

import datetime
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "calls"))
from zaky_brain import dispatch_impl_tool  # noqa: E402
from zaky_brain import merged_tool_defs  # noqa: E402
from zaky_brain import respond  # noqa: E402
from zaky_brain import _run_tool  # noqa: E402 — built-in dispatcher (see dispatch_tool)


def load_merged_tools():
    """Merged tool definitions: brain/tools.json + tool_defs/*.json.

    Canonical implementation is calls/zaky_brain.py::merged_tool_defs
    (first definition wins, cached by file mtime). Returns a list of
    def dicts; never raises.
    """
    try:
        defs = merged_tool_defs()
        return list(defs) if isinstance(defs, list) else []
    except Exception:  # noqa: BLE001 — tools endpoint must never crash
        return []


def dispatch_tool(name, args, ctx=None):
    """Dispatch one tool call: brain/tools_impl/<name>.py first, then
    the built-in tools from brain/tools.json.

    Canonical implementations live in calls/zaky_brain.py:
    dispatch_impl_tool (extra tools) and _run_tool (built-ins, with
    fallback to the impl tools). GET /tools advertises the MERGED list
    (62 tools), so POST /tool must serve all of them — before this
    fix it only served the impl-module tools and answered "unknown
    tool" for every built-in (get_time, get_weather, ...).
    Returns {"ok": bool, "result": ..., "error": ...}. Never raises.
    """
    ctx = dict(ctx or {})
    ctx.setdefault("brain_dir", _HERE)
    ctx.setdefault("jarvis_root", os.path.dirname(_HERE))
    ctx.setdefault("persona", "default")
    ctx.setdefault("state", _STATE)
    try:
        if not isinstance(args, dict):
            args = {}
        result = dispatch_impl_tool(name, args, ctx)
        if result.get("ok") is True:
            return result
        if not str(result.get("error", "")).startswith("unknown tool:"):
            return result
        # Not an impl-module tool — try the built-ins. _run_tool
        # returns a plain string (already truncated); an unknown name
        # comes back as "unknown tool: <name>", in which case the
        # original impl error stands.
        out = _run_tool(name, args, persona=ctx.get("persona", "default"))
        if isinstance(out, str) and out.startswith("unknown tool:"):
            return result
        return {"ok": True, "result": out}
    except Exception as exc:  # noqa: BLE001 — dispatch never crashes
        return {"ok": False, "error": "tool %s failed: %s" % (name, exc)}

_HOST = "127.0.0.1"
_PORT = int(os.environ.get("ZAKY_BRAIN_PORT", "8000"))
_HISTORY_FILE = os.path.join(_HERE, "history.json")
_MAX_HISTORY = 30  # exchanges kept in history.json


def _load_history_file():
    """Load persisted exchanges from brain/history.json. Never raises.

    Returns a list of {"user", "zaky", "at"} dicts; missing/corrupt
    file (or wrong shape) starts empty.
    """
    try:
        with open(_HISTORY_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            data = data.get("exchanges")
        if not isinstance(data, list):
            return []
        out = []
        for item in data:
            if isinstance(item, dict) and str(item.get("user") or "").strip():
                out.append({
                    "user": str(item.get("user")),
                    "zaky": str(item.get("zaky") or ""),
                    "at": str(item.get("at") or ""),
                })
        return out[-_MAX_HISTORY:]
    except (OSError, ValueError, AttributeError):
        return []


def _save_history_file(exchanges):
    """Write exchanges to brain/history.json (atomic replace). Never raises."""
    try:
        tmp = _HISTORY_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(exchanges[-_MAX_HISTORY:], fh,
                      ensure_ascii=False, indent=2)
        os.replace(tmp, _HISTORY_FILE)
    except OSError:
        pass


def _history_to_state(exchanges):
    """Convert persisted exchanges to the brain's Gemini-format history."""
    state_history = []
    for item in exchanges:
        state_history.append({"role": "user",
                              "parts": [{"text": item["user"]}]})
        if item["zaky"]:
            state_history.append({"role": "model",
                                  "parts": [{"text": item["zaky"]}]})
    return state_history


_PERSISTED_HISTORY = _load_history_file()
_STATE = {"_zaky_history": _history_to_state(_PERSISTED_HISTORY)}
# one user, one conversation — history lives here (restored from disk)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the console clean
        sys.stderr.write("[brain-server] %s\n" % (fmt % args,))

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/health"):
            # Heartbeat for the dashboard honesty probes (v3c #139):
            # every health hit refreshes brain/heartbeats/brain.json so
            # /api/status can tell running from stale. Never raises.
            try:
                _hb_dir = os.path.join(_HERE, "heartbeats")
                os.makedirs(_hb_dir, exist_ok=True)
                _state = {}
                try:
                    _state = json.load(open(os.path.join(_HERE, "supervisor.json"), encoding="utf-8")).get("components", {}).get("brain", {})
                except Exception:
                    pass
                with open(os.path.join(_hb_dir, "brain.json"), "w", encoding="utf-8") as _fh:
                    json.dump({"component": "brain", "pid": os.getpid(), "status": "running",
                               "last_seen": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                               "started_at": _state.get("started_at")}, _fh)
            except Exception:
                pass
            self._send(200, {"ok": True})
        elif self.path == "/tools":
            self._send(200, {"tools": load_merged_tools()})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/tool":
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(
                    self.rfile.read(length).decode("utf-8") or "{}")
            except Exception:
                self._send(400, {"error": "bad json"})
                return
            name = str(body.get("name") or "").strip()
            args = body.get("args") or {}
            if not name:
                self._send(400, {"error": "missing name"})
                return
            self._send(200, dispatch_tool(name, args))
            return
        if self.path != "/chat":
            self._send(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except Exception:
            self._send(400, {"error": "bad json"})
            return
        message = str(body.get("message") or "")[:2000]
        if not message.strip():
            self._send(400, {"error": "empty message"})
            return
        print(f"[brain-server] {body.get('lang', '?')}: {message[:80]}",
              file=sys.stderr)
        reply = respond(message, _STATE)
        _PERSISTED_HISTORY.append({
            "user": message,
            "zaky": reply,
            "at": datetime.datetime.now(
                datetime.timezone.utc).isoformat(),
        })
        del _PERSISTED_HISTORY[:-_MAX_HISTORY]
        _save_history_file(_PERSISTED_HISTORY)
        self._send(200, {"reply": reply, "state": "speaking"})


def main():
    # Ramalah is fully open and free — no license key, no activation.
    # (The old license check was removed in the v4 rebrand; the
    # license/ directory no longer exists.)
    server = ThreadingHTTPServer((_HOST, _PORT), Handler)
    print(f"[brain-server] Ramalah brain listening on http://{_HOST}:{_PORT}/chat",
          file=sys.stderr)
    print("[brain-server] Press Ctrl+C to stop.", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[brain-server] stopped.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
