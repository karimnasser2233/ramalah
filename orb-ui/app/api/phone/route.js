import { NextResponse } from 'next/server';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { JARVIS_ROOT, PHONE_DIR, execFileAsync } from '@/lib/dashboard-server';

// POST /api/phone { action, ...args } -> runs the venv python
// phone-control/zaky_phones.py with an allowlisted action only.
// The dangerous "shell" action is NOT exposed here. Screenshot returns a
// base64 PNG data URI in the JSON response.

const PHONE_SERIAL = 'P2226H000067'; // Nothing Phone (1), used when devices.json is absent

const FIXED_ACTIONS = {
  battery: ['battery'],
  screenshot: ['screenshot'],
  lock: ['key', '26'], // power button — locks the screen
  unlock: ['unlock'],
  'screen-on': ['screen-on'],
  'screen-off': ['screen-off'],
};

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json' }, { status: 400 });
  }
  const action = String(body.action || '');
  let args = null;
  if (FIXED_ACTIONS[action]) {
    args = [...FIXED_ACTIONS[action]];
  } else if (action === 'open-app') {
    const pkg = String(body.package || '').trim();
    if (!/^[a-zA-Z][a-zA-Z0-9._]{2,120}$/.test(pkg)) {
      return NextResponse.json({ error: 'invalid package name' }, { status: 400 });
    }
    args = ['open-app', pkg];
  } else if (action === 'tap') {
    const x = Number(body.x);
    const y = Number(body.y);
    if (
      !Number.isInteger(x) ||
      !Number.isInteger(y) ||
      x < 0 ||
      y < 0 ||
      x > 3000 ||
      y > 3000
    ) {
      return NextResponse.json({ error: 'invalid tap coordinates' }, { status: 400 });
    }
    args = ['tap', String(x), String(y)];
  } else if (action === 'key') {
    const code = Number(body.keycode);
    if (!Number.isInteger(code) || code < 0 || code > 300) {
      return NextResponse.json({ error: 'invalid key code' }, { status: 400 });
    }
    args = ['key', String(code)];
  } else {
    return NextResponse.json({ error: 'unknown action' }, { status: 400 });
  }

  const python = path.join(JARVIS_ROOT, '.venv', 'Scripts', 'python.exe');
  const script = path.join(PHONE_DIR, 'zaky_phones.py');
  if (!fs.existsSync(python)) {
    return NextResponse.json(
      { ok: false, error: 'venv python not found — phone control only runs on the laptop' },
      { status: 503 },
    );
  }
  const device = fs.existsSync(path.join(PHONE_DIR, 'devices.json'))
    ? 'phone1'
    : PHONE_SERIAL;
  const shotPath =
    action === 'screenshot'
      ? path.join(os.tmpdir(), `zaky-shot-${Date.now()}.png`)
      : null;
  if (shotPath) args.push(shotPath);
  try {
    const { stdout } = await execFileAsync(
      python,
      [script, '--device', device, ...args],
      { timeout: 30000, cwd: PHONE_DIR, windowsHide: true },
    );
    let image = null;
    if (shotPath && fs.existsSync(shotPath)) {
      image = `data:image/png;base64,${fs.readFileSync(shotPath).toString('base64')}`;
      try {
        fs.unlinkSync(shotPath);
      } catch {}
    }
    return NextResponse.json({ ok: true, output: (stdout || '').trim(), image });
  } catch (e) {
    return NextResponse.json(
      { ok: false, error: String(e.stderr || e.message || e).slice(0, 500) },
      { status: 502 },
    );
  }
}
