// Shared server-side helpers for the Ramalah dashboard API routes.
// Runs inside the orb's Next.js server on Karim's laptop (Windows).
// Paths resolve from the orb-ui working directory: process.cwd() is
// ...\jarvis\orb-ui, so the jarvis root is its parent. No secrets here —
// nothing in this file reads or returns key values.

import fs from 'node:fs';
import path from 'node:path';
import { execFile } from 'node:child_process';

export const JARVIS_ROOT = path.resolve(process.cwd(), '..');
export const BRAIN_DIR = path.join(JARVIS_ROOT, 'brain');
export const VOICE_DIR = path.join(JARVIS_ROOT, 'voice');
export const PHONE_DIR = path.join(JARVIS_ROOT, 'phone-control');

// Free Gemini models only — never offer paid models (Claude/GPT/Grok).
export const FREE_GEMINI_MODELS = ['gemini-3.5-flash-lite', 'gemini-3.8-flash'];
export const DEFAULT_MODEL = 'gemini-3.5-flash-lite';

export function readJson(file, fallback) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf-8'));
  } catch {
    return fallback;
  }
}

export function writeJson(file, obj) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(obj, null, 2) + '\n', 'utf-8');
}

export function execFileAsync(file, args, opts) {
  return new Promise((resolve, reject) => {
    execFile(file, args, opts || {}, (err, stdout, stderr) => {
      if (err) {
        reject(Object.assign(err, { stdout: stdout || '', stderr: stderr || '' }));
      } else {
        resolve({ stdout: stdout || '', stderr: stderr || '' });
      }
    });
  });
}

export async function probeOllama() {
  try {
    const res = await fetch('http://127.0.0.1:11434/api/tags', {
      signal: AbortSignal.timeout(2000),
    });
    if (!res.ok) return { available: false, models: [] };
    const data = await res.json();
    return {
      available: true,
      models: (data.models || []).map((m) => m.name).filter(Boolean),
    };
  } catch {
    return { available: false, models: [] };
  }
}
