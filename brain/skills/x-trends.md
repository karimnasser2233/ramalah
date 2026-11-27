---
name: x-trends
description: >
  Sherif's free X-trends lane — real-time topics from X via free web
  search (NO paid X API). Trigger when Sherif (researcher) needs
  what's trending on X / Twitter today, or what's being said about a
  topic on X.
version: 1.0.0
status: wired to brain/x_trends.py — free substitute for Grok's x_search
---

# x-trends skill (Sherif's free research lane)

## What this is — and what it is NOT

Grok's unique edge is real-time X data (xAI `x_search`: $5/1,000
posts, $10/1,000 profiles). That tool is **paid and is NOT used** —
the $0 rule is absolute. This skill is the **free substitute**:
Sherif reads X trends/topics through Ramalah's existing free web
search (public results, no X account, no X developer app, no login
scraping). It is weaker than the paid tool — no live post stream,
no profile lookup, web results lag and are rate-limited — and this
file says so plainly so nobody mistakes a web-search headline for
live X data.

## How Sherif uses it (brain/x_trends.py)

- `search_trends(query, search_fn=None)` — topics for one query.
  `search_fn` is the brain's own `web_search` when called from the
  brain; in tests a stub. Default (no brain): stdlib DuckDuckGo-lite
  search, no key. Returns `{ok, query, topics: [{title, url,
  snippet}], source}`. An empty result is reported as empty — never
  invent a trend.
- `daily_trends()` — one short Arabic brief for the Morning Brief
  ("𝕏 ترندات X اليوم (من البحث المجاني): …"). The brief always
  carries the caveat line: these are public web-search headlines,
  not a live X post stream.

## Rules

- Never claim a trend is "live on X right now" — say where it came
  from ("من البحث المجاني") and when.
- Never present a web-search headline as a post count, a view count,
  or a sentiment score — the free lane has none of those.
- If the search returns nothing, say "ترندات X غير متاحة الآن" and
  move on — do not retry in a loop, do not pay for the X API.
- Arabic + English queries both work (`_DEFAULT_QUERIES` covers
  "X trending topics today" and "ترند تويتر اليوم").

## Wiring (patch — Batch A owns brain/team.py)

Sherif's agent file (`brain/agents/sherif.json` in the setup-all
tree; the dev tree still seeds `scout/tom/eva/sarah` — see the
Batch F report) gains this skill in its `skills` list:
`"x-trends"`, and its system prompt gains one line: "For real-time
topics on X, use the x-trends skill (free web search); never use
the paid X API." Delegation stays through `brain/team.py` —
`delegate_to("sherif", ...)` — no new delegation path.
