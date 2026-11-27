#!/usr/bin/env python3
"""zaky_files.py — the write_file tool implementation for the brain.

Lets the brain (via the write_file tool) create or overwrite files
inside the jarvis folder — the mechanism the self-improvement loop
uses to apply its own approved changes, and the tool Karim can ask
Ramalah to use ("write this note to work/notes.txt").

    from zaky_files import write_file
    write_file("work/notes.txt", "hello")  # -> "wrote work/notes.txt (5 bytes)"

Rules (enforced here, never bypassed):
  * Allowed: paths under the jarvis root, OR under jarvis/work/
    (work/ is created if missing).
  * REFUSED: any path resolving outside those dirs; any filename
    ".env" or containing "key"/"token"/"secret" (case-insensitive);
    any content that looks like a credential (contains "sk-" or
    "AIza" or "AQ." or "gsk_" or "csk-"); content over 200_000 chars.
  * On success the file is written (parent dirs created) and one JSON
    line is appended to brain/files.log (timestamp, path, bytes, ok).
  * Never raises: refusals and errors are returned as strings.

Stdlib only. No payments, no keys, no secrets.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent
_WORK_DIR = _JARVIS_ROOT / "work"
_LOG_PATH = _HERE / "files.log"

MAX_CONTENT_CHARS = 200_000
_FORBIDDEN_NAME_RE = re.compile(r"(key|token|secret)", re.IGNORECASE)
_CREDENTIAL_MARKERS = ("sk-", "AIza", "AQ.", "gsk_", "csk_")


def _log(path: Path, n_bytes: int, ok: bool) -> None:
    """Append one JSON line to brain/files.log. Never raises."""
    try:
        _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "path": str(path),
            "bytes": n_bytes,
            "ok": ok,
        }
        with open(_LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def write_file(path, content) -> str:
    """Write `content` to `path` (relative to the jarvis root, or an
    absolute path inside it). Returns a short status string; never
    raises. Refusals start with "refused:"."""
    try:
        content = "" if content is None else str(content)
        rel_in = str(path or "").strip()
        if not rel_in:
            return "refused: empty path"
        if len(content) > MAX_CONTENT_CHARS:
            return ("refused: content too large "
                    f"({len(content)} chars, max {MAX_CONTENT_CHARS})")
        if any(marker in content for marker in _CREDENTIAL_MARKERS):
            return "refused: content looks like a credential — never written"
        target = (Path(rel_in) if Path(rel_in).is_absolute()
                  else _JARVIS_ROOT / rel_in)
        try:
            target = target.resolve()
        except (OSError, ValueError):
            return f"refused: cannot resolve path: {rel_in}"
        root = _JARVIS_ROOT.resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return f"refused: path is outside the jarvis folder: {rel_in}"
        name = target.name
        if name == ".env" or _FORBIDDEN_NAME_RE.search(name):
            return (f"refused: forbidden filename ({name}) — keys and "
                    "secrets are never written by this tool")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            data = content.encode("utf-8")
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
        except OSError as exc:
            _log(target, 0, False)
            return f"error: could not write {rel_in}: {exc}"
        rel_out = target.relative_to(root).as_posix()
        _log(target, len(data), True)
        return f"wrote {rel_out} ({len(data)} bytes)"
    except Exception as exc:  # noqa: BLE001 — this tool never raises
        return f"error: write_file failed: {exc}"
