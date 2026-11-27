"""Usage log + quota enforcement for Ramalah's brain (v3 #42, v3c #145).

Every provider call is logged to ``brain/usage.json`` in daily buckets
(UTC date), and the router consults the log BEFORE sending so a free
tier is never burned by surprise.

JSON shape (``brain/usage.json``)::

    {
      "version": 1,
      "days": {
        "2026-11-27": {
          "google": {"calls": 12, "ok": 11, "fail": 1, "r429": 0,
                     "tokens": 0, "neurons": 0},
          "groq":   {"calls": 5, "ok": 5, "fail": 0, "r429": 0,
                     "tokens": 0, "neurons": 0},
          ...
        }
      },
      "gates": [
        {"at": "2026-11-27T07:00:00+00:00", "provider": "groq",
         "tier": 1, "score": 0.62, "action": "escalate"},
        ...
      ]
    }

Per-provider daily budgets come from ``brain/providers.json``
(``daily_budget``: {"requests": N, "limit": M} — N is Ramalah's own
budget, M the provider's published free-tier ceiling; Cloudflare
uses {"neurons": N, "limit_neurons": M}). Providers with no budget
entry fall back to DEFAULT_BUDGETS below; a provider with no budget
at all (e.g. Ollama — local, unlimited) is never gated.

Gate states (``provider_gate``):

* ``"ok"``   — under 80% of the daily budget; send normally.
* ``"soft"`` — at/over 80% of the budget: the router shifts load
  down-chain to an ``"ok"`` provider BEFORE the 429 arrives. If
  every provider in the chain is soft-capped, the least-used one is
  still used (never strand the user).
* ``"hard"`` — at/over 100% of the budget: never send today.

``get_usage_summary()`` is the dashboard shape (another batch builds
the route): per provider per day — calls made, budget, % of budget
used, gate light (green/amber/red), last 429 time — plus the recent
gate decisions. No keys, no message text and no reply text are ever
written here (counts only).

Stdlib only. Every function is best-effort and never raises: a
missing/corrupt usage file starts empty, a failed write is dropped
silently (the brain must never die because its own log is broken).
Writes are atomic (tmp file + os.replace). ``ZAKY_USAGE_FILE`` env
overrides the file path (tests use a temp file).
"""

import datetime
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_FILE = os.path.join(_HERE, "usage.json")
_MAX_GATES = 200  # gate decisions kept (newest first, trimmed)
_SOFT_AT = 0.80   # shift load at 80% of the daily budget
_CLOUDFLARE_NEURONS_PER_CALL = 124  # estimate per short chat (catalog)

# Fallback budgets when providers.json has no daily_budget entry.
# "requests": Ramalah's own daily budget; "limit": provider free ceiling.
# "neurons" variants are for Cloudflare (neurons/day, not requests).
DEFAULT_BUDGETS = {
    "google": {"requests": 400, "limit": 500},
    "groq": {"requests": 800, "limit": 1000},
    "cloudflare": {"neurons": 6000, "limit_neurons": 10000},
    "openrouter": {"requests": 40, "limit": 50},
    "ollama": None,  # local, unlimited — never gated
}

_REGISTRY_CACHE = {"mtime": None, "path": None, "budgets": None}


def _usage_file():
    """Usage file path (env override for tests, else brain/usage.json)."""
    override = os.environ.get("ZAKY_USAGE_FILE", "").strip()
    return override or _DEFAULT_FILE


def _today():
    """Current UTC date as YYYY-MM-DD (quota days are UTC days)."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def _now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="seconds")


def _budgets_from_registry():
    """Daily budgets from brain/providers.json (cached by mtime).

    Returns {provider_id: budget-dict-or-None}. A missing/corrupt
    registry returns {} (callers fall back to DEFAULT_BUDGETS).
    Never raises.
    """
    path = os.path.join(_HERE, "providers.json")
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    if (_REGISTRY_CACHE.get("path") == path
            and _REGISTRY_CACHE.get("mtime") == mtime
            and _REGISTRY_CACHE.get("budgets") is not None):
        return _REGISTRY_CACHE["budgets"]
    budgets = {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        for entry in data.get("providers") or []:
            if not isinstance(entry, dict):
                continue
            pid = str(entry.get("id") or "").strip()
            if not pid:
                continue
            budget = entry.get("daily_budget")
            if isinstance(budget, dict):
                budgets[pid] = dict(budget)
    except (OSError, ValueError, AttributeError):
        budgets = {}
    _REGISTRY_CACHE.update({"mtime": mtime, "path": path,
                            "budgets": budgets})
    return budgets


def budget_for(provider):
    """Daily budget dict for a provider, or None (unlimited/unknown).

    Registry entry wins; otherwise DEFAULT_BUDGETS. A provider with
    no budget anywhere returns None (never gated).
    """
    provider = str(provider or "").strip()
    if not provider:
        return None
    budget = _budgets_from_registry().get(provider)
    if budget is not None:
        return dict(budget)
    fallback = DEFAULT_BUDGETS.get(provider)
    return dict(fallback) if isinstance(fallback, dict) else None


def _load():
    """Read usage.json; missing/corrupt file starts empty. Never raises."""
    try:
        with open(_usage_file(), encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            data.setdefault("version", 1)
            data.setdefault("days", {})
            data.setdefault("gates", [])
            if isinstance(data["days"], dict) and isinstance(
                    data["gates"], list):
                return data
    except (OSError, ValueError, AttributeError):
        pass
    return {"version": 1, "days": {}, "gates": []}


def _save(data):
    """Atomic write of usage.json. Best-effort, never raises."""
    try:
        path = _usage_file()
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except OSError:
        pass


def _day_bucket(data, provider, day=None):
    """Today's bucket dict for a provider (created if missing)."""
    day = day or _today()
    days = data.setdefault("days", {})
    entry = days.setdefault(day, {})
    bucket = entry.setdefault(str(provider), {
        "calls": 0, "ok": 0, "fail": 0, "r429": 0,
        "tokens": 0, "neurons": 0, "last_429": None,
    })
    return bucket


def log_call(provider, model=None, employee="brain", ok=True,
             status=None, tokens=None, neurons=None, day=None):
    """Log one provider call. Never raises.

    provider: registry id (google/groq/cloudflare/...).
    model: model id (recorded in the call only via the gates trail —
    the day bucket is per provider, not per model).
    employee: which team member made the call (brain/sherif/mazen/...).
    ok: True when the provider answered, False on any failure.
    status: HTTP status or error string; 429 (or a string containing
    "429") is counted as a rate-limit hit and stamps last_429.
    tokens: token count when the provider reports it (else 0).
    neurons: Cloudflare neuron cost; when omitted for cloudflare a
    124-neuron estimate per call is used (catalog measurement).
    """
    try:
        provider = str(provider or "unknown").strip() or "unknown"
        data = _load()
        bucket = _day_bucket(data, provider, day=day)
        bucket["calls"] = int(bucket.get("calls") or 0) + 1
        if ok:
            bucket["ok"] = int(bucket.get("ok") or 0) + 1
        else:
            bucket["fail"] = int(bucket.get("fail") or 0) + 1
        is_429 = status == 429 or (
            isinstance(status, str) and "429" in status)
        if is_429:
            bucket["r429"] = int(bucket.get("r429") or 0) + 1
            bucket["last_429"] = _now_iso()
        if isinstance(tokens, (int, float)) and tokens:
            bucket["tokens"] = int(bucket.get("tokens") or 0) + int(tokens)
        if provider == "cloudflare":
            cost = neurons
            if not isinstance(cost, (int, float)) or not cost:
                cost = _CLOUDFLARE_NEURONS_PER_CALL
            bucket["neurons"] = int(bucket.get("neurons") or 0) + int(cost)
        elif isinstance(neurons, (int, float)) and neurons:
            bucket["neurons"] = int(bucket.get("neurons") or 0) + int(neurons)
        _save(data)
    except Exception:  # noqa: BLE001 — logging never breaks the brain
        pass


def used_today(provider, day=None):
    """Calls (or neurons for Cloudflare) used today. Never raises."""
    try:
        data = _load()
        bucket = (data.get("days", {}).get(day or _today(), {})
                  .get(str(provider)) or {})
        if str(provider) == "cloudflare":
            return int(bucket.get("neurons") or 0)
        return int(bucket.get("calls") or 0)
    except Exception:  # noqa: BLE001
        return 0


def _budget_numbers(provider, day=None):
    """(used, budget, limit) for the gate math, or None if ungated."""
    budget = budget_for(provider)
    if not budget:
        return None
    if str(provider) == "cloudflare":
        used = used_today(provider, day=day)
        total = budget.get("neurons")
        limit = budget.get("limit_neurons")
    else:
        used = used_today(provider, day=day)
        total = budget.get("requests")
        limit = budget.get("limit")
    if not isinstance(total, (int, float)) or not total:
        return None
    return used, total, limit


def provider_gate(provider, day=None):
    """Gate state for a provider: "ok", "soft" or "hard". Never raises.

    "soft" at >= 80% of the daily budget, "hard" at >= 100%.
    Ungated providers (no budget, e.g. Ollama) are always "ok".
    """
    try:
        numbers = _budget_numbers(provider, day=day)
        if numbers is None:
            return "ok"
        used, total, _limit = numbers
        if used >= total:
            return "hard"
        if used >= total * _SOFT_AT:
            return "soft"
        return "ok"
    except Exception:  # noqa: BLE001
        return "ok"


def log_gate(provider, tier, score, action):
    """Log one routing/confidence-gate decision. Never raises.

    action: "accept" (score high enough, answer kept), "escalate"
    (score below threshold, re-ran on the next tier), "quota_skip"
    (provider skipped by the quota gate), "advisor:<moment>"
    (advisor consulted, e.g. advisor:same_error_twice).
    score may be None for non-confidence decisions.
    """
    try:
        data = _load()
        gates = data.setdefault("gates", [])
        gates.insert(0, {
            "at": _now_iso(),
            "provider": str(provider or ""),
            "tier": tier,
            "score": score,
            "action": str(action or ""),
        })
        data["gates"] = gates[:_MAX_GATES]
        _save(data)
    except Exception:  # noqa: BLE001
        pass


def get_usage_summary(day=None):
    """Dashboard shape: per-provider usage today + gate lights.

    Returns {"date": ..., "providers": {id: {used, budget, limit,
    unit, pct_of_budget, gate, calls, ok, fail, r429, last_429}},
    "gates_recent": [last 10 gate decisions]}. No keys, no text.
    Never raises.
    """
    day = day or _today()
    try:
        data = _load()
        day_data = data.get("days", {}).get(day, {}) or {}
        providers = {}
        seen = set(day_data)
        seen |= set(_budgets_from_registry())
        seen |= set(DEFAULT_BUDGETS)
        for pid in sorted(seen):
            budget = budget_for(pid)
            bucket = day_data.get(pid) or {}
            if pid == "cloudflare":
                used = int(bucket.get("neurons") or 0)
                total = (budget or {}).get("neurons")
                limit = (budget or {}).get("limit_neurons")
                unit = "neurons"
            else:
                used = int(bucket.get("calls") or 0)
                total = (budget or {}).get("requests")
                limit = (budget or {}).get("limit")
                unit = "requests"
            pct = (round(100.0 * used / total, 1)
                   if isinstance(total, (int, float)) and total else 0.0)
            gate = provider_gate(pid, day=day)
            providers[pid] = {
                "used": used,
                "budget": total,
                "limit": limit,
                "unit": unit,
                "pct_of_budget": pct,
                "gate": gate,
                "light": {"ok": "green", "soft": "amber",
                          "hard": "red"}[gate],
                "calls": int(bucket.get("calls") or 0),
                "ok": int(bucket.get("ok") or 0),
                "fail": int(bucket.get("fail") or 0),
                "r429": int(bucket.get("r429") or 0),
                "last_429": bucket.get("last_429"),
            }
        return {
            "date": day,
            "providers": providers,
            "gates_recent": list(data.get("gates", [])[:10]),
        }
    except Exception:  # noqa: BLE001
        return {"date": day, "providers": {}, "gates_recent": []}


if __name__ == "__main__":
    import sys
    print(json.dumps(get_usage_summary(), ensure_ascii=False, indent=2))
    if "--selftest" in sys.argv:
        print("gate google (fresh file):", provider_gate("google"))
