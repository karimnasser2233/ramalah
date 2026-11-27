"""Stubbed verification for the multi-provider brain (zaky_brain.py).

Run:  python tests/test_brain_multiprovider.py
(or python3 on Linux). Stdlib only, no real keys, no real network:
urllib.request.urlopen is monkeypatched to return canned responses,
and all "keys" used here are the fake value "test-key-123" only.
Real keys are NEVER put in this file.

Checks (each prints PASS/FAIL, summary + exit code at the end):
  (a) Gemini 503 -> Groq gpt-oss-120b succeeds, reply returned,
      stderr logs provider.
  (b) No GROQ/CEREBRAS keys -> both skipped silently, polite fallback.
  (c) Tool conversion round-trip (all built-in declarations) + one
      stubbed tool round through the OpenAI path (fake tool_call ->
      real local tool get_time -> final text).
  (d) Trimming: long history to Cerebras stays under the ~6,000-token
      cap; with a registry present, Groq gpt-oss-120b trims to 75% of
      its 131,072-token context (98,304) and IS sent tools; system
      prompt + current user message are never dropped.
  (e) No fallbacks configured -> respond() behaves as before (Gemini).
  (f) Ollama liveness: nothing on :11434 -> skipped fast (< 5 s).
  (g) Arabic routing: Arabic turn falls through Groq gpt-oss-120b
      429 -> Cerebras; an arabic_only Groq gpt-oss-20b entry is used
      by Arabic turns and skipped by English turns.
  (h) Invalid chain entries (bad provider / bad model / empty) are
      skipped silently by _load_chain.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import zaky_brain as zb  # noqa: E402

FAKE_KEY = "test-key-123"  # fake key for tests only — never a real key
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS" if ok else "FAIL") + "  " + name
          + (("  (" + detail + ")") if detail and not ok else ""))


# ---------------------------------------------------------------------------
# Fake network: monkeypatched urllib.request.urlopen
# ---------------------------------------------------------------------------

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
                  "groq": {model: spec}, "cerebras": {model: spec}}
    spec: ("ok", text) | ("fail", code)
          | ("toolcall", tool_name, args_dict, final_text)"""

    def __init__(self, behavior):
        self.behavior = behavior
        self.seen = []  # (url, body dict, auth header or None)
        self._toolcall_counts = {}

    def urlopen(self, req, timeout=None):
        url = (req.full_url if isinstance(req, urllib.request.Request)
               else str(req))
        body = {}
        if isinstance(req, urllib.request.Request) and req.data:
            body = json.loads(req.data.decode("utf-8"))
        auth = (req.get_header("Authorization")
                if isinstance(req, urllib.request.Request) else None)
        self.seen.append((url, body, auth))
        if "generativelanguage.googleapis.com" in url:
            mode = self.behavior.get("gemini", ("fail", 503))
            if mode[0] == "fail":
                raise urllib.error.HTTPError(url, mode[1], "simulated",
                                             {}, None)
            return _FakeResp({"candidates": [{"content": {"parts": [
                {"text": mode[1]}]}}]})
        if "api.groq.com" in url:
            return self._openai_reply("groq", body, url)
        if "api.cerebras.ai" in url:
            return self._openai_reply("cerebras", body, url)
        if "127.0.0.1:11434" in url:
            raise urllib.error.URLError("connection refused (simulated)")
        raise AssertionError("unexpected URL in test: " + url)

    def _openai_reply(self, provider, body, url):
        model = body.get("model", "")
        spec = self.behavior.get(provider, {}).get(model, ("ok", "stub"))
        if spec[0] == "fail":
            raise urllib.error.HTTPError(url, spec[1], "simulated", {}, None)
        if spec[0] == "toolcall":
            key = (provider, model)
            n = self._toolcall_counts.get(key, 0)
            self._toolcall_counts[key] = n + 1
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

    def hit_models(self):
        """Model IDs the fake server was asked for, in order."""
        return [b.get("model") for _u, b, _a in self.seen if b.get("model")]

    def hit_urls(self, needle):
        return [u for u, _b, _a in self.seen if needle in u]


# ---------------------------------------------------------------------------
# Helpers: temp brain dir (model.json), env, stderr capture
# ---------------------------------------------------------------------------

class _Env:
    """Set env vars for a test, restore afterwards."""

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


@contextlib.contextmanager
def _temp_brain(model_cfg):
    tmp = tempfile.TemporaryDirectory()
    try:
        with open(os.path.join(tmp.name, "model.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(model_cfg, fh)
        orig = zb._brain_dir
        zb._brain_dir = lambda: tmp.name  # noqa: E731
        yield tmp.name
    finally:
        zb._brain_dir = orig
        tmp.cleanup()


@contextlib.contextmanager
def _temp_brain_with_registry(model_cfg, registry_cfg):
    """_temp_brain plus a providers.json in the temp brain dir."""
    tmp = tempfile.TemporaryDirectory()
    try:
        with open(os.path.join(tmp.name, "model.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(model_cfg, fh)
        with open(os.path.join(tmp.name, "providers.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(registry_cfg, fh)
        orig = zb._brain_dir
        zb._brain_dir = lambda: tmp.name  # noqa: E731
        yield tmp.name
    finally:
        zb._brain_dir = orig
        tmp.cleanup()


FULL_CHAIN = {
    "provider": "gemini", "model": "gemini-3.5-flash-lite",
    "fallbacks": [
        {"provider": "groq", "model": "openai/gpt-oss-120b"},
        {"provider": "cerebras",
         "model": "qwen-3-235b-a22b-instruct-2507"},
        {"provider": "ollama", "model": "qwen2.5:7b"},
    ],
}

# Same chain but with Groq gpt-oss-20b as an arabic_only entry
# (used by test (g) to prove the arabic_only flag still works).
FULL_CHAIN_ARABIC_ONLY = {
    "provider": "gemini", "model": "gemini-3.5-flash-lite",
    "fallbacks": [
        {"provider": "groq", "model": "openai/gpt-oss-120b"},
        {"provider": "groq", "model": "openai/gpt-oss-20b",
         "arabic_only": True},
        {"provider": "cerebras",
         "model": "qwen-3-235b-a22b-instruct-2507"},
        {"provider": "ollama", "model": "qwen2.5:7b"},
    ],
}

# Minimal registry (providers.json) for the registry-present checks
# in test (d): Groq defaults are the two live gpt-oss models, both
# 131,072 context, tools on.
MINIMAL_REGISTRY = {
    "providers": [
        {"id": "groq", "display_name": "Groq", "kind": "llm",
         "env_var": "GROQ_API_KEY",
         "adapter": "openai-compatible",
         "base_url": "https://api.groq.com/openai/v1",
         "key_prefix": "gsk-",
         "notes": "Minimal test fixture (not the real registry).",
         "default_models": [
             {"id": "openai/gpt-oss-120b", "context_limit": 131072,
              "tools": True},
             {"id": "openai/gpt-oss-20b", "context_limit": 131072,
              "tools": True},
         ]},
    ],
}


def _run_respond(net, text, state=None):
    """Call respond() with urlopen patched; return (reply, stderr)."""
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


def _long_history(n_turns=30, chars=3000):
    hist = []
    for i in range(n_turns):
        hist.append({"role": "user",
                     "parts": [{"text": "سؤال طويل %d " % i + "x" * chars}]})
        hist.append({"role": "model",
                     "parts": [{"text": "جواب طويل %d " % i + "y" * chars}]})
    return hist


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_a_gemini_fails_groq_succeeds():
    net = _FakeNet({
        "gemini": ("fail", 503),
        "groq": {"openai/gpt-oss-120b": ("ok", "Groq reply here")},
    })
    with _temp_brain(FULL_CHAIN), _Env(
            GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=FAKE_KEY,
            CEREBRAS_API_KEY=None, ZAKY_GEMINI_MODEL=None):
        reply, err = _run_respond(net, "hello, how are you?")
    check("(a) Gemini 503 -> Groq reply returned",
          reply == "Groq reply here", "got %r" % reply)
    check("(a) stderr logs the answering provider",
          "[brain] provider: groq/openai/gpt-oss-120b" in err,
          "stderr was %r" % err)
    check("(a) Groq request carried an auth header",
          any(a and a.startswith("Bearer ") for _u, _b, a in net.seen),
          "no Bearer header seen")
    check("(a) no key value ever logged",
          FAKE_KEY not in err, "fake key leaked into stderr")
    check("(a) Cerebras/Ollama never reached",
          not net.hit_urls("cerebras.ai")
          and not net.hit_urls("11434"), "seen: %r" % (net.seen,))


def test_b_no_keys_skip_silently():
    net = _FakeNet({"gemini": ("fail", 503)})
    with _temp_brain(FULL_CHAIN), _Env(
            GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=None,
            CEREBRAS_API_KEY=None, ZAKY_GEMINI_MODEL=None):
        reply, err = _run_respond(net, "hello, how are you?")
    check("(b) no Groq/Cerebras keys -> polite fallback, no crash",
          reply == zb._FALLBACK_EN, "got %r" % reply)
    check("(b) Groq/Cerebras never contacted (skipped silently)",
          not net.hit_urls("groq.com") and not net.hit_urls("cerebras.ai"),
          "seen: %r" % (net.seen,))
    check("(b) stderr reports all providers failed",
          "all providers failed" in err, "stderr was %r" % err)
    check("(b) no key value ever logged",
          FAKE_KEY not in err, "fake key leaked into stderr")


def test_c_tool_conversion_and_round():
    converted = zb._openai_tools("default")
    names = [t["function"]["name"] for t in converted]
    expected = [d["name"] for d in zb._TOOL_DECLARATIONS]
    extras = [d["name"] for d in zb._extra_tool_declarations()]
    check("(c) all %d built-in tools convert to OpenAI format, first"
          % len(zb._TOOL_DECLARATIONS),
          names[:len(expected)] == expected, "got %r" % (names,))
    check("(c) merged extra tools (%d) also convert" % len(extras),
          all(n in names for n in extras),
          "missing: %r" % ([n for n in extras if n not in names],))
    ok = True
    for decl, tool in zip(zb._TOOL_DECLARATIONS, converted):
        fn = tool["function"]
        if tool.get("type") != "function":
            ok = False
        if fn.get("description") != decl.get("description"):
            ok = False
        params = fn.get("parameters") or {}
        if params.get("type") != "object":
            ok = False
        if (params.get("required") or []) != (decl.get("parameters") or {}
                                               ).get("required", []):
            ok = False
        for pname, pspec in (decl.get("parameters") or {}
                             ).get("properties", {}).items():
            got = (params.get("properties") or {}).get(pname, {})
            if got.get("type") != pspec.get("type", "").lower():
                ok = False
            if got.get("description") != pspec.get("description"):
                ok = False
    check("(c) names/descriptions/params/required survive conversion",
          ok, "mismatch in converted tools")
    # Stubbed tool round through the OpenAI path: fake tool_call for
    # get_time -> real local tool runs -> final text returned.
    net = _FakeNet({
        "groq": {"openai/gpt-oss-120b":
                 ("toolcall", "get_time", {}, "The time is now.")},
    })
    with _temp_brain(FULL_CHAIN), _Env(
            GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=FAKE_KEY,
            CEREBRAS_API_KEY=None, ZAKY_GEMINI_MODEL=None):
        reply, err = _run_respond(net, "what time is it?")
    check("(c) stubbed tool round returns the final text",
          reply == "The time is now.", "got %r" % reply)
    tool_msgs = [m for _u, b, _a in net.seen
                 for m in b.get("messages", [])
                 if m.get("role") == "tool"]
    check("(c) real get_time result was fed back as a tool message",
          bool(tool_msgs) and "Africa/Cairo" in tool_msgs[0].get(
              "content", ""),
          "tool messages: %r" % (tool_msgs,))
    check("(c) tool call was logged",
          "[brain] tool get_time ->" in err, "stderr was %r" % err)


def test_d_trimming():
    hist = _long_history()
    # Legacy cap (registry-free): Cerebras stays under ~6,000 tokens.
    net = _FakeNet({"cerebras":
                    {"qwen-3-235b-a22b-instruct-2507":
                     ("ok", "trimmed reply")}})
    orig = urllib.request.urlopen
    urllib.request.urlopen = net.urlopen
    try:
        with _temp_brain(FULL_CHAIN), _Env(
                GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=FAKE_KEY,
                CEREBRAS_API_KEY=FAKE_KEY, ZAKY_GEMINI_MODEL=None):
            out = zb._call_openai_turn(
                "cerebras", "qwen-3-235b-a22b-instruct-2507", FAKE_KEY,
                hist, "hello", persona="default")
    finally:
        urllib.request.urlopen = orig
    sent = net.seen[0][1]["messages"]
    total = sum(zb._estimate_tokens(m.get("content") or "")
                for m in sent)
    check("(d) cerebras/qwen-3-235b sent history under the 6000-token cap",
          total <= 6000 and out == "trimmed reply",
          "sent estimate=%d, reply=%r" % (total, out))
    check("(d) cerebras system prompt + current message never dropped",
          sent[0].get("role") == "system"
          and sent[-1] == {"role": "user", "content": "hello"},
          "first=%r last=%r" % (sent[0], sent[-1]))
    check("(d) cerebras tools sent (not a chat-only model)",
          "tools" in net.seen[0][1],
          "body keys: %r" % (sorted(net.seen[0][1]),))
    # Registry-present cap: Groq gpt-oss-120b trims to 75% of its
    # 131,072-token context (98,304) and IS sent tools. The history
    # here is deliberately oversized (~120K tokens) so trimming
    # actually engages.
    cap = None
    with _temp_brain_with_registry(FULL_CHAIN, MINIMAL_REGISTRY):
        cap = zb._token_cap_for("groq", "openai/gpt-oss-120b")
    check("(d) registry cap for groq gpt-oss-120b is 98304 "
          "(75% of 131072)",
          cap == 98304, "cap=%r" % (cap,))
    net = _FakeNet({"groq":
                    {"openai/gpt-oss-120b": ("ok", "trimmed reply")}})
    orig = urllib.request.urlopen
    urllib.request.urlopen = net.urlopen
    try:
        with _temp_brain_with_registry(FULL_CHAIN, MINIMAL_REGISTRY), _Env(
                GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=FAKE_KEY,
                CEREBRAS_API_KEY=FAKE_KEY, ZAKY_GEMINI_MODEL=None):
            out = zb._call_openai_turn(
                "groq", "openai/gpt-oss-120b", FAKE_KEY,
                _long_history(80, 3000), "hello", persona="default")
    finally:
        urllib.request.urlopen = orig
    sent = net.seen[0][1]["messages"]
    total = sum(zb._estimate_tokens(m.get("content") or "")
                for m in sent)
    check("(d) groq gpt-oss-120b sent history under the 98304-token cap",
          total <= 98304 and out == "trimmed reply",
          "sent estimate=%d, reply=%r" % (total, out))
    check("(d) groq system prompt + current message never dropped",
          sent[0].get("role") == "system"
          and sent[-1] == {"role": "user", "content": "hello"},
          "first=%r last=%r" % (sent[0], sent[-1]))
    check("(d) groq gpt-oss-120b IS sent tools",
          "tools" in net.seen[0][1],
          "body keys: %r" % (sorted(net.seen[0][1]),))


def test_e_no_fallbacks_behaves_as_before():
    cfg = {"provider": "gemini", "model": "gemini-3.5-flash-lite"}
    with _temp_brain(cfg):
        chain = zb._load_chain()
    check("(e) config without fallbacks loads a 1-entry chain",
          chain == [{"provider": "gemini",
                     "model": "gemini-3.5-flash-lite",
                     "arabic_only": False}],
          "chain=%r" % (chain,))
    net = _FakeNet({"gemini": ("ok", "Gemini reply here")})
    with _temp_brain(cfg), _Env(
            GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=None,
            CEREBRAS_API_KEY=None, ZAKY_GEMINI_MODEL=None):
        reply, err = _run_respond(net, "hello")
    check("(e) respond() with no fallbacks returns Gemini reply",
          reply == "Gemini reply here", "got %r" % reply)
    check("(e) stderr logs gemini as the provider",
          "[brain] provider: gemini/gemini-3.5-flash-lite" in err,
          "stderr was %r" % err)
    check("(e) no other provider was contacted",
          len(net.seen) == 1, "seen %d requests" % len(net.seen))


def test_f_ollama_skip_is_fast():
    t0 = time.monotonic()
    alive = zb._ollama_alive()  # real check, nothing on :11434 here
    dt = time.monotonic() - t0
    check("(f) Ollama liveness check is False when nothing runs",
          alive is False, "alive=%r" % alive)
    check("(f) liveness check is fast (< 5 s)",
          dt < 5, "took %.2fs" % dt)
    chain = {"provider": "gemini", "model": "gemini-3.5-flash-lite",
             "fallbacks": [{"provider": "ollama", "model": "qwen2.5:7b"}]}
    net = _FakeNet({"gemini": ("fail", 503)})
    t0 = time.monotonic()
    with _temp_brain(chain), _Env(
            GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=None,
            CEREBRAS_API_KEY=None, ZAKY_GEMINI_MODEL=None):
        reply, _err = _run_respond(net, "hello")
    dt = time.monotonic() - t0
    check("(f) full chain with dead Ollama returns fallback fast",
          reply == zb._FALLBACK_EN and dt < 5,
          "reply=%r took %.2fs" % (reply, dt))


def test_g_arabic_routing():
    # Arabic turn: Gemini 503, Groq gpt-oss-120b 429s -> Cerebras
    # answers (allam-2-7b is retired — no Arabic-only model remains
    # in the default chain).
    net = _FakeNet({
        "gemini": ("fail", 503),
        "groq": {"openai/gpt-oss-120b": ("fail", 429)},
        "cerebras": {"qwen-3-235b-a22b-instruct-2507":
                     ("ok", "Cerebras reply")},
    })
    with _temp_brain(FULL_CHAIN), _Env(
            GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=FAKE_KEY,
            CEREBRAS_API_KEY=FAKE_KEY, ZAKY_GEMINI_MODEL=None):
        reply, err = _run_respond(net, "أهلاً، إزيك؟ عامل إيه النهاردة؟")
    check("(g) Arabic turn falls through Groq 120b 429 -> Cerebras",
          reply == "Cerebras reply"
          and "[brain] provider: cerebras/qwen-3-235b-a22b-instruct-2507"
          in err,
          "reply=%r stderr=%r" % (reply, err))
    # arabic_only flag: with gpt-oss-20b marked arabic_only, an
    # Arabic turn uses it after 120b 429s, an English turn skips it.
    net = _FakeNet({
        "gemini": ("fail", 503),
        "groq": {"openai/gpt-oss-120b": ("fail", 429),
                 "openai/gpt-oss-20b": ("ok", "أهلاً يا كريم!")},
    })
    with _temp_brain(FULL_CHAIN_ARABIC_ONLY), _Env(
            GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=FAKE_KEY,
            CEREBRAS_API_KEY=FAKE_KEY, ZAKY_GEMINI_MODEL=None):
        reply, err = _run_respond(net, "أهلاً، إزيك؟ عامل إيه النهاردة؟")
    check("(g) Arabic turn uses the arabic_only gpt-oss-20b entry",
          reply == "أهلاً يا كريم!"
          and "[brain] provider: groq/openai/gpt-oss-20b" in err,
          "reply=%r stderr=%r" % (reply, err))
    net = _FakeNet({
        "gemini": ("fail", 503),
        "groq": {"openai/gpt-oss-120b": ("fail", 429)},
        "cerebras": {"qwen-3-235b-a22b-instruct-2507":
                     ("ok", "Cerebras reply")},
    })
    with _temp_brain(FULL_CHAIN_ARABIC_ONLY), _Env(
            GOOGLE_API_KEY=FAKE_KEY, GROQ_API_KEY=FAKE_KEY,
            CEREBRAS_API_KEY=FAKE_KEY, ZAKY_GEMINI_MODEL=None):
        reply, err = _run_respond(net, "hello, how are you?")
    check("(g) English turn skips arabic_only gpt-oss-20b, "
          "Cerebras answers",
          reply == "Cerebras reply"
          and "openai/gpt-oss-20b" not in net.hit_models(),
          "reply=%r models hit=%r" % (reply, net.hit_models()))


def test_h_invalid_entries_skipped():
    cfg = {"provider": "gemini", "model": "gemini-3.5-flash-lite",
           "fallbacks": [
               {"provider": "mars", "model": "x"},
               {"provider": "groq", "model": "not-a-model"},
               {"provider": "ollama", "model": ""},
               {"provider": "cerebras",
                "model": "qwen-3-235b-a22b-instruct-2507"},
               {"provider": "groq",
                "model": "openai/gpt-oss-120b"},
               {"provider": "groq",
                "model": "openai/gpt-oss-120b"},  # duplicate
           ]}
    with _temp_brain(cfg):
        chain = zb._load_chain()
    check("(h) invalid + duplicate entries skipped, valid kept",
          chain == [
              {"provider": "gemini", "model": "gemini-3.5-flash-lite",
               "arabic_only": False},
              {"provider": "cerebras",
               "model": "qwen-3-235b-a22b-instruct-2507",
               "arabic_only": False},
              {"provider": "groq", "model": "openai/gpt-oss-120b",
               "arabic_only": False},
          ],
          "chain=%r" % (chain,))
    # _load_model keeps its old contract (gemini/ollama only).
    with _temp_brain({"provider": "gemini",
                     "model": "gemini-3.5-flash-lite"}):
        check("(h) _load_model still returns (gemini, model)",
              zb._load_model() == ("gemini", "gemini-3.5-flash-lite"),
              "got %r" % (zb._load_model(),))


def main():
    test_a_gemini_fails_groq_succeeds()
    test_b_no_keys_skip_silently()
    test_c_tool_conversion_and_round()
    test_d_trimming()
    test_e_no_fallbacks_behaves_as_before()
    test_f_ollama_skip_is_fast()
    test_g_arabic_routing()
    test_h_invalid_entries_skipped()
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
