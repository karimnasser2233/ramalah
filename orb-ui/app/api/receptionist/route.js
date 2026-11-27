import { NextResponse } from 'next/server';
import path from 'node:path';
import fs from 'node:fs';
import { spawn } from 'node:child_process';
import { JARVIS_ROOT, readJson, writeJson } from '@/lib/dashboard-server';

// GET /api/receptionist -> { enabled, mode, allowlist, quiet_hours, greeting, running, last_message }
// POST /api/receptionist { enabled?, mode?, allowlist?, quiet_hours?, greeting? }
//   -> { ok: true, ...config } (merges into the stored config, validates each field)
// POST /api/receptionist { action: 'call', number, purpose }
//   -> validates number + purpose, spawns calls/zaky-call-out.bat detached
//      and returns { ok: true, started: true, number, purpose }.
//      Invalid input -> 400; missing .bat -> 404; spawn failure -> 502 JSON.
// Backing files (owned by the core receptionist worker, created by it if missing):
//   jarvis/calls/receptionist.json — the config (this route reads/writes it)
//   jarvis/calls/receptionist-state.json — watcher heartbeat (read-only here)
//   jarvis/calls/messages.json — taken messages, last entry returned as last_message
// This route never reads or returns .env or token values.
// `running` is honest: true ONLY when the watcher heartbeat file exists
// and its timestamp is fresher than 60s; otherwise false. Nothing here
// ever claims the receptionist is running without that evidence.

const CALLS_DIR = path.join(JARVIS_ROOT, 'calls');
const CONFIG_FILE = path.join(CALLS_DIR, 'receptionist.json');
const STATE_FILE = path.join(CALLS_DIR, 'receptionist-state.json');
const MESSAGES_FILE = path.join(CALLS_DIR, 'messages.json');

const DEFAULT_GREETING =
  'أهلاً، معاك رمالة، المساعد الشخصي لكريم. كريم مشغول دلوقتي — سيب رسالتك بعد الصفارة وهبلغه بيها.';
const DEFAULT_CONFIG = {
  enabled: false,
  mode: 'off',
  allowlist: [],
  quiet_hours: null,
  greeting: DEFAULT_GREETING,
};
const MODES = ['all', 'allowlist', 'off'];
const MAX_ALLOWLIST = 20;
const MAX_NUMBER_LEN = 20;
const MAX_GREETING_LEN = 500;
const HEARTBEAT_MAX_AGE_MS = 60 * 1000;
const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

function loadConfig() {
  const data = readJson(CONFIG_FILE, null);
  if (!data || typeof data !== 'object') return { ...DEFAULT_CONFIG };
  return {
    enabled: typeof data.enabled === 'boolean' ? data.enabled : DEFAULT_CONFIG.enabled,
    mode: MODES.includes(data.mode) ? data.mode : DEFAULT_CONFIG.mode,
    allowlist: Array.isArray(data.allowlist)
      ? data.allowlist.filter((n) => typeof n === 'string').slice(0, MAX_ALLOWLIST)
      : [],
    quiet_hours:
      data.quiet_hours && typeof data.quiet_hours === 'object' ? data.quiet_hours : null,
    greeting:
      typeof data.greeting === 'string' && data.greeting.trim()
        ? data.greeting
        : DEFAULT_CONFIG.greeting,
  };
}

// A phone number: strip spaces, dashes and brackets; keep digits and a
// single leading +. Anything else in the string is dropped.
function normalizeNumber(value) {
  let s = String(value).trim().replace(/[\s\-()]/g, '');
  if (s.startsWith('+')) return ('+' + s.slice(1).replace(/\D/g, '')).slice(0, MAX_NUMBER_LEN + 1);
  return s.replace(/\D/g, '').slice(0, MAX_NUMBER_LEN);
}

function parseHeartbeatTs(state) {
  if (!state || typeof state !== 'object') return null;
  const raw =
    state.heartbeat ?? state.last_heartbeat ?? state.lastHeartbeat ?? state.updated_at ?? state.timestamp ?? null;
  if (raw === null || raw === undefined) return null;
  if (typeof raw === 'number' && Number.isFinite(raw)) {
    // Epoch seconds or milliseconds — seconds are < 1e12.
    return raw < 1e12 ? raw * 1000 : raw;
  }
  if (typeof raw === 'string') {
    const n = Number(raw);
    if (raw.trim() !== '' && Number.isFinite(n)) return n < 1e12 ? n * 1000 : n;
    const t = Date.parse(raw);
    return Number.isNaN(t) ? null : t;
  }
  return null;
}

function isRunning() {
  if (!fs.existsSync(STATE_FILE)) return false;
  const ts = parseHeartbeatTs(readJson(STATE_FILE, null));
  if (ts === null) return false;
  return Date.now() - ts <= HEARTBEAT_MAX_AGE_MS;
}

function loadLastMessage() {
  const data = readJson(MESSAGES_FILE, null);
  let list = null;
  if (Array.isArray(data)) list = data;
  else if (data && Array.isArray(data.messages)) list = data.messages;
  if (!list || list.length === 0) return null;
  const last = list[list.length - 1];
  if (!last || typeof last !== 'object') return null;
  return {
    time: String(last.time || last.timestamp || last.created_at || last.date || ''),
    caller: String(last.caller || last.from || last.number || last.phone || ''),
    summary: String(last.summary || last.message || last.text || ''),
  };
}

const CALL_OUT_BAT = path.join(CALLS_DIR, 'zaky-call-out.bat');
const MAX_PURPOSE_LEN = 500;
const EMERGENCY_NUMBERS = ['112', '122', '123', '180', '911', '999'];
const CALL_NUMBER_RE = /^\+?\d{9,15}$/;

// Outbound call number: strip spaces, dashes and brackets, keep an
// optional leading +. Mirrors the Python rules in calls/call_out.py.
function normalizeCallNumber(value) {
  if (typeof value !== 'string') return '';
  const s = value.trim().replace(/[\s\-()]/g, '');
  if (s.startsWith('+')) return '+' + s.slice(1).replace(/\D/g, '');
  return s.replace(/\D/g, '');
}

function validateCall(number, purpose) {
  const normalized = normalizeCallNumber(number);
  if (!CALL_NUMBER_RE.test(normalized)) {
    return {
      error:
        'number must be 9-15 digits (optional leading +) — الرقم لازم يكون 9 إلى 15 رقم (ممكن يبدأ بـ +)',
    };
  }
  const digits = normalized.replace(/^\+/, '');
  if (EMERGENCY_NUMBERS.includes(digits)) {
    return { error: 'emergency numbers are not allowed — أرقام الطوارئ غير مسموح بها' };
  }
  if (typeof purpose !== 'string' || !purpose.trim()) {
    return { error: 'purpose is required — اكتب الغرض من المكالمة' };
  }
  if (purpose.trim().length > MAX_PURPOSE_LEN) {
    return {
      error: `purpose too long (max ${MAX_PURPOSE_LEN} chars) — الغرض أطول من ${MAX_PURPOSE_LEN} حرف`,
    };
  }
  return { number: normalized, purpose: purpose.trim() };
}

// Spawn the call-out .bat detached, like /api/control does, but wait for
// the spawn event (or an error) before answering, so a missing cmd.exe
// (e.g. on Linux) returns a clean JSON error instead of claiming success
// or crashing the server with an unhandled 'error' event.
function spawnCallOut(batPath, number, purpose) {
  return new Promise((resolve) => {
    let settled = false;
    const done = (result) => {
      if (!settled) {
        settled = true;
        resolve(result);
      }
    };
    let child;
    try {
      child = spawn('cmd.exe', ['/c', 'start', '', batPath, number, purpose], {
        detached: true,
        stdio: 'ignore',
        windowsHide: true,
      });
    } catch (e) {
      done({ ok: false, error: String((e && e.message) || e) });
      return;
    }
    child.once('error', (e) => {
      done({ ok: false, error: String((e && e.message) || e) });
    });
    child.once('spawn', () => {
      child.unref();
      done({ ok: true });
    });
    // Never hang the dashboard on a spawn that neither succeeds nor errors.
    setTimeout(() => done({ ok: false, error: 'spawn timed out — تعذّر تشغيل المكالمة' }), 5000);
  });
}

async function handleCall(body) {
  const checked = validateCall(body.number, body.purpose);
  if (checked.error) {
    return NextResponse.json({ error: checked.error }, { status: 400 });
  }
  if (!fs.existsSync(CALL_OUT_BAT)) {
    return NextResponse.json(
      { started: false, error: 'calls/zaky-call-out.bat not found — copy the setup files first' },
      { status: 404 },
    );
  }
  const result = await spawnCallOut(CALL_OUT_BAT, checked.number, checked.purpose);
  if (!result.ok) {
    return NextResponse.json(
      { started: false, error: `could not start the call — ${result.error}` },
      { status: 502 },
    );
  }
  return NextResponse.json({
    ok: true,
    started: true,
    number: checked.number,
    purpose: checked.purpose,
  });
}

export async function GET() {
  const config = loadConfig();
  return NextResponse.json({
    ...config,
    running: isRunning(),
    last_message: loadLastMessage(),
  });
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json — أرسل JSON صحيح' }, { status: 400 });
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) {
    return NextResponse.json({ error: 'bad body — أرسل JSON صحيح' }, { status: 400 });
  }
  // Outbound call: POST { action: 'call', number, purpose } spawns
  // calls/zaky-call-out.bat detached and returns { ok, started, number, purpose }.
  // Any other action value is rejected; no action means a config update.
  if (body.action !== undefined) {
    if (body.action === 'call') return handleCall(body);
    return NextResponse.json({ error: `unknown action: ${body.action} — إجراء غير معروف` }, { status: 400 });
  }
  const allowed = ['enabled', 'mode', 'allowlist', 'quiet_hours', 'greeting'];
  for (const key of Object.keys(body)) {
    if (!allowed.includes(key)) {
      return NextResponse.json({ error: `unknown field: ${key} — حقل غير معروف` }, { status: 400 });
    }
  }

  const config = loadConfig();

  if (body.enabled !== undefined) {
    if (typeof body.enabled !== 'boolean') {
      return NextResponse.json(
        { error: 'enabled must be true/false — enabled لازم يكون true أو false' },
        { status: 400 },
      );
    }
    config.enabled = body.enabled;
  }

  if (body.mode !== undefined) {
    if (typeof body.mode !== 'string' || !MODES.includes(body.mode)) {
      return NextResponse.json(
        { error: 'mode must be all, allowlist or off — الوضع لازم يكون all أو allowlist أو off' },
        { status: 400 },
      );
    }
    config.mode = body.mode;
  }

  if (body.allowlist !== undefined) {
    if (!Array.isArray(body.allowlist)) {
      return NextResponse.json(
        { error: 'allowlist must be an array — الأرقام المسموح بها لازم تكون قائمة' },
        { status: 400 },
      );
    }
    if (body.allowlist.length > MAX_ALLOWLIST) {
      return NextResponse.json(
        { error: `allowlist max ${MAX_ALLOWLIST} numbers — أقصى عدد ${MAX_ALLOWLIST} رقم` },
        { status: 400 },
      );
    }
    const normalized = [];
    for (const entry of body.allowlist) {
      if (typeof entry !== 'string') {
        return NextResponse.json(
          { error: 'allowlist entries must be strings — كل رقم لازم يكون نصاً' },
          { status: 400 },
        );
      }
      const n = normalizeNumber(entry);
      if (n && n !== '+') normalized.push(n);
    }
    config.allowlist = normalized.slice(0, MAX_ALLOWLIST);
  }

  if (body.quiet_hours !== undefined) {
    if (body.quiet_hours === null) {
      config.quiet_hours = null;
    } else if (
      typeof body.quiet_hours === 'object' &&
      typeof body.quiet_hours.start === 'string' &&
      typeof body.quiet_hours.end === 'string' &&
      TIME_RE.test(body.quiet_hours.start) &&
      TIME_RE.test(body.quiet_hours.end)
    ) {
      config.quiet_hours = { start: body.quiet_hours.start, end: body.quiet_hours.end };
    } else {
      return NextResponse.json(
        {
          error:
            'quiet_hours must be null or {start:"HH:MM", end:"HH:MM"} — ساعات الهدوء لازم تكون null أو {start:"HH:MM", end:"HH:MM"}',
        },
        { status: 400 },
      );
    }
  }

  if (body.greeting !== undefined) {
    if (typeof body.greeting !== 'string') {
      return NextResponse.json(
        { error: 'greeting must be a string — رسالة الترحيب لازم تكون نصاً' },
        { status: 400 },
      );
    }
    const greeting = body.greeting.trim();
    if (greeting.length > MAX_GREETING_LEN) {
      return NextResponse.json(
        {
          error: `greeting too long (max ${MAX_GREETING_LEN} chars) — رسالة الترحيب أطول من ${MAX_GREETING_LEN} حرف`,
        },
        { status: 400 },
      );
    }
    config.greeting = greeting || DEFAULT_GREETING;
  }

  writeJson(CONFIG_FILE, config);
  return NextResponse.json({ ok: true, ...loadConfig() });
}
