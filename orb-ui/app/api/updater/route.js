import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { JARVIS_ROOT } from '@/lib/dashboard-server';

// GET  /api/updater -> { channel, current_version, history, last_check }
// POST /api/updater { action: "check" } -> live GitHub Releases check
//   (max once a day is enforced by updater/updater.py state; this route
//   is the dashboard's read path — the actual download/verify/install
//   runs in the Python updater, never from the browser).
// POST /api/updater { action: "channel", channel: "stable"|"beta" }
//   -> switches the update channel in updater/config.json.
// No secrets anywhere. The release owner/repo come from config.json.

const CONFIG_PATH = path.join(JARVIS_ROOT, 'updater', 'config.json');
const HISTORY_PATH = path.join(JARVIS_ROOT, 'updater', 'history.json');

function readJson(file, fallback) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf-8'));
  } catch {
    return fallback;
  }
}

function channelOf(rel) {
  const tag = String(rel.tag_name || '').toLowerCase();
  const name = String(rel.name || '').toLowerCase();
  return tag.includes('beta') || name.includes('beta') ? 'beta' : 'stable';
}

export async function GET() {
  const config = readJson(CONFIG_PATH, { channel: 'stable', current_version: '4.0.0' });
  const history = readJson(HISTORY_PATH, []);
  return NextResponse.json({
    channel: config.channel || 'stable',
    current_version: config.current_version || '4.0.0',
    history: Array.isArray(history) ? history.slice(-20) : [],
  });
}

export async function POST(req) {
  const body = await req.json().catch(() => ({}));
  const config = readJson(CONFIG_PATH, { channel: 'stable', current_version: '4.0.0', owner: 'karimnasser2233', repo: 'ramalah' });

  if (body.action === 'channel') {
    if (body.channel !== 'stable' && body.channel !== 'beta') {
      return NextResponse.json({ ok: false, error: 'channel must be stable or beta' }, { status: 400 });
    }
    config.channel = body.channel;
    fs.writeFileSync(CONFIG_PATH, JSON.stringify(config, null, 2));
    return NextResponse.json({ ok: true, channel: config.channel });
  }

  if (body.action === 'check') {
    try {
      const res = await fetch(`https://api.github.com/repos/${config.owner}/${config.repo}/releases`, {
        headers: { Accept: 'application/vnd.github+json', 'User-Agent': 'Ramalah-Updater' },
        signal: AbortSignal.timeout(15000),
      });
      if (!res.ok) return NextResponse.json({ ok: false, error: `GitHub API HTTP ${res.status}` }, { status: 502 });
      const releases = await res.json();
      const rel = releases.find((r) => !r.draft && !r.prerelease && channelOf(r) === (config.channel || 'stable'));
      if (!rel) return NextResponse.json({ ok: true, status: 'none', current_version: config.current_version, channel: config.channel });
      const latest = String(rel.tag_name || '').replace(/^v/, '');
      const newer = latest.split('.').map(Number).join('.') > String(config.current_version).split('.').map(Number).join('.');
      return NextResponse.json({
        ok: true,
        status: newer ? 'available' : 'up-to-date',
        current_version: config.current_version,
        latest_version: latest,
        channel: config.channel,
        release_url: rel.html_url,
        release_name: rel.name,
      });
    } catch (e) {
      // Offline is a normal outcome — the updater skips politely (#118).
      return NextResponse.json({ ok: true, status: 'offline', current_version: config.current_version, channel: config.channel, error: String(e && e.message ? e.message : e) });
    }
  }

  return NextResponse.json({ ok: false, error: 'unknown action (check|channel)' }, { status: 400 });
}
