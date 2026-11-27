"""Brain tool impl: phone_pair_wireless (Batch B, v3b).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Never raises. No secrets, no keys, no payments. Windows-only parts
report that plainly on other platforms instead of crashing.
"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
for _p in (os.path.join(_ROOT, "phone-control"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import zaky_phones as _zp
    except Exception as exc:
        return {"ok": False,
                "error": "phone module unavailable: %s" % exc,
                "result": None}
    if args.get("guide"):
        return {"ok": True, "result": _zp.wireless_pairing_guide(),
                "error": None}
    try:
        result = _zp.pair_wireless(
            args.get("host", ""), int(args.get("pairing_port") or 0),
            str(args.get("code") or ""),
            connect_port=(int(args["connect_port"])
                          if args.get("connect_port") else None))
    except (TypeError, ValueError):
        return {"ok": False,
                "error": "phone_pair_wireless needs host, pairing_port "
                         "(integer) and code (6 digits)", "result": None}
    return {"ok": result.get("ok", False), "result": result,
            "error": None if result.get("ok") else result.get("next")}
