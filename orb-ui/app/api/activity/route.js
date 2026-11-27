import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { JARVIS_ROOT } from '@/lib/dashboard-server';

// GET /api/activity?limit=100 -> last N lines of the control activity log
// (control/actions.log; falls back to control/activity.log). Newest last.
// Absent log -> empty list, never a crash.
export async function GET(request) {
  const limit = Math.max(1, Math.min(500, Number(new URL(request.url).searchParams.get('limit') || 100)));
  const candidates = ['control/actions.log', 'control/activity.log'].map((r) => path.join(JARVIS_ROOT, r));
  const file = candidates.find((f) => fs.existsSync(f));
  if (!file) return NextResponse.json({ entries: [], file: null, note: 'No control activity log found yet.' });
  try {
    const lines = fs.readFileSync(file, 'utf-8').split(/\r?\n/).filter(Boolean).slice(-limit);
    return NextResponse.json({ entries: lines, file: path.relative(JARVIS_ROOT, file), count: lines.length });
  } catch (e) {
    return NextResponse.json({ entries: [], file: null, error: String(e.message || e) }, { status: 500 });
  }
}
