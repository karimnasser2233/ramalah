import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { JARVIS_ROOT, probeOllama } from '@/lib/dashboard-server';

// GET  /api/wizard -> { done, steps, ollama } — first-run wizard state.
//   `steps` explains WHY each key is needed and that it never leaves
//   the machine. Key VALUES are never handled here: the wizard page
//   saves keys through the existing /api/keys route (do NOT duplicate
//   key storage). Ollama is the zero-key fallback (no key at all).
// POST /api/wizard { action: "complete" } -> marks the wizard done.
// POST /api/wizard { action: "reset" } -> shows the wizard again.

const STATE_PATH = path.join(JARVIS_ROOT, 'orb-ui', '.wizard-done.json');

const STEPS = [
  { id: 'welcome', title: 'Welcome to Ramalah — أهلاً بيك', why: 'Ramalah is your free personal assistant. It runs on your machine; your data stays here.' },
  { id: 'gemini', title: 'Gemini key (free)', why: 'Gemini is the main brain. The key is free from Google AI Studio, no payment card, and it never leaves this machine — it is stored in %LOCALAPPDATA%\\hermes\\.env only.' },
  { id: 'groq', title: 'Groq key (free, optional)', why: 'Groq is the fast backup brain when Gemini is busy. Also free, no card, stored only on this machine. Skippable.' },
  { id: 'channels', title: 'Channels (optional)', why: 'Telegram, Gmail, Facebook Page — each is optional and skippable. Connect only what you use; tokens stay on this machine.' },
  { id: 'voice', title: 'Voice test', why: 'Say hello and hear Ramalah answer, so you know the mic and speakers work before you need them.' },
  { id: 'done', title: 'Done — the orb opens', why: 'No key? Choose Ollama below — fully local, no key at all, and Ramalah still works.' },
];

function readState() {
  try {
    return JSON.parse(fs.readFileSync(STATE_PATH, 'utf-8'));
  } catch {
    return { done: false };
  }
}

export async function GET() {
  const state = readState();
  let ollama = { available: false, models: [] };
  try {
    ollama = await probeOllama();
  } catch {
    ollama = { available: false, models: [] };
  }
  return NextResponse.json({ done: !!state.done, steps: STEPS, ollama });
}

export async function POST(req) {
  const body = await req.json().catch(() => ({}));
  if (body.action === 'complete') {
    fs.writeFileSync(STATE_PATH, JSON.stringify({ done: true, at: new Date().toISOString() }));
    return NextResponse.json({ ok: true, done: true });
  }
  if (body.action === 'reset') {
    try { fs.unlinkSync(STATE_PATH); } catch {}
    return NextResponse.json({ ok: true, done: false });
  }
  return NextResponse.json({ ok: false, error: 'unknown action (complete|reset)' }, { status: 400 });
}
