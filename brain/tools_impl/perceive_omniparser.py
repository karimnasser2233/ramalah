"""Brain tool impl: perceive_omniparser (Batch B, GitHub #166).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Never raises. OmniParser is OPTIONAL — when it is not installed the
tool reports that cleanly instead of crashing.
"""

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
for _p in (os.path.join(_ROOT, "brain", "perception"),
           os.path.join(_ROOT, "control")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    try:
        import omniparser as _omni
    except Exception as exc:
        return {"ok": False,
                "error": "omniparser adapter unavailable: %s" % exc,
                "result": None}
    shot = args.get("screenshot")
    if not shot:
        try:
            import perception as _perc
            taken = _perc.take_screenshot()
            shot = taken.get("path")
        except Exception as exc:
            return {"ok": False,
                    "error": "could not take a screenshot: %s" % exc,
                    "result": None}
    annotated = None
    if args.get("annotate") and shot:
        annotated = os.path.join(
            os.path.dirname(shot),
            "annotated_" + os.path.basename(shot))
    result = _omni.parse_screenshot(shot, annotated_path=annotated)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error"),
                "result": result}
    if args.get("annotate") and not result.get("annotated_path"):
        # Fallback: draw the boxes ourselves from the element list.
        drawn = _omni.annotate_screenshot(
            shot, result.get("elements", []), annotated)
        if drawn.get("ok"):
            result["annotated_path"] = drawn["path"]
    return {"ok": True, "result": result, "error": None}
