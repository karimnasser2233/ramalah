"""install_omniparser.py — OPT-IN OmniParser installer (GitHub #166).

Prompts first and does NOTHING unless Karim answers yes. Clones the
Microsoft OmniParser repo into brain/perception/vendor/ (outside the
shipped zip) and installs its requirements. No code is vendored in
this repo and nothing is bundled in the EXE.

License flag: OmniParser repo is CC-BY-4.0, but its YOLO
icon-detection component is reported AGPL — verify per-component
licensing before bundling anything. This installer only puts it on
Karim's own machine, by his choice.

Usage (Windows laptop, in the project venv):
    python brain\\perception\\install_omniparser.py
    python brain/perception/install_omniparser.py --yes   # non-interactive
"""

from __future__ import annotations

import os
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_VENDOR_DIR = os.path.join(_HERE, "vendor")
_REPO = "https://github.com/microsoft/OmniParser"


def _ask_yes():
    if "--yes" in sys.argv or "-y" in sys.argv:
        return True
    print("OmniParser is an OPTIONAL perception module (Microsoft).")
    print("License flag: repo CC-BY-4.0, but the YOLO icon-detection")
    print("component is reported AGPL — verify before bundling anything.")
    print("It needs several GB (torch + model weights) and ~6 GB VRAM")
    print("for comfortable inference; CPU works but is slow.")
    try:
        answer = input("Install OmniParser on THIS machine? [y/N]: ")
    except (EOFError, KeyboardInterrupt):
        return False
    return answer.strip().lower() in ("y", "yes")


def _run(cmd, cwd=None):
    print("+ " + " ".join(cmd))
    proc = subprocess.run(cmd, cwd=cwd)
    return proc.returncode == 0


def main():
    if not _ask_yes():
        print("Cancelled — OmniParser not installed. Ramalah keeps using "
              "UIA + OCR perception (nothing depends on OmniParser).")
        return 0
    os.makedirs(_VENDOR_DIR, exist_ok=True)
    repo_dir = os.path.join(_VENDOR_DIR, "OmniParser")
    if os.path.isdir(os.path.join(repo_dir, ".git")):
        print("OmniParser repo already present — pulling latest.")
        if not _run(["git", "pull"], cwd=repo_dir):
            print("git pull failed — keeping the existing checkout.")
            return 1
    else:
        if not _run(["git", "clone", _REPO, repo_dir]):
            print("git clone failed — is git installed?")
            return 1
    req = os.path.join(repo_dir, "requirements.txt")
    if os.path.isfile(req):
        if not _run([sys.executable, "-m", "pip", "install", "-r", req]):
            print("pip install failed — see the output above.")
            return 1
    print("OmniParser installed into %s" % repo_dir)
    print("Next: download the model weights as described in the repo "
          "README, then run: python brain/perception/omniparser.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
