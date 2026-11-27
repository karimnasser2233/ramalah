# Batch H — patch specs for shared files (Zoie items 185–189)

Batch H did NOT edit these files directly (the coordinator is applying
other batches' patch specs to them concurrently). Each patch below
gives the exact file, anchor (`old_text`, copied verbatim from the
file as read on 2026-11-27) and replacement (`new_text`). Apply with
`muse.edit` semantics (exact match, first occurrence).

Files Batch H DID create directly (new files, no conflicts):
`business/`, `mcp/`, `website/chat-widget.js`, `website/chat-widget.md`,
`orb-ui/app/api/leads/route.js`, `orb-ui/app/api/metrics/route.js`,
`brain/tool_defs/leads_*.json`, `book_viewing.json`, `list_bookings.json`,
`booking_outcome.json`, `metrics_summary.json`,
`brain/tools_impl/leads_*.py`, `book_viewing.py`, `list_bookings.py`,
`booking_outcome.py`, `metrics_summary.py`, this file.

No patch is needed for `brain/zaky_brain_server.py` or
`brain/tools.json`: the server merges `brain/tool_defs/*.json`
automatically (see `brain/tool_defs/README.md`), so the 8 new tools
are picked up with no server change. No patch is needed for
`orb-ui/app/api/chat/route.js` either — the widget uses its existing
`POST /api/chat` contract.

---

## Patch 1 — Morning Brief feed (items 185 + 187)

**File:** `routines/morning_brief.py`
**Owner:** whoever owns the brief (Batch H requests, does not apply).

Adds the leads + bookings lines to the brief. Every call is guarded:
a missing business module never stops the brief.

**Anchor (`old_text`):**

```python
        "🧠 المخ شغال" if _http_up(BRAIN_URL) else "🧠 المخ متوقف",
        "🟢 الواجهة شغالة" if _http_up(ORB_URL) else "🔴 الواجهة متوقفة",
    ]
    return "\n".join(lines)
```

**Replacement (`new_text`):**

```python
        "🧠 المخ شغال" if _http_up(BRAIN_URL) else "🧠 المخ متوقف",
        "🟢 الواجهة شغالة" if _http_up(ORB_URL) else "🔴 الواجهة متوقفة",
    ]
    lines.extend(_business_brief_lines())
    return "\n".join(lines)


def _business_brief_lines() -> list[str]:
    """Leads due a follow-up + today's viewings (items 185/187).

    Guarded: any failure returns [] so the brief never breaks.
    """
    out: list[str] = []
    try:
        sys.path.insert(0, str(_JARVIS_ROOT / "business"))
        import leads  # noqa: E402
        import bookings  # noqa: E402
        out.extend(leads.morning_brief_lines())
        out.extend(bookings.bookings_today_lines())
    except Exception as exc:  # noqa: BLE001
        print(f"[brief] business lines unavailable: {exc}", file=sys.stderr)
    return out
```

---

## Patch 2 — Dashboard: Business metrics + Leads pipeline + MCP access (items 185/186/189)

**File:** `orb-ui/app/dashboard/page.js`
**Owner:** Batch G (owns the dashboard). Anchors below are identical
in both trees (`jarvis/` and `jarvis-setup-all/`); the setup-all tree
has extra team/versions/proposals state that this patch does not touch.

### 2a — state + loaders

**Anchor (`old_text`):**

```js
  const [callBusy, setCallBusy] = useState(false);
```

**Replacement (`new_text`):**

```js
  const [callBusy, setCallBusy] = useState(false);
  // Batch H — business metrics (189), leads pipeline (185), MCP (186).
  const [bizMetrics, setBizMetrics] = useState(null);
  const [bizMetricsErr, setBizMetricsErr] = useState('');
  const [leadsSummary, setLeadsSummary] = useState(null);
  const [leadsErr, setLeadsErr] = useState('');
  const [mcpTokens, setMcpTokens] = useState([]);
```

**Anchor (`old_text`):**

```js
  useEffect(() => {
    loadAll();
  }, [loadAll]);
```

**Replacement (`new_text`):**

```js
  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // Batch H — business metrics + leads pipeline (empty = zeros, never faked).
  useEffect(() => {
    (async () => {
      try {
        const m = await (await fetch('/api/metrics')).json();
        setBizMetrics(m);
      } catch { setBizMetricsErr('تعذر تحميل أرقام الأعمال'); }
      try {
        const l = await (await fetch('/api/leads')).json();
        setLeadsSummary(l);
      } catch { setLeadsErr('تعذر تحميل العملاء'); }
    })();
  }, []);
```

### 2b — sections (insert before the Brain tools section)

**Anchor (`old_text`):**

```jsx
      <section>
        <h2>Brain tools — أدوات زكي</h2>
```

**Replacement (`new_text`):**

```jsx
      <section>
        <h2>Business metrics — أرقام الأعمال</h2>
        {bizMetricsErr && <p className="dash-note">{bizMetricsErr}</p>}
        {bizMetrics && bizMetrics.ok ? (
          <ul className="dash-list">
            <li>استفسارات اليوم: {bizMetrics.today?.counts?.enquiry ?? 0} — آخر 7 أيام: {bizMetrics.last_7d?.counts?.enquiry ?? 0}</li>
            <li>معاينات محجوزة (7 أيام): {bizMetrics.last_7d?.counts?.booking ?? 0} — حضرت: {bizMetrics.last_7d?.counts?.viewing_showed ?? 0} — لم تحضر: {bizMetrics.last_7d?.counts?.viewing_no_show ?? 0}</li>
            <li>طلبات (7 أيام): {bizMetrics.last_7d?.counts?.order ?? 0} — متابعات: {bizMetrics.last_7d?.counts?.followup ?? 0} — إعادة تواصل: {bizMetrics.last_7d?.counts?.reengagement ?? 0}</li>
            <li>زمن الرد: {bizMetrics.last_7d?.response_time?.avg_seconds != null ? `${bizMetrics.last_7d.response_time.avg_seconds} ثانية (من ${bizMetrics.last_7d.response_time.count} رد)` : 'لم يُسجَّل زمن رد بعد'}</li>
          </ul>
        ) : (
          <p className="dash-note">لا توجد أحداث أعمال مسجلة بعد — الأرقام صفر حتى أول استفسار. (أرقام المزوّدين في قسم الاستخدام #42، وليست هذه.)</p>
        )}
      </section>

      <section>
        <h2>Leads pipeline — قائمة العملاء</h2>
        {leadsErr && <p className="dash-note">{leadsErr}</p>}
        {leadsSummary && leadsSummary.ok ? (
          <ul className="dash-list">
            <li>الإجمالي: {leadsSummary.total} — جديد: {leadsSummary.by_status?.new ?? 0} — مؤهل: {leadsSummary.by_status?.qualified ?? 0} — محجوز: {leadsSummary.by_status?.booked ?? 0} — بارد: {leadsSummary.by_status?.cold ?? 0}</li>
            <li>متابعة مستحقة: {leadsSummary.due_followup ?? 0} — إعادة تواصل: {leadsSummary.due_reengage ?? 0}</li>
          </ul>
        ) : (
          <p className="dash-note">لا يوجد عملاء في قائمة المتابعة بعد.</p>
        )}
        <p className="dash-note">المتابعات مسودات فقط — كريم يوافق عليها من صندوق الموافقات قبل أي إرسال.</p>
      </section>

      <section>
        <h2>MCP access — وصول الذكاء الخارجي</h2>
        <p className="dash-note">
          Claude / ChatGPT / Cursor يقرأون بيانات زاكي عبر خادم MCP
          (mcp/zaky_mcp_server.py) بصلاحيات محددة وقابلة للإلغاء.
          إصدار/إلغاء التوكن من الطرفية:
          <code>python mcp\zaky_mcp_server.py --issue-token --name cursor --scopes read:memory,read:units</code>
          — التوكن يظهر مرة واحدة فقط، ويُحفظ كهاش فقط. لا إرسال ولا حذف عبر MCP.
        </p>
      </section>

      <section>
        <h2>Brain tools — أدوات زكي</h2>
```

---

## Patch 3 — Website chat widget include (item 188)

**File:** `website/index.html`
**Owner:** Batch E (owns that file).

**Anchor (`old_text`):**

```html
</body>
```

**Replacement (`new_text`):**

```html
<script src="chat-widget.js"></script>
<script>
  // Chat endpoint: the orb's /api/chat when reachable, else the free
  // relay (item 155) when it exists. When unreachable the widget says
  // so plainly and works in lead-capture mode — it never fakes live chat.
  window.ZAKY_WIDGET = { endpoint: '', leadsEndpoint: '/api/leads', whatsapp: '201067608900' };
</script>
</body>
```

**Note:** `website/index.html` in this repo is the **Ramalah product
page**, not the EASY landing pages (Easy Solution / Easy Fashion
live on Vercel). The same `<script>` include belongs on the EASY
pages — add `chat-widget.js` next to each page's `index.html` on
Vercel when redeploying them. See `website/chat-widget.md`.

---

## Patch 4 — Calendar write scope (item 187, one-time consent)

**File:** `channels/google_auth.py`
**Owner:** whoever owns Google auth. This is a scope step-up: Karim
must re-run OAuth once and approve the new permission on Google's
own consent screen. Until he does, `book_viewing` fails cleanly
(see `business/bookings.py` `CONSENT_STEPS`) and no booking is faked.

### 4a — docstring (scope list)

**Anchor (`old_text`):**

```
  Calendar: https://www.googleapis.com/auth/calendar.readonly
```

**Replacement (`new_text`):**

```
  Calendar: https://www.googleapis.com/auth/calendar.readonly
            https://www.googleapis.com/auth/calendar.events  (write:
            bookings only — needs a one-time re-consent by Karim;
            read-only keeps working without it)
```

### 4b — scopes constant

**Anchor (`old_text`):**

```python
CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
]
```

**Replacement (`new_text`):**

```python
CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
]
# Write scope for the booking engine (item 187). Kept separate from
# CALENDAR_SCOPES on purpose: nothing requests it until Karim
# re-authorises with --authorize calendar-write (one-time consent on
# Google's own screen). Zaky never sees the Google password.
CALENDAR_WRITE_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
]
```

### 4c — authorize CLI

**Anchor (`old_text`):**

```python
    if "calendar" in wanted:
        scopes += CALENDAR_SCOPES
    if not scopes:
        print("unknown service — use: gmail calendar")
        return 1
```

**Replacement (`new_text`):**

```python
    if "calendar" in wanted:
        scopes += CALENDAR_SCOPES
    if "calendar-write" in wanted:
        scopes += CALENDAR_WRITE_SCOPES
    if not scopes:
        print("unknown service — use: gmail calendar calendar-write")
        return 1
```

And in the `--authorize` help text (`help="services to authorize: ..."`),
add `calendar-write` to the listed services.
