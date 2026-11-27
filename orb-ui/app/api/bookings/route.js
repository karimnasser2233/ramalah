import { NextResponse } from 'next/server';
import { runPython } from '@/lib/python-run';

// GET /api/bookings — upcoming viewings for the dashboard (item 187).
// Proxies business/bookings.py --list (soonest first). Empty store
// returns an empty list, never invented bookings. Booking creation
// goes through the brain tool (book_viewing, approval-gated), not here.
export async function GET() {
  const res = await runPython('business/bookings.py', ['--list'], '', 30000);
  if (!res.ok || !res.data) {
    return NextResponse.json(
      { ok: false, bookings: [],
        note: 'Bookings unavailable — ' + (res.error || 'python failed') },
      { status: 502 });
  }
  return NextResponse.json(res.data);
}
