import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { BRAIN_DIR, JARVIS_ROOT } from '@/lib/dashboard-server';
import { pythonExe } from '@/lib/python-run';

// GET /api/doctor -> runs Batch D's brain/doctor.py via its run_doctor()
// contract: `python -c "import sys,json; sys.path.insert(0,'brain');
// from doctor import run_doctor; print(json.dumps(run_doctor()))"`.
// If doctor.py is absent (Batch D not landed) returns {available:false}
// with an honest note instead of crashing.
const DOCTOR_PY = path.join(BRAIN_DIR, 'doctor.py');

export async function GET() {
  if (!fs.existsSync(DOCTOR_PY)) {
    return NextResponse.json({ available: false, ok: false,
      note: 'brain/doctor.py is not present yet (Batch D). Basic checks only: brain server, orb and Ollama are covered by /api/status.' });
  }
  const code = "import sys,json; sys.path.insert(0, r'" + BRAIN_DIR.replace(/\\/g, '\\\\') + "'); from doctor import run_doctor; print(json.dumps(run_doctor()))";
  return new Promise((resolve) => {
    let child;
    try {
      child = spawn(pythonExe(), ['-c', code], { cwd: JARVIS_ROOT, windowsHide: true, timeout: 60000 });
    } catch (e) {
      resolve(NextResponse.json({ available: true, ok: false, error: String(e.message || e) }, { status: 503 }));
      return;
    }
    let out = ''; let err = '';
    const timer = setTimeout(() => { try { child.kill(); } catch {} }, 60000);
    child.stdout.on('data', (d) => { out += String(d); });
    child.stderr.on('data', (d) => { err += String(d); });
    child.on('close', (c) => {
      clearTimeout(timer);
      try {
        const data = JSON.parse(out);
        resolve(NextResponse.json({ available: true, ...data }));
      } catch {
        resolve(NextResponse.json({ available: true, ok: false, error: err.trim() || `doctor exited ${c}`, raw: out.trim() }, { status: 503 }));
      }
    });
  });
}
