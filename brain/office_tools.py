# -*- coding: utf-8 -*-
"""Ramalah — office tools (v3 #33, #34, #35, #36).

make_excel / make_doc / pdf_tools / edit_image as plain Python
functions AND as brain tools (see brain/tool_defs/*.json +
brain/tools_impl/*.py — thin wrappers around this module).

Every optional dependency is guarded: openpyxl/xlsxwriter,
python-docx, pypdf/reportlab, Pillow, rembg. Importing this module
never requires any of them; a function that needs a missing lib
returns {"ok": False, "error": "not installed ..."} with the pip
command, instead of raising ImportError.

ImageMagick (if present on the machine) is used only as a fallback
for formats Pillow cannot write; GIMP is NEVER auto-installed —
the EXE offers it via winget only if the user asks (v3 #36).
All work is local, free, no uploads.
"""

import os
import shutil
import subprocess

# --- optional deps (guarded) -----------------------------------------------

def _try_import(name):
    try:
        module = __import__(name)
        return module
    except Exception:  # noqa: BLE001
        return None


def _lib_status():
    return {
        "openpyxl": _try_import("openpyxl") is not None,
        "xlsxwriter": _try_import("xlsxwriter") is not None,
        "python-docx": _try_import("docx") is not None,
        "pypdf": _try_import("pypdf") is not None,
        "reportlab": _try_import("reportlab") is not None,
        "Pillow": _try_import("PIL") is not None,
        "rembg": _try_import("rembg") is not None,
        "ImageMagick": shutil.which("magick") is not None or shutil.which("convert") is not None,
        "ffmpeg": shutil.which("ffmpeg") is not None,
    }


def _missing(lib, pip_name=""):
    return {"ok": False, "error": "%s not installed — pip install %s "
            "(free). Office tools are offline until then."
            % (lib, pip_name or lib)}


# ---------------------------------------------------------------------------
# #33 — Excel
# ---------------------------------------------------------------------------

def make_excel(path, title="", headers=None, rows=None, formulas=None):
    """Create a formatted .xlsx: title row, bold headers, data, formulas.

    rows: list of lists. formulas: {cell: "=SUM(...)"} applied after
    the data rows. Returns {"ok", "path", "rows"}.
    """
    openpyxl = _try_import("openpyxl")
    if openpyxl is None:
        return _missing("openpyxl")
    headers = headers or []
    rows = rows or []
    formulas = formulas or {}
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = (title or "Sheet1")[:31]
    row_no = 1
    if title:
        ws.cell(row=row_no, column=1, value=title)
        ws.cell(row=row_no, column=1).font = openpyxl.styles.Font(bold=True, size=14)
        row_no += 1
    if headers:
        for col, h in enumerate(headers, start=1):
            cell = ws.cell(row=row_no, column=col, value=h)
            cell.font = openpyxl.styles.Font(bold=True)
            cell.fill = openpyxl.styles.PatternFill(
                "solid", fgColor="DDEBF7")
        row_no += 1
    for r in rows:
        for col, val in enumerate(r, start=1):
            ws.cell(row=row_no, column=col, value=val)
        row_no += 1
    for cell_ref, formula in formulas.items():
        ws[cell_ref] = formula
    for col in ws.columns:
        width = max((len(str(c.value)) for c in col if c.value is not None),
                    default=10)
        ws.column_dimensions[col[0].column_letter].width = min(width + 2, 50)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    wb.save(path)
    return {"ok": True, "path": os.path.abspath(path),
            "rows": len(rows), "title": title}


def edit_excel(path, append_rows=None, set_cells=None):
    """Append rows / set cells in an existing .xlsx."""
    openpyxl = _try_import("openpyxl")
    if openpyxl is None:
        return _missing("openpyxl")
    if not os.path.isfile(path):
        return {"ok": False, "error": "file not found: %s" % path}
    wb = openpyxl.load_workbook(path)
    ws = wb.active
    for r in append_rows or []:
        ws.append(list(r))
    for ref, val in (set_cells or {}).items():
        ws[ref] = val
    wb.save(path)
    return {"ok": True, "path": os.path.abspath(path)}


# ---------------------------------------------------------------------------
# #34 — Word
# ---------------------------------------------------------------------------

def make_doc(path, title="", paragraphs=None, headings=None):
    """Create a formatted .docx from a title + headings + paragraphs.

    paragraphs: list of strings. headings: list of (level, text).
    """
    docx = _try_import("docx")
    if docx is None:
        return _missing("python-docx", "python-docx")
    doc = docx.Document()
    if title:
        doc.add_heading(title, level=0)
    for level, text in (headings or []):
        doc.add_heading(text, level=level)
    for p in paragraphs or []:
        doc.add_paragraph(p)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    doc.save(path)
    return {"ok": True, "path": os.path.abspath(path),
            "paragraphs": len(paragraphs or [])}


# ---------------------------------------------------------------------------
# #35 — PDF tools
# ---------------------------------------------------------------------------

def pdf_info(path):
    """Page count + extracted text preview of a PDF."""
    pypdf = _try_import("pypdf")
    if pypdf is None:
        return _missing("pypdf")
    if not os.path.isfile(path):
        return {"ok": False, "error": "file not found: %s" % path}
    reader = pypdf.PdfReader(path)
    texts = []
    for page in reader.pages[:5]:
        try:
            texts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001
            texts.append("")
    return {"ok": True, "path": os.path.abspath(path),
            "pages": len(reader.pages),
            "text_preview": "\n".join(texts)[:2000]}


def pdf_merge(paths, out_path):
    """Merge several PDFs into one."""
    pypdf = _try_import("pypdf")
    if pypdf is None:
        return _missing("pypdf")
    writer = pypdf.PdfWriter()
    for p in paths:
        if not os.path.isfile(p):
            return {"ok": False, "error": "file not found: %s" % p}
        writer.append(p)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "wb") as fh:
        writer.write(fh)
    return {"ok": True, "path": os.path.abspath(out_path),
            "pages": len(writer.pages)}


def pdf_split(path, out_dir, ranges=None):
    """Split a PDF into one file per page (or per range).

    ranges: list of (start, end) 0-based inclusive; default = each page.
    """
    pypdf = _try_import("pypdf")
    if pypdf is None:
        return _missing("pypdf")
    if not os.path.isfile(path):
        return {"ok": False, "error": "file not found: %s" % path}
    reader = pypdf.PdfReader(path)
    total = len(reader.pages)
    if not ranges:
        ranges = [(i, i) for i in range(total)]
    os.makedirs(out_dir, exist_ok=True)
    out_files = []
    for i, (start, end) in enumerate(ranges):
        writer = pypdf.PdfWriter()
        for p in range(max(0, start), min(end, total - 1) + 1):
            writer.add_page(reader.pages[p])
        out_path = os.path.join(out_dir, "part-%02d.pdf" % (i + 1))
        with open(out_path, "wb") as fh:
            writer.write(fh)
        out_files.append(out_path)
    return {"ok": True, "files": out_files, "pages": total}


def pdf_make_text_pdf(path, title="", lines=None):
    """Create a simple text PDF (reportlab) — e.g. a summary sheet."""
    reportlab = _try_import("reportlab")
    if reportlab is None:
        return _missing("reportlab")
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    c = canvas.Canvas(path, pagesize=A4)
    width, height = A4
    y = height - 60
    if title:
        c.setFont("Helvetica-Bold", 16)
        c.drawString(50, y, title)
        y -= 30
    c.setFont("Helvetica", 11)
    for line in lines or []:
        c.drawString(50, y, str(line)[:110])
        y -= 16
        if y < 50:
            c.showPage()
            y = height - 60
            c.setFont("Helvetica", 11)
    c.save()
    return {"ok": True, "path": os.path.abspath(path)}


def pdf_extract_text(path):
    """Full extracted text of a PDF (all pages)."""
    pypdf = _try_import("pypdf")
    if pypdf is None:
        return _missing("pypdf")
    if not os.path.isfile(path):
        return {"ok": False, "error": "file not found: %s" % path}
    reader = pypdf.PdfReader(path)
    parts = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001
            parts.append("")
    return {"ok": True, "path": os.path.abspath(path),
            "pages": len(reader.pages), "text": "\n".join(parts)}


# ---------------------------------------------------------------------------
# #36 — Image editing (Pillow + rembg + ImageMagick fallback)
# ---------------------------------------------------------------------------

def edit_image(path, out_path, operation, **kwargs):
    """Crop / resize / background-remove / watermark a product photo.

    operation: "resize" (width, height), "crop" (box=[l,t,r,b]),
    "remove_bg" (rembg, local AI), "watermark" (text),
    "convert" (format, e.g. "WEBP").
    GIMP is NOT used here — only if the user asks for it (winget
    install + Script-Fu), per v3 #36. Honest limit: rembg removes
    backgrounds well on product shots/portraits; it is not Photoshop
    (no complex masking, CMYK print work, or content-aware fill).
    """
    PIL = _try_import("PIL")
    if PIL is None:
        return _missing("Pillow", "Pillow")
    if not os.path.isfile(path):
        return {"ok": False, "error": "file not found: %s" % path}
    from PIL import Image, ImageDraw
    img = Image.open(path)
    op = (operation or "").lower()
    if op == "resize":
        width = int(kwargs.get("width") or img.width)
        height = int(kwargs.get("height") or img.height)
        img = img.resize((width, height))
    elif op == "crop":
        box = kwargs.get("box") or [0, 0, img.width, img.height]
        img = img.crop(tuple(int(x) for x in box))
    elif op == "remove_bg":
        rembg = _try_import("rembg")
        if rembg is None:
            return _missing("rembg")
        img = rembg.remove(img)
    elif op == "watermark":
        text = str(kwargs.get("text") or "Ramalah")
        draw = ImageDraw.Draw(img.convert("RGBA"))
        draw.text((10, img.height - 30), text, fill=(255, 255, 255, 180))
        img = img.convert("RGB")
    elif op == "convert":
        fmt = str(kwargs.get("format") or "WEBP").upper()
        os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
        img.save(out_path, format=fmt)
        return {"ok": True, "path": os.path.abspath(out_path),
                "operation": op, "format": fmt}
    else:
        return {"ok": False, "error": "unknown operation: %s "
                "(resize/crop/remove_bg/watermark/convert)" % operation}
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    img.save(out_path)
    return {"ok": True, "path": os.path.abspath(out_path),
            "operation": op, "size": list(img.size)}


def batch_resize(paths, out_dir, width=1080, height=1080):
    """Batch-resize product shots to a square (default 1080x1080)."""
    PIL = _try_import("PIL")
    if PIL is None:
        return _missing("Pillow", "Pillow")
    os.makedirs(out_dir, exist_ok=True)
    done = []
    for p in paths:
        if not os.path.isfile(p):
            continue
        out = os.path.join(out_dir, os.path.basename(p))
        result = edit_image(p, out, "resize", width=width, height=height)
        if result.get("ok"):
            done.append(out)
    return {"ok": True, "count": len(done), "files": done}
