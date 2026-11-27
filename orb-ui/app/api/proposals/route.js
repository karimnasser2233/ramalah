import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { BRAIN_DIR, readJson, writeJson } from '@/lib/dashboard-server';

// GET /api/proposals -> { paused, proposals: [proposal JSONs, newest first] }
// POST /api/proposals { paused: true|false } -> { paused }
// (toggles the nightly self-upgrade pause flag)
// Backing files: jarvis/brain/proposals/proposal-*.json + paused.json.
// Read-only for proposals themselves — the dashboard never edits or
// applies a proposal; applying happens only in brain/self_upgrade.py.
// This route never reads or returns .env or token values.

const DIR = path.join(BRAIN_DIR, 'proposals');
const PAUSED_FILE = path.join(DIR, 'paused.json');

function loadPaused() {
  const data = readJson(PAUSED_FILE, { paused: false });
  return Boolean(data && data.paused);
}

function loadProposals() {
  let names = [];
  try {
    names = fs.readdirSync(DIR);
  } catch {
    return [];
  }
  const proposals = [];
  for (const name of names) {
    if (!name.startsWith('proposal-') || !name.endsWith('.json')) continue;
    const data = readJson(path.join(DIR, name), null);
    if (!data || typeof data !== 'object') continue;
    proposals.push({
      id: String(data.id || name.replace(/\.json$/, '')),
      title: String(data.title || ''),
      title_ar: String(data.title_ar || ''),
      description: String(data.description || ''),
      files: Array.isArray(data.files) ? data.files.map(String) : [],
      status: String(data.status || 'proposed'),
      created: String(data.created || ''),
      applied_at: String(data.applied_at || ''),
      error: String(data.error || ''),
    });
  }
  // Newest first (by created, then by id as a tiebreak).
  proposals.sort((a, b) => {
    if (a.created !== b.created) return b.created.localeCompare(a.created);
    return b.id.localeCompare(a.id);
  });
  return proposals;
}

export async function GET() {
  return NextResponse.json({ paused: loadPaused(), proposals: loadProposals() });
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json — أرسل JSON صحيح' }, { status: 400 });
  }
  if (typeof body.paused !== 'boolean') {
    return NextResponse.json(
      { error: 'paused must be true or false — أرسل paused: true أو false' },
      { status: 400 },
    );
  }
  writeJson(PAUSED_FILE, { paused: body.paused });
  return NextResponse.json({ paused: loadPaused() });
}
