import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { VOICE_DIR } from '@/lib/dashboard-server';

// POST /api/voice/mute { muted: true|false } — creates/deletes
// voice/.muted, the flag file the voice loop checks (Batch C).
// GET /api/voice/mute -> { muted }.
const FLAG = path.join(VOICE_DIR, '.muted');

export async function GET() {
  return NextResponse.json({ muted: fs.existsSync(FLAG) });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  const muted = body.muted === true;
  try {
    if (muted) {
      fs.mkdirSync(VOICE_DIR, { recursive: true });
      fs.writeFileSync(FLAG, 'muted by dashboard\n', 'utf-8');
    } else if (fs.existsSync(FLAG)) {
      fs.unlinkSync(FLAG);
    }
    return NextResponse.json({ ok: true, muted });
  } catch (e) {
    return NextResponse.json({ ok: false, error: String((e && e.message) || e) }, { status: 500 });
  }
}
