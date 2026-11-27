import { NextResponse } from 'next/server';
import { execFile } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { JARVIS_ROOT } from '@/lib/dashboard-server';

// POST /api/terminal { command } -> { ok, exitCode, stdout, stderr }
// Runs ONE PowerShell command on Karim's laptop (cwd = jarvis root)
// and returns its output. This is how the cloud assistant (Ramalah/Muse)
// does hands-on work on the laptop through the dashboard's own browser:
// the terminal page at /terminal posts here, the command runs locally,
// the output comes back — no copy-paste round-trips for Karim.
// Localhost only (the Next.js dev server binds 127.0.0.1), every command
// is appended to jarvis/terminal.log, and destructive commands are
// refused outright (same destruction-only denylist as the brain's
// run_command tool: format, diskpart, wiping C:\Windows, ...).
// Never reads or returns .env or key values — commands that print them
// are the caller's responsibility; the log file lives on the laptop.

const LOG_FILE = path.join(JARVIS_ROOT, 'terminal.log');
const TIMEOUT_MS = 120000;
const MAX_OUTPUT = 200000;
const MAX_COMMAND_LEN = 4000;

const DENY = [
  /\bformat\s+[a-z]:/i,
  /\bdiskpart\b/i,
  /\bdel\s+\/[sq].*c:\\windows/i,
  /\brmdir\s+\/s.*c:\\windows/i,
  /\brm\s+-rf\s+(\/|[a-z]:\\)/i,
  /Remove-Item\b.*-Recurse\b.*C:\\Windows/i,
  /Remove-Item\b.*-Recurse\b.*C:\\\s*$/i,
];

function denied(command) {
  return DENY.some((re) => re.test(command));
}

function runPowerShell(command) {
  return new Promise((resolve) => {
    const full = `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; ${command}`;
    execFile(
      'powershell.exe',
      ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', full],
      { cwd: JARVIS_ROOT, timeout: TIMEOUT_MS, maxBuffer: MAX_OUTPUT, windowsHide: true },
      (error, stdout, stderr) => {
        const exitCode = error && typeof error.code === 'number' ? error.code : error ? 1 : 0;
        resolve({
          ok: !error,
          exitCode,
          stdout: String(stdout || '').slice(0, MAX_OUTPUT),
          stderr: String(stderr || (error && error.code !== exitCode ? error.message : '')).slice(
            0,
            MAX_OUTPUT,
          ),
        });
      },
    );
  });
}

export async function GET() {
  return NextResponse.json({ ok: true, cwd: JARVIS_ROOT });
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json' }, { status: 400 });
  }
  const command = typeof body.command === 'string' ? body.command.trim() : '';
  if (!command) return NextResponse.json({ error: 'empty command' }, { status: 400 });
  if (command.length > MAX_COMMAND_LEN)
    return NextResponse.json({ error: 'command too long' }, { status: 400 });
  if (denied(command))
    return NextResponse.json({ error: 'refused: destructive command' }, { status: 400 });
  const result = await runPowerShell(command);
  const line = `[${new Date().toISOString()}] $ ${command}\nexit=${result.exitCode}\n${result.stdout}\n${result.stderr}\n---\n`;
  try {
    fs.appendFileSync(LOG_FILE, line);
  } catch {
    // Logging must never break the command result.
  }
  return NextResponse.json(result);
}
