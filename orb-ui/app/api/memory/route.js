import { NextResponse } from 'next/server';
import path from 'node:path';
import { BRAIN_DIR, readJson, writeJson } from '@/lib/dashboard-server';

// GET /api/memory -> { facts: [{text, added, source}] }
// POST /api/memory { fact } -> { ok: true, facts } (adds one fact)
// DELETE /api/memory { index } -> { ok: true, facts } (removes by index)
// Backing file: jarvis/brain/memory.json — object format shared with the
// brain's remember_fact / recall_facts tools (which tolerate string facts
// on read, but this route always writes objects). Cap 200 facts, oldest
// dropped — same rule as the brain.
// This route never reads or returns .env or token values.

const FILE = path.join(BRAIN_DIR, 'memory.json');
const MAX_FACT_LEN = 500;
const MAX_FACTS = 200;

// Credential-looking strings are rejected. Rule (keep it narrow so real
// facts are never blocked): reject if the text
//   (a) is longer than 40 chars AND has no spaces AND mixes letters and digits
//       (looks like a token/key, e.g. a long base64 blob), OR
//   (b) contains "sk-" (OpenAI-style key), OR
//   (c) contains "AIza" (Google API key prefix), OR
//   (d) starts with "AQ." (Google OAuth refresh-token prefix).
function looksLikeCredential(text) {
  if (text.includes('sk-') || text.includes('AIza')) return true;
  if (text.startsWith('AQ.')) return true;
  if (text.length > 40 && !/\s/.test(text) && /[A-Za-z]/.test(text) && /\d/.test(text)) {
    return true;
  }
  return false;
}

function loadFacts() {
  const data = readJson(FILE, { facts: [] });
  if (!Array.isArray(data.facts)) return [];
  // Normalize: object facts pass through; legacy string facts become objects.
  return data.facts
    .map((f) => {
      if (typeof f === 'string') return { text: f, added: '', source: 'legacy' };
      if (f && typeof f.text === 'string') {
        return { text: f.text, added: String(f.added || ''), source: String(f.source || '') };
      }
      return null;
    })
    .filter(Boolean);
}

function saveFacts(facts) {
  writeJson(FILE, { facts: facts.slice(-MAX_FACTS) });
}

export async function GET() {
  return NextResponse.json({ facts: loadFacts() });
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json — أرسل JSON صحيح' }, { status: 400 });
  }
  const fact = String(body.fact || '').trim();
  if (!fact) {
    return NextResponse.json({ error: 'empty fact — اكتب حقيقة أولاً' }, { status: 400 });
  }
  if (fact.length > MAX_FACT_LEN) {
    return NextResponse.json(
      { error: `fact too long (max ${MAX_FACT_LEN} chars) — الحقيقة أطول من ${MAX_FACT_LEN} حرف` },
      { status: 400 },
    );
  }
  if (looksLikeCredential(fact)) {
    return NextResponse.json(
      { error: 'looks like a key/token — لن أحفظ مفاتيح أو رموزاً هنا' },
      { status: 400 },
    );
  }
  const facts = loadFacts();
  facts.push({ text: fact, added: new Date().toISOString().slice(0, 10), source: 'dashboard' });
  saveFacts(facts);
  return NextResponse.json({ ok: true, facts: loadFacts() });
}

export async function DELETE(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json — أرسل JSON صحيح' }, { status: 400 });
  }
  const index = Number(body.index);
  const facts = loadFacts();
  if (!Number.isInteger(index) || index < 0 || index >= facts.length) {
    return NextResponse.json({ error: 'invalid index — رقم الحقيقة غير صحيح' }, { status: 400 });
  }
  facts.splice(index, 1);
  saveFacts(facts);
  return NextResponse.json({ ok: true, facts: loadFacts() });
}
