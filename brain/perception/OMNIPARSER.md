# OmniParser — optional perception module (GitHub Top 10 #166)

Microsoft Research's screen parser: screenshot → YOLO icon/widget
detection + OCR text + icon captions → annotated image with numbered
boxes + JSON element list. The brain picks an element ID and the click
lands on the box centre. This is the concrete implementation of v3b #1
("see first, click second") and #2 (element map).

## License flag — read this first

- The OmniParser repo (https://github.com/microsoft/OmniParser) is
  licensed **CC-BY-4.0**.
- Its icon-detection (YOLO) component is **reported as AGPL** in
  third-party research.
- **Therefore Ramalah ships OmniParser as an OPTIONAL, user-installed
  module, NOT bundled code.** No OmniParser code is vendored in this
  repo and none ships in the EXE/zip. Verify per-component licensing
  before bundling anything.

## What Ramalah ships

- `brain/perception/omniparser.py` — the adapter only. It *calls* an
  OmniParser install if one exists, and returns a clean
  "not installed" result when it does not. Nothing in Ramalah depends
  on it being present.
- `brain/perception/install_omniparser.py` — opt-in installer. It asks
  first and does nothing unless Karim answers yes.
- `control/perception.py` — the element-map chain: **UIA first**
  (structured, exact), then **OmniParser vision** (when installed),
  then **OCR**, then a stub. Vision is the fallback, not the default.

## Opt-in install (Karim's laptop, his choice)

1. Run `python brain/perception/install_omniparser.py` and answer yes.
2. It clones https://github.com/microsoft/OmniParser into
   `brain/perception/vendor/` (NOT into the shipped zip) and installs
   its requirements (torch + weights download, several GB).
3. Needs ~6 GB VRAM for comfortable inference; CPU fallback exists
   but is slow. On a machine without a GPU, keep using UIA + OCR —
   OmniParser is not worth the wait there.

## How the brain uses it

1. `perceive_screen` takes a screenshot.
2. `omniparser.parse_screenshot(path)` returns elements with ids.
3. The brain picks an element **id** (never coordinates).
4. `omniparser.click_target(elements, id)` gives the box centre.
5. `control/human_input.click_at(x, y)` performs the human click.

## Status check

`python brain/perception/omniparser.py` prints availability + the
license note. `python brain/perception/omniparser.py shot.png`
parses one screenshot when installed.
