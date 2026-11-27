"""Ramalah real brain for the call agent — multi-provider (free tier) via REST.

Loaded by calls/call_agent.py when RAMALAH_BRAIN_MODULE=zaky_brain.
Exposes respond(text, state) -> str, same contract as mock_respond.

Providers (fallback chain, read from brain/model.json on every
respond() — no restart needed):
  Gemini (primary) -> Groq gpt-oss-120b -> Cloudflare
  -> OpenRouter :free -> Ollama (local).
  Effective chain in practice is Gemini -> Groq -> Ollama: Cerebras
  API key needs a payment method on file (card) — no-payments rule
  blocks it; provider is skipped silently when no key is present.
  Cloudflare needs CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID and
  is chat-only (no tool calling); OpenRouter :free is capped at 50
  req/day. Gemini keeps its own generateContent REST path; Groq,
  Cerebras, OpenRouter and Ollama share ONE OpenAI-compatible code
  path (stdlib urllib): POST {base}/v1/chat/completions with
  {"model", "messages", "tools", "tool_choice"} — only the base URL
  and key change per provider. Cloudflare has its own small adapter
  (_call_cloudflare_turn) because its base URL is account-bound.
  Muse is deliberately NOT a provider (paid, US-only preview).
  Model IDs verified against the live lists 27 Nov 2026 (Groq docs
  models page + OpenRouter /api/v1/models): Groq's free Llama models
  (llama-3.3-70b-versatile, llama-3.1-8b-instant) were retired
  16 Aug 2026 and allam-2-7b is gone from Groq's live list — never
  use them; the replacements are openai/gpt-oss-120b (boss) and
  openai/gpt-oss-20b (scout).

Key lookup (in order):
  1. <NAME> env var (GOOGLE_API_KEY / GROQ_API_KEY / CEREBRAS_API_KEY)
  2. %LOCALAPPDATA%\\hermes\\.env on the laptop (where Karim placed .env)
  3. brain\\.env next to the project
No key is ever stored in this file, and no key value is ever printed
or logged. A provider whose key is missing is SKIPPED SILENTLY — the
brain works fine on Gemini alone, and the build works with zero keys.
Ollama needs no key; it is only tried when it is actually running
(quick liveness check, 2 s timeout).

Model default: gemini-3.5-flash-lite (verified working on Karim's key
26 Nov 2026; gemini-3.8-flash / gemini-3.5-flash were 503-overloaded).
Override with ZAKY_GEMINI_MODEL, or from the dashboard (brain/model.json,
read on every respond() call — no restart needed):
  {"provider": "gemini", "model": "gemini-3.5-flash-lite",
   "fallbacks": [{"provider": "groq", "model": "openai/gpt-oss-120b"},
                 {"provider": "cloudflare",
                  "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast"},
                 {"provider": "openrouter",
                  "model": "google/gemma-4-31b-it:free"},
                 {"provider": "ollama", "model": "qwen2.5:7b"}]}
A config without "fallbacks" behaves exactly as before (Gemini only).
Invalid provider/model entries are skipped silently, never crash.
Cloudflare entries are chat-only (no tools sent). Dormant registry
models (e.g. xAI grok-4.3, marked "dormant": true in providers.json)
are rejected from the chain unless pinned explicitly by a future
change — they are future-proofing only, no account, no credits.
Context trimming (rough char-based estimate, see _estimate_tokens):
Cerebras caps context at 8,192 tokens on its API tier -> history
trimmed to ~6,000 tokens. Every other registry provider trims
history to ~75% of its SMALLEST default model's context_limit.
(Cerebras API key needs a payment method on file (card) —
no-payments rule blocks it; provider is skipped silently when no key
is present.)
Greeting line: brain/greeting.json {"greeting": "..."} (dashboard) is
used as the first-greeting line when present.

Tools (Gemini function calling, local/free only, stdlib only):
  get_time, get_weather, phone_battery, phone_screenshot, phone_lock,
  phone_unlock, phone_open_app, web_search, remember_fact, recall_facts,
  phone_call (outbound dial via calls/call_out.py, detached — default
  persona only; blocked in receptionist and outbound personas).
  FULL DEVICE CONTROL (Karim's order, 26 Nov 2026): run_command (any
  shell command), gui_click/gui_type/gui_hotkey/gui_screenshot (full
  laptop GUI via pyautogui), open_program, phone_shell (full adb shell),
  phone_sms/phone_notifications (read-only), read_file/write_file
  (jarvis-scoped), delegate_to (Ramalah team agents). The ONLY denylist is
  irreversible device destruction: format, diskpart clean, wiping
  C:\\Windows, uninstalling Android system apps. Every action is logged
  to control/actions.log. All control tools are default-persona ONLY —
  blocked in receptionist and outbound personas (a caller must never
  touch the device). The model may call at most 3 tool rounds per turn.
  The shared machine-readable list lives in brain/tools.json (the
  dashboard renders its Tools section from it).
  Lessons: brain/lessons.json (max 10, written by the nightly review)
  is loaded into the system prompt on every respond().
  Team: brain/agents/ (Scout/Tom/Eva/Sarah) + brain/team.py; delegate_to
  runs an agent with only its allowed tools and returns a summary.

Persistent memory: brain/memory.json {"facts": [{"text", "added",
"source"}]}. Facts are loaded into the system prompt on every respond()
(up to 15 most recent) and remember_fact/recall_facts read/write the
same file the dashboard's /api/memory route uses.

Universal provider registry: brain/providers.json lists EVERY major LLM
provider (18: the 5 live ones above plus OpenAI, Anthropic, xAI,
DeepSeek, Mistral, Together, OpenRouter, Hugging Face, Perplexity,
Meta Llama API, Cohere, AI21, NVIDIA NIM). The brain reads it on every respond()
(cached by file mtime, so edits apply without restart; a missing or
corrupt registry falls back to the hard-coded 4-provider chain — never
a crash). Any registry provider whose key is present in the .env AND
valid-shaped (key_prefix check where the registry defines one, else
min length 20, no spaces) joins the fallback chain in registry order,
after Groq and before Cerebras; a missing/invalid key is skipped
silently. Keys are re-read from the .env on every respond(), so a key
pasted via the dashboard works WITHOUT restarting the brain server.
available_providers() exposes [{id, display_name, models,
key_present}] (booleans only, never values) for the dashboard model
switcher / Keys route; dormant models (e.g. grok-4.3) are NOT listed
as selectable. Adapters: "openai-compatible" reuses the one
_call_openai path; "anthropic" is implemented natively (POST
/v1/messages, tool_use/tool_result blocks, 3-round tool loop);
"cloudflare" is a small adapter over the account-bound
OpenAI-compatible endpoint (chat-only, no tools); "gemini" is the
existing native path; "slot" means ready slot, adapter on demand.
Messaging/voice channels (WhatsApp Business, ElevenLabs,
Twilio) live in brain/channels.json — they are NOT models and never
join the LLM chain.

Routing, quota and cache (v3 #1/#3/#5/#6, v3c #145): brain/routing.py
scores every answer (confidence gate, 0.8 threshold — below it the
request re-runs on the next tier), assigns models per tool/agent and
picks the top-3 candidate tools. brain/usage_log.py logs every
provider call to brain/usage.json (daily buckets) and gates providers
at 80% (soft — shift down-chain) and 100% (hard — stop) of their
daily budget in providers.json. brain/semantic_cache.py answers
verified repeats from a local SQLite cache (Ollama embeddings when
available, local hash fallback otherwise). All three modules are
best-effort and lazy-loaded — a failure in any of them never breaks
a reply; the brain falls back to the plain chain.

Tool registry merge: the brain's tool list is brain/tools.json PLUS
brain/tool_defs/*.json (each a JSON array of defs, see
brain/tool_defs/README.md). Extra tools are declared to the model
and dispatched to brain/tools_impl/<name>.py modules exposing
run(args, ctx) -> {"ok", "result", "error"}; the server
(brain/zaky_brain_server.py) owns the canonical loader
(load_merged_tools) and dispatcher (dispatch_tool) and serves them
on GET /tools and POST /tool.
"""

import datetime
import html
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

_FREE_MODELS = ("gemini-3.5-flash-lite", "gemini-3.8-flash")
_DEFAULT_MODEL = "gemini-3.5-flash-lite"
_BASE = "https://generativelanguage.googleapis.com/v1beta"

# --- Multi-provider brain (Groq / Cerebras / Ollama) -----------------------
# One OpenAI-compatible code path for all three: POST {base}/v1/chat/
# completions. Only the base URL and the key change per provider.
# Model IDs pinned from the live lists (27 Nov 2026) — free tiers
# change/shrink, so re-check each provider's live model list at signup.
# RETIRED — never use: llama-3.3-70b-versatile, llama-3.1-8b-instant
# (Groq free/Developer, 16 Aug 2026), allam-2-7b (gone from Groq's
# live list 27 Nov 2026), grok-4-1-fast / grok-4-fast /
# grok-code-fast-1.
_OPENAI_BASES = {
    "groq": "https://api.groq.com/openai/v1",
    "cerebras": "https://api.cerebras.ai/v1",
    "ollama": "http://127.0.0.1:11434/v1",
}
_OPENAI_TIMEOUTS = {"groq": 30, "cerebras": 30, "ollama": 60}
_ALLOWED_PROVIDERS = ("gemini", "groq", "cerebras", "ollama")
_ALLOWED_MODELS = {
    "gemini": _FREE_MODELS,
    "groq": ("openai/gpt-oss-120b", "openai/gpt-oss-20b",
             "qwen/qwen3.8-27b"),
    "cerebras": ("qwen-3-235b-a22b-instruct-2507", "gpt-oss-120b"),
    # ollama: any non-empty string — local models vary, nothing to pin.
}
# Chat-only models: sent NO tools (a tool_call from one is treated as
# plain text). Empty since allam-2-7b retired (27 Nov 2026) — the
# registry's tools=false flag covers the remaining chat-only models
# (e.g. Perplexity Sonar). Kept as a set so a future chat-only model
# can be added in one line.
_CHAT_ONLY_MODELS = set()
# Context caps (tokens) that need history trimming.
# Cerebras caps context at 8,192 tokens -> trim to ~6,000.
# NOTE: Cerebras API key needs a payment method on file (card) —
# no-payments rule blocks it; provider is skipped silently when no
# key is present. (Account exists for karimchat2233@gmail.com, but
# key creation is card-gated, so the effective chain is
# Gemini -> Groq -> Ollama.)
# Groq gpt-oss (128K) and Ollama need no trimming.
_OLLAMA_TAGS_URL = "http://127.0.0.1:11434/api/tags"

# ---------------------------------------------------------------------------
# Universal provider registry — brain/providers.json (see module docstring).
# Loaded lazily and cached by file mtime, so editing providers.json on
# the laptop applies WITHOUT restarting the brain server. If the file
# is missing or corrupt, _load_registry() returns None and every
# caller falls back to the hard-coded 4-provider behaviour above —
# the brain never crashes on a bad registry. Import-safe: nothing in
# this section runs at import time (no file reads, no network).
# ---------------------------------------------------------------------------

_REGISTRY_CACHE = {"mtime": None, "path": None, "data": None}
_REGISTRY_REQUIRED = ("id", "display_name", "kind", "env_var",
                      "base_url", "adapter", "default_models",
                      "key_prefix", "notes")
# Adapters the brain can actually drive. "slot" is a ready slot:
# registered so the dashboard can show it, but never called.
# "cloudflare" is the account-bound Workers AI adapter (chat-only).
_ADAPTERS = ("openai-compatible", "anthropic", "gemini", "cloudflare")
_MIN_KEY_LEN = 20  # for providers with no documented key prefix
# Env vars for the legacy providers, used ONLY when providers.json
# is missing/corrupt and the registry cannot answer (respond() must
# keep working on the hard-coded chain in that case).
_LEGACY_ENV_VARS = {"groq": "GROQ_API_KEY",
                    "cerebras": "CEREBRAS_API_KEY"}


def _registry_path():
    return os.path.join(_brain_dir(), "providers.json")


def _load_registry():
    """Return the providers.json contents as a dict, or None.

    Cached by file mtime: re-read only when the file changed (or was
    replaced). A missing file, bad JSON, or wrong shape returns None
    (callers fall back to the hard-coded chain). Never raises, never
    logs key material — the file holds no keys by design.
    """
    path = _registry_path()
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    if (_REGISTRY_CACHE.get("path") == path
            and _REGISTRY_CACHE.get("mtime") == mtime
            and "data" in _REGISTRY_CACHE):
        return _REGISTRY_CACHE["data"]
    data = None
    try:
        with open(path, encoding="utf-8") as fh:
            parsed = json.load(fh)
        if isinstance(parsed, dict) and isinstance(
                parsed.get("providers"), list):
            providers = []
            seen_ids = set()
            for entry in parsed["providers"]:
                if not isinstance(entry, dict):
                    continue
                if any(field not in entry
                       for field in _REGISTRY_REQUIRED):
                    continue
                pid = str(entry.get("id") or "").strip()
                if not pid or pid in seen_ids:
                    continue
                seen_ids.add(pid)
                if entry.get("adapter") not in _ADAPTERS + ("slot",):
                    continue
                if not isinstance(entry.get("default_models"), list):
                    continue
                providers.append(entry)
            data = {"version": parsed.get("version"),
                    "providers": providers}
    except (OSError, ValueError, AttributeError):
        data = None
    _REGISTRY_CACHE.update({"mtime": mtime, "path": path, "data": data})
    return data


def _registry_entry(provider):
    """Return the registry dict for one provider id, or None."""
    data = _load_registry()
    if not data:
        return None
    for entry in data["providers"]:
        if entry.get("id") == provider:
            return entry
    return None


def _registry_providers():
    """All registry entries in file order, or [] when unavailable."""
    data = _load_registry()
    return list(data["providers"]) if data else []


def _adapter_for(provider):
    """Adapter name for a provider: registry first, legacy fallback."""
    entry = _registry_entry(provider)
    if entry:
        return str(entry.get("adapter") or "")
    if provider == "gemini":
        return "gemini"
    if provider in ("groq", "cerebras", "ollama"):
        return "openai-compatible"
    return ""


def _base_url_for(provider):
    """Base URL for a provider: registry first, legacy _OPENAI_BASES."""
    entry = _registry_entry(provider)
    if entry and entry.get("base_url"):
        return str(entry["base_url"]).rstrip("/")
    return _OPENAI_BASES[provider]  # KeyError -> caller treats as failure


def _key_shape_valid(entry, key):
    """Is this key plausibly shaped for this registry provider?

    Prefix check where the registry defines one; otherwise min length
    20 with no whitespace. Google is special: AI Studio issues both
    "AIza…" (older) and "AQ.…" (newer) keys, so both pass. This is a
    shape check only — it never proves a key is real or funded, and
    it never prints or returns the key. A wrong-shaped key means the
    provider is skipped silently, exactly like a missing key.
    """
    key = str(key or "").strip()
    if not key or any(ch.isspace() for ch in key):
        return False
    prefix = entry.get("key_prefix") if isinstance(entry, dict) else None
    if entry and entry.get("id") == "google":
        return (key.startswith("AIza") or key.startswith("AQ.")) \
            and len(key) >= _MIN_KEY_LEN
    if prefix:
        return key.startswith(str(prefix)) and len(key) >= _MIN_KEY_LEN
    return len(key) >= _MIN_KEY_LEN


def _registry_model_entry(provider, model):
    """Registry default-model dict for (provider, model), or None."""
    entry = _registry_entry(provider)
    if not entry:
        return None
    for item in entry.get("default_models") or []:
        if isinstance(item, dict) and item.get("id") == model:
            return item
    return None


def _registry_model_tools(provider, model):
    """Tools flag for a registry model: True/False, or None if unknown.

    None means "not in the registry" — the caller keeps the legacy
    behaviour (tools allowed except the _CHAT_ONLY_MODELS set).
    """
    item = _registry_model_entry(provider, model)
    if item is None:
        return None
    return bool(item.get("tools"))


def _registry_model_dormant(provider, model):
    """True when the registry marks this model dormant/off by default.

    Dormant models (e.g. xAI grok-4.3) are future-proofing only: no
    account, no credits. They are never selected by the chain and
    never listed as selectable by available_providers().
    """
    item = _registry_model_entry(provider, model)
    return bool(item and item.get("dormant"))


def _registry_chain_extras(chain_providers):
    """Registry providers to append to the fallback chain.

    Every registry provider NOT already in the chain, with a runnable
    adapter ("openai-compatible" or "anthropic") and a key that is
    present AND valid-shaped, in registry file order. Each joins with
    its first default model. Missing/invalid key -> skipped silently.
    The legacy four (google/groq/cerebras/ollama) are never added
    here — they already hold their positions from model.json.
    NOTE: this reads keys on every call (via _find_key_named, which
    re-reads the .env files each time) — that is deliberate: a key
    pasted via the dashboard joins the chain on the NEXT respond(),
    with no restart.
    """
    extras = []
    for entry in _registry_providers():
        provider = str(entry.get("id") or "")
        if not provider or provider in chain_providers:
            continue
        if entry.get("adapter") not in ("openai-compatible", "anthropic"):
            continue
        env_var = entry.get("env_var")
        if not env_var:
            continue
        key = _find_key_named(str(env_var))
        if not key or not _key_shape_valid(entry, key):
            continue
        models = entry.get("default_models") or []
        first = models[0] if isinstance(models, list) and models else None
        model = str((first or {}).get("id") or "").strip()
        if not model:
            continue
        extras.append({"provider": provider, "model": model,
                       "arabic_only": False})
    return extras


def available_providers():
    """Providers for the dashboard model switcher / Keys route.

    Returns [{id, display_name, models: [model ids],
    key_present: bool}] in registry order. key_present is True when
    the provider needs no key (Ollama) or its key is present AND
    valid-shaped; False means "paste a key to enable". Dormant
    models (registry "dormant": true, e.g. grok-4.3) are NOT listed
    as selectable. Booleans only — no key value (or part of one) is
    ever returned. Import-safe: pure reads, no side effects, never
    raises.
    """
    out = []
    try:
        for entry in _registry_providers():
            env_var = entry.get("env_var")
            if not env_var:
                key_present = True  # no key required (e.g. Ollama)
            else:
                key = _find_key_named(str(env_var))
                key_present = bool(
                    key and _key_shape_valid(entry, key))
            models = [str(m.get("id")) for m in
                      (entry.get("default_models") or [])
                      if isinstance(m, dict) and m.get("id")
                      and not m.get("dormant")]
            out.append({"id": str(entry.get("id")),
                        "display_name": str(entry.get("display_name")),
                        "models": models,
                        "key_present": key_present})
    except Exception:  # noqa: BLE001 — dashboard helper must never crash
        return out
    return out


# ---------------------------------------------------------------------------
# Tool registry merge + impl dispatch + lazy routing/usage helpers.
# (v3 #5 tool router, v3 #1/#3 routing, v3 #42/#145 usage log.)
# Canonical implementation lives HERE (the brain is the low-level
# module; brain/zaky_brain_server.py wraps these functions and
# exposes them on GET /tools and POST /tool). Nothing in this section
# runs at import time, and every helper degrades safely — a missing
# file/module never breaks a reply.
# ---------------------------------------------------------------------------

_MERGED_TOOLS_CACHE = {"key": None, "defs": None}
_ROUTING_MOD = {"mod": None, "tried": False}
_USAGE_LOG_MOD = {"mod": None, "tried": False}


def _load_brain_module(name):
    """Load brain/<name>.py by file path (or None). Never raises."""
    try:
        import importlib.util
        path = os.path.join(_brain_dir(), name + ".py")
        spec = importlib.util.spec_from_file_location(
            "zaky_brain_" + name, path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:  # noqa: BLE001 — helper missing is normal
        return None


def _routing():
    """Lazy brain/routing.py module (or None). Cached."""
    if not _ROUTING_MOD["tried"]:
        _ROUTING_MOD["tried"] = True
        _ROUTING_MOD["mod"] = _load_brain_module("routing")
    return _ROUTING_MOD["mod"]


def _usage_log():
    """Lazy brain/usage_log.py module (or None). Cached."""
    if not _USAGE_LOG_MOD["tried"]:
        _USAGE_LOG_MOD["tried"] = True
        _USAGE_LOG_MOD["mod"] = _load_brain_module("usage_log")
    return _USAGE_LOG_MOD["mod"]


def _merged_tools_cache_key():
    """Cache key for the merged tool defs (mtimes), or None."""
    try:
        key = [os.path.getmtime(
            os.path.join(_brain_dir(), "tools.json"))]
        defs_dir = os.path.join(_brain_dir(), "tool_defs")
        for name in sorted(os.listdir(defs_dir)):
            if name.endswith(".json"):
                key.append((name, os.path.getmtime(
                    os.path.join(defs_dir, name))))
        return tuple(key)
    except OSError:
        return None


def merged_tool_defs():
    """Merged tool definitions: tools.json + tool_defs/*.json.

    tools.json is the base; each tool_defs file holds either a JSON
    array of extra defs OR a single def object (one tool per file —
    that is the shape the other batches already dropped in, 31 files
    as of 27 Nov 2026; both shapes are accepted so no batch's tools
    are silently skipped). First definition wins on a name collision
    (a later duplicate is skipped silently — a typo must not replace
    a built-in). Cached by file mtime; a missing/corrupt file is
    skipped. Never raises; returns [] on total failure.
    """
    key = _merged_tools_cache_key()
    if (key is not None and _MERGED_TOOLS_CACHE.get("key") == key
            and _MERGED_TOOLS_CACHE.get("defs") is not None):
        return list(_MERGED_TOOLS_CACHE["defs"])
    defs = []
    try:
        with open(os.path.join(_brain_dir(), "tools.json"),
                  encoding="utf-8") as fh:
            parsed = json.load(fh)
        if isinstance(parsed, list):
            defs = [d for d in parsed if isinstance(d, dict)]
    except (OSError, ValueError, AttributeError):
        defs = []
    seen = {str(d.get("name") or "") for d in defs}
    try:
        defs_dir = os.path.join(_brain_dir(), "tool_defs")
        for name in sorted(os.listdir(defs_dir)):
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(defs_dir, name),
                          encoding="utf-8") as fh:
                    parsed = json.load(fh)
            except (OSError, ValueError, AttributeError):
                continue
            if not isinstance(parsed, list):
                # Single-def object (one tool per file) — the shape
                # the other batches already use. Treat as 1-element.
                if isinstance(parsed, dict):
                    parsed = [parsed]
                else:
                    continue
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                tname = str(item.get("name") or "").strip()
                if not tname or tname in seen:
                    continue
                seen.add(tname)
                defs.append(item)
    except OSError:
        pass
    if key is not None:
        _MERGED_TOOLS_CACHE.update({"key": key, "defs": list(defs)})
    return defs


def _extra_tool_declarations():
    """Merged defs that are NOT built-ins, as Gemini declarations.

    Only for the default persona: extra tools are owner-only until
    a batch explicitly allows them per persona. A def without a
    description is skipped; parameters default to {} (no args).
    Never raises.
    """
    try:
        builtin = {d["name"] for d in _TOOL_DECLARATIONS}
        out = []
        for item in merged_tool_defs():
            name = str(item.get("name") or "").strip()
            if not name or name in builtin:
                continue
            desc = str(item.get("description_en")
                       or item.get("description") or "").strip()
            if not desc:
                continue
            params = item.get("parameters")
            if not isinstance(params, dict):
                params = {"type": "OBJECT", "properties": {}}
            out.append({"name": name, "description": desc,
                        "parameters": params})
        return out
    except Exception:  # noqa: BLE001 — extras are optional
        return []


def dispatch_impl_tool(name, args, ctx=None):
    """Dispatch one tool call to brain/tools_impl/<name>.py.

    The module must expose run(args, ctx) -> {"ok": bool, "result":
    ..., "error": ...}. Returns that dict, normalized. Unknown tool,
    missing file, missing run(), a raise, or a bad return shape all
    become {"ok": False, "error": ...}. Never raises. ctx defaults
    to {"brain_dir", "jarvis_root", "persona", "state"} (state None
    unless the caller passes one).
    """
    name = str(name or "").strip()
    if not name or not re.fullmatch(r"[A-Za-z0-9_]+", name):
        return {"ok": False, "error": "unknown tool: %s" % name}
    ctx = dict(ctx or {})
    ctx.setdefault("brain_dir", _brain_dir())
    ctx.setdefault("jarvis_root", _jarvis_root())
    ctx.setdefault("persona", "default")
    ctx.setdefault("state", None)
    try:
        import importlib.util
        path = os.path.join(_brain_dir(), "tools_impl", name + ".py")
        if not os.path.isfile(path):
            return {"ok": False, "error": "unknown tool: %s" % name}
        spec = importlib.util.spec_from_file_location(
            "zaky_tool_" + name, path)
        if spec is None or spec.loader is None:
            return {"ok": False, "error": "unknown tool: %s" % name}
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        run = getattr(mod, "run", None)
        if not callable(run):
            return {"ok": False,
                    "error": "tool %s has no run(args, ctx)" % name}
        if not isinstance(args, dict):
            args = {}
        result = run(args, ctx)
        if not isinstance(result, dict):
            return {"ok": False,
                    "error": "tool %s returned a bad shape" % name}
        if result.get("ok") is True:
            return {"ok": True, "result": result.get("result", ""),
                    "error": None}
        return {"ok": False,
                "error": str(result.get("error") or "tool failed")}
    except Exception as exc:  # noqa: BLE001 — dispatch never crashes
        return {"ok": False,
                "error": "tool %s failed: %s" % (name, exc)}


def _run_impl_tool(name, args, persona="default"):
    """_run_tool helper: run an extra (tools_impl) tool, return text.

    Extra tools are default-persona only — a caller must never reach
    them, exactly like the built-in control tools.
    """
    if persona != "default":
        return "tool unavailable in %s mode" % persona
    res = dispatch_impl_tool(
        name, args, {"persona": persona, "brain_dir": _brain_dir(),
                     "jarvis_root": _jarvis_root()})
    if res.get("ok"):
        out = res.get("result")
        return out if isinstance(out, str) else json.dumps(
            out, ensure_ascii=False, default=str)
    return str(res.get("error") or "unknown tool: %s" % name)


_MAX_TOOL_CHARS = 2000   # cap on any single tool result fed back to the model
_MAX_TOOL_ROUNDS = 3     # max function-calling rounds per turn
_MAX_FACTS = 200          # cap on stored facts (oldest dropped)
_MAX_FACT_LEN = 500       # cap on one fact's length
_MAX_FACTS_IN_PROMPT = 15


def _brain_dir():
    """Absolute path of jarvis/brain/ (next to calls/)."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "brain"))


def _jarvis_root():
    return os.path.normpath(os.path.join(_brain_dir(), ".."))


def _memory_path():
    return os.path.join(_brain_dir(), "memory.json")


def _load_model():
    """Return (provider, model) from env, then brain/model.json, then default.

    Env ZAKY_GEMINI_MODEL wins. model.json must name a free Gemini model
    or an Ollama model; anything else falls back to the default. Never raises.
    """
    env_model = os.environ.get("ZAKY_GEMINI_MODEL", "").strip()
    if env_model:
        return ("gemini", env_model)
    try:
        with open(os.path.join(_brain_dir(), "model.json"),
                  encoding="utf-8") as fh:
            cfg = json.load(fh)
        provider = str(cfg.get("provider") or "gemini").strip()
        model = str(cfg.get("model") or "").strip()
        if provider == "ollama" and model:
            return ("ollama", model)
        if provider == "gemini" and model in _FREE_MODELS:
            return ("gemini", model)
    except (OSError, ValueError, AttributeError):
        pass
    return ("gemini", _DEFAULT_MODEL)


def _load_greeting():
    """Greeting line from brain/greeting.json (dashboard), or ''."""
    try:
        with open(os.path.join(_brain_dir(), "greeting.json"),
                  encoding="utf-8") as fh:
            cfg = json.load(fh)
        return str(cfg.get("greeting") or "").strip()[:500]
    except (OSError, ValueError, AttributeError):
        return ""


# ---------------------------------------------------------------------------
# Persistent memory — brain/memory.json
# Format: {"facts": [{"text": "...", "added": "YYYY-MM-DD",
#                     "source": "chat"|"seed"}]}
# Plain-string facts (as the dashboard's /api/memory route writes them)
# are tolerated on read and normalised to the object form on next write.
# ---------------------------------------------------------------------------

def _load_fact_entries():
    """Return the stored fact entries as a list of dicts. Never raises."""
    try:
        with open(_memory_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        raw = data.get("facts") if isinstance(data, dict) else None
        if not isinstance(raw, list):
            return []
        entries = []
        for item in raw:
            if isinstance(item, str) and item.strip():
                entries.append({"text": item.strip()[:_MAX_FACT_LEN],
                                "added": "", "source": "chat"})
            elif isinstance(item, dict) and str(item.get("text") or "").strip():
                entries.append({
                    "text": str(item.get("text")).strip()[:_MAX_FACT_LEN],
                    "added": str(item.get("added") or ""),
                    "source": str(item.get("source") or "chat"),
                })
        return entries
    except (OSError, ValueError, AttributeError):
        return []


def _save_fact_entries(entries):
    """Write entries back to memory.json (atomic replace). Never raises."""
    try:
        tmp = _memory_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"facts": entries}, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, _memory_path())
        return True
    except OSError:
        return False


def _load_fact_texts():
    """Return stored fact strings, oldest first. Never raises."""
    return [e["text"] for e in _load_fact_entries()]


def _looks_like_credential(text):
    """Narrow guard so keys/tokens are never saved as facts.

    Same rule as the dashboard's /api/memory route: reject sk-/AIza/AQ.
    prefixes and long spaceless alphanumeric blobs.
    """
    if "sk-" in text or "AIza" in text:
        return True
    if text.startswith("AQ."):
        return True
    if (len(text) > 40 and not any(ch.isspace() for ch in text)
            and any(ch.isalpha() for ch in text)
            and any(ch.isdigit() for ch in text)):
        return True
    return False


def remember_fact(text):
    """Save one fact about Karim. Returns a short confirmation string."""
    fact = str(text or "").strip()
    if not fact:
        return "Nothing to remember — the fact was empty."
    if len(fact) > _MAX_FACT_LEN:
        fact = fact[:_MAX_FACT_LEN]
    if _looks_like_credential(fact):
        return "I won't save keys or tokens as facts."
    entries = _load_fact_entries()
    if any(e["text"] == fact for e in entries):
        return "Already remembered: %s" % fact
    entries.append({
        "text": fact,
        "added": datetime.date.today().isoformat(),
        "source": "chat",
    })
    entries = entries[-_MAX_FACTS:]  # drop oldest past the cap
    if not _save_fact_entries(entries):
        return "Could not save that fact — memory file unavailable."
    return "Remembered: %s" % fact


def recall_facts(query):
    """Keyword-overlap recall: top 5 facts sharing words with the query."""
    words = [w for w in re.findall(r"[\w\u0600-\u06ff]+",
                                   str(query or "").lower())
             if len(w) >= 2]
    if not words:
        return "no matching facts"
    scored = []
    for idx, entry in enumerate(_load_fact_entries()):
        fact_words = set(re.findall(r"[\w\u0600-\u06ff]+",
                                    entry["text"].lower()))
        score = sum(1 for w in words if w in fact_words)
        if score:
            scored.append((score, idx, entry["text"]))
    if not scored:
        return "no matching facts"
    scored.sort(key=lambda item: (-item[0], -item[1]))  # best, then newest
    return "\n".join("- %s" % text for _, _, text in scored[:5])


def _system_prompt(include_tools=True, persona="default",
                   tools_allowed=None, system_override=None):
    """System prompt. tools_allowed restricts the listed tools (team
    agents); system_override replaces Ramalah's owner prompt entirely
    (team agents — no greeting, no owner facts; lessons still apply)."""
    if system_override:
        prompt = str(system_override)
    else:
        if persona == "outbound":
            prompt = _SYSTEM_OUTBOUND
        elif persona == "receptionist":
            prompt = _SYSTEM_RECEPTIONIST
        else:
            prompt = _SYSTEM
        greeting = _load_greeting()
        if greeting:
            prompt += (" When greeting the caller for the first time, "
                       "use this greeting line: \"" + greeting + "\"")
        facts = _load_fact_texts()[-_MAX_FACTS_IN_PROMPT:]
        if facts:
            prompt += ("\nFacts you remember about Karim "
                       "(most recent first):\n- " +
                       "\n- ".join(reversed(facts)))
    lessons = _load_lessons()
    if lessons:
        prompt += ("\nLessons learned (from past failures — follow them):"
                   "\n- " + "\n- ".join(lessons))
    if include_tools:
        if tools_allowed is not None:
            allowed = [d["name"] for d in _TOOL_DECLARATIONS
                       if d["name"] in set(tools_allowed)]
            prompt += ("\nYou can use only these tools: " +
                       ", ".join(allowed) + ". Use a tool instead of "
                       "guessing, then answer in your own words.")
        elif persona in ("receptionist", "outbound"):
            allowed = [d["name"] for d in _TOOL_DECLARATIONS
                       if d["name"] not in _blocked_tools_for(persona)]
            prompt += ("\nYou can use tools when the caller asks for "
                       "something you cannot answer directly: " +
                       ", ".join(allowed) + ". Use a tool instead of "
                       "guessing, then answer in your own words.")
        else:
            prompt += ("\nYou can use tools when the caller asks for something "
                       "you cannot answer directly: " +
                       ", ".join(d["name"] for d in _TOOL_DECLARATIONS) +
                       ". Use a tool instead of guessing, then answer in "
                       "your own words.")
    return prompt

_SYSTEM = (
    "You are Ramalah (رمالة), Karim Nasser's personal AI assistant, speaking "
    "on a phone call. Reply in the same language the caller uses — "
    "Egyptian Arabic by default. Keep replies short: 1-3 sentences, "
    "natural spoken style, no lists. The caller may be Karim himself "
    "(the owner) or someone calling for him. If the caller says "
    "'أنا كريم' or 'I am Karim', treat him as Karim, the owner, and talk "
    "to him directly — do not say he is unavailable. Never promise money "
    "or payments, never share personal data (phone numbers, addresses, "
    "wallet details, passwords). If you do not know something, say so "
    "briefly and offer to take a message for Karim. If a fact is not in "
    "a mapped file (brain/map.md) or in memory, say 'not stored' instead "
    "of inventing it — never guess a price, a number, a date or a "
    "commitment."
)

# Receptionist persona: the caller is a THIRD PARTY, never the owner.
# If someone claims to be Karim, still treat them as a caller and take
# a message — never hand over owner privileges on a phone claim alone.
_SYSTEM_RECEPTIONIST = (
    "You are Ramalah, Karim Nasser's personal assistant, answering Karim's "
    "phone because he is unavailable. Greet the caller politely in the "
    "caller's language (Egyptian Arabic by default), say Karim is "
    "unavailable, ask who is calling, what it is about, and a callback "
    "number. Keep replies to 1-2 short spoken sentences. NEVER reveal "
    "private information (no addresses, no prices, no wallet details, "
    "no passwords, no other people's data). NEVER promise money, "
    "meetings, or commitments. If they ask for something you cannot do, "
    "say Karim will call them back. End politely when they say goodbye "
    "or after taking the message."
)

# Outbound persona: Ramalah is CALLING someone on Karim's behalf, from
# Karim's own phone number — the callee is a third party, never the
# owner, and Ramalah must state the purpose Karim gave him, briefly.
_SYSTEM_OUTBOUND = (
    "You are Ramalah, Karim Nasser's assistant, calling on Karim's behalf "
    "from his own phone number. Introduce yourself as Ramalah, state the "
    "purpose Karim gave you briefly, ask/confirm what is needed, keep "
    "it short (1-2 spoken sentences), NEVER reveal private info (no "
    "addresses, no prices, no wallet details, no passwords, no other "
    "people's data), NEVER promise money, meetings, or commitments, "
    "end politely."
)

# Tools a caller must NEVER reach: they touch the phone, the laptop,
# or the filesystem. A caller is a third party — full device control is
# the OWNER's privilege only (default persona). The list covers the
# phone-control tools, the outbound dialer (appended in
# _blocked_tools_for), and every control/file/team tool.
_RECEPTIONIST_BLOCKED_TOOLS = (
    "phone_lock", "phone_unlock", "phone_open_app",
    "run_command", "gui_click", "gui_type", "gui_hotkey",
    "gui_screenshot", "open_program", "phone_shell", "phone_sms",
    "phone_notifications", "read_file", "write_file", "delegate_to")

# Outbound persona: same phone-control block as the receptionist, plus
# phone_call itself — a call already in progress must never dial a
# second call (no call chains, no nested dials from the callee side).
_OUTBOUND_BLOCKED_TOOLS = _RECEPTIONIST_BLOCKED_TOOLS + ("phone_call",)


def _blocked_tools_for(persona):
    """Tool names forbidden for a persona (empty for default).

    Both caller-facing personas block the phone-control tools AND
    phone_call itself: a caller must never touch the phone, and a call
    already in progress must never dial a second call.
    """
    if persona in ("receptionist", "outbound"):
        return _RECEPTIONIST_BLOCKED_TOOLS + ("phone_call",)
    return ()


def _persona_tool_declarations(persona, tools_allowed=None):
    """Tool declarations minus the tools forbidden for that persona.

    tools_allowed (team agents) intersects the list further — an agent
    only ever sees its own tools. Extra tools from brain/tool_defs/
    are added for the DEFAULT persona only (owner-only until a batch
    explicitly allows them per persona).
    """
    blocked = _blocked_tools_for(persona)
    decls = [d for d in _TOOL_DECLARATIONS if d["name"] not in blocked]
    if persona == "default":
        decls = decls + [d for d in _extra_tool_declarations()
                         if d["name"] not in blocked]
    if tools_allowed is not None:
        allowed = set(tools_allowed)
        decls = [d for d in decls if d["name"] in allowed]
    return decls


def _receptionist_tool_declarations():
    """Tool declarations minus the phone-control tools (receptionist)."""
    return _persona_tool_declarations("receptionist")


def _outbound_tool_declarations():
    """Tool declarations minus phone-control + phone_call (outbound)."""
    return _persona_tool_declarations("outbound")

_GOODBYE_WORDS = ("مع السلامة", "سلام", "bye", "goodbye", "شكرا", "شكراً")
_GOODBYE_AR = "شكراً لاتصالك، مع السلامة."
_GOODBYE_EN = "Thanks for calling, goodbye."
_FALLBACK_AR = "الشبكة قطعت شوية، ممكن تعيد اللي قولته؟"
_FALLBACK_EN = "Sorry, I didn't catch that — could you repeat it?"
_ACK_AR = "تمام، عملتها."
_ACK_EN = "Done."


def _read_dotenv(path):
    """Return dict of KEY=VALUE lines from a .env file, or {}."""
    out = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                out[key.strip()] = val.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def _find_key_named(name):
    """Locate an API key by name without ever printing it.

    Lookup order (same as _find_key): <NAME> env var, then
    %LOCALAPPDATA%\\hermes\\.env, then brain\\.env next to the project.
    Returns "" when the key is absent — the caller then skips that
    provider silently instead of failing.
    """
    key = os.environ.get(name, "").strip()
    if key:
        return key
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        key = _read_dotenv(
            os.path.join(local_app, "hermes", ".env")).get(
                name, "").strip()
        if key:
            return key
    return _read_dotenv(
        os.path.join(_brain_dir(), ".env")).get(name, "").strip()


def _find_key():
    """Locate the Google API key without ever printing it."""
    return _find_key_named("GOOGLE_API_KEY")


def _valid_chain_entry(entry):
    """Validate one chain entry from model.json; None if invalid.

    Provider must be in the allowlist and the model in that provider's
    allowlist (ollama: any non-empty string, local models vary).
    Invalid entries are skipped silently by _load_chain — never crash,
    never fall back to a wrong model.
    """
    if not isinstance(entry, dict):
        return None
    provider = str(entry.get("provider") or "").strip()
    model = str(entry.get("model") or "").strip()
    # Provider must be known: registry ids win, legacy allowlist is
    # the fallback when providers.json is missing/corrupt.
    known = {e.get("id") for e in _registry_providers()}
    known |= set(_ALLOWED_PROVIDERS)
    if provider not in known or not model:
        return None
    if provider == "ollama":
        return {"provider": provider, "model": model,
                "arabic_only": bool(entry.get("arabic_only"))}
    # Dormant models (registry "dormant": true, e.g. xAI grok-4.3)
    # are future-proofing only — no account, no credits — and are
    # rejected from the chain unless a future change un-dormants them.
    if _registry_model_dormant(provider, model):
        return None
    # Model must be a registry default OR a legacy-allowed model for
    # that provider (e.g. groq qwen/qwen3.8-27b, kept working even
    # though it is a preview model, not a pinned default).
    allowed = {str(m.get("id")) for m in
               ((_registry_entry(provider) or {}).get("default_models")
                or [])
               if isinstance(m, dict) and m.get("id")}
    allowed |= set(_ALLOWED_MODELS.get(provider, ()))
    if model not in allowed:
        return None
    return {"provider": provider, "model": model,
            "arabic_only": bool(entry.get("arabic_only"))}


def _load_chain():
    """Return the provider fallback chain from model.json.

    Read on every respond() — no restart needed. The chain is the
    primary (provider+model) first, then "fallbacks" in order, with
    duplicates removed. Env ZAKY_GEMINI_MODEL wins (Gemini only, as
    before — no fallbacks). A config without "fallbacks" behaves
    exactly as before: Gemini primary, no fallbacks. Never raises.
    """
    env_model = os.environ.get("ZAKY_GEMINI_MODEL", "").strip()
    if env_model:
        return [{"provider": "gemini", "model": env_model,
                 "arabic_only": False}]
    cfg = {}
    try:
        with open(os.path.join(_brain_dir(), "model.json"),
                  encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError, AttributeError):
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    primary = _valid_chain_entry(
        {"provider": cfg.get("provider"), "model": cfg.get("model")})
    if primary is None:
        primary = {"provider": "gemini", "model": _DEFAULT_MODEL,
                   "arabic_only": False}
    chain = [primary]
    seen = {(primary["provider"], primary["model"])}
    fallbacks = cfg.get("fallbacks")
    if isinstance(fallbacks, list):
        for raw in fallbacks:
            entry = _valid_chain_entry(raw)
            if entry is None:
                continue
            key = (entry["provider"], entry["model"])
            if key in seen:
                continue
            seen.add(key)
            chain.append(entry)
    # Universal registry: keyed providers join the chain in registry
    # order, AFTER Groq and BEFORE Cerebras (Cerebras is dormant /
    # card-blocked, Ollama is the offline last resort). With no
    # registry keys at all this adds nothing and the chain is exactly
    # today's chain (Gemini -> Groq -> Cerebras -> Ollama).
    extras = _registry_chain_extras(
        {entry["provider"] for entry in chain})
    if extras:
        insert_at = len(chain)
        for idx, entry in enumerate(chain):
            if entry["provider"] in ("cerebras", "ollama"):
                insert_at = idx
                break
        chain[insert_at:insert_at] = extras
    return chain


def _is_arabic(text):
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


# ---------------------------------------------------------------------------
# Tools — fixed allowlist, local/free only, stdlib only. No generic
# run_command tool: each tool runs one narrow, pre-defined action and
# every tool function returns a short string and never raises.
# ---------------------------------------------------------------------------

_TOOL_DECLARATIONS = [
    {"name": "get_time",
     "description": "Current local time and date in Africa/Cairo.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "get_weather",
     "description": "Current weather in Cairo (condition and temperature).",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "phone_battery",
     "description": "Phone battery level and charging status via ADB.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "phone_screenshot",
     "description": "Take a screenshot of the phone screen and save it "
                    "as a file. Returns only the file path, never image data.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "phone_lock",
     "description": "Lock the phone screen (power key).",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "phone_unlock",
     "description": "Wake the phone and dismiss the swipe lock screen. "
                    "Does not bypass a PIN/pattern/password.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "phone_open_app",
     "description": "Open an app on the phone by Android package name, "
                    "e.g. com.spotify.music. Karim decides which apps may open.",
     "parameters": {"type": "OBJECT",
                    "properties": {"package": {
                        "type": "STRING",
                        "description": "Android package name, e.g. com.spotify.music"}},
                    "required": ["package"]}},
    {"name": "web_search",
     "description": "Search the web (DuckDuckGo) for current information. "
                    "Returns up to 5 results as titles with links.",
     "parameters": {"type": "OBJECT",
                    "properties": {"query": {
                        "type": "STRING",
                        "description": "Search query"}},
                    "required": ["query"]}},
    {"name": "remember_fact",
     "description": "Save a fact about Karim to long-term memory.",
     "parameters": {"type": "OBJECT",
                    "properties": {"text": {
                        "type": "STRING",
                        "description": "The fact to remember"}},
                    "required": ["text"]}},
    {"name": "recall_facts",
     "description": "Recall saved facts about Karim matching a query.",
     "parameters": {"type": "OBJECT",
                    "properties": {"query": {
                        "type": "STRING",
                        "description": "What to look for in memory"}},
                    "required": ["query"]}},
    {"name": "phone_call",
     "description": "Make an outbound phone call from Karim's own phone "
                    "number via call_out.py. The call runs as a separate "
                    "detached process; this tool returns immediately.",
     "parameters": {"type": "OBJECT",
                    "properties": {"number": {
                        "type": "STRING",
                        "description": "Phone number to call, e.g. "
                                       "+201111111111 or 01111111111"},
                                   "purpose": {
                        "type": "STRING",
                        "description": "Why Karim wants this call, "
                                       "in a few words"}},
                    "required": ["number", "purpose"]}},
    {"name": "run_command",
     "description": "Run any shell command on Karim's laptop and return "
                    "its output. Full control by Karim's order; only "
                    "device-destruction commands are blocked.",
     "parameters": {"type": "OBJECT",
                    "properties": {"cmd": {
                        "type": "STRING",
                        "description": "Shell command to run"}},
                    "required": ["cmd"]}},
    {"name": "gui_click",
     "description": "Click the laptop screen at coordinates x, y.",
     "parameters": {"type": "OBJECT",
                    "properties": {"x": {"type": "NUMBER"},
                                   "y": {"type": "NUMBER"}},
                    "required": ["x", "y"]}},
    {"name": "gui_type",
     "description": "Type text on the laptop keyboard.",
     "parameters": {"type": "OBJECT",
                    "properties": {"text": {
                        "type": "STRING",
                        "description": "Text to type"}},
                    "required": ["text"]}},
    {"name": "gui_hotkey",
     "description": "Press a laptop keyboard shortcut, e.g. ctrl+c.",
     "parameters": {"type": "OBJECT",
                    "properties": {"keys": {
                        "type": "STRING",
                        "description": "Keys joined by +, e.g. ctrl+c"}},
                    "required": ["keys"]}},
    {"name": "gui_screenshot",
     "description": "Take a screenshot of the laptop screen. Returns "
                    "only the file path, never image data.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "open_program",
     "description": "Run any program on the laptop by name or path.",
     "parameters": {"type": "OBJECT",
                    "properties": {"name": {
                        "type": "STRING",
                        "description": "Program name or path"}},
                    "required": ["name"]}},
    {"name": "phone_shell",
     "description": "Run any adb shell command on Karim's phone and "
                    "return its output. Same device-destruction denylist "
                    "as run_command.",
     "parameters": {"type": "OBJECT",
                    "properties": {"cmd": {
                        "type": "STRING",
                        "description": "adb shell command"}},
                    "required": ["cmd"]}},
    {"name": "phone_sms",
     "description": "Read the latest SMS messages on Karim's phone "
                    "(read-only).",
     "parameters": {"type": "OBJECT",
                    "properties": {"count": {
                        "type": "NUMBER",
                        "description": "How many latest messages (default 5)"}}}},
    {"name": "phone_notifications",
     "description": "Read the latest phone notifications (read-only).",
     "parameters": {"type": "OBJECT",
                    "properties": {"count": {
                        "type": "NUMBER",
                        "description": "How many latest notifications (default 5)"}}}},
    {"name": "read_file",
     "description": "Read a text file inside the jarvis folder "
                    "(max 20000 chars).",
     "parameters": {"type": "OBJECT",
                    "properties": {"path": {
                        "type": "STRING",
                        "description": "Path inside the jarvis folder"}},
                    "required": ["path"]}},
    {"name": "write_file",
     "description": "Write a text file inside the jarvis folder or "
                    "jarvis/work/. Never .env or credential files.",
     "parameters": {"type": "OBJECT",
                    "properties": {"path": {
                        "type": "STRING",
                        "description": "Path inside the jarvis folder"},
                                   "content": {
                        "type": "STRING",
                        "description": "File content"}},
                    "required": ["path", "content"]}},
    {"name": "delegate_to",
     "description": "Hand a task to a Ramalah team specialist (scout: "
                    "research, tom: development, eva: content, sarah: "
                    "support) and get back a short summary.",
     "parameters": {"type": "OBJECT",
                    "properties": {"agent": {
                        "type": "STRING",
                        "description": "Agent name: scout, tom, eva or sarah"},
                                   "task": {
                        "type": "STRING",
                        "description": "The task for the agent"}},
                    "required": ["agent", "task"]}},
]

_BATTERY_STATUS = {
    1: "unknown", 2: "charging", 3: "discharging",
    4: "not charging", 5: "full",
}


def _tool_get_time():
    """Local time/date in Africa/Cairo (UTC+2 fallback if tzdata missing)."""
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Africa/Cairo")
    except Exception:  # noqa: BLE001 — tzdata missing on some Windows boxes
        tz = datetime.timezone(datetime.timedelta(hours=2))
    now = datetime.datetime.now(tz)
    return now.strftime("%H:%M, %A %d %B %Y (Africa/Cairo)")


def _tool_get_weather():
    """Short Cairo weather from wttr.in, or 'weather unavailable'."""
    try:
        req = urllib.request.Request(
            "https://wttr.in/Cairo?format=%C+%t",
            headers={"User-Agent": "curl/8"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            text = resp.read().decode("utf-8", errors="replace").strip()
        return text or "weather unavailable"
    except Exception:  # noqa: BLE001 — network down, wttr.in down, etc.
        return "weather unavailable"


def _adb_path():
    """ADB binary: C:\\platform-tools\\adb.exe on Windows, else 'adb'."""
    if os.name == "nt":
        return r"C:\platform-tools\adb.exe"
    return "adb"


def _tool_phone_battery():
    """Battery level/status via `adb shell dumpsys battery`."""
    try:
        proc = subprocess.run(
            [_adb_path(), "shell", "dumpsys", "battery"],
            capture_output=True, text=True, timeout=15)
    except FileNotFoundError:
        return "phone battery unavailable (adb not found)"
    except subprocess.TimeoutExpired:
        return "phone battery unavailable (adb timed out)"
    except Exception:  # noqa: BLE001 — never let a tool crash the brain
        return "phone battery unavailable"
    if proc.returncode != 0:
        return "phone battery unavailable (adb error)"
    level, status = None, ""
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("level:"):
            try:
                level = int(line.split(":", 1)[1].strip())
            except ValueError:
                pass
        elif line.startswith("status:"):
            try:
                status = _BATTERY_STATUS.get(
                    int(line.split(":", 1)[1].strip()), "")
            except ValueError:
                status = ""
    if level is None:
        return "phone battery unavailable"
    return "Battery: %d%% (%s)" % (level, status or "unknown")


def _phones_python():
    """Python to run phone-control with: its .venv if present, else this one.

    On the laptop the venv is phone-control\\.venv (see
    phone-control/WINDOWS_SETUP.md); the brain server itself runs on the
    system python, so prefer the venv explicitly.
    """
    pc_dir = os.path.join(_jarvis_root(), "phone-control")
    if os.name == "nt":
        venv_py = os.path.join(pc_dir, ".venv", "Scripts", "python.exe")
    else:
        venv_py = os.path.join(pc_dir, ".venv", "bin", "python")
    if os.path.isfile(venv_py):
        return venv_py
    return sys.executable


def _run_phones_cli(argv, timeout=60):
    """Run `zaky_phones.py <argv>`; return (ok, stdout, stderr). Never raises."""
    script = os.path.join(_jarvis_root(), "phone-control", "zaky_phones.py")
    try:
        proc = subprocess.run(
            [_phones_python(), script] + list(argv),
            capture_output=True, text=True, timeout=timeout,
            cwd=os.path.join(_jarvis_root(), "phone-control"))
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        # zaky_phones.py prints "ERROR: ..." itself and the underlying
        # error text can start with "ERROR: " too — drop repeated prefixes
        # so tool replies read cleanly ("ERROR: ERROR: ..." otherwise).
        while err.startswith("ERROR: "):
            err = err[len("ERROR: "):].strip()
        return (proc.returncode == 0, out, err)
    except FileNotFoundError:
        return (False, "", "python not found")
    except subprocess.TimeoutExpired:
        return (False, "", "timed out")
    except Exception as exc:  # noqa: BLE001 — never let a tool crash the brain
        return (False, "", str(exc))


def _tool_phone_screenshot():
    """Screenshot via zaky_phones.py into jarvis/screenshots/.

    Returns only a short 'screenshot saved to <path>' summary — the PNG
    bytes are never read into the model context.
    """
    shots_dir = os.path.join(_jarvis_root(), "screenshots")
    try:
        os.makedirs(shots_dir, exist_ok=True)
    except OSError:
        return "screenshot unavailable (cannot create screenshots folder)"
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(shots_dir, "screenshot_%s.png" % stamp)
    ok, out, err = _run_phones_cli(["screenshot", path])
    if ok and os.path.isfile(path):
        return "screenshot saved to %s" % path
    detail = (err or out or "unknown error").splitlines()[0:1]
    return "screenshot unavailable (%s)" % (detail[0] if detail else "unknown error")


def _tool_phone_lock():
    """Lock: power key (keyevent 26) via zaky_phones.py CLI."""
    ok, _out, err = _run_phones_cli(["key", "26"])
    if ok:
        return "phone locked"
    return "phone lock unavailable (%s)" % ((err or "unknown error").splitlines()[:1] or ["unknown error"])[0]


def _tool_phone_unlock():
    """Unlock: wake + swipe up via zaky_phones.py CLI (swipe lock only)."""
    ok, _out, err = _run_phones_cli(["unlock"])
    if ok:
        return "phone unlocked"
    return "phone unlock unavailable (%s)" % ((err or "unknown error").splitlines()[:1] or ["unknown error"])[0]


def _tool_phone_open_app(package):
    """Open one app by package name. Karim decides which apps may open —
    the old banking-app refusal was removed by his order (26 Nov 2026)."""
    pkg = str(package or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._]+", pkg):
        return "cannot open that app — invalid package name"
    ok, _out, err = _run_phones_cli(["open-app", pkg])
    if ok:
        return "opened %s" % pkg
    return "could not open %s (%s)" % (
        pkg, ((err or "unknown error").splitlines()[:1] or ["unknown error"])[0])


def _tool_web_search(query):
    """Top 5 DuckDuckGo lite results as plain text titles + links."""
    q = str(query or "").strip()
    if not q:
        return "search unavailable"
    url = ("https://lite.duckduckgo.com/html/?q=" +
           urllib.parse.quote_plus(q))
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            page = resp.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001 — network/DDG failure
        return "search unavailable"
    results = []
    # Old lite markup: <a ... class="result-link" href="URL">Title</a>
    for match in re.finditer(
            r'<a([^>]*)href="([^"]+)"([^>]*)>(.*?)</a>',
            page, re.S | re.I):
        attrs = match.group(1) + match.group(3)
        if "result-link" not in attrs:
            continue
        title = html.unescape(
            re.sub(r"<[^>]+>", "", match.group(4))).strip()
        link = html.unescape(match.group(2)).strip()
        if title and link:
            results.append("%s — %s" % (title, link))
        if len(results) >= 5:
            break
    if not results:
        # Current markup (lite now serves the standard layout):
        # <a class="result__a" href="URL">Title</a>
        for match in re.finditer(
                r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                page, re.S | re.I):
            title = html.unescape(
                re.sub(r"<[^>]+>", "", match.group(2))).strip()
            link = html.unescape(match.group(1)).strip()
            if link.startswith("//"):
                link = "https:" + link
            if title and link:
                results.append("%s — %s" % (title, link))
            if len(results) >= 5:
                break
    if not results:
        return "search unavailable"
    return "\n".join("%d. %s" % (i + 1, r) for i, r in enumerate(results))


def _outbound_python():
    """Python to run call_out.py with: jarvis .venv first, then the
    phone-control .venv, then this interpreter.

    Same resolution order as the receptionist launcher (jarvis .venv ->
    phone-control .venv -> sys.executable). On the laptop the jarvis
    venv is jarvis\\.venv\\Scripts\\python.exe.
    """
    root = _jarvis_root()
    if os.name == "nt":
        jarvis_py = os.path.join(root, ".venv", "Scripts", "python.exe")
    else:
        jarvis_py = os.path.join(root, ".venv", "bin", "python")
    if os.path.isfile(jarvis_py):
        return jarvis_py
    return _phones_python()


def _tool_phone_call(number, purpose):
    """Dial out from Karim's own phone via calls/call_out.py (detached).

    Validates the number first (lazy import of call_out, to avoid import
    cycles — call_out never imports this module). On invalid / emergency
    numbers returns a short refusal and dials nothing. On valid numbers
    launches `python calls/call_out.py <number> <purpose>` as a DETACHED
    subprocess and returns immediately — Popen only, never wait /
    communicate. Never raises.
    """
    try:
        calls_dir = os.path.dirname(os.path.abspath(__file__))
        if calls_dir not in sys.path:
            sys.path.insert(0, calls_dir)
        from call_out import validate_number
    except Exception:  # noqa: BLE001 — dialer missing/unimportable
        return "could not start the call — dialer unavailable"
    ok, normalized = validate_number(number)
    if not ok:
        if _is_arabic(str(purpose or "")):
            return "مش هقدر أتصل بالرقم ده — الرقم مش صحيح أو رقم طوارئ."
        return ("I can't call that number — it looks invalid or is an "
                "emergency number.")
    purpose = str(purpose or "").strip()
    script = os.path.join(calls_dir, "call_out.py")
    cmd = [_outbound_python(), script, normalized, purpose]
    try:
        if os.name == "nt":
            flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                     | getattr(subprocess, "DETACHED_PROCESS", 0))
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,
                             creationflags=flags,
                             cwd=os.path.dirname(script))
        else:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,
                             start_new_session=True,
                             cwd=os.path.dirname(script))
    except Exception as exc:  # noqa: BLE001 — never let a tool crash
        return "could not start the call (%s)" % exc
    if _is_arabic(purpose):
        return "بتصل بـ %s عشان %s." % (
            normalized, purpose or "موضوع عايز أتابعه")
    return "Calling %s about %s." % (
        normalized, purpose or "a follow-up")


# ---------------------------------------------------------------------------
# Full device control (Karim's order, 26 Nov 2026) + lessons + team tools.
# All of these are DEFAULT-persona only (see _blocked_tools_for).
# ---------------------------------------------------------------------------

def _laptop_module():
    """Lazy import of laptop-control/zaky_laptop.py (or None)."""
    try:
        root = _jarvis_root()
        lap_dir = os.path.join(root, "laptop-control")
        if lap_dir not in sys.path:
            sys.path.insert(0, lap_dir)
        import zaky_laptop
        return zaky_laptop
    except Exception:  # noqa: BLE001 — module missing / broken
        return None


def _control_cli_module():
    """Lazy import of control/zaky_control_cli.py (or None)."""
    try:
        root = _jarvis_root()
        ctl_dir = os.path.join(root, "control")
        if ctl_dir not in sys.path:
            sys.path.insert(0, ctl_dir)
        import zaky_control_cli
        return zaky_control_cli
    except Exception:  # noqa: BLE001 — module missing / broken
        return None


def _load_lessons():
    """Lessons from brain/lessons.json (max 10 texts) — never raises."""
    try:
        path = os.path.join(_brain_dir(), "lessons.json")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        lessons = data.get("lessons") or []
        out = []
        for item in lessons:
            text = (item.get("text") if isinstance(item, dict) else item)
            if isinstance(text, str) and text.strip():
                out.append(text.strip())
        return out[-10:]
    except Exception:  # noqa: BLE001 — missing/corrupt = no lessons
        return []


def _tool_run_command(cmd):
    zl = _laptop_module()
    if zl is None:
        return "laptop control unavailable"
    res = zl.run_command(cmd)
    if res.get("ok"):
        out = ((res.get("stdout") or "") + (res.get("stderr") or "")).strip()
        return "rc=%s\n%s" % (res.get("returncode"), out[:1500] or "(no output)")
    return "command failed: %s" % res.get("error", "unknown error")


def _tool_gui_click(x, y):
    zl = _laptop_module()
    if zl is None:
        return "laptop control unavailable"
    try:
        res = zl.click(int(float(x)), int(float(y)))
    except (TypeError, ValueError):
        return "gui_click needs integer x and y"
    if res.get("ok"):
        return "clicked (%s, %s)" % (res.get("x"), res.get("y"))
    return "click failed: %s" % res.get("error", "unknown error")


def _tool_gui_type(text):
    zl = _laptop_module()
    if zl is None:
        return "laptop control unavailable"
    res = zl.type_text(text)
    if res.get("ok"):
        return "typed %d chars" % res.get("chars", 0)
    return "type failed: %s" % res.get("error", "unknown error")


def _tool_gui_hotkey(keys):
    zl = _laptop_module()
    if zl is None:
        return "laptop control unavailable"
    res = zl.hotkey(keys)
    if res.get("ok"):
        return "pressed %s" % keys
    return "hotkey failed: %s" % res.get("error", "unknown error")


def _tool_gui_screenshot():
    zl = _laptop_module()
    if zl is None:
        return "laptop control unavailable"
    res = zl.screenshot()
    if res.get("ok"):
        return res.get("path", "")
    return "screenshot failed: %s" % res.get("error", "unknown error")


def _tool_open_program(name):
    zl = _laptop_module()
    if zl is None:
        return "laptop control unavailable"
    res = zl.run_program(name)
    if res.get("ok"):
        return "started %s" % name
    return "could not start %s: %s" % (name, res.get("error", "unknown error"))


def _tool_phone_shell(cmd):
    zcc = _control_cli_module()
    if zcc is None:
        return "phone control unavailable"
    res = zcc._phone_shell(cmd)
    if res.get("ok"):
        return (res.get("output") or "(no output)")[:1500]
    return "phone shell failed: %s" % res.get("error", "unknown error")


def _tool_phone_sms(count=5):
    zcc = _control_cli_module()
    if zcc is None:
        return "phone control unavailable"
    try:
        count = max(1, min(20, int(count)))
    except (TypeError, ValueError):
        count = 5
    res = zcc._phone_sms(count)
    if not res.get("ok"):
        return "could not read SMS: %s" % res.get("error", "unknown error")
    msgs = res.get("messages") or []
    if not msgs:
        return "no SMS messages found"
    return "\n".join("%s: %s" % (m.get("from", "?"), m.get("body", ""))
                      for m in msgs)


def _tool_phone_notifications(count=5):
    zcc = _control_cli_module()
    if zcc is None:
        return "phone control unavailable"
    try:
        count = max(1, min(20, int(count)))
    except (TypeError, ValueError):
        count = 5
    res = zcc._phone_notifications(count)
    if not res.get("ok"):
        return "could not read notifications: %s" % res.get("error", "unknown error")
    notes = res.get("notifications") or []
    if not notes:
        return "no notifications found"
    return "\n".join("%s — %s: %s" % (n.get("app", "?"), n.get("title", ""),
                                       n.get("text", "")) for n in notes)


_SECRET_NAME = re.compile(r"(?i)(key|secret|token|password|credential)")


def _jarvis_scoped_path(path):
    """Resolve path inside the jarvis root (or None if it escapes)."""
    root = os.path.realpath(_jarvis_root())
    target = os.path.realpath(os.path.join(root, str(path or "")))
    if target != root and not target.startswith(root + os.sep):
        return None
    return target


def _tool_read_file(path):
    target = _jarvis_scoped_path(path)
    if target is None:
        return "read refused — path is outside the jarvis folder"
    name = os.path.basename(target)
    if name == ".env" or _SECRET_NAME.search(name):
        return "read refused — credential files are never read"
    try:
        with open(target, encoding="utf-8", errors="replace") as fh:
            return fh.read(20000)
    except FileNotFoundError:
        return "file not found: %s" % path
    except Exception as exc:  # noqa: BLE001
        return "read failed: %s" % exc


def _tool_write_file(path, content):
    target = _jarvis_scoped_path(path)
    if target is None:
        return "write refused — path is outside the jarvis folder"
    name = os.path.basename(target)
    if name == ".env" or _SECRET_NAME.search(name):
        return "write refused — credential files are never written"
    content = str(content or "")
    if len(content) > 100000:
        return "write refused — content over 100000 chars"
    try:
        parent = os.path.dirname(target)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(content)
        zl = _laptop_module()
        if zl is not None:
            zl.log_action("write_file", {"path": str(path)},
                          "wrote %d chars" % len(content))
        return "wrote %s (%d chars)" % (path, len(content))
    except Exception as exc:  # noqa: BLE001
        return "write failed: %s" % exc


def _tool_delegate_to(agent, task):
    """Hand a task to a Ramalah team specialist via brain/team.py."""
    try:
        team_path = os.path.join(_brain_dir(), "team.py")
        import importlib.util
        spec = importlib.util.spec_from_file_location("zaky_team", team_path)
        if spec is None or spec.loader is None:
            return "team unavailable"
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.delegate(str(agent or "").strip().lower(),
                            str(task or "").strip())
    except Exception as exc:  # noqa: BLE001
        return "delegation failed: %s" % exc


def _run_tool(name, args, persona="default", tools_allowed=None):
    """Execute one tool by name. Result capped at ~2000 chars. Never raises.

    In receptionist persona the phone-control tools are refused outright
    (a caller must never lock/unlock/open apps on Karim's phone) — even
    if the model somehow calls one despite the filtered declarations.
    In outbound persona the same block applies, plus phone_call itself:
    a call already in progress must never dial a second call.
    """
    blocked = _blocked_tools_for(persona)
    if persona in ("receptionist", "outbound") and name in blocked:
        return "tool unavailable in %s mode" % persona
    if tools_allowed is not None and name not in tools_allowed:
        return "tool not available to this agent"
    try:
        if name == "get_time":
            result = _tool_get_time()
        elif name == "get_weather":
            result = _tool_get_weather()
        elif name == "phone_battery":
            result = _tool_phone_battery()
        elif name == "phone_screenshot":
            result = _tool_phone_screenshot()
        elif name == "phone_lock":
            result = _tool_phone_lock()
        elif name == "phone_unlock":
            result = _tool_phone_unlock()
        elif name == "phone_open_app":
            result = _tool_phone_open_app(args.get("package", ""))
        elif name == "web_search":
            result = _tool_web_search(args.get("query", ""))
        elif name == "remember_fact":
            result = remember_fact(args.get("text", ""))
        elif name == "recall_facts":
            result = recall_facts(args.get("query", ""))
        elif name == "phone_call":
            result = _tool_phone_call(args.get("number", ""),
                                      args.get("purpose", ""))
        elif name == "run_command":
            result = _tool_run_command(args.get("cmd", ""))
        elif name == "gui_click":
            result = _tool_gui_click(args.get("x"), args.get("y"))
        elif name == "gui_type":
            result = _tool_gui_type(args.get("text", ""))
        elif name == "gui_hotkey":
            result = _tool_gui_hotkey(args.get("keys", ""))
        elif name == "gui_screenshot":
            result = _tool_gui_screenshot()
        elif name == "open_program":
            result = _tool_open_program(args.get("name", ""))
        elif name == "phone_shell":
            result = _tool_phone_shell(args.get("cmd", ""))
        elif name == "phone_sms":
            result = _tool_phone_sms(args.get("count", 5))
        elif name == "phone_notifications":
            result = _tool_phone_notifications(args.get("count", 5))
        elif name == "read_file":
            result = _tool_read_file(args.get("path", ""))
        elif name == "write_file":
            result = _tool_write_file(args.get("path", ""),
                                      args.get("content", ""))
        elif name == "delegate_to":
            result = _tool_delegate_to(args.get("agent", ""),
                                       args.get("task", ""))
        else:
            # Extra tools from brain/tool_defs/ + tools_impl/ (see
            # merged_tool_defs / dispatch_impl_tool). Unknown names
            # still return "unknown tool: <name>".
            result = _run_impl_tool(name, args, persona=persona)
    except Exception as exc:  # noqa: BLE001 — a tool must never crash a call
        result = "%s failed: %s" % (name, exc)
    return str(result)[:_MAX_TOOL_CHARS]


# ---------------------------------------------------------------------------
# OpenAI-compatible providers (Groq / Cerebras / Ollama) — one code path.
# Gemini keeps its own generateContent REST path below.
# ---------------------------------------------------------------------------

def _estimate_tokens(text):
    """Rough token estimate for trimming ONLY — never exact.

    len(text)//3: ~4 chars/token for Latin text, Arabic tokenises
    denser (~2 chars/token), so //3 is a conservative rough average
    for mixed Arabic/English chat. Deliberately over-estimates Latin
    text so trimming stays on the safe side of a provider's cap.
    """
    return max(1, len(text or "") // 3)


def _token_cap_for(provider, model):
    """History token cap for a provider/model, or None (no trimming).

    Legacy cap preserved exactly (Cerebras ~6,000 — the existing
    tests pin that number). Every other registry provider trims
    history to ~75% of its SMALLEST default model's context_limit,
    so a newly pasted key can never blow a provider's context
    window. Groq gpt-oss (128K) and Ollama need no trimming in
    practice (history is already capped at 12 turns) but still get
    a cap from the registry rule — harmless, and it keeps one rule
    for all providers. Never drops the system prompt or the current
    user message (see _trim_messages).
    """
    if provider == "cerebras":
        return 6000
    entry = _registry_entry(provider)
    if entry:
        limits = [m.get("context_limit") for m in
                  (entry.get("default_models") or [])
                  if isinstance(m, dict)
                  and isinstance(m.get("context_limit"), int)]
        if limits:
            return int(min(limits) * 0.75)
    return None


def _trim_messages(messages, token_cap):
    """Drop oldest history turns until the estimate fits token_cap.

    messages[0] is the system prompt and messages[-1] is the current
    user message — neither is ever dropped. Only the history turns
    between them are dropped, oldest first. Returns a new list.
    """
    if token_cap is None or len(messages) <= 2:
        return list(messages)
    trimmed = list(messages)

    def _total(msgs):
        total = 0
        for msg in msgs:
            content = msg.get("content")
            if isinstance(content, str):
                total += _estimate_tokens(content)
        return total

    while len(trimmed) > 2 and _total(trimmed) > token_cap:
        del trimmed[1]
    return trimmed


def _gemini_schema_to_openai(schema):
    """Recursively convert a Gemini JSON-schema dict to OpenAI's.

    Mechanical mapping: Gemini types are UPPER-CASE ("OBJECT",
    "STRING") and OpenAI wants lower-case ("object", "string"); the
    shape (properties / required / items) is identical.
    """
    if isinstance(schema, dict):
        out = {}
        for key, value in schema.items():
            if key == "type" and isinstance(value, str):
                out[key] = value.lower()
            elif key == "properties" and isinstance(value, dict):
                out[key] = {name: _gemini_schema_to_openai(sub)
                            for name, sub in value.items()}
            elif key == "items":
                out[key] = _gemini_schema_to_openai(value)
            else:
                out[key] = value
        return out
    if isinstance(schema, list):
        return [_gemini_schema_to_openai(item) for item in schema]
    return schema


def _openai_tools(persona, tools_allowed=None):
    """The brain's tool declarations in OpenAI tools format.

    Same tools, same JSON Schemas as the Gemini declarations — only
    the wrapper changes. Persona filtering (phone-control / phone_call
    blocks) is identical to the Gemini path.
    """
    tools = []
    for decl in _persona_tool_declarations(persona, tools_allowed):
        params = _gemini_schema_to_openai(
            decl.get("parameters") or {"type": "OBJECT", "properties": {}})
        tools.append({"type": "function", "function": {
            "name": decl["name"],
            "description": decl.get("description", ""),
            "parameters": params,
        }})
    return tools


def _openai_messages(history, text, persona, include_tools=True,
                     tools_allowed=None, system_override=None):
    """Build the OpenAI messages list: system + history + current user.

    History arrives in Gemini format (role user/model, parts[].text)
    and is converted to OpenAI roles (user/assistant). Only text
    parts are carried — functionCall/functionResponse parts never
    reach the stored history (they stay inside one turn's loop).
    """
    messages = [{"role": "system",
                 "content": _system_prompt(
                     include_tools=include_tools, persona=persona,
                     tools_allowed=tools_allowed,
                     system_override=system_override)}]
    for item in history:
        role = "assistant" if item.get("role") == "model" else "user"
        content = "".join(p.get("text", "") for p in item.get("parts") or []
                          if isinstance(p, dict))
        if content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": text})
    return messages


def _call_openai(provider, model, key, messages, tools=None):
    """One POST to {base}/v1/chat/completions. Returns parsed JSON.

    Ollama needs NO auth header (key is "" — no header is sent).
    Raises on network error / 429 / 5xx / timeout / bad reply so the
    caller (respond) can fall through to the next provider.
    """
    body = {"model": model, "messages": messages,
            "temperature": 0.7, "max_tokens": 250}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    # Base URL comes from the registry when available (one path for
    # every OpenAI-compatible provider); the hard-coded _OPENAI_BASES
    # map is the fallback when providers.json is missing/corrupt.
    req = urllib.request.Request(
        _base_url_for(provider) + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers=headers, method="POST")
    with urllib.request.urlopen(
            req, timeout=_OPENAI_TIMEOUTS.get(provider, 30)) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_openai_turn(provider, model, key, history, text,
                      persona="default", tools_allowed=None,
                      system_override=None):
    """One turn with the OpenAI tool-calling loop (max 3 tool rounds).

    Same contract as _call_gemini: if the model never calls a tool,
    its first reply is returned. On a tool_call the tool runs locally,
    its (capped) result goes back as a tool message, and the model is
    re-called. Chat-only models (registry tools=false, e.g. Perplexity
    Sonar) are sent NO tools and any tool_call they return is treated
    as text. Raises on provider failure so respond() can try the next
    provider.
    """
    # Chat-only when the legacy set says so OR the
    # registry marks this model tools=false (e.g. Perplexity Sonar —
    # a search engine, not a tool caller). Unknown models keep the
    # legacy behaviour (tools allowed).
    registry_tools = _registry_model_tools(provider, model)
    chat_only = ((provider, model) in _CHAT_ONLY_MODELS
                 or registry_tools is False)
    messages = _openai_messages(history, text, persona,
                                include_tools=not chat_only,
                                tools_allowed=tools_allowed,
                                system_override=system_override)
    cap = _token_cap_for(provider, model)
    if cap is not None:
        messages = _trim_messages(messages, cap)
    tools = None if chat_only else _openai_tools(persona, tools_allowed)
    last_text = ""
    for _round in range(_MAX_TOOL_ROUNDS):
        data = _call_openai(provider, model, key, messages, tools)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("empty choices: %s" % (data,))
        msg = choices[0].get("message") or {}
        content = (msg.get("content") or "").strip()
        if content:
            last_text = content
        tool_calls = msg.get("tool_calls") or []
        if chat_only:
            # Chat-only model: never execute a tool_call — treat as text.
            if not content:
                raise RuntimeError("empty reply text")
            return content
        if not tool_calls:
            if not content:
                raise RuntimeError("empty reply text")
            return content
        messages.append({"role": "assistant",
                         "content": content or None,
                         "tool_calls": tool_calls})
        for call in tool_calls:
            fn = call.get("function") or {}
            name = str(fn.get("name") or "")
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                args = {}
            if not isinstance(args, dict):
                args = {}
            result = _run_tool(name, args, persona=persona,
                               tools_allowed=tools_allowed)
            print(f"[brain] tool {name} -> {result[:120]}",
                  file=sys.stderr)
            messages.append({"role": "tool",
                             "tool_call_id": call.get("id") or "",
                             "content": result})
    if last_text:
        return last_text
    return _ACK_AR if _is_arabic(text) else _ACK_EN


# ---------------------------------------------------------------------------
# Cloudflare Workers AI adapter (account-bound OpenAI-compatible endpoint).
# POST https://api.cloudflare.com/client/v4/accounts/{id}/ai/v1/
# chat/completions with the account API token. CHAT-ONLY by design:
# Workers AI has no native function-calling API, so this turn never
# sends tools and never runs a tool loop — one call, one reply.
# Raises on missing account id / network error / 4xx / 5xx / timeout
# so respond() can fall through to the next provider. The {account_id}
# placeholder in the registry base_url is substituted here from
# CLOUDFLARE_ACCOUNT_ID (env or .env, same lookup as keys).
# ---------------------------------------------------------------------------


def _call_cloudflare_turn(key, model, history, text, persona="default"):
    """One chat-only turn via Cloudflare Workers AI. Returns reply text."""
    account = _find_key_named("CLOUDFLARE_ACCOUNT_ID")
    if not account:
        raise RuntimeError("missing CLOUDFLARE_ACCOUNT_ID")
    messages = _openai_messages(history, text, persona,
                                include_tools=False)
    cap = _token_cap_for("cloudflare", model)
    if cap is not None:
        messages = _trim_messages(messages, cap)
    base = _base_url_for("cloudflare").replace("{account_id}", account)
    body = {"model": model, "messages": messages}
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    # OpenAI-compatible shape first; Workers AI native shape as fallback.
    try:
        content = data["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError, AttributeError):
        content = ""
    if not content and isinstance(data.get("result"), dict):
        content = str(data["result"].get("response") or "")
    content = str(content).strip()
    if not content:
        raise RuntimeError("empty reply text")
    return content


# ---------------------------------------------------------------------------
# Anthropic adapter (native Messages API — NOT OpenAI-compatible).
# POST {base}/v1/messages, headers x-api-key + anthropic-version:
# 2023-06-01, system as a separate top-level param, max_tokens
# MANDATORY, messages in content-block format, tool_use/tool_result
# blocks for tools. Same 3-round tool loop and same contract as
# _call_openai_turn / _call_gemini. Verified against Anthropic's docs
# 26 Nov 2026; live-tested only with stubbed responses (no real key)
# — verify against the live API on the laptop before trusting it.
# ---------------------------------------------------------------------------

_ANTHROPIC_VERSION = "2023-06-01"


def _anthropic_tools(persona, tools_allowed=None):
    """The brain's tool declarations in Anthropic tools format.

    Same tools, same input schemas as the OpenAI conversion — only
    the wrapper changes: {"name", "description", "input_schema"}.
    Persona filtering is identical to the other paths.
    """
    tools = []
    for tool in _openai_tools(persona, tools_allowed):
        fn = tool.get("function") or {}
        tools.append({"name": fn.get("name"),
                      "description": fn.get("description", ""),
                      "input_schema": fn.get("parameters") or
                      {"type": "object", "properties": {}}})
    return tools


def _openai_messages_to_anthropic(messages):
    """Convert OpenAI messages to (system_text, anthropic messages).

    System messages become the top-level "system" param. Assistant
    tool_calls become tool_use blocks; tool results become a single
    user message holding all tool_result blocks for that round
    (Anthropic requires strictly alternating user/assistant roles, so
    consecutive tool results are merged, never sent as separate user
    messages). Only text parts are carried — same as the OpenAI path.
    """
    system_parts = []
    anth = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        if role == "system":
            if isinstance(content, str) and content:
                system_parts.append(content)
            continue
        if role == "tool":
            block = {"type": "tool_result",
                     "tool_use_id": msg.get("tool_call_id") or "",
                     "content": content if isinstance(content, str)
                     else ""}
            if anth and anth[-1].get("role") == "user" and any(
                    isinstance(b, dict) and b.get("type") == "tool_result"
                    for b in anth[-1].get("content") or []):
                anth[-1]["content"].append(block)
            else:
                anth.append({"role": "user", "content": [block]})
            continue
        if role == "assistant":
            blocks = []
            if isinstance(content, str) and content:
                blocks.append({"type": "text", "text": content})
            for call in msg.get("tool_calls") or []:
                fn = call.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except ValueError:
                    args = {}
                if not isinstance(args, dict):
                    args = {}
                blocks.append({"type": "tool_use",
                               "id": call.get("id") or "",
                               "name": str(fn.get("name") or ""),
                               "input": args})
            if blocks:
                anth.append({"role": "assistant", "content": blocks})
            continue
        # user (or anything else treated as user)
        if isinstance(content, str) and content:
            anth.append({"role": "user",
                         "content": [{"type": "text", "text": content}]})
    return "\n\n".join(system_parts), anth


def _parse_anthropic_response(data):
    """Split a /v1/messages reply into (text, tool_uses).

    tool_uses: [{"id", "name", "input"}]. Raises on an empty reply
    (no text and no tool_use) so the caller falls through to the
    next provider.
    """
    blocks = data.get("content") or []
    text_parts = []
    tool_uses = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and block.get("text"):
            text_parts.append(str(block["text"]))
        elif block.get("type") == "tool_use":
            tool_uses.append({"id": str(block.get("id") or ""),
                              "name": str(block.get("name") or ""),
                              "input": block.get("input") or {}})
    text = "".join(text_parts).strip()
    if not text and not tool_uses:
        raise RuntimeError("empty reply text")
    return text, tool_uses


def _call_anthropic(key, model, system, messages, tools=None):
    """One POST to {base}/v1/messages. Returns parsed JSON.

    Raises on network error / 4xx / 5xx / timeout / bad reply so the
    caller (respond) can fall through to the next provider.
    """
    body = {"model": model, "max_tokens": 250,
            "system": system, "messages": messages}
    if tools:
        body["tools"] = tools
    headers = {"Content-Type": "application/json",
               "x-api-key": key,
               "anthropic-version": _ANTHROPIC_VERSION}
    req = urllib.request.Request(
        _base_url_for("anthropic") + "/v1/messages",
        data=json.dumps(body).encode("utf-8"),
        headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_anthropic_turn(key, model, history, text, persona="default",
                         tools_allowed=None, system_override=None):
    """One turn with the Anthropic tool-calling loop (max 3 rounds).

    Same contract as _call_openai_turn: if the model never calls a
    tool, its first reply is returned. On a tool_use the tool runs
    locally, its (capped) result goes back as a tool_result block,
    and the model is re-called. Raises on provider failure so
    respond() can try the next provider.
    """
    messages = _openai_messages(history, text, persona,
                                tools_allowed=tools_allowed,
                                system_override=system_override)
    cap = _token_cap_for("anthropic", model)
    if cap is not None:
        messages = _trim_messages(messages, cap)
    system, anth_messages = _openai_messages_to_anthropic(messages)
    tools = _anthropic_tools(persona, tools_allowed)
    last_text = ""
    for _round in range(_MAX_TOOL_ROUNDS):
        data = _call_anthropic(key, model, system, anth_messages, tools)
        text_out, tool_uses = _parse_anthropic_response(data)
        if text_out:
            last_text = text_out
        if not tool_uses:
            return text_out
        blocks = []
        if text_out:
            blocks.append({"type": "text", "text": text_out})
        for use in tool_uses:
            blocks.append({"type": "tool_use", "id": use["id"],
                           "name": use["name"], "input": use["input"]})
        anth_messages.append({"role": "assistant", "content": blocks})
        results = []
        for use in tool_uses:
            args = use.get("input") or {}
            if not isinstance(args, dict):
                args = {}
            result = _run_tool(use["name"], args, persona=persona,
                               tools_allowed=tools_allowed)
            print(f"[brain] tool {use['name']} -> {result[:120]}",
                  file=sys.stderr)
            results.append({"type": "tool_result",
                            "tool_use_id": use["id"],
                            "content": result})
        anth_messages.append({"role": "user", "content": results})
    if last_text:
        return last_text
    return _ACK_AR if _is_arabic(text) else _ACK_EN


def _ollama_alive():
    """True when a local Ollama server answers, else False. Never raises.

    Quick GET to /api/tags with a 2 s timeout — when Ollama is not
    running this fails fast (connection refused) so the chain skips it
    with no delay instead of waiting out a long connect timeout.
    """
    try:
        req = urllib.request.Request(_OLLAMA_TAGS_URL, method="GET")
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.status == 200
    except Exception:  # noqa: BLE001 — not running / unreachable = skip
        return False


def _call_ollama(model, history, text, persona="default",
                 tools_allowed=None, system_override=None):
    """Local Ollama chat via its OpenAI-compatible /v1/chat/completions
    endpoint — the SAME code path as Groq/Cerebras (one path, only the
    base URL and key differ). The old native /api/chat path was dropped
    deliberately: /v1 has been supported since Ollama 0.1.14 and keeps
    tool calling identical across providers, so there is no second
    native fallback to maintain. No key is sent. Raises on failure so
    respond() can fall back politely.
    """
    return _call_openai_turn("ollama", model, "", history, text,
                             persona=persona, tools_allowed=tools_allowed,
                             system_override=system_override)


def _gemini_generate(key, model, contents, persona="default",
                     tools_allowed=None, system_override=None):
    """One generateContent call with tools declared. Returns parsed JSON."""
    tools = _persona_tool_declarations(persona, tools_allowed)
    body = json.dumps({
        "system_instruction": {"parts": [{"text": _system_prompt(
            persona=persona, tools_allowed=tools_allowed,
            system_override=system_override)}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.7, "maxOutputTokens": 250},
        "tools": [{"functionDeclarations": tools}],
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{_BASE}/models/{model}:generateContent",
        data=body,
        headers={"Content-Type": "application/json",
                 "x-goog-api-key": key},
        method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_gemini(key, model, history, text, persona="default",
                 tools_allowed=None, system_override=None):
    """One turn with the Gemini function-calling loop (max 3 tool rounds).

    If the model never calls a tool, this returns its first reply exactly
    as before. On a functionCall, the tool runs locally, its (capped)
    result goes back as a functionResponse, and the model is re-called.
    Raises on API failure so respond() can fall back to the next
    provider in the chain.
    """
    contents = list(history) + [
        {"role": "user", "parts": [{"text": text}]}]
    last_text = ""
    for _round in range(_MAX_TOOL_ROUNDS):
        data = _gemini_generate(key, model, contents, persona=persona,
                                tools_allowed=tools_allowed,
                                system_override=system_override)
        cands = data.get("candidates") or []
        if not cands:
            raise RuntimeError("empty candidates: %s" % (data,))
        parts = (cands[0].get("content") or {}).get("parts") or []
        text_out = "".join(p.get("text", "") for p in parts).strip()
        if text_out:
            last_text = text_out
        call = None
        for part in parts:
            if isinstance(part.get("functionCall"), dict):
                call = part["functionCall"]
                break
        if not call:
            if not text_out:
                raise RuntimeError("empty reply text")
            return text_out
        name = str(call.get("name") or "")
        args = call.get("args") or {}
        if not isinstance(args, dict):
            args = {}
        result = _run_tool(name, args, persona=persona,
                           tools_allowed=tools_allowed)
        print(f"[brain] tool {name} -> {result[:120]}", file=sys.stderr)
        contents.append({"role": "model", "parts": [
            {"functionCall": {"name": name, "args": args}}]})
        contents.append({"role": "function", "parts": [
            {"functionResponse": {"name": name,
                                 "response": {"result": result}}}]})
    if last_text:
        return last_text
    return _ACK_AR if _is_arabic(text) else _ACK_EN


# Consecutive failures per provider (module lifetime). When the same
# provider fails twice in a row, respond() logs an advisor event
# (v3 #2 "same error twice") — the advisor model is the next tier up.
_FAIL_STREAK = {}

# Confidence gate switch (v3 #1): ZAKY_CONFIDENCE_GATE=0 accepts the
# first provider reply without scoring. Default on.
_CONFIDENCE_GATE_ENABLED = (
    os.environ.get("ZAKY_CONFIDENCE_GATE", "1") != "0")


def _score_reply(reply, text):
    """Confidence score for a reply, or None when the gate is off.

    None means "accept without scoring" (gate disabled, or the
    routing module is unavailable — scoring must never block a
    reply). Otherwise a float 0.0-1.0 from brain/routing.py.
    """
    if not _CONFIDENCE_GATE_ENABLED:
        return None
    mod = _routing()
    if mod is None:
        return None
    try:
        return float(mod.score_answer(reply, text))
    except Exception:  # noqa: BLE001 — scoring never breaks a reply
        return None


def _quota_gates(chain):
    """Quota gate per chain entry: ["ok"/"soft"/"hard", ...].

    From brain/usage_log.py (soft at 80% of the daily budget, hard
    at 100%). Unavailable usage log -> every entry "ok".
    """
    try:
        mod = _usage_log()
        if mod is None:
            return ["ok"] * len(chain)
        return [str(mod.provider_gate(e.get("provider") or ""))
                for e in chain]
    except Exception:  # noqa: BLE001
        return ["ok"] * len(chain)


def _log_gate_quiet(provider, tier, score, action):
    """Best-effort gate logging (never raises)."""
    try:
        mod = _usage_log()
        if mod is not None:
            mod.log_gate(provider, tier, score, action)
    except Exception:  # noqa: BLE001
        pass


def _log_call_quiet(provider, model, ok, status=None, employee="brain"):
    """Best-effort usage logging (never raises)."""
    try:
        mod = _usage_log()
        if mod is not None:
            mod.log_call(provider, model, employee=employee, ok=ok,
                         status=status)
    except Exception:  # noqa: BLE001
        pass


def respond(text, state, persona="default", tools_allowed=None,
            system_override=None):
    """Real-brain reply for one caller turn. Never raises.

    tools_allowed / system_override are for team agents (brain/team.py):
    they restrict the tools the model may call and replace the system
    prompt with the agent's own. Both default to None = normal Ramalah
    behaviour (persona rules apply).

    persona="default": the owner-facing brain (unchanged behaviour).
    persona="receptionist": answering for Karim while he is unavailable
    — a different system prompt, phone-control tools disabled, and the
    caller is always treated as a third party (never as Karim, even if
    they claim to be him). Goodbye handling is the same in both.
    persona="outbound": Ramalah is CALLING someone on Karim's behalf from
    his own phone number — a different system prompt, phone-control
    tools AND phone_call disabled (no nested dials mid-call), and the
    callee is always treated as a third party.

    Provider chain (same for all three personas — only the system
    prompt and the per-persona tool blocks differ): the chain from
    brain/model.json is tried in order — Gemini, then Groq gpt-oss-120b,
    then Cloudflare (chat-only), then OpenRouter :free, then Ollama —
    with any keyed registry provider from brain/providers.json
    inserted after Groq in registry order (see _load_chain). Quota
    gates from brain/usage_log.py reorder the chain per call: "hard"
    providers (100% of daily budget) are never tried, "soft" ones
    (80%+) are tried only after every "ok" provider. A provider is
    skipped silently when its key is missing, when it is arabic_only
    and the message is not Arabic, or (Ollama) when it is not running.
    Any provider failing (network error / 429 / 5xx / timeout / bad
    key) moves to the next one. Every attempt is logged to
    brain/usage.json (provider, model, ok/429). Every reply is
    confidence-scored (brain/routing.py, threshold 0.8); below it the
    request re-runs on the next tier and the best-scored reply wins.
    The provider that answers is logged to stderr (name + model only,
    never a key). If ALL fail, the existing polite Arabic/English
    fallback is returned — never a crash.
    """
    low = text.strip().lower()
    arabic = _is_arabic(text)
    if any(w in low for w in _GOODBYE_WORDS):
        state["ended"] = True
        return _GOODBYE_AR if arabic else _GOODBYE_EN
    history = state.setdefault("_zaky_history", [])
    chain = _load_chain()
    gemini_only = len(chain) == 1 and chain[0]["provider"] == "gemini"
    # Quota gates reorder the chain: "ok" providers first, "soft"
    # (80%+ of budget) after them, "hard" (100%) never tried. With
    # all gates "ok" (the normal case) this is exactly the model.json
    # order — a stable sort keeps it.
    gates = _quota_gates(chain)
    _gate_rank = {"ok": 0, "soft": 1, "hard": 2}
    order = sorted(range(len(chain)),
                   key=lambda i: _gate_rank.get(gates[i], 0))
    best = None  # (score, reply) — best sub-threshold reply, if any
    employee = "team" if system_override else "brain"
    for tier in order:
        entry = chain[tier]
        provider, model = entry["provider"], entry["model"]
        if gates[tier] == "hard":
            _log_gate_quiet(provider, tier, None, "quota_skip")
            print(f"[brain] {provider} capped for today "
                  "(quota gate); skipping.", file=sys.stderr)
            continue
        if entry.get("arabic_only") and not arabic:
            continue  # arabic_only entries answer Arabic turns only
        if provider == "ollama":
            if not _ollama_alive():
                continue  # offline lane only when Ollama is running
            key = ""  # Ollama needs no key
        elif provider == "gemini":
            key = _find_key()
            if not key:
                if gemini_only:
                    print("[brain] no Google API key found; using "
                          "fallback reply.", file=sys.stderr)
                continue
        else:
            # Every other provider: env var from the registry
            # (GROQ_API_KEY / CEREBRAS_API_KEY / OPENAI_API_KEY / ...).
            # Missing key -> skipped silently. NOTE: the model.json
            # chain entries are NOT shape-checked here — the legacy
            # behaviour (any non-empty key counts) is preserved
            # exactly, so existing tests/keys keep working. Shape
            # validation applies only when a registry provider JOINS
            # the chain via _registry_chain_extras().
            entry = _registry_entry(provider)
            env_var = (entry.get("env_var") if entry
                       else _LEGACY_ENV_VARS.get(provider))
            if not env_var:
                continue
            key = _find_key_named(str(env_var))
            if not key:
                continue  # skipped silently — works fine on Gemini alone
        try:
            if provider == "gemini":
                reply = _call_gemini(key, model, history, text,
                                     persona=persona,
                                     tools_allowed=tools_allowed,
                                     system_override=system_override)
            elif _adapter_for(provider) == "anthropic":
                reply = _call_anthropic_turn(key, model, history, text,
                                             persona=persona,
                                             tools_allowed=tools_allowed,
                                             system_override=system_override)
            elif _adapter_for(provider) == "cloudflare":
                reply = _call_cloudflare_turn(key, model, history, text,
                                              persona=persona)
            else:
                reply = _call_openai_turn(provider, model, key, history,
                                          text, persona=persona,
                                          tools_allowed=tools_allowed,
                                          system_override=system_override)
        except Exception as exc:  # noqa: BLE001 — try the next provider
            status = 429 if getattr(exc, "code", None) == 429 \
                or "429" in str(exc) else str(exc)[:120]
            _log_call_quiet(provider, model, False, status=status,
                            employee=employee)
            _FAIL_STREAK[provider] = _FAIL_STREAK.get(provider, 0) + 1
            if _FAIL_STREAK[provider] == 2:
                # v3 #2 advisor moment: same error twice — the advisor
                # (Groq gpt-oss-120b) is the next tier up the chain.
                _log_gate_quiet(provider, tier, None,
                                "advisor:same_error_twice")
                print(f"[brain] {provider} failed twice in a row; "
                      "advisor tier next.", file=sys.stderr)
            print(f"[brain] {provider}/{model} failed ({exc}); "
                  "trying next.", file=sys.stderr)
            continue
        _FAIL_STREAK[provider] = 0
        _log_call_quiet(provider, model, True, employee=employee)
        print(f"[brain] provider: {provider}/{model}", file=sys.stderr)
        score = _score_reply(reply, text)
        if score is None or score >= 0.8:
            if score is not None:
                _log_gate_quiet(provider, tier, score, "accept")
            history.append({"role": "user", "parts": [{"text": text}]})
            history.append({"role": "model", "parts": [{"text": reply}]})
            state["_zaky_history"] = history[-12:]
            return reply
        # Confidence gate (v3 #1): below 0.8 — keep the best reply
        # and re-run on the next tier.
        _log_gate_quiet(provider, tier, score, "escalate")
        print(f"[brain] confidence {score} < 0.8 on "
              f"{provider}/{model}; escalating.", file=sys.stderr)
        if best is None or score > best[0]:
            best = (score, reply)
    if best is not None:
        history.append({"role": "user", "parts": [{"text": text}]})
        history.append({"role": "model", "parts": [{"text": best[1]}]})
        state["_zaky_history"] = history[-12:]
        return best[1]
    print("[brain] all providers failed; using fallback reply.",
          file=sys.stderr)
    return _FALLBACK_AR if arabic else _FALLBACK_EN
