import { NextResponse } from 'next/server';
import { runPython } from '@/lib/python-run';

// GET /api/metrics — business metrics (item 189): today / 7d / 30d
// aggregates from the local SQLite event log (business/metrics.py).
// Response time, enquiries/day, viewings booked, orders, re-engaged
// leads, per-channel volume. Empty log returns zeros with a note —
// never invented numbers. (Provider quota is /api/usage, #42.)

export async function GET() {
  const res = await runPython('business/metrics.py', ['--summary-json'], '', 30000);
  if (!res.ok || !res.data) {
    return NextResponse.json(
      { ok: false, total_events: 0,
        note: 'Business metrics unavailable — ' + (res.error || 'python failed') },
      { status: 502 });
  }
  return NextResponse.json(res.data);
}
