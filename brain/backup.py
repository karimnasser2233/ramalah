#!/usr/bin/env python3
"""Ramalah backup crypto + backup/restore — Batch G, v3c #144 / #152.

One module, two jobs:
  * Whole-state LOCAL backup/export (#144): a dated, encrypted archive of
    Karim's user state (memory, history, lessons, model choice, team logs,
    agent files, vault manifest). The .env / tokens / keys are NEVER in a
    backup — the archive says so in its manifest.
  * Encrypted GOOGLE DRIVE backup (#152): the same archive uploaded to
    Karim's Google Drive (his account, free tier) via channels/drive.py,
    scheduled nightly. If the laptop dies, this is the recovery path:
    install Ramalah on a new machine, download the newest .zaky-backup from
    Drive, restore from the dashboard (or `python brain/backup.py restore`).

Encryption: Fernet (cryptography, AES-128-CBC + HMAC-SHA256) with a key
derived from a passphrase Karim sets, via PBKDF2-HMAC-SHA256 (600k
iterations, random 16-byte salt stored in the file header). The passphrase
is NEVER stored anywhere — not in the file, not in a config, not in a log.
Lose the passphrase and the backup cannot be opened. Ever.

File format (``.zaky-backup``):
    line 1: b"ZAKY-BACKUP-1\\n"
    line 2: base64url(salt) + b"\\n"
    rest:   Fernet token bytes (the encrypted zip)

Restore safety: decrypt -> verify the zip (testzip) -> take a PRE-RESTORE
SNAPSHOT of the current state (versions/snapshot.py when available, else
a dated copy under brain/restore-backups/) -> only then extract. A bad or
wrong-passphrase file never touches live state.

Dependency: `cryptography` (pip install cryptography) in the jarvis venv.
Without it every command fails with a clear message instead of silently
writing an unencrypted file. Stdlib only otherwise.

CLI:
    python brain/backup.py backup [--to drive|local] [--out DIR]
                                  [--passphrase-stdin]
    python brain/backup.py restore --file FILE [--passphrase-stdin]
    python brain/backup.py list [--drive]
    python brain/backup.py export --out FILE [--passphrase-stdin]
        (export == backup --to local with an explicit file; same format)
Passphrase: with --passphrase-stdin it is read from stdin (first line);
otherwise it is prompted with getpass (never echoed, never logged).
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import io
import json
import os
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

MAGIC = b"ZAKY-BACKUP-1\n"
KDF_ITERATIONS = 600_000
APP_VERSION = "3.0-batch-g"

SCRIPT_DIR = Path(__file__).resolve().parent
JARVIS_ROOT = SCRIPT_DIR.parent

# User-state files included in a backup (relative to JARVIS_ROOT).
# Deliberately EXCLUDES: .env anywhere, *_token*.json, *.key, *.pem,
# pairing codes, supervisor runtime state, caches, build artefacts.
STATE_FILES = [
    "brain/memory.json",
    "brain/history.json",
    "brain/greeting.json",
    "brain/model.json",
    "brain/providers.json",
    "brain/usage.json",
    "brain/config/config.yaml",
    "brain/team/log.json",
    "brain/proposals/log.json",
    "brain/proposals/config.json",
    "brain/lessons.json",
    "setup-defaults/lessons.json",
    "versions/manifest.json",
    "calls/messages.json",
]
STATE_GLOBS = [
    "brain/agents/*.json",
    "brain/memory/*.md",
]

EXCLUDED_NAMES = {".env", "drive_token.json", "pairing.json",
                  "supervisor.json", "supervisor.log"}
EXCLUDED_SUFFIXES = (".key", ".pem", ".pyc")


def _need_crypto():
    try:
        from cryptography.fernet import Fernet, InvalidToken  # noqa: F401
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    except ImportError as exc:
        raise RuntimeError(
            "cryptography package is missing in this Python. "
            "On the laptop run: .venv\\Scripts\\python.exe -m pip install cryptography"
        ) from exc
    return hashes, PBKDF2HMAC


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    hashes, PBKDF2HMAC = _need_crypto()
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32,
                     salt=salt, iterations=KDF_ITERATIONS)
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode("utf-8")))


def encrypt_bytes(data: bytes, passphrase: str) -> bytes:
    """Encrypt bytes -> .zaky-backup file bytes. Passphrase never stored."""
    from cryptography.fernet import Fernet
    salt = os.urandom(16)
    token = Fernet(_derive_key(passphrase, salt)).encrypt(data)
    return MAGIC + base64.urlsafe_b64encode(salt) + b"\n" + token


def decrypt_bytes(blob: bytes, passphrase: str) -> bytes:
    """Decrypt .zaky-backup bytes. Raises ValueError on bad magic/passphrase."""
    from cryptography.fernet import Fernet, InvalidToken
    try:
        magic, salt_b64, token = blob.split(b"\n", 2)
    except ValueError as exc:
        raise ValueError("not a Ramalah backup file (bad header)") from exc
    if magic != MAGIC.strip():
        raise ValueError("not a Ramalah backup file (bad magic)")
    salt = base64.urlsafe_b64decode(salt_b64.strip())
    try:
        return Fernet(_derive_key(passphrase, salt)).decrypt(token)
    except InvalidToken as exc:
        raise ValueError("wrong passphrase or corrupted backup file") from exc


def _is_excluded(rel: str) -> bool:
    name = Path(rel).name
    if name in EXCLUDED_NAMES or name.endswith(EXCLUDED_SUFFIXES):
        return True
    if ".env" in Path(rel).parts:
        return True
    return False


def collect_state_files(root: Path | None = None) -> list[Path]:
    """Existing state files to back up, as absolute paths."""
    root = root or JARVIS_ROOT
    found: list[Path] = []
    for rel in STATE_FILES:
        p = root / rel
        if p.is_file() and not _is_excluded(rel):
            found.append(p)
    for pattern in STATE_GLOBS:
        for p in sorted(root.glob(pattern)):
            rel = str(p.relative_to(root))
            if p.is_file() and not _is_excluded(rel):
                found.append(p)
    return found


def build_archive_bytes(root: Path | None = None) -> tuple[bytes, dict]:
    root = root or JARVIS_ROOT
    """Zip the state files in memory. Returns (zip bytes, manifest dict)."""
    files = collect_state_files(root)
    buf = io.BytesIO()
    names = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in files:
            rel = str(p.relative_to(root)).replace(os.sep, "/")
            zf.write(p, rel)
            names.append(rel)
        manifest = {
            "format": "zaky-backup-1",
            "app_version": APP_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "files": names,
            "excluded": ".env, tokens, keys and pairing codes are NEVER in a backup",
        }
        zf.writestr("MANIFEST.json", json.dumps(manifest, indent=2, ensure_ascii=False))
    return buf.getvalue(), manifest


def write_backup(passphrase: str, out_path: Path, root: Path | None = None) -> dict:
    root = root or JARVIS_ROOT
    """Create an encrypted backup file. Returns info dict (no secrets)."""
    zip_bytes, manifest = build_archive_bytes(root)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(encrypt_bytes(zip_bytes, passphrase))
    return {
        "ok": True,
        "file": str(out_path),
        "files_backed_up": len(manifest["files"]),
        "files": manifest["files"],
        "size_bytes": out_path.stat().st_size,
        "sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
        "created_at": manifest["created_at"],
        "note": "Passphrase is NOT stored. Keep it safe — without it this file cannot be opened.",
    }


def _pre_restore_snapshot(root: Path | None = None) -> str:
    root = root or JARVIS_ROOT
    """Snapshot current state BEFORE a restore overwrites anything.

    Prefers versions/snapshot.py; falls back to a dated copy of the
    current state files under brain/restore-backups/. Returns a label.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    snap_py = root / "versions" / "snapshot.py"
    if snap_py.is_file():
        import subprocess
        try:
            r = subprocess.run([sys.executable, str(snap_py), "--tag", f"pre-restore-{stamp}"],
                               capture_output=True, text=True, timeout=120, cwd=str(root))
            if r.returncode == 0:
                return f"vault snapshot pre-restore-{stamp}"
        except Exception:
            pass
    dest = root / "brain" / "restore-backups" / stamp
    dest.mkdir(parents=True, exist_ok=True)
    for p in collect_state_files(root):
        rel = p.relative_to(root)
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    return f"copy at brain/restore-backups/{stamp}"


def restore_backup(passphrase: str, file_path: Path, root: Path | None = None) -> dict:
    root = root or JARVIS_ROOT
    """Decrypt + verify + snapshot + restore. Never touches live state
    until the archive has verified clean."""
    if not file_path.is_file():
        return {"ok": False, "error": f"backup file not found: {file_path}"}
    try:
        zip_bytes = decrypt_bytes(file_path.read_bytes(), passphrase)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        bad = zf.testzip()
        if bad is not None:
            return {"ok": False, "error": f"archive corrupt at {bad} — nothing restored"}
        names = zf.namelist()
    except zipfile.BadZipFile as exc:
        return {"ok": False, "error": f"not a valid backup archive: {exc}"}
    for name in names:
        if name == "MANIFEST.json":
            continue
        if _is_excluded(name) or ".." in Path(name).parts or Path(name).is_absolute():
            return {"ok": False, "error": f"archive contains a forbidden path: {name} — nothing restored"}
    snapshot_label = _pre_restore_snapshot(root)
    restored = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for name in names:
            if name == "MANIFEST.json":
                continue
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(name))
            restored.append(name)
    return {"ok": True, "restored": restored, "count": len(restored),
            "pre_restore_snapshot": snapshot_label,
            "file": str(file_path)}


def list_local_backups(root: Path | None = None) -> list[dict]:
    root = root or JARVIS_ROOT
    out = []
    for d in (root / "brain" / "backups", root):
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.zaky-backup"), key=lambda x: x.stat().st_mtime, reverse=True):
            out.append({"file": str(p), "size_bytes": p.stat().st_size,
                        "modified": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat()})
    return out


def _read_passphrase(args) -> str:
    if args.passphrase_stdin:
        line = sys.stdin.readline()
        return line.rstrip("\n")
    return getpass.getpass("Backup passphrase (never stored): ")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah encrypted backup (#152 / #144)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("backup", help="create an encrypted backup")
    p.add_argument("--to", choices=["local", "drive"], default="local")
    p.add_argument("--out", default=None, help="output dir (local) — default brain/backups")
    p.add_argument("--passphrase-stdin", action="store_true")
    p = sub.add_parser("export", help="export whole state to one encrypted file")
    p.add_argument("--out", required=True)
    p.add_argument("--passphrase-stdin", action="store_true")
    p = sub.add_parser("restore", help="restore an encrypted backup (pre-restore snapshot first)")
    p.add_argument("--file", required=True)
    p.add_argument("--passphrase-stdin", action="store_true")
    p = sub.add_parser("list", help="list local (and Drive) backups")
    p.add_argument("--drive", action="store_true")
    args = ap.parse_args(argv)

    try:
        if args.cmd in ("backup", "export"):
            pw = _read_passphrase(args)
            if len(pw) < 8:
                print(json.dumps({"ok": False, "error": "passphrase must be at least 8 characters"}))
                return 1
            if args.cmd == "export":
                out = Path(args.out)
            else:
                stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
                out_dir = Path(args.out) if args.out else JARVIS_ROOT / "brain" / "backups"
                out = out_dir / f"zaky-backup-{stamp}.zaky-backup"
            info = write_backup(pw, out)
            if args.cmd == "backup" and args.to == "drive":
                sys.path.insert(0, str(JARVIS_ROOT / "channels"))
                from drive import upload_file
                up = upload_file(out, name=out.name)
                info["drive"] = up
            print(json.dumps(info, ensure_ascii=False))
            return 0 if info.get("ok") else 1
        if args.cmd == "restore":
            pw = _read_passphrase(args)
            print(json.dumps(restore_backup(pw, Path(args.file)), ensure_ascii=False))
            return 0
        if args.cmd == "list":
            items = list_local_backups()
            if args.drive:
                sys.path.insert(0, str(JARVIS_ROOT / "channels"))
                from drive import list_backups
                items = {"local": items, "drive": list_backups()}
            print(json.dumps(items, ensure_ascii=False, indent=2))
            return 0
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
