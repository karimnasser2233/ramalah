"""Ramalah team — 4 specialist agents (Sherif / Mazen / Mo'men / Ahmed).

Karim's team, named by him: Sherif (researcher), Mazen (developer),
Mo'men (content), Ahmed (support). Each agent is one JSON file in
brain/agents/:
  {id, name, name_ar, role, system_prompt, tools_allowed, model, skills}
The roster is SCANNED from brain/agents/*.json at import time — no
hardcoded roster (v3c #102 follow-up; the old scout/tom/eva/sarah
roster is archived in brain/agents/archive/).

Delegation runs the agent through the main brain (zaky_brain.respond)
with ONLY that agent's tools allowed and the agent's own system
prompt — the restriction is enforced in the brain itself
(tools_allowed threading), not just by asking nicely. A
tools_allowed of ["default"] (legacy seed value) means "no
restriction" — real tool names are required to restrict.

CLI (used by the dashboard Team section):
  python brain/team.py --agent <name> --task "<task>"  -> one JSON line
  python brain/team.py --list                         -> agents as JSON
Every delegation is appended to brain/team/log.json.

Note on `model`: the field records the agent's preferred model
(roster.json). The brain currently answers every delegation on the
configured chain (model.json primary); per-agent model pinning needs
a model override in respond() and is a follow-up, not implemented
here.
"""

import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_JARVIS_ROOT = os.path.dirname(_HERE)
_CALLS_DIR = os.path.join(_JARVIS_ROOT, "calls")
_AGENTS_DIR = os.path.join(_HERE, "agents")
_ACTIVE_FILE = os.path.join(_AGENTS_DIR, "active.json")
_LOG_PATH = os.path.join(_HERE, "team", "log.json")

for _p in (_JARVIS_ROOT, _CALLS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Recursion guard: delegate() runs one level only. If delegate() is
# called while a delegation is already in progress (e.g. a delegated
# agent tries to delegate again), it returns an error string instead
# of recursing.
_DELEGATING = False

_MAX_REPLY_CHARS = 2000
_MAX_NAME_LEN = 50


def _scan_agent_ids():
    """Roster from brain/agents/*.json (sorted). Skips active.json,
    unreadable files, and files whose id does not match the filename.
    Never raises."""
    try:
        ids = []
        for name in sorted(os.listdir(_AGENTS_DIR)):
            if not name.endswith(".json") or name == "active.json":
                continue
            try:
                with open(os.path.join(_AGENTS_DIR, name),
                          encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                continue
            if isinstance(data, dict) and data.get("id") == name[:-5]:
                ids.append(name[:-5])
        return tuple(ids)
    except OSError:
        return ()


def _agent_file(agent_id):
    return os.path.join(_AGENTS_DIR, agent_id + ".json")


def _load_file(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _save_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def _error(message):
    return {"error": message}


def _now_cairo_iso():
    import datetime
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Africa/Cairo")
    except Exception:  # noqa: BLE001
        tz = datetime.timezone(datetime.timedelta(hours=2))
    return datetime.datetime.now(tz).isoformat(timespec="seconds")


def list_agents():
    """All agents as raw dicts (in scanned filename order), skipping
    unreadable files. Returns a list; never raises."""
    agents = []
    for agent_id in _scan_agent_ids():
        try:
            agent = _load_file(_agent_file(agent_id))
        except Exception:  # noqa: BLE001 — a missing agent file is skipped
            continue
        if isinstance(agent, dict) and agent.get("id"):
            agents.append(agent)
    return agents


def load_agent(name_or_id):
    """Load one agent by id, English name or Arabic name
    (case-insensitive). Returns the agent dict, or {"error": ...}
    if not found / unreadable. Never raises."""
    try:
        key = str(name_or_id or "").strip().lower()
        if not key:
            return _error("no agent name given")
        for agent_id in _scan_agent_ids():
            try:
                agent = _load_file(_agent_file(agent_id))
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(agent, dict):
                continue
            candidates = [
                str(agent.get("id", "")).lower(),
                str(agent.get("name", "")).lower(),
                str(agent.get("name_ar", "")).lower(),
            ]
            if key in candidates:
                return agent
        return _error("unknown agent: %s" % name_or_id)
    except Exception as exc:  # noqa: BLE001 — load_agent never raises
        return _error("load_agent failed: %s" % exc)


def get_active():
    """Return the active agent dict, or {"error": ...} if unset/unknown."""
    try:
        data = _load_file(_ACTIVE_FILE)
        active_id = data.get("active", "") if isinstance(data, dict) else ""
    except Exception as exc:  # noqa: BLE001
        return _error("cannot read active agent: %s" % exc)
    if not active_id:
        return _error("no active agent set")
    return load_agent(active_id)


def set_active(name):
    """Set the active agent (by id, English or Arabic name).

    Persists to brain/agents/active.json. Returns the agent dict on
    success, or {"error": ...}. Never raises.
    """
    agent = load_agent(name)
    if "error" in agent:
        return agent
    try:
        _save_json(_ACTIVE_FILE, {"active": agent["id"]})
    except Exception as exc:  # noqa: BLE001
        return _error("cannot save active agent: %s" % exc)
    return agent


def rename_agent(agent_id, new_name):
    """Rename an agent's display name (updates its JSON 'name' field).

    Validates: non-empty, <= 50 chars, no path separators or control
    characters. Returns the updated agent dict, or {"error": ...}.
    Never raises.
    """
    try:
        agent = load_agent(agent_id)
        if "error" in agent:
            return agent
        name = str(new_name or "").strip()
        if not name:
            return _error("new name empty")
        if len(name) > _MAX_NAME_LEN:
            return _error("new name too long (max %d chars)" % _MAX_NAME_LEN)
        if "/" in name or "\\" in name:
            return _error("new name must not contain path separators")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
            return _error("new name must not contain control characters")
        agent["name"] = name
        _save_json(_agent_file(agent["id"]), agent)
        return agent
    except Exception as exc:  # noqa: BLE001 — rename never raises
        return _error("rename_agent failed: %s" % exc)


def _log_delegation(agent, task, summary):
    try:
        os.makedirs(os.path.dirname(_LOG_PATH), exist_ok=True)
        data = {"delegations": []}
        if os.path.isfile(_LOG_PATH):
            with open(_LOG_PATH, encoding="utf-8") as fh:
                data = json.load(fh) or data
        entries = data.setdefault("delegations", [])
        entries.append({"time": _now_cairo_iso(), "agent": agent,
                        "task": str(task)[:500],
                        "result_summary": str(summary)[:500]})
        data["delegations"] = entries[-50:]
        with open(_LOG_PATH, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
    except Exception:  # noqa: BLE001 — logging never breaks a delegation
        pass


def _get_respond():
    """Import respond() from calls/zaky_brain.py (lazy, so the rest of
    this module still works if the brain cannot be imported)."""
    import zaky_brain  # noqa: PLC0415 — lazy import, paths set above

    return zaky_brain.respond


def delegate(agent, task, state=None, brain_respond=None):
    """Ask one team agent to handle a task, via the real brain.

    The agent's system_prompt is passed as system_override and its
    tools_allowed is threaded into respond(), so the restriction is
    enforced by the brain — not just by asking nicely. One level
    only: if a delegation is already in progress, returns an error
    string without recursing. Reply capped at ~2000 chars.
    brain_respond is injectable for tests. Never raises.
    """
    global _DELEGATING
    if _DELEGATING:
        return "delegation already in progress — one level only"
    agent_info = load_agent(agent)
    if "error" in agent_info:
        return "delegate failed: %s" % agent_info["error"]
    task_text = str(task or "").strip()
    if not task_text:
        return "delegate failed: empty task"
    # "default" is a legacy seed placeholder, not a tool — drop it; an
    # empty list after filtering means "no restriction" (None).
    allowed = [t for t in (agent_info.get("tools_allowed") or [])
               if isinstance(t, str) and t and t != "default"]
    tools_allowed = allowed or None
    _DELEGATING = True
    try:
        respond = brain_respond or _get_respond()
    except Exception as exc:  # noqa: BLE001
        _DELEGATING = False
        return "delegate failed: brain unavailable: %s" % exc
    try:
        reply = respond(
            task_text, {}, persona="default",
            tools_allowed=tools_allowed,
            system_override=agent_info.get("system_prompt") or "")
        result = str(reply or "")[:_MAX_REPLY_CHARS]
    except Exception as exc:  # noqa: BLE001 — delegate never raises
        result = "delegate failed: %s" % exc
    finally:
        _DELEGATING = False
    _log_delegation(agent_info.get("name", agent_info["id"]),
                    task_text, result)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ramalah team delegation")
    ap.add_argument("--agent", default="")
    ap.add_argument("--task", default="")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)
    if args.list:
        print(json.dumps({"agents": list_agents()}, ensure_ascii=False))
        return 0
    if not args.agent or not args.task:
        print(json.dumps({"ok": False,
                          "error": "usage: team.py --agent <name> "
                                   "--task \"<task>\""}, ensure_ascii=False))
        return 1
    result = delegate(args.agent, args.task)
    ok = not result.startswith(("delegate failed", "delegation already",
                                "unknown agent", "team unavailable",
                                "agent failed", "no task given"))
    print(json.dumps({"ok": ok, "agent": args.agent.lower(),
                      "result": result}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
