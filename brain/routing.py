"""Brain routing: confidence gate, advisor, model tiering, tool router.

Implements v3 #1 (confidence gate), #2 (advisor at three moments),
#3 (model tiering) and #5 (tool router).

* Confidence gate (#1): every answer self-scores (``score_answer``).
  Below ``CONFIDENCE_THRESHOLD`` (0.8) the request re-runs on the
  next tier up (``answer_with_gate``). Every gate decision is logged
  via ``brain/usage_log.py`` (provider, tier, score, action) so the
  dashboard can show where the quota goes.
* Advisor (#2): the strong model (Groq gpt-oss-120b) is consulted at
  exactly three moments — before a plan locks, when the same error
  repeats twice, before a task is marked done (``advisor_needed``).
* Tiering (#3): cheap scout work goes to the fastest free model,
  the main worker stays Gemini flash-lite, and the boss model decides
  (``model_for_tool``, ``model_for_agent``, ``TIERS``).
* Tool router (#5): picks the top-3 candidate tools for a request
  from each tool's purpose + triggers (``route_tools``).

Stdlib only. Nothing here touches the network except through the
``answer_fn`` the caller supplies. Every function is defensive:
a missing roster/tools file falls back to built-in defaults, and
usage logging is best-effort (a logging failure never breaks a
reply). The confidence score is a deterministic heuristic over the
reply text — no extra model call is spent on scoring. An honest
"not stored" answer scores HIGH (0.9): saying "not stored" is
correct behaviour, not a weak answer, and must never trigger an
escalation that could invent a fact.
"""

import importlib.util
import json
import os
import re

_HERE = os.path.dirname(os.path.abspath(__file__))
CONFIDENCE_THRESHOLD = 0.8

# Fallback chain, tier 0 (cheapest-first for the gate is NOT the
# order — the gate starts on the normal primary and escalates UP the
# chain: Gemini -> Groq 120B -> Cloudflare -> OpenRouter -> Ollama.
# Must match brain/model.json.
TIERS = [
    ("gemini", "gemini-3.5-flash-lite"),
    ("groq", "openai/gpt-oss-120b"),
    ("cloudflare", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"),
    ("openrouter", "google/gemma-4-31b-it:free"),
    ("ollama", "qwen2.5:7b"),
]

ADVISOR_MODEL = ("groq", "openai/gpt-oss-120b")
ADVISOR_MOMENTS = ("before_plan_locks", "same_error_twice",
                   "before_task_done")

# Per-tool model assignment (v3 #3). Scout tools are cheap reads —
# the fastest free model. Control/write/delegate tools are decisions
# — the boss model. Anything not listed uses the worker default.
_WORKER = ("gemini", "gemini-3.5-flash-lite")
_SCOUT = ("groq", "openai/gpt-oss-20b")
_BOSS = ("groq", "openai/gpt-oss-120b")
_TOOL_MODELS = {
    # scout (cheap reads)
    "get_time": _SCOUT, "get_weather": _SCOUT,
    "phone_battery": _SCOUT, "phone_screenshot": _SCOUT,
    "phone_lock": _SCOUT, "phone_unlock": _SCOUT,
    "phone_open_app": _SCOUT, "web_search": _SCOUT,
    "recall_facts": _SCOUT, "phone_sms": _SCOUT,
    "phone_notifications": _SCOUT,
    # boss (decisions, writes, control, delegation)
    "delegate_to": _BOSS, "run_command": _BOSS,
    "write_file": _BOSS, "read_file": _BOSS,
    "phone_call": _BOSS, "gui_click": _BOSS,
    "gui_type": _BOSS, "gui_hotkey": _BOSS,
    "gui_screenshot": _BOSS, "open_program": _BOSS,
    "phone_shell": _BOSS, "remember_fact": _BOSS,
}

_HEDGING = (
    # English
    "i don't know", "i dont know", "not sure", "maybe", "perhaps",
    "i think", "probably", "unsure", "cannot confirm", "can't confirm",
    "i'm not certain", "i am not certain", "hard to say",
    # Arabic (Egyptian)
    "لا أعرف", "لا اعرف", "مش متأكد", "مش عارف", "ممكن",
    "ربما", "أظن", "اظن", "اعتقد", "أعتقد", "مش متأكدة",
    "مش فاكر", "مش عارفة",
)
_APOLOGY = ("sorry", "apolog", "عذراً", "عذرا", "آسف", "اسف", "معلش")
_NOT_STORED = ("not stored", "مش متسجل", "مش محفوظ", "غير مسجلة",
               "غير مسجل", "مش متسجلة", "not saved", "لا توجد بيانات")
_PLACEHOLDER = ("[", "]", "todo", "tbd", "lorem")

_USAGE_LOG_MOD = {"mod": None, "tried": False}
_ROSTER_CACHE = {"mtime": None, "path": None, "data": None}
_TOOL_DEFS_CACHE = {"mtime": None, "path": None, "data": None}


def _usage_log():
    """Lazy-load brain/usage_log.py by file path (or None). Cached."""
    if _USAGE_LOG_MOD["tried"]:
        return _USAGE_LOG_MOD["mod"]
    _USAGE_LOG_MOD["tried"] = True
    try:
        path = os.path.join(_HERE, "usage_log.py")
        spec = importlib.util.spec_from_file_location(
            "zaky_usage_log", path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _USAGE_LOG_MOD["mod"] = mod
        return mod
    except Exception:  # noqa: BLE001 — logging is best-effort only
        return None


def _log_gate(provider, tier, score, action):
    """Best-effort gate logging (never raises, never blocks a reply)."""
    try:
        mod = _usage_log()
        if mod is not None:
            mod.log_gate(provider, tier, score, action)
    except Exception:  # noqa: BLE001
        pass


def _log_call(provider, model, ok, status=None, employee="brain"):
    """Best-effort usage logging (never raises)."""
    try:
        mod = _usage_log()
        if mod is not None:
            mod.log_call(provider, model, employee=employee, ok=ok,
                         status=status)
    except Exception:  # noqa: BLE001
        pass


def score_answer(reply, question="", tools_used=False):
    """Self-score one answer, 0.0-1.0. Deterministic, no model call.

    Base 0.85 for a normal reply. Penalties: empty/very short,
    hedging ("maybe", "مش متأكد"), apologies, placeholder text.
    An honest "not stored" scores 0.9 — it is correct, not weak.
    Tool-grounded replies score +0.1 (capped at 0.95).
    """
    text = str(reply or "").strip()
    if not text:
        return 0.0
    if len(text) < 3:
        return 0.3
    low = text.lower()
    for marker in _NOT_STORED:
        if marker.lower() in low:
            return 0.9
    score = 0.85
    if len(text) < 10:
        score -= 0.25  # a bare few-word reply is a weak answer
    hedging = sum(1 for h in _HEDGING if h.lower() in low)
    if hedging:
        score -= min(0.30, 0.15 + 0.10 * hedging)
    if any(a.lower() in low for a in _APOLOGY):
        score -= 0.15
    if any(p in text for p in ("[TODO", "[TBD", "Lorem")):
        score -= 0.30
    if tools_used:
        score += 0.10
    return max(0.0, min(0.95, round(score, 2)))


def next_tier(provider, model):
    """Next (provider, model) up the chain, or None when at the top."""
    try:
        idx = TIERS.index((str(provider), str(model)))
    except ValueError:
        return None
    if idx + 1 < len(TIERS):
        return TIERS[idx + 1]
    return None


def advisor_needed(moment, context=None):
    """Is the advisor (strong model) consulted at this moment? (#2)

    Moments: "before_plan_locks" (context plan_ready=True),
    "same_error_twice" (context error_count>=2),
    "before_task_done" (context task_done=True). Unknown moments
    return False — the advisor is never consulted by accident.
    """
    ctx = context or {}
    if moment == "before_plan_locks":
        return bool(ctx.get("plan_ready"))
    if moment == "same_error_twice":
        try:
            return int(ctx.get("error_count") or 0) >= 2
        except (TypeError, ValueError):
            return False
    if moment == "before_task_done":
        return bool(ctx.get("task_done"))
    return False


def advisor_model():
    """(provider, model) for the advisor: Groq gpt-oss-120b."""
    return ADVISOR_MODEL


def model_for_tool(tool_name):
    """(provider, model) for one tool, per the tiering table (#3)."""
    return _TOOL_MODELS.get(str(tool_name or ""), _WORKER)


def _load_roster():
    """Roster from brain/roster.json (cached by mtime) or {}."""
    path = os.path.join(_HERE, "roster.json")
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    if (_ROSTER_CACHE.get("path") == path
            and _ROSTER_CACHE.get("mtime") == mtime
            and _ROSTER_CACHE.get("data") is not None):
        return _ROSTER_CACHE["data"]
    data = {}
    try:
        with open(path, encoding="utf-8") as fh:
            parsed = json.load(fh)
        if isinstance(parsed, dict):
            data = parsed
    except (OSError, ValueError, AttributeError):
        data = {}
    _ROSTER_CACHE.update({"mtime": mtime, "path": path, "data": data})
    return data


def model_for_agent(agent):
    """(provider, model) for a team member, from roster.json (#3).

    Exact roster employee-name match first (English or Arabic);
    code ids from brain/team.py second (tom->Mazen, eva->Mo'men,
    sarah->Ahmed). NOTE the naming collision: the roster has both a
    "Sherif" researcher (Gemini) and a "Scout" cheap-first-pass role
    (Groq 20b), while team.py's researcher agent is also called
    "scout" — an exact "scout" lookup returns the roster Scout
    (cheap model), which is the right tier for web/file scout work.
    Unknown agents fall back to the worker default (Gemini flash-lite).
    """
    key = str(agent or "").strip().lower()
    if not key:
        return _WORKER
    roster = _load_roster().get("agents") or []
    for entry in roster:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("employee") or "").strip().lower()
        if name == key:
            provider = str(entry.get("provider") or "").strip()
            model = str(entry.get("model") or "").strip()
            if provider and model:
                return provider, model
    aliases = {
        "شريف": "sherif",
        "tom": "mazen", "مازن": "mazen",
        "eva": "mo'men", "مؤمن": "mo'men", "momen": "mo'men",
        "sarah": "ahmed", "أحمد": "ahmed",
    }
    want = aliases.get(key)
    if want:
        for entry in roster:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("employee") or "").strip().lower()
            if name == want:
                provider = str(entry.get("provider") or "").strip()
                model = str(entry.get("model") or "").strip()
                if provider and model:
                    return provider, model
    return _WORKER


def _load_tool_defs():
    """Merged tool defs: brain/tools.json + brain/tool_defs/*.json.

    Each tool_defs file holds a JSON array of tool defs OR a single
    def object (one tool per file — the shape the other batches
    already use; both are accepted). Cached by directory mtime;
    missing files/dirs yield the base list only. Never raises.
    """
    base = []
    try:
        with open(os.path.join(_HERE, "tools.json"),
                  encoding="utf-8") as fh:
            parsed = json.load(fh)
        if isinstance(parsed, list):
            base = [d for d in parsed if isinstance(d, dict)]
    except (OSError, ValueError, AttributeError):
        base = []
    defs_dir = os.path.join(_HERE, "tool_defs")
    try:
        names = sorted(os.listdir(defs_dir))
    except OSError:
        return base
    merged = list(base)
    seen = {str(d.get("name") or "") for d in base}
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(defs_dir, name),
                      encoding="utf-8") as fh:
                parsed = json.load(fh)
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(parsed, list):
            # Single-def object (one tool per file) — the shape the
            # other batches already use. Treat as 1-element.
            if isinstance(parsed, dict):
                parsed = [parsed]
            else:
                continue
        for item in parsed:
            if not isinstance(item, dict):
                continue
            tname = str(item.get("name") or "").strip()
            if not tname or tname in seen:
                continue  # first definition wins; no silent overrides
            seen.add(tname)
            merged.append(item)
    return merged


def _tokens(text):
    """Lowercased word tokens (Arabic + Latin kept as-is)."""
    return re.findall(r"[\w\u0600-\u06ff]+", str(text or "").lower())


def route_tools(text, tools=None, top_n=3):
    """Top-N candidate tools for a request (v3 #5).

    Scores each tool by keyword overlap with the request: trigger
    words count x3, purpose words x2, name/description words x1.
    Returns [{"name", "score", "purpose"}] sorted by score desc.
    Empty list when nothing matches — the router never guesses.
    """
    if tools is None:
        tools = _load_tool_defs()
    query = set(_tokens(text))
    if not query:
        return []
    scored = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        name = str(tool.get("name") or "").strip()
        if not name:
            continue
        triggers = set()
        for trig in tool.get("triggers") or []:
            triggers.update(_tokens(trig))
        purpose = set(_tokens(tool.get("purpose") or ""))
        desc = set(_tokens(tool.get("description_en") or ""))
        desc |= set(_tokens(tool.get("description_ar") or ""))
        name_tokens = set(_tokens(name.replace("_", " ")))
        score = (3 * len(query & triggers)
                 + 2 * len(query & purpose)
                 + 1 * len(query & name_tokens)
                 + 1 * len(query & desc))
        if score > 0:
            scored.append({
                "name": name,
                "score": score,
                "purpose": str(tool.get("purpose") or ""),
            })
    scored.sort(key=lambda item: (-item["score"], item["name"]))
    return scored[:max(1, int(top_n))]


def answer_with_gate(question, answer_fn, chain=None, employee="brain"):
    """Answer with the confidence gate (#1).

    answer_fn(provider, model, question) -> reply text (may raise —
    a raise counts as that tier failing). Starts on chain[0],
    scores each reply; below 0.8 it re-runs on the next tier and
    keeps the best-scored reply. Returns (reply, provider, model,
    score, trail) where trail is [{provider, model, score, ok}].
    reply is None only when every tier failed. Every gate decision
    and every provider call is logged via usage_log.
    """
    chain = list(chain) if chain else list(TIERS)
    best = None  # (score, reply, provider, model)
    trail = []
    for tier, (provider, model) in enumerate(chain):
        try:
            reply = answer_fn(provider, model, question)
        except Exception as exc:  # noqa: BLE001 — tier failed, next
            _log_call(provider, model, ok=False,
                      status=str(exc)[:120], employee=employee)
            _log_gate(provider, tier, None, "tier_failed")
            trail.append({"provider": provider, "model": model,
                          "score": None, "ok": False})
            continue
        _log_call(provider, model, ok=True, employee=employee)
        score = score_answer(reply, question)
        trail.append({"provider": provider, "model": model,
                      "score": score, "ok": True})
        if best is None or score > best[0]:
            best = (score, reply, provider, model)
        if score >= CONFIDENCE_THRESHOLD:
            _log_gate(provider, tier, score, "accept")
            return reply, provider, model, score, trail
        _log_gate(provider, tier, score, "escalate")
    if best is not None:
        return best[1], best[2], best[3], best[0], trail
    return None, None, None, 0.0, trail


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        samples = [
            ("The time is now 14:30 in Cairo.", 0.85),
            ("أهلاً يا كريم!", 0.85),
            ("I don't know, maybe the price is around 500?", None),
            ("", 0.0),
            ("not stored", 0.9),
            ("The unit costs 2,500,000 EGP, 3 bedrooms.", 0.85),
        ]
        for text, _want in samples:
            print(repr(text), "->", score_answer(text))
        print("next_tier gemini:", next_tier("gemini",
                                             "gemini-3.5-flash-lite"))
        print("advisor same_error_twice x2:",
              advisor_needed("same_error_twice", {"error_count": 2}))
        print("model_for_tool delegate_to:", model_for_tool("delegate_to"))
        print("model_for_agent Mazen:", model_for_agent("Mazen"))
        print("route_tools 'what time is it':",
              route_tools("what time is it"))
        print("route_tools 'اتصل بأحمد':",
              route_tools("اتصل بأحمد"))
    else:
        print("routing.py — use --selftest for a quick check")
