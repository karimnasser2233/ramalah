import { NextResponse } from 'next/server';
import fs from 'node:fs';
import path from 'node:path';
import {
  BRAIN_DIR,
  FREE_GEMINI_MODELS,
  DEFAULT_MODEL,
  readJson,
  writeJson,
  probeOllama,
} from '@/lib/dashboard-server';

// GET /api/model -> { provider, model, fallbacks, freeModels, ollama, providers }
// POST /api/model { provider, model, fallbacks? } -> saves brain/model.json
//   provider: 'gemini' | 'groq' | 'cerebras' | 'ollama'
//   - gemini: only free Gemini models are allowed.
//   - groq / cerebras: only the static free-model allowlists below.
//   - ollama: allowed only if the local Ollama server actually lists it.
//   - fallbacks (optional array): each entry validated the same way;
//     a missing fallbacks field leaves the stored fallbacks untouched.
//   - API keys are NEVER accepted here: a body containing
//     GROQ_API_KEY / CEREBRAS_API_KEY / GOOGLE_API_KEY is rejected 400.
// Key status is presence-only, read from %LOCALAPPDATA%\hermes\.env
// (same approach as /api/keys): booleans only, values never read into
// a response, never logged, never printed.

const MODEL_FILE = path.join(BRAIN_DIR, 'model.json');

// Static free-model allowlists (verified against the live Groq list
// 27 Nov 2026; research report 2026-11-26 §4 is superseded here).
// Deliberately NOT fetched live — free tiers rotate and the brain pins
// these IDs; re-check the providers' model lists at signup time.
export const GROQ_MODELS = [
  'openai/gpt-oss-120b',
  'openai/gpt-oss-20b',
  'qwen/qwen3.8-27b',
];
export const CEREBRAS_MODELS = [
  'qwen-3-235b-a22b-instruct-2507',
  'gpt-oss-120b',
];

const PROVIDERS = ['gemini', 'groq', 'cerebras', 'ollama'];
const KEY_NAMES = ['GROQ_API_KEY', 'CEREBRAS_API_KEY'];

// Universal provider registry (must match brain/providers.json and
// /api/keys): extra LLM providers whose models become selectable once
// their key is present in %LOCALAPPDATA%\hermes\.env. Each entry lists
// the env var and the models the brain knows for that provider; an
// empty models list means "key present, models come from the registry
// file when the brain worker adds them". Only providers WITH a key
// present are added to the GET response. google/gemini is the default
// provider (freeModels) and ollama/groq/cerebras are handled below,
// so they are not repeated here.
const REGISTRY_PROVIDERS = [
  { id: 'openai', display_name: 'OpenAI', env_var: 'OPENAI_API_KEY', models: [] },
  { id: 'anthropic', display_name: 'Anthropic (Claude)', env_var: 'ANTHROPIC_API_KEY', models: [] },
  { id: 'xai', display_name: 'xAI (Grok)', env_var: 'XAI_API_KEY', models: [] },
  { id: 'deepseek', display_name: 'DeepSeek', env_var: 'DEEPSEEK_API_KEY', models: [] },
  { id: 'mistral', display_name: 'Mistral', env_var: 'MISTRAL_API_KEY', models: [] },
  { id: 'together', display_name: 'Together AI', env_var: 'TOGETHER_API_KEY', models: [] },
  { id: 'openrouter', display_name: 'OpenRouter', env_var: 'OPENROUTER_API_KEY', models: [] },
  { id: 'huggingface', display_name: 'Hugging Face', env_var: 'HF_TOKEN', models: [] },
  { id: 'perplexity', display_name: 'Perplexity', env_var: 'PERPLEXITY_API_KEY', models: [] },
  { id: 'meta', display_name: 'Meta (Llama)', env_var: 'LLAMA_API_KEY', models: [] },
  { id: 'cohere', display_name: 'Cohere', env_var: 'COHERE_API_KEY', models: [] },
  { id: 'ai21', display_name: 'AI21 Labs', env_var: 'AI21_API_KEY', models: [] },
];

// Overlay brain/providers.json when present (display names / models).
function registryProviders() {
  const list = REGISTRY_PROVIDERS.map((p) => ({ ...p, display_name: p.display_name || p.id }));
  const data = readJson(path.join(BRAIN_DIR, 'providers.json'), null);
  if (data && typeof data === 'object') {
    const entries = Array.isArray(data)
      ? data.filter((e) => e && typeof e === 'object' && typeof e.id === 'string')
      : Array.isArray(data.providers)
        ? data.providers.filter((e) => e && typeof e === 'object' && typeof e.id === 'string')
        : Object.entries(data).map(([id, v]) => ({ id, ...(v && typeof v === 'object' ? v : {}) }));
    for (const e of entries) {
      const cur = list.find((p) => p.id === e.id);
      if (!cur) continue;
      if (typeof e.display_name === 'string' && e.display_name) cur.display_name = e.display_name;
      if (typeof e.name === 'string' && e.name && !e.display_name) cur.display_name = e.name;
      if (Array.isArray(e.models)) cur.models = e.models;
      else if (Array.isArray(e.default_models)) cur.models = e.default_models;
    }
  }
  return list;
}

function readProviderKeys() {
  const present = { GROQ_API_KEY: false, CEREBRAS_API_KEY: false };
  const allNames = new Set([...KEY_NAMES, ...REGISTRY_PROVIDERS.map((p) => p.env_var)]);
  const envPath = path.join(process.env.LOCALAPPDATA || '', 'hermes', '.env');
  try {
    const text = fs.readFileSync(envPath, 'utf-8');
    for (const line of text.split(/\r?\n/)) {
      const eq = line.indexOf('=');
      if (eq < 0) continue;
      const key = line.slice(0, eq).trim();
      const value = line.slice(eq + 1).trim();
      if (allNames.has(key) && value) present[key] = true;
    }
  } catch {
    // .env missing or unreadable — both keys report NOT SET.
  }
  return present;
}

// Validate one provider+model pair. Returns an error string, or '' if ok.
// ollamaModelList is the live list from probeOllama(); for fallback
// entries the same live list is used when the provider is ollama — but
// the task spec says ollama fallbacks accept any non-empty string, so
// `ollamaStrict` selects which rule applies (primary = strict).
function validatePair(provider, model, ollamaModelList, ollamaStrict) {
  if (!PROVIDERS.includes(provider)) return `unknown provider: ${provider}`;
  if (typeof model !== 'string' || !model.trim()) return 'model is empty';
  const m = model.trim();
  if (provider === 'gemini' && !FREE_GEMINI_MODELS.includes(m)) {
    return 'model not in the free allowlist';
  }
  if (provider === 'groq' && !GROQ_MODELS.includes(m)) {
    return `Groq model not in the free allowlist: ${m}`;
  }
  if (provider === 'cerebras' && !CEREBRAS_MODELS.includes(m)) {
    return `Cerebras model not in the free allowlist: ${m}`;
  }
  if (provider === 'ollama') {
    if (ollamaStrict && !ollamaModelList.includes(m)) {
      return 'Ollama model not available on this machine';
    }
    // Non-strict (fallback entries): any non-empty string is accepted.
  }
  return '';
}

export async function GET() {
  const cfg = readJson(MODEL_FILE, { provider: 'gemini', model: DEFAULT_MODEL });
  const ollama = await probeOllama();
  const keys = readProviderKeys();
  const providers = {
    groq: { key: keys.GROQ_API_KEY, models: GROQ_MODELS },
    cerebras: { key: keys.CEREBRAS_API_KEY, models: CEREBRAS_MODELS },
    ollama: { available: ollama.available, models: ollama.models },
  };
  // Registry providers with a key present (same shape as groq/cerebras).
  for (const p of registryProviders()) {
    if (keys[p.env_var]) {
      providers[p.id] = { key: true, models: p.models || [], display_name: p.display_name };
    }
  }
  return NextResponse.json({
    provider: cfg.provider || 'gemini',
    model: cfg.model || DEFAULT_MODEL,
    fallbacks: Array.isArray(cfg.fallbacks) ? cfg.fallbacks : [],
    freeModels: FREE_GEMINI_MODELS,
    ollama,
    providers,
  });
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json' }, { status: 400 });
  }

  // Keys are never accepted through this route.
  for (const k of ['GROQ_API_KEY', 'CEREBRAS_API_KEY', 'GOOGLE_API_KEY', ...REGISTRY_PROVIDERS.map((p) => p.env_var)]) {
    if (Object.prototype.hasOwnProperty.call(body, k)) {
      return NextResponse.json(
        { error: `API keys are not accepted here — put ${k} in %LOCALAPPDATA%\\hermes\\.env manually` },
        { status: 400 },
      );
    }
  }

  const provider = String(body.provider || 'gemini');
  const model = String(body.model || '').trim();

  const ollama = await probeOllama();
  const primaryError = validatePair(provider, model, ollama.models, true);
  if (primaryError) {
    return NextResponse.json({ error: primaryError }, { status: 400 });
  }

  // Optional fallbacks array — validated entry by entry; a missing field
  // leaves the stored fallbacks untouched.
  const current = readJson(MODEL_FILE, { provider: 'gemini', model: DEFAULT_MODEL });
  let fallbacks = Array.isArray(current.fallbacks) ? current.fallbacks : [];
  if (Object.prototype.hasOwnProperty.call(body, 'fallbacks')) {
    if (!Array.isArray(body.fallbacks)) {
      return NextResponse.json({ error: 'fallbacks must be an array' }, { status: 400 });
    }
    const cleaned = [];
    for (let i = 0; i < body.fallbacks.length; i++) {
      const entry = body.fallbacks[i];
      if (!entry || typeof entry !== 'object' || Array.isArray(entry)) {
        return NextResponse.json(
          { error: `fallbacks[${i}] must be an object {provider, model}` },
          { status: 400 },
        );
      }
      const fp = String(entry.provider || '');
      const fm = String(entry.model || '').trim();
      const err = validatePair(fp, fm, ollama.models, false);
      if (err) {
        return NextResponse.json(
          { error: `fallbacks[${i}]: ${err}` },
          { status: 400 },
        );
      }
      const cleanEntry = { provider: fp, model: fm };
      if (entry.arabic_only === true) cleanEntry.arabic_only = true;
      cleaned.push(cleanEntry);
    }
    fallbacks = cleaned;
  }

  const saved = { provider, model };
  if (fallbacks.length > 0) saved.fallbacks = fallbacks;
  writeJson(MODEL_FILE, saved);
  return NextResponse.json({ ok: true, provider, model, fallbacks: saved.fallbacks || [] });
}
