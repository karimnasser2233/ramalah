// Pairing-code auth for the phone companion PWA — Batch G #158.
// The dashboard generates a short-lived 6-digit code (see /api/pair);
// the PWA sends it as the `x-zaky-pair-code` header (or ?code=) with
// every request. The server stores only the SHA-256 hash, never the
// code itself, in brain/pairing.json. Codes expire after 24 hours.
// Same-LAN only by design: the PWA is served from the laptop, and a
// code is useless without the laptop on the same Wi-Fi.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { BRAIN_DIR, readJson, writeJson } from '@/lib/dashboard-server';

export const PAIRING_FILE = path.join(BRAIN_DIR, 'pairing.json');
export const PAIR_CODE_TTL_MS = 24 * 60 * 60 * 1000;

export function hashCode(code) {
  return crypto.createHash('sha256').update(String(code).trim()).digest('hex');
}

export function loadPairing() {
  const data = readJson(PAIRING_FILE, null);
  if (data && Array.isArray(data.codes)) return data;
  return { codes: [] };
}

export function savePairing(data) {
  writeJson(PAIRING_FILE, data);
}

// True when the request carries a live pairing code. Localhost requests
// (the dashboard / orb on the laptop itself) do not need a code.
export function isPairRequest(request) {
  try {
    const host = request.headers.get('host') || '';
    if (host.startsWith('localhost') || host.startsWith('127.0.0.1')) return { ok: true, local: true };
    const code = request.headers.get('x-zaky-pair-code')
      || new URL(request.url).searchParams.get('code')
      || '';
    if (!code) return { ok: false, error: 'pairing code required — pair the phone from the dashboard first' };
    const now = Date.now();
    const { codes } = loadPairing();
    const hit = codes.find((c) => c.hash === hashCode(code) && c.expires_at > now && !c.revoked);
    if (!hit) return { ok: false, error: 'pairing code invalid or expired — generate a new one on the dashboard' };
    return { ok: true, local: false, label: hit.label || '' };
  } catch {
    return { ok: false, error: 'pairing check failed' };
  }
}
