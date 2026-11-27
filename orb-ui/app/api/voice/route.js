import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { VOICE_DIR, readJson, writeJson } from '@/lib/dashboard-server';

// GET /api/voice -> { ar, en, volume, available, config, loop_status }
// POST /api/voice { ar, en, volume } -> saves voice/voice.json.
// Voice names are Piper .onnx basenames in voice/voices/ — the voice loop
// reads voice.json on start, so restart the loop to apply a change.
// volume (0.0–1.5, default 1.0) is the Piper playback gain — the dashboard
// slider. loop_status is voice/loop_status.json, written by the loop on
// every turn (brain mode real/mock, last fallback) — the dashboard shows
// it so a mock-echo loop is never silent.

const FILE = path.join(VOICE_DIR, 'voice.json');
const LOOP_STATUS_FILE = path.join(VOICE_DIR, 'loop_status.json');
const DEFAULTS = { ar: 'ar_JO-kareem-medium', en: 'en_US-lessac-medium', volume: 1.0 };

function clampVolume(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return DEFAULTS.volume;
  return Math.max(0, Math.min(1.5, n));
}

function loopStatus() {
  try {
    return JSON.parse(fs.readFileSync(LOOP_STATUS_FILE, 'utf-8'));
  } catch {
    return null;
  }
}

function availableVoices() {
  try {
    return fs
      .readdirSync(path.join(VOICE_DIR, 'voices'))
      .filter((f) => f.endsWith('.onnx'))
      .map((f) => f.replace(/\.onnx$/, ''));
  } catch {
    return [DEFAULTS.ar, DEFAULTS.en];
  }
}

export async function GET() {
  const cfg = readJson(FILE, DEFAULTS);
  return NextResponse.json({
    ar: cfg.ar || DEFAULTS.ar,
    en: cfg.en || DEFAULTS.en,
    volume: clampVolume(cfg.volume ?? DEFAULTS.volume),
    available: availableVoices(),
    // Full config (Batch C/C2 keys: wake_word, vad, speaker_id,
    // quiet_hours, pipecat, voicebox, ...) — merged, never wiped.
    config: cfg,
    loop_status: loopStatus(),
  });
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json' }, { status: 400 });
  }
  const avail = availableVoices();
  const ar = String(body.ar || '').trim();
  const en = String(body.en || '').trim();
  if (!avail.includes(ar) || !avail.includes(en)) {
    return NextResponse.json({ error: 'unknown voice' }, { status: 400 });
  }
  const volume = body.volume === undefined ? undefined : clampVolume(body.volume);
  const existing = readJson(FILE, {});
  writeJson(FILE, { ...existing, ar, en, ...(volume === undefined ? {} : { volume }) });
  return NextResponse.json({ ok: true, ar, en, ...(volume === undefined ? {} : { volume }) });
}
