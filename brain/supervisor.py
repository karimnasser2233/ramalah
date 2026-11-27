#!/usr/bin/env python3
"""Ramalah process supervisor — Batch G, v3c #140 + #141.

Boring and reliable on purpose. Starts/stops/restarts Ramalah components
with REAL PIDs (no fire-and-forget .bat spawns), refuses to start a
duplicate (checks the recorded PID is alive first), and watches the brain:
every 60 seconds it probes the brain health endpoint and restarts it if
down, backing off after repeated failures and logging a Telegram alert
after the third failed restart in an hour instead of looping forever.

State: brain/supervisor.json  {components: {name: {pid, started_at,
command, status, restarts_1h: [...]}}}
Heartbeats: brain/heartbeats/<component>.json  {pid, started_at,
last_seen, status} — the dashboard /api/status route reads these
(v3c #139) so it can report running / stopped / stale, never 'on-demand'.

Components (command = direct Python, so the PID is the real process —
NOT a cmd.exe wrapper whose PID would be useless):
  brain       python brain/zaky_brain_server.py            (health: :8000/)
  orb         npm start in orb-ui (production build; --allow-dev
              falls back to `npm run dev` with a warning)
  voice       python voice/voice_loop.py --loop (PYTHONPATH=calls)
  gestures    python gestures/gesture_control.py --camera 0
  receptionist python calls/zaky_receptionist.py
  discord     python channels/discord_bot.py
  slack       python channels/slack_bot.py
  alerts      python alerts/zaky_alerts.py
  calls       python calls/call_agent.py --live (needs Phone Link audio;
              start from the dashboard only when a call is active)

Windows: Popen with CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS, logs to
brain/supervisor-<component>.log. POSIX (this VM): start_new_session=True.
PID-alive: os.kill(pid, 0) on POSIX; OpenProcess via ctypes on Windows;
fallback: `tasklist /FI "PID eq N"` parsing.

CLI (JSON on stdout, so the /api/supervisor route can proxy it):
    python brain/supervisor.py status [component]
    python brain/supervisor.py start <component> [--allow-dev]
    python brain/supervisor.py stop <component>
    python brain/supervisor.py restart <component>
    python brain/supervisor.py watch [--interval 60]   (the 5-min schtasks loop)
    python brain/supervisor.py heartbeat <component>   (write a heartbeat line)
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
JARVIS_ROOT = SCRIPT_DIR.parent
STATE_PATH = SCRIPT_DIR / "supervisor.json"
HEARTBEAT_DIR = SCRIPT_DIR / "heartbeats"
BRAIN_HEALTH_URL = "http://127.0.0.1:8000/"
MAX_RESTARTS_PER_HOUR = 3   # brain watch() budget (legacy single-component)
WATCH_INTERVAL = 60
# Self-healing watchdog (#180): per-component budget, 10-minute window.
WATCHDOG_MAX_RESTARTS = 5
WATCHDOG_WINDOW_SECONDS = 600
WATCHDOG_INTERVAL = 15  # seconds between watchdog passes (crash -> restart within seconds)


def _emit(component: str, action: str, detail: str = "", ok: bool = True) -> None:
    """Best-effort event onto the live action feed (#178). Never raises."""
    try:
        sys.path.insert(0, str(SCRIPT_DIR))
        import action_feed
        action_feed.emit("supervisor", action, detail, target=component, ok=ok)
    except Exception:
        pass

COMPONENTS: dict[str, dict] = {
    "brain": {"argv": [sys.executable, "brain/zaky_brain_server.py"],
              "cwd": ".", "health": BRAIN_HEALTH_URL},
    "orb": {"argv": None, "cwd": "orb-ui", "health": "http://127.0.0.1:3000/"},
    "voice": {"argv": [sys.executable, "voice/voice_loop.py", "--loop"],
              "cwd": ".", "env": {"PYTHONPATH": "calls", "RAMALAH_BRAIN_MODULE": "zaky_brain_voice"}},
    "gestures": {"argv": [sys.executable, "gestures/gesture_control.py", "--camera", "0"],
                 "cwd": ".", "env": {}},
    "receptionist": {"argv": [sys.executable, "calls/zaky_receptionist.py"], "cwd": "."},
    "discord": {"argv": [sys.executable, "channels/discord_bot.py"], "cwd": "."},
    "slack": {"argv": [sys.executable, "channels/slack_bot.py"], "cwd": "."},
    "alerts": {"argv": [sys.executable, "alerts/zaky_alerts.py"], "cwd": "."},
    "calls": {"argv": [sys.executable, "calls/call_agent.py", "--live",
                       "--input-device", "CABLE Output",
                       "--output-device", "CABLE Input"], "cwd": "."},
    # Telegram gateway = the Hermes gateway process. Started via the
    # `hermes` CLI when it is on PATH; health = process alive (there is
    # no local HTTP health endpoint for the gateway — the honest probe
    # is "process running + bot answers in Telegram").
    "gateway": {"argv": None, "cwd": ".", "hermes": True},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def pid_alive(pid: int) -> bool:
    """True only if the process with this PID is really running."""
    if not pid:
        return False
    if os.name == "nt":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            kernel32.CloseHandle(handle)
            return True
        except Exception:
            pass
        try:
            r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                               capture_output=True, text=True, timeout=10)
            return str(pid) in r.stdout
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"components": {}}


def _save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _heartbeat(name: str, pid: int | None, status: str) -> None:
    HEARTBEAT_DIR.mkdir(parents=True, exist_ok=True)
    (HEARTBEAT_DIR / f"{name}.json").write_text(json.dumps(
        {"component": name, "pid": pid, "status": status,
         "last_seen": _now(),
         "started_at": (_load_state()["components"].get(name) or {}).get("started_at")},
        indent=2), encoding="utf-8")


def _log(name: str, msg: str) -> None:
    p = SCRIPT_DIR / "supervisor.log"
    with p.open("a", encoding="utf-8") as f:
        f.write(f"{_now()} [{name}] {msg}\n")


def _scan_cmdlines() -> list[tuple[int, str]]:
    """All running processes as (pid, command line) — one CIM/ps query.

    Same technique as brain/diagnosis.py _process_running: tasklist shows
    image names only and never matches script names, so the full command
    line is read via PowerShell CIM (Windows) or ps (Linux). Never raises.
    """
    out: list[tuple[int, str]] = []
    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Process | "
                 "Select-Object Id,CommandLine | ConvertTo-Json -Compress"],
                capture_output=True, text=True, errors="replace", timeout=20)
            parsed = json.loads(proc.stdout)
            items = parsed if isinstance(parsed, list) else [parsed]
            for it in items:
                if it and it.get("CommandLine"):
                    out.append((int(it["Id"]), str(it["CommandLine"])))
        except Exception:
            pass
        return out
    try:
        proc = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True,
                              text=True, errors="replace", timeout=10)
        for line in proc.stdout.splitlines()[1:]:
            parts = line.strip().split(None, 1)
            if len(parts) == 2:
                out.append((int(parts[0]), parts[1]))
    except Exception:
        pass
    return out


_SCAN_PATTERNS = {
    "voice": ["voice_loop.py"],
    "gestures": ["gesture_control.py"],
    "calls": ["call_agent.py"],
    "receptionist": ["zaky_receptionist.py"],
    "gateway": ["hermes", "gateway"],
    "brain": ["zaky_brain_server.py"],
    "discord": ["discord_bot.py"],
    "slack": ["slack_bot.py"],
    "alerts": ["zaky_alerts.py"],
}


def _find_running(name: str) -> int | None:
    """PID of an already-running instance started OUTSIDE the supervisor
    (manual .bat, autostart) — the 27 Nov 2026 duplicates. None if absent."""
    patterns = _SCAN_PATTERNS.get(name)
    if not patterns:
        return None
    for pid, cmd in _scan_cmdlines():
        low = cmd.lower()
        if all(p.lower() in low for p in patterns):
            return pid
    return None


def _http_ok(url: str, timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 500
    except Exception:
        return False


def _script_exists(name: str) -> tuple[bool, str]:
    comp = COMPONENTS[name]
    if name == "gateway":
        import shutil
        if shutil.which("hermes"):
            return True, ""
        return False, "hermes CLI not on PATH — install Hermes first (gateway cannot start without it)"
    if name == "orb":
        if (JARVIS_ROOT / "orb-ui" / "package.json").is_file():
            return True, ""
        return False, "orb-ui/package.json not found"
    argv = comp.get("argv") or []
    script = next((a for a in argv if a.endswith(".py")), None)
    if script and not (JARVIS_ROOT / script).is_file():
        return False, f"{script} not found in this tree"
    return True, ""


def status(name: str | None = None) -> dict:
    state = _load_state()
    out = {}
    names = [name] if name else sorted(COMPONENTS)
    for n in names:
        if n not in COMPONENTS:
            out[n] = {"ok": False, "error": "unknown component"}
            continue
        rec = state["components"].get(n) or {}
        pid = rec.get("pid")
        alive = pid_alive(pid) if pid else False
        health = None
        url = COMPONENTS[n].get("health")
        if alive and url:
            health = "ok" if _http_ok(url) else "unreachable"
        out[n] = {"component": n, "running": alive, "pid": pid if alive else None,
                  "started_at": rec.get("started_at") if alive else None,
                  "health": health,
                  "status": "running" if alive else "stopped",
                  "restarts_last_hour": len([t for t in rec.get("restarts_1h", [])
                                             if time.time() - t < 3600])}
    return {"ok": True, "components": out}


def start(name: str, allow_dev: bool = False) -> dict:
    if name not in COMPONENTS:
        return {"ok": False, "error": f"unknown component: {name}"}
    ok, err = _script_exists(name)
    if not ok:
        return {"ok": False, "error": err}
    state = _load_state()
    rec = state["components"].get(name) or {}
    if rec.get("pid") and pid_alive(rec["pid"]):
        return {"ok": False, "error": f"{name} is already running (PID {rec['pid']})",
                "pid": rec["pid"], "already_running": True}
    # Also refuse to double-start a component that is running outside the
    # supervisor (manual .bat / autostart) — its single-instance guard
    # would exit the new copy instantly, which used to look like a crash.
    existing = _find_running(name)
    if existing:
        return {"ok": False,
                "error": f"{name} is already running (PID {existing}) — started outside the supervisor",
                "pid": existing, "already_running": True}
    comp = COMPONENTS[name]
    cwd = JARVIS_ROOT / comp.get("cwd", ".")
    env = dict(os.environ)
    env.update(comp.get("env") or {})
    if name == "gateway":
        argv = ["hermes", "gateway"]
    elif name == "orb":
        npm = "npm.cmd" if os.name == "nt" else "npm"
        has_build = (JARVIS_ROOT / "orb-ui" / ".next").is_dir()
        if has_build:
            argv = [npm, "run", "start"]
        elif allow_dev:
            argv = [npm, "run", "dev"]
        else:
            return {"ok": False,
                    "error": "orb has no production build (.next missing) — run `npm run build` in orb-ui first, or start with --allow-dev (dev server, not for daily use)"}
    else:
        argv = list(comp["argv"])
    logf = open(SCRIPT_DIR / f"supervisor-{name}.log", "ab")
    try:
        kwargs: dict = {"cwd": str(cwd), "env": env,
                        "stdout": logf, "stderr": subprocess.STDOUT}
        if os.name == "nt":
            kwargs["creationflags"] = (subprocess.CREATE_NEW_PROCESS_GROUP
                                       | subprocess.DETACHED_PROCESS)
        else:
            kwargs["start_new_session"] = True
        proc = subprocess.Popen(argv, **kwargs)
    except FileNotFoundError as exc:
        logf.close()
        return {"ok": False, "error": f"could not start {name}: {exc}"}
    finally:
        logf.close()
    # Confirm it did not die instantly (up to 10 s, v3c #141 "started?" check).
    confirmed = False
    for _ in range(20):
        time.sleep(0.5)
        if not pid_alive(proc.pid):
            break
        url = comp.get("health")
        if url and _http_ok(url):
            confirmed = True
            break
        if not url:
            confirmed = True
            break
    state["components"][name] = {"pid": proc.pid, "started_at": _now(),
                                 "command": " ".join(argv),
                                 "status": "running" if confirmed else "starting",
                                 "restarts_1h": rec.get("restarts_1h", []),
                                 "restarts_10m": rec.get("restarts_10m", [])}
    _save_state(state)
    _heartbeat(name, proc.pid, "running" if confirmed else "starting")
    _log(name, f"started PID {proc.pid} confirmed={confirmed}")
    _emit(name, "start", f"started {name} (PID {proc.pid})", ok=confirmed)
    return {"ok": True, "component": name, "pid": proc.pid,
            "confirmed": confirmed,
            "note": None if confirmed else "process is alive but its health endpoint did not answer within 10 s — check the log"}


def stop(name: str) -> dict:
    if name not in COMPONENTS:
        return {"ok": False, "error": f"unknown component: {name}"}
    state = _load_state()
    rec = state["components"].get(name) or {}
    pid = rec.get("pid")
    if not pid or not pid_alive(pid):
        # No supervisor-owned instance — but one may be running outside
        # the supervisor (.bat / autostart); stop that one too, so the
        # dashboard Stop button actually stops the component.
        outside = _find_running(name)
        if outside:
            pid = outside
        else:
            state["components"][name] = {**rec, "pid": None, "status": "stopped"}
            _save_state(state)
            _heartbeat(name, None, "stopped")
            return {"ok": True, "component": name, "stopped": False,
                    "note": "was not running"}
    # Graceful first, then force (v3c #141 graceful-then-force sequence).
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True, timeout=10)
        else:
            os.kill(pid, signal.SIGTERM)
    except Exception as exc:
        return {"ok": False, "error": f"could not stop PID {pid}: {exc}"}
    for _ in range(10):
        time.sleep(0.5)
        if not pid_alive(pid):
            break
    else:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                               capture_output=True, timeout=10)
            else:
                os.kill(pid, signal.SIGKILL)
        except Exception:
            pass
        time.sleep(1)
    alive = pid_alive(pid)
    state["components"][name] = {**rec, "pid": None if not alive else pid,
                                 "status": "stopped" if not alive else "running"}
    _save_state(state)
    _heartbeat(name, None if not alive else pid, "stopped" if not alive else "running")
    _log(name, f"stopped PID {pid} forced={alive is False and True}")
    _emit(name, "stop", f"stopped {name} (PID {pid})", ok=not alive)
    return {"ok": not alive, "component": name, "stopped": not alive,
            "error": None if not alive else f"PID {pid} would not die"}


def restart(name: str, allow_dev: bool = False) -> dict:
    r = stop(name)
    if not r.get("ok"):
        return r
    time.sleep(1)
    return start(name, allow_dev=allow_dev)


def _alert_telegram(text: str) -> None:
    """Best-effort Telegram alert via brain/zaky_notify.py when present."""
    try:
        sys.path.insert(0, str(SCRIPT_DIR))
        import zaky_notify  # type: ignore
        zaky_notify.send_telegram(text)
    except Exception as exc:
        _log("watch", f"telegram alert failed: {exc}")


def _watchdog_check(name: str, state: dict) -> dict:
    """One watchdog pass for ONE component (#180). A component the
    supervisor started (recorded PID) that is now dead gets restarted
    within seconds — up to 5 restarts per 10 minutes, then it is left
    down and Karim gets ONE Telegram alert (no crash loop)."""
    rec = state["components"].get(name) or {}
    pid = rec.get("pid")
    if not pid:
        return {"component": name, "action": "none", "reason": "never started by the supervisor"}
    if pid_alive(pid):
        _heartbeat(name, pid, "running")
        return {"component": name, "action": "none", "reason": "running"}
    restarts = [t for t in rec.get("restarts_10m", [])
                if time.time() - t < WATCHDOG_WINDOW_SECONDS]
    if len(restarts) >= WATCHDOG_MAX_RESTARTS:
        _log("watchdog", f"{name} crashed, restart budget exhausted (5/10 min) — alerting, not looping")
        _emit(name, "crash", f"{name} crashed and hit the restart budget (5 in 10 min) — left down", ok=False)
        _alert_telegram(
            f"⚠️ Ramalah: {name} crashed and I already restarted it 5 times in "
            "10 minutes, so I stopped trying to avoid a crash loop. "
            "Please check the laptop.")
        return {"component": name, "action": "alerted — budget exhausted"}
    _log("watchdog", f"{name} (PID {pid}) died — restarting")
    _emit(name, "crash", f"{name} died (PID {pid}) — restarting", ok=False)
    r = start(name)
    if r.get("ok"):
        restarts.append(time.time())
        state = _load_state()
        state["components"].setdefault(name, {})["restarts_10m"] = restarts
        _save_state(state)
        _alert_telegram(f"🔄 Ramalah: {name} crashed and I restarted it (new PID {r.get('pid')}).")
        return {"component": name, "action": "restarted", "pid": r.get("pid")}
    _log("watchdog", f"{name} restart failed: {r.get('error')}")
    return {"component": name, "action": "restart failed", "error": r.get("error")}


def watchdog_pass() -> dict:
    """One self-healing pass over every supervisor-managed component."""
    state = _load_state()
    results = {}
    # Brain first (health endpoint is the honest probe, not just the PID).
    if not _http_ok(BRAIN_HEALTH_URL):
        results["brain"] = _watchdog_check("brain", state)
    else:
        rec = state["components"].get("brain") or {}
        if rec.get("pid"):
            _heartbeat("brain", rec["pid"], "running")
        results["brain"] = {"component": "brain", "action": "none", "reason": "healthy"}
    for name in sorted(COMPONENTS):
        if name == "brain":
            continue
        results[name] = _watchdog_check(name, _load_state())
    return {"ok": True, "results": results}


def watch(interval: int = WATCH_INTERVAL) -> dict:
    """One watch pass: brain down -> restart (max 3/hour, then alert).

    Kept for the 5-minute schtasks loop; the watchdog (all components,
    15 s passes, 5 restarts/10 min) is watchdog_pass() — run it with
    `supervisor.py watchdog` from the tray/logon task instead.
    """
    state = _load_state()
    rec = state["components"].get("brain") or {}
    brain_up = _http_ok(BRAIN_HEALTH_URL)
    if brain_up:
        if rec.get("pid"):
            _heartbeat("brain", rec["pid"], "running")
        return {"ok": True, "brain": "running", "action": "none"}
    restarts = [t for t in rec.get("restarts_1h", []) if time.time() - t < 3600]
    if len(restarts) >= MAX_RESTARTS_PER_HOUR:
        _log("watch", "brain down, restart budget exhausted (3/hour) — alerting once")
        _alert_telegram(
            "⚠️ Ramalah: the brain server is down and I already tried restarting it "
            "3 times this hour. It will not keep looping — please check the laptop.")
        return {"ok": False, "brain": "down", "action": "alerted — restart budget exhausted"}
    _log("watch", "brain down — restarting")
    r = start("brain")
    if r.get("ok"):
        restarts.append(time.time())
        state = _load_state()
        state["components"].setdefault("brain", {})["restarts_1h"] = restarts
        _save_state(state)
        return {"ok": True, "brain": "restarted", "pid": r.get("pid")}
    _log("watch", f"brain restart failed: {r.get('error')}")
    return {"ok": False, "brain": "down", "action": "restart failed", "error": r.get("error")}


# --- scheduled tasks (#176, Windows-only) -------------------------------
RAMALAH_TASKS = ["Ramalah Brain Server", "Ramalah Orb", "Ramalah Morning Brief",
              "Ramalah Alerts", "Ramalah Nightly Review", "Ramalah Receptionist"]


def list_tasks() -> dict:
    """List Ramalah's scheduled tasks (schtasks). Windows-only."""
    if os.name != "nt":
        return {"ok": False, "available": False,
                "reason": "scheduled tasks are Windows-only (schtasks)"}
    out = []
    for name in RAMALAH_TASKS:
        try:
            r = subprocess.run(["schtasks", "/query", "/TN", name, "/FO", "LIST", "/V"],
                               capture_output=True, text=True, timeout=15)
            if r.returncode != 0:
                out.append({"name": name, "exists": False})
                continue
            status = "unknown"
            for line in (r.stdout or "").splitlines():
                if line.strip().lower().startswith("status:"):
                    status = line.split(":", 1)[1].strip()
            out.append({"name": name, "exists": True, "status": status})
        except Exception as exc:
            out.append({"name": name, "exists": False, "error": str(exc)})
    return {"ok": True, "available": True, "tasks": out}


def set_task_enabled(name: str, enable: bool) -> dict:
    """Enable/disable one Ramalah scheduled task (schtasks /change)."""
    if os.name != "nt":
        return {"ok": False, "error": "scheduled tasks are Windows-only"}
    if name not in RAMALAH_TASKS:
        return {"ok": False, "error": f"unknown task: {name}"}
    try:
        r = subprocess.run(["schtasks", "/change", "/TN", name,
                            "/ENABLE" if enable else "/DISABLE"],
                           capture_output=True, text=True, timeout=15)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    ok = r.returncode == 0
    _emit("supervisor", "task-enable" if enable else "task-disable",
          f"{'enabled' if enable else 'disabled'} scheduled task {name}", ok=ok)
    return {"ok": ok, "task": name, "enabled": enable,
            "error": None if ok else (r.stderr or r.stdout or "schtasks failed").strip()}


def component_logs(name: str, lines: int = 100) -> dict:
    """Tail of a component's supervisor log (what the dashboard shows)."""
    if name not in COMPONENTS:
        return {"ok": False, "error": f"unknown component: {name}"}
    logf = SCRIPT_DIR / f"supervisor-{name}.log"
    if not logf.is_file():
        return {"ok": True, "component": name, "lines": [],
                "note": "no log yet — start the component once and its output lands here"}
    try:
        raw = logf.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "component": name, "lines": raw[-lines:],
            "total_lines": len(raw)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ramalah process supervisor (#140/#141)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("status"); p.add_argument("component", nargs="?")
    p = sub.add_parser("start"); p.add_argument("component"); p.add_argument("--allow-dev", action="store_true")
    p = sub.add_parser("stop"); p.add_argument("component")
    p = sub.add_parser("restart"); p.add_argument("component"); p.add_argument("--allow-dev", action="store_true")
    p = sub.add_parser("watch"); p.add_argument("--interval", type=int, default=WATCH_INTERVAL)
    p = sub.add_parser("watchdog"); p.add_argument("--interval", type=int, default=WATCHDOG_INTERVAL)
    p.add_argument("--once", action="store_true", help="one pass, then exit")
    p = sub.add_parser("heartbeat"); p.add_argument("component")
    p = sub.add_parser("logs"); p.add_argument("component"); p.add_argument("--lines", type=int, default=100)
    sub.add_parser("tasks")
    p = sub.add_parser("task-enable"); p.add_argument("task")
    p = sub.add_parser("task-disable"); p.add_argument("task")
    args = ap.parse_args(argv)
    if args.cmd == "status":
        print(json.dumps(status(args.component), ensure_ascii=False))
    elif args.cmd == "start":
        print(json.dumps(start(args.component, args.allow_dev), ensure_ascii=False))
    elif args.cmd == "stop":
        print(json.dumps(stop(args.component), ensure_ascii=False))
    elif args.cmd == "restart":
        print(json.dumps(restart(args.component, args.allow_dev), ensure_ascii=False))
    elif args.cmd == "heartbeat":
        st = status(args.component)
        comp = st["components"].get(args.component, {})
        _heartbeat(args.component, comp.get("pid"), comp.get("status", "unknown"))
        print(json.dumps({"ok": True, "component": args.component}, ensure_ascii=False))
    elif args.cmd == "watch":
        while True:
            print(json.dumps(watch(), ensure_ascii=False), flush=True)
            time.sleep(args.interval)
    elif args.cmd == "watchdog":
        if args.once:
            print(json.dumps(watchdog_pass(), ensure_ascii=False))
        else:
            while True:
                print(json.dumps(watchdog_pass(), ensure_ascii=False), flush=True)
                time.sleep(args.interval)
    elif args.cmd == "logs":
        print(json.dumps(component_logs(args.component, args.lines), ensure_ascii=False))
    elif args.cmd == "tasks":
        print(json.dumps(list_tasks(), ensure_ascii=False))
    elif args.cmd == "task-enable":
        print(json.dumps(set_task_enabled(args.task, True), ensure_ascii=False))
    elif args.cmd == "task-disable":
        print(json.dumps(set_task_enabled(args.task, False), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
