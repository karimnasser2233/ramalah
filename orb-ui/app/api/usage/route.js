import { NextResponse } from 'next/server';
import path from 'node:path';
import { BRAIN_DIR, readJson } from '@/lib/dashboard-server';

// GET /api/usage -> Batch A contract:
//   {"providers":[{"id","calls_today","quota","budget_pct","status":"green|amber|red"}], "updated_at":"..."}
// Reads brain/usage.json (written by Batch A's usage logger). If the file
// is absent (Batch A not landed yet) returns empty providers — never crashes.
// status is derived from budget_pct when the file omits it: >=100 red, >=80 amber.
const USAGE_FILE = path.join(BRAIN_DIR, 'usage.json');

function light(p) {
  if (p.status === 'green' || p.status === 'amber' || p.status === 'red') return p.status;
  const pct = Number(p.budget_pct ?? (p.quota ? (100 * (p.calls_today || 0)) / p.quota : 0));
  if (pct >= 100) return 'red';
  if (pct >= 80) return 'amber';
  return 'green';
}

export async function GET() {
  const data = readJson(USAGE_FILE, null);
  if (!data || !Array.isArray(data.providers)) {
    return NextResponse.json({ providers: [], updated_at: null,
      note: 'No usage data yet — brain/usage.json is written by the usage logger (Batch A).' });
  }
  const providers = data.providers.map((p) => ({
    id: String(p.id || 'unknown'),
    calls_today: Number(p.calls_today || 0),
    quota: p.quota == null ? null : Number(p.quota),
    budget_pct: Number(p.budget_pct ?? (p.quota ? (100 * (p.calls_today || 0)) / p.quota : 0)),
    status: light(p),
  }));
  return NextResponse.json({ providers, updated_at: data.updated_at || null });
}
