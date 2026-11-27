import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import { BRAIN_DIR, readJson } from '@/lib/dashboard-server';

// GET /api/keys -> which API keys are SET in %LOCALAPPDATA%\hermes\.env.
// POST /api/keys { provider, key } -> saves one key into that .env file.
// Only booleans are ever returned — key VALUES are never read into a
// response, never logged, never printed. The dashboard Keys section
// uses this route; a saved key works immediately, no brain restart,
// because the brain re-reads the .env file on every reply.
//
// Universal provider registry — MUST match brain/providers.json and
// brain/channels.json (same ids, same env vars). The built-in list
// below is the contract: if those JSON files exist, their display
// names / models / prefixes overlay the built-in entries, and any
// extra single-var provider they declare is added. If the JSON files
// are absent (or the brain worker has not built them yet), the
// built-in list alone is used — nothing breaks.
//
// Prefix notes (verified 2026-11-26 by web search):
//  - Groq keys start with gsk_ (verified).
//  - Cerebras keys start with csk- (verified); csk_ is also accepted —
//    a short-lived 2025 variant some accounts still hold.
//  - Google/Gemini keys are validated by length only on purpose:
//    Karim's working key starts 'AQ.', not the classic 'AIza'.
//  - Mistral / Together / Meta / Cohere / AI21 / ElevenLabs / Twilio /
//    WhatsApp tokens have no fixed public prefix, so they are validated
//    by length/charset only (min 20 chars, no whitespace). A prefix is
//    NEVER guessed: a wrong guess would reject a valid key.
//  - Telegram bot tokens are <digits>:<secret>.

const PROVIDERS = [
  { id: 'google', display_name: 'Google Gemini', env_var: 'GOOGLE_API_KEY', key_prefix: null, models: [] },
  { id: 'groq', display_name: 'Groq', env_var: 'GROQ_API_KEY', key_prefix: 'gsk_', models: ['openai/gpt-oss-120b', 'openai/gpt-oss-20b', 'qwen/qwen3.8-27b'] },
  { id: 'cerebras', display_name: 'Cerebras', env_var: 'CEREBRAS_API_KEY', key_prefix: 'csk-', key_prefixes: ['csk-', 'csk_'], models: ['qwen-3-235b-a22b-instruct-2507', 'gpt-oss-120b'] },
  { id: 'openai', display_name: 'OpenAI', env_var: 'OPENAI_API_KEY', key_prefix: 'sk-', models: [] },
  { id: 'anthropic', display_name: 'Anthropic (Claude)', env_var: 'ANTHROPIC_API_KEY', key_prefix: 'sk-ant-', models: [] },
  { id: 'xai', display_name: 'xAI (Grok)', env_var: 'XAI_API_KEY', key_prefix: 'xai-', models: [] },
  { id: 'deepseek', display_name: 'DeepSeek', env_var: 'DEEPSEEK_API_KEY', key_prefix: 'sk-', models: [] },
  { id: 'mistral', display_name: 'Mistral', env_var: 'MISTRAL_API_KEY', key_prefix: null, models: [] },
  { id: 'together', display_name: 'Together AI', env_var: 'TOGETHER_API_KEY', key_prefix: null, models: [] },
  { id: 'openrouter', display_name: 'OpenRouter', env_var: 'OPENROUTER_API_KEY', key_prefix: 'sk-or-', models: [] },
  { id: 'huggingface', display_name: 'Hugging Face', env_var: 'HF_TOKEN', key_prefix: 'hf_', models: [] },
  { id: 'perplexity', display_name: 'Perplexity', env_var: 'PERPLEXITY_API_KEY', key_prefix: 'pplx-', models: [] },
  { id: 'meta', display_name: 'Meta (Llama)', env_var: 'LLAMA_API_KEY', key_prefix: null, models: [] },
  { id: 'cohere', display_name: 'Cohere', env_var: 'COHERE_API_KEY', key_prefix: null, models: [] },
  { id: 'ai21', display_name: 'AI21 Labs', env_var: 'AI21_API_KEY', key_prefix: null, models: [] },
  // No key, no env var — local models. Listed so the dashboard can
  // show "no key needed" instead of NOT SET.
  { id: 'ollama', display_name: 'Ollama (local)', env_var: null, key_prefix: null, models: [], needs_key: false },
];

const CHANNELS = [
  { id: 'whatsapp_business', display_name: 'WhatsApp Business', env_vars: ['WHATSAPP_BUSINESS_TOKEN', 'WHATSAPP_PHONE_NUMBER_ID'], note: '' },
  { id: 'elevenlabs', display_name: 'ElevenLabs (voice)', env_vars: ['ELEVENLABS_API_KEY'], note: '' },
  // PAID — slots exist so a key can be stored if Karim ever gets one,
  // but the brain/receptionist never use Twilio (no Egyptian numbers,
  // needs a payment card after the trial — forbidden by the no-payments rule).
  { id: 'twilio', display_name: 'Twilio (paid — not used)', env_vars: ['TWILIO_ACCOUNT_SID', 'TWILIO_AUTH_TOKEN'], note: 'paid — not used' },
];

// Extra saveable slots that are not LLM providers / channels.
const EXTRA_SLOTS = [
  { id: 'telegram', kind: 'other', display_name: 'Telegram bot', env_var: 'TELEGRAM_BOT_TOKEN', validate: 'telegram_token' },
];

// Per-var validation flavour for channel vars. Default = length/prefix
// rules from the slot. 'digits' = the Meta Phone Number ID (numbers only).
const CHANNEL_VAR_VALIDATE = {
  WHATSAPP_PHONE_NUMBER_ID: 'digits',
};

function envVarLabel(envVar) {
  if (envVar === 'WHATSAPP_BUSINESS_TOKEN') return 'WhatsApp Business — token';
  if (envVar === 'WHATSAPP_PHONE_NUMBER_ID') return 'WhatsApp Business — Phone Number ID';
  if (envVar === 'ELEVENLABS_API_KEY') return 'ElevenLabs (voice)';
  if (envVar === 'TWILIO_ACCOUNT_SID') return 'Twilio — Account SID';
  if (envVar === 'TWILIO_AUTH_TOKEN') return 'Twilio — Auth Token';
  return envVar;
}

// Flat list of saveable slots: { id, kind, display_name, env_var,
// key_prefix, key_prefixes, validate }. One slot = one .env line.
function buildSlots(providers, channels) {
  const slots = [];
  for (const p of providers) {
    if (!p.env_var) continue; // ollama: no key to save
    slots.push({
      id: p.id,
      kind: 'provider',
      display_name: p.display_name,
      env_var: p.env_var,
      key_prefix: p.key_prefix || null,
      key_prefixes: p.key_prefixes || null,
      validate: 'default',
    });
  }
  for (const c of channels) {
    for (const v of c.env_vars) {
      // First var of a channel uses the channel id itself; later vars
      // use channel id + the var name minus its leading words that
      // already appear in the channel id, e.g.
      // whatsapp_business_phone_number_id, twilio_auth_token.
      const idWords = c.id.split('_');
      const varWords = v.toLowerCase().split('_');
      let shared = 0;
      while (shared < idWords.length && shared < varWords.length && varWords[shared] === idWords[shared]) shared++;
      const suffix = varWords.slice(shared).join('_') || v.toLowerCase();
      slots.push({
        id: v === c.env_vars[0] ? c.id : `${c.id}_${suffix}`,
        kind: 'channel',
        display_name: envVarLabel(v),
        env_var: v,
        key_prefix: null,
        key_prefixes: null,
        validate: CHANNEL_VAR_VALIDATE[v] || 'default',
      });
    }
  }
  for (const s of EXTRA_SLOTS) slots.push({ ...s });
  return slots;
}

// Overlay brain/providers.json + brain/channels.json when present.
// Tolerant of either shape: an object map {id: {...}} or an array
// [{id, ...}]. Only display_name / key_prefix / models are overlaid
// onto built-in entries; a brand-new provider with a single env_var
// is added; channels overlay display names only (their var lists are
// fixed by this registry).
function loadRegistry() {
  const providers = PROVIDERS.map((p) => ({ ...p }));
  const channels = CHANNELS.map((c) => ({ ...c, env_vars: [...c.env_vars] }));
  const byId = (list) => {
    const m = new Map();
    for (const e of list) m.set(e.id, e);
    return m;
  };
  const asEntries = (data) => {
    if (!data || typeof data !== 'object') return [];
    if (Array.isArray(data)) return data.filter((e) => e && typeof e === 'object' && typeof e.id === 'string');
    return Object.entries(data).map(([id, v]) => ({ id, ...(v && typeof v === 'object' ? v : {}) }));
  };
  const pmap = byId(providers);
  for (const e of asEntries(readJson(path.join(BRAIN_DIR, 'providers.json'), null))) {
    const envVar = typeof e.env_var === 'string' && e.env_var
      ? e.env_var
      : Array.isArray(e.env_vars) && typeof e.env_vars[0] === 'string' ? e.env_vars[0] : null;
    if (pmap.has(e.id)) {
      const cur = pmap.get(e.id);
      if (typeof e.display_name === 'string' && e.display_name) cur.display_name = e.display_name;
      if (typeof e.name === 'string' && e.name && !e.display_name) cur.display_name = e.name;
      if (typeof e.key_prefix === 'string') cur.key_prefix = e.key_prefix || null;
      if (Array.isArray(e.key_prefixes)) cur.key_prefixes = e.key_prefixes;
      if (Array.isArray(e.models)) cur.models = e.models;
      if (envVar) cur.env_var = envVar;
    } else if (envVar) {
      const added = {
        id: e.id,
        display_name: typeof e.display_name === 'string' && e.display_name ? e.display_name : e.id,
        env_var: envVar,
        key_prefix: typeof e.key_prefix === 'string' ? e.key_prefix || null : null,
        key_prefixes: Array.isArray(e.key_prefixes) ? e.key_prefixes : null,
        models: Array.isArray(e.models) ? e.models : [],
      };
      providers.push(added);
      pmap.set(e.id, added);
    }
  }
  const cmap = byId(channels);
  for (const e of asEntries(readJson(path.join(BRAIN_DIR, 'channels.json'), null))) {
    if (cmap.has(e.id)) {
      const cur = cmap.get(e.id);
      if (typeof e.display_name === 'string' && e.display_name) cur.display_name = e.display_name;
      if (typeof e.name === 'string' && e.name && !e.display_name) cur.display_name = e.name;
    }
  }
  return { providers, channels, slots: buildSlots(providers, channels) };
}

function envPath() {
  return path.join(process.env.LOCALAPPDATA || '', 'hermes', '.env');
}

// Parse the .env file into a Set of var names with a non-empty value.
// Values are never stored, returned, or logged — presence only.
function readPresentVars() {
  const present = new Set();
  let found = false;
  try {
    const text = fs.readFileSync(envPath(), 'utf-8');
    found = true;
    for (const line of text.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith('#')) continue;
      const eq = line.indexOf('=');
      if (eq < 0) continue;
      const key = line.slice(0, eq).trim();
      const value = line.slice(eq + 1).trim();
      if (key && value) present.add(key);
    }
  } catch {
    // .env missing or unreadable — everything reports NOT SET.
  }
  return { present, found };
}

// Validate one submitted key. Returns an error string, or '' if ok.
// The error names the expected shape; the submitted key is NEVER
// included in any error, log, or response.
function validateKey(slot, key) {
  if (typeof key !== 'string' || key.length === 0) return 'key is empty';
  if (/\s/.test(key)) return 'key must not contain spaces or newlines — paste the key exactly as shown';
  if (slot.validate === 'digits') {
    if (!/^\d{5,}$/.test(key)) return `expected ${slot.env_var} to be digits only (the Phone Number ID from Meta)`;
    return '';
  }
  if (slot.validate === 'telegram_token') {
    if (!/^\d+:[A-Za-z0-9_-]{20,}$/.test(key)) {
      return 'expected a Telegram bot token like 123456789:ABC... (digits, a colon, then the secret)';
    }
    return '';
  }
  const prefixes = slot.key_prefixes || (slot.key_prefix ? [slot.key_prefix] : []);
  if (prefixes.length > 0 && !prefixes.some((p) => key.startsWith(p))) {
    const shown = prefixes.length === 1 ? prefixes[0] : prefixes.join(' or ');
    return `expected the key to start with ${shown}`;
  }
  if (key.length < 20) return 'expected a key of at least 20 characters (no spaces)';
  return '';
}

// Write/update ONE line in the .env file, atomically (temp file in the
// same directory + rename). Every other line is preserved byte-for-byte
// (same text, same order); a duplicate line for the same var is removed
// so the var appears exactly once.
function saveEnvVar(envVar, value) {
  const file = envPath();
  fs.mkdirSync(path.dirname(file), { recursive: true });
  let text = '';
  try {
    text = fs.readFileSync(file, 'utf-8');
  } catch {
    text = '';
  }
  const eol = text.includes('\r\n') ? '\r\n' : '\n';
  const lines = text === '' ? [] : text.split(/\r?\n/);
  let replaced = false;
  const out = [];
  for (const line of lines) {
    const eq = line.indexOf('=');
    const name = eq >= 0 ? line.slice(0, eq).trim() : '';
    if (name === envVar && !line.trim().startsWith('#')) {
      if (!replaced) {
        out.push(`${envVar}=${value}`);
        replaced = true;
      }
      // Later duplicate lines for the same var are dropped.
      continue;
    }
    out.push(line);
  }
  if (!replaced) {
    while (out.length > 0 && out[out.length - 1] === '') out.pop();
    out.push(`${envVar}=${value}`);
  }
  let next = out.join(eol);
  if (!next.endsWith(eol)) next += eol;
  const tmp = `${file}.tmp-${process.pid}`;
  fs.writeFileSync(tmp, next, 'utf-8');
  fs.renameSync(tmp, file);
}

export async function GET() {
  const { providers, channels, slots } = loadRegistry();
  const { present, found } = readPresentVars();
  const providersOut = {};
  for (const p of providers) {
    providersOut[p.id] = {
      key: p.env_var ? present.has(p.env_var) : false,
      display_name: p.display_name,
      env_var: p.env_var,
      needs_key: p.needs_key !== false,
      models: p.models || [],
    };
  }
  const channelsOut = {};
  for (const c of channels) {
    const keys = {};
    for (const v of c.env_vars) keys[v] = present.has(v);
    channelsOut[c.id] = { display_name: c.display_name, keys, env_vars: [...c.env_vars], note: c.note || '' };
  }
  return NextResponse.json({
    envFound: found,
    envPath: envPath(),
    // Legacy shape — the old dashboard badges read exactly this.
    keys: { GOOGLE_API_KEY: present.has('GOOGLE_API_KEY'), TELEGRAM_BOT_TOKEN: present.has('TELEGRAM_BOT_TOKEN') },
    providers: providersOut,
    channels: channelsOut,
    slots: slots.map((s) => ({
      id: s.id,
      kind: s.kind,
      display_name: s.display_name,
      env_var: s.env_var,
      set: present.has(s.env_var),
    })),
  });
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json' }, { status: 400 });
  }
  const provider = typeof body.provider === 'string' ? body.provider.trim() : '';
  // Provider ids are lowercase snake_case only — anything with a slash,
  // dot, or other path character is rejected outright.
  if (!/^[a-z0-9_]+$/.test(provider)) {
    return NextResponse.json({ error: 'unknown provider — pick one from the Keys section list' }, { status: 400 });
  }
  const { slots } = loadRegistry();
  const slot = slots.find((s) => s.id === provider);
  if (!slot) {
    return NextResponse.json({ error: 'unknown provider — pick one from the Keys section list' }, { status: 400 });
  }
  const key = typeof body.key === 'string' ? body.key.trim() : '';
  const err = validateKey(slot, key);
  if (err) {
    return NextResponse.json({ error: err }, { status: 400 });
  }
  try {
    saveEnvVar(slot.env_var, key);
  } catch {
    return NextResponse.json({ error: 'could not write the .env file' }, { status: 500 });
  }
  // Never the value — only that it is now present.
  return NextResponse.json({ ok: true, provider: slot.id, env_var: slot.env_var, key_present: true });
}
