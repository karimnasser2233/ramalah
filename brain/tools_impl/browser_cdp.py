"""Brain tool impl: browser_cdp (Batch B, v3b).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Never raises. No secrets, no keys, no payments. Windows-only parts
report that plainly on other platforms instead of crashing.
"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
for _p in (os.path.join(_ROOT, "browser-automation"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import zaky_browser as _zb
    except Exception as exc:
        return {"ok": False,
                "error": "browser module unavailable: %s" % exc,
                "result": None}
    action = str(args.get("action") or "").lower()
    try:
        if action == "connect":
            cdp = _zb.connect_over_cdp()
            if not cdp.get("ok"):
                return {"ok": False, "error": cdp.get("error"),
                        "result": None}
            tabs = [{"title": p.title(), "url": p.url}
                    for p in cdp["pages"]]
            _zb._close(cdp["_pw"], cdp["browser"], "cdp")
            return {"ok": True, "result": {"mode": "cdp", "tabs": tabs},
                    "error": None}
        if action == "tabs":
            result = _zb.list_tabs()
            return {"ok": result.get("ok", False), "result": result,
                    "error": result.get("error")}
        if action == "switch":
            result = _zb.switch_tab(args.get("url_part", ""))
            return {"ok": result.get("ok", False), "result": result,
                    "error": result.get("error")}
        if action == "close":
            result = _zb.close_tab(args.get("url_part", ""))
            return {"ok": result.get("ok", False), "result": result,
                    "error": result.get("error")}
        if action == "open":
            result = _zb.open_page(args.get("url", ""))
            return {"ok": result.get("ok", False), "result": result,
                    "error": result.get("error")}
        return {"ok": False,
                "error": "unknown browser_cdp action: %s (connect/tabs/"
                         "switch/close/open)" % action, "result": None}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "result": None}
