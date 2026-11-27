import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { JARVIS_ROOT } from '@/lib/dashboard-server';

// GET  /api/versions -> { versions: [manifest entries], last_good }
// POST /api/versions { version: "3" | "last-good" | "previous" }
//   Spawns zaky-rollback.bat <version> in its own window (cmd /c start).
//   Returns { started: true, version } only if the spawn itself did not
//   error. The rollback runs detached; its console window shows the
//   restore result and the BRAIN OK / BRAIN DOWN check.
//   No secrets anywhere — the manifest holds only file lists.

const MANIFEST_PATH = path.join(JARVIS_ROOT, 'versions', 'manifest.json');
const ROLLBACK_BAT = path.join(JARVIS_ROOT, 'zaky-rollback.bat');

function readManifest() {
  try {
    const data = JSON.parse(fs.readFileSync(MANIFEST_PATH, 'utf-8'));
    if (!data || !Array.isArray(data.versions)) {
      return { versions: [], last_good: null };
    }
    return { versions: data.versions, last_good: data.last_good ?? null };
  } catch {
    return { versions: [], last_good: null };
  }
}

function isValidVersion(version) {
  return (
    /^\d+$/.test(version) ||
    version === 'last-good' ||
    version === 'previous'
  );
}

export async function GET() {
  return NextResponse.json(readManifest());
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json' }, { status: 400 });
  }
  const version = String(body.version || '').trim();
  if (!isValidVersion(version)) {
    return NextResponse.json(
      {
        error:
          'unknown version — use a version number, "last-good" or "previous"',
      },
      { status: 400 },
    );
  }
  if (!fs.existsSync(ROLLBACK_BAT)) {
    return NextResponse.json(
      {
        started: false,
        error: 'zaky-rollback.bat not found — copy the setup files first',
      },
      { status: 404 },
    );
  }
  try {
    const child = spawn('cmd.exe', ['/c', 'start', '', ROLLBACK_BAT, version], {
      detached: true,
      stdio: 'ignore',
      windowsHide: true,
    });
    child.unref();
    return NextResponse.json({ started: true, version });
  } catch (e) {
    return NextResponse.json(
      { started: false, error: String((e && e.message) || e) },
      { status: 500 },
    );
  }
}
