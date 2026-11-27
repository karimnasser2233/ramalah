import { NextResponse } from 'next/server';
import { runPython } from '@/lib/python-run';

// /api/privacy — Batch G v3 #49.
// POST { action:'forget', fact }            -> wipe one fact from memory.json
// POST { action:'status' }                  -> backend + fact count (no values)
// POST { action:'delete-all', confirm:'YES', passphrase? }
//      -> wipes all user state; with a passphrase an encrypted pre-wipe
//         backup is taken first. Code + vault snapshots are never touched.
// (Export-everything is a local zip download — the dashboard patch spec
// wires it to a file download, not to this route, so the zip never
// crosses the API as JSON.)
export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  const action = String(body.action || '');
  if (action === 'status') {
    const r = await runPython('brain/privacy.py', ['status']);
    if (r.data) return NextResponse.json(r.data);
    return NextResponse.json({ ok: false, error: r.error || 'privacy module unavailable' }, { status: 503 });
  }
  if (action === 'forget') {
    const fact = String(body.fact || '').trim();
    if (!fact) return NextResponse.json({ ok: false, error: 'fact is required' }, { status: 400 });
    const r = await runPython('brain/privacy.py', ['forget', '--fact', fact]);
    if (r.data) return NextResponse.json(r.data);
    return NextResponse.json({ ok: false, error: r.error || 'forget failed' }, { status: 503 });
  }
  if (action === 'delete-all') {
    if (body.confirm !== 'YES') {
      return NextResponse.json({ ok: false, error: 'delete-all needs confirm YES (dashboard confirm dialog)' }, { status: 400 });
    }
    const pw = String(body.passphrase || '');
    const args = ['delete-all', '--confirm', 'YES', ...(pw ? ['--passphrase-stdin'] : [])];
    const r = await runPython('brain/privacy.py', args, pw ? pw + '\n' : '', 120000);
    if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 400 });
    return NextResponse.json({ ok: false, error: r.error || 'delete failed' }, { status: 503 });
  }
  return NextResponse.json({ ok: false, error: "action must be forget|status|delete-all" }, { status: 400 });
}
