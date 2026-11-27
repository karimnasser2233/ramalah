// Shared helper: run a Ramalah Python module and parse its JSON stdout.
// Batch G — used by /api/supervisor, /api/doctor, /api/backup,
// /api/migrate and /api/privacy so each route stays a thin proxy.
// The Python process runs on the laptop (Windows); the venv python is
// preferred when present, plain `python` on PATH otherwise. Secrets
// (passphrases) are passed on STDIN, never as argv (argv is visible in
// the process list) and never logged.
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { BRAIN_DIR, JARVIS_ROOT } from '@/lib/dashboard-server';

export function pythonExe() {
  const venvWin = path.join(JARVIS_ROOT, '.venv', 'Scripts', 'python.exe');
  if (fs.existsSync(venvWin)) return venvWin;
  const venvPosix = path.join(JARVIS_ROOT, '.venv', 'bin', 'python');
  if (fs.existsSync(venvPosix)) return venvPosix;
  return 'python';
}

// Run `python <script> <args...>` with `stdinText` on stdin.
// Resolves { ok, data, raw, code } — data is parsed JSON stdout when
// possible, otherwise null and `raw` holds the text. Never throws on a
// non-zero exit: the caller decides what the dashboard shows.
export function runPython(scriptRel, args = [], stdinText = '', timeoutMs = 60000) {
  return new Promise((resolve) => {
    const script = path.join(JARVIS_ROOT, scriptRel);
    if (!fs.existsSync(script)) {
      resolve({ ok: false, data: null, raw: '', code: null, error: `${scriptRel} not found` });
      return;
    }
    let child;
    try {
      child = spawn(pythonExe(), [script, ...args], {
        cwd: JARVIS_ROOT,
        windowsHide: true,
        timeout: timeoutMs,
      });
    } catch (e) {
      resolve({ ok: false, data: null, raw: '', code: null, error: String((e && e.message) || e) });
      return;
    }
    let out = '';
    let err = '';
    const timer = setTimeout(() => {
      try { child.kill(); } catch {}
    }, timeoutMs);
    child.stdout.on('data', (d) => { out += String(d); });
    child.stderr.on('data', (d) => { err += String(d); });
    child.on('error', (e) => {
      clearTimeout(timer);
      resolve({ ok: false, data: null, raw: out, code: null, error: String((e && e.message) || e) });
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      let data = null;
      try { data = JSON.parse(out); } catch {}
      resolve({ ok: code === 0, data, raw: out.trim(), code, error: code === 0 ? null : (err.trim() || `python exited ${code}`) });
    });
    if (stdinText) {
      try { child.stdin.write(stdinText); } catch {}
    }
    try { child.stdin.end(); } catch {}
  });
}

export { BRAIN_DIR, JARVIS_ROOT };
