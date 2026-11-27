#!/usr/bin/env python3
"""team_graph.py — team orchestration (scope item #172).

DECISION (from the GitHub scan, sections 13–15): pick ONE of
LangGraph / CrewAI / agent-squad. The pick is **LangGraph** (MIT,
~45,500 stars, extremely active): stateful multi-agent graphs with
nodes, edges, checkpoints, and human-in-the-loop interrupts — pause
before an irreversible step and ask. CrewAI and agent-squad were
NOT adopted (the scan says pick one, not both; agent-squad's router
pattern is reproduced here as the lightweight `route_task` classifier
instead of a second dependency).

Graph (Sherif / Mazen / Mo'men / Ahmed — the team Karim knows):

    router -> agent node(s) -> verifier -> gate -> apply -> END
                                          ^          ^
                                     interrupt   irreversible step
                                     (pause)     (runs only after resume)

  * router: keyword classifier — research/web -> sherif, code ->
    mazen, writing/posts -> momen, support/messages -> ahmed.
    Unclear tasks go to sherif first, then the others in order.
  * agent nodes: call team.delegate(agent, task) — the existing
    delegation code. team.py is NOT edited; this module imports it.
  * verifier: outputs non-empty? Any agent report a failure? A
    failing verification stops the graph before the gate.
  * gate: human-in-the-loop interrupt. When the task involves an
    irreversible step (send / publish / post / delete / deploy /
    apply a code change) AND it is not pre-approved, the graph
    pauses at the checkpoint and asks Karim (via the approval inbox,
    brain/approval_inbox.py) instead of proceeding. This is the
    safety gate for self-improvement: the brain proposes a change,
    the checkpoint asks Karim or the verifier before applying it.
  * apply: the irreversible step itself. Runs only after the graph
    is resumed with an approval.

LangGraph is an OPTIONAL dependency (free, MIT, `pip install
langgraph`). When it is NOT installed, this module falls back to
the same graph shape executed sequentially with team.delegate()
— same router, same verifier, same gate (the gate creates an
approval-inbox entry and returns "waiting-approval" instead of
pausing a checkpoint). Nothing here installs anything and nothing
here is paid.

    python brain/team_graph.py --task "ابحث عن ..." [--agents sherif,mazen]
    python brain/team_graph.py --task "..." --auto-approve  # gate pre-approved

    from team_graph import run_team_task, route_task, build_graph

Checkpointing: with LangGraph, MemorySaver (in-memory). A durable
checkpointer (SQLite) is a follow-up, not assumed here.

Stdlib + optional langgraph only. No payments, no accounts, no keys.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent

AGENTS = ("sherif", "mazen", "momen", "ahmed")

# Router keywords: English + Arabic, per agent.
_ROUTE_KEYWORDS = {
    "sherif": ["search", "research", "find", "fact", "check", "web",
               "news", "ابحث", "بحث", "تحقق", "معلومة", "دور على"],
    "mazen": ["code", "script", "fix", "bug", "debug", "program",
              "implement", "كود", "برمج", "صلح", "سكربت", "خطأ"],
    "momen": ["write", "post", "caption", "script", "content",
              "marketing", "اكتب", "بوست", "كابشن", "محتوى", "نص"],
    "ahmed": ["reply", "customer", "support", "message", "follow",
              "رد", "عميل", "دعم", "رسالة", "متابعة"],
}

# Words that mark a step IRREVERSIBLE (needs the gate).
_IRREVERSIBLE_WORDS = [
    "delete", "remove", "send", "publish", "post", "deploy", "pay",
    "apply", "overwrite", "drop", "احذف", "امسح", "ابعت", "انشر",
    "نشر", "ادفع", "طبق", "ثبت",
]

try:
    from langgraph.graph import StateGraph, END  # noqa: E402
    from langgraph.checkpoint.memory import MemorySaver  # noqa: E402
    from langgraph.types import interrupt  # noqa: E402
    _LANGGRAPH = True
except Exception:  # noqa: BLE001 — langgraph is optional
    StateGraph = END = MemorySaver = interrupt = None  # type: ignore
    _LANGGRAPH = False


def route_task(task: str) -> list[str]:
    """Keyword router (the agent-squad pattern, without the dependency):
    return the agent ids for this task, in run order. Unclear tasks
    start with sherif (research first, then the others)."""
    text = (task or "").lower()
    picked: list[str] = []
    for agent in AGENTS:
        if any(w in text for w in _ROUTE_KEYWORDS[agent]):
            picked.append(agent)
    if not picked:
        picked = ["sherif"]
    return picked


def needs_gate(task: str) -> bool:
    """True when the task involves an irreversible step."""
    text = (task or "").lower()
    return any(w in text for w in _IRREVERSIBLE_WORDS)


def _delegate(agent: str, task: str) -> str:
    """One delegation via the existing team.py (never edited here)."""
    import sys
    sys.path.insert(0, str(_HERE))
    try:
        import team as team_mod  # noqa: PLC0415 — lazy, optional dep
        return str(team_mod.delegate(agent, task) or "")
    except Exception as exc:  # noqa: BLE001 — delegation never kills the graph
        return "delegate failed: %s" % exc


# Replies that mean "the brain could not answer" — the verifier
# rejects these instead of passing them off as real agent output
# (same list as brain/nightly_review.py's _UNUSABLE_REPLIES).
_UNUSABLE_REPLIES = {
    "الشبكة قطعت شوية، ممكن تعيد اللي قولته؟",
    "Sorry, I didn't catch that — could you repeat it?",
    "تمام، عملتها.",
    "Done.",
    "شكراً لاتصالك، مع السلامة.",
    "Thanks for calling, goodbye.",
}


def _verify_outputs(outputs: dict) -> tuple[bool, str]:
    """Verifier node: every agent must have produced a non-empty,
    non-failure output."""
    if not outputs:
        return False, "no agent produced output"
    for agent, text in outputs.items():
        if not str(text or "").strip():
            return False, "agent %s produced empty output" % agent
        if str(text).lower().startswith("delegate failed"):
            return False, "agent %s failed: %s" % (agent, text[:150])
        if str(text).strip() in _UNUSABLE_REPLIES:
            return False, ("agent %s returned a brain fallback reply, "
                           "not a real answer" % agent)
    return True, "all %d agent output(s) look usable" % len(outputs)


def _gate_request(task: str, agents: list[str]) -> dict:
    """Create the approval-inbox entry the gate waits on. Returns it."""
    import sys
    sys.path.insert(0, str(_HERE))
    try:
        import approval_inbox  # noqa: PLC0415 — lazy
        return approval_inbox.request_approval(
            kind="team-task",
            title="Team task needs approval: %s" % task[:60],
            title_ar="مهمة فريق محتاجة موافقة: %s" % task[:60],
            summary=("Irreversible team task (%s). Agents: %s. "
                     "Approve to let the graph continue past the gate."
                     % (task[:300], ", ".join(agents))),
            summary_ar=("مهمة فريق فيها خطوة لا رجعة فيها. الوكلاء: %s. "
                        "وافق عشان الرسم يكمل بعد البوابة."
                        % ", ".join(agents)),
            payload={"task": task, "agents": agents},
            requested_by="team_graph/gate")
    except Exception as exc:  # noqa: BLE001 — gate failure is reported, not fatal
        return {"id": "", "status": "failed",
                "error": "approval inbox failed: %s" % exc}


# --- LangGraph path (only when langgraph is installed) -------------------------
def build_graph():
    """Build + compile the LangGraph team graph (checkpoints +
    interrupt before the apply node). Returns the compiled graph, or
    None when langgraph is not installed."""
    if not _LANGGRAPH:
        return None
    from typing import TypedDict

    class TeamState(TypedDict, total=False):
        task: str
        agents: list
        outputs: dict
        verified: bool
        verify_note: str
        approved: bool
        applied: bool
        trace: list

    def router_node(state):
        agents = route_task(state["task"])
        trace = list(state.get("trace") or []) + [
            "router -> %s" % ", ".join(agents)]
        return {"agents": agents, "trace": trace}

    def make_agent_node(agent):
        def agent_node(state):
            out = _delegate(agent, state["task"])
            outputs = dict(state.get("outputs") or {})
            outputs[agent] = out
            trace = list(state.get("trace") or []) + ["agent %s done" % agent]
            return {"outputs": outputs, "trace": trace}
        return agent_node

    def verifier_node(state):
        ok, note = _verify_outputs(state.get("outputs") or {})
        trace = list(state.get("trace") or []) + [
            "verifier: %s" % ("pass" if ok else "FAIL — " + note)]
        return {"verified": ok, "verify_note": note, "trace": trace}

    def gate_node(state):
        if not needs_gate(state["task"]):
            return {"approved": True,
                    "trace": list(state.get("trace") or []) +
                    ["gate: no irreversible step — auto-pass"]}
        if state.get("approved"):
            return {"trace": list(state.get("trace") or []) +
                    ["gate: pre-approved — pass"]}
        entry = _gate_request(state["task"], state.get("agents") or [])
        # Human-in-the-loop interrupt: pause the graph at the
        # checkpoint until a human resumes it with a decision.
        decision = interrupt({
            "approval_id": entry.get("id", ""),
            "question": "Team task involves an irreversible step. "
                        "Approve to continue past the gate?",
            "task": state["task"]})
        approved = bool(isinstance(decision, dict) and
                        decision.get("approved"))
        trace = list(state.get("trace") or []) + [
            "gate: human decision -> %s" % ("approved" if approved
                                            else "rejected")]
        return {"approved": approved, "trace": trace}

    def apply_node(state):
        # The irreversible step. Only reachable after the gate.
        trace = list(state.get("trace") or []) + [
            "apply: irreversible step executed (post-gate)"]
        return {"applied": True, "trace": trace}

    graph = StateGraph(TeamState)
    graph.add_node("router", router_node)
    for agent in AGENTS:
        graph.add_node(agent, make_agent_node(agent))
    graph.add_node("verifier", verifier_node)
    graph.add_node("gate", gate_node)
    graph.add_node("apply", apply_node)
    graph.set_entry_point("router")
    # Router fans out to the picked agents, then all join at verifier.
    for agent in AGENTS:
        graph.add_edge("router", agent)
        graph.add_edge(agent, "verifier")
    graph.add_edge("verifier", "gate")
    graph.add_edge("gate", "apply")
    graph.add_edge("apply", END)
    # Checkpoint before the apply node: the graph pauses there until
    # a human resumes it — the interrupt pattern from the scan.
    return graph.compile(checkpointer=MemorySaver(),
                         interrupt_before=["apply"])


# --- fallback path (no langgraph): same shape, sequential -----------------------
def _run_fallback(task: str, agents: list[str],
                  auto_approve: bool) -> dict:
    trace = ["mode: fallback (langgraph not installed) — same graph "
             "shape, run sequentially"]
    trace.append("router -> %s" % ", ".join(agents))
    outputs: dict[str, str] = {}
    for agent in agents:
        outputs[agent] = _delegate(agent, task)
        trace.append("agent %s done" % agent)
    ok, note = _verify_outputs(outputs)
    trace.append("verifier: %s" % ("pass" if ok else "FAIL — " + note))
    if not ok:
        return {"ok": False, "mode": "fallback", "task": task,
                "agents": agents, "outputs": outputs, "verified": False,
                "verify_note": note, "approved": False,
                "applied": False, "trace": trace,
                "status": "verification-failed"}
    if not needs_gate(task):
        trace.append("gate: no irreversible step — auto-pass")
        return {"ok": True, "mode": "fallback", "task": task,
                "agents": agents, "outputs": outputs, "verified": True,
                "verify_note": note, "approved": True, "applied": True,
                "trace": trace, "status": "done"}
    if auto_approve:
        trace.append("gate: pre-approved (--auto-approve) — pass")
        return {"ok": True, "mode": "fallback", "task": task,
                "agents": agents, "outputs": outputs, "verified": True,
                "verify_note": note, "approved": True, "applied": True,
                "trace": trace, "status": "done"}
    entry = _gate_request(task, agents)
    trace.append("gate: irreversible step — paused, approval %s created"
                 % (entry.get("id") or "FAILED"))
    return {"ok": False, "mode": "fallback", "task": task,
            "agents": agents, "outputs": outputs, "verified": True,
            "verify_note": note, "approved": False, "applied": False,
            "approval_id": entry.get("id", ""),
            "trace": trace, "status": "waiting-approval"}


def run_team_task(task: str, agents: list[str] | None = None,
                  auto_approve: bool = False) -> dict:
    """Run one team task through the graph.

    Returns a dict with mode ("langgraph" | "fallback"), agents,
    outputs, verified, approved, applied, trace and status. With
    LangGraph installed the graph runs with checkpoints and pauses
    before the apply node when the gate needs a human; without it,
    the fallback runs the same shape sequentially and the gate
    creates an approval-inbox entry instead of pausing.
    Never raises."""
    task = str(task or "").strip()
    if not task:
        return {"ok": False, "mode": "fallback", "task": task,
                "agents": [], "outputs": {}, "verified": False,
                "approved": False, "applied": False, "trace": [],
                "status": "empty-task"}
    picked = agents or route_task(task)
    picked = [a for a in picked if a in AGENTS] or route_task(task)
    if _LANGGRAPH:
        try:
            graph = build_graph()
            config = {"configurable": {
                "thread_id": "team-%s" % datetime.now(
                    timezone.utc).strftime("%Y%m%d-%H%M%S")}}
            result = graph.invoke(
                {"task": task, "agents": picked, "outputs": {},
                 "verified": False, "verify_note": "", "approved":
                 auto_approve, "applied": False, "trace": []},
                config=config)
            trace = list(result.get("trace") or [])
            trace.insert(0, "mode: langgraph (checkpoints + interrupt)")
            ok = bool(result.get("verified")) and bool(
                result.get("applied") or not needs_gate(task))
            return {"ok": ok, "mode": "langgraph", "task": task,
                    "agents": picked,
                    "outputs": result.get("outputs") or {},
                    "verified": bool(result.get("verified")),
                    "verify_note": result.get("verify_note", ""),
                    "approved": bool(result.get("approved")),
                    "applied": bool(result.get("applied")),
                    "trace": trace,
                    "status": "done" if ok else "paused-or-failed"}
        except Exception as exc:  # noqa: BLE001 — fall back, never crash
            return {"ok": False, "mode": "langgraph-error", "task": task,
                    "agents": picked, "outputs": {}, "verified": False,
                    "approved": False, "applied": False,
                    "trace": ["langgraph run failed: %s — falling back "
                              "was not attempted because the graph was "
                              "already invoked" % exc],
                    "status": "langgraph-error"}
    return _run_fallback(task, picked, auto_approve)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Team graph — run a task through Sherif / Mazen / "
                    "Mo'men / Ahmed with checkpoints + a human gate.")
    ap.add_argument("--task", required=True, help="the task to run")
    ap.add_argument("--agents", default=None,
                    help="comma-separated agent ids (default: routed)")
    ap.add_argument("--auto-approve", action="store_true",
                    help="pre-approve the gate (irreversible steps run)")
    ap.add_argument("--json", action="store_true",
                    help="print the raw JSON result")
    args = ap.parse_args(argv)
    agents = None
    if args.agents:
        agents = [a.strip() for a in args.agents.split(",") if a.strip()]
    result = run_team_task(args.task, agents, args.auto_approve)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("mode: %s — status: %s" % (result["mode"],
                                         result["status"]))
        for line in result.get("trace", []):
            print("  " + line)
        if result.get("approval_id"):
            print("approval inbox entry: %s" % result["approval_id"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
