"""omniparser.py — OPTIONAL OmniParser adapter (GitHub Top 10 #166).

The concrete implementation of v3b #1 ("see first, click second") and
#2 (element map): screenshot -> annotated image with numbered boxes +
JSON element list. The brain picks an element ID and the click lands
on the box centre — it never guesses coordinates.

LICENSE FLAG — READ BEFORE INSTALLING
--------------------------------------
The OmniParser repo (microsoft/OmniParser) is licensed CC-BY-4.0, but
its icon-detection (YOLO) component is reported as AGPL in third-party
research. Ramalah therefore ships OmniParser as an OPTIONAL, USER-INSTALLED
module, NOT bundled code:
* NO OmniParser code is vendored in this repo.
* NO OmniParser code ships in the EXE/zip.
* The adapter below only *calls* an OmniParser install if Karim opts
  in (see install_omniparser.py) and degrades gracefully to
  "not installed" when the dependencies are absent.
* Verify per-component licensing before bundling anything.

When OmniParser is absent, perception falls back to UIA -> OCR ->
stub (see control/perception.py). Nothing in Ramalah depends on this
module being present.

Requirements when opted in (Windows): Python 3.10+, torch, the
OmniParser repo + its weights (~6 GB VRAM for comfortable inference;
CPU fallback exists but is slow). See OMNIPARSER.md.
"""

from __future__ import annotations

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))

# OmniParser's own import name when installed from its repo.
_OMNIPARSER_IMPORTS = ("omniparser", "util.omniparser", "OmniParser")


def is_available():
    """True when an OmniParser install is importable on this machine.

    Checks the known import names plus torch. Never raises; a missing
    install is a normal, expected state (optional module).
    Returns (available, detail).
    """
    try:
        import torch  # type: ignore
    except Exception:  # noqa: BLE001
        return False, "torch is not installed"
    for name in _OMNIPARSER_IMPORTS:
        try:
            __import__(name)
            return True, "OmniParser importable as %r" % name
        except Exception:  # noqa: BLE001
            continue
    return False, ("OmniParser is not installed (optional module — see "
                   "brain/perception/OMNIPARSER.md)")


def _load_parser():
    """Import the installed OmniParser entry point, or raise ImportError
    with the opt-in instructions."""
    available, detail = is_available()
    if not available:
        raise ImportError(detail)
    # The upstream repo exposes `omniparser` with a get_yolo_model /
    # get_caption_model / get_ocr helpers; the exact API differs by
    # version, so resolve lazily and fail loudly with the version note.
    for name in _OMNIPARSER_IMPORTS:
        try:
            return __import__(name, fromlist=["*"])
        except Exception:  # noqa: BLE001
            continue
    raise ImportError("OmniParser importable check passed but the "
                      "module could not be loaded")


def parse_screenshot(image_path, annotated_path=None, box_threshold=0.05,
                     iou_threshold=0.1):
    """Parse a screenshot with OmniParser (when installed).

    Returns {"ok", "available", "elements", "annotated_path", "error"}.
    elements: [{id, text, role, bbox:[x0,y0,x1,y1], center:[x,y],
    source:"omniparser"}] — ids are stable within one parse; the brain
    picks an id and clicks its centre (see click_target()).

    When OmniParser is NOT installed: {"ok": False, "available": False,
    "elements": [], ...} — never a crash, never a fake element list.
    """
    if not image_path or not os.path.exists(image_path):
        return {"ok": False, "available": False, "elements": [],
                "annotated_path": None,
                "error": "no screenshot file: %s" % image_path}
    available, detail = is_available()
    if not available:
        return {"ok": False, "available": False, "elements": [],
                "annotated_path": None, "error": detail}
    try:
        module = _load_parser()
        # Upstream API (v0.x): util.omniparser.Omniparser(config) with
        # .detect(image) -> (annotated_image, parsed_content_list).
        # Guard every attribute: versions drift, and a missing method
        # must degrade to "not usable", not a traceback.
        parser_cls = getattr(module, "Omniparser", None)
        if parser_cls is None:
            return {"ok": False, "available": True, "elements": [],
                    "annotated_path": None,
                    "error": "installed OmniParser has no Omniparser "
                             "class — version mismatch; see OMNIPARSER.md"}
        config = {"som_model": {"model_path": "weights/icon_detect/model.pt"},
                  "caption_model": {"model_name": "florence2"},
                  "ocr": {"engine": "paddleocr"}}
        parser = parser_cls(config)
        annotated, parsed = parser.detect(image_path)  # type: ignore
        elements = []
        for i, item in enumerate(parsed or []):
            bbox = item.get("bbox") or item.get("coordinates") or []
            if len(bbox) < 4:
                continue
            x0, y0, x1, y1 = [int(v) for v in bbox[:4]]
            elements.append({
                "id": i,
                "text": (item.get("content") or item.get("text") or ""),
                "role": item.get("type") or "element",
                "bbox": [x0, y0, x1, y1],
                "center": [(x0 + x1) // 2, (y0 + y1) // 2],
                "source": "omniparser",
            })
        out_path = annotated_path
        if out_path and annotated is not None:
            try:
                annotated.save(out_path)
            except Exception:  # noqa: BLE001
                out_path = None
        return {"ok": True, "available": True, "elements": elements,
                "annotated_path": out_path, "error": None}
    except Exception as exc:  # noqa: BLE001 — any OmniParser failure
        return {"ok": False, "available": True, "elements": [],
                "annotated_path": None,
                "error": "OmniParser failed: %s" % exc}


def annotate_screenshot(image_path, elements, out_path):
    """Draw numbered boxes for an element list onto a copy of the
    screenshot (Pillow). Works WITHOUT OmniParser — used to visualise
    any element source (UIA, OCR, OmniParser) the same way.

    Returns {"ok", "path"} or {"ok": False, "error"}.
    """
    try:
        from PIL import Image, ImageDraw  # type: ignore
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Pillow not available: %s" % exc}
    if not image_path or not os.path.exists(image_path):
        return {"ok": False, "error": "no screenshot file: %s" % image_path}
    try:
        img = Image.open(image_path).convert("RGB")
        draw = ImageDraw.Draw(img)
        for el in elements or []:
            bbox = el.get("bbox") or []
            if len(bbox) < 4:
                continue
            x0, y0, x1, y1 = [int(v) for v in bbox[:4]]
            draw.rectangle([x0, y0, x1, y1], outline=(255, 80, 80),
                           width=2)
            label = str(el.get("id", "?"))
            draw.rectangle([x0, max(0, y0 - 16), x0 + 8 + 8 * len(label),
                            y0], fill=(255, 80, 80))
            draw.text((x0 + 2, max(0, y0 - 15)), label,
                      fill=(255, 255, 255))
        img.save(out_path, "PNG")
        return {"ok": True, "path": out_path}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "annotation failed: %s" % exc}


def click_target(elements, element_id):
    """The brain picks an element ID; the click lands on the box centre.

    Returns {"ok", "x", "y", "element"} or {"ok": False, "error"}.
    The caller (control loop / human_input) performs the actual click.
    """
    for el in elements or []:
        if str(el.get("id")) == str(element_id):
            centre = el.get("center")
            if centre and len(centre) >= 2:
                return {"ok": True, "x": int(centre[0]),
                        "y": int(centre[1]), "element": el}
            bbox = el.get("bbox") or []
            if len(bbox) >= 4:
                return {"ok": True,
                        "x": (int(bbox[0]) + int(bbox[2])) // 2,
                        "y": (int(bbox[1]) + int(bbox[3])) // 2,
                        "element": el}
            return {"ok": False,
                    "error": "element %s has no position" % element_id}
    return {"ok": False, "error": "no element with id %s" % element_id}


def status():
    """One-line status for the dashboard / doctor checks."""
    available, detail = is_available()
    return {"available": available, "detail": detail,
            "optional": True, "bundled": False,
            "license_note": "CC-BY-4.0 repo; YOLO icon-detection "
                            "component reported AGPL — optional "
                            "user-installed only, never bundled."}


if __name__ == "__main__":
    print(json.dumps(status(), ensure_ascii=False, indent=2))
    if len(sys.argv) > 1:
        result = parse_screenshot(sys.argv[1])
        print(json.dumps(result, ensure_ascii=False, indent=2,
                         default=str))
