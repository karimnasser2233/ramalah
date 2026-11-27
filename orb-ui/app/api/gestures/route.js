import { NextResponse } from 'next/server';
import path from 'node:path';
import { JARVIS_ROOT, readJson, writeJson } from '@/lib/dashboard-server';
import { DEFAULT_GESTURE_MAP, APP_MAPS } from '@/lib/gestures';

// /api/gestures — Batch G v3 #13, gesture map config for the dashboard.
// GET  -> { map, appMaps, source: 'file'|'default', note }
// POST { map: { gesture: action, ... } } -> saves gestures/config.json
//   (only known gesture names + non-empty action strings are kept).
// The Python classifier reads the same file on start (see the Batch G
// report patch spec for gestures/gesture_control.py).
const CONFIG_FILE = path.join(JARVIS_ROOT, 'gestures', 'config.json');
const KNOWN = new Set(Object.keys(DEFAULT_GESTURE_MAP));

export async function GET() {
  const data = readJson(CONFIG_FILE, null);
  if (data && data.map && typeof data.map === 'object') {
    return NextResponse.json({ map: { ...DEFAULT_GESTURE_MAP, ...data.map }, appMaps: data.appMaps || APP_MAPS, source: 'file' });
  }
  return NextResponse.json({ map: DEFAULT_GESTURE_MAP, appMaps: APP_MAPS, source: 'default',
    note: 'No gestures/config.json yet — showing defaults. Save from the dashboard to create it.' });
}

export async function POST(request) {
  let body = {};
  try { body = await request.json(); } catch { return NextResponse.json({ ok: false, error: 'bad json' }, { status: 400 }); }
  if (!body.map || typeof body.map !== 'object') {
    return NextResponse.json({ ok: false, error: 'map is required' }, { status: 400 });
  }
  const clean = {};
  for (const [g, a] of Object.entries(body.map)) {
    if (KNOWN.has(g) && typeof a === 'string' && a.trim()) clean[g] = a.trim();
  }
  if (Object.keys(clean).length === 0) {
    return NextResponse.json({ ok: false, error: 'no known gestures in map' }, { status: 400 });
  }
  writeJson(CONFIG_FILE, { map: clean, appMaps: APP_MAPS, updated_at: new Date().toISOString() });
  return NextResponse.json({ ok: true, map: { ...DEFAULT_GESTURE_MAP, ...clean },
    note: 'Saved — restart the gestures loop (zaky-gestures.bat) to apply.' });
}
