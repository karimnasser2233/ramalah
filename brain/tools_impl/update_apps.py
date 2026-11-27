"""Brain tool impl: update_apps (Batch B, v3b).

Contract: run(args, ctx) -> {"ok": bool, "result": ..., "error": ...}.
Never raises. No secrets, no keys, no payments. Windows-only parts
report that plainly on other platforms instead of crashing.
"""
import os
import subprocess


def run(args, ctx=None):
    args = args or {}
    if os.name != "nt":
        return {"ok": False,
                "error": "update_apps is Windows-only (winget). This "
                         "machine is not Windows.", "result": None}
    if args.get("dry_run"):
        cmd = ["winget", "upgrade"]
    else:
        cmd = ["winget", "upgrade", "--all",
               "--accept-source-agreements", "--accept-package-agreements"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=1800)
    except FileNotFoundError:
        return {"ok": False,
                "error": "winget not found — it ships with Windows 10/11 "
                         "(App Installer from the Microsoft Store).",
                "result": None}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "winget upgrade timed out (1800s)",
                "result": None}
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()[:4000]
    if proc.returncode != 0:
        return {"ok": False, "error": "winget upgrade failed: %s" % out,
                "result": {"returncode": proc.returncode}}
    return {"ok": True, "result": {"output": out, "returncode": 0,
                                   "dry_run": bool(args.get("dry_run"))},
            "error": None}
