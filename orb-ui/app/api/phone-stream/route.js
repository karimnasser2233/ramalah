import { NextResponse } from 'next/server';

// GET /api/phone-stream — Batch G #168, scrcpy live phone screen.
// REAL CONTRACT (Batch B, phone-control/scrcpy.md — landed):
//   `python phone-control/scrcpy.py serve [--port 8765]` runs a
//   localhost-only endpoint: GET /status (JSON), GET /frame.jpg
//   (latest JPEG still), GET /stream.mjpg (MJPEG multipart, ~2.5 fps),
//   POST /tap {x,y in 0-1000}. This route proxies /stream.mjpg to the
//   browser. If the serve endpoint is not running (scrcpy not started),
//   this route answers 503 {stream:'not-available'} and every consumer
//   (dashboard PiP, VR phone panel, lib/phone-stream.js) falls back to
//   /api/phone screenshot polling — and says so on the panel.
// HONEST LIMIT (from B's doc): the endpoint serves STILL FRAMES
// (~2-5 fps), NOT live low-latency video. The real-time view is the
// scrcpy window itself on the laptop. Never present the MJPEG stream
// as real-time video.
// Touch injection: taps go through /api/phone (tap/key, Batch B's ADB
// transport) — or POST /tap on :8765 with 0-1000 coords — never
// through this video route.
const SCRCPY_ENDPOINT = 'http://127.0.0.1:8765';

async function endpointUp() {
  try {
    const res = await fetch(`${SCRCPY_ENDPOINT}/status`, { signal: AbortSignal.timeout(2000) });
    return res.ok;
  } catch { return false; }
}

export async function GET() {
  if (!(await endpointUp())) {
    return NextResponse.json({ ok: false, stream: 'not-available',
      note: 'scrcpy frame endpoint is not running — start it with phone-control/scrcpy-launcher.bat (or: python phone-control/scrcpy.py serve). Consumers fall back to /api/phone screenshot polling.' }, { status: 503 });
  }
  try {
    const res = await fetch(`${SCRCPY_ENDPOINT}/stream.mjpg`);
    if (!res.ok || !res.body) {
      return NextResponse.json({ ok: false, stream: 'not-available', note: 'scrcpy endpoint answered but no stream body' }, { status: 503 });
    }
    return new Response(res.body, { headers: { 'Content-Type': 'multipart/x-mixed-replace; boundary=frame', 'Cache-Control': 'no-cache' } });
  } catch (e) {
    return NextResponse.json({ ok: false, stream: 'not-available', error: String(e.message || e) }, { status: 503 });
  }
}

export async function HEAD() {
  return new NextResponse(null, { status: (await endpointUp()) ? 200 : 503 });
}
