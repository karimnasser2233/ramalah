#!/usr/bin/env python3
"""Ramalah one-click migration — Batch G, #157.

Export EVERYTHING into ONE encrypted file (``.zaky-migration``) and import
it on a new machine. Distinct from the Drive backup (#152 / brain/backup.py):
a backup is for disaster recovery of user STATE and NEVER contains keys;
a migration is for moving house and DOES contain the keys — encrypted
with the same passphrase as everything else, so the file is useless
without it.

Contents of a migration file (one Fernet-encrypted zip, same format and
KDF as backup.py — see brain/backup.py for the crypto):
  * everything backup.py collects (memory, history, lessons, model choice,
    team logs, agent files, vault manifest, settings)
  * PLUS _keys.env — the contents of %LOCALAPPDATA%\\hermes\\.env (and
    brain/.env when present), i.e. Karim's free API keys + bot tokens.
    This entry exists ONLY when --include-keys is passed AND at least one
    .env file exists. The file is encrypted as a whole, so keys are never
    plaintext on disk — but anyone holding the FILE + the PASSPHRASE can
    read them. Never send a migration file to anyone. Ever.

Import rules (safe by default):
  1. decrypt -> verify zip -> verify MANIFEST (format + app version)
  2. place files ONLY-IF-MISSING by default (a new machine has nothing,
     so everything lands; an existing install is never clobbered)
  3. --overwrite requires explicit confirmation on the CLI
     (type YES) or overwrite=true from the dashboard (which shows a
     confirm dialog first)
  4. keys are written to %LOCALAPPDATA%\\hermes\\.env only-if-missing
     unless --overwrite-keys is passed
  5. after import, run the doctor (brain/doctor.py run_doctor() when
     present — Batch D — else a basic file-exists check) and report it

CLI:
    python brain/migrate.py export --out FILE.zaky-migration [--include-keys]
                                   [--passphrase-stdin]
    python brain/migrate.py import --file FILE.zaky-migration [--overwrite]
                                   [--overwrite-keys] [--passphrase-stdin]
    python brain/migrate.py verify --file FILE.zaky-migration [--passphrase-stdin]
Passphrase via stdin first line with --passphrase-stdin, else getpass.
"""
from __future__ import annotations

import argparse
import getpass
import io
import json
import os
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
JARVIS_ROOT = SCRIPT_DIR.parent

sys.path.insert(0, str(SCRIPT_DIR))
from backup import (APP_VERSION, collect_state_files, decrypt_bytes,  # noqa: E402
                    encrypt_bytes, _pre_restore_snapshot)

KEYS_ENTRY = "_keys.env"


def _hermes_env_path() -> Path | None:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", ""))
        p = base / "hermes" / ".env"
        if p.is_file():
            return p
    for cand in (JARVIS_ROOT / "brain" / ".env", JARVIS_ROOT / ".env"):
        if cand.is_file():
            return cand
    return None


def _doctor_check() -> dict:
    """Run Batch D's doctor when present; else a basic file-exists check."""
    doctor_py = SCRIPT_DIR / "doctor.py"
    if doctor_py.is_file():
        try:
            sys.path.insert(0, str(SCRIPT_DIR))
            import doctor  # type: ignore
            result = doctor.run_doctor()
            if isinstance(result, dict):
                return {"doctor": "doctor.py", "result": result}
        except Exception as exc:
            return {"doctor": "doctor.py", "error": str(exc)}
    checks = {}
    for rel in ("brain/memory.json", "brain/model.json", "brain/zaky_brain_server.py",
                "orb-ui/package.json"):
        checks[rel] = (JARVIS_ROOT / rel).is_file()
    return {"doctor": "basic (doctor.py not present yet — Batch D)",
            "files_present": checks,
            "ok": all(checks.values())}


def export_migration(passphrase: str, out_path: Path,
                     include_keys: bool = False) -> dict:
    files = collect_state_files()
    key_src = _hermes_env_path() if include_keys else None
    buf = io.BytesIO()
    names = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in files:
            rel = str(p.relative_to(JARVIS_ROOT)).replace(os.sep, "/")
            zf.write(p, rel)
            names.append(rel)
        if key_src is not None:
            zf.write(key_src, KEYS_ENTRY)
            names.append(KEYS_ENTRY)
        manifest = {
            "format": "zaky-migration-1",
            "app_version": APP_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "files": names,
            "includes_keys": key_src is not None,
            "warning": "This file contains Karim's API keys + bot tokens, "
                       "encrypted with the passphrase. Never share it.",
        }
        zf.writestr("MANIFEST.json", json.dumps(manifest, indent=2, ensure_ascii=False))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(encrypt_bytes(buf.getvalue(), passphrase))
    return {"ok": True, "file": str(out_path), "files": names,
            "count": len(names), "includes_keys": key_src is not None,
            "size_bytes": out_path.stat().st_size,
            "note": "Keep the passphrase safe. The file + passphrase together unlock everything, keys included."}


def import_migration(passphrase: str, file_path: Path, overwrite: bool = False,
                     overwrite_keys: bool = False) -> dict:
    if not file_path.is_file():
        return {"ok": False, "error": f"migration file not found: {file_path}"}
    try:
        zip_bytes = decrypt_bytes(file_path.read_bytes(), passphrase)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        if zf.testzip() is not None:
            return {"ok": False, "error": "archive corrupt — nothing imported"}
        manifest = json.loads(zf.read("MANIFEST.json"))
    except Exception as exc:
        return {"ok": False, "error": f"not a valid migration file: {exc}"}
    if manifest.get("format") != "zaky-migration-1":
        return {"ok": False, "error": f"unknown migration format: {manifest.get('format')}"}
    snapshot_label = _pre_restore_snapshot()
    placed, skipped, keys_placed = [], [], False
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for name in zf.namelist():
            if name == "MANIFEST.json":
                continue
            if ".." in Path(name).parts or Path(name).is_absolute():
                return {"ok": False, "error": f"forbidden path in archive: {name}"}
            if name == KEYS_ENTRY:
                if os.name == "nt":
                    dest = Path(os.environ.get("LOCALAPPDATA", "")) / "hermes" / ".env"
                else:
                    dest = JARVIS_ROOT / "brain" / ".env"
                if dest.is_file() and not overwrite_keys:
                    skipped.append(f"{KEYS_ENTRY} -> {dest} (exists, kept)")
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(name))
                keys_placed = True
                placed.append(f"{KEYS_ENTRY} -> {dest}")
                continue
            dest = JARVIS_ROOT / name
            if dest.is_file() and not overwrite:
                skipped.append(name)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(name))
            placed.append(name)
    return {"ok": True, "placed": placed, "skipped_existing": skipped,
            "keys_placed": keys_placed, "count_placed": len(placed),
            "pre_import_snapshot": snapshot_label,
            "app_version_in_file": manifest.get("app_version"),
            "doctor": _doctor_check()}


def _read_passphrase(args) -> str:
    if args.passphrase_stdin:
        return sys.stdin.readline().rstrip("\n")
    return getpass.getpass("Migration passphrase (never stored): ")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah one-click migration (#157)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("export"); p.add_argument("--out", required=True)
    p.add_argument("--include-keys", action="store_true")
    p.add_argument("--passphrase-stdin", action="store_true")
    p = sub.add_parser("import"); p.add_argument("--file", required=True)
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--overwrite-keys", action="store_true")
    p.add_argument("--passphrase-stdin", action="store_true")
    p.add_argument("--confirm", default="")
    p = sub.add_parser("verify"); p.add_argument("--file", required=True)
    p.add_argument("--passphrase-stdin", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "export":
        pw = _read_passphrase(args)
        if len(pw) < 8:
            print(json.dumps({"ok": False, "error": "passphrase must be at least 8 characters"}))
            return 1
        print(json.dumps(export_migration(pw, Path(args.out), args.include_keys), ensure_ascii=False))
        return 0
    if args.cmd == "import":
        if (args.overwrite or args.overwrite_keys) and args.confirm != "YES":
            print(json.dumps({"ok": False,
                              "error": "overwrite needs --confirm YES (dashboard shows a confirm dialog first)"}))
            return 1
        pw = _read_passphrase(args)
        result = import_migration(pw, Path(args.file), args.overwrite, args.overwrite_keys)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok") else 1
    if args.cmd == "verify":
        pw = _read_passphrase(args)
        try:
            zip_bytes = decrypt_bytes(Path(args.file).read_bytes(), pw)
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
                manifest = json.loads(zf.read("MANIFEST.json"))
            print(json.dumps({"ok": True, "format": manifest.get("format"),
                              "app_version": manifest.get("app_version"),
                              "created_at": manifest.get("created_at"),
                              "files": manifest.get("files"),
                              "includes_keys": manifest.get("includes_keys")}, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
