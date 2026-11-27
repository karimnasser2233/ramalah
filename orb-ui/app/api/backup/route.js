import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { BRAIN_DIR } from '@/lib/dashboard-server';
import { runPython } from '@/lib/python-run';

// /api/backup — Batch G #152 (Drive) + v3c #144 (whole-state local export).
// GET  -> list local backups (brain/backups/*.zaky-backup); ?drive=1 also lists Drive.
// POST { action:'backup'|'export'|'restore', passphrase, to:'local'|'drive', file?, out? }
//   Passphrase travels in the POST body (localhost only) and is piped to
//   backup.py on STDIN — never argv, never logged, never stored.
//   restore takes a pre-restore snapshot first (backup.py does this).
const BACKUP_DIR = path.join(BRAIN_DIR, 'backups');

function listLocal() {
  if (!fs.existsSync(BACKUP_DIR)) return [];
  return fs.readdirSync(BACKUP_DIR)
    .filter((f) => f.endsWith('.zaky-backup'))
    .map((f) => { const s = fs.statSync(path.join(BACKUP_DIR, f)); return { file: f, size_bytes: s.size, modified: s.mtime.toISOString() }; })
    .sort((a, b) => b.modified.localeCompare(a.modified));
}

export async function GET(request) {
  const drive = new URL(request.url).searchParams.get('drive') === '1';
  const local = listLocal();
  if (!drive) return NextResponse.json({ local, drive: null });
  const r = await runPython('brain/backup.py', ['list', '--drive']);
  return NextResponse.json({ local, drive: r.data ?? { error: r.error || 'drive list unavailable' } });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  const action = String(body.action || '');
  const passphrase = String(body.passphrase || '');
  if (!passphrase || passphrase.length < 8) {
    return NextResponse.json({ ok: false, error: 'a passphrase of at least 8 characters is required (it is never stored)' }, { status: 400 });
  }
  if (action === 'backup') {
    const to = body.to === 'drive' ? 'drive' : 'local';
    const r = await runPython('brain/backup.py', ['backup', '--to', to, '--passphrase-stdin'], passphrase + '\n', 120000);
    if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 500 });
    return NextResponse.json({ ok: false, error: r.error || 'backup failed' }, { status: 503 });
  }
  if (action === 'restore') {
    const file = String(body.file || '');
    if (!file) return NextResponse.json({ ok: false, error: 'file is required' }, { status: 400 });
    const full = path.isAbsolute(file) ? file : path.join(BACKUP_DIR, file);
    if (!fs.existsSync(full)) return NextResponse.json({ ok: false, error: 'backup file not found' }, { status: 404 });
    const r = await runPython('brain/backup.py', ['restore', '--file', full, '--passphrase-stdin'], passphrase + '\n', 120000);
    if (r.data) return NextResponse.json(r.data, { status: r.data.ok ? 200 : 400 });
    return NextResponse.json({ ok: false, error: r.error || 'restore failed' }, { status: 503 });
  }
  return NextResponse.json({ ok: false, error: "action must be backup|restore" }, { status: 400 });
}
