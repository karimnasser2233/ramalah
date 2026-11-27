import { NextResponse } from 'next/server';
import { runPython } from '@/lib/python-run';

// POST /api/leads — accept a lead from the website chat widget
// (item 188) and store it in the pipeline (item 185).
//   { name, phone, interest, channel, kind, budget_egp, area, mortgage,
//     size_kg, colour, design, governorate, unit_code, notes }
// Validates (name or phone required; phone digits/+ only), then proxies
// to business/leads.py --capture-json via stdin (no secrets in argv).
// GET /api/leads — pipeline summary for the dashboard (counts by
// status + quiet-due leads). Empty pipeline returns zeros, never
// invented numbers.

function cleanPhone(p) {
  return String(p || '').replace(/[\s()-]/g, '');
}

export async function POST(request) {
  let body = {};
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ ok: false, error: 'invalid JSON' }, { status: 400 });
  }
  const name = String(body.name || '').trim().slice(0, 100);
  const phone = cleanPhone(body.phone).slice(0, 20);
  const interest = String(body.interest || '').trim().slice(0, 500);
  if (!name && !phone) {
    return NextResponse.json(
      { ok: false, error: 'name or phone is required' }, { status: 400 });
  }
  if (phone && !/^\+?\d{7,15}$/.test(phone)) {
    return NextResponse.json(
      { ok: false, error: 'phone must be digits (optional leading +)' },
      { status: 400 });
  }
  const kind = ['real_estate', 'fashion', 'general'].includes(body.kind)
    ? body.kind : 'general';
  const lead = {
    name, phone, interest,
    channel: String(body.channel || 'website').slice(0, 40),
    source: String(body.source || 'website-widget').slice(0, 80),
    kind,
    budget_egp: body.budget_egp == null ? null : Number(body.budget_egp) || null,
    area: String(body.area || '').slice(0, 100),
    mortgage: String(body.mortgage || '').slice(0, 40),
    size_kg: String(body.size_kg || '').slice(0, 40),
    colour: String(body.colour || '').slice(0, 40),
    design: String(body.design || '').slice(0, 80),
    governorate: String(body.governorate || '').slice(0, 80),
    unit_code: String(body.unit_code || '').slice(0, 40),
    notes: String(body.notes || '').slice(0, 1000),
  };
  const res = await runPython('business/leads.py', ['--capture-json'],
    JSON.stringify(lead), 30000);
  if (!res.ok || !res.data) {
    return NextResponse.json(
      { ok: false, error: res.error || 'could not store the lead' },
      { status: 502 });
  }
  return NextResponse.json(res.data);
}

export async function GET() {
  const res = await runPython('business/leads.py', ['--summary-json'], '', 30000);
  if (!res.ok || !res.data) {
    return NextResponse.json(
      { ok: false, total: 0, by_status: {},
        note: 'Leads pipeline unavailable — ' + (res.error || 'python failed') },
      { status: 502 });
  }
  return NextResponse.json(res.data);
}
