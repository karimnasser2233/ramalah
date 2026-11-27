import { NextResponse } from 'next/server';
import { runPython } from '@/lib/python-run';

// POST /api/undo { n?, dry_run? } -> control/undo.py undo [n] stdout JSON (#181).
// GET /api/undo -> journal (last 20) + vault snapshots, for the dashboard.
export async function GET() {
  const j = await runPython('control/undo.py', ['journal', '--limit', '20'], '', 30000);
  const s = await runPython('control/undo.py', ['snapshots'], '', 30000);
  return NextResponse.json({
    journal: Array.isArray(j.data) ? j.data : [],
    snapshots: Array.isArray(s.data) ? s.data : [],
  });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { body = {}; }
  const n = Math.max(1, parseInt(body.n, 10) || 1);
  const args = ['undo', String(n)];
  if (body.dry_run) args.push('--dry-run');
  const r = await runPython('control/undo.py', args, '', 60000);
  if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 409 });
  return NextResponse.json({ ok: false, error: r.error || r.raw || 'undo failed' }, { status: 503 });
}
