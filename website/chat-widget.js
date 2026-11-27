/**
 * Ramalah website chat widget (Zoie item 188).
 *
 * A small embeddable chat snippet for the EASY pages (Easy Solution
 * real-estate landing page + Easy Fashion store). Arabic + English.
 * Greets visitors, answers from the same knowledge (units, suits,
 * prices, shipping), hands off to WhatsApp when the visitor wants a
 * human, and captures the lead into the pipeline (item 185).
 *
 * HONESTY RULE — READ THIS FIRST:
 * The EASY pages are static on Vercel and the laptop brain is NOT
 * publicly reachable, so this widget MUST NOT fake live chat.
 *   - It POSTs to a configurable endpoint (default: the orb's
 *     /api/chat when reachable, else the free relay from item 155
 *     when it exists — set window.RAMALAH_CHAT_ENDPOINT).
 *   - When the endpoint is unreachable it works in LEAD-CAPTURE
 *     MODE: it says so plainly ("الذكاء الاصطناعي غير متصل الآن"),
 *     collects name / phone / interest, stores the lead locally,
 *     tries POST /api/leads, and offers a WhatsApp deep-link to
 *     +20 1067608900. It never pretends Ramalah answered live.
 *
 * No dependencies, no tracking, no keys. Include once, before </body>:
 *   <script src="chat-widget.js"></script>
 *   <script>window.RAMALAH_WIDGET = { endpoint: '', whatsapp: '201067608900' };</script>
 */
(function () {
  'use strict';

  var CFG = (window.RAMALAH_WIDGET || window.ZAKY_WIDGET || {});
  var ENDPOINT = CFG.endpoint || '/api/chat';
  var LEADS_ENDPOINT = CFG.leadsEndpoint || '/api/leads';
  var WHATSAPP = CFG.whatsapp || '201067608900';
  var LANG = (CFG.lang === 'en' || (navigator.language || '').indexOf('ar') !== 0) ? 'en' : 'ar';

  var T = {
    ar: {
      title: 'اسأل ذكي — Easy',
      greet: 'أهلاً بيك! أنا ذكي. اسألني عن الوحدات أو التريننج، أو سيب بياناتك وأنا أرجع لك.',
      offline: 'الذكاء الاصطناعي غير متصل الآن — سيب اسمك ورقمك واهتمامك وهنرجع لك، أو كلمنا واتساب.',
      placeholder: 'اكتب سؤالك…',
      send: 'إرسال',
      name: 'الاسم',
      phone: 'رقم الموبايل',
      interest: 'مهتم بإيه؟ (مثال: شقة في زايد، تريننج أسود)',
      saveLead: 'سيب بياناتك وهنرجع لك',
      saved: 'تمام! بياناتك اتسجلت وهنرجع لك قريب. لو مستعجل، كلمنا واتساب.',
      whatsapp: 'كلمّنا واتساب',
      close: 'إغلاق',
      suits: 'التريننج الأوفرسايز 2500 جنيه، الدفع عند الاستلام. الشحن: القاهرة والجيزة 50 جنيه، باقي المحافظات 75 جنيه. المقاسات بالوزن: 60-80 و 80-100 كيلو. الألوان: أسود، أوف وايت، بيرجاندي، بني.',
      units: 'وحدات Easy Solution ريسيل موثّقة في الشيخ زايد وأكتوبر والتجمع. قولي الميزانية والمنطقة وأنا أرشح لك — أو سيب رقمك وهنكلمك بالتفاصيل.',
      shipping: 'الشحن: القاهرة والجيزة 50 جنيه، باقي المحافظات 75 جنيه. الدفع عند الاستلام بعد المعاينة.',
      human: 'تمام — ممكن تكمل معانا واتساب على نفس الرقم، أو سيب بياناتك وهنكلمك.'
    },
    en: {
      title: 'Ask Ramalah — Easy',
      greet: 'Hi! I am Ramalah. Ask me about units or tracksuits, or leave your details and I will get back to you.',
      offline: 'Live AI is offline right now — leave your name, phone and interest and we will call you back, or reach us on WhatsApp.',
      placeholder: 'Type your question…',
      send: 'Send',
      name: 'Name',
      phone: 'Mobile number',
      interest: 'What are you interested in? (e.g. flat in Zayed, black tracksuit)',
      saveLead: 'Leave your details',
      saved: 'Done! Your details are saved and we will call you soon. In a hurry? Message us on WhatsApp.',
      whatsapp: 'Chat on WhatsApp',
      close: 'Close',
      suits: 'The oversize tracksuit is EGP 2,500, cash on delivery. Shipping: Cairo/Giza EGP 50, other governorates EGP 75. Sizes by weight: 60-80 and 80-100 kg. Colours: black, off-white, burgundy, brown.',
      units: 'Easy Solution verified resale units in Sheikh Zayed, 6 October and New Cairo. Tell me your budget and area and I will suggest — or leave your number and we will call you with details.',
      shipping: 'Shipping: Cairo/Giza EGP 50, other governorates EGP 75. Cash on delivery after inspection.',
      human: 'Sure — continue with us on WhatsApp at the same number, or leave your details and we will call you.'
    }
  };

  var t = T[LANG];
  var live = null; // null = unknown, true = endpoint answered, false = offline

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function waLink(text) {
    return 'https://wa.me/' + WHATSAPP + '?text=' + encodeURIComponent(text || '');
  }

  function addMsg(role, text) {
    var box = document.getElementById('ramalah-chat-log');
    if (!box) return;
    var m = el('div', 'ramalah-msg ramalah-' + role, text);
    box.appendChild(m);
    box.scrollTop = box.scrollHeight;
  }

  function localAnswer(q) {
    var s = (q || '').toLowerCase();
    if (/سعر|بكام|price|how much|2500|٢٥٠٠/.test(s) || /تريننج|tracksuit|suit|هودي|hoodie/.test(s)) return t.suits;
    if (/شحن|توصيل|shipping|delivery/.test(s)) return t.shipping;
    if (/شقة|فيلا|وحدة|unit|flat|villa|زايد|zayed|أكتوبر|october/.test(s)) return t.units;
    if (/واتساب|whatsapp|بشري|human|حد يكلمني|call me/.test(s)) return t.human;
    return null;
  }

  function saveLeadLocal(lead) {
    try {
      var all = JSON.parse(localStorage.getItem('ramalah_widget_leads') || localStorage.getItem('zaky_widget_leads') || '[]');
      lead.at = new Date().toISOString();
      lead.source = 'website-widget';
      all.push(lead);
      localStorage.setItem('ramalah_widget_leads', JSON.stringify(all));
    } catch (e) { /* private mode — lead still goes to WhatsApp link */ }
    // Best-effort POST to the leads API (works when the orb is reachable).
    try {
      fetch(LEADS_ENDPOINT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(lead)
      }).catch(function () { /* offline — local copy + WhatsApp is the fallback */ });
    } catch (e) { /* no fetch — ignore */ }
  }

  function showLeadForm() {
    var box = document.getElementById('ramalah-chat-log');
    if (!box || document.getElementById('ramalah-lead-form')) return;
    var form = el('div', 'ramalah-lead-form');
    form.id = 'ramalah-lead-form';
    var name = el('input', 'ramalah-input'); name.placeholder = t.name;
    var phone = el('input', 'ramalah-input'); phone.placeholder = t.phone; phone.inputMode = 'tel';
    var interest = el('input', 'ramalah-input'); interest.placeholder = t.interest;
    var btn = el('button', 'ramalah-btn', t.saveLead);
    btn.onclick = function () {
      var lead = { name: name.value.trim(), phone: phone.value.trim(),
                    interest: interest.value.trim(), channel: 'website', kind: 'general' };
      if (!lead.name && !lead.phone) return;
      saveLeadLocal(lead);
      addMsg('bot', t.saved);
      var a = el('a', 'ramalah-btn ramalah-wa', t.whatsapp);
      a.href = waLink('أهلاً، أنا ' + (lead.name || '') + ' — مهتم بـ ' + (lead.interest || ''));
      a.target = '_blank'; a.rel = 'noopener';
      box.appendChild(a);
      form.remove();
    };
    form.appendChild(name); form.appendChild(phone); form.appendChild(interest);
    form.appendChild(btn);
    box.appendChild(form);
  }

  function askLive(q, done) {
    var ctrl = null;
    try { ctrl = new AbortController(); setTimeout(function () { ctrl.abort(); }, 8000); } catch (e) {}
    fetch(ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: q, lang: LANG }),
      signal: ctrl ? ctrl.signal : undefined
    }).then(function (r) { return r.json(); })
      .then(function (d) {
        if (d && (d.reply || d.text)) { live = true; done(String(d.reply || d.text)); }
        else { live = false; done(null); }
      })
      .catch(function () { live = false; done(null); });
  }

  function onSend() {
    var input = document.getElementById('ramalah-chat-input');
    var q = (input.value || '').trim();
    if (!q) return;
    input.value = '';
    addMsg('user', q);
    var local = localAnswer(q);
    if (local) { addMsg('bot', local); return; }
    if (live === false) { addMsg('bot', t.offline); showLeadForm(); return; }
    askLive(q, function (reply) {
      if (reply) { addMsg('bot', reply); return; }
      addMsg('bot', t.offline);
      showLeadForm();
    });
  }

  function build() {
    if (document.getElementById('ramalah-chat-widget')) return;
    var style = el('style');
    style.textContent = [
      '#ramalah-chat-widget{position:fixed;bottom:16px;inset-inline-end:16px;z-index:9999;font-family:system-ui,Tahoma,sans-serif}',
      '#ramalah-chat-btn{width:56px;height:56px;border-radius:50%;border:0;background:#d9962f;color:#fff;font-size:24px;cursor:pointer;box-shadow:0 4px 16px rgba(0,0,0,.3)}',
      '#ramalah-chat-panel{display:none;width:320px;max-width:calc(100vw - 32px);height:420px;max-height:70vh;background:#fff;color:#111;border-radius:12px;box-shadow:0 8px 32px rgba(0,0,0,.3);flex-direction:column;overflow:hidden;margin-bottom:12px}',
      '#ramalah-chat-panel.open{display:flex}',
      '#ramalah-chat-head{background:#d9962f;color:#fff;padding:10px 12px;font-weight:700;display:flex;justify-content:space-between;align-items:center}',
      '#ramalah-chat-head button{background:none;border:0;color:#fff;font-size:18px;cursor:pointer}',
      '#ramalah-chat-log{flex:1;overflow-y:auto;padding:10px;display:flex;flex-direction:column;gap:8px}',
      '.ramalah-msg{max-width:85%;padding:8px 10px;border-radius:10px;line-height:1.5;font-size:14px}',
      '.ramalah-user{align-self:flex-end;background:#dbeafe}',
      '.ramalah-bot{align-self:flex-start;background:#f3f4f6}',
      '#ramalah-chat-input-row{display:flex;gap:6px;padding:8px;border-top:1px solid #e5e7eb}',
      '#ramalah-chat-input{flex:1;padding:8px;border:1px solid #d1d5db;border-radius:8px;font-size:14px}',
      '.ramalah-btn{background:#d9962f;color:#fff;border:0;border-radius:8px;padding:8px 12px;cursor:pointer;font-size:14px}',
      '.ramalah-wa{display:inline-block;text-decoration:none;background:#25d366;margin:4px 10px;text-align:center}',
      '.ramalah-lead-form{display:flex;flex-direction:column;gap:6px;background:#fef3c7;padding:10px;border-radius:10px}',
      '.ramalah-input{padding:8px;border:1px solid #d1d5db;border-radius:8px;font-size:14px;width:100%;box-sizing:border-box}'
    ].join('\n');
    document.head.appendChild(style);

    var root = el('div'); root.id = 'ramalah-chat-widget';
    var panel = el('div'); panel.id = 'ramalah-chat-panel';
    var head = el('div'); head.id = 'ramalah-chat-head';
    head.appendChild(el('span', '', t.title));
    var x = el('button', '', '×'); x.onclick = function () { panel.classList.remove('open'); };
    head.appendChild(x);
    var log = el('div'); log.id = 'ramalah-chat-log';
    var row = el('div'); row.id = 'ramalah-chat-input-row';
    var input = el('input'); input.id = 'ramalah-chat-input'; input.placeholder = t.placeholder;
    input.addEventListener('keydown', function (e) { if (e.key === 'Enter') onSend(); });
    var send = el('button', 'ramalah-btn', t.send); send.onclick = onSend;
    row.appendChild(input); row.appendChild(send);
    panel.appendChild(head); panel.appendChild(log); panel.appendChild(row);
    var btn = el('button', '', '💬'); btn.id = 'ramalah-chat-btn'; btn.setAttribute('aria-label', t.title);
    btn.onclick = function () {
      panel.classList.toggle('open');
      if (panel.classList.contains('open') && !log.hasChildNodes()) addMsg('bot', t.greet);
    };
    root.appendChild(panel); root.appendChild(btn);
    document.body.appendChild(root);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build);
  else build();
})();
