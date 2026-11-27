import { NextResponse } from 'next/server';
import path from 'node:path';
import { BRAIN_DIR, readJson } from '@/lib/dashboard-server';
import { runPython } from '@/lib/python-run';

// GET /api/frozen -> Batch D's emergency-stop state (#174).
//   Reads brain/selfdev_freeze.json (written by brain/freeze.py):
//   {frozen, frozen_at, frozen_by, reason, unfrozen_at, unfrozen_by}.
//   Absent file -> {frozen:false} (never frozen). The dashboard banner
//   polls this; while frozen it shows a red banner + Unfreeze button.
// POST /api/frozen {action:'freeze'|'unfreeze', reason?, source?}
//   -> runs `python brain/freeze.py --freeze/--unfreeze` (Batch D's CLI).
const FREEZE_FILE = path.join(BRAIN_DIR, 'selfdev_freeze.json');

export async function GET() {
  const data = readJson(FREEZE_FILE, null);
  if (!data) return NextResponse.json({ frozen: false });
  return NextResponse.json({
    frozen: !!data.frozen,
    frozen_at: data.frozen_at || null,
    frozen_by: data.frozen_by || null,
    reason: data.reason || '',
    unfrozen_at: data.unfrozen_at || null,
    unfrozen_by: data.unfrozen_by || null,
  });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  const action = String(body.action || '');
  if (action !== 'freeze' && action !== 'unfreeze') {
    return NextResponse.json({ ok: false, error: "action must be freeze|unfreeze" }, { status: 400 });
  }
  const args = [`--${action}`, '--json'];
  if (action === 'freeze' && body.reason) args.push('--reason', String(body.reason));
  args.push('--source', 'dashboard');
  const r = await runPython('brain/freeze.py', args, '', 30000);
  if (r.data) return NextResponse.json(r.data);
  if (r.ok) return NextResponse.json({ ok: true, frozen: action === 'freeze', raw: r.raw });
  return NextResponse.json({ ok: false, error: r.error || 'freeze command failed', raw: r.raw }, { status: 503 });
}
