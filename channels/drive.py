#!/usr/bin/env python3
"""Ramalah Google Drive client — Batch G, #152 (Drive side of backup).

Uploads / downloads / lists Ramalah's encrypted backups on Karim's Google
Drive (his account, free tier — Drive's 15 GB free quota is far more than
a few MB of backups). The brain stays local; Drive is only a shelf for
the encrypted file. Google CANNOT read the backups: they are Fernet
encrypted with Karim's passphrase before upload (see brain/backup.py).

OAuth, same pattern as the other channels (tokens from the environment,
never hardcoded, never logged):
  * A Google Cloud OAuth client (desktop-app type) — KARIM'S STEP, done
    once in Google Cloud Console: create a project, enable the Drive API,
    create OAuth client ID (Desktop app), download the JSON. No account
    is created by Ramalah; Karim does this in his own browser.
  * Client JSON path: %LOCALAPPDATA%\\hermes\\drive_client.json
    (or brain/drive_client.json). It holds a client_id/secret — it is a
    credential, not a secret to paste into chat, but it is NOT the token.
  * The access/refresh TOKEN is stored ENCRYPTED ON DEVICE
    (brain/privacy.py device encryption — DPAPI on Windows, so only
    Karim's Windows account can decrypt it), at brain/drive_token.json.
    It is NEVER plaintext on disk, NEVER printed, NEVER logged.
  * First run: `python channels/drive.py auth` prints a Google URL —
    Karim opens it, signs in, pastes back the code ONCE. After that the
    refresh token renews access silently.

HTTP is stdlib urllib only — no google-api-python-client needed.
Scopes: https://www.googleapis.com/auth/drive.file (app-created files
only — Ramalah can see only its own backups, not Karim's whole Drive).

CLI:
    python channels/drive.py auth            (first-time OAuth, prints URL)
    python channels/drive.py status          (configured? token present?)
    python channels/drive.py upload FILE [--name NAME]
    python channels/drive.py download NAME --out FILE
    python channels/drive.py list
Functions upload_file / download_file / list_backups are imported by
brain/backup.py (Drive mode) and by the /api/backup route.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
JARVIS_ROOT = SCRIPT_DIR.parent
BRAIN_DIR = JARVIS_ROOT / "brain"

sys.path.insert(0, str(BRAIN_DIR))
try:
    from privacy import decrypt_for_device, encrypt_for_device  # noqa: E402
except Exception:  # pragma: no cover - privacy module missing
    decrypt_for_device = encrypt_for_device = None  # type: ignore

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart"
FILES_URL = "https://www.googleapis.com/drive/v3/files"
BACKUP_MIME = "application/octet-stream"


def _client_path() -> Path:
    if os.name == "nt":
        p = Path(os.environ.get("LOCALAPPDATA", "")) / "hermes" / "drive_client.json"
        if p.is_file():
            return p
    return BRAIN_DIR / "drive_client.json"


def _token_path() -> Path:
    return BRAIN_DIR / "drive_token.json"


def _load_client() -> dict | None:
    p = _client_path()
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        installed = data.get("installed", data)
        return {"client_id": installed.get("client_id"),
                "client_secret": installed.get("client_secret")}
    except Exception:
        return None


def _load_token() -> dict | None:
    p = _token_path()
    if not p.is_file() or decrypt_for_device is None:
        return None
    try:
        return json.loads(decrypt_for_device(p.read_bytes()).decode("utf-8"))
    except Exception:
        return None


def _save_token(token: dict) -> None:
    if encrypt_for_device is None:
        raise RuntimeError("brain/privacy.py is required to store the Drive token")
    _token_path().write_bytes(encrypt_for_device(
        json.dumps(token).encode("utf-8")))


def _http_json(url: str, data: dict | bytes | None = None,
               headers: dict | None = None, method: str | None = None) -> dict:
    body = None
    hdrs = dict(headers or {})
    if isinstance(data, dict):
        body = urllib.parse.urlencode(data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif isinstance(data, bytes):
        body = data
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        return json.loads(raw.decode("utf-8")) if raw else {}


def auth_url(client_id: str) -> str:
    params = urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": "urn:ietf:wg:oauth:2.0:oob",
        "response_type": "code", "scope": DRIVE_SCOPE,
        "access_type": "offline", "prompt": "consent"})
    return f"{AUTH_URL}?{params}"


def exchange_code(client: dict, code: str) -> dict:
    token = _http_json(TOKEN_URL, {
        "code": code.strip(), "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "redirect_uri": "urn:ietf:wg:oauth:2.0:oob",
        "grant_type": "authorization_code"})
    if "access_token" not in token:
        raise RuntimeError(f"Google refused the code: {token.get('error', token)}")
    _save_token(token)
    return token


def _access_token() -> str:
    token = _load_token()
    if not token:
        raise RuntimeError("Drive is not connected — run `python channels/drive.py auth` first (Karim's one-time Google sign-in)")
    client = _load_client()
    if not client:
        raise RuntimeError("drive_client.json is missing — see channels/drive.py header for Karim's one-time setup")
    if token.get("refresh_token"):
        try:
            fresh = _http_json(TOKEN_URL, {
                "refresh_token": token["refresh_token"],
                "client_id": client["client_id"],
                "client_secret": client["client_secret"],
                "grant_type": "refresh_token"})
            if "access_token" in fresh:
                token.update(fresh)
                _save_token(token)
        except Exception:
            pass  # fall through and try the stored access token once
    return token["access_token"]


def _drive_headers() -> dict:
    return {"Authorization": f"Bearer {_access_token()}"}


def upload_file(local_path: Path, name: str | None = None) -> dict:
    """Upload an (already encrypted) file to Drive. Returns Drive file info."""
    local_path = Path(local_path)
    if not local_path.is_file():
        return {"ok": False, "error": f"file not found: {local_path}"}
    name = name or local_path.name
    boundary = uuid.uuid4().hex
    meta = json.dumps({"name": name, "mimeType": BACKUP_MIME}).encode("utf-8")
    data = local_path.read_bytes()
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
            + meta + f"\r\n--{boundary}\r\nContent-Type: {BACKUP_MIME}\r\n\r\n".encode()
            + data + f"\r\n--{boundary}--\r\n".encode())
    try:
        res = _http_json(UPLOAD_URL, body,
                         {"Authorization": f"Bearer {_access_token()}",
                          "Content-Type": f"multipart/related; boundary={boundary}"})
    except Exception as exc:
        return {"ok": False, "error": f"Drive upload failed: {exc}"}
    if "id" not in res:
        return {"ok": False, "error": f"Drive upload failed: {res}"}
    return {"ok": True, "drive_id": res["id"], "name": name,
            "size_bytes": local_path.stat().st_size}


def list_backups() -> list[dict] | dict:
    """Newest-first list of Ramalah backup files on Drive."""
    try:
        q = urllib.parse.quote("name contains '.zaky-backup' and trashed = false")
        res = _http_json(f"{FILES_URL}?q={q}&orderBy=createdTime desc"
                         "&fields=files(id,name,size,createdTime)",
                         headers=_drive_headers())
    except Exception as exc:
        return {"ok": False, "error": f"Drive list failed: {exc}"}
    return [{"drive_id": f["id"], "name": f["name"],
             "size_bytes": int(f.get("size") or 0),
             "created": f.get("createdTime")} for f in res.get("files", [])]


def download_file(name: str, out_path: Path) -> dict:
    items = list_backups()
    if isinstance(items, dict):
        return items
    match = next((f for f in items if f["name"] == name), None)
    if not match:
        return {"ok": False, "error": f"no backup named {name} on Drive"}
    try:
        req = urllib.request.Request(
            f"{FILES_URL}/{match['drive_id']}?alt=media", headers=_drive_headers())
        with urllib.request.urlopen(req, timeout=120) as r:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(r.read())
    except Exception as exc:
        return {"ok": False, "error": f"Drive download failed: {exc}"}
    return {"ok": True, "file": str(out_path), "size_bytes": out_path.stat().st_size}


def status() -> dict:
    client = _load_client()
    token = _load_token()
    return {"ok": True, "configured": bool(client),
            "client_json": str(_client_path()),
            "token_present_encrypted": bool(token),
            "token_file": str(_token_path()),
            "scope": DRIVE_SCOPE,
            "note": "Token is stored encrypted on device (DPAPI on Windows). "
                    "Set up the OAuth client once in Google Cloud Console (Karim's step) — see header."}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah Google Drive client (#152)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth"); sub.add_parser("status"); sub.add_parser("list")
    p = sub.add_parser("upload"); p.add_argument("file"); p.add_argument("--name")
    p = sub.add_parser("download"); p.add_argument("name"); p.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "status":
            print(json.dumps(status(), ensure_ascii=False, indent=2))
        elif args.cmd == "auth":
            client = _load_client()
            if not client:
                print(json.dumps({"ok": False,
                                  "error": "drive_client.json not found — Karim's one-time step: Google Cloud Console -> enable Drive API -> OAuth client (Desktop app) -> save as brain/drive_client.json (or %LOCALAPPDATA%\\hermes\\drive_client.json)"}))
                return 1
            print("Open this URL in the browser, sign in as Karim, copy the code:")
            print(auth_url(client["client_id"]))
            code = input("Paste the code: ").strip()
            exchange_code(client, code)
            print(json.dumps({"ok": True, "note": "Drive token stored encrypted on device (DPAPI on Windows)."}))
        elif args.cmd == "list":
            print(json.dumps(list_backups(), ensure_ascii=False, indent=2))
        elif args.cmd == "upload":
            print(json.dumps(upload_file(Path(args.file), args.name), ensure_ascii=False))
        elif args.cmd == "download":
            print(json.dumps(download_file(args.name, Path(args.out)), ensure_ascii=False))
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
