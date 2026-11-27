import { NextResponse } from 'next/server';
import path from 'node:path';
import { BRAIN_DIR, readJson, writeJson } from '@/lib/dashboard-server';

// GET /api/greeting -> { greeting }
// POST /api/greeting { greeting } -> saves brain/greeting.json (max 500 chars).
// The brain (calls/zaky_brain.py) uses this line as its first greeting.

const FILE = path.join(BRAIN_DIR, 'greeting.json');

export async function GET() {
  const cfg = readJson(FILE, { greeting: '' });
  return NextResponse.json({ greeting: String(cfg.greeting || '') });
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json' }, { status: 400 });
  }
  const greeting = String(body.greeting || '').trim().slice(0, 500);
  writeJson(FILE, { greeting });
  return NextResponse.json({ ok: true, greeting });
}
