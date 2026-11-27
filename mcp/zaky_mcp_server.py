# -*- coding: utf-8 -*-
"""Ramalah — MCP server (Zoie item 186).

Lets Claude, ChatGPT and Cursor read and act on Ramalah's data with
scoped, revocable access. Mirror of Zoie's MCP integration, but
free and local.

Transports:
  * stdio (default) — for Claude Desktop / Cursor local servers.
    Speaks MCP over JSON-RPC 2.0 on stdin/stdout. Stdlib only — no
    dependency. Run: python mcp/zaky_mcp_server.py
  * http — POST /mcp (JSON-RPC), GET /health. Bearer token required
    (see mcp/tokens.py). Stdlib http.server. Run with --transport http.
  * sdk — if the official `mcp` package is installed (pip install mcp,
    MIT, free), --transport sdk uses FastMCP stdio. If it is NOT
    installed the server says so plainly and falls back to the
    built-in stdio transport — it never crashes on a missing dep.

Tools (all read-only except the draft tool, all scope-gated):
  zaky_read_memory    read:memory   — facts from brain/memory.json
  zaky_list_units     read:units    — Easy Solution units (local file)
  zaky_list_orders    read:orders   — Easy Fashion orders (local file)
  zaky_list_leads     read:leads    — leads pipeline (item 185)
  zaky_metrics        read:metrics  — business metrics summary (189)
  zaky_draft_followup write:draft   — DRAFT a follow-up (never sends)

No direct sends, no deletes, no file writes outside the draft queue,
no secrets in code. Scopes come from the token registry
(mcp/tokens.json — hashes only). stdio runs with the scopes in
ZAKY_MCP_SCOPES (default: the five read scopes, no write:draft).

Token CLI:
  python mcp/zaky_mcp_server.py --issue-token --name cursor --scopes read:memory,read:units
  python mcp/zaky_mcp_server.py --list-tokens
  python mcp/zaky_mcp_server.py --revoke-token tok-xxxx
"""

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_JARVIS_ROOT, os.path.join(_JARVIS_ROOT, "brain"),
           os.path.join(_JARVIS_ROOT, "business")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from tokens import (ALL_SCOPES, issue_token, list_tokens,  # noqa: E402
                        revoke_token, scopes_for_token, verify_token)
except Exception:  # noqa: BLE001 — running from another cwd
    sys.path.insert(0, _HERE)
    from tokens import (ALL_SCOPES, issue_token, list_tokens,  # noqa: E402
                        revoke_token, scopes_for_token, verify_token)

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "zaky-mcp-server", "version": "1.0.0"}

DEFAULT_STDIO_SCOPES = ("read:memory", "read:units", "read:orders",
                        "read:leads", "read:metrics")

TOOLS = [
    {"name": "zaky_read_memory",
     "description": "Read Ramalah's stored facts about Karim (memory.json). "
                    "Read-only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "zaky_list_units",
     "description": "List Easy Solution resale units from the local file "
                    "(count + newest). Says so plainly when no data file "
                    "is present. Read-only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "zaky_list_orders",
     "description": "List Easy Fashion orders from the local file. "
                    "Read-only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "zaky_list_leads",
     "description": "List leads in the pipeline, optionally filtered by "
                    "status (new/qualified/booked/nurturing/cold/won/lost). "
                    "Empty pipeline returns an empty list. Read-only.",
     "inputSchema": {"type": "object",
                     "properties": {"status": {"type": "string"},
                                    "limit": {"type": "integer"}}}},
    {"name": "zaky_metrics",
     "description": "Business metrics summary (today/7d/30d): enquiries, "
                    "bookings, orders, follow-ups, response time. "
                    "Read-only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "zaky_draft_followup",
     "description": "DRAFT (only) a follow-up message for a lead. The "
                    "draft goes to Karim's approval inbox — nothing is "
                    "sent. Requires the write:draft scope.",
     "inputSchema": {"type": "object",
                     "properties": {"lead_id": {"type": "integer"},
                                    "kind": {"type": "string"}},
                     "required": ["lead_id"]}},
]

_TOOL_SCOPE = {
    "zaky_read_memory": "read:memory",
    "zaky_list_units": "read:units",
    "zaky_list_orders": "read:orders",
    "zaky_list_leads": "read:leads",
    "zaky_metrics": "read:metrics",
    "zaky_draft_followup": "write:draft",
}


def _stdio_scopes():
    raw = os.environ.get("ZAKY_MCP_SCOPES", "")
    if not raw:
        return list(DEFAULT_STDIO_SCOPES)
    return [s for s in raw.split(",") if s in ALL_SCOPES]


def _tool_result(payload):
    return {"content": [{"type": "text",
                         "text": json.dumps(payload, ensure_ascii=False,
                                            indent=2)}]}


def _call_tool(name, args, scopes):
    """Dispatch one tool call. Scope-gated; returns a result payload."""
    args = args or {}
    if name not in _TOOL_SCOPE:
        return {"ok": False, "error": "unknown tool: %s" % name}
    need = _TOOL_SCOPE[name]
    if need not in scopes:
        return {"ok": False,
                "error": "scope %s is not granted to this token — "
                         "ask Karim to issue a token with that scope" % need}
    try:
        if name == "zaky_read_memory":
            path = os.path.join(_JARVIS_ROOT, "brain", "memory.json")
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                return {"ok": True, "facts": [],
                        "note": "no memory file on this device yet"}
            if isinstance(data, dict):
                facts = data.get("facts") or data.get("memory") or []
            else:
                facts = data
            return {"ok": True, "facts": facts}
        if name in ("zaky_list_units", "zaky_list_orders"):
            # brain/business.py is the read-only units/orders reader.
            # Load it by file path — the name "business" also belongs
            # to the root business/ package, so a plain import is
            # ambiguous.
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "_brain_business",
                os.path.join(_JARVIS_ROOT, "brain", "business.py"))
            biz = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(biz)
            if name == "zaky_list_units":
                return biz.units_summary()
            return biz.orders_summary()
        if name == "zaky_list_leads":
            import leads  # noqa: E402
            return {"ok": True,
                    "leads": leads.list_leads(
                        status=args.get("status") or None,
                        limit=int(args.get("limit") or 20))}
        if name == "zaky_metrics":
            import metrics  # noqa: E402
            return metrics.summary()
        if name == "zaky_draft_followup":
            import leads  # noqa: E402
            return leads.draft_followup(int(args["lead_id"]),
                                        args.get("kind") or "followup")
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "%s failed: %s" % (name, exc)}
    return {"ok": False, "error": "unreachable"}


def _visible_tools(scopes):
    return [t for t in TOOLS if _TOOL_SCOPE[t["name"]] in scopes]


def handle_rpc(request, scopes):
    """Handle one JSON-RPC 2.0 request dict -> response dict (or None)."""
    if not isinstance(request, dict):
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "invalid request"}}
    method = request.get("method", "")
    req_id = request.get("id")
    params = request.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": req_id,
                "result": {"protocolVersion": PROTOCOL_VERSION,
                           "capabilities": {"tools": {}},
                           "serverInfo": SERVER_INFO}}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id,
                "result": {"tools": _visible_tools(scopes)}}
    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        payload = _call_tool(name, args, scopes)
        return {"jsonrpc": "2.0", "id": req_id,
                "result": _tool_result(payload)}
    return {"jsonrpc": "2.0", "id": req_id,
            "error": {"code": -32601, "message": "method not found: %s" % method}}


def serve_stdio(scopes):
    """MCP over stdio (Claude Desktop / Cursor local server)."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            sys.stdout.write(json.dumps(
                {"jsonrpc": "2.0", "id": None,
                 "error": {"code": -32700, "message": "parse error"}}) + "\n")
            sys.stdout.flush()
            continue
        response = handle_rpc(request, scopes)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


def _make_http_handler(scopes_for_request):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep stdout clean for the server
            pass

        def _send(self, code, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/health", "/"):
                self._send(200, {"ok": True, "server": "zaky-mcp-server",
                                 "version": "1.0.0"})
            else:
                self._send(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if self.path not in ("/mcp", "/"):
                self._send(404, {"ok": False, "error": "not found"})
                return
            auth = self.headers.get("Authorization", "")
            token = auth[7:] if auth.startswith("Bearer ") else ""
            entry = verify_token(token)
            if entry is None:
                self._send(401, {"ok": False,
                                 "error": "missing or invalid MCP token — "
                                          "issue one with --issue-token"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            try:
                request = json.loads(
                    self.rfile.read(length).decode("utf-8") or "{}")
            except ValueError:
                self._send(400, {"jsonrpc": "2.0", "id": None,
                                 "error": {"code": -32700,
                                           "message": "parse error"}})
                return
            response = handle_rpc(request, entry.get("scopes", []))
            if response is None:
                self._send(202, {"ok": True})
            else:
                self._send(200, response)

    return Handler


def serve_http(port):
    server = ThreadingHTTPServer(("127.0.0.1", port),
                                 _make_http_handler(None))
    print("Ramalah MCP server listening on http://127.0.0.1:%d/mcp "
          "(Bearer token required)" % port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def serve_sdk():
    """Official MCP SDK transport (FastMCP stdio). Optional dependency."""
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore
    except Exception:
        return {"ok": False,
                "error": "the `mcp` package is not installed — "
                         "pip install mcp  (free, MIT). The built-in "
                         "stdio transport works without it: run without "
                         "--transport sdk."}
    scopes = _stdio_scopes()
    mcp = FastMCP("zaky")

    def _guard(name):
        need = _TOOL_SCOPE[name]
        if need not in scopes:
            raise ValueError("scope %s is not granted" % need)

    @mcp.tool()
    def zaky_read_memory() -> str:
        _guard("zaky_read_memory")
        return json.dumps(_call_tool("zaky_read_memory", {}, scopes),
                          ensure_ascii=False)

    @mcp.tool()
    def zaky_list_units() -> str:
        _guard("zaky_list_units")
        return json.dumps(_call_tool("zaky_list_units", {}, scopes),
                          ensure_ascii=False)

    @mcp.tool()
    def zaky_list_orders() -> str:
        _guard("zaky_list_orders")
        return json.dumps(_call_tool("zaky_list_orders", {}, scopes),
                          ensure_ascii=False)

    @mcp.tool()
    def zaky_list_leads(status: str = "", limit: int = 20) -> str:
        _guard("zaky_list_leads")
        return json.dumps(_call_tool("zaky_list_leads",
                                     {"status": status, "limit": limit},
                                     scopes), ensure_ascii=False)

    @mcp.tool()
    def zaky_metrics() -> str:
        _guard("zaky_metrics")
        return json.dumps(_call_tool("zaky_metrics", {}, scopes),
                          ensure_ascii=False)

    @mcp.tool()
    def zaky_draft_followup(lead_id: int, kind: str = "followup") -> str:
        _guard("zaky_draft_followup")
        return json.dumps(_call_tool("zaky_draft_followup",
                                     {"lead_id": lead_id, "kind": kind},
                                     scopes), ensure_ascii=False)

    mcp.run()
    return {"ok": True}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ramalah MCP server (item 186).")
    ap.add_argument("--transport", default="stdio",
                    choices=["stdio", "http", "sdk"],
                    help="stdio (default), http (Bearer token), sdk (FastMCP)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--issue-token", action="store_true")
    ap.add_argument("--name", default="")
    ap.add_argument("--scopes", default="")
    ap.add_argument("--list-tokens", action="store_true")
    ap.add_argument("--revoke-token", default="")
    args = ap.parse_args(argv)
    if args.issue_token:
        try:
            token, entry = issue_token(
                args.name or "unnamed",
                [s.strip() for s in args.scopes.split(",") if s.strip()])
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)},
                             ensure_ascii=False))
            return 1
        print("TOKEN (shown ONCE — copy it now, it cannot be recovered):")
        print(token)
        print(json.dumps({"ok": True, "entry": {k: v for k, v in entry.items()
                                                if k != "sha256"}},
                         ensure_ascii=False, indent=2))
        return 0
    if args.list_tokens:
        print(json.dumps({"ok": True, "tokens": list_tokens()},
                         ensure_ascii=False, indent=2))
        return 0
    if args.revoke_token:
        ok = revoke_token(args.revoke_token)
        print(json.dumps({"ok": ok, "revoked": args.revoke_token},
                         ensure_ascii=False))
        return 0 if ok else 1
    if args.transport == "http":
        serve_http(args.port)
        return 0
    if args.transport == "sdk":
        result = serve_sdk()
        if not result.get("ok"):
            print(json.dumps(result, ensure_ascii=False), file=sys.stderr)
            return 1
        return 0
    serve_stdio(_stdio_scopes())
    return 0


if __name__ == "__main__":
    sys.exit(main())
