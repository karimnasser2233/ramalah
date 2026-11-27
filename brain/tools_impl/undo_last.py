"""Brain tool impl: undo_last (Batch B, GitHub #181).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Never raises. Inverts the last n journal entries via control/undo.py;
live inverses run through the control loop's executor when one is
available in ctx, otherwise through a dry-run-safe path.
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
        import undo as _undo
    except Exception as exc:
        return {"ok": False,
                "error": "undo module unavailable: %s" % exc,
                "result": None}
    try:
        n = int(args.get("n") or 1)
    except (TypeError, ValueError):
        n = 1
    if args.get("dry_run"):
        pending = [e for e in reversed(_undo.read_journal())
                   if not e.get("undone")][:max(1, n)]
        return {"ok": True,
                "result": {"dry_run": True,
                           "would_undo": [
                               {"action": e.get("action"),
                                "target": e.get("target", ""),
                                "inverse": e.get("inverse", {})}
                               for e in pending]},
                "error": None}
    executor = None
    if isinstance(ctx, dict):
        executor = ctx.get("undo_executor")
    if executor is None:
        # Use the control loop's live executor (human layer) when the
        # loop is importable; file/snapshot inverses need no executor.
        try:
            import loop as _loop
            executor = _loop.ControlLoop(dry_run=False)._undo_executor
        except Exception:  # noqa: BLE001
            executor = None
    try:
        result = _undo.undo_last(n=n, executor=executor)
        return {"ok": result.get("ok", False), "result": result,
                "error": None if result.get("ok")
                        else "nothing could be undone"}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "result": None}
