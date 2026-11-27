"""Semantic answer cache (v3 #6) — zero-cost repeats.

Identical or near-identical questions are answered from a local
SQLite cache instead of calling any API. Each question is embedded
with the local Ollama ``nomic-embed-text`` model when the Ollama
server is up; when it is not (or the embedding call fails), a local
hash-based fallback matches on normalized text + token overlap —
the cache NEVER requires network and NEVER requires a key.

Rules:
* Only VERIFIED answers are reused (``verified=1``). A cached
  answer that was never verified is stored but never served.
* Strong match only: embedding cosine >= 0.92, or (fallback path)
  normalized-text equality / token Jaccard >= 0.90. Weak matches
  still call the API and then cache the new answer.
* Embeddings are stored as JSON blobs next to the row so a later
  lookup can compare without re-embedding the stored question.
* Storage: ``brain/semantic_cache.db`` (SQLite, stdlib). Override
  with ``ZAKY_CACHE_DB`` (tests use a temp file).
* No message text leaves the machine: embeddings go to localhost
  Ollama only; the fallback path is pure local hashing.

API: ``lookup(question)`` -> dict or None; ``store(question,
answer, model, verified=True)``; ``stats()`` -> counts.
"""

import hashlib
import json
import math
import os
import re
import sqlite3
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_DB = os.path.join(_HERE, "semantic_cache.db")
_OLLAMA_EMBED_URL = "http://127.0.0.1:11434/api/embeddings"
_OLLAMA_MODEL = "nomic-embed-text"
_EMBED_THRESHOLD = 0.92
_JACCARD_THRESHOLD = 0.90

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_norm TEXT UNIQUE NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    verified INTEGER NOT NULL DEFAULT 1,
    embedding TEXT NOT NULL DEFAULT '',
    hits INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL DEFAULT (datetime('now')),
    updated TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_cache_verified ON cache (verified);
"""


def _db_path():
    override = os.environ.get("ZAKY_CACHE_DB", "").strip()
    return override or _DEFAULT_DB


def _connect():
    path = _db_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    # executescript, not execute: _SCHEMA is two statements
    # (CREATE TABLE + CREATE INDEX) and execute() would raise
    # "You can only execute one statement at a time", silently
    # breaking every store/lookup (found by smoke test 27 Nov 2026).
    conn.executescript(_SCHEMA)
    conn.commit()
    return conn


def normalize(text):
    """Lowercase, strip punctuation, collapse whitespace."""
    text = str(text or "").lower()
    text = re.sub(r"[^\w\u0600-\u06ff\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokens(text):
    return set(normalize(text).split())


def _jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _embed_ollama(text):
    """Embedding via local Ollama, or None when unavailable.

    Localhost only, 5 s timeout. Any failure (no server, no model,
    timeout, bad reply) returns None — the caller falls back to the
    hash path. Never raises.
    """
    try:
        body = json.dumps({"model": _OLLAMA_MODEL,
                           "prompt": text}).encode("utf-8")
        req = urllib.request.Request(
            _OLLAMA_EMBED_URL, data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        vec = data.get("embedding")
        if isinstance(vec, list) and vec and all(
                isinstance(x, (int, float)) for x in vec):
            return [float(x) for x in vec]
    except Exception:  # noqa: BLE001 — Ollama down is normal
        pass
    return None


def _hash_vec(text):
    """Deterministic pseudo-embedding from SHA-256 (fallback only).

    Used ONLY as a stable fingerprint for exact matching, never as
    a similarity vector — the fallback path compares token sets,
    not this vector.
    """
    digest = hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()
    return digest


def _cosine(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def store(question, answer, model="", verified=True):
    """Store (or refresh) one Q&A pair. Never raises.

    Verified answers are the only ones lookup() will serve.
    Re-storing the same normalized question updates the answer,
    model, verified flag and embedding.
    """
    try:
        question = str(question or "").strip()
        answer = str(answer or "").strip()
        if not question or not answer:
            return False
        vec = _embed_ollama(question)
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO cache (question_norm, question, answer,"
                " model, verified, embedding, hits, updated)"
                " VALUES (?, ?, ?, ?, ?, ?, 0, datetime('now'))"
                " ON CONFLICT(question_norm) DO UPDATE SET"
                " question=excluded.question, answer=excluded.answer,"
                " model=excluded.model, verified=excluded.verified,"
                " embedding=excluded.embedding,"
                " updated=datetime('now')",
                (normalize(question), question, answer,
                 str(model or ""), 1 if verified else 0,
                 json.dumps(vec) if vec else ""))
            conn.commit()
        finally:
            conn.close()
        return True
    except Exception:  # noqa: BLE001 — cache never breaks the brain
        return False


def lookup(question, threshold=_EMBED_THRESHOLD):
    """Strong-match lookup. Returns a dict or None. Never raises.

    Dict: {"answer", "model", "score", "verified", "question"}.
    Only verified rows are served. Embedding cosine >= threshold
    wins; without embeddings, normalized equality or token Jaccard
    >= 0.90 wins. A hit bumps the row's hit counter.
    """
    try:
        question = str(question or "").strip()
        if not question:
            return None
        norm = normalize(question)
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT question, answer, model, embedding, hits"
                " FROM cache WHERE verified = 1").fetchall()
        finally:
            conn.close()
        if not rows:
            return None
        # Exact normalized match first (free, always right).
        for q, a, m, _e, _h in rows:
            if normalize(q) == norm:
                _bump(norm)
                return {"answer": a, "model": m, "score": 1.0,
                        "verified": True, "question": q}
        vec = _embed_ollama(question)
        best = None
        qtok = _tokens(question)
        for q, a, m, emb, _h in rows:
            score = 0.0
            if vec and emb:
                try:
                    stored = json.loads(emb)
                except ValueError:
                    stored = None
                if isinstance(stored, list) and stored:
                    score = _cosine(vec, stored)
                    if score >= threshold:
                        if best is None or score > best[0]:
                            best = (score, q, a, m)
                        continue
            jac = _jaccard(qtok, _tokens(q))
            if jac >= _JACCARD_THRESHOLD and (
                    best is None or jac > best[0]):
                best = (jac, q, a, m)
        if best is not None:
            _bump(normalize(best[1]))
            return {"answer": best[2], "model": best[3],
                    "score": round(best[0], 3),
                    "verified": True, "question": best[1]}
        return None
    except Exception:  # noqa: BLE001
        return None


def _bump(question_norm):
    """Increment the hit counter for one row. Best-effort."""
    try:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE cache SET hits = hits + 1,"
                " updated = datetime('now') WHERE question_norm = ?",
                (question_norm,))
            conn.commit()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass


def stats():
    """Cache counts. Never raises."""
    try:
        conn = _connect()
        try:
            total = conn.execute(
                "SELECT COUNT(*) FROM cache").fetchone()[0]
            verified = conn.execute(
                "SELECT COUNT(*) FROM cache WHERE verified = 1"
                ).fetchone()[0]
            hits = conn.execute(
                "SELECT COALESCE(SUM(hits), 0) FROM cache").fetchone()[0]
        finally:
            conn.close()
        return {"entries": int(total), "verified": int(verified),
                "total_hits": int(hits)}
    except Exception:  # noqa: BLE001
        return {"entries": 0, "verified": 0, "total_hits": 0}


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        print("store:", store("What time is it?", "The time is 14:30.",
                              model="test", verified=True))
        print("lookup exact:",
              lookup("What time is it?"))
        print("lookup near:",
              lookup("what time is it"))
        print("lookup miss:", lookup("What is the price of gold?"))
        print("store unverified:",
              store("Secret question?", "Secret answer.",
                    model="test", verified=False))
        print("lookup unverified (must be None):",
              lookup("Secret question?"))
        print("stats:", stats())
    else:
        print(json.dumps(stats(), ensure_ascii=False))
