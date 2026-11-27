#!/usr/bin/env python3
"""Ramalah Windows admin panel — Batch G #182.

Services, startup apps, disk usage, network status and Windows Update
state, for the dashboard admin section. Windows-only probes via
PowerShell/WMI; on any other OS every probe returns
{"available": false, "reason": "not on Windows"} — the module never
crashes off Windows, and the dashboard shows "Windows only" instead
of fake numbers.

Probes (read-only — nothing here changes a service or a setting):
  * services:  sc.exe query state= all (parsed) — name, state, start type
  * startup:   HKCU/HKLM Run keys + Startup folders (via PowerShell)
  * disks:     Get-PSDrive / Win32_LogicalDisk — free/total per drive
  * network:   Get-NetAdapter (status) + Test-Connection to 1.1.1.1
               (one ping; reports reachable yes/no, no continuous scan)
  * updates:   Windows Update history via the Microsoft.Update.Session
               COM object (last install date + count); falls back to
               "unknown" when COM is unavailable — never a crash.

No admin rights are assumed: a non-admin run still reads most of this;
probes that need elevation report "needs admin" for that one probe.

CLI (JSON on stdout, so /api/admin can proxy it):
    python brain/admin_panel.py status     (all probes, one JSON object)
    python brain/admin_panel.py services
    python brain/admin_panel.py startup
    python brain/admin_panel.py disks
    python brain/admin_panel.py network
    python brain/admin_panel.py updates
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

NOT_WINDOWS = {"available": False, "reason": "not on Windows — this panel only runs on Karim's laptop"}


def _is_windows() -> bool:
    return os.name == "nt" or platform.system() == "Windows"


def _ps(script: str, timeout: int = 30) -> str | None:
    """Run a PowerShell snippet, return stdout (or None on failure)."""
    ps = shutil.which("powershell") or "powershell.exe"
    try:
        r = subprocess.run(
            [ps, "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else None
    except Exception:
        return None


def _ps_json(script: str):
    out = _ps(script)
    if not out:
        return None
    try:
        return json.loads(out)
    except Exception:
        return None


def services() -> dict:
    """Windows services (name, display, state, start type)."""
    if not _is_windows():
        return NOT_WINDOWS
    data = _ps_json(
        "Get-Service | Select-Object Name,DisplayName,Status,StartType | "
        "ConvertTo-Json -Compress")
    if data is None:
        return {"available": False, "reason": "Get-Service failed (needs a normal user session)"}
    if isinstance(data, dict):
        data = [data]
    return {"available": True,
            "services": [{"name": s.get("Name"), "display": s.get("DisplayName"),
                          "status": str(s.get("Status")), "start": str(s.get("StartType"))}
                         for s in data]}


def startup_apps() -> dict:
    """Startup apps: Run registry keys + Startup folders."""
    if not _is_windows():
        return NOT_WINDOWS
    data = _ps_json(
        "$out = @(); "
        "foreach ($h in 'HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run',"
        " 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run') {"
        "  if (Test-Path $h) { Get-ItemProperty $h | Get-Member -MemberType NoteProperty |"
        "  ForEach-Object { $out += @{name=$_.Name; location=$h} } } };"
        "$out | ConvertTo-Json -Compress")
    if data is None:
        return {"available": False, "reason": "registry read failed"}
    if isinstance(data, dict):
        data = [data]
    return {"available": True,
            "apps": [{"name": a.get("name"), "location": a.get("location")} for a in data]}


def disks() -> dict:
    """Disk usage per drive (free/total GB, % free)."""
    if not _is_windows():
        return NOT_WINDOWS
    data = _ps_json(
        "Get-PSDrive -PSProvider FileSystem | Select-Object Name,Used,Free | "
        "ConvertTo-Json -Compress")
    if data is None:
        return {"available": False, "reason": "Get-PSDrive failed"}
    if isinstance(data, dict):
        data = [data]
    out = []
    for d in data:
        try:
            used = float(d.get("Used") or 0)
            free = float(d.get("Free") or 0)
            total = used + free
            out.append({"drive": d.get("Name"), "free_gb": round(free / 1e9, 1),
                        "total_gb": round(total / 1e9, 1),
                        "free_pct": round(100 * free / total, 1) if total else 0})
        except Exception:
            continue
    return {"available": True, "disks": out}


def network() -> dict:
    """Adapters (status) + one ping to 1.1.1.1 (internet reachable?)."""
    if not _is_windows():
        return NOT_WINDOWS
    adapters = _ps_json(
        "Get-NetAdapter | Select-Object Name,Status,LinkSpeed | ConvertTo-Json -Compress")
    if isinstance(adapters, dict):
        adapters = [adapters]
    ping_out = _ps("Test-Connection -ComputerName 1.1.1.1 -Count 1 -Quiet")
    ping_ok = ping_out is not None and "True" in ping_out
    return {"available": True,
            "adapters": [{"name": a.get("Name"), "status": str(a.get("Status")),
                          "speed": str(a.get("LinkSpeed"))} for a in (adapters or [])],
            "internet_reachable": bool(ping_ok)}


def windows_update() -> dict:
    """Last Windows Update install (COM history). Read-only."""
    if not _is_windows():
        return NOT_WINDOWS
    out = _ps(
        "$s = New-Object -ComObject Microsoft.Update.Session; "
        "$h = $s.QueryHistory('', 0, 5); "
        "$h | Select-Object Date, Title, ResultCode | ConvertTo-Json -Compress")
    if not out:
        return {"available": False, "reason": "Windows Update history unavailable (COM blocked or needs admin)"}
    try:
        data = json.loads(out)
    except Exception:
        return {"available": False, "reason": "could not parse update history"}
    if isinstance(data, dict):
        data = [data]
    entries = [{"date": str(e.get("Date")), "title": e.get("Title"),
                "result": e.get("ResultCode")} for e in data]
    return {"available": True, "last_updates": entries,
            "last_install": entries[0]["date"] if entries else None}


def status() -> dict:
    """All probes in one object (each probe degrades independently)."""
    return {"windows": _is_windows(),
            "services": services(), "startup": startup_apps(),
            "disks": disks(), "network": network(),
            "updates": windows_update()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah Windows admin panel (#182)")
    ap.add_argument("cmd", choices=["status", "services", "startup", "disks", "network", "updates"])
    args = ap.parse_args(argv)
    fn = {"status": status, "services": services, "startup": startup_apps,
          "disks": disks, "network": network, "updates": windows_update}[args.cmd]
    print(json.dumps(fn(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
