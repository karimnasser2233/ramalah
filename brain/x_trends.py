# -*- coding: utf-8 -*-
"""Ramalah — X trends via free web search, for Sherif (#163).

Grok's real edge is real-time X data. The paid tool (xAI x_search:
$5/1,000 posts, $10/1,000 profiles) is NOT usable for $0, so this
is the FREE substitute: read X trends/topics via Ramalah's existing
free web search. Weaker than the paid tool (no real-time post
stream, no profile lookup, web results lag and are rate-limited),
but it closes part of the gap for free — Sherif uses it for
real-time topics when researching.

NO paid X API. NO X account, NO X developer app, NO scraping of
x.com behind a login. Only public web-search results (DuckDuckGo
lite HTML, stdlib, no key) or an injected search_fn (the brain's
own web_search) — the same lane Ramalah already uses for everything
else. When the search returns nothing, the module says so plainly
instead of inventing trends.
"""

import json
import re
import sys
import urllib.parse
import urllib.request

_DEFAULT_QUERIES = [
    "X trending topics today",
    "ترند تويتر اليوم",
    "X trends Egypt today",
]


def _ddg_lite_search(query, max_results=5):
    """Public DuckDuckGo-lite search, stdlib only, no key."""
    url = ("https://lite.duckduckgo.com/lite/?q="
           + urllib.parse.quote(str(query or "")))
    req = urllib.request.Request(url, headers={"User-Agent": "zaky/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "web search failed: %s" % exc}
    links = re.findall(
        r'class="result-link"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', html)
    snippets = re.findall(
        r'class="result-snippet"[^>]*>(.*?)</td>', html)
    results = []
    for i, (href, title) in enumerate(links[:max_results]):
        title = re.sub(r"<[^>]+>", "", title).strip()
        snippet = ""
        if i < len(snippets):
            snippet = re.sub(r"<[^>]+>", "", snippets[i]).strip()
        results.append({"title": title, "url": href, "snippet": snippet})
    return {"ok": True, "results": results}


def search_trends(query="", search_fn=None, max_results=5):
    """X trends/topics for `query` via free web search.

    search_fn(query) -> {"ok": bool, "results": [{title, url,
    snippet}]} — inject the brain's web_search, or a stub in tests.
    Default: the stdlib DuckDuckGo-lite search above.
    Returns {"ok", "query", "topics": [...], "source": ...}.
    A topic is {title, url, snippet}. No invented trends: an empty
    result set is reported as empty.
    """
    query = (query or "").strip() or "X trending topics today"
    fn = search_fn or _ddg_lite_search
    try:
        raw = fn(query, max_results=max_results) \
            if fn is _ddg_lite_search else fn(query)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "query": query, "topics": [],
                "error": "trend search failed: %s" % exc}
    if isinstance(raw, str):
        return {"ok": True, "query": query,
                "topics": [{"title": raw, "url": "", "snippet": ""}],
                "source": "brain web_search (text)"}
    if not isinstance(raw, dict) or not raw.get("ok"):
        return {"ok": False, "query": query, "topics": [],
                "error": (raw or {}).get("error", "search returned nothing")}
    results = raw.get("results") or []
    topics = []
    for r in results[:max_results]:
        if isinstance(r, str):
            topics.append({"title": r, "url": "", "snippet": ""})
        elif isinstance(r, dict):
            topics.append({"title": r.get("title", "") or r.get("text", ""),
                           "url": r.get("url", "") or r.get("link", ""),
                           "snippet": r.get("snippet", "") or ""})
    return {"ok": True, "query": query, "topics": topics,
            "source": "free web search (NOT the paid X API — no "
                      "real-time X post stream)"}


def daily_trends(search_fn=None):
    """One short Arabic brief of today's X topics (Morning Brief lane)."""
    topics = []
    errors = []
    for q in _DEFAULT_QUERIES[:2]:
        result = search_trends(q, search_fn=search_fn, max_results=5)
        if result.get("ok"):
            topics.extend(result.get("topics") or [])
        else:
            errors.append(result.get("error", ""))
    seen, unique = set(), []
    for t in topics:
        key = (t.get("title") or "").lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(t)
    if not unique:
        return {"ok": False, "topics": [],
                "lines": ["𝕏 ترندات X غير متاحة الآن — "
                          + (errors[0] if errors else "لا نتائج من البحث المجاني."),
                          "ملاحظة: البحث المجاني أضعف من أداة X المدفوعة ($5/1,000 منشور) — لا يُستخدم المدفوع أبداً."],
                "source": "free web search"}
    lines = ["𝕏 ترندات X اليوم (من البحث المجاني):"]
    for t in unique[:5]:
        lines.append("• %s" % (t.get("title") or "")[:100])
    lines.append("ملاحظة: هذه عناوين من البحث العام، وليست بث منشورات X لحظياً.")
    return {"ok": True, "topics": unique[:5], "lines": lines,
            "source": "free web search (NOT the paid X API)"}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Ramalah X trends (free web search, no paid X API).")
    ap.add_argument("--query", default="")
    ap.add_argument("--daily", action="store_true")
    args = ap.parse_args(argv)
    if args.daily:
        print(json.dumps(daily_trends(), ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(search_trends(args.query), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
