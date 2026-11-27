#!/usr/bin/env python3
"""Ramalah Version Vault — snapshot.py (stdlib only).

Usage:
    python snapshot.py [--tag <name>] [--mark-last-good [<version>]]

Takes a snapshot of the managed code tree into versions/vNNNN/ (next
number from the manifest, zero-padded 4 digits) and appends an entry to
versions/manifest.json:
    {"version": "v0001", "tag": "v4", "timestamp": "<ISO>",
     "files": ["brain/zaky_brain_server.py", ...], "last_good": false}

Managed set (relative to the jarvis root, which is the parent of this
script's folder):
    directories: brain/ calls/ voice/ routines/ alerts/ control/
                 channels/ orb-ui/app/ orb-ui/lib/ orb-ui/components/
                 orb-ui/public/ setup-defaults/
    files:       orb-ui/package.json, orb-ui/package-lock.json
    plus:        *.bat and *.md at the jarvis root
Missing directories/files are skipped silently (control/ and channels/
may not exist yet in older trees).

ALWAYS EXCLUDED (user data / build artefacts — never snapshotted):
    versions/ itself, __pycache__, *.pyc, .next, node_modules,
    and any file named .env, memory.json, history.json or
    messages.json anywhere in the tree.

Retention: keep only the last 10 version dirs. Older ones are deleted
together with their manifest entries — EXCEPT the version marked
last_good, which is never deleted however old it is.

Marking last-good (no new snapshot is taken):
    python snapshot.py --mark-last-good            -> marks latest version
    python snapshot.py --mark-last-good v0003      -> marks that version
Combined with --tag it snapshots first, then marks the new snapshot.

This script must NEVER crash setup: every error is caught, reported as
a one-line "[vault] ..." message, and the process exits 0.
"""

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone

# --- paths ---------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
JARVIS_ROOT = os.path.dirname(SCRIPT_DIR)          # parent of versions/
VERSIONS_DIR = os.path.join(JARVIS_ROOT, "versions")
MANIFEST_PATH = os.path.join(VERSIONS_DIR, "manifest.json")

KEEP_VERSIONS = 10

MANAGED_DIRS = [
    "brain", "calls", "voice", "routines", "alerts", "control",
    "channels", "orb-ui/app", "orb-ui/lib", "orb-ui/components",
    "orb-ui/public", "setup-defaults",
]
MANAGED_FILES = [
    "orb-ui/package.json",
    "orb-ui/package-lock.json",
]

EXCLUDED_DIR_NAMES = {"versions", "__pycache__", ".next", "node_modules"}
EXCLUDED_FILE_NAMES = {".env", "memory.json", "history.json", "messages.json"}
EXCLUDED_EXTENSIONS = {".pyc"}


def _relposix(path):
    return os.path.relpath(path, JARVIS_ROOT).replace(os.sep, "/")


def _is_excluded(rel):
    """True if a relative path must never be snapshotted."""
    parts = rel.replace("\\", "/").split("/")
    name = parts[-1]
    if name in EXCLUDED_FILE_NAMES:
        return True
    if os.path.splitext(name)[1].lower() in EXCLUDED_EXTENSIONS:
        return True
    if any(p in EXCLUDED_DIR_NAMES for p in parts[:-1]):
        return True
    return False


def collect_files():
    """Return the sorted list of managed relative paths to snapshot."""
    files = []
    for d in MANAGED_DIRS:
        base = os.path.join(JARVIS_ROOT, d)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            # prune excluded dirs in-place so os.walk never descends
            dirnames[:] = [x for x in dirnames if x not in EXCLUDED_DIR_NAMES]
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                rel = _relposix(full)
                if not _is_excluded(rel):
                    files.append(rel)
    for f in MANAGED_FILES:
        full = os.path.join(JARVIS_ROOT, f)
        if os.path.isfile(full) and not _is_excluded(f):
            files.append(f)
    # *.bat and *.md at the jarvis root only (not recursive)
    for fn in sorted(os.listdir(JARVIS_ROOT)):
        full = os.path.join(JARVIS_ROOT, fn)
        if not os.path.isfile(full):
            continue
        if os.path.splitext(fn)[1].lower() in (".bat", ".md"):
            if not _is_excluded(fn):
                files.append(fn)
    return sorted(set(files))


def load_manifest():
    try:
        with open(MANIFEST_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or not isinstance(data.get("versions"), list):
            return {"versions": [], "last_good": None}
        return data
    except (OSError, ValueError):
        return {"versions": [], "last_good": None}


def save_manifest(data):
    tmp = MANIFEST_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, MANIFEST_PATH)


def next_version_number(manifest):
    nums = [0]
    for entry in manifest.get("versions", []):
        v = str(entry.get("version", ""))
        if v.startswith("v") and v[1:].isdigit():
            nums.append(int(v[1:]))
    if os.path.isdir(VERSIONS_DIR):
        for name in os.listdir(VERSIONS_DIR):
            if name.startswith("v") and name[1:].isdigit():
                nums.append(int(name[1:]))
    return max(nums) + 1


def prune_old_versions(manifest):
    """Delete version dirs older than the last KEEP_VERSIONS, except the
    one marked last_good. Returns (kept, deleted) version lists."""
    entries = sorted(manifest["versions"], key=lambda e: e.get("version", ""))
    protected = manifest.get("last_good")
    others = [e for e in entries if e.get("version") != protected]
    keep_others = others[-(KEEP_VERSIONS - (1 if protected else 0)):] \
        if protected else others[-KEEP_VERSIONS:]
    keep = {e["version"] for e in keep_others}
    if protected:
        keep.add(protected)
    deleted = []
    for entry in entries:
        ver = entry.get("version")
        if ver in keep:
            continue
        shutil.rmtree(os.path.join(VERSIONS_DIR, ver), ignore_errors=True)
        manifest["versions"] = [e for e in manifest["versions"]
                                if e.get("version") != ver]
        deleted.append(ver)
    return sorted(keep), deleted


def take_snapshot(tag, mark_last_good):
    os.makedirs(VERSIONS_DIR, exist_ok=True)
    manifest = load_manifest()
    number = next_version_number(manifest)
    version = "v%04d" % number
    dest = os.path.join(VERSIONS_DIR, version)
    files = collect_files()
    for rel in files:
        src = os.path.join(JARVIS_ROOT, rel)
        dst = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    entry = {
        "version": version,
        "tag": tag or "",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "files": files,
        "last_good": False,
    }
    manifest["versions"].append(entry)
    if mark_last_good:
        mark(manifest, version)
    prune_old_versions(manifest)
    save_manifest(manifest)
    tag_note = (" (tag: %s)" % tag) if tag else ""
    print("[vault] snapshot %s%s: %d files" % (version, tag_note, len(files)))
    if mark_last_good:
        print("[vault] %s marked last-good" % version)
    return 0


def mark(manifest, version):
    """Mark `version` as last_good in the in-memory manifest."""
    found = False
    for entry in manifest["versions"]:
        if entry.get("version") == version:
            entry["last_good"] = True
            found = True
        else:
            entry["last_good"] = False
    if not found:
        raise ValueError("unknown version: %s" % version)
    manifest["last_good"] = version


def mark_only(version_arg):
    """--mark-last-good without a snapshot: mark an existing version."""
    manifest = load_manifest()
    if not manifest["versions"]:
        raise ValueError("no versions in manifest — nothing to mark")
    if version_arg in (None, "latest"):
        version = sorted(e["version"] for e in manifest["versions"])[-1]
    else:
        version = version_arg
        if version.isdigit():
            version = "v%04d" % int(version)
    mark(manifest, version)
    save_manifest(manifest)
    print("[vault] %s marked last-good" % version)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Ramalah version vault snapshot")
    parser.add_argument("--tag", default="",
                        help="human label for this snapshot (e.g. v3)")
    parser.add_argument("--mark-last-good", nargs="?", const="latest",
                        default=None, metavar="VERSION",
                        help="mark a version last-good; with --tag, marks "
                             "the new snapshot; alone, marks VERSION "
                             "(default: latest) without snapshotting")
    args = parser.parse_args(argv)
    try:
        if args.mark_last_good is not None and not args.tag:
            return mark_only(args.mark_last_good)
        return take_snapshot(args.tag, args.mark_last_good is not None)
    except Exception as exc:  # never crash setup
        print("[vault] snapshot failed: %s" % exc)
        return 0


if __name__ == "__main__":
    sys.exit(main())
