"""undo.py — undo for mistaken clicks (v3b #46) + one-click Undo of
Ramalah's actions (GitHub Top 10 #181).

Two layers:
1. Snapshots (v3b #46): before any risky sequence the loop takes a
   lightweight snapshot — window/tab, field contents, and (for file
   changes) a copy of the file in control/vault/<snapshot-id>/.
2. Action journal (#181): every action the loop performs is appended
   to control/action_journal.jsonl (append-only, one JSON object per
   line) with the info needed to invert it. Undo = inverse action per
   journal entry, newest first. Every undo is itself journaled.

Inverse actions (honest about what CANNOT be undone):
* file_changed + snapshot_id  -> restore the vault snapshot files.
* tree_changed + version      -> versions/rollback.py <version>
  (the version vault; user data is never touched by rollback).
* typed_text + prior_value    -> retype the prior field value
  (or select-all + delete when there was none).
* tab_closed                  -> Ctrl+Shift+T restores the tab.
* program_opened + pid        -> terminate ONLY that PID (never a
  blanket taskkill by name).
* dialog_opened               -> Esc / close without saving.
* click / sent message / published post / payment -> NO safe inverse.
  Undo reports "cannot undo" plainly instead of pretending. Sent and
  published things are not un-sent by Ramalah; Karim handles those.
* run_command                 -> inverse ONLY when the journal entry
  declares one (e.g. file created -> delete that file). A generic
  shell command has no safe automatic inverse.

The dashboard Undo button (Batch G owns orb-ui/app/dashboard/page.js)
calls the undo_last brain tool; see the patch spec in the Batch B
final report — this module does not touch the dashboard file.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_VAULT_DIR = os.path.join(_HERE, "vault")
_JOURNAL_PATH = os.path.join(_HERE, "action_journal.jsonl")
_JARVIS_ROOT = os.path.dirname(_HERE)
_ROLLBACK_PY = os.path.join(_JARVIS_ROOT, "versions", "rollback.py")

#: Action kinds that have NO safe inverse — undo reports this plainly.
NO_INVERSE = ("click", "send_message", "publish", "payment",
              "run_command")


def vault_dir():
    return _VAULT_DIR


def journal_path():
    return _JOURNAL_PATH


def take_snapshot(label, files=None, context=None):
    """Snapshot before a risky sequence.

    ``files``: list of file paths to copy into the vault (missing
    files are recorded, not fatal). ``context``: any JSON-able state
    (window, tab, field contents) to restore from.
    Returns {"ok", "snapshot_id", "dir", "files": [...]}.
    """
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    snap_id = "%s_%s" % (stamp, (label or "snap").replace(" ", "_")[:30])
    snap_dir = os.path.join(_VAULT_DIR, snap_id)
    os.makedirs(snap_dir, exist_ok=True)
    copied = []
    for path in files or []:
        try:
            if path and os.path.isfile(path):
                dest = os.path.join(snap_dir, os.path.basename(path))
                shutil.copy2(path, dest)
                copied.append({"src": path, "vault": dest})
            else:
                copied.append({"src": path, "vault": None,
                               "note": "file did not exist"})
        except Exception as exc:  # noqa: BLE001
            copied.append({"src": path, "vault": None,
                           "note": "copy failed: %s" % exc})
    meta = {"snapshot_id": snap_id, "label": label,
            "created": datetime.datetime.now(
                datetime.timezone.utc).isoformat(),
            "files": copied, "context": context or {}}
    with open(os.path.join(snap_dir, "snapshot.json"), "w",
              encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return {"ok": True, "snapshot_id": snap_id, "dir": snap_dir,
            "files": copied}


def restore_snapshot(snapshot_id):
    """Restore files from a vault snapshot. Returns {"ok", "restored"}."""
    snap_dir = os.path.join(_VAULT_DIR, snapshot_id)
    meta_path = os.path.join(snap_dir, "snapshot.json")
    if not os.path.isfile(meta_path):
        return {"ok": False, "error": "unknown snapshot: %s" % snapshot_id,
                "restored": []}
    try:
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "corrupt snapshot: %s" % exc,
                "restored": []}
    restored = []
    for entry in meta.get("files", []):
        src, vault = entry.get("src"), entry.get("vault")
        if not vault or not os.path.isfile(vault) or not src:
            continue
        try:
            os.makedirs(os.path.dirname(os.path.abspath(src)),
                        exist_ok=True)
            shutil.copy2(vault, src)
            restored.append(src)
        except Exception as exc:  # noqa: BLE001
            restored.append("%s (FAILED: %s)" % (src, exc))
    return {"ok": True, "restored": restored,
            "snapshot_id": snapshot_id}


def list_snapshots():
    """Snapshot ids in the vault, newest first."""
    if not os.path.isdir(_VAULT_DIR):
        return []
    return sorted((d for d in os.listdir(_VAULT_DIR)
                   if os.path.isdir(os.path.join(_VAULT_DIR, d))),
                  reverse=True)


def undo_hint():
    """The one-step undo options, in the order the loop tries them."""
    return [
        "Ctrl+Z the edit (if it was a text/document change)",
        "Close the dialog without saving",
        "Restore the closed browser tab (Ctrl+Shift+T)",
        "Restore the vault snapshot taken before the sequence",
    ]


# ---------------------------------------------------------------------------
# CLI — so the dashboard API route can call it without the brain
# ---------------------------------------------------------------------------

def main(argv=None):
    """CLI for the dashboard / API route (#181):

        python undo.py undo [n] [--dry-run]
        python undo.py journal [--limit N]
        python undo.py snapshots
    Prints one JSON object; exit 0 when something was undone (or the
    listing succeeded), 1 otherwise.
    """
    import argparse
    parser = argparse.ArgumentParser(
        description="Ramalah one-click Undo — invert recent actions.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("undo", help="undo the last n actions")
    p.add_argument("n", type=int, nargs="?", default=1)
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("journal", help="list journal entries")
    p.add_argument("--limit", type=int, default=20)
    sub.add_parser("snapshots", help="list vault snapshots")
    args = parser.parse_args(argv)
    if args.cmd == "undo":
        if args.dry_run:
            pending = [e for e in reversed(read_journal())
                       if not e.get("undone")
                       and e.get("action") != "undo"][:max(1, args.n)]
            print(json.dumps(
                {"ok": True, "dry_run": True,
                 "would_undo": [
                     {"action": e.get("action"),
                      "target": e.get("target", ""),
                      "inverse": e.get("inverse", {})} for e in pending]},
                ensure_ascii=False, indent=2))
            return 0
        result = undo_last(n=args.n)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 1
    if args.cmd == "journal":
        entries = read_journal(limit=args.limit)
        print(json.dumps(entries, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "snapshots":
        print(json.dumps(list_snapshots(), ensure_ascii=False, indent=2))
        return 0
    return 2


# NOTE: the __main__ guard lives at the END of this file (after
# record_journal/read_journal/undo_last are defined) — main() must
# only run once the whole module is loaded.


# ---------------------------------------------------------------------------
# Action journal (GitHub #181) — append-only, one JSON object per line
# ---------------------------------------------------------------------------

def record_journal(action, target="", intent="", inverse=None,
                   snapshot_id=None, version=None, extra=None):
    """Append one action to control/action_journal.jsonl.

    ``inverse`` is a dict describing how to invert the action, e.g.
    {"kind": "restore_snapshot"} (uses snapshot_id),
    {"kind": "restore_version"} (uses version),
    {"kind": "retype", "prior_value": "..."},
    {"kind": "restore_tab"}, {"kind": "close_pid", "pid": 1234},
    {"kind": "close_dialog"}, {"kind": "delete_file", "path": ...},
    {"kind": "none", "reason": "..."}.
    Returns the entry dict, or None when logging fails (never raises).
    """
    entry = {
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "action": action, "target": target or "",
        "intent": intent or "",
        "inverse": inverse or {"kind": "none",
                               "reason": "no inverse recorded"},
        "snapshot_id": snapshot_id, "version": version,
        "extra": extra or {}, "undone": False,
    }
    try:
        os.makedirs(_HERE, exist_ok=True)
        with open(_JOURNAL_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry
    except Exception:  # noqa: BLE001 — journaling must never crash work
        return None


def read_journal(limit=None):
    """All journal entries, oldest first (or the last ``limit``)."""
    if not os.path.isfile(_JOURNAL_PATH):
        return []
    entries = []
    try:
        with open(_JOURNAL_PATH, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except ValueError:
                    continue
    except Exception:  # noqa: BLE001
        return entries
    if limit:
        return entries[-int(limit):]
    return entries


def _mark_undone(entry):
    """Mark one entry undone in place (rewrite the journal file)."""
    entries = read_journal()
    for e in entries:
        if e.get("ts") == entry.get("ts") \
                and e.get("action") == entry.get("action") \
                and e.get("target") == entry.get("target"):
            e["undone"] = True
    try:
        with open(_JOURNAL_PATH, "w", encoding="utf-8") as fh:
            for e in entries:
                fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def restore_tree_version(version):
    """Restore the jarvis tree to a vault version via
    versions/rollback.py. Returns {"ok", "output"}.

    rollback.py never touches user data (.env, memory.json,
    history.json, messages.json) and health-checks the brain after
    restoring; a down brain is reported, not hidden.
    """
    if not os.path.isfile(_ROLLBACK_PY):
        return {"ok": False,
                "error": "versions/rollback.py not found in this tree"}
    try:
        proc = subprocess.run(
            [sys.executable, _ROLLBACK_PY, str(version)],
            capture_output=True, text=True, timeout=120)
        out = ((proc.stdout or "") + (proc.stderr or "")).strip()
        return {"ok": proc.returncode == 0, "output": out[:1000]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "rollback failed: %s" % exc}


def _apply_inverse(entry, executor=None):
    """Apply one journal entry's inverse. ``executor`` is an optional
    callable(kind, entry) the loop supplies for live actions
    (hotkeys, retyping, closing a PID); without it, live inverses
    are described, not performed. Returns (done, message)."""
    inverse = entry.get("inverse") or {}
    kind = inverse.get("kind", "none")
    if kind == "restore_snapshot":
        snap = entry.get("snapshot_id") or inverse.get("snapshot_id")
        if not snap:
            return False, "no snapshot id recorded for this action"
        result = restore_snapshot(snap)
        if result.get("ok"):
            return True, "restored vault snapshot %s (%d files)" % (
                snap, len(result.get("restored", [])))
        return False, result.get("error", "snapshot restore failed")
    if kind == "restore_version":
        version = entry.get("version") or inverse.get("version")
        if not version:
            return False, "no vault version recorded for this action"
        result = restore_tree_version(version)
        if result.get("ok"):
            return True, "restored tree version %s" % version
        return False, result.get("error") or result.get("output", "")
    if kind == "delete_file":
        path = inverse.get("path")
        if not path or not os.path.isfile(path):
            return False, "file to delete is missing: %s" % path
        try:
            os.remove(path)
            return True, "deleted file created by the action: %s" % path
        except Exception as exc:  # noqa: BLE001
            return False, "could not delete %s: %s" % (path, exc)
    if kind in ("retype", "restore_tab", "close_pid", "close_dialog",
                "ctrl_z"):
        if executor is None:
            return False, ("inverse %r needs a live executor (dry-run "
                           "description only)" % kind)
        try:
            result = executor(kind, entry)
        except Exception as exc:  # noqa: BLE001
            return False, "inverse failed: %s" % exc
        if isinstance(result, dict):
            return bool(result.get("ok")), \
                result.get("message") or result.get("error", "")
        return bool(result), "inverse %s applied" % kind
    if kind == "none":
        reason = inverse.get("reason") or "no safe inverse exists"
        return False, "cannot undo: %s" % reason
    return False, "unknown inverse kind: %s" % kind


def undo_last(n=1, executor=None):
    """One-click Undo (#181): invert the last ``n`` not-yet-undone
    journal entries, newest first — skipping entries with no safe
    inverse (a click, a sent message) and reporting them in
    ``cannot_undo`` instead of stalling on them.

    Returns {"ok", "undone": [...], "cannot_undo": [...]}. Every undo
    (and every refused undo) is itself appended to the journal, so
    the trail is complete. ``ok`` is False only when nothing at all
    could be undone.
    """
    try:
        n = max(1, int(n))
    except (TypeError, ValueError):
        n = 1
    pending = [e for e in reversed(read_journal())
               if not e.get("undone") and e.get("action") != "undo"]
    # NOTE: "undo" records themselves are never undoable — without
    # this filter, a failed undo would be the next undo target.
    undone, cannot = [], []
    for entry in pending:
        if len(undone) >= n:
            break
        inverse = entry.get("inverse") or {}
        if inverse.get("kind") == "none":
            # Deterministically non-undoable (a click, a sent message,
            # a payment): report it and move on to the newest action
            # that CAN be undone, instead of stalling on it forever.
            cannot.append({"action": entry.get("action"),
                           "target": entry.get("target", ""),
                           "reason": "cannot undo: %s" % (
                               inverse.get("reason")
                               or "no safe inverse exists")})
            continue
        done, message = _apply_inverse(entry, executor=executor)
        record = {
            "action": "undo",
            "target": "%s %s" % (entry.get("action"),
                                 entry.get("target", "")),
            "intent": "undo the action: %s" % message,
            "inverse": {"kind": "none",
                        "reason": "an undo is not itself undone"},
        }
        if done:
            _mark_undone(entry)
            undone.append({"action": entry.get("action"),
                           "target": entry.get("target", ""),
                           "result": message})
            record["extra"] = {"undone_action": entry.get("action"),
                               "ok": True}
        else:
            cannot.append({"action": entry.get("action"),
                           "target": entry.get("target", ""),
                           "reason": message})
            record["extra"] = {"undone_action": entry.get("action"),
                               "ok": False}
        record_journal(**record)
    return {"ok": bool(undone), "undone": undone, "cannot_undo": cannot,
            "note": "Sent messages, published posts, payments and plain "
                    "clicks have no safe inverse — Ramalah reports them "
                    "instead of pretending."}


if __name__ == "__main__":
    sys.exit(main())
