import { NextResponse } from 'next/server';
import path from 'node:path';
import fs from 'node:fs';
import { readJson, writeJson } from '@/lib/dashboard-server';

// GET /api/team -> { agents: [...], active: "<id>" }
// POST /api/team { action: "rename", id, name } -> { ok: true, agents, active }
// POST /api/team { action: "set-active", id } -> { ok: true, agents, active }
// Backing files: <jarvis-root>/brain/agents/<id>.json (one per agent)
// and <jarvis-root>/brain/agents/active.json { active: "<id>" }.
// Jarvis root resolves from the orb-ui working directory: process.cwd()
// is ...\jarvis\orb-ui, so the jarvis root is its parent — same rule as
// the dashboard-server lib. This route never reads or returns .env or
// token values, and never accepts a team name that looks like a key.

const JARVIS_ROOT = path.resolve(process.cwd(), '..');
const AGENTS_DIR = path.join(JARVIS_ROOT, 'brain', 'agents');
const ACTIVE_FILE = path.join(AGENTS_DIR, 'active.json');
const AGENT_IDS = ['sherif', 'mazen', 'momen', 'ahmed'];
const MAX_NAME_LEN = 50;

// Credential-looking strings are rejected as team names — same idea as
// the memory route's looksLikeCredential, extended with the Groq
// ("gsk_") and Cerebras ("csk-") key prefixes the brain can use.
function looksLikeCredential(text) {
  if (text.includes('sk-') || text.includes('AIza')) return true;
  if (text.includes('AQ.') || text.includes('gsk_') || text.includes('csk-')) return true;
  if (text.length > MAX_NAME_LEN) return true;
  return false;
}

function agentFile(id) {
  return path.join(AGENTS_DIR, `${id}.json`);
}

function loadAgents() {
  const agents = [];
  for (const id of AGENT_IDS) {
    const agent = readJson(agentFile(id), null);
    if (agent && typeof agent === 'object' && agent.id) agents.push(agent);
  }
  return agents;
}

function loadActiveId() {
  const data = readJson(ACTIVE_FILE, { active: '' });
  return typeof data.active === 'string' ? data.active : '';
}

function saveAgent(agent) {
  fs.mkdirSync(AGENTS_DIR, { recursive: true });
  writeJson(agentFile(agent.id), agent);
}

function saveActiveId(id) {
  fs.mkdirSync(AGENTS_DIR, { recursive: true });
  writeJson(ACTIVE_FILE, { active: id });
}

function validName(name) {
  if (!name) return 'empty name — اكتب اسماً أولاً';
  if (name.length > MAX_NAME_LEN) {
    return `name too long (max ${MAX_NAME_LEN} chars) — الاسم أطول من ${MAX_NAME_LEN} حرف`;
  }
  if (name.includes('/') || name.includes('\\')) {
    return 'name must not contain path separators — الاسم لا يحتوي على / أو \\';
  }
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(name)) {
    return 'name must not contain control characters — الاسم لا يحتوي على رموز تحكم';
  }
  if (looksLikeCredential(name)) {
    return 'looks like a key/token — لن أقبل اسماً يشبه مفتاحاً أو رمزاً';
  }
  return null;
}

export async function GET() {
  return NextResponse.json({ agents: loadAgents(), active: loadActiveId() });
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'bad json — أرسل JSON صحيح' }, { status: 400 });
  }
  const action = String(body.action || '').trim();

  if (action === 'rename') {
    const id = String(body.id || '').trim().toLowerCase();
    const name = String(body.name || '').trim();
    const agents = loadAgents();
    const agent = agents.find((a) => a.id === id);
    if (!agent) {
      return NextResponse.json({ error: 'unknown agent — الوكيل غير معروف' }, { status: 400 });
    }
    const nameError = validName(name);
    if (nameError) {
      return NextResponse.json({ error: nameError }, { status: 400 });
    }
    agent.name = name;
    saveAgent(agent);
    return NextResponse.json({ ok: true, agents: loadAgents(), active: loadActiveId() });
  }

  if (action === 'set-active') {
    const id = String(body.id || '').trim().toLowerCase();
    const agents = loadAgents();
    if (!agents.some((a) => a.id === id)) {
      return NextResponse.json({ error: 'unknown agent — الوكيل غير معروف' }, { status: 400 });
    }
    saveActiveId(id);
    return NextResponse.json({ ok: true, agents, active: id });
  }

  return NextResponse.json(
    { error: 'unknown action — استخدم rename أو set-active' },
    { status: 400 },
  );
}
