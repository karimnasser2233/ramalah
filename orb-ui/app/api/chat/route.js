import { NextResponse } from 'next/server';
import { mockReply } from '@/lib/mock';

// POST /api/chat  { message, lang } -> { reply, mode, state }
// Hook point for the brain (component 1).
//   - If BRAIN_URL is set (e.g. http://localhost:8000/chat), the request is
//     proxied there and mode is 'live'.
//   - Otherwise the built-in mock responder answers and mode is 'demo'.
// No API keys, no external services. See PROTOCOL.md.
// GET /api/chat -> { mode } — lets the UI show LIVE on load instead of
// waiting for the first message. Probes the brain server's health endpoint
// (the origin of BRAIN_URL, e.g. http://localhost:8000/) with a short
// timeout; no message is sent and no reply is generated.
export async function GET() {
  const brainUrl = process.env.BRAIN_URL || '';
  if (!brainUrl) {
    return NextResponse.json({ mode: 'demo' });
  }
  try {
    const healthUrl = new URL(brainUrl).origin + '/';
    const res = await fetch(healthUrl, { signal: AbortSignal.timeout(3000) });
    return NextResponse.json({ mode: res.ok ? 'live' : 'demo' });
  } catch {
    return NextResponse.json({ mode: 'demo' });
  }
}

export async function POST(request) {
  // PWA pairing (#158): requests from outside localhost must carry a
  // live pairing code (x-zaky-pair-code). Localhost (dashboard/orb on
  // the laptop) needs no code. See orb-ui/lib/pair-auth.js.
  const { isPairRequest } = await import('@/lib/pair-auth');
  const pair = isPairRequest(request);
  if (!pair.ok) {
    return NextResponse.json({ error: pair.error, mode: 'denied' }, { status: 403 });
  }
  let body = {};
  try {
    body = await request.json();
  } catch {
    body = {};
  }
  const message = String(body.message || '').slice(0, 2000);
  const lang = body.lang === 'ar' ? 'ar' : 'en';
  if (!message.trim()) {
    return NextResponse.json(
      { error: 'empty message', mode: 'demo' },
      { status: 400 },
    );
  }

  const brainUrl = process.env.BRAIN_URL || '';
  if (brainUrl) {
    try {
      const res = await fetch(brainUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, lang }),
        signal: AbortSignal.timeout(30000),
      });
      if (res.ok) {
        const data = await res.json();
        return NextResponse.json({
          reply: String(data.reply || data.text || ''),
          mode: 'live',
          state: data.state || 'speaking',
        });
      }
    } catch {
      // Brain unreachable — fall through to mock, stay honest about mode.
    }
  }

  return NextResponse.json({
    reply: mockReply(message, lang),
    mode: 'demo',
    state: 'speaking',
  });
}
