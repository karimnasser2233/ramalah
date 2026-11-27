# -*- coding: utf-8 -*-
"""Ramalah — content pipeline under Mo'men (Altair #13 / v3 plan).

Chief of Staff -> brief -> Editor-in-Chief (ship / revise / kill)
-> specialists. Drafts are held until Karim approves — nothing is
published from here, ever.

Stages:
  1. BRIEF — Chief of Staff (Ramalah) writes the brief: topic,
     audience, angle, constraints (teaser-only? no prices? which
     brand voice?).
  2. DRAFT — a specialist agent drafts (Mo'men for content; Sherif
     for research-backed pieces). Drafts are plain text/markdown.
  3. EDIT — Editor-in-Chief verdict: SHIP (ready for Karim),
     REVISE (with notes), or KILL (drop it, with a reason).
  4. APPROVAL — Karim approves the SHIP draft on Telegram. Only
     then may any other component publish it.

All state lives in brain/content_pipeline.json (append-only queue).
The pipeline never calls the network and never publishes; the
brain (or Mo'men via delegate_to) supplies the draft text. When no
brain_respond is given, stages 1-2 use templates, stage 3 uses
keyword checks — the pipeline still works offline.
"""

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUEUE_FILE = os.path.join(_HERE, "content_pipeline.json")

VERDICTS = ("SHIP", "REVISE", "KILL")


def _load():
    try:
        with open(_QUEUE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {"items": []}
    except (OSError, ValueError):
        return {"items": []}


def _save(data):
    tmp = _QUEUE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, _QUEUE_FILE)


def _now_iso():
    from datetime import datetime
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Africa/Cairo")).isoformat(timespec="seconds")
    except Exception:  # noqa: BLE001
        return datetime.now().isoformat(timespec="seconds")


def create_brief(topic, audience="", angle="", constraints=None,
                 brand=""):
    """Stage 1 — Chief of Staff brief. Returns the pipeline item."""
    data = _load()
    items = data.setdefault("items", [])
    item = {
        "id": len(items) + 1,
        "created": _now_iso(),
        "topic": topic,
        "audience": audience,
        "angle": angle,
        "brand": brand,
        "constraints": constraints or ["teaser-only unless Karim says otherwise",
                                       "no prices in public posts",
                                       "sizes by weight only, never M/L"],
        "stage": "BRIEF",
        "draft": "",
        "draft_by": "",
        "verdict": "",
        "editor_notes": "",
        "approved_by": "",
        "status": "open",
    }
    items.append(item)
    _save(data)
    return item


def submit_draft(item_id, draft_text, by="Mo'men"):
    """Stage 2 — specialist submits a draft. Moves item to EDIT."""
    data = _load()
    for item in data.get("items") or []:
        if item.get("id") == int(item_id):
            item["draft"] = draft_text
            item["draft_by"] = by
            item["stage"] = "EDIT"
            _save(data)
            return {"ok": True, "item": item}
    return {"ok": False, "error": "item %s not found" % item_id}


def edit_verdict(item_id, verdict, notes="", brain_respond=None):
    """Stage 3 — Editor-in-Chief: SHIP / REVISE / KILL.

    Keyword gate (offline): a draft that mentions a price or an M/L
    size when the constraints forbid it can never be SHIP — it is
    forced to REVISE with a note. The brain, when supplied, may
    add notes but may NOT override the keyword gate.
    """
    verdict = (verdict or "").upper()
    if verdict not in VERDICTS:
        return {"ok": False, "error": "verdict must be SHIP, REVISE or KILL"}
    data = _load()
    for item in data.get("items") or []:
        if item.get("id") == int(item_id):
            draft = item.get("draft") or ""
            constraints = " ".join(item.get("constraints") or [])
            forced = ""
            if verdict == "SHIP":
                import re
                if "no prices" in constraints and re.search(
                        r"\d[\d,]*\s*(جنيه|EGP|LE|£)", draft):
                    forced = "price found in a teaser-only draft"
                if "never M/L" in constraints and re.search(
                        r"\b[MLX]{1,2}\b", draft):
                    forced = (forced + "; " if forced else "") + \
                        "M/L size found (sizes must be by weight)"
                if forced:
                    verdict = "REVISE"
                    notes = (notes + " | GATE: " if notes else "GATE: ") + forced
            if brain_respond is not None and verdict == "SHIP":
                try:
                    review = brain_respond(
                        "Review this draft for the brand voice and flag "
                        "any problem in one line (or 'OK'):\n" + draft, {})
                    if "OK" not in str(review)[:200]:
                        notes = (notes + " | BRAIN: " if notes else "BRAIN: ") + str(review)[:200]
                except Exception:  # noqa: BLE001
                    pass
            item["verdict"] = verdict
            item["editor_notes"] = notes
            item["stage"] = {"SHIP": "APPROVAL", "REVISE": "DRAFT",
                             "KILL": "CLOSED"}[verdict]
            if verdict == "KILL":
                item["status"] = "killed"
            _save(data)
            return {"ok": True, "item": item}
    return {"ok": False, "error": "item %s not found" % item_id}


def approve(item_id, approver="Karim"):
    """Stage 4 — Karim approves a SHIP draft. Publishing is a
    separate, later step owned by the channel that publishes it."""
    data = _load()
    for item in data.get("items") or []:
        if item.get("id") == int(item_id):
            if item.get("verdict") != "SHIP":
                return {"ok": False,
                        "error": "item %s verdict is '%s', not SHIP — "
                                 "the editor must pass it first."
                                 % (item_id, item.get("verdict"))}
            item["approved_by"] = approver
            item["status"] = "approved"
            item["stage"] = "READY"
            _save(data)
            return {"ok": True, "item": item}
    return {"ok": False, "error": "item %s not found" % item_id}


def list_items(status=""):
    """Pipeline items, optionally filtered by status."""
    items = _load().get("items") or []
    if status:
        items = [i for i in items if i.get("status") == status]
    return items


def pending_approval():
    """SHIP drafts waiting for Karim's yes."""
    return [i for i in list_items()
            if i.get("verdict") == "SHIP" and i.get("status") == "open"]


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah content pipeline (Mo'men).")
    ap.add_argument("--brief", default="")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--pending", action="store_true")
    args = ap.parse_args(argv)
    if args.brief:
        print(json.dumps(create_brief(args.brief), ensure_ascii=False, indent=2))
        return 0
    if args.pending:
        print(json.dumps({"pending": pending_approval()}, ensure_ascii=False, indent=2))
        return 0
    if args.list:
        print(json.dumps({"items": list_items()}, ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
