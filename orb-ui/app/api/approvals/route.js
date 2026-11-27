import { NextResponse } from 'next/server';
import { runPython } from '@/lib/python-run';

// GET /api/approvals -> { approvals: [...] } (pending only, Batch D contract PS-12).
// POST /api/approvals { action: 'approve'|'reject', id, reason? } -> the decided entry.
// Payments (kind: 'payment') are refused outright — they are never approvable.
export async function GET() {
  const r = await runPython('brain/approval_inbox.py', ['--list', '--json'], '', 30000);
  if (Array.isArray(r.data)) return NextResponse.json({ approvals: r.data });
  return NextResponse.json({ approvals: [], error: r.error || 'approvals unavailable' });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  const action = String(body.action || '');
  const id = String(body.id || '').trim();
  if (action !== 'approve' && action !== 'reject') {
    return NextResponse.json({ ok: false, error: 'action must be approve|reject' }, { status: 400 });
  }
  if (!id) return NextResponse.json({ ok: false, error: 'missing id' }, { status: 400 });
  // Refuse payment-kind entries outright (defense in depth — the backend
  // never queues payments, so such an entry should not exist at all).
  const list = await runPython('brain/approval_inbox.py', ['--list', '--json'], '', 30000);
  const entry = Array.isArray(list.data) ? list.data.find((e) => e && e.id === id) : null;
  if (entry && entry.kind === 'payment') {
    return NextResponse.json({ ok: false, error: 'payments are never approvable' }, { status: 400 });
  }
  if (!entry) {
    return NextResponse.json({ ok: false, error: 'unknown or not pending' }, { status: 404 });
  }
  const args = [`--${action}`, id, '--by', 'Karim'];
  if (body.reason) args.push('--reason', String(body.reason));
  const r = await runPython('brain/approval_inbox.py', args, '', 30000);
  if (!r.ok) return NextResponse.json({ ok: false, error: r.error || r.raw || 'decision failed' }, { status: 409 });
  // list_pending() only returns pending entries, so the decided entry no
  // longer appears there — report the decision on the pre-decision entry.
  return NextResponse.json({
    ok: true,
    id,
    action,
    entry: { ...entry, status: action === 'approve' ? 'approved' : 'rejected' },
  });
}
