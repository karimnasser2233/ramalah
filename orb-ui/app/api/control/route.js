import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { JARVIS_ROOT } from '@/lib/dashboard-server';

// POST /api/control { component: 'brain'|'voice'|'gestures'|'calls'|'receptionist'|'setup-all' }
// Starts the matching .bat in its own window (cmd /c start).
// Returns { started: true } only if the spawn itself did not error.
// (The orb itself is not listed: this dashboard runs inside it.)
// 'setup-all' re-runs zaky-setup-all.bat (setup/registration/verification);
// it needs the files already copied to the laptop. If the .bat is missing,
// a 404-style error is returned instead of a crash.

const COMPONENTS = {
  brain: 'brain/zaky-brain.bat',
  voice: 'voice/zaky-voice.bat',
  gestures: 'gestures/zaky-gestures.bat',
  calls: 'calls/zaky-call.bat',
  receptionist: 'calls/zaky-receptionist.bat',
  discord: 'channels/zaky-discord.bat',
  slack: 'channels/zaky-slack.bat',
  'setup-all': 'zaky-setup-all.bat',
};

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json' }, { status: 400 });
  }
  const component = String(body.component || '');
  const bat = COMPONENTS[component];
  if (!bat) {
    return NextResponse.json({ error: 'unknown component' }, { status: 400 });
  }
  const batPath = path.join(JARVIS_ROOT, bat);
  if (!fs.existsSync(batPath)) {
    return NextResponse.json(
      { started: false, error: `${bat} not found — copy the setup files first` },
      { status: 404 },
    );
  }
  // Start via the supervisor (real PID + health confirm) when the
  // component is supervisor-managed; fall back to the .bat only for
  // 'setup-all', which is a one-shot script, not a daemon.
  const SUPERVISED = ['brain', 'voice', 'gestures', 'calls', 'receptionist', 'discord', 'slack', 'gateway'];
  if (SUPERVISED.includes(component)) {
    const { runPython } = await import('@/lib/python-run');
    const action = body.action === 'restart' ? 'restart' : 'start';
    const r = await runPython('brain/supervisor.py', [action, component], '', 30000);
    if (r.data) return NextResponse.json({ started: !!r.data.ok, component, pid: r.data.pid || null, confirmed: r.data.confirmed || false, error: r.data.error || null }, { status: r.data.ok ? 200 : 409 });
    return NextResponse.json({ started: false, error: r.error || 'supervisor unavailable' }, { status: 503 });
  }
  try {
    const child = spawn('cmd.exe', ['/c', 'start', '', batPath], {
      detached: true,
      stdio: 'ignore',
      windowsHide: true,
    });
    child.unref();
    return NextResponse.json({ started: true, component });
  } catch (e) {
    return NextResponse.json(
      { started: false, error: String((e && e.message) || e) },
      { status: 500 },
    );
  }
}

export async function DELETE(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json' }, { status: 400 });
  }
  const component = String(body.component || '');
  if (!component) {
    return NextResponse.json({ error: 'missing component' }, { status: 400 });
  }
  const { runPython } = await import('@/lib/python-run');
  const r = await runPython('brain/supervisor.py', ['stop', component], '', 30000);
  if (r.data) return NextResponse.json({ stopped: !!r.data.ok, component, error: r.data.error || null }, { status: r.data.ok ? 200 : 409 });
  return NextResponse.json({ stopped: false, error: r.error || 'supervisor unavailable' }, { status: 503 });
}
