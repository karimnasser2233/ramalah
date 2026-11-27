import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { BRAIN_DIR, probeOllama, execFileAsync } from '@/lib/dashboard-server';

// GET /api/status -> honest live status of every Ramalah component.
// Nothing is reported "running" unless its probe actually says so.
// Components that are started on demand (voice loop, gestures, calls)
// report "on-demand" — they are not daemons.

const ADB_WIN = 'C:\\platform-tools\\adb.exe';

async function probeBrain() {
  try {
    const res = await fetch('http://127.0.0.1:8000/', {
      signal: AbortSignal.timeout(3000),
    });
    if (res.ok) {
      return { status: 'running', detail: 'listening on 127.0.0.1:8000' };
    }
    return { status: 'down', detail: `HTTP ${res.status} from port 8000` };
  } catch {
    return { status: 'down', detail: 'no response on port 8000 — start the brain server' };
  }
}

async function probePhone() {
  const adb = fs.existsSync(ADB_WIN) ? ADB_WIN : 'adb';
  try {
    const { stdout } = await execFileAsync(adb, ['devices'], {
      timeout: 10000,
      windowsHide: true,
    });
    const lines = stdout
      .split(/\r?\n/)
      .slice(1)
      .map((l) => l.trim())
      .filter(Boolean);
    const devices = lines.map((l) => {
      const [serial, state] = l.split(/\s+/);
      return { serial, state };
    });
    const connected = devices.filter((d) => d.state === 'device');
    if (connected.length > 0) {
      return {
        status: 'connected',
        detail: connected.map((d) => d.serial).join(', '),
        devices,
      };
    }
    return {
      status: 'not-connected',
      detail: 'no device in "device" state — check USB cable or wireless ADB',
      devices,
    };
  } catch {
    return { status: 'unknown', detail: 'adb not available on this machine' };
  }
}

// Command-line patterns per component, for the process-scan fallback.
// Same patterns doctor.py uses (_process_running): tasklist shows image
// names only and never matches script names, so the scan reads the full
// command line via PowerShell CIM (Windows) or ps (Linux).
const COMPONENT_PATTERNS = {
  voice: ['voice_loop.py'],
  gestures: ['gesture_control.py'],
  calls: ['call_agent.py'],
  receptionist: ['zaky_receptionist.py'],
  gateway: ['hermes', 'gateway'],
};

// One process listing for the whole request: [{ pid, cmd }].
// Windows: Get-CimInstance Win32_Process (full command lines).
// Linux: ps -eo pid,args. Never throws — an empty list on failure.
async function scanProcesses() {
  try {
    if (process.platform === 'win32') {
      const { stdout } = await execFileAsync('powershell', ['-NoProfile', '-Command',
        'Get-CimInstance Win32_Process | Select-Object Id,CommandLine | ConvertTo-Json -Compress'],
        { timeout: 20000, windowsHide: true, maxBuffer: 10 * 1024 * 1024 });
      const parsed = JSON.parse(stdout);
      const list = Array.isArray(parsed) ? parsed : [parsed];
      return list
        .filter((p) => p && p.CommandLine)
        .map((p) => ({ pid: p.Id, cmd: String(p.CommandLine) }));
    }
    const { stdout } = await execFileAsync('ps', ['-eo', 'pid,args'],
      { timeout: 10000, maxBuffer: 10 * 1024 * 1024 });
    return stdout.split('\n').slice(1).map((line) => {
      const m = line.trim().match(/^(\d+)\s+(.*)$/);
      return m ? { pid: Number(m[1]), cmd: m[2] } : null;
    }).filter(Boolean);
  } catch {
    return [];
  }
}

function findInScan(scan, patterns) {
  if (!scan || !patterns) return null;
  const pats = patterns.map((p) => p.toLowerCase());
  return scan.find((proc) => {
    const cmd = (proc.cmd || '').toLowerCase();
    return pats.every((p) => cmd.includes(p));
  }) || null;
}

// Reads brain/heartbeats/<name>.json (written by brain/supervisor.py on
// start/stop and by the watchdog) + brain/supervisor.json (PID). A
// component is 'running' only when its recorded PID is alive AND its
// heartbeat is < 2 min old; 'stale' when the PID is alive but the
// heartbeat is older; 'down' with "down since <started_at>" otherwise.
// Nothing here ever returns 'on-demand' for a component that was
// started — that was the lie this fixes.
//
// Process-scan fallback (v4): the heartbeat record only exists when the
// supervisor started the component. The 27 Nov 2026 laptop diagnosis
// found the voice loop + receptionist ALIVE with no heartbeat record
// (started by .bat / autostart), so the dashboard wrongly said STOPPED.
// When no record exists, the full command-line scan is the truth.
async function probeComponent(name, scan) {
  const hbFile = path.join(BRAIN_DIR, 'heartbeats', `${name}.json`);
  const supFile = path.join(BRAIN_DIR, 'supervisor.json');
  let hb = null; let sup = null;
  try { hb = JSON.parse(fs.readFileSync(hbFile, 'utf-8')); } catch {}
  try { sup = JSON.parse(fs.readFileSync(supFile, 'utf-8')); } catch {}
  const pid = (sup && sup.components && sup.components[name] && sup.components[name].pid) || (hb && hb.pid) || null;
  if (!pid && !hb) {
    const hit = findInScan(scan, COMPONENT_PATTERNS[name]);
    if (hit) {
      return { status: 'running', detail: `running (PID ${hit.pid}) — started outside the supervisor, no heartbeat record` };
    }
    return { status: 'stopped', detail: 'never started from the dashboard — use Start' };
  }
  let alive = false;
  try {
    const { execFile } = await import('node:child_process');
    const out = await new Promise((res) => execFile('tasklist', ['/FI', `PID eq ${pid}`, '/NH'], (e, so) => res(e ? '' : so)));
    alive = String(out || '').includes(String(pid));
  } catch {}
  if (!alive) {
    const hit = findInScan(scan, COMPONENT_PATTERNS[name]);
    if (hit) {
      return { status: 'running', detail: `running (PID ${hit.pid}) — recorded PID ${pid} is gone, but a live process matches` };
    }
    return { status: 'down', detail: `PID ${pid} is gone${hb && hb.started_at ? ` — down since ${hb.started_at}` : ''} — use Start to restart it` };
  }
  const ageMs = hb && hb.last_seen ? Date.now() - new Date(hb.last_seen).getTime() : Infinity;
  if (ageMs > 120000) return { status: 'stale', detail: `process alive (PID ${pid}) but heartbeat is ${Math.round(ageMs / 1000)}s old — it may be hung` };
  return { status: 'running', detail: `running (PID ${pid})${hb && hb.last_seen ? `, heartbeat ${new Date(hb.last_seen).toLocaleTimeString('en-GB')}` : ''}` };
}

export async function GET() {
  const [brain, phone, ollama, scan] = await Promise.all([
    probeBrain(),
    probePhone(),
    probeOllama(),
    scanProcesses(),
  ]);
  const [voice, gestures, calls, receptionist, gateway] = await Promise.all([
    probeComponent('voice', scan),
    probeComponent('gestures', scan),
    probeComponent('calls', scan),
    probeComponent('receptionist', scan),
    probeComponent('gateway', scan),
  ]);
  // Telegram is derived from the gateway probe (v4): the gateway IS the
  // bot's connection — a running gateway means the bot is live. The old
  // hardcoded 'unknown' hid a running bot (27 Nov diagnosis: gateway
  // PID 848 running, dashboard said UNKNOWN).
  const telegram = gateway.status === 'running'
    ? { status: 'running', detail: `gateway running (${gateway.detail}) — bot live on Telegram` }
    : gateway.status === 'stale'
      ? { status: 'stale', detail: `gateway heartbeat stale (${gateway.detail})` }
      : { status: 'stopped', detail: 'gateway not running — bot offline, use Start on the gateway' };
  return NextResponse.json({
    brain,
    phone,
    ollama,
    orb: {
      status: 'running',
      detail: 'this dashboard is served by the orb (Next.js dev server)',
    },
    telegram,
    voice,
    gestures,
    calls,
    receptionist,
    gateway,
  });
}
