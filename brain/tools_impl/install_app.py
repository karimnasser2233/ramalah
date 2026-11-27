"""Brain tool impl: install_app (Batch B, v3b).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Never raises. No secrets, no keys, no payments. Windows-only parts
report that plainly on other platforms instead of crashing.
"""
import os
import re
import subprocess

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{1,80}$")


def run(args, ctx=None):
    args = args or {}
    if os.name != "nt":
        return {"ok": False,
                "error": "install_app is Windows-only (winget). This "
                         "machine is not Windows.", "result": None}
    app = str(args.get("app") or "").strip()
    if not app:
        return {"ok": False, "error": "install_app needs an app id or name",
                "result": None}
    # Official sources / winget only. Reject anything that could
    # smuggle a second command through (no shell=True is used either).
    if _ID_RE.match(app) and "." in app:
        cmd = ["winget", "install", "--id", app, "--exact",
               "--accept-source-agreements", "--accept-package-agreements"]
    elif _NAME_RE.match(app):
        cmd = ["winget", "install", "--name", app,
               "--accept-source-agreements", "--accept-package-agreements"]
    else:
        return {"ok": False,
                "error": "unsafe app name %r — use a winget id "
                         "(e.g. VideoLAN.VLC) or a plain app name" % app,
                "result": None}
    if args.get("dry_run"):
        return {"ok": True,
                "result": {"dry_run": True, "would_run": " ".join(cmd)},
                "error": None}
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=600)
    except FileNotFoundError:
        return {"ok": False,
                "error": "winget not found — it ships with Windows 10/11 "
                         "(App Installer from the Microsoft Store).",
                "result": None}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "winget install timed out (600s)",
                "result": None}
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()[:2000]
    if proc.returncode != 0:
        return {"ok": False, "error": "winget install failed: %s" % out,
                "result": {"returncode": proc.returncode}}
    return {"ok": True, "result": {"app": app, "output": out,
                                   "returncode": 0}, "error": None}
