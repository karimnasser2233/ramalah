"""Live model-list radar (v3c #138) — never be surprised by a retirement.

Weekly check (the Nightly Review reads the report): fetch the live
model lists — OpenRouter ``https://openrouter.ai/api/v1/models``
(filtered for ``:free``) and the Groq docs models page
(``console.groq.com/docs/models``) — diff them against the IDs
pinned in ``brain/providers.json`` and ``brain/model.json``, and
write ``brain/model_radar_report.json``:

    {
      "checked_at": "2026-11-27T07:31:00+00:00",
      "reachable": {"openrouter": true, "groq": true},
      "free_now": ["google/gemma-4-31b-it:free", ...],
      "groq_live": ["openai/gpt-oss-120b", ...],
      "pinned": ["gemini-3.5-flash-lite", "openai/gpt-oss-120b", ...],
      "new_free": [...],       // free now, not pinned anywhere
      "retired": [...],        // pinned but gone from its own live list
      "still_live": [...]      // pinned and still listed
    }

Retirement is judged ONLY against the live list of the provider
that serves the model: a Groq model missing from Groq's live list
is retired; an OpenRouter :free model missing from the :free list
is retired. Every other provider's models (Gemini, Ollama local
tags, paid providers, Cloudflare, NVIDIA) cannot be judged from
these two lists and are never flagged.

Offline behaviour (the whole point): a fetch failure never raises
and never wipes history — the report says ``"reachable": false``
for that source, keeps the LAST KNOWN list under ``"last_known"``,
and the Nightly Review reports "unreachable" instead of crashing.

Stdlib only (urllib). No keys, no accounts, no writes except the
report file itself. Run weekly: ``python brain/model_radar.py``.
"""

import datetime
import json
import os
import re
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPORT = os.path.join(_HERE, "model_radar_report.json")
_OPENROUTER_URL = "https://openrouter.ai/api/v1/models"
_GROQ_MODELS_URL = "https://console.groq.com/docs/models"
_TIMEOUT = 20

# Model-ID shapes seen on the Groq docs page (owner/name or bare id).
_GROQ_ID_RE = re.compile(
    r"(?:openai/gpt-oss-[\w-]+|qwen/qwen[\w.\-]+|"
    r"meta-llama/[\w.\-]+|llama-[\w.\-]+|whisper-[\w.\-]+|"
    r"canopylabs/[\w.\-]+|openai/gpt-oss-safeguard-[\w-]+|"
    r"groq/compound[\w-]*|meta-models/[\w.\-]+|"
    r"minimaxai/[\w.\-]+|moonshotai/[\w.\-]+)")
# IDs that are retired from free tiers but may still appear on a
# provider page as Enterprise-only — never count them as live-free.
_ENTERPRISE_ONLY = {
    "llama-3.3-70b-versatile", "llama-3.1-8b-instant",
    "meta-models/muse-spark-open", "minimaxai/minimax-m2.7",
}


def _now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="seconds")


def _fetch_text(url):
    """GET a URL, return decoded text or None (offline/blocked)."""
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "Ramalah-model-radar/1.0"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001 — offline is a normal outcome
        return None


def fetch_openrouter_free():
    """Live :free model IDs from OpenRouter, or None if unreachable."""
    raw = _fetch_text(_OPENROUTER_URL)
    if raw is None:
        return None
    try:
        data = json.loads(raw)
        out = []
        for entry in data.get("data") or []:
            mid = str(entry.get("id") or "")
            if mid.endswith(":free"):
                out.append(mid)
        return sorted(set(out))
    except (ValueError, AttributeError):
        return None


def fetch_groq_models():
    """Live model IDs from the Groq docs page, or None if unreachable.

    Best-effort HTML scrape: the page is a docs page, not an API,
    so IDs are matched by pattern and de-duplicated. Enterprise-only
    IDs are excluded (they are listed but not free).
    """
    raw = _fetch_text(_GROQ_MODELS_URL)
    if raw is None:
        return None
    found = set(_GROQ_ID_RE.findall(raw))
    found -= _ENTERPRISE_ONLY
    return sorted(found)


def pinned_ids():
    """Pinned models as {model_id: provider_id}.

    From providers.json default_models + model.json (primary and
    fallbacks). Never raises; missing files yield an empty dict.
    The provider matters: retirement can only be judged against the
    live list of the provider that serves the model — a paid Together
    model is not "retired" just because it is absent from Groq's
    free list.
    """
    pinned = {}
    try:
        with open(os.path.join(_HERE, "providers.json"),
                  encoding="utf-8") as fh:
            data = json.load(fh)
        for entry in data.get("providers") or []:
            if not isinstance(entry, dict):
                continue
            pid = str(entry.get("id") or "").strip()
            for model in (entry or {}).get("default_models") or []:
                mid = (model or {}).get("id")
                if isinstance(mid, str) and mid:
                    pinned.setdefault(mid, pid)
    except (OSError, ValueError, AttributeError):
        pass
    try:
        with open(os.path.join(_HERE, "model.json"),
                  encoding="utf-8") as fh:
            cfg = json.load(fh)
        if isinstance(cfg, dict):
            if isinstance(cfg.get("model"), str) and cfg.get("model"):
                pinned.setdefault(cfg["model"],
                                  str(cfg.get("provider") or ""))
            for item in cfg.get("fallbacks") or []:
                if isinstance(item, dict) and item.get("model"):
                    pinned.setdefault(str(item["model"]),
                                      str(item.get("provider") or ""))
    except (OSError, ValueError, AttributeError):
        pass
    return pinned


def _load_last_report():
    """Previous report dict, or {} when missing/corrupt."""
    try:
        with open(_REPORT, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def check():
    """Run one radar check, write the report, return the report dict.

    Never raises: every fetch is guarded, and an unreachable source
    keeps the last known list instead of an empty one.
    """
    previous = _load_last_report()
    free_now = fetch_openrouter_free()
    groq_live = fetch_groq_models()
    pinned = pinned_ids()
    reachable = {
        "openrouter": free_now is not None,
        "groq": groq_live is not None,
    }
    if free_now is None:
        free_now = list((previous.get("last_known") or {}).get(
            "openrouter_free") or [])
    if groq_live is None:
        groq_live = list((previous.get("last_known") or {}).get(
            "groq_live") or [])
    live = set(free_now) | set(groq_live)
    retired = []
    still_live = []
    for mid, pid in sorted(pinned.items()):
        if pid == "groq" and reachable["groq"]:
            (still_live if mid in groq_live else retired).append(mid)
        elif pid == "openrouter" and reachable["openrouter"]:
            (still_live if mid in free_now else retired).append(mid)
        elif mid in live:
            still_live.append(mid)
    new_free = sorted(mid for mid in free_now if mid not in pinned)
    report = {
        "checked_at": _now_iso(),
        "reachable": reachable,
        "free_now": sorted(free_now),
        "groq_live": sorted(groq_live),
        "pinned": sorted(pinned),
        "new_free": new_free,
        "retired": sorted(retired),
        "still_live": sorted(still_live),
        "last_known": {
            "openrouter_free": sorted(free_now),
            "groq_live": sorted(groq_live),
        },
    }
    try:
        tmp = _REPORT + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, _REPORT)
    except OSError:
        pass
    return report


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False, indent=2))
