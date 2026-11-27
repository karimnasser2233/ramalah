#!/usr/bin/env python3
"""tools_impl/{{NAME}}.py — brain tool implementation (generated from
brain/templates/tool_impl.py.tpl).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Stdlib only. Never raise for bad input — return ok=False with an
error string. Never read or print a secret value.

To register the tool, Batch A merges brain/tool_defs/{{NAME}}.json
into brain/tools.json (this file only implements it).
"""

from __future__ import annotations


def run(args: dict | None, ctx: dict | None = None) -> dict:
    """Run the {{NAME}} tool."""
    args = args or {}
    # TODO (generated template): replace this body with the tool's
    # real work. Keep it small and honest: report what actually
    # happened.
    return {"ok": True,
            "result": "tool {{NAME}} ran (template body — fill me in)",
            "error": ""}
