import { NextResponse } from 'next/server';
import crypto from 'node:crypto';
import { hashCode, loadPairing, savePairing, PAIR_CODE_TTL_MS } from '@/lib/pair-auth';

// /api/pair — Batch G #158, phone companion PWA pairing.
// GET  ?code=123456            -> { valid: true|false }
// GET  (no code)              -> list of live pairing codes (hashes + labels only, never codes)
// POST { action:'create', label? } -> { code, expires_at, pairing_url }
//      { action:'revoke', hash }   -> revokes one code
// The code itself is returned ONCE, at creation, for the dashboard to
// show as a QR code. Only its SHA-256 hash is stored (brain/pairing.json).
// Codes live 24 h. The PWA sends the code as x-zaky-pair-code.
export async function GET(request) {
  const code = new URL(request.url).searchParams.get('code') || '';
  const { codes } = loadPairing();
  const live = codes.filter((c) => c.expires_at > Date.now() && !c.revoked);
  if (code) {
    const hit = live.find((c) => c.hash === hashCode(code));
    return NextResponse.json({ valid: !!hit, label: hit ? hit.label || '' : '' });
  }
  return NextResponse.json({ codes: live.map((c) => ({ hash: c.hash.slice(0, 12) + '…', label: c.label || '', expires_at: c.expires_at })) });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  const action = String(body.action || '');
  if (action === 'revoke') {
    const hash = String(body.hash || '');
    const data = loadPairing();
    const hit = data.codes.find((c) => c.hash.startsWith(hash.replace(/…$/, '')));
    if (!hit) return NextResponse.json({ ok: false, error: 'code not found' }, { status: 404 });
    hit.revoked = true;
    savePairing(data);
    return NextResponse.json({ ok: true, revoked: true });
  }
  if (action === 'create') {
    const code = String(crypto.randomInt(100000, 1000000));
    const data = loadPairing();
    const expires_at = Date.now() + PAIR_CODE_TTL_MS;
    data.codes.push({ hash: hashCode(code), label: String(body.label || "Karim's phone"), created_at: Date.now(), expires_at, revoked: false });
    data.codes = data.codes.filter((c) => c.expires_at > Date.now());
    savePairing(data);
    const host = request.headers.get('host') || 'localhost:3000';
    return NextResponse.json({ ok: true, code, expires_at, pairing_url: `http://${host}/pwa?code=${code}` });
  }
  return NextResponse.json({ ok: false, error: "action must be create|revoke" }, { status: 400 });
}
