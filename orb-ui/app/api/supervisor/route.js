import { NextResponse } from 'next/server';
import { runPython } from '@/lib/python-run';

// GET /api/supervisor -> brain/supervisor.py status (real PIDs, #140/#141)
// POST /api/supervisor { action: 'start'|'stop'|'restart', component, allowDev? }
//   -> supervisor.py; refuses duplicates, confirms start via health probe.
const ACTIONS = ['start', 'stop', 'restart', 'task-enable', 'task-disable'];

export async function GET(request) {
  const params = new URL(request.url).searchParams;
  const action = params.get('action') || 'status';
  // GET /api/supervisor?action=logs&component=brain&lines=100
  //   -> tail of the component's supervisor log (#176 log-tail view).
  // GET /api/supervisor?action=tasks
  //   -> Ramalah's Windows scheduled tasks (schtasks; Windows-only).
  if (action === 'logs') {
    const component = params.get('component') || '';
    const lines = params.get('lines') || '100';
    if (!component) return NextResponse.json({ ok: false, error: 'component is required' }, { status: 400 });
    const r = await runPython('brain/supervisor.py', ['logs', component, '--lines', lines]);
    if (r.data) return NextResponse.json(r.data);
    return NextResponse.json({ ok: false, error: r.error || 'logs unavailable' }, { status: 503 });
  }
  if (action === 'tasks') {
    const r = await runPython('brain/supervisor.py', ['tasks']);
    if (r.data) return NextResponse.json(r.data);
    return NextResponse.json({ ok: false, error: r.error || 'tasks unavailable' }, { status: 503 });
  }
  const component = params.get('component') || undefined;
  const r = await runPython('brain/supervisor.py', ['status', ...(component ? [component] : [])]);
  if (r.data) return NextResponse.json(r.data);
  return NextResponse.json({ ok: false, error: r.error || 'supervisor unavailable', raw: r.raw }, { status: 503 });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  const action = String(body.action || '');
  const component = String(body.component || '');
  if (!ACTIONS.includes(action) || !component) {
    return NextResponse.json({ ok: false, error: "action must be start|stop|restart and component is required" }, { status: 400 });
  }
  // POST /api/supervisor { action:'task-enable'|'task-disable', task }
  //   -> enable/disable a Ramalah scheduled task (#176).
  if (action === 'task-enable' || action === 'task-disable') {
    const task = String(body.task || '');
    if (!task) return NextResponse.json({ ok: false, error: 'task is required' }, { status: 400 });
    const r = await runPython('brain/supervisor.py', [action, task]);
    if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 400 });
    return NextResponse.json({ ok: false, error: r.error || 'task change failed' }, { status: 503 });
  }
  const args = [action, component, ...(body.allowDev ? ['--allow-dev'] : [])];
  const r = await runPython('brain/supervisor.py', args, '', 30000);
  if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 409 });
  return NextResponse.json({ ok: false, error: r.error || 'supervisor unavailable' }, { status: 503 });
}
