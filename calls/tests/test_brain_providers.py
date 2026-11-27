"""Stubbed verification for the UNIVERSAL provider registry
(brain/providers.json, brain/channels.json) + generic loader in
calls/zaky_brain.py.

Run:  python tests/test_brain_providers.py
(or python3 on Linux). Stdlib only, no real keys, no real network:
urllib.request.urlopen is monkeypatched to return canned responses.
All "keys" here are OBVIOUS fakes (e.g. "sk-test-openai-1234567890")
in the correct documented formats — never real keys, never values
that could be mistaken for one.

Checks (each prints PASS/FAIL, summary + exit code at the end):
  (a) temp .env with fake keys in CORRECT formats (OpenAI, Anthropic,
      xAI) -> those providers appear in the resolved chain in registry
      order (after Groq, before Cerebras) and in available_providers()
      with key_present=true.
  (b) a key with a WRONG format (OPENAI_API_KEY=hello; a too-short
      Mistral key) -> that provider is skipped (chain + key_present).
  (c) no keys at all -> chain is exactly today's chain
      (Gemini -> Groq gpt-oss-120b -> Cloudflare -> OpenRouter
      gemma-4-31b-it:free -> Ollama) and available_providers()
      reports every keyed provider as absent.
  (d) a stubbed OpenAI-compatible call through a NEW provider (OpenAI):
      Gemini 503s, Groq has no key, OpenAI answers -> reply returned
      and stderr logs the provider; request went to api.openai.com
      with a Bearer header; no key value ever logged.
  (e) Anthropic adapter: stubbed /v1/messages response with a tool_use
      block parses into text + tool call; the tool runs locally and its
      result goes back as a tool_result block; headers (x-api-key,
      anthropic-version) and top-level system param are correct.
  (f) registry JSON validates (all entries have the required fields;
      no duplicate ids/env vars; adapters known; models well-formed)
      and channels.json validates (3 channels, Twilio marked PAID).
  (g) the existing suites still pass: test_receptionist.py,
      test_call_out.py, test_brain_multiprovider.py (run as
      subprocesses, exit code 0 required).
  (h) no-restart key pickup + corrupt-registry fallback: a key pasted
      into the temp .env joins the chain on the next _load_chain()
      with no restart; a corrupt providers.json falls back to the
      hard-coded chain instead of crashing.
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import zaky_brain as zb  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REAL_BRAIN = os.path.normpath(os.path.join(HERE, "..", "..", "brain"))
RESULTS = []

# Fake keys ONLY — correct documented formats, obviously fake values.
FAKE = {
    "GOOGLE_API_KEY": "test-key-123",
    "GROQ_API_KEY": "gsk-test-groq-1234567890",
    "OPENAI_API_KEY": "sk-test-openai-1234567890",
    "ANTHROPIC_API_KEY": "sk-ant-test-anthropic-1234567890",
    "XAI_API_KEY": "xai-test-xai-1234567890",
    "DEEPSEEK_API_KEY": "sk-test-deepseek-1234567890",
    "MISTRAL_API_KEY": "test-mistral-key-1234567890",
    "TOGETHER_API_KEY": "test-together-key-1234567890",
    "OPENROUTER_API_KEY": "sk-or-test-openrouter-1234567890",
    "HF_TOKEN": "hf_test-huggingface-1234567890",
    "PERPLEXITY_API_KEY": "pplx-test-perplexity-1234567890",
    "LLAMA_API_KEY": "test-meta-llama-key-1234567890",
    "COHERE_API_KEY": "test-cohere-key-1234567890",
    "AI21_API_KEY": "test-ai21-key-1234567890",
}
ALL_KEY_VARS = list(FAKE) + ["CEREBRAS_API_KEY", "LOCALAPPDATA",
                             "ZAKY_GEMINI_MODEL"]

FULL_CHAIN = [
    {"provider": "gemini", "model": "gemini-3.5-flash-lite",
     "arabic_only": False},
    {"provider": "groq", "model": "openai/gpt-oss-120b",
     "arabic_only": False},
    {"provider": "cloudflare",
     "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
     "arabic_only": False},
    {"provider": "openrouter", "model": "google/gemma-4-31b-it:free",
     "arabic_only": False},
    {"provider": "ollama", "model": "qwen2.5:7b", "arabic_only": False},
]


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS" if ok else "FAIL") + "  " + name
          + (("  (" + detail + ")") if detail and not ok else ""))


# ---------------------------------------------------------------------------
# Fake network
# ---------------------------------------------------------------------------

_HOST_PROVIDER = {
    "api.openai.com": "openai",
    "api.groq.com": "groq",
    "api.cerebras.ai": "cerebras",
    "api.x.ai": "xai",
    "api.deepseek.com": "deepseek",
    "api.mistral.ai": "mistral",
    "api.together.xyz": "together",
    "openrouter.ai": "openrouter",
    "router.huggingface.co": "huggingface",
    "api.perplexity.ai": "perplexity",
    "api.llama.com": "meta",
    "api.cohere.ai": "cohere",
    "api.ai21.com": "ai21",
}


class _FakeResp:
    def __init__(self, payload, status=200):
        self._data = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeNet:
    """behavior: {"gemini": ("ok", text) | ("fail", code),
                  "<provider>": ("ok", text) | ("fail", code)
                               | ("toolcall", name, args, final),
                  "anthropic": ("ok", text) | ("fail", code)
                               | ("tooluse", name, input, final)}"""

    def __init__(self, behavior):
        self.behavior = behavior
        self.seen = []  # (url, body dict, headers dict)
        self._counts = {}

    def urlopen(self, req, timeout=None):
        url = (req.full_url if isinstance(req, urllib.request.Request)
               else str(req))
        body = {}
        headers = {}
        if isinstance(req, urllib.request.Request):
            if req.data:
                body = json.loads(req.data.decode("utf-8"))
            headers = {k: v for k, v in req.header_items()}
        self.seen.append((url, body, headers))
        if "generativelanguage.googleapis.com" in url:
            mode = self.behavior.get("gemini", ("fail", 503))
            if mode[0] == "fail":
                raise urllib.error.HTTPError(url, mode[1], "simulated",
                                             {}, None)
            return _FakeResp({"candidates": [{"content": {"parts": [
                {"text": mode[1]}]}}]})
        if "api.anthropic.com" in url:
            return self._anthropic_reply(body, url)
        if "127.0.0.1:11434" in url:
            raise urllib.error.URLError("connection refused (simulated)")
        for host, provider in _HOST_PROVIDER.items():
            if host in url:
                return self._openai_reply(provider, body, url)
        raise AssertionError("unexpected URL in test: " + url)

    def _openai_reply(self, provider, body, url):
        spec = self.behavior.get(provider, ("ok", "stub"))
        if spec[0] == "fail":
            raise urllib.error.HTTPError(url, spec[1], "simulated", {}, None)
        if spec[0] == "toolcall":
            key = (provider, body.get("model", ""))
            n = self._counts.get(key, 0)
            self._counts[key] = n + 1
            if n == 0:
                return _FakeResp({"choices": [{"message": {
                    "role": "assistant", "content": None,
                    "tool_calls": [{"id": "call_1", "type": "function",
                                    "function": {
                                        "name": spec[1],
                                        "arguments": json.dumps(spec[2])}}]}}]})
            return _FakeResp({"choices": [{"message": {
                "role": "assistant", "content": spec[3]}}]})
        return _FakeResp({"choices": [{"message": {
            "role": "assistant", "content": spec[1]}}]})

    def _anthropic_reply(self, body, url):
        spec = self.behavior.get("anthropic", ("ok", "stub"))
        if spec[0] == "fail":
            raise urllib.error.HTTPError(url, spec[1], "simulated", {}, None)
        if spec[0] == "tooluse":
            n = self._counts.get("anthropic", 0)
            self._counts["anthropic"] = n + 1
            if n == 0:
                return _FakeResp({
                    "id": "msg_test", "type": "message",
                    "role": "assistant", "model": body.get("model"),
                    "stop_reason": "tool_use",
                    "content": [{"type": "tool_use", "id": "toolu_1",
                                 "name": spec[1], "input": spec[2]}]})
            return _FakeResp({
                "id": "msg_test", "type": "message",
                "role": "assistant", "model": body.get("model"),
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": spec[3]}]})
        return _FakeResp({
            "id": "msg_test", "type": "message", "role": "assistant",
            "model": body.get("model"), "stop_reason": "end_turn",
            "content": [{"type": "text", "text": spec[1]}]})


# ---------------------------------------------------------------------------
# Helpers: temp brain dir (model.json + optional .env + registry copy),
# env isolation, stderr capture
# ---------------------------------------------------------------------------

class _Env:
    """Set env vars for a test, restore afterwards (None = unset)."""

    def __init__(self, **values):
        self.values = values
        self.saved = {}

    def __enter__(self):
        for key, val in self.values.items():
            self.saved[key] = os.environ.get(key)
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        return self

    def __exit__(self, *exc):
        for key, val in self.saved.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        return False


def _clear_key_env():
    """_Env kwargs that unset every provider key var + LOCALAPPDATA."""
    return {name: None for name in ALL_KEY_VARS}


@contextlib.contextmanager
def _temp_brain(model_cfg, dotenv=None, include_registry=True):
    tmp = tempfile.TemporaryDirectory()
    try:
        with open(os.path.join(tmp.name, "model.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(model_cfg, fh)
        if dotenv:
            with open(os.path.join(tmp.name, ".env"), "w",
                      encoding="utf-8") as fh:
                for key, val in dotenv.items():
                    fh.write("%s=%s\n" % (key, val))
        if include_registry:
            shutil.copy(os.path.join(REAL_BRAIN, "providers.json"),
                        os.path.join(tmp.name, "providers.json"))
        orig = zb._brain_dir
        zb._brain_dir = lambda: tmp.name  # noqa: E731
        zb._REGISTRY_CACHE.update({"mtime": None, "path": None,
                                   "data": None})
        yield tmp.name
    finally:
        zb._brain_dir = orig
        zb._REGISTRY_CACHE.update({"mtime": None, "path": None,
                                   "data": None})
        tmp.cleanup()


def _run_respond(net, text, state=None):
    orig = urllib.request.urlopen
    urllib.request.urlopen = net.urlopen
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            reply = zb.respond(text, state if state is not None else {},
                               persona="default")
    finally:
        urllib.request.urlopen = orig
    return reply, err.getvalue()


def _providers_by_id():
    return {p["id"]: p for p in zb.available_providers()}


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_a_keyed_providers_join_chain_in_registry_order():
    dotenv = {k: FAKE[k] for k in
              ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "XAI_API_KEY")}
    with _temp_brain({"provider": "gemini",
                      "model": "gemini-3.5-flash-lite",
                      "fallbacks": [
                          {"provider": "groq",
                           "model": "openai/gpt-oss-120b"},
                          {"provider": "cerebras",
                           "model": "qwen-3-235b-a22b-instruct-2507"},
                          {"provider": "ollama", "model": "qwen2.5:7b"},
                      ]}, dotenv=dotenv), _Env(**_clear_key_env()):
        chain = zb._load_chain()
    got = [(e["provider"], e["model"]) for e in chain]
    expected = [
        ("gemini", "gemini-3.5-flash-lite"),
        ("groq", "openai/gpt-oss-120b"),
        ("openai", "gpt-4o-mini"),
        ("anthropic", "claude-sonnet-4"),
        ("xai", "grok-4"),
        ("cerebras", "qwen-3-235b-a22b-instruct-2507"),
        ("ollama", "qwen2.5:7b"),
    ]
    check("(a) keyed providers join chain in registry order "
          "(Groq -> OpenAI -> Anthropic -> xAI -> Cerebras)",
          got == expected, "chain=%r" % (got,))
    with _temp_brain({"provider": "gemini",
                      "model": "gemini-3.5-flash-lite"},
                     dotenv=dotenv), _Env(**_clear_key_env()):
        avail = _providers_by_id()
    check("(a) available_providers: openai/anthropic/xai key_present",
          avail.get("openai", {}).get("key_present") is True
          and avail.get("anthropic", {}).get("key_present") is True
          and avail.get("xai", {}).get("key_present") is True,
          "avail=%r" % (avail,))
    check("(a) available_providers: unkeyed providers key_present=false",
          avail.get("deepseek", {}).get("key_present") is False
          and avail.get("mistral", {}).get("key_present") is False
          and avail.get("google", {}).get("key_present") is False,
          "avail=%r" % (avail,))
    check("(a) available_providers: ollama needs no key (true)",
          avail.get("ollama", {}).get("key_present") is True,
          "avail=%r" % (avail,))
    with open(os.path.join(REAL_BRAIN, "providers.json"),
              encoding="utf-8") as fh:
        expected_count = len(json.load(fh).get("providers", []))
    check("(a) available_providers lists all %d registry providers"
          % expected_count,
          len(avail) == expected_count, "count=%d" % len(avail))
    check("(a) no key value leaks through available_providers()",
          not any(isinstance(v, str) and "test-" in v
                  for p in avail.values() for v in p.values()
                  if not isinstance(v, list))
          and not any("test-" in m for p in avail.values()
                      for m in p.get("models", [])),
          "avail=%r" % (avail,))


def test_b_wrong_format_key_skipped():
    dotenv = {"OPENAI_API_KEY": "hello",
              "MISTRAL_API_KEY": "short",
              "XAI_API_KEY": FAKE["XAI_API_KEY"]}
    with _temp_brain({"provider": "gemini",
                      "model": "gemini-3.5-flash-lite",
                      "fallbacks": [
                          {"provider": "groq",
                           "model": "openai/gpt-oss-120b"},
                          {"provider": "cerebras",
                           "model": "qwen-3-235b-a22b-instruct-2507"},
                          {"provider": "ollama", "model": "qwen2.5:7b"},
                      ]}, dotenv=dotenv), _Env(**_clear_key_env()):
        chain = zb._load_chain()
        avail = _providers_by_id()
    got = [(e["provider"], e["model"]) for e in chain]
    check("(b) wrong-format OpenAI key (hello) -> openai skipped",
          ("openai", "gpt-4o-mini") not in got, "chain=%r" % (got,))
    check("(b) too-short Mistral key -> mistral skipped",
          all(p != "mistral" for p, _m in got), "chain=%r" % (got,))
    check("(b) valid xAI key still joins despite the bad ones",
          ("xai", "grok-4") in got, "chain=%r" % (got,))
    check("(b) available_providers flags bad keys as absent",
          avail.get("openai", {}).get("key_present") is False
          and avail.get("mistral", {}).get("key_present") is False
          and avail.get("xai", {}).get("key_present") is True,
          "avail=%r" % (avail,))


def test_c_no_keys_exactly_todays_chain():
    cfg = {"provider": "gemini", "model": "gemini-3.5-flash-lite",
           "fallbacks": [
               {"provider": "groq", "model": "openai/gpt-oss-120b"},
               {"provider": "cloudflare",
                "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast"},
               {"provider": "openrouter",
                "model": "google/gemma-4-31b-it:free"},
               {"provider": "ollama", "model": "qwen2.5:7b"},
           ]}
    with _temp_brain(cfg), _Env(**_clear_key_env()):
        chain = zb._load_chain()
        avail = _providers_by_id()
    check("(c) no keys -> chain is exactly today's chain",
          chain == FULL_CHAIN, "chain=%r" % (chain,))
    check("(c) no keys -> all keyed providers report key_present=false",
          all(p["key_present"] is False for p in avail.values()
              if p["id"] != "ollama"),
          "avail=%r" % (avail,))


def test_d_new_provider_openai_call_stubbed():
    net = _FakeNet({
        "gemini": ("fail", 503),
        "openai": ("ok", "OpenAI reply here"),
    })
    cfg = {"provider": "gemini", "model": "gemini-3.5-flash-lite",
           "fallbacks": [
               {"provider": "groq", "model": "openai/gpt-oss-120b"},
               {"provider": "cerebras",
                "model": "qwen-3-235b-a22b-instruct-2507"},
               {"provider": "ollama", "model": "qwen2.5:7b"},
           ]}
    dotenv = {"OPENAI_API_KEY": FAKE["OPENAI_API_KEY"]}
    with _temp_brain(cfg, dotenv=dotenv), _Env(
            GOOGLE_API_KEY=FAKE["GOOGLE_API_KEY"],
            GROQ_API_KEY=None, CEREBRAS_API_KEY=None,
            ZAKY_GEMINI_MODEL=None, LOCALAPPDATA=None):
        reply, err = _run_respond(net, "hello, how are you?")
    check("(d) stubbed OpenAI call returns its reply",
          reply == "OpenAI reply here", "got %r" % reply)
    check("(d) stderr logs openai as the answering provider",
          "[brain] provider: openai/gpt-4o-mini" in err,
          "stderr was %r" % err)
    check("(d) request went to api.openai.com/v1/chat/completions",
          any("api.openai.com/v1/chat/completions" in u
              for u, _b, _h in net.seen),
          "seen urls: %r" % ([u for u, _b, _h in net.seen],))
    check("(d) OpenAI request carried a Bearer header",
          any(h.get("Authorization", "").startswith("Bearer ")
              for _u, _b, h in net.seen),
          "headers: %r" % ([h for _u, _b, h in net.seen],))
    check("(d) no key value ever logged",
          FAKE["OPENAI_API_KEY"] not in err
          and FAKE["GOOGLE_API_KEY"] not in err,
          "stderr was %r" % err)
    check("(d) Groq/Cerebras never reached (no keys, skipped)",
          not any("groq.com" in u or "cerebras.ai" in u
                  for u, _b, _h in net.seen),
          "seen: %r" % (net.seen,))


def test_e_anthropic_adapter_tool_use():
    net = _FakeNet({
        "anthropic": ("tooluse", "get_time", {}, "The time is now."),
    })
    orig = urllib.request.urlopen
    urllib.request.urlopen = net.urlopen
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            reply = zb._call_anthropic_turn(
                "sk-ant-test-key-1234567890", "claude-sonnet-4",
                [], "what time is it?", persona="default")
    finally:
        urllib.request.urlopen = orig
    check("(e) Anthropic tool_use round returns the final text",
          reply == "The time is now.", "got %r" % reply)
    check("(e) requests went to api.anthropic.com/v1/messages",
          all("api.anthropic.com/v1/messages" in u
              for u, _b, _h in net.seen) and len(net.seen) == 2,
          "seen: %r" % ([u for u, _b, _h in net.seen],))
    first_body = net.seen[0][1]
    check("(e) system is a top-level param, not a message",
          isinstance(first_body.get("system"), str)
          and first_body["system"]
          and all(m.get("role") != "system"
                  for m in first_body.get("messages", [])),
          "body keys: %r" % (sorted(first_body),))
    check("(e) max_tokens is set (Anthropic requires it)",
          isinstance(first_body.get("max_tokens"), int)
          and first_body["max_tokens"] > 0,
          "body: %r" % (first_body,))
    check("(e) tools sent in Anthropic format (input_schema)",
          bool(first_body.get("tools"))
          and all("input_schema" in t for t in first_body["tools"]),
          "tools: %r" % (first_body.get("tools"),))
    headers = net.seen[0][2]
    check("(e) x-api-key + anthropic-version headers sent",
          headers.get("X-api-key") == "sk-ant-test-key-1234567890"
          and headers.get("Anthropic-version") == "2023-06-01",
          "headers: %r" % (headers,))
    second_body = net.seen[1][1]
    tool_results = [b for m in second_body.get("messages", [])
                    for b in (m.get("content") or [])
                    if isinstance(b, dict)
                    and b.get("type") == "tool_result"]
    check("(e) real get_time result fed back as a tool_result block",
          bool(tool_results)
          and "Africa/Cairo" in str(tool_results[0].get("content", "")),
          "tool_results: %r" % (tool_results,))
    check("(e) tool call was logged",
          "[brain] tool get_time ->" in err.getvalue(),
          "stderr was %r" % err.getvalue())
    # Conversion unit checks.
    system, anth = zb._openai_messages_to_anthropic([
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function",
             "function": {"name": "get_time", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "12:00"},
        {"role": "tool", "tool_call_id": "c2", "content": "x"},
    ])
    check("(e) converter extracts system + merges tool_results",
          system == "SYS"
          and anth[0] == {"role": "user",
                          "content": [{"type": "text", "text": "hi"}]}
          and len(anth) == 3
          and anth[2]["role"] == "user"
          and len(anth[2]["content"]) == 2
          and all(b["type"] == "tool_result"
                  for b in anth[2]["content"]),
          "anth=%r" % (anth,))
    text, uses = zb._parse_anthropic_response({
        "content": [{"type": "text", "text": "hello "},
                    {"type": "tool_use", "id": "u1", "name": "get_time",
                     "input": {}}]})
    check("(e) response parser splits text + tool_use",
          text == "hello" and uses == [{"id": "u1", "name": "get_time",
                                        "input": {}}],
          "parsed=%r %r" % (text, uses))


def test_f_registry_and_channels_validate():
    with open(os.path.join(REAL_BRAIN, "providers.json"),
              encoding="utf-8") as fh:
        reg = json.load(fh)
    providers = reg.get("providers", [])
    required = ("id", "display_name", "kind", "env_var", "base_url",
                "adapter", "default_models", "key_prefix", "notes")
    ok = isinstance(reg.get("version"), int) and len(providers) >= 18
    ids = [p.get("id") for p in providers]
    envs = [p.get("env_var") for p in providers if p.get("env_var")]
    ok = ok and len(ids) == len(set(ids)) and len(envs) == len(set(envs))
    for p in providers:
        if any(field not in p for field in required):
            ok = False
        if p.get("kind") != "llm":
            ok = False
        if p.get("adapter") not in ("openai-compatible", "anthropic",
                                    "gemini", "cloudflare", "slot"):
            ok = False
        if not isinstance(p.get("base_url"), str) or not (
                p["base_url"].startswith("https://")
                or p["base_url"].startswith("http://127.0.0.1")):
            ok = False
        models = p.get("default_models")
        if not isinstance(models, list) or not models:
            ok = False
        else:
            for m in models:
                if not isinstance(m.get("id"), str) or not m["id"]:
                    ok = False
                if not isinstance(m.get("context_limit"), int):
                    ok = False
                if not isinstance(m.get("tools"), bool):
                    ok = False
        if p.get("key_prefix") is not None and not isinstance(
                p.get("key_prefix"), str):
            ok = False
    check("(f) providers.json validates (18+, fields, no dup ids/envs)",
          ok, "providers=%r" % ([p.get("id") for p in providers],))
    check("(f) registry holds every brief-named provider",
          {"openai", "anthropic", "xai", "deepseek", "mistral",
           "together", "openrouter", "huggingface", "perplexity",
           "meta", "cohere", "ai21", "google", "groq", "cerebras",
           "cloudflare", "nvidia", "ollama"} <= set(ids),
          "ids=%r" % (ids,))
    check("(f) no live adapter is a 'slot' (all 18 are drivable)",
          all(p.get("adapter") != "slot" for p in providers),
          "adapters=%r" % ([(p["id"], p["adapter"]) for p in providers],))
    with open(os.path.join(REAL_BRAIN, "channels.json"),
              encoding="utf-8") as fh:
        chan = json.load(fh)
    channels = chan.get("channels", [])
    by_id = {c.get("id"): c for c in channels}
    ok = (len(channels) == 3
          and set(by_id) == {"whatsapp_business", "elevenlabs", "twilio"}
          and all(c.get("kind") in ("channel", "voice")
                  for c in channels)
          and by_id["whatsapp_business"].get("env_vars") == [
              "WHATSAPP_BUSINESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"]
          and "PAID" in by_id["twilio"].get("notes", "")
          and "not a model" in by_id["whatsapp_business"].get("notes", ""))
    check("(f) channels.json validates (3 channels, Twilio PAID)",
          ok, "channels=%r" % (channels,))


def test_g_existing_suites_still_pass():
    for name in ("test_receptionist.py", "test_call_out.py",
                 "test_brain_multiprovider.py"):
        path = os.path.join(HERE, name)
        proc = subprocess.run(
            [sys.executable, path],
            capture_output=True, text=True, timeout=180,
            cwd=os.path.dirname(HERE))
        tail = (proc.stdout or "").strip().splitlines()[-1:] or [""]
        check("(g) existing suite %s still passes" % name,
              proc.returncode == 0,
              "exit=%d tail=%r stderr=%r"
              % (proc.returncode, tail, (proc.stderr or "")[-300:]))


def test_h_no_restart_pickup_and_corrupt_registry():
    cfg = {"provider": "gemini", "model": "gemini-3.5-flash-lite",
           "fallbacks": [
               {"provider": "groq", "model": "openai/gpt-oss-120b"},
               {"provider": "ollama", "model": "qwen2.5:7b"},
           ]}
    with _temp_brain(cfg) as tmpdir, _Env(**_clear_key_env()):
        before = [(e["provider"], e["model"]) for e in zb._load_chain()]
        check("(h) before pasting a key, openai is not in the chain",
              ("openai", "gpt-4o-mini") not in before,
              "chain=%r" % (before,))
        with open(os.path.join(tmpdir, ".env"), "w",
                  encoding="utf-8") as fh:
            fh.write("OPENAI_API_KEY=%s\n" % FAKE["OPENAI_API_KEY"])
        after = [(e["provider"], e["model"]) for e in zb._load_chain()]
        check("(h) key pasted into .env joins chain with NO restart",
              ("openai", "gpt-4o-mini") in after,
              "chain=%r" % (after,))
        with open(os.path.join(tmpdir, "providers.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{not valid json!!!")
        zb._REGISTRY_CACHE.update({"mtime": None, "path": None,
                                   "data": None})
        fallback = zb._load_chain()
        check("(h) corrupt providers.json falls back, never crashes",
              fallback == [
                  {"provider": "gemini",
                   "model": "gemini-3.5-flash-lite", "arabic_only": False},
                  {"provider": "groq",
                   "model": "openai/gpt-oss-120b",
                   "arabic_only": False},
                  {"provider": "ollama", "model": "qwen2.5:7b",
                   "arabic_only": False},
              ],
              "chain=%r" % (fallback,))
        check("(h) corrupt registry -> available_providers() is empty",
              zb.available_providers() == [],
              "avail=%r" % (zb.available_providers(),))
    # Missing registry entirely: same fallback.
    with _temp_brain(cfg, include_registry=False), \
            _Env(**_clear_key_env()):
        chain = zb._load_chain()
    check("(h) missing providers.json falls back to hard-coded chain",
          chain == [
              {"provider": "gemini", "model": "gemini-3.5-flash-lite",
               "arabic_only": False},
              {"provider": "groq", "model": "openai/gpt-oss-120b",
               "arabic_only": False},
              {"provider": "ollama", "model": "qwen2.5:7b",
               "arabic_only": False},
          ],
          "chain=%r" % (chain,))


def main():
    test_a_keyed_providers_join_chain_in_registry_order()
    test_b_wrong_format_key_skipped()
    test_c_no_keys_exactly_todays_chain()
    test_d_new_provider_openai_call_stubbed()
    test_e_anthropic_adapter_tool_use()
    test_f_registry_and_channels_validate()
    test_g_existing_suites_still_pass()
    test_h_no_restart_pickup_and_corrupt_registry()
    failed = [name for name, ok, _d in RESULTS if not ok]
    print("\n%d checks, %d passed, %d failed"
          % (len(RESULTS), len(RESULTS) - len(failed), len(failed)))
    if failed:
        for name in failed:
            print("  FAILED: " + name)
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
