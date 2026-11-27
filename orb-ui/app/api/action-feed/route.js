import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { BRAIN_DIR } from '@/lib/dashboard-server';

// GET /api/action-feed — Batch G #178, live action feed.
//   ?format=json&limit=100 -> the last N events as JSON (one-shot).
//   (no format param)      -> Server-Sent Events: a new `data:` line the
//                             second an event lands in brain/action_feed.jsonl.
// The feed file is append-only; the SSE loop polls it once a second
// (cheap, local file) and only forwards lines it has not sent yet.
// Event format (see brain/action_feed.py): {ts, component, action,
// detail, target, ok, ms?}. Secrets are redacted at emit time.
const FEED_FILE = path.join(BRAIN_DIR, 'action_feed.jsonl');

function readTail(limit) {
  try {
    const lines = fs.readFileSync(FEED_FILE, 'utf-8').split('\n').filter(Boolean).slice(-limit);
    return lines.map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean);
  } catch { return []; }
}

function countLines() {
  try { return fs.readFileSync(FEED_FILE, 'utf-8').split('\n').filter(Boolean).length; } catch { return 0; }
}

export async function GET(request) {
  const params = new URL(request.url).searchParams;
  if (params.get('format') === 'json') {
    const limit = Math.max(1, Math.min(500, Number(params.get('limit') || 100)));
    return NextResponse.json({ events: readTail(limit) });
  }
  const encoder = new TextEncoder();
  let sent = countLines();
  let timer = null;
  const stream = new ReadableStream({
    start(controller) {
      controller.enqueue(encoder.encode(': zaky action feed\n\n'));
      timer = setInterval(() => {
        try {
          const lines = fs.readFileSync(FEED_FILE, 'utf-8').split('\n').filter(Boolean);
          for (let i = sent; i < lines.length; i++) {
            controller.enqueue(encoder.encode(`data: ${lines[i]}\n\n`));
          }
          sent = lines.length;
        } catch {}
      }, 1000);
    },
    cancel() {
      if (timer) clearInterval(timer);
    },
  });
  return new Response(stream, { headers: { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive' } });
}
