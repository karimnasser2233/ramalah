"""Brain tool impl: uia_control (Batch B, GitHub #173).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Never raises. UIA is Windows-only and optional (pywinauto); when it
is absent the tool reports that cleanly. Passwords are refused.
"""

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
for _p in (os.path.join(_ROOT, "control"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import uia as _uia
    except Exception as exc:
        return {"ok": False,
                "error": "uia module unavailable: %s" % exc,
                "result": None}
    action = str(args.get("action") or "").lower()
    try:
        if action == "status":
            return {"ok": True, "result": _uia.status(), "error": None}
        if action == "find_window":
            result = _uia.find_window(args.get("window", ""))
            return {"ok": result.get("ok", False), "result": result,
                    "error": result.get("error")}
        if action == "list_controls":
            result = _uia.list_controls(args.get("window", ""))
            return {"ok": result.get("ok", False), "result": result,
                    "error": result.get("error")}
        if action == "click":
            result = _uia.click_named(args.get("window", ""),
                                      args.get("name", ""),
                                      role=args.get("role"))
            return {"ok": result.get("ok", False), "result": result,
                    "error": result.get("error")}
        if action == "type":
            result = _uia.type_into_named(args.get("window", ""),
                                          args.get("name", ""),
                                          args.get("text", ""),
                                          role=args.get("role"))
            return {"ok": result.get("ok", False), "result": result,
                    "error": result.get("error")}
        return {"ok": False,
                "error": "unknown uia_control action: %s "
                         "(status/find_window/list_controls/click/type)"
                         % action, "result": None}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "result": None}
