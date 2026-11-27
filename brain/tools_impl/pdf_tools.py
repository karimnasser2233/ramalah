# -*- coding: utf-8 -*-
"""pdf_tools tool — wrapper around brain/office_tools.py."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_BRAIN = os.path.normpath(os.path.join(_HERE, ".."))
for _p in (_BRAIN,):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run(args, ctx=None):
    args = args or {}
    op = (args.get("operation") or "").lower()
    try:
        import office_tools
        if op == "merge":
            result = office_tools.pdf_merge(args.get("paths") or [],
                                            args.get("out_path", ""))
        elif op == "split":
            result = office_tools.pdf_split(args.get("path", ""),
                                            args.get("out_dir", ""))
        elif op == "extract":
            result = office_tools.pdf_extract_text(args.get("path", ""))
        elif op == "info":
            result = office_tools.pdf_info(args.get("path", ""))
        elif op == "make":
            result = office_tools.pdf_make_text_pdf(
                args.get("out_path", ""), title=args.get("title", ""),
                lines=args.get("lines"))
        else:
            return {"ok": False, "result": None,
                    "error": "unknown pdf operation: %s (merge/split/extract/info/make)" % op}
    except Exception as exc:
        return {"ok": False, "result": None, "error": "pdf_tools failed: %s" % exc}
    if not result.get("ok"):
        return {"ok": False, "result": None, "error": result.get("error")}
    return {"ok": True, "result": result, "error": None}
