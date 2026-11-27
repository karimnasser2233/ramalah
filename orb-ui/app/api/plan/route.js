import { NextResponse } from 'next/server';
import path from 'node:path';
import { JARVIS_ROOT, readJson } from '@/lib/dashboard-server';

// GET /api/plan -> control/plan.json (the control plan Batch C writes).
// Absent file -> { plan: null } with an honest note, never a crash.
export async function GET() {
  const data = readJson(path.join(JARVIS_ROOT, 'control', 'plan.json'), null);
  if (!data) {
    return NextResponse.json({ plan: null, note: 'control/plan.json not present yet — no control plan has been written.' });
  }
  return NextResponse.json({ plan: data });
}
