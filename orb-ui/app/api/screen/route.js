import { NextResponse } from 'next/server';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { JARVIS_ROOT } from '@/lib/dashboard-server';
import { runPython } from '@/lib/python-run';

// GET /api/screen — Batch G #177, live laptop-screen mirror (PiP).
// Takes one screenshot via Batch B's control loop
// (control/zaky_control.py --action gui_screenshot --path <tmp>) and
// returns { image: 'data:image/png;base64,...', took_ms, at }.
// The dashboard polls it at ~2 fps. HONEST LIMITS, documented on the
// panel: this is a screenshot slideshow, NOT video — ~2 fps, ~300-800 ms
// latency per frame, and each frame costs one pyautogui screenshot.
// On a machine without a GUI session (or without pyautogui) it returns
// 503 with the reason instead of a fake frame. No recording is kept:
// the temp file is deleted after the response is built.
export async function GET() {
  const started = Date.now();
  const tmp = path.join(os.tmpdir(), `zaky-screen-${Date.now()}.png`);
  const r = await runPython('control/zaky_control.py',
    ['--action', 'gui_screenshot', '--path', tmp], '', 20000);
  if (!r.ok || !fs.existsSync(tmp)) {
    try { fs.unlinkSync(tmp); } catch {}
    return NextResponse.json({ ok: false, error: (r.raw || r.error || 'screenshot failed').slice(0, 300),
      note: 'Screen mirror needs a GUI session + pyautogui on the laptop (Batch B control loop).' }, { status: 503 });
  }
  try {
    const image = `data:image/png;base64,${fs.readFileSync(tmp).toString('base64')}`;
    return NextResponse.json({ ok: true, image, took_ms: Date.now() - started, at: new Date().toISOString(),
      note: 'Screenshot slideshow at ~2 fps — not video. Latency is one screenshot round-trip.' });
  } finally {
    try { fs.unlinkSync(tmp); } catch {}
  }
}
