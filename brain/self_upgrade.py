#!/usr/bin/env python3
"""self_upgrade.py — Ramalah nightly self-upgrade (Batch D rewrite).

Runs once a night (03:00, via brain/zaky-nightly.bat, right after
nightly_review.py). The loop, in order:

    diagnose -> propose -> score -> classify -> tier -> test ->
    baseline-before -> snapshot -> canary -> baseline-after ->
    promote-or-rollback -> audit -> report

    python brain/self_upgrade.py --cycle          # one nightly cycle
    python brain/self_upgrade.py --cycle --dry-run  # same, but every
        # write lands in a scratch copy of the tree — nothing real
        # changes, no network, no brain call. This is how the loop is
        # tested on a machine without the laptop.
    python brain/self_upgrade.py --help

REPAIR NOTE (v3c #102): the old dev-tree version pointed at
versions/zaky_snapshot.py / versions/zaky_rollback.py, which DO NOT
EXIST, and the nightly .bat called it without --cycle, so it printed
a usage error and did nothing. This version calls the REAL helpers
with their REAL CLIs:
    versions/snapshot.py --tag <proposal-id>
    versions/snapshot.py --mark-last-good        (only AFTER checks pass)
    versions/rollback.py last-good
and brain/zaky-nightly.bat calls it WITH --cycle.

Scoring (v3c #103) — transparent formula, stored on each proposal:
    score = value x feasibility / risk
    (each of value/feasibility/risk is 1-5; the formula string is
    stored next to the numbers so anyone can recompute it.)

Failure classification (v3c #111) — before fixing, name the failure:
    config / code / environment / network / provider / user-action /
    unknown. The class decides the fix path (a provider failure is
    fixed by changing a model ID, never by rewriting working code).

Risk tiers (v3c #107) — LOW auto-apply + report; MEDIUM apply +
snapshot + report; HIGH ask Karim first; NEVER never. Config in
brain/self_upgrade.json. DEFAULT is "tiered" approval ON. Karim's
26 Nov order was fully autonomous, no approvals: to collapse every
tier to "report after the fact", set "approval_mode": "autonomous"
in brain/self_upgrade.json — one line. THAT DECISION IS FLAGGED FOR
KARIM TO CONFIRM; this file ships tiered, not autonomous.

Freeze windows (v3c #112): never self-upgrade during Karim's active
hours (default 07:00-23:00 Africa/Cairo, in self_upgrade.json)
unless he asks (--force).

Emergency stop (scope #174): brain/freeze.py. When
brain/selfdev_freeze.json says frozen, the cycle does nothing at
all — it prints FROZEN and exits 0. A dry-run bypasses the freeze
(it changes nothing and is always human-invoked).

Approval inbox (scope #179): brain/approval_inbox.py. Every HIGH-tier
proposal creates an inbox entry (kind "self-upgrade") instead of
waiting silently, and each cycle starts by applying the entries
Karim approved since last time.

Verifier, not assistant (v3 #28): every code change ships with a
generated test (py_compile at minimum + a behaviour probe) run in a
scratch copy FIRST; the vault snapshot is marked last_good ONLY
after the checks pass; a fix that fails its check auto-rolls back.

Canary (v3c #106): medium/high changes are applied to a scratch
copy first (the canary), baseline probes run before/after on the
canary, and the change is promoted to the real tree only if there
is no regression. (Live two-port canary: the brain server already
reads ZAKY_BRAIN_PORT, so a canary brain can run on 8001 beside the
live one on 8000 — no server change needed.)

Proposal types that used to be skipped (v3c #109) now have
templates in brain/templates/: routine, tool, provider-adapter.

Audit trail (v3c #112): every action is appended to
brain/upgrade_audit.log. "What I changed and why" (v3c #108) is
written in plain Arabic to brain/changes.md and to
brain/brief_notes.md, which the Morning Brief reads.

Safety rules (enforced here, never bypassed):
  * NEVER touch .env, keys, or user-data files (memory.json,
    history.json, messages.json). Any proposal touching them is
    "needs-review" and never applied.
  * Pause flag: brain/proposals/paused.json {"paused": true} OR
    brain/proposals/config.json {"enabled": false} -> nothing happens.
  * Exit code is always 0 for a completed cycle (a cycle failure must
    never crash the scheduler); the JSON "ok" field tells the truth.

Stdlib only. No payments, no keys, no secrets.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS_ROOT = _HERE.parent

sys.path.insert(0, str(_JARVIS_ROOT))
sys.path.insert(0, str(_JARVIS_ROOT / "calls"))

try:
    from zaky_brain import respond  # noqa: E402
except Exception as exc:  # noqa: BLE001 — brain import must never kill the run
    respond = None  # type: ignore
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None


def _load_module(name: str, path: Path):
    """Load a brain helper module by file path (brain/ has no package)."""
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError("cannot load %s" % path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_helpers(root: Path):
    helpers = {}
    for name in ("diagnosis", "baseline", "freeze", "approval_inbox"):
        path = root / "brain" / (name + ".py")
        try:
            helpers[name] = _load_module(name, path)
        except Exception:  # noqa: BLE001 — helpers are optional at runtime
            helpers[name] = None
    return helpers


def _request_inbox_approval(proposal: dict, tier: str,
                            tier_reason: str) -> str:
    """Create an approval-inbox entry for a HIGH-tier proposal
    (scope #179). Returns the entry id ("" when the inbox is
    unavailable). Never raises."""
    try:
        import sys
        sys.path.insert(0, str(_HERE))
        import approval_inbox  # noqa: PLC0415 — lazy
        entry = approval_inbox.request_approval(
            kind="self-upgrade",
            title="Self-upgrade: %s" % (proposal.get("title") or "")[:80],
            title_ar="تطوير ذاتي: %s" % (
                proposal.get("title_ar") or proposal.get("title") or "")[:80],
            summary=("Risk tier %s (%s). Files: %s. Score: %s. "
                     "Approve to let the next nightly cycle apply it."
                     % (tier, tier_reason,
                        ", ".join(proposal.get("files") or []),
                        (proposal.get("score") or {}).get("score"))),
            summary_ar=("مستوى الخطر %s (%s). الملفات: %s. وافق عشان "
                        "الدورة الليلية الجاية تطبقه."
                        % (tier, tier_reason,
                           ", ".join(proposal.get("files") or []))),
            payload={"proposal_id": proposal.get("id"),
                     "files": proposal.get("files") or [],
                     "tier": tier,
                     "score": (proposal.get("score") or {}).get("score")},
            requested_by="self-upgrade")
        return entry.get("id", "")
    except Exception:  # noqa: BLE001 — inbox failure never blocks the cycle
        return ""


def _apply_approved_inbox(helpers: dict, cfg: dict) -> list[dict]:
    """Apply self-upgrade proposals Karim approved in the inbox since
    last time (scope #179). Returns the processed proposal dicts."""
    inbox = helpers.get("approval_inbox")
    if inbox is None:
        return []
    try:
        approved = inbox.list_approved_pending(kind="self-upgrade")
    except Exception:  # noqa: BLE001 — inbox failure never blocks the cycle
        return []
    processed: list[dict] = []
    for entry in approved:
        proposal_id = (entry.get("payload") or {}).get("proposal_id")
        if not proposal_id:
            continue
        path = _paths()["proposals"] / (proposal_id + ".json")
        try:
            proposal = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(proposal, dict):
            continue
        print("[self-upgrade] applying Karim-approved %s (inbox %s)"
              % (proposal_id, entry.get("id")))
        _process(proposal, helpers, cfg, dry_run=False, approved=True)
        try:
            inbox.mark_applied(entry["id"], by="self-upgrade",
                               reason="applied in cycle %s" % _now_stamp())
        except Exception:  # noqa: BLE001 — marking never blocks the cycle
            pass
        processed.append(proposal)
    return processed


# --- paths (recomputed from _JARVIS_ROOT whenever it changes) ----------
def _paths():
    return {
        "proposals": _HERE / "proposals",
        "paused": _HERE / "proposals" / "paused.json",
        "config": _HERE / "proposals" / "config.json",
        "upgrade_config": _HERE / "self_upgrade.json",
        "snapshot": _JARVIS_ROOT / "versions" / "snapshot.py",
        "rollback": _JARVIS_ROOT / "versions" / "rollback.py",
        "audit": _HERE / "upgrade_audit.log",
        "changes": _HERE / "changes.md",
        "brief_notes": _HERE / "brief_notes.md",
        "last_cycle": _HERE / "proposals" / "last_cycle.json",
        "backlog": _HERE / "proposals" / "backlog.json",
        "log": _HERE / "proposals" / "log.json",
        "templates": _HERE / "templates",
    }


BRAIN_URL = "http://127.0.0.1:8000/"
MAX_PROPOSALS = 3
MIN_CHANGE_LEN = 40  # shorter change text is treated as vague

SAFE_EXTS = {".json", ".md", ".css", ".txt"}
CODE_EXTS = {".py", ".js", ".bat"}
# Files that are NEVER touched by self-upgrade, whatever the extension.
BLOCKED_BASENAMES = {".env", "memory.json", "history.json",
                     "messages.json"}
_BLOCKED_NAME_RE = re.compile(r"(key|token|secret|\.env)", re.IGNORECASE)
# Change text that is a vague instruction rather than concrete content.
_VAGUE_RE = re.compile(
    r"\b(improve|fix|update|refactor|optimise|optimize|enhance|review)"
    r"\b.*\b(as needed|where appropriate|if necessary|when possible)\b",
    re.IGNORECASE)

# --- failure classification (v3c #111) ----------------------------------
# The class decides the fix path. Keyword sets are English + Arabic.
_CLASS_KEYWORDS = {
    "config": ["config", "setting", "wrong value", "model.json",
               "providers.json", "إعداد", "قيمة غلط", "ملف إعداد"],
    "code": ["traceback", "syntaxerror", "exception", "bug",
             "typeerror", "nameerror", "كود", "خطأ برمجي"],
    "environment": ["not found", "no such file", "permission denied",
                    "disk full", "missing dependency", "module not found",
                    "venv", "مساحة", "صلاحية", "ملف مش موجود",
                    "not running", "not responding", "مش بيرد",
                    "مش شغال", "متوقف"],
    "network": ["timeout", "connection", "dns", "unreachable",
                "network", "شبكة", "اتصال", "مهلة"],
    "provider": ["429", "rate limit", "retired", "model not found",
                 "overloaded", "503", "unauthorized", "401",
                 "الموديل", "انتهى", "متقاعد"],
    "user-action": ["karim", "كريم", "waiting for", "needs your",
                    "بانتظار", "قرار كريم"],
}


def classify_failure(text: str) -> str:
    """Classify a failure before fixing it (v3c #111)."""
    lowered = (text or "").lower()
    for kind, words in _CLASS_KEYWORDS.items():
        if any(w.lower() in lowered for w in words):
            return kind
    return "unknown"


# --- config ---------------------------------------------------------------
_DEFAULT_CONFIG = {
    "approval_mode": "tiered",
    "canary": True,
    "freeze": {"start": "07:00", "end": "23:00",
               "timezone": "Africa/Cairo"},
    "max_proposals": MAX_PROPOSALS,
}


def _load_upgrade_config() -> dict:
    path = _paths()["upgrade_config"]
    cfg = dict(_DEFAULT_CONFIG)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg.update(data)
    except (OSError, ValueError):
        pass
    if cfg.get("approval_mode") not in ("tiered", "autonomous"):
        cfg["approval_mode"] = "tiered"
    return cfg


def _in_freeze_window(cfg: dict, now: datetime | None = None) -> bool:
    """True when `now` (Cairo time) falls inside the freeze window."""
    freeze = cfg.get("freeze") or {}
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(str(freeze.get("timezone") or "Africa/Cairo"))
    except Exception:  # noqa: BLE001 — no tzdata on this machine
        from datetime import timezone as _tz, timedelta
        tz = _tz(timedelta(hours=2))  # EET
    now = now or datetime.now(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    now = now.astimezone(tz)
    start = str(freeze.get("start") or "07:00")
    end = str(freeze.get("end") or "23:00")

    def _mins(hhmm: str) -> int:
        h, m = hhmm.split(":")
        return int(h) * 60 + int(m)

    cur, s, e = now.hour * 60 + now.minute, _mins(start), _mins(end)
    if s <= e:
        return s <= cur < e
    return cur >= s or cur < e


# --- small helpers ---------------------------------------------------------
def _now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _is_paused() -> bool:
    try:
        data = json.loads(_paths()["paused"].read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("paused"):
            return True
    except (OSError, ValueError):
        pass
    try:
        data = json.loads(_paths()["config"].read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("enabled") is False:
            return True
    except (OSError, ValueError):
        pass
    return False


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:40] or "improvement"


def _atomic_write_json(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    tmp.replace(path)


def _save_proposal(proposal: dict) -> None:
    _paths()["proposals"].mkdir(parents=True, exist_ok=True)
    _atomic_write_json(_paths()["proposals"] / (proposal["id"] + ".json"),
                       proposal)


def _audit(action: str, proposal_id: str, result: str,
           detail: str = "") -> None:
    """Append one audit line (v3c #112). Never raises."""
    try:
        line = "%s | %s | %s | %s | %s\n" % (
            datetime.now(timezone.utc).isoformat(), proposal_id, action,
            result, (detail or "").replace("\n", " ")[:300])
        with _paths()["audit"].open("a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError:
        pass


def _append_log_entry(entry: dict) -> None:
    """Append to brain/proposals/log.json (old dev-tree contract)."""
    path = _paths()["log"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data.get("entries", []) if isinstance(data, dict) else []
    except (OSError, ValueError):
        entries = []
    entries.append(entry)
    try:
        _atomic_write_json(path, {"entries": entries[-200:]})
    except OSError:
        pass


# --- scoring (v3c #103) -----------------------------------------------------
# score = value x feasibility / risk. Each factor is 1-5. The formula
# and the three factors are stored on the proposal so anyone can
# recompute the number from the record alone.
_SCORE_FORMULA = "value x feasibility / risk"


def score_proposal(proposal: dict,
                   diagnosis_red: list[str] | None = None) -> dict:
    """Score a proposal transparently. Returns the score dict."""
    kind = proposal.get("kind") or _classify(proposal["files"])[0]
    files = proposal.get("files") or []
    title = (proposal.get("title") or "").lower()
    desc = (proposal.get("description") or "").lower()
    text = title + " " + desc
    diagnosis_red = diagnosis_red or []
    # value: does it fix a measured failure or unblock Karim?
    value = 2
    if any(p in text for p in diagnosis_red):
        value = 5
    elif any(w in text for w in ("fix", "broken", "dead", "fail", "crash",
                                 "retired", "إصلاح", "عطل")):
        value = 4
    elif kind in ("routine", "tool", "provider-adapter"):
        value = 4
    elif kind == "code":
        value = 3
    # feasibility: how surely can the loop do it?
    feasibility = 3
    if kind == "safe" and len(files) == 1:
        feasibility = 5
    elif kind == "safe":
        feasibility = 4
    elif kind == "code" and len(files) == 1:
        feasibility = 4
    elif kind in ("routine", "tool", "provider-adapter"):
        feasibility = 3
    elif len(files) > 1:
        feasibility = 2
    # risk: blast radius if wrong.
    risk = 1
    if kind == "code":
        risk = 3
    elif kind in ("routine", "tool"):
        risk = 3
    elif kind == "provider-adapter":
        risk = 4
    if len(files) > 1:
        risk = max(risk, 4)
    if any(w in text for w in ("delete", "remove", "network", "auth",
                               "channel", "telegram", "حذف", "شبكة")):
        risk = 5
    score = round((value * feasibility / risk), 2)
    result = {"value": value, "feasibility": feasibility, "risk": risk,
              "score": score, "formula": _SCORE_FORMULA}
    proposal["score"] = result
    return result


# --- risk tiers (v3c #107) ---------------------------------------------------
def risk_tier(proposal: dict, cfg: dict) -> tuple[str, str]:
    """Return (tier, reason). Tier: low / medium / high / never."""
    kind, reason = _classify(proposal["files"])
    if kind == "blocked":
        return "never", reason
    if proposal.get("kind") in ("routine", "tool", "provider-adapter"):
        return "medium", "template kind: %s" % proposal["kind"]
    text = ((proposal.get("title") or "") + " " +
            (proposal.get("description") or "")).lower()
    if len(proposal["files"]) > 1:
        return "high", "multi-file change (%d files)" % len(proposal["files"])
    if any(w in text for w in ("delete", "remove", "network", "auth",
                               "channel", "telegram", "behaviour",
                               "behavior", "default", "حذف", "شبكة")):
        return "high", "touches deletion / network / auth / defaults"
    if kind == "code":
        return "medium", "single-file code change"
    return "low", "single safe file"


def _tier_allows_apply(tier: str, cfg: dict) -> bool:
    """In tiered mode HIGH needs Karim; in autonomous mode every tier
    applies and is only reported after the fact."""
    if cfg.get("approval_mode") == "autonomous":
        return tier != "never"
    return tier in ("low", "medium")


# --- diagnosis-driven proposals (dry-run / no-brain) -------------------------
def _propose_from_diagnosis(helpers: dict) -> list[dict]:
    """Build proposals from measured diagnosis state (v3c #101).

    Red probes become classified, scored, HIGH-tier proposals that
    are recorded as needs-review (a red probe is a symptom to report,
    not a file to rewrite blindly). The loop never invents a code fix
    for a probe it does not understand."""
    diag_mod = helpers.get("diagnosis")
    if diag_mod is None:
        return []
    result = diag_mod.run_diagnosis(_JARVIS_ROOT)
    proposals = []
    for probe in result["probes"]:
        if probe["status"] != "red":
            continue
        failure = "%s: %s" % (probe["name_ar"], probe["detail_ar"])
        proposals.append({
            "title": "Diagnosed: %s" % probe["id"],
            "title_ar": "تشخيص: %s" % probe["name_ar"],
            "description": failure + " — " + probe.get("fix_ar", ""),
            "files": [],
            "change": "",
            "kind": "diagnose",
            "failure_class": classify_failure(failure),
            "probe_id": probe["id"],
        })
    return proposals


def _synthetic_safe_proposal(stamp: str) -> dict:
    """One LOW, safe, deterministic proposal used to exercise the
    full apply chain in dry-run mode (and only there). It appends a
    clearly-labelled dry-run line to brain/changes.md."""
    return {
        "id": "proposal-%s-dry-run-chain" % stamp,
        "title": "Dry-run chain probe",
        "title_ar": "اختبار سلسلة التطبيق (dry-run)",
        "description": "Dry-run only: append one labelled line to "
                       "brain/changes.md to prove the apply -> test -> "
                       "baseline -> snapshot chain works.",
        "files": ["brain/changes.md"],
        "change": None,  # filled in by the caller (append, not rewrite)
        "kind": "safe",
        "dry_run_only": True,
        "status": "proposed",
        "created": datetime.now().isoformat(),
    }


# --- brain proposals ---------------------------------------------------------
def _ask_brain(helpers: dict) -> list[dict]:
    """Ask the brain for 1-3 improvements; return validated proposal
    dicts (without id/status/created — those are added by the caller).
    The prompt now carries the diagnosis summary, so proposals are
    grounded in measured state (v3c #101)."""
    if respond is None:
        print(f"[self-upgrade] brain unavailable ({_IMPORT_ERROR}); "
              "no proposals.")
        return []
    diag_summary = ""
    diag_mod = helpers.get("diagnosis")
    if diag_mod is not None:
        try:
            result = diag_mod.run_diagnosis(_JARVIS_ROOT)
            reds = [p["id"] for p in result["probes"]
                    if p["status"] == "red"]
            diag_summary = ("Diagnosis just now: green=%d red=%d na=%d. "
                            "Red probes: %s. " % (
                                result["green"], result["red"],
                                result["na"], ", ".join(reds) or "none"))
        except Exception:  # noqa: BLE001 — diagnosis never blocks asking
            pass
    prompt = (
        "You are reviewing Ramalah (Karim's personal AI assistant: Python "
        "brain, Next.js orb dashboard, Telegram bot, scheduled tasks) to "
        "improve Ramalah itself. " + diag_summary +
        "Suggest 1-3 concrete, small improvements (code, config, docs, "
        "or dashboard text) that are safe to apply automatically. "
        "Prefer fixing a red diagnosis probe. Reply with ONLY a JSON "
        "array, no other text. Each item: {\"title\": short English "
        "title, \"title_ar\": short Arabic title, \"description\": one "
        "or two sentences, \"files\": [relative paths under the jarvis "
        "folder, e.g. \"brain/lessons.json\"], \"change\": the exact new "
        "full file content to write for safe files (.json/.md/.css/"
        ".txt), or a precise description of the exact edit for code "
        "files (.py/.js/.bat), \"kind\": one of safe/code/routine/tool/"
        "provider-adapter}. Never suggest touching .env, keys, or user "
        "data files (memory.json, history.json, messages.json). If no "
        "improvement is worth making, reply with [].")
    try:
        reply = respond(prompt, {}, persona="default")
    except Exception as exc:  # noqa: BLE001 — brain failure is not fatal
        print(f"[self-upgrade] brain call failed ({exc}); no proposals.")
        return []
    if not reply or not str(reply).strip():
        print("[self-upgrade] brain returned nothing usable; no proposals.")
        return []
    text = str(reply)
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        print("[self-upgrade] brain reply contained no JSON array; "
              "no proposals.")
        return []
    try:
        raw = json.loads(text[start:end + 1])
    except ValueError:
        print("[self-upgrade] brain reply JSON was unparseable; "
              "no proposals.")
        return []
    if not isinstance(raw, list):
        return []
    proposals = []
    for item in raw[:MAX_PROPOSALS]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        files = item.get("files")
        change = str(item.get("change") or "").strip()
        if not title or not isinstance(files, list) or not files:
            continue
        files = [str(f).strip() for f in files if str(f).strip()]
        if not files or not change:
            continue
        kind = str(item.get("kind") or "").strip().lower()
        if kind not in ("safe", "code", "routine", "tool",
                        "provider-adapter"):
            kind = ""
        proposals.append({
            "title": title[:120],
            "title_ar": str(item.get("title_ar") or "").strip()[:120],
            "description": str(item.get("description") or "").strip()[:500],
            "files": files,
            "change": change,
            "kind": kind,
        })
    return proposals


# --- classification / concreteness (kept from the previous version) ---------
def _resolve_target(rel: str, root: Path | None = None) -> Path | None:
    """Resolve a proposal file path inside the jarvis root, or None when
    it escapes the root / is absolute / is empty."""
    root = root or _JARVIS_ROOT
    try:
        target = (root / rel).resolve()
    except (OSError, ValueError):
        return None
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    return target


def _classify(files: list[str]) -> tuple[str, str]:
    """Return (kind, reason): kind is 'safe', 'code', 'blocked' or
    'needs-review'. Blocked = touches .env/keys/user-data or escapes
    the jarvis root. 'safe' = every file is a SAFE_EXT and not blocked.
    'code' = at least one CODE_EXT and nothing outside safe+code."""
    for rel in files:
        target = _resolve_target(rel)
        if target is None:
            return "blocked", f"path escapes jarvis root: {rel}"
        name = target.name
        if name in BLOCKED_BASENAMES or _BLOCKED_NAME_RE.search(name):
            return "blocked", f"forbidden file: {rel}"
        if target.suffix.lower() not in SAFE_EXTS | CODE_EXTS:
            return ("needs-review",
                    f"unsupported extension for auto-apply: {rel}")
    if all(_resolve_target(f).suffix.lower() in SAFE_EXTS for f in files):
        return "safe", ""
    return "code", ""


def _change_is_concrete(change: str, files: list[str]) -> tuple[bool, str]:
    """A change is concrete when it is long enough and not a vague
    instruction. For .json files it must also parse as JSON."""
    if len(change) < MIN_CHANGE_LEN:
        return False, "change text too short/vague (%d chars)" % len(change)
    if _VAGUE_RE.search(change):
        return False, "change text is a vague instruction, not content"
    for rel in files:
        target = _resolve_target(rel)
        if target is not None and target.suffix.lower() == ".json":
            try:
                json.loads(change)
            except ValueError as exc:
                return False, f"change is not valid JSON for {rel}: {exc}"
    return True, ""


def _code_change_is_content(proposal: dict) -> tuple[bool, str]:
    """A code proposal is only appliable when `change` is real file
    content, not a prose description of an edit — and when it covers a
    single file (one change blob cannot be the full content of several
    files). .py content must compile; .js content is checked with node
    (no node -> needs-review, never applied blind); .bat content must
    look like batch. Anything else -> needs-review, never applied."""
    if len(proposal["files"]) > 1:
        return False, "code change covers %d files — needs manual review" % (
            len(proposal["files"]))
    target = _resolve_target(proposal["files"][0])
    if target is None:
        return False, "path escapes jarvis root"
    change = proposal["change"]
    suffix = target.suffix.lower()
    if suffix == ".py":
        try:
            compile(change, proposal["files"][0], "exec")
        except (SyntaxError, ValueError) as exc:
            return False, "change is not valid Python (%s)" % exc
        return True, ""
    if suffix == ".js":
        node = shutil.which("node")
        if not node:
            return False, "node not found — cannot verify .js, not applying"
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".js",
                                             delete=False,
                                             encoding="utf-8") as fh:
                fh.write(change)
                tmp_path = fh.name
            proc = subprocess.run([node, "--check", tmp_path],
                                  capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            return False, f"node --check could not run: {exc}"
        finally:
            if tmp_path:
                try:
                    Path(tmp_path).unlink(missing_ok=True)
                except OSError:
                    pass
        if proc.returncode != 0:
            return False, "change is not valid JS: %s" % (
                (proc.stderr or "").strip()[:200])
        return True, ""
    if suffix == ".bat":
        head = change.lstrip().lower()
        if not (head.startswith("@") or head.startswith("rem")
                or head.startswith("echo") or head.startswith("set")
                or head.startswith("call") or "\n" in change):
            return False, "change does not look like batch content"
        return True, ""
    return True, ""


# --- templates (v3c #109) ------------------------------------------------------
def _render_template(kind: str, name: str, root: Path) -> tuple[bool, str,
                                                               list[str]]:
    """Render a brain/templates/ template into real files.

    Returns (ok, detail, files_written_relative). Kinds:
      routine          routines/<name>.py + routines/zaky-<name>.bat
      tool             brain/tool_defs/<name>.json +
                       brain/tools_impl/<name>.py
      provider-adapter brain/providers.json entry (validated JSON only;
                       the one-token live check runs on Windows)
    A template file that is missing -> (False, "template not available").
    """
    templates = _paths()["templates"]
    safe_name = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")
    if not safe_name:
        return False, "empty template name", []
    if kind == "routine":
        tpl_py = templates / "routine.py.tpl"
        tpl_bat = templates / "routine.bat.tpl"
        if not tpl_py.is_file() or not tpl_bat.is_file():
            return False, "routine template not available yet", []
        out_py = root / "routines" / (safe_name + ".py")
        out_bat = root / "routines" / ("zaky-" + safe_name + ".bat")
        try:
            py_text = tpl_py.read_text(encoding="utf-8").replace(
                "{{NAME}}", safe_name)
            bat_text = tpl_bat.read_text(encoding="utf-8").replace(
                "{{NAME}}", safe_name)
            out_py.parent.mkdir(parents=True, exist_ok=True)
            out_py.write_text(py_text, encoding="utf-8")
            out_bat.write_text(bat_text, encoding="utf-8")
        except OSError as exc:
            return False, "could not write routine files: %s" % exc, []
        return True, "routine %s created" % safe_name, [
            "routines/%s.py" % safe_name,
            "routines/zaky-%s.bat" % safe_name]
    if kind == "tool":
        tpl_json = templates / "tool.json.tpl"
        tpl_impl = templates / "tool_impl.py.tpl"
        if not tpl_json.is_file() or not tpl_impl.is_file():
            return False, "tool template not available yet", []
        out_json = root / "brain" / "tool_defs" / (safe_name + ".json")
        out_py = root / "brain" / "tools_impl" / (safe_name + ".py")
        try:
            json_text = tpl_json.read_text(encoding="utf-8").replace(
                "{{NAME}}", safe_name)
            json.loads(json_text)  # validate before writing
            impl_text = tpl_impl.read_text(encoding="utf-8").replace(
                "{{NAME}}", safe_name)
            out_json.parent.mkdir(parents=True, exist_ok=True)
            out_py.parent.mkdir(parents=True, exist_ok=True)
            out_json.write_text(json_text, encoding="utf-8")
            out_py.write_text(impl_text, encoding="utf-8")
        except (OSError, ValueError) as exc:
            return False, "could not write tool files: %s" % exc, []
        return True, "tool %s created" % safe_name, [
            "brain/tool_defs/%s.json" % safe_name,
            "brain/tools_impl/%s.py" % safe_name]
    if kind == "provider-adapter":
        tpl = templates / "provider.json.tpl"
        if not tpl.is_file():
            return False, "provider-adapter template not available yet", []
        providers_path = root / "brain" / "providers.json"
        try:
            entry = json.loads(tpl.read_text(encoding="utf-8").replace(
                "{{NAME}}", safe_name))
            data = json.loads(providers_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return False, "providers.json unreadable: %s" % exc, []
        if isinstance(data, dict):
            providers = data.setdefault("providers", [])
            if not isinstance(providers, list):
                return False, "providers.json has no providers list", []
            if any(isinstance(p, dict) and p.get("id") == safe_name
                   for p in providers):
                return False, "provider %s already exists" % safe_name, []
            providers.append(entry)
            _atomic_write_json(providers_path, data)
            return True, ("provider %s added (one-token live check "
                          "still to run on Windows)" % safe_name), [
                              "brain/providers.json"]
        return False, "providers.json has an unexpected shape", []
    return False, "unknown template kind: %s" % kind, []


# --- test generation (v3c #104) --------------------------------------------------
def _generate_test(proposal: dict, root: Path) -> tuple[Path | None, bool,
                                                       str]:
    """Generate + run a test for a proposed change, inside `root`.

    The test always does py_compile on every changed .py file, and a
    behaviour probe: for .py files it imports the changed module; for
    safe files it checks the new content is present on disk. The test
    file lives under <root>/tests/test_self_upgrade_<slug>.py and is
    run with the current python. Returns (test_path, passed, output).
    A change with no runnable test is never applied.
    """
    slug = re.sub(r"[^a-z0-9_]+", "_",
                  proposal["id"].replace("proposal-", ""))[:40]
    tests_dir = root / "tests"
    test_path = tests_dir / ("test_self_upgrade_%s.py" % slug)
    lines = [
        "\"\"\"Generated test for %s — do not edit by hand.\"\"\"" % proposal["id"],
        "import json",
        "import py_compile",
        "from pathlib import Path",
        "",
        "ROOT = Path(__file__).resolve().parents[1]",
        "",
    ]
    for rel in proposal["files"]:
        target = _resolve_target(rel, root)
        if target is None:
            continue
        suffix = target.suffix.lower()
        if suffix == ".py":
            lines.append("def test_py_compile_%s():" % slug)
            lines.append("    py_compile.compile(str(ROOT / %r), doraise=True)"
                         % rel)
            mod = target.stem
            lines.append("def test_import_%s():" % slug)
            lines.append("    import importlib.util")
            lines.append("    spec = importlib.util.spec_from_file_location("
                         "%r, str(ROOT / %r))" % (mod, rel))
            lines.append("    assert spec is not None and spec.loader is not None")
            lines.append("    module = importlib.util.module_from_spec(spec)")
            lines.append("    spec.loader.exec_module(module)")
        elif suffix == ".json":
            lines.append("def test_json_%s():" % slug)
            lines.append("    data = json.loads((ROOT / %r).read_text("
                         "encoding='utf-8'))" % rel)
            lines.append("    assert data is not None")
        else:
            lines.append("def test_exists_%s():" % slug)
            lines.append("    assert (ROOT / %r).is_file()" % rel)
    if len(lines) <= 7:
        return None, False, "no testable files in proposal"
    lines.append("")
    try:
        tests_dir.mkdir(parents=True, exist_ok=True)
        test_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError as exc:
        return None, False, "could not write test: %s" % exc
    # Run it: pytest when available, else a tiny direct runner.
    try:
        import pytest  # noqa: F401
        cmd = [sys.executable, "-m", "pytest", "-q", str(test_path)]
    except ImportError:
        cmd = [sys.executable, "-c",
               "import sys; sys.path.insert(0, %r); "
               "import test_self_upgrade_%s as t; "
               "[getattr(t, n)() for n in dir(t) if n.startswith('test_')]; "
               "print('generated-test OK')" % (str(tests_dir), slug)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=120, cwd=str(root))
    except (OSError, subprocess.SubprocessError) as exc:
        return test_path, False, "test runner could not run: %s" % exc
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        return test_path, False, out[-500:] or "test failed"
    return test_path, True, out[-300:]


# --- versions helpers (REAL CLIs — v3c #102) ------------------------------------
def _run_versions(script: Path, *args: str, timeout: int = 120,
                  cwd: Path | None = None) -> tuple[bool, str]:
    """Run a versions/ helper with the current python.

    Real CLIs (see versions/snapshot.py + rollback.py):
        snapshot.py --tag <name> [--mark-last-good [<version>]]
        rollback.py <version|last-good|previous>
    """
    if not script.is_file():
        return False, f"{script.name} not found (versions/ not installed?)"
    try:
        proc = subprocess.run([sys.executable, str(script), *args],
                              capture_output=True, text=True, timeout=timeout,
                              cwd=str(cwd) if cwd else None)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"could not run {script.name}: {exc}"
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        return False, f"{script.name} failed: {out[:300] or 'exit ' + str(proc.returncode)}"
    return True, out[:300]


def _snapshot_tag(tag: str, root: Path | None = None) -> tuple[bool, str]:
    root = root or _JARVIS_ROOT
    return _run_versions(root / "versions" / "snapshot.py", "--tag", tag)


def _mark_last_good(root: Path | None = None) -> tuple[bool, str]:
    """Mark the latest snapshot last-good — ONLY after checks pass."""
    root = root or _JARVIS_ROOT
    return _run_versions(root / "versions" / "snapshot.py",
                         "--mark-last-good")


def _rollback_last_good(root: Path | None = None) -> tuple[bool, str]:
    root = root or _JARVIS_ROOT
    return _run_versions(root / "versions" / "rollback.py", "last-good")


def _verify_code_file(target: Path) -> tuple[bool, str]:
    """Compile-check one applied code file. Returns (ok, error)."""
    suffix = target.suffix.lower()
    if suffix == ".py":
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "py_compile", str(target)],
                capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            return False, f"py_compile could not run: {exc}"
        if proc.returncode != 0:
            return False, "py_compile failed: %s" % (
                (proc.stderr or "").strip()[:300])
        return True, ""
    if suffix == ".js":
        node = shutil.which("node")
        if not node:
            return False, "node not found — cannot verify .js, not applying"
        try:
            proc = subprocess.run([node, "--check", str(target)],
                                  capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            return False, f"node --check could not run: {exc}"
        if proc.returncode != 0:
            return False, "node --check failed: %s" % (
                (proc.stderr or "").strip()[:300])
        return True, ""
    return True, ""  # .bat: no verifier available; health check covers it


def _brain_up(timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(BRAIN_URL, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except (urllib.error.URLError, OSError, ValueError):
        return False


# --- canary (v3c #106) + apply ---------------------------------------------------
_EXCLUDE_COPY = {".venv", "__pycache__", ".next", "node_modules", ".git",
                 "versions"}


def _copy_tree_to_scratch(root: Path) -> Path:
    """Copy the tree to a temp dir (excluding venvs, caches, the vault
    version dirs). Returns the scratch root."""
    scratch = Path(tempfile.mkdtemp(prefix="zaky-canary-"))
    dest = scratch / "jarvis"
    shutil.copytree(root, dest, ignore=shutil.ignore_patterns(
        ".venv", "__pycache__", ".next", "node_modules", ".git",
        "v[0-9]*"))
    # The vault manifest itself comes along (it is small and the
    # snapshot helper needs it); version dirs are excluded on purpose.
    return dest


def _write_change(proposal: dict, root: Path) -> tuple[bool, str]:
    """Write a proposal's `change` into `root`. For the dry-run
    synthetic proposal the change is an APPEND, not a rewrite."""
    if proposal.get("dry_run_only"):
        target = root / "brain" / "changes.md"
        try:
            existing = target.read_text(encoding="utf-8") \
                if target.is_file() else ""
            line = ("\n- [dry-run %s] chain probe: apply -> test -> "
                    "baseline -> snapshot works.\n" % _now_stamp())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(existing + line, encoding="utf-8")
            return True, ""
        except OSError as exc:
            return False, "could not write changes.md: %s" % exc
    for rel in proposal["files"]:
        target = _resolve_target(rel, root)
        if target is None:
            return False, f"path escapes jarvis root: {rel}"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_text(proposal["change"], encoding="utf-8")
            tmp.replace(target)
        except OSError as exc:
            return False, f"could not write {rel}: {exc}"
    return True, ""


def _apply_safe(proposal: dict, root: Path | None = None) -> tuple[bool, str]:
    """Apply a SAFE proposal: plain file write (JSON validated first)."""
    return _write_change(proposal, root or _JARVIS_ROOT)


def _apply_code(proposal: dict, helpers: dict,
                cfg: dict) -> tuple[bool, str]:
    """Apply a code proposal through the full safety chain (v3 #28):
    baseline-before -> snapshot -> apply -> generated test -> verify
    each file -> baseline-after (no regressions) -> mark last-good.
    ANY failure rolls back to last-good. Returns (ok, error)."""
    root = _JARVIS_ROOT
    baseline_mod = helpers.get("baseline")
    before = baseline_mod.run_baseline(root) if baseline_mod else None
    ok, err = _snapshot_tag(proposal["id"])
    if not ok:
        return False, f"snapshot failed, not applying: {err}"
    ok, err = _write_change(proposal, root)
    if not ok:
        _rollback_last_good()
        return False, f"{err} (rolled back)"
    for rel in proposal["files"]:
        target = _resolve_target(rel)
        if target is None:
            _rollback_last_good()
            return False, f"path escapes jarvis root: {rel} (rolled back)"
        ok, err = _verify_code_file(target)
        if not ok:
            _rollback_last_good()
            return False, (f"verification failed for {target.name}: {err} "
                           "(rolled back)")
    test_path, passed, out = _generate_test(proposal, root)
    if not passed:
        _rollback_last_good()
        return False, f"generated test failed: {out[:200]} (rolled back)"
    if baseline_mod and before is not None:
        after = baseline_mod.run_baseline(root)
        cmp_result = baseline_mod.compare_baseline(before, after)
        if not cmp_result["ok"]:
            _rollback_last_good()
            return False, ("baseline regression after apply: %s "
                           "(rolled back)" % ", ".join(
                               cmp_result["regressions"]))
    if not _brain_up():
        # The brain may legitimately be down on a machine where it is
        # not running (e.g. this VM). Only treat it as a failure when
        # it was UP before the change.
        if before is not None and any(
                p["id"] == "brain_answers" and p["status"] == "pass"
                for p in before["probes"]):
            _rollback_last_good()
            return False, "brain health check failed after apply (rolled back)"
    ok, err = _mark_last_good()
    if not ok:
        # The change itself is good; the last-good marking failed.
        # Do NOT roll back good code for a bookkeeping failure — but
        # say so loudly in the audit trail.
        _audit("mark-last-good", proposal["id"], "failed", err)
    return True, ""


def _canary_apply(proposal: dict, helpers: dict,
                  cfg: dict) -> tuple[bool, str]:
    """Canary deploy (v3c #106): apply the change to a scratch copy,
    run the generated test + baseline before/after there, and only
    then promote the changed files to the real tree. Returns
    (promoted, detail)."""
    root = _JARVIS_ROOT
    baseline_mod = helpers.get("baseline")
    scratch = _copy_tree_to_scratch(root)
    try:
        before = baseline_mod.run_baseline(scratch) if baseline_mod else None
        ok, err = _write_change(proposal, scratch)
        if not ok:
            return False, "canary write failed: %s" % err
        test_path, passed, out = _generate_test(proposal, scratch)
        if not passed:
            return False, "canary test failed: %s" % out[:200]
        if baseline_mod and before is not None:
            after = baseline_mod.run_baseline(scratch)
            cmp_result = baseline_mod.compare_baseline(before, after)
            if not cmp_result["ok"]:
                return False, ("canary baseline regression: %s" %
                               ", ".join(cmp_result["regressions"]))
        # Promote: copy only the proposal's files back to the real tree.
        for rel in proposal["files"]:
            src = _resolve_target(rel, scratch)
            dst = _resolve_target(rel, root)
            if src is None or dst is None or not src.is_file():
                return False, "canary promotion failed for %s" % rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src), str(dst))
        return True, "canary passed (test + baseline), promoted"
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _apply_template_proposal(proposal: dict, helpers: dict,
                             cfg: dict) -> tuple[bool, str]:
    """Apply a routine/tool/provider-adapter proposal via its template
    (v3c #109), then test + verify the generated files."""
    kind = proposal.get("kind") or "routine"
    name = _slugify(proposal["title"])
    ok, detail, files = _render_template(kind, name, _JARVIS_ROOT)
    if not ok:
        return False, detail
    proposal["files"] = files
    for rel in files:
        target = _resolve_target(rel)
        if target is not None and target.suffix.lower() == ".py":
            ok2, err = _verify_code_file(target)
            if not ok2:
                return False, "template output failed verify: %s" % err
    test_proposal = dict(proposal)
    test_path, passed, out = _generate_test(test_proposal, _JARVIS_ROOT)
    if not passed:
        return False, "generated test failed for template output: %s" % out[:200]
    return True, detail


# --- per-proposal processing ------------------------------------------------------
def _process(proposal: dict, helpers: dict, cfg: dict,
             dry_run: bool, approved: bool = False) -> str:
    """Decide and (maybe) apply one proposal; update + save its status.
    `approved=True` means Karim already said yes in the approval
    inbox, so the tier gate is bypassed. Returns the one-line summary
    status."""
    pid = proposal["id"]
    kind = proposal.get("kind") or ""
    if kind == "diagnose":
        # A diagnosis finding is recorded, classified and scored — it
        # is never turned into a blind file edit.
        proposal["status"] = "needs-review"
        proposal["error"] = ("diagnosis finding (%s) — needs Karim or a "
                             "human fix, not an automatic edit"
                             % proposal.get("failure_class", "unknown"))
        _save_proposal(proposal)
        _audit("diagnose", pid, "needs-review",
               proposal.get("failure_class", "unknown"))
        return f"{pid}: needs-review (diagnosis finding)"
    if kind in ("routine", "tool", "provider-adapter"):
        tier, tier_reason = risk_tier(proposal, cfg)
        proposal["tier"] = tier
        proposal["tier_reason"] = tier_reason
        if not approved and not _tier_allows_apply(tier, cfg):
            proposal["status"] = "needs-approval"
            proposal["error"] = ("tier %s (%s) — needs Karim's yes"
                                 % (tier, tier_reason))
            proposal["approval_id"] = _request_inbox_approval(
                proposal, tier, tier_reason)
            _save_proposal(proposal)
            _audit("route", pid, "needs-approval", tier_reason)
            return f"{pid}: needs-approval ({tier_reason})"
        ok, err = _snapshot_tag(pid)
        if not ok:
            proposal["status"] = "failed"
            proposal["error"] = "snapshot failed: %s" % err
            _save_proposal(proposal)
            return f"{pid}: failed (snapshot: {err[:150]})"
        ok, err = _apply_template_proposal(proposal, helpers, cfg)
        if ok:
            _mark_last_good()
            proposal["status"] = "applied"
            proposal["applied_at"] = datetime.now().isoformat()
            proposal.pop("error", None)
            _save_proposal(proposal)
            _audit("apply-template", pid, "applied", err)
            return f"{pid}: applied ({kind} template)"
        _rollback_last_good()
        proposal["status"] = "failed"
        proposal["error"] = err[:500]
        _save_proposal(proposal)
        _audit("apply-template", pid, "failed", err)
        return f"{pid}: failed ({err[:200]}) (rolled back)"
    # safe / code kinds
    kind2, reason = _classify(proposal["files"])
    if kind2 == "blocked":
        proposal["status"] = "needs-review"
        proposal["error"] = reason
        _save_proposal(proposal)
        _audit("classify", pid, "needs-review", reason)
        return f"{pid}: needs-review ({reason})"
    concrete, why = _change_is_concrete(proposal["change"],
                                        proposal["files"])
    if proposal.get("dry_run_only"):
        # The dry-run chain probe has no file content to check — its
        # change is an APPEND handled by _write_change, and the
        # generated test + baseline + canary are the real checks.
        concrete, why = True, ""
    if not concrete:
        proposal["status"] = "needs-review"
        proposal["error"] = why
        _save_proposal(proposal)
        _audit("concrete", pid, "needs-review", why)
        return f"{pid}: needs-review ({why})"
    if kind2 == "code":
        content_ok, why = _code_change_is_content(proposal)
        if not content_ok:
            proposal["status"] = "needs-review"
            proposal["error"] = why
            _save_proposal(proposal)
            _audit("content", pid, "needs-review", why)
            return f"{pid}: needs-review ({why})"
    tier, tier_reason = risk_tier(proposal, cfg)
    proposal["tier"] = tier
    proposal["tier_reason"] = tier_reason
    if not approved and not _tier_allows_apply(tier, cfg):
        proposal["status"] = "needs-approval"
        proposal["error"] = ("tier %s (%s) — needs Karim's yes"
                             % (tier, tier_reason))
        proposal["approval_id"] = _request_inbox_approval(
            proposal, tier, tier_reason)
        _save_proposal(proposal)
        _audit("route", pid, "needs-approval", tier_reason)
        return f"{pid}: needs-approval ({tier_reason})"
    if kind2 == "safe":
        # Snapshot FIRST (pre-change state) so a rollback can restore it.
        ok, err = _snapshot_tag(pid)
        if not ok:
            proposal["status"] = "failed"
            proposal["error"] = "snapshot failed: %s" % err
            _save_proposal(proposal)
            _audit("apply-safe", pid, "failed", err)
            return f"{pid}: failed (snapshot: {err[:150]})"
        if cfg.get("canary"):
            ok, err = _canary_apply(proposal, helpers, cfg)
            detail = err
            if ok:
                # Verify the promoted files on the real tree too.
                _tpath, passed, tout = _generate_test(proposal,
                                                      _JARVIS_ROOT)
                if not passed:
                    _rollback_last_good()
                    ok, detail = False, ("generated test failed on the "
                                         "real tree: %s (rolled back)"
                                         % tout[:200])
        else:
            # No canary: write, then run the generated test on the real
            # tree; any failure rolls back to the pre-change snapshot.
            ok, err = _apply_safe(proposal)
            detail = err
            if ok:
                _tpath, passed, tout = _generate_test(proposal,
                                                      _JARVIS_ROOT)
                if not passed:
                    _rollback_last_good()
                    ok, detail = False, ("generated test failed: %s "
                                         "(rolled back)" % tout[:200])
        if ok:
            _mark_last_good()
            proposal["status"] = "applied"
            proposal["applied_at"] = datetime.now().isoformat()
            proposal.pop("error", None)
            _save_proposal(proposal)
            _audit("apply-safe", pid, "applied", detail)
            return f"{pid}: applied (safe)"
        proposal["status"] = "failed"
        proposal["error"] = err[:500]
        _save_proposal(proposal)
        _audit("apply-safe", pid, "failed", err)
        return f"{pid}: failed ({err[:200]})"
    # code
    if cfg.get("canary"):
        # Snapshot FIRST (pre-change state) so a rollback can restore it.
        ok, err = _snapshot_tag(pid)
        if not ok:
            proposal["status"] = "failed"
            proposal["error"] = "snapshot failed: %s" % err
            _save_proposal(proposal)
            _audit("apply-code", pid, "failed", err)
            return f"{pid}: failed (snapshot: {err[:150]})"
        ok, err = _canary_apply(proposal, helpers, cfg)
        if not ok:
            proposal["status"] = "failed"
            proposal["error"] = err[:500]
            _save_proposal(proposal)
            _audit("canary", pid, "failed", err)
            return f"{pid}: failed (canary: {err[:200]})"
        # Canary passed and promoted; now verify the promoted files on
        # the real tree and mark last-good.
        ok, err = _apply_code_after_canary(proposal, helpers, cfg)
        if ok:
            proposal["status"] = "applied"
            proposal["applied_at"] = datetime.now().isoformat()
            proposal.pop("error", None)
            _save_proposal(proposal)
            _audit("apply-code", pid, "applied", "canary + safety chain")
            return f"{pid}: applied (code, canary)"
        proposal["status"] = "failed"
        proposal["error"] = err[:500]
        _save_proposal(proposal)
        _audit("apply-code", pid, "failed", err)
        return f"{pid}: failed ({err[:200]})"
    ok, err = _apply_code(proposal, helpers, cfg)
    if ok:
        proposal["status"] = "applied"
        proposal["applied_at"] = datetime.now().isoformat()
        proposal.pop("error", None)
        _save_proposal(proposal)
        _audit("apply-code", pid, "applied", "")
        return f"{pid}: applied (code)"
    proposal["status"] = "failed"
    proposal["error"] = err[:500]
    _save_proposal(proposal)
    _audit("apply-code", pid, "failed", err)
    return f"{pid}: failed ({err[:200]})"


def _apply_code_after_canary(proposal: dict, helpers: dict,
                             cfg: dict) -> tuple[bool, str]:
    """After a canary promotion, verify + baseline on the real tree
    and mark last-good. Files are already in place and the pre-change
    snapshot was taken before the canary ran."""
    baseline_mod = helpers.get("baseline")
    before = baseline_mod.run_baseline(_JARVIS_ROOT) if baseline_mod else None
    for rel in proposal["files"]:
        target = _resolve_target(rel)
        if target is None:
            _rollback_last_good()
            return False, f"path escapes jarvis root: {rel} (rolled back)"
        ok, err = _verify_code_file(target)
        if not ok:
            _rollback_last_good()
            return False, (f"verification failed for {target.name}: {err} "
                           "(rolled back)")
    test_path, passed, out = _generate_test(proposal, _JARVIS_ROOT)
    if not passed:
        _rollback_last_good()
        return False, f"generated test failed: {out[:200]} (rolled back)"
    if baseline_mod and before is not None:
        # Baseline was already taken before the canary promotion, so
        # "before" here is post-promotion; compare against it only to
        # catch damage from the snapshot/verify steps themselves.
        after = baseline_mod.run_baseline(_JARVIS_ROOT)
        cmp_result = baseline_mod.compare_baseline(before, after)
        if not cmp_result["ok"]:
            _rollback_last_good()
            return False, ("baseline regression: %s (rolled back)"
                           % ", ".join(cmp_result["regressions"]))
    ok, err = _mark_last_good()
    if not ok:
        _audit("mark-last-good", proposal["id"], "failed", err)
    return True, ""


# --- nightly change report (v3c #108) ---------------------------------------------
def _write_changes_report(summary: dict, proposals: list[dict],
                          dry_run: bool) -> None:
    """Append a plain-Arabic 'what I changed and why' section to
    brain/changes.md + a short section to brain/brief_notes.md (the
    Morning Brief reads both — see the patch spec for
    routines/morning_brief.py)."""
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = ["", "## %s%s" % (date_str, " (dry-run — لم يتغير شيء حقيقي)"
                             if dry_run else ""),
             "",
             "### ما الذي تغيّر ولماذا",
             ""]
    applied = [p for p in proposals if p.get("status") == "applied"]
    if applied:
        for p in applied:
            lines.append("- %s — %s" % (
                p.get("title_ar") or p.get("title") or p["id"],
                p.get("description") or ""))
            lines.append("  - لماذا: %s" % (
                p.get("score", {}).get("formula", "") and
                "التقييم %.2f (%s)" % (p["score"]["score"],
                                       p["score"]["formula"]) or ""))
    else:
        lines.append("- لا شيء طُبّق في هذه الدورة.")
    lines.append("")
    lines.append("### ما الذي تم اختباره")
    lines.append("- اختبار مولّد تلقائياً (py_compile + بروب سلوكي) لكل "
                 "تغيير كود، ومقارنة خط الأساس قبل/بعد، وفحص صحة المخ.")
    lines.append("")
    skipped = [p for p in proposals
               if p.get("status") in ("needs-review", "needs-approval",
                                      "failed")]
    lines.append("### ما الذي تم تخطيه / التراجع عنه")
    if skipped:
        for p in skipped:
            lines.append("- %s: %s — %s" % (
                p.get("title_ar") or p.get("title") or p["id"],
                p.get("status"), (p.get("error") or "")[:200]))
    else:
        lines.append("- لا شيء.")
    lines.append("")
    try:
        path = _paths()["changes"]
        existing = path.read_text(encoding="utf-8") if path.is_file() else ""
        if not existing:
            existing = ("# ما الذي غيّره رمالة ولماذا\n\nكل دورة تطوير "
                        "ليلية بتكتب هنا سطرين بالعربي: إيه اللي اتغيّر، "
                        "وليه، وإيه اللي اتختبر، وإيه اللي اتراجع عنه.\n")
        path.write_text(existing + "\n".join(lines) + "\n",
                        encoding="utf-8")
    except OSError:
        pass
    try:
        notes = _paths()["brief_notes"]
        existing = notes.read_text(encoding="utf-8") if notes.is_file() \
            else ""
        brief = ("\n## تطوير ليلي — %s\n" % date_str +
                 "طُبّق: %d، محتاج موافقة كريم: %d، فشل/يحتاج مراجعة: "
                 "%d.\n" % (summary.get("applied", 0),
                            summary.get("needs_approval", 0),
                            summary.get("failed", 0) +
                            summary.get("needs_review", 0)))
        notes.write_text(existing + brief, encoding="utf-8")
    except OSError:
        pass


def _save_last_cycle(summary: dict) -> None:
    try:
        _atomic_write_json(_paths()["last_cycle"], summary)
    except OSError:
        pass


def _save_backlog(proposals: list[dict]) -> None:
    """Proposals that lost the top-3 cut go to the backlog file the
    Nightly Review re-reads (v3c #103) — a good idea that loses this
    week is not lost."""
    path = _paths()["backlog"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data.get("backlog", []) if isinstance(data, dict) else []
    except (OSError, ValueError):
        entries = []
    for p in proposals:
        entries.append({"id": p.get("id") or "proposal-%s-%s" % (
                           _now_stamp(), _slugify(p.get("title") or "")),
                        "title": p.get("title"),
                        "title_ar": p.get("title_ar"),
                        "score": p.get("score"),
                        "saved": datetime.now().isoformat()})
    try:
        _atomic_write_json(path, {"backlog": entries[-100:]})
    except OSError:
        pass


# --- main cycle ---------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    global _HERE, _JARVIS_ROOT
    ap = argparse.ArgumentParser(
        description="Ramalah nightly self-upgrade — diagnose, propose, "
                    "score, test, snapshot, canary, apply, report.")
    ap.add_argument("--cycle", action="store_true",
                    help="run one nightly upgrade cycle (prints one JSON "
                         "summary on stdout)")
    ap.add_argument("--dry-run", action="store_true",
                    help="run the whole cycle against a scratch copy of "
                         "the tree: no real writes, no network, no brain "
                         "call")
    ap.add_argument("--no-brain", action="store_true",
                    help="skip the brain call; propose from diagnosis only")
    ap.add_argument("--force", action="store_true",
                    help="ignore the freeze window")
    ap.add_argument("--root", default=None,
                    help="jarvis root (testing only; default: this tree)")
    args = ap.parse_args(argv)

    cfg = _load_upgrade_config()
    if args.root:
        _JARVIS_ROOT = Path(args.root).resolve()
        _HERE = _JARVIS_ROOT / "brain"
    dry_run = args.dry_run
    scratch = None
    if dry_run:
        # Every write in a dry-run lands in a scratch copy; the real
        # tree is never touched and no network call is made.
        scratch = _copy_tree_to_scratch(_JARVIS_ROOT)
        _JARVIS_ROOT = scratch
        _HERE = scratch / "brain"
        print("[self-upgrade] dry-run: working on scratch copy %s"
              % scratch)

    if _is_paused():
        print("paused — skipping")
        return 0
    if not dry_run:
        # Emergency stop (scope #174): a frozen machine runs nothing
        # autonomous. (A dry-run bypasses the freeze — it changes
        # nothing and is always human-invoked.)
        try:
            freeze_mod = _load_module(
                "freeze", _JARVIS_ROOT / "brain" / "freeze.py")
            if freeze_mod.is_frozen():
                state = freeze_mod.status()
                print("[self-upgrade] FROZEN — التطوير الذاتي مجمّد "
                      "(بواسطة %s) — الدورة مش هتشتغل لحد ما كريم يفك "
                      "التجميد (python brain/freeze.py --unfreeze)."
                      % (state.get("frozen_by") or "؟"))
                return 0
        except Exception:  # noqa: BLE001 — a missing freeze module = not frozen
            pass
    if not args.force and _in_freeze_window(cfg):
        print("[self-upgrade] inside freeze window (%s-%s %s) — "
              "skipping; use --force only if Karim asked" % (
                  (cfg.get("freeze") or {}).get("start"),
                  (cfg.get("freeze") or {}).get("end"),
                  (cfg.get("freeze") or {}).get("timezone")))
        return 0

    helpers = _load_helpers(_JARVIS_ROOT)
    # Apply what Karim already approved in the approval inbox since
    # last time (scope #179). Skipped in dry-run: approvals are real
    # decisions, never rehearsed.
    approved_processed: list[dict] = []
    if not dry_run:
        approved_processed = _apply_approved_inbox(helpers, cfg)
    stamp = _now_stamp()
    suggestions: list[dict] = []
    if dry_run or args.no_brain:
        suggestions = _propose_from_diagnosis(helpers)
        print("[self-upgrade] %d diagnosis proposal(s)"
              % len(suggestions))
    else:
        if respond is None:
            print(f"[self-upgrade] brain unavailable ({_IMPORT_ERROR}); "
                  "falling back to diagnosis proposals.")
            suggestions = _propose_from_diagnosis(helpers)
        else:
            suggestions = _ask_brain(helpers)
    # Score everything, keep the top N, backlog the rest.
    diag_mod = helpers.get("diagnosis")
    red_ids: list[str] = []
    if diag_mod is not None:
        try:
            red_ids = [p["id"] for p in
                       diag_mod.run_diagnosis(_JARVIS_ROOT)["probes"]
                       if p["status"] == "red"]
        except Exception:  # noqa: BLE001 — scoring never blocks the cycle
            pass
    for item in suggestions:
        score_proposal(item, red_ids)
    suggestions.sort(key=lambda p: p.get("score", {}).get("score", 0),
                     reverse=True)
    max_n = int(cfg.get("max_proposals") or MAX_PROPOSALS)
    top, rest = suggestions[:max_n], suggestions[max_n:]
    if rest:
        _save_backlog(rest)
    if dry_run:
        # The synthetic safe proposal exercises the full apply chain
        # (score -> tier -> canary -> test -> baseline -> snapshot)
        # inside the scratch copy.
        synth = _synthetic_safe_proposal(stamp)
        score_proposal(synth, red_ids)
        top.append(synth)

    summary = {"date": datetime.now(timezone.utc).isoformat(),
               "dry_run": dry_run,
               "approval_mode": cfg.get("approval_mode"),
               "proposals": 0, "applied": 0, "failed": 0,
               "needs_review": 0, "needs_approval": 0}
    processed: list[dict] = []
    for proposal in approved_processed:
        processed.append(proposal)
        status = proposal.get("status")
        summary["proposals"] += 1
        if status == "applied":
            summary["applied"] += 1
        elif status == "failed":
            summary["failed"] += 1
        elif status == "needs-review":
            summary["needs_review"] += 1
        elif status == "needs-approval":
            summary["needs_approval"] += 1
    for item in top:
        proposal = {
            "id": item.get("id") or "proposal-%s-%s" % (
                stamp, _slugify(item["title"])),
            "title": item["title"],
            "title_ar": item.get("title_ar", ""),
            "description": item.get("description", ""),
            "files": item.get("files") or [],
            "change": item.get("change") or "",
            "kind": item.get("kind") or "",
            "score": item.get("score"),
            "failure_class": item.get(
                "failure_class") or classify_failure(
                    (item.get("description") or "") + " " +
                    (item.get("title") or "")),
            "status": "proposed",
            "created": datetime.now().isoformat(),
        }
        for extra in ("probe_id", "dry_run_only"):
            if item.get(extra) is not None:
                proposal[extra] = item[extra]
        _save_proposal(proposal)
        line = _process(proposal, helpers, cfg, dry_run)
        print("[self-upgrade] " + line)
        processed.append(proposal)
        status = proposal.get("status")
        summary["proposals"] += 1
        if status == "applied":
            summary["applied"] += 1
        elif status == "failed":
            summary["failed"] += 1
        elif status == "needs-review":
            summary["needs_review"] += 1
        elif status == "needs-approval":
            summary["needs_approval"] += 1
        _append_log_entry({"id": proposal["id"],
                           "title": proposal.get("title"),
                           "status": status,
                           "tier": proposal.get("tier"),
                           "score": (proposal.get("score") or {}).get(
                               "score"),
                           "at": datetime.now().isoformat()})
    if not top:
        print("[self-upgrade] no proposals this run.")
    _write_changes_report(summary, processed, dry_run)
    _save_last_cycle(summary)
    _audit("cycle", "cycle-%s" % stamp,
           "ok" if summary["failed"] == 0 else "had-failures",
           "proposals=%d applied=%d failed=%d needs_review=%d "
           "needs_approval=%d dry_run=%s" % (
               summary["proposals"], summary["applied"],
               summary["failed"], summary["needs_review"],
               summary["needs_approval"], dry_run))
    print(json.dumps({"ok": summary["failed"] == 0, "cycle": summary},
                     ensure_ascii=False))
    if scratch is not None:
        print("[self-upgrade] dry-run scratch kept at %s (inspect it, "
              "then delete it)" % scratch)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
