# -*- coding: utf-8 -*-
"""Ramalah — MCP token registry (Zoie item 186).

Scoped, revocable access for outside AIs (Claude, ChatGPT, Cursor).

Registry file: mcp/tokens.json — stores ONLY SHA-256 hashes of
tokens, NEVER the token itself. The token is shown ONCE when issued
and cannot be recovered afterwards (issue a new one). No secrets in
code, no secrets in this file.

Scopes:
  read:memory   — read brain/memory.json facts
  read:units    — list/search Easy Solution units (local file only)
  read:orders   — list Easy Fashion orders (local file only)
  read:leads    — list leads (pipeline, item 185)
  read:metrics  — business metrics summary (item 189)
  write:draft   — DRAFT-only actions (draft a follow-up); never sends
"""

import hashlib
import json
import os
import secrets
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY_FILE = os.path.join(_HERE, "tokens.json")

ALL_SCOPES = ("read:memory", "read:units", "read:orders", "read:leads",
              "read:metrics", "write:draft")


def _load():
    try:
        with open(REGISTRY_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and isinstance(data.get("tokens"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "tokens": []}


def _save(data):
    with open(REGISTRY_FILE, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def _hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_token(name, scopes):
    """Create a token. Returns (token, entry). Token shown ONCE."""
    scopes = [s for s in (scopes or []) if s in ALL_SCOPES]
    if not scopes:
        raise ValueError("no valid scopes — use e.g. read:memory,read:units")
    token = "zaky-mcp-" + secrets.token_urlsafe(32)
    entry = {"id": "tok-" + secrets.token_hex(4),
             "name": name or "unnamed",
             "scopes": sorted(set(scopes)),
             "sha256": _hash(token),
             "created_at": datetime.now(timezone.utc).isoformat(),
             "revoked": False}
    data = _load()
    data["tokens"].append(entry)
    _save(data)
    return token, entry


def verify_token(token):
    """Validate a presented token -> entry dict, or None.

    Returns None for unknown, revoked, or empty tokens.
    """
    if not token:
        return None
    want = _hash(token)
    for entry in _load().get("tokens", []):
        if entry.get("sha256") == want and not entry.get("revoked"):
            return entry
    return None


def revoke_token(token_id):
    """Revoke by id (tok-xxxx). Returns True when an entry was revoked."""
    data = _load()
    changed = False
    for entry in data["tokens"]:
        if entry.get("id") == token_id and not entry.get("revoked"):
            entry["revoked"] = True
            entry["revoked_at"] = datetime.now(timezone.utc).isoformat()
            changed = True
    if changed:
        _save(data)
    return changed


def list_tokens():
    """Public view of the registry — hashes are NEVER shown."""
    out = []
    for entry in _load().get("tokens", []):
        out.append({"id": entry.get("id"), "name": entry.get("name"),
                    "scopes": entry.get("scopes", []),
                    "created_at": entry.get("created_at"),
                    "revoked": bool(entry.get("revoked"))})
    return out


def scopes_for_token(token):
    """Scopes granted to a token (empty list when invalid/revoked)."""
    entry = verify_token(token)
    return list(entry.get("scopes", [])) if entry else []
