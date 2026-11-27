# -*- coding: utf-8 -*-
"""Ramalah — shared Google auth helper (Gmail + Calendar).

One OAuth flow for both channels. The user signs in with their own
Google account in a browser (Google's own consent screen); Ramalah never
sees or stores the Google password — no password handling by Ramalah,
ever. The OAuth refresh token is stored ENCRYPTED on the device:

  * Windows: Windows DPAPI (CryptProtectData via ctypes) — the key
    lives in the user's Windows account, not in any file Ramalah manages.
  * Elsewhere (Linux VM / test runs): a local file encrypted with a
    machine-derived key (PBKDF2-HMAC-SHA256 over machine-id/hostname)
    + XOR stream + HMAC integrity check. This is obfuscation-grade,
    NOT strong encryption — the token file must still be treated as
    sensitive and is never shipped, never committed, never logged.
  * If the `cryptography` package is installed, Fernet is used
    instead of the XOR fallback (still with a machine-derived key).

Token file: <jarvis-root>/channels/.google_token.enc (NEVER in the
repo, NEVER in the zip — the installer / setup excludes it; see
.ship-only-if-missing rules). No token file == "not connected".

Stdlib only at import time. google-auth / google-api-python-client
are OPTIONAL: importing this module never requires them; functions
that need them return a clear "not installed" dict instead of
raising ImportError.

Scopes (read + draft only — Ramalah never sends mail without approval,
and drafts are created via the Gmail drafts API, not sent):
  Gmail:    https://www.googleapis.com/auth/gmail.readonly
            https://www.googleapis.com/auth/gmail.compose
  Calendar: https://www.googleapis.com/auth/calendar.readonly
            https://www.googleapis.com/auth/calendar.events  (write:
            bookings only — needs a one-time re-consent by Karim;
            read-only keeps working without it)

Setup (Karim, once, on the laptop):
  1. Google Cloud Console -> create a project -> enable Gmail API +
     Google Calendar API -> OAuth consent screen (External, test
     user = karimchat2233@gmail.com) -> create OAuth client ID
     (Desktop app) -> download client_secret.json.
  2. Put client_secret.json next to this file (channels/) — it is
     NOT a token, but keep it out of the repo anyway.
  3. Run: python channels/google_auth.py --authorize gmail calendar
     A browser opens; sign in; paste the code back. The encrypted
     token file is written. Done — no restart needed.
"""

import base64
import hashlib
import hmac
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
_TOKEN_FILE = os.path.join(_HERE, ".google_token.enc")
_CLIENT_SECRET = os.path.join(_HERE, "client_secret.json")

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
]
CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
]
# Write scope for the booking engine (item 187). Kept separate from
# CALENDAR_SCOPES on purpose: nothing requests it until Karim
# re-authorises with --authorize calendar-write (one-time consent on
# Google's own screen). Ramalah never sees the Google password.
CALENDAR_WRITE_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
]
ALL_SCOPES = sorted(set(GMAIL_SCOPES + CALENDAR_SCOPES))

# ---------------------------------------------------------------------------
# Optional google libs — guarded, never required at import.
# ---------------------------------------------------------------------------

try:
    from google.oauth2.credentials import Credentials  # type: ignore
    from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
    _GOOGLE_LIBS = True
except Exception:  # noqa: BLE001 — optional deps
    Credentials = None  # type: ignore
    InstalledAppFlow = None  # type: ignore
    _GOOGLE_LIBS = False


def google_libs_available():
    """True when google-api-python-client + google-auth are installed."""
    return _GOOGLE_LIBS


# ---------------------------------------------------------------------------
# Token encryption
# ---------------------------------------------------------------------------

def _machine_key():
    """32-byte key derived from stable machine facts (never a secret)."""
    facts = []
    for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            with open(path, encoding="utf-8") as fh:
                facts.append(fh.read().strip())
                break
        except OSError:
            continue
    facts.append(os.environ.get("COMPUTERNAME", ""))
    facts.append(os.environ.get("USERNAME", "") or os.environ.get("USER", ""))
    try:
        import socket
        facts.append(socket.gethostname())
    except Exception:  # noqa: BLE001
        pass
    seed = "|".join(facts).encode("utf-8") or b"zaky-fallback-machine"
    return hashlib.pbkdf2_hmac("sha256", seed, b"zaky-google-token-v1",
                               200_000, dklen=32)


def _dpapi_protect(data: bytes):
    """Windows DPAPI protect via ctypes; None when unavailable."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        crypt32 = ctypes.windll.crypt32
        buf = ctypes.create_string_buffer(data, len(data))
        blob_in = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        blob_out = DATA_BLOB()
        if not crypt32.CryptProtectData(ctypes.byref(blob_in), None, None,
                                        None, None, 0, ctypes.byref(blob_out)):
            return None
        out = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        crypt32.LocalFree(blob_out.pbData)
        return b"DPAPI1:" + base64.b64encode(out)
    except Exception:  # noqa: BLE001 — DPAPI unavailable, use fallback
        return None


def _dpapi_unprotect(blob: bytes):
    """Windows DPAPI unprotect; None when unavailable / wrong blob."""
    if os.name != "nt" or not blob.startswith(b"DPAPI1:"):
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = base64.b64decode(blob[len(b"DPAPI1:"):])
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        blob_out = DATA_BLOB()
        if not ctypes.windll.crypt32.CryptUnprotectData(
                ctypes.byref(blob_in), None, None, None, None, 0,
                ctypes.byref(blob_out)):
            return None
        out = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)
        return out
    except Exception:  # noqa: BLE001
        return None


def _xor_crypt(data: bytes, key: bytes) -> bytes:
    """PBKDF2-keyed XOR stream + HMAC. Obfuscation-grade fallback only."""
    stream = b""
    counter = 0
    while len(stream) < len(data):
        stream += hmac.new(key, b"zaky-stream-%d" % counter,
                           hashlib.sha256).digest()
        counter += 1
    cipher = bytes(b ^ stream[i] for i, b in enumerate(data))
    tag = hmac.new(key, cipher, hashlib.sha256).digest()
    return b"XOR1:" + base64.b64encode(tag + cipher)


def _xor_decrypt(blob: bytes, key: bytes):
    if not blob.startswith(b"XOR1:"):
        return None
    try:
        raw = base64.b64decode(blob[len(b"XOR1:"):])
        tag, cipher = raw[:32], raw[32:]
        if not hmac.compare_digest(tag, hmac.new(key, cipher, hashlib.sha256).digest()):
            return None
        stream = b""
        counter = 0
        while len(stream) < len(cipher):
            stream += hmac.new(key, b"zaky-stream-%d" % counter,
                               hashlib.sha256).digest()
            counter += 1
        return bytes(b ^ stream[i] for i, b in enumerate(cipher))
    except Exception:  # noqa: BLE001
        return None


def _fernet_available():
    try:
        import cryptography  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def encrypt_token(plain_json: str) -> bytes:
    """Encrypt token JSON for storage. DPAPI > Fernet > XOR fallback."""
    data = plain_json.encode("utf-8")
    protected = _dpapi_protect(data)
    if protected is not None:
        return protected
    if _fernet_available():
        try:
            from cryptography.fernet import Fernet
            key = base64.urlsafe_b64encode(_machine_key())
            return b"FERNET1:" + Fernet(key).encrypt(data)
        except Exception:  # noqa: BLE001
            pass
    return _xor_crypt(data, _machine_key())


def decrypt_token(blob: bytes):
    """Decrypt a stored token blob -> str, or None when unreadable."""
    if blob.startswith(b"DPAPI1:"):
        out = _dpapi_unprotect(blob)
        return out.decode("utf-8") if out else None
    if blob.startswith(b"FERNET1:"):
        try:
            from cryptography.fernet import Fernet
            key = base64.urlsafe_b64encode(_machine_key())
            return Fernet(key).decrypt(blob[len(b"FERNET1:"):]).decode("utf-8")
        except Exception:  # noqa: BLE001
            return None
    if blob.startswith(b"XOR1:"):
        out = _xor_decrypt(blob, _machine_key())
        return out.decode("utf-8") if out else None
    return None


def encryption_method():
    """Which storage method this machine would use (for status output)."""
    if os.name == "nt":
        return "DPAPI (Windows)"
    if _fernet_available():
        return "Fernet (machine-derived key)"
    return "XOR+HMAC fallback (obfuscation-grade — install 'cryptography' for stronger storage)"


# ---------------------------------------------------------------------------
# Token file
# ---------------------------------------------------------------------------

def token_exists():
    return os.path.isfile(_TOKEN_FILE)


def save_token(token_json: str):
    """Write the encrypted token file (0600 where the OS supports it)."""
    with open(_TOKEN_FILE, "wb") as fh:
        fh.write(encrypt_token(token_json))
    try:
        os.chmod(_TOKEN_FILE, 0o600)
    except OSError:
        pass


def load_token_dict():
    """Decrypted token dict, or None (missing / unreadable / corrupt)."""
    try:
        with open(_TOKEN_FILE, "rb") as fh:
            blob = fh.read()
    except OSError:
        return None
    plain = decrypt_token(blob)
    if not plain:
        return None
    try:
        data = json.loads(plain)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def status():
    """Connection status dict — never raises, never leaks token values."""
    if not token_exists():
        return {"ok": False, "connected": False,
                "error": "not connected — no Google account linked yet. "
                         "Run: python channels/google_auth.py --authorize "
                         "gmail calendar (Karim signs in with his own "
                         "Google account; Ramalah never sees the password).",
                "libs_installed": _GOOGLE_LIBS,
                "encryption": encryption_method()}
    data = load_token_dict()
    if not data:
        return {"ok": False, "connected": False,
                "error": "token file exists but cannot be decrypted on "
                         "this machine (wrong machine, or corrupt). "
                         "Re-authorize: python channels/google_auth.py "
                         "--authorize gmail calendar",
                "libs_installed": _GOOGLE_LIBS,
                "encryption": encryption_method()}
    return {"ok": True, "connected": True,
            "scopes": data.get("scopes") or [],
            "libs_installed": _GOOGLE_LIBS,
            "encryption": encryption_method(),
            "note": "token stored encrypted on this device only; "
                    "never in the repo, never in the zip."}


def get_credentials(scopes):
    """google.oauth2.credentials.Credentials, or None.

    Returns None (never raises) when: libs missing, no token file,
    token undecryptable, or the stored scopes do not cover `scopes`.
    Callers turn None into a clear 'not connected' message.
    """
    if not _GOOGLE_LIBS:
        return None
    data = load_token_dict()
    if not data:
        return None
    stored = set(data.get("scopes") or [])
    if stored and not set(scopes).issubset(stored):
        return None
    try:
        return Credentials(
            token=data.get("token"),
            refresh_token=data.get("refresh_token"),
            token_uri=data.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=data.get("client_id"),
            client_secret=data.get("client_secret"),
            scopes=list(scopes))
    except Exception:  # noqa: BLE001
        return None


def authorize(scopes):
    """Interactive OAuth flow. ONLY run on Karim's laptop, by Karim.

    Opens Google's consent screen in the browser; Karim signs in;
    the refresh token is saved encrypted. Returns a status dict.
    Never stores a password. Requires google-auth-oauthlib installed
    and channels/client_secret.json present.
    """
    if not _GOOGLE_LIBS:
        return {"ok": False, "error": "google-api-python-client / "
                "google-auth-oauthlib not installed — pip install "
                "google-api-python-client google-auth-oauthlib "
                "google-auth-httplib2 (free, no account needed)."}
    if not os.path.isfile(_CLIENT_SECRET):
        return {"ok": False, "error": "client_secret.json missing from "
                "channels/ — create a Desktop-app OAuth client in "
                "Google Cloud Console and download it there (Karim's "
                "Google account; free)."}
    try:
        flow = InstalledAppFlow.from_client_secrets_file(
            _CLIENT_SECRET, list(scopes))
        creds = flow.run_local_server(port=0)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "authorization failed: %s" % exc}
    existing = load_token_dict() or {}
    merged_scopes = sorted(set(existing.get("scopes") or []) | set(scopes))
    payload = {
        "token": creds.token,
        "refresh_token": creds.refresh_token or existing.get("refresh_token"),
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": merged_scopes,
    }
    save_token(json.dumps(payload, ensure_ascii=False))
    return {"ok": True, "connected": True, "scopes": merged_scopes,
            "encryption": encryption_method()}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah Google auth (Gmail + Calendar).")
    ap.add_argument("--authorize", nargs="*", default=[],
                    help="services to authorize: gmail calendar calendar-write (default: gmail calendar)")
    ap.add_argument("--status", action="store_true", help="show connection status")
    args = ap.parse_args(argv)
    if args.status or not args.authorize:
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    wanted = set(x.lower() for x in args.authorize) or {"gmail", "calendar"}
    scopes = []
    if "gmail" in wanted:
        scopes += GMAIL_SCOPES
    if "calendar" in wanted:
        scopes += CALENDAR_SCOPES
    if "calendar-write" in wanted:
        scopes += CALENDAR_WRITE_SCOPES
    if not scopes:
        print("unknown service — use: gmail calendar calendar-write")
        return 1
    result = authorize(sorted(set(scopes)))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
