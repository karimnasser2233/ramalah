import { NextResponse } from 'next/server';
import { runPython } from '@/lib/python-run';

// /api/satellites — Batch G #183.
// GET  -> list registered satellites (registry only, no secrets).
// POST { action:'create-code', name }          -> one-time pairing code (10 min, single use)
// POST { action:'remove', id }                 -> remove a satellite
// POST { action:'status', id }                 -> poll the satellite's /api/supervisor
// POST { action:'call', id, path, method }     -> remote supervisor call on a satellite
// POST { action:'join', code, name, secret, url }  (called BY a satellite)
//      -> validates + consumes the code, registers the satellite
//         (secret stored DPAPI-encrypted on this machine, hash in registry).
// The join call carries the shared secret over LAN HTTP — LAN-only by
// design; never expose this route to the internet.
export async function GET() {
  const r = await runPython('brain/satellite.py', ['list']);
  if (r.data) return NextResponse.json(r.data);
  return NextResponse.json({ ok: false, error: r.error || 'satellite module unavailable' }, { status: 503 });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  const action = String(body.action || '');
  if (action === 'create-code') {
    const name = String(body.name || 'satellite').trim() || 'satellite';
    const r = await runPython('brain/satellite.py', ['create-code', '--name', name]);
    if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 400 });
    return NextResponse.json({ ok: false, error: r.error || 'create-code failed' }, { status: 503 });
  }
  if (action === 'remove') {
    const r = await runPython('brain/satellite.py', ['remove', '--id', String(body.id || '')]);
    if (r.data) return NextResponse.json(r.data);
    return NextResponse.json({ ok: false, error: r.error || 'remove failed' }, { status: 503 });
  }
  if (action === 'status') {
    const r = await runPython('brain/satellite.py', ['status', '--id', String(body.id || '')], '', 30000);
    if (r.data) return NextResponse.json(r.data);
    return NextResponse.json({ ok: false, error: r.error || 'satellite unreachable' }, { status: 502 });
  }
  if (action === 'call') {
    const r = await runPython('brain/satellite.py', ['call', '--id', String(body.id || ''),
      '--path', String(body.path || '/api/supervisor'), '--method', String(body.method || 'GET')], '', 30000);
    if (r.data) return NextResponse.json(r.data);
    return NextResponse.json({ ok: false, error: r.error || 'satellite call failed' }, { status: 502 });
  }
  if (action === 'join') {
    // Called by the satellite itself. The secret travels in the POST
    // body and is piped to satellite.py on stdin — never argv, never logged.
    const r = await runPython('brain/satellite.py', ['join-accept'], JSON.stringify(body), 15000);
    if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 403 });
    return NextResponse.json({ ok: false, error: r.error || 'join failed' }, { status: 503 });
  }
  return NextResponse.json({ ok: false, error: "action must be create-code|remove|status|call|join" }, { status: 400 });
}
