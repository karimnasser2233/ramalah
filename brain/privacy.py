#!/usr/bin/env python3
"""Ramalah privacy — Batch G, v3 #49.

Three commands, all local:
  * encrypt at rest — DPAPI on Windows (CryptProtectData, user scope:
    only Karim's Windows account can decrypt), graceful fallback elsewhere
    (a 0600-perms key file + Fernet — honest downgrade, NOT DPAPI-grade,
    and the code says so wherever it reports it).
  * "forget this" — wipe ONE fact from memory.json by substring match.
  * "export / delete everything" — export a zip of all state, or wipe it
    (delete requires --confirm YES; a pre-wipe encrypted backup is taken
    first when a passphrase is supplied).

No data ever leaves the device in this module. The dashboard privacy
panel (patch spec in the Batch G report) calls /api/privacy, which calls
this module's CLI. Secrets are never printed: functions return booleans
and counts, never values.

CLI:
    python brain/privacy.py encrypt --file FILE     (DPAPI-encrypt in place, .dpapi suffix)
    python brain/privacy.py decrypt --file FILE.dpapi
    python brain/privacy.py forget --fact "substring of the fact"
    python brain/privacy.py export --out FILE.zip
    python brain/privacy.py delete-all --confirm YES [--passphrase-stdin]
    python brain/privacy.py status
"""
from __future__ import annotations

import argparse
import base64
import getpass
import io
import json
import os
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
JARVIS_ROOT = SCRIPT_DIR.parent
MEMORY_PATH = SCRIPT_DIR / "memory.json"


# ---------------------------------------------------------------------------
# Device encryption: DPAPI on Windows, Fernet+keyfile fallback elsewhere.
# ---------------------------------------------------------------------------
def device_backend() -> str:
    """'dpapi' on Windows, 'keyfile-fallback' elsewhere (weaker — see docs)."""
    return "dpapi" if os.name == "nt" else "keyfile-fallback"


def _dpapi_protect(data: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(blob_in), None, None, None, None, 0,
                                    ctypes.byref(blob_out)):
        raise RuntimeError("DPAPI CryptProtectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        crypt32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(data: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, 0,
                                      ctypes.byref(blob_out)):
        raise RuntimeError("DPAPI CryptUnprotectData failed — wrong Windows user?")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        crypt32.LocalFree(blob_out.pbData)


def _fallback_key() -> bytes:
    """0600 key file under brain/.privacy-key (NOT DPAPI-grade)."""
    from cryptography.fernet import Fernet
    key_path = SCRIPT_DIR / ".privacy-key"
    if key_path.is_file():
        return key_path.read_bytes().strip()
    key = Fernet.generate_key()
    key_path.write_bytes(key)
    os.chmod(key_path, 0o600)
    return key


def encrypt_for_device(data: bytes) -> bytes:
    """Encrypt bytes so only this Windows user (DPAPI) can read them back."""
    if os.name == "nt":
        return b"DPAPI1\n" + _dpapi_protect(data)
    from cryptography.fernet import Fernet
    return b"KEYFILE1\n" + Fernet(_fallback_key()).encrypt(data)


def decrypt_for_device(blob: bytes) -> bytes:
    """Inverse of encrypt_for_device. Raises ValueError on bad input."""
    if blob.startswith(b"DPAPI1\n"):
        if os.name != "nt":
            raise ValueError("DPAPI blob cannot be decrypted on non-Windows")
        return _dpapi_unprotect(blob[len(b"DPAPI1\n"):])
    if blob.startswith(b"KEYFILE1\n"):
        from cryptography.fernet import Fernet
        return Fernet(_fallback_key()).decrypt(blob[len(b"KEYFILE1\n"):])
    raise ValueError("unknown device-encryption header")


# ---------------------------------------------------------------------------
# Memory helpers (memory.json shape: {"facts": [...]} or a list)
# ---------------------------------------------------------------------------
def _load_memory() -> tuple[dict | list, list[str]]:
    try:
        data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}, []
    if isinstance(data, dict):
        facts = data.get("facts", [])
        if isinstance(facts, list):
            return data, [str(f) for f in facts]
        return data, []
    if isinstance(data, list):
        return data, [str(f) for f in data]
    return {}, []


def _save_memory(data, facts: list[str]) -> None:
    if isinstance(data, dict):
        data["facts"] = facts
    else:
        data = facts
    MEMORY_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                           encoding="utf-8")


def forget_fact(substring: str) -> dict:
    """Remove every fact containing `substring` (case-insensitive).
    Returns counts only — the removed text is NOT echoed back."""
    data, facts = _load_memory()
    needle = substring.strip().lower()
    if not needle:
        return {"ok": False, "error": "empty fact — nothing forgotten"}
    kept = [f for f in facts if needle not in f.lower()]
    removed = len(facts) - len(kept)
    if removed:
        _save_memory(data, kept)
    return {"ok": True, "removed": removed,
            "remaining_facts": len(kept),
            "note": "Removed from memory.json. The vault never held it (user data is excluded from snapshots)."}


def export_everything(out_path: Path) -> dict:
    """Zip all user state (same file set as backup.py, UNENCRYPTED zip —
    this is Karim's own export on his own disk; the dashboard warns him
    before downloading it). Keys/.env are NEVER included."""
    sys.path.insert(0, str(SCRIPT_DIR))
    from backup import collect_state_files
    out_path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    names = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in collect_state_files():
            rel = str(p.relative_to(JARVIS_ROOT)).replace(os.sep, "/")
            zf.write(p, rel)
            names.append(rel)
    out_path.write_bytes(buf.getvalue())
    return {"ok": True, "file": str(out_path), "files": names,
            "size_bytes": out_path.stat().st_size}


def delete_everything(confirm: str, passphrase: str | None = None) -> dict:
    """Wipe ALL user state (memory, history, lessons, team logs, agent
    files, usage, pairing codes, supervisor state). Code + vault
    snapshots are NOT touched. Requires confirm == 'YES'. When a
    passphrase is supplied, an encrypted backup is taken FIRST and its
    path is returned — the wipe is reversible from that file."""
    if confirm != "YES":
        return {"ok": False, "error": "delete-all needs --confirm YES"}
    backup_info = None
    if passphrase:
        sys.path.insert(0, str(SCRIPT_DIR))
        from backup import write_backup
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = JARVIS_ROOT / "brain" / "backups" / f"pre-wipe-{stamp}.zaky-backup"
        backup_info = write_backup(passphrase, out)
    sys.path.insert(0, str(SCRIPT_DIR))
    from backup import collect_state_files
    deleted = []
    for p in collect_state_files():
        try:
            p.unlink()
            deleted.append(str(p.relative_to(JARVIS_ROOT)))
        except FileNotFoundError:
            pass
    for extra in ("brain/pairing.json", "brain/supervisor.json", "brain/usage.json"):
        p = JARVIS_ROOT / extra
        if p.is_file():
            p.unlink()
            deleted.append(extra)
    return {"ok": True, "deleted": deleted, "count": len(deleted),
            "pre_wipe_backup": backup_info,
            "note": "Code and version-vault snapshots were NOT touched."}


def status() -> dict:
    data, facts = _load_memory()
    return {"ok": True, "backend": device_backend(),
            "backend_note": ("DPAPI (Windows, user scope) — only Karim's Windows account can decrypt"
                             if os.name == "nt" else
                             "KEYFILE FALLBACK (not Windows): a 0600 key file — weaker than DPAPI, do not rely on it for real secrets"),
            "memory_facts": len(facts),
            "memory_file": str(MEMORY_PATH),
            "memory_exists": MEMORY_PATH.is_file()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah privacy controls (#49)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("encrypt"); p.add_argument("--file", required=True)
    p = sub.add_parser("decrypt"); p.add_argument("--file", required=True)
    p = sub.add_parser("forget"); p.add_argument("--fact", required=True)
    p = sub.add_parser("export"); p.add_argument("--out", required=True)
    p = sub.add_parser("delete-all"); p.add_argument("--confirm", default="")
    p.add_argument("--passphrase-stdin", action="store_true")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "encrypt":
            src = Path(args.file)
            data = src.read_bytes()
            dst = src.with_suffix(src.suffix + ".dpapi")
            dst.write_bytes(encrypt_for_device(data))
            print(json.dumps({"ok": True, "backend": device_backend(),
                              "file": str(dst), "size_bytes": dst.stat().st_size}))
        elif args.cmd == "decrypt":
            src = Path(args.file)
            dst = src.with_suffix("")
            dst.write_bytes(decrypt_for_device(src.read_bytes()))
            print(json.dumps({"ok": True, "file": str(dst)}))
        elif args.cmd == "forget":
            print(json.dumps(forget_fact(args.fact), ensure_ascii=False))
        elif args.cmd == "export":
            print(json.dumps(export_everything(Path(args.out)), ensure_ascii=False))
        elif args.cmd == "delete-all":
            pw = None
            if args.passphrase_stdin:
                pw = sys.stdin.readline().rstrip("\n") or None
                if pw is None:
                    pw = getpass.getpass("Pre-wipe backup passphrase (Enter to skip backup): ") or None
            print(json.dumps(delete_everything(args.confirm, pw), ensure_ascii=False))
        elif args.cmd == "status":
            print(json.dumps(status(), ensure_ascii=False))
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
