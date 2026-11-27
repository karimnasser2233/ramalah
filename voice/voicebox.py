#!/usr/bin/env python3
"""Ramalah — Voicebox adapter (Batch C2, item 167; scan #2, MIT).

CONSUME Voicebox, don't build cloning from scratch. Voicebox is a
local-first AI voice studio (Tauri desktop app + FastAPI sidecar) that
clones a voice from seconds of audio and speaks in it across 8 TTS
engines, 23 languages including Arabic. Ramalah calls it as a SIDECAR
over localhost — Voicebox itself is a separate install on Karim's
laptop, not a Python dependency of Ramalah.

Endpoints (Voicebox REST API, default http://127.0.0.1:17493):
    GET  /engines    — available TTS engines
    GET  /profiles   — cloned voice profiles
    POST /generate   — {text, profile/voice_id, engine} -> audio bytes
    POST /speak      — same, but plays on the speakers (returns generation_id)
    MCP server at /mcp (Streamable HTTP) — tool `voicebox_speak`.
    This adapter uses REST (stdlib urllib, no new dependency). MCP is
    for MCP-aware clients; mcp_config_snippet() returns the config
    JSON to paste into one (see below).

Engines used by Ramalah (per-request, from voice.json "voicebox"):
    Arabic replies  -> Chatterbox Multilingual (Arabic-capable)
    English replies -> Kokoro (fast, CPU, 82M params)
    Cloned voice    -> Qwen3-TTS (voice cloning, ~3 s reference audio)

CRITICAL — Kokoro source (scan #23): the GitHub repo
hexgrad/Kokoro-82M returns 404. NEVER use that repo URL. Kokoro
comes from the `kokoro` pip package and the hexgrad/Kokoro-82M model
on Hugging Face. Same for Podchat (kylecorry31/Podchat, 404) — it is
NOT used anywhere in this file.

Engine order in clone.py (after this batch): voicebox -> xtts -> piper.
Voicebox is preferred ONLY when it is reachable AND a profile is set
AND Karim approved the cloned voice (same approval gate as XTTS).
Voicebox not running -> the adapter reports unavailable and clone.py
falls through to XTTS/Piper. Nothing here ever raises on import.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent

DEFAULT_BASE_URL = "http://127.0.0.1:17493"
DEFAULT_CLIENT_ID = "zaky"
# Engine picks: Arabic needs a multilingual engine; English can use
# the fast CPU one. Kokoro's Arabic quality is UNVERIFIED — Chatterbox
# Multilingual is the safer Arabic bet (scan #23).
DEFAULT_ENGINE_AR = "chatterbox-multilingual"
DEFAULT_ENGINE_EN = "kokoro"
DEFAULT_ENGINE_CLONE = "qwen3-tts"

TIMEOUT_S = 5.0


def _voicebox_cfg() -> dict:
    try:
        cfg = json.loads((HERE / "voice.json").read_text(encoding="utf-8"))
        return (cfg.get("voicebox", {}) or {}) if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


class VoiceboxClient:
    """REST client for a local Voicebox sidecar. Stdlib only."""

    def __init__(self, base_url: str | None = None,
                 client_id: str | None = None, profile: str | None = None):
        cfg = _voicebox_cfg()
        self.base_url = (base_url or os.environ.get("ZAKY_VOICEBOX_URL", "")
                         or cfg.get("base_url", "") or DEFAULT_BASE_URL).rstrip("/")
        self.client_id = client_id or cfg.get("client_id", "") or DEFAULT_CLIENT_ID
        self.profile = profile or cfg.get("profile", "") or ""
        self.engine_ar = str(cfg.get("engine_ar", "") or DEFAULT_ENGINE_AR)
        self.engine_en = str(cfg.get("engine_en", "") or DEFAULT_ENGINE_EN)
        self._reachable: bool | None = None

    # -- HTTP -------------------------------------------------------------
    def _request(self, method: str, path: str, payload: dict | None = None,
                 timeout: float = TIMEOUT_S):
        url = self.base_url + path
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        req.add_header("X-Voicebox-Client-Id", self.client_id)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            return body, ctype

    def _get_json(self, path: str):
        try:
            body, _ = self._request("GET", path)
            return json.loads(body.decode("utf-8"))
        except Exception:
            return None

    # -- availability ------------------------------------------------------
    def available(self) -> bool:
        """True when the Voicebox sidecar answers on localhost."""
        if self._reachable is not None:
            return self._reachable
        try:
            self._request("GET", "/engines", timeout=2.0)
            self._reachable = True
        except Exception:
            try:  # older builds may not expose /engines; try /profiles
                self._request("GET", "/profiles", timeout=2.0)
                self._reachable = True
            except Exception:
                self._reachable = False
        return self._reachable

    def list_engines(self) -> list:
        data = self._get_json("/engines")
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return data.get("engines", []) or list(data.keys())
        return []

    def list_profiles(self) -> list:
        data = self._get_json("/profiles")
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return data.get("profiles", []) or []
        return []

    # -- synthesis -----------------------------------------------------------
    def engine_for_lang(self, lang: str) -> str:
        return self.engine_ar if lang == "ar" else self.engine_en

    def synthesize(self, text: str, lang: str = "ar",
                   out_path: str | Path | None = None,
                   profile: str | None = None,
                   engine: str | None = None) -> Path | None:
        """Generate speech via POST /generate and save it as a wav.

        Returns the wav path, or None when Voicebox is unreachable or
        the response cannot be saved as audio. Never raises.
        """
        if not str(text or "").strip() or not self.available():
            return None
        payload = {"text": str(text),
                   "engine": engine or self.engine_for_lang(lang)}
        prof = profile or self.profile
        if prof:
            payload["profile"] = prof
        try:
            body, ctype = self._request("POST", "/generate", payload,
                                        timeout=60.0)
        except Exception:
            self._reachable = False
            return None
        out = Path(out_path) if out_path else (HERE / "reply_voicebox.wav")
        try:
            if "audio" in ctype or body[:4] == b"RIFF":
                out.write_bytes(body)
                return out
            # JSON envelope: look for a download URL or base64 audio.
            data = json.loads(body.decode("utf-8"))
            if isinstance(data, dict):
                for key in ("audio_url", "url", "download_url"):
                    link = str(data.get(key) or "")
                    if link.startswith("http"):
                        with urllib.request.urlopen(link, timeout=60.0) as resp:
                            out.write_bytes(resp.read())
                        return out
                b64 = data.get("audio_base64") or data.get("audio")
                if isinstance(b64, str) and b64:
                    out.write_bytes(base64.b64decode(b64))
                    return out
            return None
        except Exception:
            return None

    def speak(self, text: str, lang: str = "ar",
              profile: str | None = None,
              engine: str | None = None) -> dict | None:
        """POST /speak — Voicebox plays the audio on the speakers itself.

        Returns the response dict (with generation_id) or None.
        Used by the brain tool / dashboard; the voice loop uses
        synthesize() so it keeps the wav for interruptible playback.
        """
        if not str(text or "").strip() or not self.available():
            return None
        payload = {"text": str(text),
                   "engine": engine or self.engine_for_lang(lang)}
        prof = profile or self.profile
        if prof:
            payload["profile"] = prof
        try:
            body, _ = self._request("POST", "/speak", payload, timeout=60.0)
            data = json.loads(body.decode("utf-8"))
            return data if isinstance(data, dict) else {"raw": data}
        except Exception:
            self._reachable = False
            return None

    # -- MCP (config only — the brain is not an MCP client) ----------------
    def mcp_config_snippet(self) -> dict:
        """Config JSON for an MCP-aware client (Claude Code / Cursor /
        VS Code) to reach this same Voicebox over Streamable HTTP."""
        return {"mcpServers": {"voicebox": {
            "url": self.base_url + "/mcp",
            "headers": {"X-Voicebox-Client-Id": self.client_id}}}}

    def status(self) -> dict:
        return {
            "backend": "voicebox",
            "enabled": bool(_voicebox_cfg().get("enabled", True)),
            "base_url": self.base_url,
            "available": self.available(),
            "profile": self.profile or None,
            "engine_ar": self.engine_ar,
            "engine_en": self.engine_en,
            "engines": self.list_engines() if self.available() else [],
            "profiles": ([p.get("name") if isinstance(p, dict) else p
                          for p in self.list_profiles()]
                         if self.available() else []),
            "mcp_url": self.base_url + "/mcp",
            "note": ("Voicebox is a separate desktop app (Tauri + FastAPI "
                     "sidecar) — install it on the laptop; Ramalah only calls it."),
        }


_default: VoiceboxClient | None = None


def get_voicebox() -> VoiceboxClient:
    global _default
    if _default is None:
        _default = VoiceboxClient()
    return _default


def voicebox_status() -> dict:
    return get_voicebox().status()


def is_voicebox_available() -> bool:
    return get_voicebox().available()


if __name__ == "__main__":
    print(json.dumps(voicebox_status(), ensure_ascii=False, indent=2))
    print(json.dumps(get_voicebox().mcp_config_snippet(),
                     ensure_ascii=False, indent=2))
    print("NOTE: on this VM Voicebox is expected to be unreachable "
          "(it is a laptop desktop app) — clone.py falls through to "
          "XTTS, then Piper.")
