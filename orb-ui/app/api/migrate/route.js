import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { BRAIN_DIR } from '@/lib/dashboard-server';
import { runPython } from '@/lib/python-run';

// /api/migrate — Batch G #157, one-click migration.
// GET  -> list *.zaky-migration files in brain/backups.
// POST { action:'export'|'import'|'verify', passphrase, file?, includeKeys?, overwrite?, overwriteKeys?, confirm? }
//   Export includes keys ONLY when includeKeys is true (the file is still
//   passphrase-encrypted as a whole). Import places files only-if-missing
//   unless overwrite is true AND confirm === 'YES' (dashboard confirm dialog).
//   Passphrase is piped on stdin, never logged or stored.
const BACKUP_DIR = path.join(BRAIN_DIR, 'backups');

function listMigrations() {
  if (!fs.existsSync(BACKUP_DIR)) return [];
  return fs.readdirSync(BACKUP_DIR)
    .filter((f) => f.endsWith('.zaky-migration'))
    .map((f) => { const s = fs.statSync(path.join(BACKUP_DIR, f)); return { file: f, size_bytes: s.size, modified: s.mtime.toISOString() }; })
    .sort((a, b) => b.modified.localeCompare(a.modified));
}

export async function GET() {
  return NextResponse.json({ migrations: listMigrations() });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  const action = String(body.action || '');
  const passphrase = String(body.passphrase || '');
  if (!passphrase || passphrase.length < 8) {
    return NextResponse.json({ ok: false, error: 'a passphrase of at least 8 characters is required (it is never stored)' }, { status: 400 });
  }
  if (action === 'export') {
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
    const out = path.join(BACKUP_DIR, `zaky-migration-${stamp}.zaky-migration`);
    const args = ['export', '--out', out, '--passphrase-stdin', ...(body.includeKeys ? ['--include-keys'] : [])];
    const r = await runPython('brain/migrate.py', args, passphrase + '\n', 120000);
    if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 500 });
    return NextResponse.json({ ok: false, error: r.error || 'export failed' }, { status: 503 });
  }
  if (action === 'import' || action === 'verify') {
    const file = String(body.file || '');
    if (!file) return NextResponse.json({ ok: false, error: 'file is required' }, { status: 400 });
    const full = path.isAbsolute(file) ? file : path.join(BACKUP_DIR, file);
    if (!fs.existsSync(full)) return NextResponse.json({ ok: false, error: 'migration file not found' }, { status: 404 });
    if (action === 'verify') {
      const r = await runPython('brain/migrate.py', ['verify', '--file', full, '--passphrase-stdin'], passphrase + '\n', 60000);
      if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 400 });
      return NextResponse.json({ ok: false, error: r.error || 'verify failed' }, { status: 503 });
    }
    if ((body.overwrite || body.overwriteKeys) && body.confirm !== 'YES') {
      return NextResponse.json({ ok: false, error: 'overwrite needs confirm YES (dashboard confirm dialog)' }, { status: 400 });
    }
    const args = ['import', '--file', full, '--passphrase-stdin',
      ...(body.overwrite ? ['--overwrite', '--confirm', 'YES'] : []),
      ...(body.overwriteKeys ? ['--overwrite-keys'] : [])];
    const r = await runPython('brain/migrate.py', args, passphrase + '\n', 120000);
    if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 400 });
    return NextResponse.json({ ok: false, error: r.error || 'import failed' }, { status: 503 });
  }
  return NextResponse.json({ ok: false, error: "action must be export|import|verify" }, { status: 400 });
}
