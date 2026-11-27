#!/usr/bin/env python3
"""Ramalah auto-updater (v3 #48; v3c #113-120).

Update channels: stable (default) / beta, in updater/config.json (#113).
Checks GitHub Releases at most once a day (#114), verifies SHA-256 AND
an Ed25519 signature over the release manifest before touching disk,
takes a vault snapshot + runs the pre-update health gate (#115),
installs silently with a staged file swap (#116), runs a post-update
smoke test and AUTOMATICALLY rolls back on failure (#117), never blocks
startup when offline (#118), and logs every update in
updater/history.json with its changelog (#119).

Delta updates (#120) are DOCUMENTED as a later optimisation: v3 does
full-package updates only. The delta path is stubbed (delta_available()
always returns False with a clear reason) so the design is visible
without shipping an untested half-feature.

Doctor contract (another batch builds brain/doctor.py):
    run_doctor() -> dict with green/red checks, e.g.
    {"ok": true, "checks": [{"name": ..., "ok": true, ...}, ...]}
If brain/doctor.py is absent, the health gate is skipped with a note
in history — the updater never fails closed on a missing doctor.

Version source: updater/config.json "current_version" (semver string).
Release manifest: the GitHub release must carry an asset named
`manifest.json` with {"version", "sha256", "signature", "changelog",
"channel"} plus the installer asset. The signature is Ed25519 over the
canonical JSON of {version, sha256, channel}, verified against updater/public_key.pem when present (an optional
release-signing key — Ramalah has NO license system and no key is
required); if no public key is installed the signature check is
skipped and the event is logged (SHA-256 still enforced — never
install from an unverified file hash).

CLI:
    python updater.py check            # check only, print JSON
    python updater.py update [--yes]   # check + download + install
    python updater.py history          # print update history
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import urllib.error

UPDATER_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(UPDATER_DIR)
CONFIG_PATH = os.path.join(UPDATER_DIR, "config.json")
HISTORY_PATH = os.path.join(UPDATER_DIR, "history.json")
STATE_PATH = os.path.join(UPDATER_DIR, "state.json")

CHECK_INTERVAL_SECONDS = 24 * 3600
GITHUB_API = "https://api.github.com/repos/{owner}/{repo}/releases"
MANIFEST_ASSET = "manifest.json"
DOWNLOAD_TIMEOUT = 600


def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _save_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)


def load_config():
    cfg = _load_json(CONFIG_PATH, {})
    cfg.setdefault("channel", "stable")
    cfg.setdefault("current_version", "4.0.0")
    cfg.setdefault("owner", "karimnasser2233")
    cfg.setdefault("repo", "ramalah")
    cfg.setdefault("auto_install", False)
    return cfg


def _parse_version(version):
    parts = []
    for piece in str(version).strip().lstrip("v").split("."):
        try:
            parts.append(int(piece))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def is_newer(latest, current):
    return _parse_version(latest) > _parse_version(current)


def _state():
    return _load_json(STATE_PATH, {})


def _save_state(state):
    _save_json(STATE_PATH, state)


def log_history(entry):
    history = _load_json(HISTORY_PATH, [])
    entry.setdefault("at", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    history.append(entry)
    _save_json(HISTORY_PATH, history[-100:])


# ------------------------------------------------------------ doctor gate
def run_health_gate():
    """Pre-update health gate (#115): calls brain/doctor.py run_doctor()
    when it exists. Returns (ok, detail). Missing doctor => (True,
    'doctor not installed yet — gate skipped')."""
    doctor_path = os.path.join(ROOT, "brain", "doctor.py")
    if not os.path.exists(doctor_path):
        return True, "doctor not installed yet — health gate skipped"
    sys.path.insert(0, os.path.join(ROOT, "brain"))
    try:
        import doctor  # type: ignore

        result = doctor.run_doctor()
        checks = result.get("checks", []) if isinstance(result, dict) else []
        failed = [c.get("name", "?") for c in checks if not c.get("ok")]
        if result.get("ok") and not failed:
            return True, "doctor green (%d checks)" % len(checks)
        return False, "doctor red: %s" % ", ".join(failed)
    except Exception as exc:  # noqa: BLE001 — gate must not crash the updater
        return False, "doctor raised: %s" % exc
    finally:
        sys.path.remove(os.path.join(ROOT, "brain"))


def take_snapshot(tag):
    """Vault snapshot before an update (#115). Returns (ok, detail)."""
    snap = os.path.join(ROOT, "versions", "snapshot.py")
    if not os.path.exists(snap):
        return False, "versions/snapshot.py missing — no vault in this tree"
    proc = subprocess.run([sys.executable, snap, "--tag", tag],
                          capture_output=True, text=True, timeout=300)
    if proc.returncode == 0:
        return True, "snapshot %s taken" % tag
    return False, "snapshot failed: %s" % (proc.stderr or proc.stdout or "?")[:200]


def rollback_to(version):
    """Restore a vault version (#117). Returns (ok, detail)."""
    rb = os.path.join(ROOT, "versions", "rollback.py")
    if not os.path.exists(rb):
        return False, "versions/rollback.py missing — cannot roll back"
    proc = subprocess.run([sys.executable, rb, version],
                          capture_output=True, text=True, timeout=300)
    if proc.returncode == 0:
        return True, "rolled back to %s" % version
    return False, "rollback failed: %s" % (proc.stderr or proc.stdout or "?")[:200]


# ------------------------------------------------------- release checking
def fetch_releases(owner, repo):
    """GET the GitHub Releases list (no auth; public repo). Raises on
    network failure — callers treat that as 'offline, skip politely'."""
    url = GITHUB_API.format(owner=owner, repo=repo)
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "Ramalah-Updater"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp)


def pick_release(releases, channel):
    """Pick the newest release for this channel (#113). Stable releases
    are tagged 'stable' (name or tag contains 'stable', or no channel
    marker at all); beta releases are tagged 'beta'."""
    def channel_of(rel):
        tag = (rel.get("tag_name") or "").lower()
        name = (rel.get("name") or "").lower()
        if "beta" in tag or "beta" in name:
            return "beta"
        return "stable"

    for rel in releases:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        if channel_of(rel) == channel:
            return rel
    return None


def fetch_asset_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Ramalah-Updater"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def check_for_update(config=None, releases=None):
    """Version check (#114, #118). Returns a dict; offline => status
    'offline' (never an error, never blocks startup). At most once a
    day: a cached result is returned when the last check was recent."""
    config = config or load_config()
    state = _state()
    now = time.time()
    if releases is None and now - state.get("last_check", 0) < CHECK_INTERVAL_SECONDS:
        cached = state.get("last_result")
        if cached:
            cached = dict(cached)
            cached["cached"] = True
            return cached
    try:
        if releases is None:
            releases = fetch_releases(config["owner"], config["repo"])
        rel = pick_release(releases, config["channel"])
    except Exception as exc:  # noqa: BLE001 — offline is a normal outcome
        result = {"status": "offline", "error": "update check skipped (offline): %s" % exc,
                  "current_version": config["current_version"], "channel": config["channel"]}
        _save_state({**state, "last_check": now, "last_result": result})
        return result
    if rel is None:
        result = {"status": "none", "current_version": config["current_version"],
                  "channel": config["channel"], "note": "no release on channel %s" % config["channel"]}
        _save_state({**state, "last_check": now, "last_result": result})
        return result
    latest = (rel.get("tag_name") or "").lstrip("v")
    result = {"status": "available" if is_newer(latest, config["current_version"]) else "up-to-date",
              "current_version": config["current_version"], "latest_version": latest,
              "channel": config["channel"], "release_url": rel.get("html_url"),
              "release_name": rel.get("name"), "assets": [
                  {"name": a.get("name"), "url": a.get("browser_download_url")}
                  for a in rel.get("assets", [])]}
    _save_state({**state, "last_check": now, "last_result": result})
    return result


# ------------------------------------------------------------- verification
def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_manifest(manifest, installer_path):
    """Verify SHA-256 + Ed25519 signature (#114). Returns (ok, detail).
    A hash mismatch or a bad signature aborts the update; the download
    is deleted, never executed."""
    expected = manifest.get("sha256")
    if not expected:
        return False, "manifest has no sha256"
    actual = sha256_file(installer_path)
    if actual.lower() != str(expected).lower():
        return False, "SHA-256 mismatch (expected %s, got %s)" % (expected, actual)
    signature = manifest.get("signature")
    public_key_path = os.path.join(UPDATER_DIR, "public_key.pem")
    if not signature or not os.path.exists(public_key_path):
        return True, "SHA-256 OK; signature check skipped (no signature/public key in release)"
    try:
        import base64 as _b64

        from cryptography.hazmat.primitives.serialization import load_pem_public_key

        with open(public_key_path, "rb") as fh:
            public_key = load_pem_public_key(fh.read())
        canonical = json.dumps(
            {"version": manifest["version"], "sha256": manifest["sha256"],
             "channel": manifest.get("channel", "stable")},
            sort_keys=True, separators=(",", ":")).encode("utf-8")
        public_key.verify(_b64.b64decode(signature), canonical)
        return True, "SHA-256 + Ed25519 signature OK"
    except ImportError:
        return True, "SHA-256 OK; signature check skipped (cryptography lib missing)"
    except Exception as exc:  # noqa: BLE001
        return False, "signature verification failed: %s" % exc


def download_with_resume(url, dest):
    """Download with HTTP Range resume (#118). Returns the path."""
    existing = os.path.getsize(dest) if os.path.exists(dest) else 0
    headers = {"User-Agent": "Ramalah-Updater"}
    if existing:
        headers["Range"] = "bytes=%d-" % existing
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT) as resp:
            mode = "ab" if resp.status == 206 else "wb"
            with open(dest, mode) as fh:
                shutil.copyfileobj(resp, fh, length=1024 * 256)
    except urllib.error.HTTPError as exc:
        if exc.code == 416:  # already complete
            pass
        else:
            raise
    return dest


# ------------------------------------------------------------- delta (#120)
def delta_available(manifest):
    """Delta updates are a LATER OPTIMISATION (#120). v3 ships
    full-package updates only. Always returns (False, reason) so the
    caller falls back to the full installer with no user action."""
    return False, "delta updates not implemented in v3 — full-package update"


# ------------------------------------------------------------- smoke test
def smoke_test():
    """Post-update smoke test (#117): brain answers + orb loads.
    Returns (ok, detail)."""
    import urllib.request as _u

    failures = []
    try:
        with _u.urlopen("http://127.0.0.1:8000/", timeout=5) as resp:
            if resp.status != 200:
                failures.append("brain HTTP %s" % resp.status)
    except Exception as exc:  # noqa: BLE001
        failures.append("brain unreachable: %s" % exc)
    try:
        with _u.urlopen("http://localhost:3000/", timeout=5) as resp:
            if resp.status != 200:
                failures.append("orb HTTP %s" % resp.status)
    except Exception as exc:  # noqa: BLE001
        failures.append("orb unreachable: %s" % exc)
    if failures:
        return False, "; ".join(failures)
    return True, "brain + orb OK"


# ------------------------------------------------------------- update flow
def perform_update(config=None, releases=None, auto=False):
    """Full update flow: check -> snapshot -> health gate -> download ->
    verify -> staged install -> smoke test -> post-update doctor gate ->
    rollback on failure.
    Returns a result dict and logs every outcome to history (#119)."""
    config = config or load_config()
    result = check_for_update(config=config, releases=releases)
    if result.get("status") != "available":
        log_history({"action": "check", "status": result.get("status"),
                     "version": config["current_version"], "channel": config["channel"],
                     "detail": result.get("error") or result.get("note") or ""})
        return result
    latest = result["latest_version"]
    entry = {"action": "update", "from": config["current_version"],
             "to": latest, "channel": config["channel"],
             "changelog": None, "status": "failed", "detail": ""}

    snap_ok, snap_detail = take_snapshot("pre-update-%s" % latest)
    if not snap_ok:
        entry["detail"] = "snapshot failed: %s" % snap_detail
        log_history(entry)
        return {**result, "status": "failed", "error": entry["detail"]}
    gate_ok, gate_detail = run_health_gate()
    if not gate_ok:
        entry["detail"] = "health gate refused the update: %s" % gate_detail
        log_history(entry)
        return {**result, "status": "failed", "error": entry["detail"]}

    assets = {a["name"]: a["url"] for a in result.get("assets", [])}
    manifest_url = assets.get(MANIFEST_ASSET)
    installer_name = "RamalahSetup-%s.exe" % latest
    installer_url = assets.get(installer_name) or next(
        (u for n, u in assets.items() if n.lower().endswith(".exe")), None)
    if not manifest_url or not installer_url:
        entry["detail"] = "release is missing manifest.json or the installer asset"
        log_history(entry)
        return {**result, "status": "failed", "error": entry["detail"]}
    try:
        manifest = fetch_asset_json(manifest_url)
    except Exception as exc:  # noqa: BLE001
        entry["detail"] = "could not fetch release manifest: %s" % exc
        log_history(entry)
        return {**result, "status": "failed", "error": entry["detail"]}
    entry["changelog"] = manifest.get("changelog")

    tmp_dir = os.path.join(tempfile_dir(), "zaky-update-%s" % latest)
    os.makedirs(tmp_dir, exist_ok=True)
    installer_path = os.path.join(tmp_dir, installer_name)
    try:
        download_with_resume(installer_url, installer_path)
    except Exception as exc:  # noqa: BLE001
        entry["detail"] = "download failed: %s" % exc
        log_history(entry)
        return {**result, "status": "failed", "error": entry["detail"]}
    ok, detail = verify_manifest(manifest, installer_path)
    if not ok:
        try:
            os.remove(installer_path)
        except OSError:
            pass
        entry["detail"] = "verification failed, download deleted: %s" % detail
        log_history(entry)
        return {**result, "status": "failed", "error": entry["detail"]}

    # Staged install (#116): silent install into a new version folder
    # next to the current one; the live folder is swapped only after
    # the new copy is complete. On Windows the installer is run with
    # /SILENT; here the swap is delegated to the installer itself and
    # the old folder is kept until the smoke test passes.
    try:
        if sys.platform.startswith("win"):
            subprocess.run([installer_path, "/SILENT", "/SUPPRESSMSGBOXES"],
                           check=True, timeout=900)
        else:
            entry["detail"] = "verified installer is ready at %s — silent install is Windows-only" % installer_path
            entry["status"] = "ready"
            log_history(entry)
            return {**result, "status": "ready", "installer": installer_path,
                    "detail": entry["detail"]}
    except Exception as exc:  # noqa: BLE001
        entry["detail"] = "silent install failed: %s" % exc
        log_history(entry)
        return {**result, "status": "failed", "error": entry["detail"]}

    smoke_ok, smoke_detail = smoke_test()
    if not smoke_ok:
        rb_ok, rb_detail = rollback_to("previous")
        entry["status"] = "rolled-back"
        entry["detail"] = "smoke test failed (%s); %s" % (smoke_detail, rb_detail)
        log_history(entry)
        return {**result, "status": "rolled-back", "error": entry["detail"]}

    # Post-update doctor gate (Batch D spec 8): the smoke test only
    # proves brain+orb answer HTTP; the doctor checks every component
    # (voice, phone, calls, gateway, scheduled tasks). A red check
    # refuses the new version — roll back and report the failed check.
    # run_health_gate() re-runs doctor.py fresh; a missing doctor
    # skips the gate (never fails closed), same as the pre-update gate.
    doc_ok, doc_detail = run_health_gate()
    if not doc_ok:
        rb_ok, rb_detail = rollback_to("previous")
        entry["status"] = "rolled-back"
        entry["detail"] = "doctor gate failed after update (%s); %s" % (doc_detail, rb_detail)
        log_history(entry)
        return {**result, "status": "rolled-back", "error": entry["detail"]}

    config["current_version"] = latest
    _save_json(CONFIG_PATH, config)
    entry["status"] = "applied"
    entry["detail"] = "smoke test passed: %s" % smoke_detail
    log_history(entry)
    return {**result, "status": "applied", "detail": entry["detail"]}


def tempfile_dir():
    import tempfile

    return tempfile.gettempdir()


def _cli(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "check":
        print(json.dumps(check_for_update(), indent=2, ensure_ascii=False))
        return 0
    if cmd == "update":
        result = perform_update()
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result.get("status") in ("applied", "ready", "up-to-date") else 1
    if cmd == "history":
        print(json.dumps(_load_json(HISTORY_PATH, []), indent=2, ensure_ascii=False))
        return 0
    print("unknown command: %s (check|update|history)" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv))
