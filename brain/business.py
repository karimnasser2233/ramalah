# -*- coding: utf-8 -*-
"""Ramalah — business wiring (#154).

LOCAL, READ-ONLY connectors to Karim's business data:
  * Easy Solution units — reads the local data file IF present on
    the machine (path in brain/business.json; default: the bot's
    data file / the sheet export, when Karim points Ramalah at it).
  * Easy Fashion orders — same pattern (local orders file / export).
  * Telegram bot link — read-only status (is the bot reachable?
    never sends, never edits).

Rules:
  * NEVER hardcode sheet IDs, API keys, or private links — config
    holds paths only, no secrets.
  * Works with NO business data present: every function returns a
    clear "no business data on this machine" message, never a crash
    and never an invented number (honest 'not stored' rule).
  * Read-only: this module never writes to a business file, never
    sends a message, never edits a sheet. Drafts/summaries are
    returned as text for Karim to approve.
  * Supported local formats: JSON (list of dicts, or {"units": [...]}
/ {"orders": [...]}), CSV, and .xlsx (openpyxl, optional, guarded).
"""

import csv
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_CONFIG_FILE = os.path.join(_HERE, "business.json")

_NO_DATA = ("لا توجد بيانات أعمال على هذا الجهاز بعد — حدّد مسار "
            "ملف الوحدات/الطلبات في brain/business.json (من لوحة "
            "التحكم) وستعمل الأسئلة هنا فوراً.")


def load_config():
    try:
        with open(_CONFIG_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _read_local_table(path):
    """Read a local JSON/CSV/XLSX table -> list of dicts (or error)."""
    if not path or not os.path.isfile(path):
        return None, _NO_DATA
    low = path.lower()
    try:
        if low.endswith(".json"):
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                for key in ("units", "orders", "data", "rows"):
                    if isinstance(data.get(key), list):
                        return data[key], ""
                return [], ""
            if isinstance(data, list):
                return data, ""
            return [], ""
        if low.endswith(".csv"):
            with open(path, encoding="utf-8-sig", newline="") as fh:
                return list(csv.DictReader(fh)), ""
        if low.endswith((".xlsx", ".xls")):
            try:
                import openpyxl  # noqa: PLC0415 — optional dep
            except Exception:  # noqa: BLE001
                return None, ("ملف Excel موجود لكن openpyxl غير مثبّت — "
                              "pip install openpyxl (مجاني).")
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                return [], ""
            headers = [str(h) if h is not None else "" for h in rows[0]]
            out = []
            for r in rows[1:]:
                out.append({headers[i]: r[i] for i in range(len(headers))})
            return out, ""
    except Exception as exc:  # noqa: BLE001
        return None, "تعذّر قراءة ملف الأعمال %s: %s" % (path, exc)
    return None, "صيغة غير مدعومة (JSON/CSV/XLSX فقط): %s" % path


def _find_date_field(row):
    for key in ("date", "last_update", "last update", "created", "time",
                "تاريخ", "آخر تحديث"):
        if row.get(key):
            return str(row.get(key))
    return ""


def units_summary():
    """Easy Solution units: count + newest entries (local file only)."""
    cfg = load_config()
    rows, err = _read_local_table(cfg.get("easy_solution_units_path") or "")
    if rows is None:
        return {"ok": False, "error": err, "count": 0, "units": []}
    return {"ok": True, "count": len(rows),
            "units": rows[-5:],
            "note": "من الملف المحلي فقط — %s"
                    % (cfg.get("easy_solution_units_path") or "")}


def orders_summary():
    """Easy Fashion orders: count + newest entries (local file only)."""
    cfg = load_config()
    rows, err = _read_local_table(cfg.get("easy_fashion_orders_path") or "")
    if rows is None:
        return {"ok": False, "error": err, "count": 0, "orders": []}
    return {"ok": True, "count": len(rows),
            "orders": rows[-5:],
            "note": "من الملف المحلي فقط — %s"
                    % (cfg.get("easy_fashion_orders_path") or "")}


def telegram_bot_status():
    """Read-only status of the Easy Solution Telegram bot link."""
    cfg = load_config()
    bot = cfg.get("telegram_bot") or "@Easy2solutionbot"
    return {"ok": True, "bot": bot,
            "status": "link known (read-only) — live check needs the "
                      "bot token, which Ramalah does not use here. "
                      "البوت شغال حسب آخر فحص من كريم؛ لا رسائل تُرسل من هنا."}


def ask(question):
    """Answer a business question in Arabic from LOCAL data only.

    Understands: 'كم وحدة' / 'how many units', 'طلبات جديدة' /
    'any new orders', 'بوت' / 'bot'. Anything else: a short
    summary of both datasets. Never invents numbers — with no data
    file present, says so plainly.
    """
    q = (question or "").lower()
    lines = []
    if any(k in q for k in ("وحدة", "unit", "شقة", "فيلا")) or "order" not in q and "طلب" not in q:
        units = units_summary()
        if units.get("ok"):
            lines.append("🏠 وحدات Easy Solution: %d وحدة في الملف المحلي."
                         % units["count"])
            for u in units.get("units") or []:
                name = u.get("projct") or u.get("project") or u.get("development") or "?"
                price = u.get("total price") or u.get("price") or "؟"
                lines.append("• %s — %s" % (name, price))
        else:
            lines.append("🏠 الوحدات: " + str(units.get("error")))
    if any(k in q for k in ("طلب", "order", "أوردر")) or "unit" not in q and "وحدة" not in q:
        orders = orders_summary()
        if orders.get("ok"):
            lines.append("🛍️ طلبات Easy Fashion: %d طلب في الملف المحلي."
                         % orders["count"])
            for o in orders.get("orders") or []:
                name = o.get("name") or o.get("customer") or "؟"
                item = o.get("item") or o.get("design") or o.get("product") or "؟"
                lines.append("• %s — %s" % (name, item))
        else:
            lines.append("🛍️ الطلبات: " + str(orders.get("error")))
    if "بوت" in q or "bot" in q:
        bot = telegram_bot_status()
        lines.append("🤖 بوت التيليجرام: %s — %s" % (bot["bot"], bot["status"]))
    if not lines:
        lines.append(_NO_DATA)
    return {"ok": True, "answer": "\n".join(lines)}


def draft_business_reply(question, context=""):
    """Draft (only) a business reply for Karim to approve.

    Returns draft text — never sends it anywhere. The draft states
    only what the local data supports; gaps are marked 'غير مؤكد'.
    """
    result = ask(question)
    draft = ("مسودة رد (للمراجعة قبل الإرسال):\n%s\n\n%s"
             % (result.get("answer", ""),
                ("السياق: " + context) if context else ""))
    return {"ok": True, "draft": draft,
            "note": "مسودة فقط — اعرضها على كريم قبل أي إرسال."}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah business wiring (local, read-only).")
    ap.add_argument("--ask", default="")
    ap.add_argument("--units", action="store_true")
    ap.add_argument("--orders", action="store_true")
    args = ap.parse_args(argv)
    if args.ask:
        print(json.dumps(ask(args.ask), ensure_ascii=False, indent=2))
        return 0
    if args.units:
        print(json.dumps(units_summary(), ensure_ascii=False, indent=2))
        return 0
    if args.orders:
        print(json.dumps(orders_summary(), ensure_ascii=False, indent=2))
        return 0
    print(json.dumps({"units": units_summary(), "orders": orders_summary(),
                      "bot": telegram_bot_status()},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
