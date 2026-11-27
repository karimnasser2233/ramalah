import { NextResponse } from 'next/server';
import { runPython } from '@/lib/python-run';

// GET /api/admin[?probe=services|startup|disks|network|updates]
//   -> brain/admin_panel.py (Windows-only probes; elsewhere each probe
//      returns {available:false, reason:'not on Windows'} — never a crash).
export async function GET(request) {
  const probe = new URL(request.url).searchParams.get('probe') || 'status';
  const allowed = ['status', 'services', 'startup', 'disks', 'network', 'updates'];
  if (!allowed.includes(probe)) {
    return NextResponse.json({ ok: false, error: 'unknown probe' }, { status: 400 });
  }
  const r = await runPython('brain/admin_panel.py', [probe], '', 60000);
  if (r.data) return NextResponse.json(r.data);
  return NextResponse.json({ ok: false, error: r.error || 'admin panel unavailable' }, { status: 503 });
}
