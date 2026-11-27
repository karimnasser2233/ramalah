#!/usr/bin/env python3
"""Ramalah Version Vault — rollback.py (stdlib only).

Usage:
    python rollback.py <version|last-good|previous>

    <version>   a version number: "3", "0003" or "v0003"
    last-good   the version marked last_good in versions/manifest.json
    previous    the version before the latest one

Restores that version's files over the jarvis tree — ONLY the files
recorded in its manifest entry. User-data files (.env, memory.json,
history.json, messages.json) are never touched: they are never recorded
in a snapshot, and are skipped here as a second line of defence.

After restoring, health-checks the brain:
    GET http://127.0.0.1:8000/ (3s timeout)
    expects {"ok": true} or HTTP 200 -> prints BRAIN OK
    anything else / no response       -> prints BRAIN DOWN

Exit 0 on success (files restored AND brain healthy),
exit 1 on failure (unknown version, missing snapshot files, or brain
down) with a clear message.
"""

import json
import os
import shutil
import sys
import urllib.request
import urllib.error

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
JARVIS_ROOT = os.path.dirname(SCRIPT_DIR)          # parent of versions/
VERSIONS_DIR = os.path.join(JARVIS_ROOT, "versions")
MANIFEST_PATH = os.path.join(VERSIONS_DIR, "manifest.json")

BRAIN_URL = "http://127.0.0.1:8000/"
BRAIN_TIMEOUT = 3

# Defence in depth: never restore (or touch) user data, even if a
# manifest entry somehow listed one of these names.
NEVER_TOUCH = {".env", "memory.json", "history.json", "messages.json"}


def fail(message):
    print("[vault] rollback failed: %s" % message)
    return 1


def load_manifest():
    try:
        with open(MANIFEST_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or not isinstance(data.get("versions"), list):
            return {"versions": [], "last_good": None}
        return data
    except (OSError, ValueError) as exc:
        raise ValueError("cannot read manifest: %s" % exc)


def normalize_version(arg):
    """'3' / '0003' / 'v0003' -> 'v0003'. Returns None if not a number."""
    text = arg.strip()
    if text.lower().startswith("v"):
        text = text[1:]
    if text.isdigit():
        return "v%04d" % int(text)
    return None


def resolve_target(arg, manifest):
    """Resolve the CLI argument to a manifest entry (or an error)."""
    key = arg.strip().lower()
    versions = sorted((e.get("version", "") for e in manifest["versions"]))
    if key in ("last-good", "last_good", "lastgood"):
        target = manifest.get("last_good")
        if not target:
            return None, "no version is marked last-good yet"
        if target not in versions:
            return None, "last-good version %s is not in the manifest" % target
        return target, None
    if key in ("previous", "prev"):
        if len(versions) < 2:
            return None, ("only %d version(s) stored — "
                          "there is no previous version" % len(versions))
        return versions[-2], None
    version = normalize_version(arg)
    if version is None:
        return None, ("unknown version %r — use a version number, "
                      "'last-good' or 'previous'" % arg)
    if version not in versions:
        known = ", ".join(versions) if versions else "(none stored)"
        return None, "unknown version %s — stored versions: %s" % (version, known)
    return version, None


def check_brain():
    """GET the brain root. Returns (ok, detail)."""
    try:
        req = urllib.request.Request(BRAIN_URL, method="GET")
        with urllib.request.urlopen(req, timeout=BRAIN_TIMEOUT) as resp:
            if resp.status != 200:
                return False, "HTTP %d" % resp.status
            try:
                body = json.loads(resp.read().decode("utf-8", "replace"))
            except ValueError:
                return True, "HTTP 200"  # 200 without JSON still counts
            if isinstance(body, dict) and body.get("ok") is True:
                return True, '{"ok": true}'
            return True, "HTTP 200"
    except urllib.error.HTTPError as exc:
        return False, "HTTP %d" % exc.code
    except Exception as exc:
        return False, str(exc) or exc.__class__.__name__


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("Usage: python rollback.py <version|last-good|previous>")
        return 1
    try:
        manifest = load_manifest()
    except ValueError as exc:
        return fail(str(exc))
    version, error = resolve_target(args[0], manifest)
    if error:
        return fail(error)
    entry = next(e for e in manifest["versions"]
                 if e.get("version") == version)
    files = [f for f in entry.get("files", [])
             if os.path.basename(f.replace("\\", "/")) not in NEVER_TOUCH]
    src_dir = os.path.join(VERSIONS_DIR, version)
    if not os.path.isdir(src_dir):
        return fail("snapshot folder %s is missing" % src_dir)
    # Pre-check every recorded file exists before writing anything.
    missing = [f for f in files
               if not os.path.isfile(os.path.join(src_dir, f))]
    if missing:
        return fail("snapshot %s is incomplete — missing: %s"
                    % (version, ", ".join(missing[:5])))
    restored = 0
    for rel in files:
        src = os.path.join(src_dir, rel)
        dst = os.path.join(JARVIS_ROOT, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        restored += 1
    print("[vault] restored %s (%d files)" % (version, restored))
    ok, detail = check_brain()
    if ok:
        print("BRAIN OK (%s)" % detail)
        return 0
    print("BRAIN DOWN (%s) — start brain\\zaky-brain.bat and re-check" % detail)
    return 1


if __name__ == "__main__":
    sys.exit(main())
