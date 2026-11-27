#!/usr/bin/env python3
"""Ramalah satellite agents — Batch G #183.

One dashboard controls multiple machines: install the same Ramalah agent
as a SATELLITE on a second laptop / home server and control it from the
main dashboard (start/stop/status, same supervisor API).

Design (same pairing pattern as the PWA, #158):
  * Pairing: on the MAIN dashboard, "Add satellite" generates a
    one-time 8-character code. On the satellite, run
    `python brain/satellite.py join --main http://<MAIN-IP>:3000 --code XXXX`.
    The join exchanges the code for a long random SHARED SECRET (stored
    on both sides, never in a file that ships, never logged). The code
    is single-use and expires after 10 minutes; only its SHA-256 hash
    is stored while pending (brain/satellites.json).
  * Registry: brain/satellites.json on the main machine:
      {"satellites": [{"id", "name", "url", "secret_hash", "last_seen",
                       "status"}]} — the registry stores the secret's
    HASH only. The secret itself is stored DPAPI-encrypted (Windows)
    in brain/satellite_secrets.enc, keyed by satellite id, so the main
    machine can poll without keeping the secret in a readable file.
    The satellite keeps its copy in brain/satellite_secret (0600).
  * Remote calls: the main dashboard calls the satellite's own
    /api/supervisor (same routes as local) with header
    `x-zaky-satellite-secret: <secret>`. The satellite validates the
    secret against its local file and runs the same supervisor.py.
    Status polling: GET /api/supervisor on the satellite, every 30 s
    from the dashboard (or on demand).
  * The satellite is a full Ramalah install with its own brain, memory and
    keys — it is NOT a thin client. The main dashboard only OPERATES
    it; it does not read its memory or its keys.

Security notes: LAN-only by default (satellite URLs are LAN IPs);
never expose a satellite to the internet without TLS + a reverse
proxy — the shared-secret header is not encryption. Revoke from the
dashboard ("Remove satellite") deletes the registry entry; the
satellite also forgets the secret on `satellite.py leave`.

CLI (main machine):
    python brain/satellite.py create-code --name "Office laptop"
    python brain/satellite.py list
    python brain/satellite.py remove --id <id>
    python brain/satellite.py status --id <id>
    python brain/satellite.py call --id <id> --path /api/supervisor --method GET
CLI (satellite machine):
    python brain/satellite.py join --main http://<MAIN-IP>:3000 --code XXXX [--name NAME]
    python brain/satellite.py leave
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REGISTRY_PATH = SCRIPT_DIR / "satellites.json"
SECRET_PATH = SCRIPT_DIR / "satellite_secret"
CODE_TTL_SECONDS = 600


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _load_registry() -> dict:
    try:
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("satellites"), list):
            return data
    except Exception:
        pass
    return {"satellites": []}


def _save_registry(data: dict) -> None:
    REGISTRY_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


SECRETS_PATH = SCRIPT_DIR / "satellite_secrets.enc"


def _load_secret() -> str | None:
    """This machine's OWN satellite secret (satellite side only)."""
    try:
        return SECRET_PATH.read_text(encoding="utf-8").strip() or None
    except Exception:
        return None


def _store_main_secret(sid: str, secret: str) -> None:
    """Main side: store a satellite's secret DPAPI-encrypted (Windows)
    or keyfile-encrypted elsewhere (see brain/privacy.py)."""
    sys.path.insert(0, str(SCRIPT_DIR))
    from privacy import decrypt_for_device, encrypt_for_device
    store = {}
    try:
        store = json.loads(decrypt_for_device(SECRETS_PATH.read_bytes()).decode("utf-8"))
    except Exception:
        store = {}
    store[sid] = secret
    SECRETS_PATH.write_bytes(encrypt_for_device(json.dumps(store).encode("utf-8")))


def _load_main_secret(sid: str) -> str | None:
    sys.path.insert(0, str(SCRIPT_DIR))
    from privacy import decrypt_for_device
    try:
        store = json.loads(decrypt_for_device(SECRETS_PATH.read_bytes()).decode("utf-8"))
        return store.get(sid)
    except Exception:
        return None


def _save_secret(secret: str) -> None:
    SECRET_PATH.write_text(secret, encoding="utf-8")
    os.chmod(SECRET_PATH, 0o600)


# --- main-machine side -----------------------------------------------------
def create_code(name: str) -> dict:
    """Generate a one-time pairing code for a new satellite."""
    code = secrets.token_hex(4).upper()  # 8 hex chars
    data = _load_registry()
    data.setdefault("pending", [])
    now = datetime.now(timezone.utc).timestamp()
    data["pending"] = [p for p in data["pending"]
                       if now - p.get("created_ts", 0) < CODE_TTL_SECONDS]
    data["pending"].append({"code_hash": _hash(code), "name": name,
                            "created_ts": now, "used": False})
    _save_registry(data)
    return {"ok": True, "code": code, "name": name,
            "expires_in_seconds": CODE_TTL_SECONDS,
            "note": "On the satellite run: python brain/satellite.py join --main http://<MAIN-IP>:3000 --code " + code}


def _claim_code(code: str) -> dict | None:
    """Main side: validate + consume a pending code. Returns the pending entry."""
    data = _load_registry()
    now = datetime.now(timezone.utc).timestamp()
    for p in data.get("pending", []):
        if p.get("used"):
            continue
        if now - p.get("created_ts", 0) >= CODE_TTL_SECONDS:
            continue
        if p.get("code_hash") == _hash(code):
            p["used"] = True
            _save_registry(data)
            return p
    return None


def register_satellite(name: str, url: str, secret: str) -> dict:
    """Main side: record a joined satellite (registry: hash only;
    secret: DPAPI-encrypted in satellite_secrets.enc)."""
    data = _load_registry()
    sid = secrets.token_hex(4)
    data["satellites"].append({"id": sid, "name": name, "url": url.rstrip("/"),
                               "secret_hash": _hash(secret),
                               "last_seen": _now(), "status": "unknown"})
    _save_registry(data)
    _store_main_secret(sid, secret)
    return {"ok": True, "id": sid, "name": name}


def list_satellites() -> dict:
    data = _load_registry()
    return {"ok": True, "satellites": [
        {k: v for k, v in s.items() if k != "secret_hash"} for s in data["satellites"]]}


def remove_satellite(sid: str) -> dict:
    data = _load_registry()
    before = len(data["satellites"])
    data["satellites"] = [s for s in data["satellites"] if s.get("id") != sid]
    _save_registry(data)
    return {"ok": len(data["satellites"]) < before, "removed": before - len(data["satellites"])}


def _http(url: str, secret: str, method: str = "GET", body: dict | None = None,
          timeout: int = 10) -> dict:
    raw = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=raw, method=method,
                                 headers={"x-zaky-satellite-secret": secret,
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def satellite_status(sid: str) -> dict:
    """Poll a satellite's /api/supervisor (needs the shared secret)."""
    data = _load_registry()
    sat = next((s for s in data["satellites"] if s.get("id") == sid), None)
    if not sat:
        return {"ok": False, "error": "satellite not found"}
    secret = _load_main_secret(sid)
    if not secret:
        return {"ok": False, "error": "shared secret not available on this machine — re-join from the satellite"}
    try:
        res = _http(sat["url"] + "/api/supervisor", secret)
        sat["last_seen"] = _now()
        sat["status"] = "online"
        _save_registry(data)
        return {"ok": True, "satellite": sat["name"], "remote": res}
    except Exception as exc:
        sat["status"] = "offline"
        _save_registry(data)
        return {"ok": False, "satellite": sat["name"], "error": f"satellite unreachable: {exc}"}


# --- satellite-machine side ------------------------------------------------
def _lan_url(port: int = 3000) -> str:
    """Best-effort LAN URL of this machine (no external call)."""
    import socket
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return f"http://{ip}:{port}"
    except Exception:
        return f"http://localhost:{port}"


def join(main_url: str, code: str, name: str, url: str | None = None) -> dict:
    """Satellite side: exchange the pairing code for a shared secret.

    The main dashboard must have created the code (create-code). This
    function calls the main machine's /api/satellites/join endpoint,
    which validates + consumes the code and registers this satellite
    (storing the secret DPAPI-encrypted on the main machine).
    """
    secret = secrets.token_urlsafe(32)
    payload = {"code": code, "name": name, "secret": secret,
               "url": url or _lan_url()}
    try:
        res = _http(main_url.rstrip("/") + "/api/satellites/join", "",
                    method="POST", body=payload, timeout=15)
    except Exception as exc:
        return {"ok": False, "error": f"could not reach the main dashboard: {exc}"}
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error", "join rejected")}
    _save_secret(secret)
    return {"ok": True, "name": name, "main": main_url,
            "note": "Joined. This satellite now accepts supervisor calls from the main dashboard with the shared secret."}


def leave() -> dict:
    """Satellite side: forget the shared secret (main must also remove it)."""
    try:
        SECRET_PATH.unlink()
    except FileNotFoundError:
        pass
    return {"ok": True, "note": "Secret forgotten. Also remove this satellite on the main dashboard."}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah satellite agents (#183)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("create-code"); p.add_argument("--name", required=True)
    sub.add_parser("list")
    p = sub.add_parser("remove"); p.add_argument("--id", required=True)
    p = sub.add_parser("status"); p.add_argument("--id", required=True)
    p = sub.add_parser("call"); p.add_argument("--id", required=True)
    p.add_argument("--path", default="/api/supervisor"); p.add_argument("--method", default="GET")
    # join-accept: main-machine side of a satellite join. Reads ONE JSON
    # object from stdin {code, name, secret, url} (secret NEVER on argv —
    # argv is visible in the process list). Validates + consumes the
    # one-time code, then registers the satellite.
    sub.add_parser("join-accept")
    p = sub.add_parser("join"); p.add_argument("--main", required=True)
    p.add_argument("--code", required=True); p.add_argument("--name", default="satellite")
    p.add_argument("--url", default=None, help="this satellite's LAN URL, e.g. http://192.168.1.20:3000 (auto-detected when omitted)")
    sub.add_parser("leave")
    args = ap.parse_args(argv)
    if args.cmd == "join-accept":
        try:
            req = json.loads(sys.stdin.read() or "{}")
        except Exception:
            print(json.dumps({"ok": False, "error": "bad json on stdin"}))
            return 1
        code = str(req.get("code") or "")
        secret = str(req.get("secret") or "")
        name = str(req.get("name") or "satellite")
        url = str(req.get("url") or "")
        if not code or not secret or not url:
            print(json.dumps({"ok": False, "error": "code, secret and url are required"}))
            return 1
        claimed = _claim_code(code)
        if not claimed:
            print(json.dumps({"ok": False, "error": "invalid or expired pairing code"}))
            return 1
        print(json.dumps(register_satellite(claimed.get("name") or name, url, secret), ensure_ascii=False))
        return 0
    if args.cmd == "create-code":
        print(json.dumps(create_code(args.name), ensure_ascii=False))
    elif args.cmd == "list":
        print(json.dumps(list_satellites(), ensure_ascii=False, indent=2))
    elif args.cmd == "remove":
        print(json.dumps(remove_satellite(args.id), ensure_ascii=False))
    elif args.cmd == "status":
        print(json.dumps(satellite_status(args.id), ensure_ascii=False))
    elif args.cmd == "call":
        data = _load_registry()
        sat = next((s for s in data["satellites"] if s.get("id") == args.id), None)
        if not sat:
            print(json.dumps({"ok": False, "error": "satellite not found"}))
            return 1
        secret = _load_main_secret(args.id)
        if not secret:
            print(json.dumps({"ok": False, "error": "shared secret not available on this machine"}))
            return 1
        try:
            print(json.dumps(_http(sat["url"] + args.path, secret, method=args.method), ensure_ascii=False))
        except Exception as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
    elif args.cmd == "join":
        print(json.dumps(join(args.main, args.code, args.name, args.url), ensure_ascii=False))
    elif args.cmd == "leave":
        print(json.dumps(leave(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
