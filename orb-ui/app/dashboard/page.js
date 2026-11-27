'use client';

import { useCallback, useEffect, useState } from 'react';

// Ramalah Control Panel — Luke-style dark dashboard (v4 rebrand).
// Status is probed live from /api/status; nothing is shown green unless
// its probe actually says so. All controls call the /api/* routes.

const DOT = {
  running: 'dot-green',
  connected: 'dot-green',
  down: 'dot-red',
  'not-connected': 'dot-amber',
  unknown: 'dot-grey',
  'on-demand': 'dot-grey',
};

// Brain tools — read-only list, must match brain/tools.json exactly.
// (brain/tools.json does not exist yet on this VM; this list is the one
// from the build brief, kept identical by name.)
const BRAIN_TOOLS = [  { name: 'get_time', ar: 'الوقت', desc: 'يعرف الوقت والتاريخ الحالي.' },
  { name: 'get_weather', ar: 'الطقس', desc: 'يعرف حالة الطقس لمدينة معينة.' },
  { name: 'phone_battery', ar: 'بطارية الهاتف', desc: 'يعرف نسبة بطارية الهاتف وحالة الشحن.' },
  { name: 'phone_screenshot', ar: 'لقطة شاشة', desc: 'يأخذ لقطة من شاشة الهاتف.' },
  { name: 'phone_lock', ar: 'قفل الهاتف', desc: 'يقفل شاشة الهاتف.' },
  { name: 'phone_unlock', ar: 'فتح الهاتف', desc: 'يفتح قفل شاشة الهاتف.' },
  { name: 'phone_open_app', ar: 'فتح تطبيق', desc: 'يفتح تطبيقاً على الهاتف بالاسم أو الحزمة.' },
  { name: 'web_search', ar: 'بحث الويب', desc: 'يبحث في الويب عن معلومة حديثة.' },
  { name: 'remember_fact', ar: 'تذكّر حقيقة', desc: 'يحفظ حقيقة عن كريم في الذاكرة.' },
  { name: 'recall_facts', ar: 'استرجاع الحقائق', desc: 'يسترجع الحقائق المحفوظة عن كريم.' },
  { name: 'phone_call', ar: 'اتصال هاتفي', desc: 'يتصل بشخص من رقم كريم ويوصل رسالة أو يسأل عن حاجة.' },
  { name: 'gui_click', ar: 'نقرة على اللابتوب', desc: 'ينقر في مكان معين على شاشة اللابتوب.' },
  { name: 'gui_type', ar: 'كتابة على اللابتوب', desc: 'يكتب نصاً على لوحة مفاتيح اللابتوب.' },
  { name: 'gui_hotkey', ar: 'اختصار لوحة مفاتيح', desc: 'يضغط اختصاراً مثل ctrl,c على اللابتوب.' },
  { name: 'gui_screenshot', ar: 'لقطة شاشة اللابتوب', desc: 'يأخذ لقطة من شاشة اللابتوب ويحفظها كملف.' },
  { name: 'run_command', ar: 'تشغيل أمر', desc: 'يشغّل أمراً في سطر أوامر اللابتوب ويرجع ناتجه.' },
  { name: 'open_program', ar: 'فتح برنامج', desc: 'يفتح برنامجاً على اللابتوب بالاسم أو المسار.' },
  { name: 'phone_shell', ar: 'أمر على الهاتف', desc: 'يشغّل أمر shell على الهاتف عبر ADB.' },
  { name: 'phone_sms', ar: 'قراءة الرسائل', desc: 'يقرأ أحدث رسائل SMS من الهاتف.' },
  { name: 'phone_notifications', ar: 'قراءة الإشعارات', desc: 'يقرأ أحدث الإشعارات على الهاتف.' },
  { name: 'delegate_to', ar: 'تفويض لفريق رمالة', desc: 'يفوّض مهمة لأحد وكلاء الفريق: شريف، مازن، مؤمن، أحمد.' },
  { name: 'write_file', ar: 'كتابة ملف', desc: 'يكتب أو ينشئ ملفاً داخل مجلد رمالة (ممنوع مفاتيح أو مسارات خارجية).' },
];

// Fallback Keys dropdown options — used only if /api/keys returns the
// old shape without `slots`. Must match the registry in /api/keys.
const FALLBACK_KEY_SLOTS = [
  { id: 'google', display_name: 'Google Gemini', env_var: 'GOOGLE_API_KEY' },
  { id: 'groq', display_name: 'Groq', env_var: 'GROQ_API_KEY' },
  { id: 'cerebras', display_name: 'Cerebras', env_var: 'CEREBRAS_API_KEY' },
  { id: 'openai', display_name: 'OpenAI', env_var: 'OPENAI_API_KEY' },
  { id: 'anthropic', display_name: 'Anthropic (Claude)', env_var: 'ANTHROPIC_API_KEY' },
  { id: 'xai', display_name: 'xAI (Grok)', env_var: 'XAI_API_KEY' },
  { id: 'deepseek', display_name: 'DeepSeek', env_var: 'DEEPSEEK_API_KEY' },
  { id: 'mistral', display_name: 'Mistral', env_var: 'MISTRAL_API_KEY' },
  { id: 'together', display_name: 'Together AI', env_var: 'TOGETHER_API_KEY' },
  { id: 'openrouter', display_name: 'OpenRouter', env_var: 'OPENROUTER_API_KEY' },
  { id: 'huggingface', display_name: 'Hugging Face', env_var: 'HF_TOKEN' },
  { id: 'perplexity', display_name: 'Perplexity', env_var: 'PERPLEXITY_API_KEY' },
  { id: 'meta', display_name: 'Meta (Llama)', env_var: 'LLAMA_API_KEY' },
  { id: 'cohere', display_name: 'Cohere', env_var: 'COHERE_API_KEY' },
  { id: 'ai21', display_name: 'AI21 Labs', env_var: 'AI21_API_KEY' },
  { id: 'telegram', display_name: 'Telegram bot', env_var: 'TELEGRAM_BOT_TOKEN' },
  { id: 'whatsapp_business', display_name: 'WhatsApp Business — token', env_var: 'WHATSAPP_BUSINESS_TOKEN' },
  { id: 'whatsapp_business_phone_number_id', display_name: 'WhatsApp Business — Phone Number ID', env_var: 'WHATSAPP_PHONE_NUMBER_ID' },
  { id: 'elevenlabs', display_name: 'ElevenLabs (voice)', env_var: 'ELEVENLABS_API_KEY' },
  { id: 'twilio_account_sid', display_name: 'Twilio — Account SID (paid — not used)', env_var: 'TWILIO_ACCOUNT_SID' },
  { id: 'twilio_auth_token', display_name: 'Twilio — Auth Token (paid — not used)', env_var: 'TWILIO_AUTH_TOKEN' },
];

function ScreenMirror({ onFrame }) {
  const [timer, setTimer] = useState(null);
  useEffect(() => {
    const t = setInterval(async () => {
      try { const d = await (await fetch('/api/screen')).json(); if (d.image) onFrame(d.image); } catch {}
    }, 500);
    setTimer(t);
    return () => clearInterval(t);
  }, []);
  return null;
}

function StatusCard({ name, info, onStart, startLabel }) {
  if (!info) return null;
  return (
    <div className="dash-card">
      <div className="dash-card-head">
        <span className={`dot ${DOT[info.status] || 'dot-grey'}`} />
        <strong>{name}</strong>
      </div>
      <p className="dash-card-status">{info.status}</p>
      <p className="dash-card-detail">{info.detail || ''}</p>
      {onStart && (
        <button className="dash-btn" onClick={onStart}>
          {startLabel || 'Start'}
        </button>
      )}
    </div>
  );
}

export default function Dashboard() {
  const [status, setStatus] = useState(null);
  const [statusError, setStatusError] = useState('');
  const [model, setModel] = useState({ provider: 'gemini', model: '', freeModels: [], ollama: { available: false, models: [] }, providers: { groq: { key: false, models: [] }, cerebras: { key: false, models: [] }, ollama: { available: false, models: [] } } });
  const [modelMsg, setModelMsg] = useState('');
  const [keys, setKeys] = useState(null);
  const [keySlot, setKeySlot] = useState('openai');
  const [newKey, setNewKey] = useState('');
  const [keysMsg, setKeysMsg] = useState('');
  const [keysBusy, setKeysBusy] = useState(false);
  const [voice, setVoice] = useState({ ar: '', en: '', available: [] });
  const [usage, setUsage] = useState({ providers: [], updated_at: null });
  const [sup, setSup] = useState(null);
  const [supLogs, setSupLogs] = useState({ component: '', lines: [] });
  const [tasks, setTasks] = useState([]);
  const [frozen, setFrozen] = useState({ frozen: false });
  const [approvals, setApprovals] = useState([]);
  const [approvalsMsg, setApprovalsMsg] = useState('');
  const [backups, setBackups] = useState([]);
  const [backupMsg, setBackupMsg] = useState('');
  const [passphrase, setPassphrase] = useState('');
  const [admin, setAdmin] = useState(null);
  const [vrInfo, setVrInfo] = useState(null);
  const [pairCode, setPairCode] = useState(null);
  const [feed, setFeed] = useState([]);
  const [screenImg, setScreenImg] = useState('');
  const [screenOn, setScreenOn] = useState(false);
  const [phoneLive, setPhoneLive] = useState({ mode: 'off', src: '' });
  const [gestures, setGestures] = useState(null);
  const [satellites, setSatellites] = useState([]);
  const [satCode, setSatCode] = useState(null);
  // Ramalah is fully open and free — no license key, no activation.
  // (The old license section was removed in the v4 Ramalah rebrand.)
  const [updater, setUpdater] = useState(null);
  const [updaterMsg, setUpdaterMsg] = useState('');
  const [metrics, setMetrics] = useState(null);
  const [leadsSummary, setLeadsSummary] = useState(null);
  const [bookings, setBookings] = useState([]);
  const [voiceMsg, setVoiceMsg] = useState('');
  const [greeting, setGreeting] = useState('');
  const [greetingMsg, setGreetingMsg] = useState('');
  const [phoneOut, setPhoneOut] = useState('');
  const [phoneImg, setPhoneImg] = useState('');
  const [phoneBusy, setPhoneBusy] = useState(false);
  const [pkg, setPkg] = useState('com.spotify.music');
  const [tapX, setTapX] = useState('540');
  const [tapY, setTapY] = useState('1200');
  const [facts, setFacts] = useState([]);
  const [newFact, setNewFact] = useState('');
  const [memoryMsg, setMemoryMsg] = useState('');
  const [team, setTeam] = useState([]);
  const [activeAgent, setActiveAgent] = useState('');
  const [teamMsg, setTeamMsg] = useState('');
  const [versions, setVersions] = useState([]);
  const [lastGood, setLastGood] = useState(null);
  const [versionsMsg, setVersionsMsg] = useState('');
  const [proposals, setProposals] = useState([]);
  const [proposalsPaused, setProposalsPaused] = useState(false);
  const [proposalsMsg, setProposalsMsg] = useState('');
  const [setupMsg, setSetupMsg] = useState('');
  const [setupBusy, setSetupBusy] = useState(false);
  const [undoMsg, setUndoMsg] = useState('');
  const [undoBusy, setUndoBusy] = useState(false);
  const [recep, setRecep] = useState(null);
  const [recepMode, setRecepMode] = useState('off');
  const [recepAllowlist, setRecepAllowlist] = useState('');
  const [recepGreeting, setRecepGreeting] = useState('');
  const [recepMsg, setRecepMsg] = useState('');
  const [callNumber, setCallNumber] = useState('');
  const [callPurpose, setCallPurpose] = useState('');
  const [callMsg, setCallMsg] = useState('');
  const [callBusy, setCallBusy] = useState(false);
  // Batch H — business metrics (189), leads pipeline (185), MCP (186).
  // leadsSummary already declared above; do not re-declare it.
  const [bizMetrics, setBizMetrics] = useState(null);
  const [bizMetricsErr, setBizMetricsErr] = useState('');
  const [leadsErr, setLeadsErr] = useState('');
  const [mcpTokens, setMcpTokens] = useState([]);

  const loadStatus = useCallback(async () => {
    setStatusError('');
    try {
      const r = await fetch('/api/status');
      setStatus(await r.json());
    } catch {
      setStatusError('Could not reach the status API.');
    }
  }, []);

  const loadMemory = useCallback(async () => {
    try {
      const d = await (await fetch('/api/memory')).json();
      setFacts(Array.isArray(d.facts) ? d.facts : []);
    } catch {}
  }, []);

  const loadRecep = useCallback(async () => {
    try {
      const d = await (await fetch('/api/receptionist')).json();
      setRecep(d);
      setRecepMode(d.mode || 'off');
      setRecepAllowlist(Array.isArray(d.allowlist) ? d.allowlist.join(', ') : '');
      setRecepGreeting(d.greeting || '');
    } catch {}
  }, []);

  const loadTeam = useCallback(async () => {
    try {
      const d = await (await fetch('/api/team')).json();
      setTeam(Array.isArray(d.agents) ? d.agents : []);
      setActiveAgent(d.active || '');
    } catch { setTeamMsg('تعذر تحميل الفريق'); }
  }, []);

  const loadVersions = useCallback(async () => {
    try {
      const d = await (await fetch('/api/versions')).json();
      setVersions(Array.isArray(d.versions) ? d.versions : []);
      setLastGood(d.last_good || null);
    } catch { setVersionsMsg('تعذر تحميل النسخ'); }
  }, []);

  const loadProposals = useCallback(async () => {
    try {
      const d = await (await fetch('/api/proposals')).json();
      setProposals(Array.isArray(d.proposals) ? d.proposals : []);
      setProposalsPaused(!!d.paused);
    } catch { setProposalsMsg('تعذر تحميل المقترحات'); }
  }, []);

  const loadAll = useCallback(async () => {
    loadStatus();
    loadMemory();
    loadRecep();
    loadTeam();
    loadVersions();
    loadProposals();
    try {
      setModel(await (await fetch('/api/model')).json());
    } catch {}
    try {
      setKeys(await (await fetch('/api/keys')).json());
    } catch {}
    try {
      setVoice(await (await fetch('/api/voice')).json());
    } catch {}
    try { setUsage(await (await fetch('/api/usage')).json()); } catch {}
    try { setSup(await (await fetch('/api/supervisor')).json()); } catch {}
    try { setTasks((await (await fetch('/api/supervisor?action=tasks')).json()).tasks || []); } catch {}
    try { setFrozen(await (await fetch('/api/frozen')).json()); } catch {}
    try { setBackups((await (await fetch('/api/backup')).json()).local || []); } catch {}
    try { setAdmin(await (await fetch('/api/admin')).json()); } catch {}
    try { setVrInfo(await (await fetch('/api/vr-info')).json()); } catch {}
    try { setGestures(await (await fetch('/api/gestures')).json()); } catch {}
    try { setSatellites((await (await fetch('/api/satellites')).json()).satellites || []); } catch {}
    try {
      const d = await (await fetch('/api/approvals')).json();
      setApprovals(Array.isArray(d.approvals) ? d.approvals : []);
    } catch { setApprovalsMsg('تعذر تحميل الموافقات'); }
    try { setFeed((await (await fetch('/api/action-feed?format=json&limit=50')).json()).events || []); } catch {}
    try { setUpdater(await (await fetch('/api/updater')).json()); } catch {}
    try { const mm = await (await fetch('/api/metrics')).json(); setMetrics(mm); setBizMetrics(mm); } catch { setBizMetricsErr('تعذر تحميل أرقام الأعمال'); }
    try { setLeadsSummary(await (await fetch('/api/leads')).json()); } catch { setLeadsErr('تعذر تحميل العملاء'); }
    try { const bk = await (await fetch('/api/bookings')).json(); setBookings(Array.isArray(bk.bookings) ? bk.bookings : []); } catch {}
    try {
      const g = await (await fetch('/api/greeting')).json();
      setGreeting(g.greeting || '');
    } catch {}
  }, [loadStatus, loadMemory, loadRecep, loadTeam, loadVersions, loadProposals]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const supAction = async (action, component) => {
    try {
      const r = await fetch('/api/supervisor', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action, component }) });
      const d = await r.json();
      if (d.ok || d.started) { setStatusError(''); }
      else { alert(`${action} ${component} failed: ${d.error || 'unknown error'}`); }
    } catch { alert(`Could not ${action} ${component}.`); }
    setTimeout(loadStatus, 3000);
  };
  const startComponent = (component) => supAction('start', component);
  const stopComponent = (component) => { if (window.confirm(`Stop ${component}?`)) supAction('stop', component); };
  const restartComponent = (component) => supAction('restart', component);
  const showLogs = async (component) => {
    try { setSupLogs(await (await fetch(`/api/supervisor?action=logs&component=${component}&lines=100`)).json()); }
    catch { setSupLogs({ component, lines: [], error: 'could not load logs' }); }
  };
  const freezeToggle = async () => {
    const action = frozen.frozen ? 'unfreeze' : 'freeze';
    if (action === 'freeze' && !window.confirm('Freeze ALL self-improvement? Nothing autonomous will run until you unfreeze.')) return;
    try { await fetch('/api/frozen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action, source: 'dashboard' }) }); } catch {}
    setTimeout(loadAll, 1000);
  };

  const setActiveTeamAgent = async (id) => {
    try {
      const d = await (await fetch('/api/team', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'set-active', id }),
      })).json();
      if (d.active !== undefined) { setActiveAgent(d.active); setTeamMsg('الوكيل النشط: ' + (d.active || '—')); }
      else setTeamMsg(d.error || 'فشل التبديل');
    } catch { setTeamMsg('تعذر الاتصال بالخادم'); }
  };

  const renameTeamAgent = async (agent) => {
    const name = window.prompt('اسم جديد لـ ' + (agent.name_ar || agent.name) + ':', agent.name || '');
    if (!name || !name.trim()) return;
    try {
      const d = await (await fetch('/api/team', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'rename', id: agent.id, name: name.trim() }),
      })).json();
      if (d.agents) { setTeam(d.agents); setTeamMsg('تم تغيير الاسم'); }
      else setTeamMsg(d.error || 'فشل تغيير الاسم');
    } catch { setTeamMsg('تعذر الاتصال بالخادم'); }
  };

  const restoreVersion = async (id) => {
    if (!window.confirm('استرجاع نسخة ' + id + '؟ الملفات الحالية هتتغطى (ما عدا .env والذاكرة).')) return;
    try {
      const d = await (await fetch('/api/versions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'restore', id }),
      })).json();
      if (d.ok) { setVersionsMsg('تم الاسترجاع — أعد تشغيل المخ والأورب'); loadVersions(); }
      else setVersionsMsg(d.error || 'فشل الاسترجاع');
    } catch { setVersionsMsg('تعذر الاتصال بالخادم'); }
  };

  const toggleProposalsPaused = async () => {
    try {
      const d = await (await fetch('/api/proposals', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paused: !proposalsPaused }),
      })).json();
      if (d.paused !== undefined) {
        setProposalsPaused(d.paused);
        setProposalsMsg(d.paused ? 'التطوير الذاتي متوقف مؤقتاً' : 'التطوير الذاتي شغال');
      } else setProposalsMsg(d.error || 'فشل التبديل');
    } catch { setProposalsMsg('تعذر الاتصال بالخادم'); }
  };

  const addFact = async () => {
    setMemoryMsg('');
    if (!newFact.trim()) {
      setMemoryMsg('اكتب حقيقة أولاً.');
      return;
    }
    try {
      const r = await fetch('/api/memory', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fact: newFact }),
      });
      const d = await r.json();
      if (r.ok) {
        setFacts(d.facts || []);
        setNewFact('');
        setMemoryMsg('Saved — تم حفظ الحقيقة.');
      } else {
        setMemoryMsg(`Not saved: ${d.error || 'error'}`);
      }
    } catch {
      setMemoryMsg('Not saved — could not reach the API.');
    }
  };

  const deleteFact = async (index) => {
    setMemoryMsg('');
    try {
      const r = await fetch('/api/memory', {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ index }),
      });
      const d = await r.json();
      if (r.ok) {
        setFacts(d.facts || []);
        setMemoryMsg('Deleted — تم حذف الحقيقة.');
      } else {
        setMemoryMsg(`Not deleted: ${d.error || 'error'}`);
      }
    } catch {
      setMemoryMsg('Not deleted — could not reach the API.');
    }
  };

  const saveRecep = async (patch) => {
    setRecepMsg('');
    if (!recep) {
      setRecepMsg('Not saved — receptionist settings did not load yet.');
      return;
    }
    try {
      const r = await fetch('/api/receptionist', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          enabled: recep.enabled,
          mode: recep.mode,
          allowlist: recep.allowlist || [],
          quiet_hours: recep.quiet_hours ?? null,
          greeting: recep.greeting || '',
          ...patch,
        }),
      });
      const d = await r.json();
      if (r.ok) {
        setRecep(d);
        setRecepMode(d.mode || 'off');
        setRecepAllowlist(Array.isArray(d.allowlist) ? d.allowlist.join(', ') : '');
        setRecepGreeting(d.greeting || '');
        setRecepMsg('Saved — تم حفظ إعدادات السكرتير.');
      } else {
        setRecepMsg(`Not saved: ${d.error || 'error'}`);
      }
    } catch {
      setRecepMsg('Not saved — could not reach the API.');
    }
  };

  const toggleRecep = () => {
    if (recep) saveRecep({ enabled: !recep.enabled });
  };

  const saveRecepMode = () => saveRecep({ mode: recepMode });

  const saveRecepAllowlist = () => {
    const list = recepAllowlist.split(',').map((n) => n.trim()).filter(Boolean);
    saveRecep({ allowlist: list });
  };

  const saveRecepGreeting = () => saveRecep({ greeting: recepGreeting });

  const startRecep = () => startComponent('receptionist');

  const makeOutboundCall = async () => {
    setCallMsg('');
    if (!callNumber.trim() || !callPurpose.trim()) {
      setCallMsg('اكتب الرقم والغرض من المكالمة أولاً.');
      return;
    }
    setCallBusy(true);
    try {
      const r = await fetch('/api/receptionist', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'call', number: callNumber, purpose: callPurpose }),
      });
      const d = await r.json();
      if (r.ok && d.started) {
        setCallMsg(`Call started — تم بدء المكالمة إلى ${d.number}.`);
        setCallNumber('');
        setCallPurpose('');
      } else {
        setCallMsg(`Not started: ${d.error || 'error'}`);
      }
    } catch {
      setCallMsg('Not started — could not reach the API.');
    }
    setCallBusy(false);
  };

  const setupAll = async () => {
    setSetupMsg('');
    setSetupBusy(true);
    try {
      const r = await fetch('/api/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ component: 'setup-all' }),
      });
      const d = await r.json();
      if (d.started) {
        setSetupMsg('Setup started — a new window opened on the laptop; watch it until it finishes.');
      } else {
        setSetupMsg(`Could not start setup: ${d.error || 'unknown error'}`);
      }
    } catch {
      setSetupMsg('Could not start setup — could not reach the API.');
    }
    setSetupBusy(false);
    setTimeout(loadStatus, 3000);
  };

  const undoLast = async () => {
    setUndoMsg('');
    setUndoBusy(true);
    try {
      const r = await fetch('/api/undo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ n: 1 }),
      });
      const d = await r.json();
      if (d.ok) {
        const undone = (d.undone || []).map((u) => u.action || u).join(', ');
        const cannot = (d.cannot_undo || []).map((c) => c.action || c).join(', ');
        setUndoMsg(`تم التراجع: ${undone || '—'}${cannot ? ` · تعذر التراجع: ${cannot}` : ''}`);
        loadAll();
      } else {
        setUndoMsg(`تعذر التراجع: ${d.error || d.message || 'unknown error'}`);
      }
    } catch {
      setUndoMsg('تعذر التراجع — could not reach the API.');
    }
    setUndoBusy(false);
  };

  const checkUpdates = async () => {
    setUpdaterMsg('Checking GitHub Releases…');
    try {
      const d = await (await fetch('/api/updater', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'check' }),
      })).json();
      if (d.status === 'available') setUpdaterMsg(`Update available: ${d.latest_version} — ${d.release_url || ''}`);
      else if (d.status === 'up-to-date') setUpdaterMsg(`Up to date (${d.current_version}).`);
      else if (d.status === 'offline') setUpdaterMsg('Offline — could not reach GitHub; will retry later.');
      else setUpdaterMsg(d.error || 'No releases found.');
    } catch { setUpdaterMsg('Could not reach the updater API.'); }
  };

  const setUpdaterChannel = async (channel) => {
    try {
      const d = await (await fetch('/api/updater', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'channel', channel }),
      })).json();
      if (d.ok) { setUpdaterMsg(`Channel: ${d.channel}`); setUpdater((u) => ({ ...(u || {}), channel: d.channel })); }
      else setUpdaterMsg(d.error || 'Could not switch channel.');
    } catch { setUpdaterMsg('Could not reach the updater API.'); }
  };

  const saveKey = async () => {
    setKeysMsg('');
    if (!newKey.trim()) {
      setKeysMsg('الصق المفتاح أولاً.');
      return;
    }
    setKeysBusy(true);
    try {
      const r = await fetch('/api/keys', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider: keySlot, key: newKey }),
      });
      const d = await r.json();
      if (r.ok) {
        setKeysMsg('تم حفظ المفتاح — يشتغل فوراً من غير ريستارت');
        setNewKey('');
        loadAll();
      } else {
        setKeysMsg(`Not saved: ${d.error || 'error'}`);
      }
    } catch {
      setKeysMsg('Not saved — could not reach the API.');
    }
    setKeysBusy(false);
  };

  const saveModel = async () => {
    setModelMsg('');
    const sel = document.getElementById('model-select');
    const value = sel ? sel.value : '';
    const [provider, name] = value.split(':', 2);
    try {
      const r = await fetch('/api/model', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider, model: name }),
      });
      const d = await r.json();
      if (r.ok) {
        setModelMsg(`Saved — Ramalah will use ${d.provider}:${d.model} from the next reply.`);
        loadAll();
      } else {
        setModelMsg(`Not saved: ${d.error || 'invalid model'}`);
      }
    } catch {
      setModelMsg('Not saved — could not reach the API.');
    }
  };

  const saveVoice = async () => {
    setVoiceMsg('');
    try {
      const r = await fetch('/api/voice', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ar: voice.ar, en: voice.en, volume: voice.volume ?? 1 }),
      });
      const d = await r.json();
      setVoiceMsg(
        r.ok
          ? 'Saved — restart the voice loop (zaky-voice.bat) to apply.'
          : `Not saved: ${d.error || 'invalid voice'}`,
      );
    } catch {
      setVoiceMsg('Not saved — could not reach the API.');
    }
  };

  const saveGreeting = async () => {
    setGreetingMsg('');
    try {
      const r = await fetch('/api/greeting', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ greeting }),
      });
      const d = await r.json();
      setGreetingMsg(
        r.ok ? 'Saved — the brain will use this greeting.' : `Not saved: ${d.error || 'error'}`,
      );
    } catch {
      setGreetingMsg('Not saved — could not reach the API.');
    }
  };

  const phoneAction = async (action, extra) => {
    setPhoneBusy(true);
    setPhoneOut('');
    setPhoneImg('');
    try {
      const r = await fetch('/api/phone', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, ...(extra || {}) }),
      });
      const d = await r.json();
      if (d.ok) {
        setPhoneOut(d.output || 'Done.');
        if (d.image) setPhoneImg(d.image);
      } else {
        setPhoneOut(`Failed: ${d.error || 'unknown error'}`);
      }
    } catch {
      setPhoneOut('Failed — could not reach the API.');
    }
    setPhoneBusy(false);
    loadStatus();
  };

  const currentModelValue = `${model.provider || 'gemini'}:${model.model || ''}`;

  return (
    <main className="dash-page">
      <div className="dash-top">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <img src="/ramalah-logo.svg" alt="Ramalah — رمالة" width="48" height="48" style={{ borderRadius: 12 }} />
            <h1>RAMALAH — رمالة</h1>
          </div>
          <p className="dash-sub">لوحة تحكم رمالة · status, model, phone, voice — all local, no payments · v4.0.0</p>
        </div>
        <div className="dash-top-actions">
          <a className="dash-btn" href="/">← Back to Orb</a>
          <a className="dash-btn" href="/terminal">⌘ Terminal — طرفية رمالة</a>
          <button className="dash-btn" onClick={loadAll}>↻ Refresh status</button>
          <button className="dash-btn" disabled={undoBusy} onClick={undoLast}>↩️ Undo last action</button>
        </div>
        {undoMsg && <span className="dash-msg">{undoMsg}</span>}
      </div>

      {statusError && <p className="dash-error">{statusError}</p>}

      {frozen && frozen.frozen && (
        <div className="dash-error" role="alert" style={{ border: '2px solid #ff8a7a', padding: 12 }}>
          <strong>⛔ FROZEN — التطوير الذاتي متوقف</strong>
          {frozen.reason ? ` — ${frozen.reason}` : ''}
          {frozen.frozen_at ? ` (since ${frozen.frozen_at})` : ''}
          <button className="dash-btn" style={{ marginInlineStart: 12 }} onClick={freezeToggle}>Unfreeze — إلغاء التجميد</button>
        </div>
      )}
      {frozen && !frozen.frozen && (
        <p className="dash-note"><button className="dash-btn dash-btn-small" onClick={freezeToggle}>Freeze self-improvement — إيقاف طارئ</button></p>
      )}

      <section>
        <h2>System status</h2>
        <div className="dash-grid">
          <StatusCard name="Brain server" info={status && status.brain} onStart={() => startComponent('brain')} />
          <StatusCard name="Orb UI" info={status && status.orb} />
          <StatusCard name="Telegram gateway" info={status && status.telegram} />
          <StatusCard name="Phone (ADB)" info={status && status.phone} />
          <StatusCard name="Voice loop" info={status && status.voice} onStart={() => startComponent('voice')} />
          <StatusCard name="Gestures" info={status && status.gestures} onStart={() => startComponent('gestures')} />
          <StatusCard name="Calls" info={status && status.calls} onStart={() => startComponent('calls')} />
          {/* Static schedule cards — no live probe behind them, so grey dot only. */}
          <StatusCard name="Morning Brief" info={{ status: 'on-demand', detail: 'Next run 06:00 daily — scheduled, not probed live' }} />
          <StatusCard name="Alerts" info={{ status: 'on-demand', detail: 'On-demand via alerts .bat — no live loop probe' }} />
          <StatusCard name="Discord" info={{ status: 'on-demand', detail: 'Bot runs only if DISCORD_BOT_TOKEN is set (Keys section)' }} onStart={() => startComponent('discord')} />
          <StatusCard name="Slack" info={{ status: 'on-demand', detail: 'Bot runs only if SLACK_BOT_TOKEN + SLACK_APP_TOKEN are set (Keys section)' }} onStart={() => startComponent('slack')} />
          <StatusCard name="WhatsApp" info={{ status: 'on-demand', detail: 'Cloud API slot ready — needs Karim\u2019s Meta app + public webhook' }} />
        </div>
        <p className="dash-note">Supervisor (real PIDs — start/stop/restart any component, then see its log):</p>
        <div className="dash-row">
          {['brain', 'voice', 'gestures', 'calls', 'receptionist', 'gateway', 'discord', 'slack'].map((c) => (
            <span key={c} style={{ display: 'inline-flex', gap: 4, marginInlineEnd: 8, marginBottom: 6 }}>
              <strong>{c}</strong>
              <button className="dash-btn dash-btn-small" onClick={() => startComponent(c)}>Start</button>
              <button className="dash-btn dash-btn-small" onClick={() => stopComponent(c)}>Stop</button>
              <button className="dash-btn dash-btn-small" onClick={() => restartComponent(c)}>Restart</button>
              <button className="dash-btn dash-btn-small" onClick={() => showLogs(c)}>Log</button>
            </span>
          ))}
        </div>
        {supLogs.component && (
          <div>
            <h3>Log — {supLogs.component}</h3>
            <pre className="dash-log">{(supLogs.lines || []).join('\n') || supLogs.note || supLogs.error || '(empty)'}</pre>
          </div>
        )}
        <h3>Scheduled tasks</h3>
        <ul className="dash-list">
          {(tasks || []).map((t) => (
            <li key={t.name} className="dash-fact-row"><span>{t.name} — {t.exists ? t.status : 'not registered'}</span>
              {t.exists && <button className="dash-btn dash-btn-small" onClick={async () => { await fetch('/api/supervisor', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: t.status === 'Disabled' ? 'task-enable' : 'task-disable', task: t.name }) }); setTimeout(loadAll, 1000); }}>{t.status === 'Disabled' ? 'Enable' : 'Disable'}</button>}
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h2>Usage &amp; quota — الاستخدام والحصص</h2>
        <p className="dash-note">Free-tier usage today, per provider. Amber at 80%, red at 100% (capped for today — traffic moved down the chain).</p>
        {(usage.providers || []).length === 0 && <p className="dash-note">No usage data yet — brain/usage.json is written by the usage logger (Batch A).</p>}
        <div className="dash-grid">
          {(usage.providers || []).map((p) => (
            <div key={p.id} className="dash-card">
              <div className="dash-card-head"><span className={`dot ${p.status === 'green' ? 'dot-green' : p.status === 'amber' ? 'dot-amber' : p.status === 'red' ? 'dot-red' : 'dot-grey'}`} /><strong>{p.id}</strong></div>
              <p className="dash-card-status">{p.calls_today}{p.quota != null ? ` / ${p.quota}` : ''} calls today</p>
              <p className="dash-card-detail">{p.budget_pct}% of daily budget{p.status === 'red' ? ' — CAPPED for today' : p.status === 'amber' ? ' — near the cap' : ''}</p>
            </div>
          ))}
        </div>
        {usage.updated_at && <p className="dash-note">Updated {usage.updated_at}</p>}
      </section>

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
          Claude / ChatGPT / Cursor يقرأون بيانات رمالة عبر خادم MCP
          (mcp/zaky_mcp_server.py) بصلاحيات محددة وقابلة للإلغاء.
          إصدار/إلغاء التوكن من الطرفية:
          <code>python mcp\zaky_mcp_server.py --issue-token --name cursor --scopes read:memory,read:units</code>
          — التوكن يظهر مرة واحدة فقط، ويُحفظ كهاش فقط. لا إرسال ولا حذف عبر MCP.
        </p>
      </section>

      <section>
        <h2>Upcoming viewings — المعاينات القادمة</h2>
        {(bookings || []).length === 0 ? (
          <p className="dash-note">No upcoming viewings.</p>
        ) : (
          <ul className="dash-list">
            {bookings.map((b) => (
              <li key={b.id} className="dash-fact-row"><span><strong>{b.title || b.unit_code || 'Viewing'}</strong> · {b.start || ''}{b.lead_id ? ` · lead #${b.lead_id}` : ''}</span><span>{b.status || ''}{b.outcome ? ` — ${b.outcome}` : ''}</span></li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <h2>Model</h2>
        <p className="dash-note">
          Free models only. The brain reads this choice on every reply — no restart needed.
          Ollama models appear only if Ollama is running on this laptop (http://localhost:11434).
        </p>
        <div className="dash-row">
          <select
            id="model-select"
            className="dash-select"
            value={currentModelValue}
            onChange={(e) => {
              const [provider, name] = e.target.value.split(':', 2);
              setModel((m) => ({ ...m, provider, model: name }));
            }}
          >
            <optgroup label="Google Gemini (free tier)">
              {(model.freeModels || []).map((m) => (
                <option key={m} value={`gemini:${m}`}>
                  {m}
                  {m === 'gemini-3.5-flash-lite' ? ' (default)' : ''}
                </option>
              ))}
            </optgroup>
            <optgroup label="Groq (free tier)">
              {((model.providers && model.providers.groq && model.providers.groq.models) || []).map((m) => (
                <option
                  key={m}
                  value={`groq:${m}`}
                  disabled={!(model.providers && model.providers.groq && model.providers.groq.key)}
                >
                  {m}
                  {m === 'openai/gpt-oss-120b' ? ' (default fallback)' : ''}
                  {m === 'openai/gpt-oss-20b' ? ' (light)' : ''}
                  {!(model.providers && model.providers.groq && model.providers.groq.key) ? ' (needs key)' : ''}
                </option>
              ))}
            </optgroup>
            <optgroup label="Cerebras (free tier)">
              {((model.providers && model.providers.cerebras && model.providers.cerebras.models) || []).map((m) => (
                <option
                  key={m}
                  value={`cerebras:${m}`}
                  disabled={!(model.providers && model.providers.cerebras && model.providers.cerebras.key)}
                >
                  {m}
                  {!(model.providers && model.providers.cerebras && model.providers.cerebras.key) ? ' (needs key)' : ''}
                </option>
              ))}
            </optgroup>
            <optgroup
              label={
                model.ollama && model.ollama.available
                  ? 'Ollama (local, free)'
                  : 'Ollama (not installed / not running)'
              }
            >
              {model.ollama && model.ollama.available ? (
                model.ollama.models.map((m) => (
                  <option key={m} value={`ollama:${m}`}>
                    {m} (local)
                  </option>
                ))
              ) : (
                <option value="" disabled>
                  Install Ollama to enable local models — https://ollama.com
                </option>
              )}
            </optgroup>
          </select>
          <button className="dash-btn dash-btn-gold" onClick={saveModel}>Save model</button>
        </div>
        <p className="dash-note">
          Groq: key {model.providers && model.providers.groq && model.providers.groq.key ? 'SET ✓' : 'NOT SET ✗'}
          {' · '}Cerebras: key {model.providers && model.providers.cerebras && model.providers.cerebras.key ? 'SET ✓' : 'NOT SET ✗'}
          {' · '}Ollama: {model.ollama && model.ollama.available ? `running (${(model.ollama.models || []).length} models)` : 'not running'}
        </p>
        <p className="dash-note">
          سلسلة الاحتياط (fallback) ثابتة في brain/model.json — Gemini ثم Groq ثم Cloudflare ثم OpenRouter ثم Ollama.
          لو مفتاح Groq أو Cerebras مش موجود، المخ بيشتغل على Gemini عادي ومفيش حاجة بتتكسر.
        </p>
        {modelMsg && <p className="dash-msg">{modelMsg}</p>}
      </section>

      <section>
        <h2>Phone control — Nothing Phone (1)</h2>
        <p className="dash-note">
          Works over USB or wireless ADB when the phone is connected (see status above).
          Screenshot appears below after you take one.
        </p>
        <div className="dash-row dash-wrap">
          <button className="dash-btn" disabled={phoneBusy} onClick={() => phoneAction('battery')}>🔋 Battery</button>
          <button className="dash-btn" disabled={phoneBusy} onClick={() => phoneAction('screenshot')}>📸 Screenshot</button>
          <button className="dash-btn" disabled={phoneBusy} onClick={() => phoneAction('lock')}>🔒 Lock</button>
          <button className="dash-btn" disabled={phoneBusy} onClick={() => phoneAction('unlock')}>🔓 Unlock</button>
          <button className="dash-btn" disabled={phoneBusy} onClick={() => phoneAction('screen-on')}>💡 Screen on</button>
          <button className="dash-btn" disabled={phoneBusy} onClick={() => phoneAction('screen-off')}>🌙 Screen off</button>
        </div>
        <div className="dash-row">
          <input
            className="dash-input"
            value={pkg}
            onChange={(e) => setPkg(e.target.value)}
            placeholder="com.spotify.music"
            aria-label="App package name"
          />
          <button className="dash-btn" disabled={phoneBusy} onClick={() => phoneAction('open-app', { package: pkg })}>Open app</button>
        </div>
        <div className="dash-row">
          <input className="dash-input dash-input-small" value={tapX} onChange={(e) => setTapX(e.target.value)} placeholder="x" aria-label="Tap X" />
          <input className="dash-input dash-input-small" value={tapY} onChange={(e) => setTapY(e.target.value)} placeholder="y" aria-label="Tap Y" />
          <button className="dash-btn" disabled={phoneBusy} onClick={() => phoneAction('tap', { x: tapX, y: tapY })}>👆 Tap</button>
        </div>
        {phoneOut && <pre className="dash-output">{phoneOut}</pre>}
        {phoneImg && <img className="dash-shot" src={phoneImg} alt="Phone screenshot" />}
      </section>

      <section>
        <h2>VR — غرفة الواقع الافتراضي</h2>
        <p className="dash-note">
          VR needs a real browser with WebXR — the app window cannot show it. One click opens the VR room in the default browser; the Quest opens the same address from the QR code below (same Wi-Fi).
        </p>
        {vrInfo ? (
          <>
            <p className="dash-note">
              Laptop address: <code>{vrInfo.lan_url || vrInfo.lan_ip || '—'}</code>
              {' · '}VR room: <code>{vrInfo.vr_url || vrInfo.local_url || 'http://localhost:3000/vr'}</code>
            </p>
            <div className="dash-row">
              <button className="dash-btn dash-btn-gold" onClick={() => window.open(vrInfo.vr_url || vrInfo.local_url || '/vr', '_blank')}>🥽 Open VR in browser</button>
            </div>
            {vrInfo.qr_data_url && <img className="dash-qr" src={vrInfo.qr_data_url} alt="QR code for the VR room" />}
            {vrInfo.qr_svg && !vrInfo.qr_data_url && <div dangerouslySetInnerHTML={{ __html: vrInfo.qr_svg }} />}
          </>
        ) : (
          <p className="dash-note">Loading VR info…</p>
        )}
      </section>

      <section>
        <h2>Open &amp; free — مفتوح ومجاني</h2>
        <p className="dash-note">
          Ramalah is fully open source (MIT) and free — every feature, no
          license key, no activation, no account. If you paid anyone for a
          key, it was a scam: there are no keys.
        </p>
      </section>

      <section>
        <h2>Updates — التحديثات</h2>
        <p className="dash-note">
          Updates come from GitHub Releases, verified (SHA-256 + signature) with a vault snapshot before install and automatic rollback on failure.
        </p>
        {updater ? (
          <p className="dash-note">
            Current version: <strong>{updater.current_version || '4.0.0'}</strong>
            {' · '}Channel: {updater.channel || 'stable'}
          </p>
        ) : (
          <p className="dash-note">Loading updater…</p>
        )}
        <div className="dash-row">
          <button className="dash-btn" onClick={checkUpdates}>Check for updates</button>
          <button className="dash-btn" onClick={() => setUpdaterChannel('stable')}>Stable channel</button>
          <button className="dash-btn" onClick={() => setUpdaterChannel('beta')}>Beta channel</button>
        </div>
        {updaterMsg && <p className="dash-msg">{updaterMsg}</p>}
        {(updater && updater.history && updater.history.length > 0) && (
          <ul className="dash-list">
            {updater.history.slice(-5).map((h, i) => (
              <li key={i}>{h.version || h.tag || JSON.stringify(h)} · {h.date || h.at || ''}</li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <h2>Keys — المفاتيح</h2>
        <p className="dash-note">
          Read from <code>{keys ? keys.envPath : '%LOCALAPPDATA%\\hermes\\.env'}</code>.
          Values are never shown here. المفاتيح بتتخزن بس في ملف الـ .env ده على اللابتوب ده،
          ومبتتبعتش لأي مكان تاني. أي مفتاح جديد بيشتغل فوراً من غير ما تعيد تشغيل المخ
          ومن غير تغيير كود.
        </p>
        {keys ? (
          <>
            {keys.providers ? (
              <>
                <h3 style={{ marginTop: 12 }}>مزودي النماذج — Model providers</h3>
                <ul className="dash-list">
                  {Object.entries(keys.providers).map(([id, p]) => (
                    <li key={id}>
                      <strong>{p.display_name || id}</strong>
                      {p.env_var ? (
                        <>
                          {' · '}<code>{p.env_var}</code>{' — '}
                          <span className={`key-badge ${p.key ? 'key-set' : 'key-missing'}`}>
                            {p.key ? 'SET ✓' : 'NOT SET ✗'}
                          </span>
                        </>
                      ) : (
                        ' — لا يحتاج مفتاح (محلي)'
                      )}
                    </li>
                  ))}
                </ul>
                <h3 style={{ marginTop: 12 }}>القنوات — Channels</h3>
                <ul className="dash-list">
                  {Object.entries(keys.channels).map(([id, c]) => (
                    <li key={id}>
                      <strong>{c.display_name || id}</strong>
                      {c.note ? ` — ${c.note}` : ''}
                      {' — '}
                      {Object.entries(c.keys).map(([v, set]) => (
                        <span key={v} style={{ marginInlineEnd: 8 }}>
                          <code>{v}</code>{' '}
                          <span className={`key-badge ${set ? 'key-set' : 'key-missing'}`}>
                            {set ? 'SET ✓' : 'NOT SET ✗'}
                          </span>
                        </span>
                      ))}
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <div className="dash-row dash-wrap">
                <span className={`key-badge ${keys.keys.GOOGLE_API_KEY ? 'key-set' : 'key-missing'}`}>
                  GOOGLE_API_KEY — {keys.keys.GOOGLE_API_KEY ? 'SET ✓' : 'NOT SET ✗'}
                </span>
                <span className={`key-badge ${keys.keys.TELEGRAM_BOT_TOKEN ? 'key-set' : 'key-missing'}`}>
                  TELEGRAM_BOT_TOKEN — {keys.keys.TELEGRAM_BOT_TOKEN ? 'SET ✓' : 'NOT SET ✗'}
                </span>
              </div>
            )}
            {!keys.envFound && <span className="dash-msg">.env file not found at that path.</span>}
            <h3 style={{ marginTop: 16 }}>أضف مفتاح — Add a key</h3>
            <p className="dash-note">
              اختار المزوّد أو القناة، الصق المفتاح، ودوس حفظ. المفتاح بيتحفظ في ملف الـ .env
              وبيشتغل فوراً — وبيتمسح من الصفحة بعد الحفظ.
            </p>
            <div className="dash-row">
              <select
                className="dash-select"
                value={keySlot}
                onChange={(e) => setKeySlot(e.target.value)}
                aria-label="Provider or channel"
              >
                {(Array.isArray(keys.slots) && keys.slots.length > 0 ? keys.slots : FALLBACK_KEY_SLOTS).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.display_name} — {s.env_var}
                    {s.set ? ' (SET ✓ — سيتم استبداله)' : ''}
                  </option>
                ))}
              </select>
              <input
                className="dash-input"
                type="password"
                value={newKey}
                onChange={(e) => setNewKey(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') saveKey(); }}
                placeholder="الصق المفتاح هنا…"
                autoComplete="off"
                aria-label="API key"
              />
              <button className="dash-btn dash-btn-gold" disabled={keysBusy} onClick={saveKey}>
                💾 حفظ المفتاح
              </button>
            </div>
            {keysMsg && <p className="dash-msg">{keysMsg}</p>}
          </>
        ) : (
          <p className="dash-note">Loading…</p>
        )}
      </section>

      <section>
        <h2>Voice settings (Piper)</h2>
        <p className="dash-note">
          The voice loop reads these on start — restart zaky-voice.bat to apply.
          The call agent uses the Arabic voice too.
        </p>
        <div className="dash-row">
          <label className="dash-label">
            Arabic
            <select className="dash-select" value={voice.ar} onChange={(e) => setVoice((v) => ({ ...v, ar: e.target.value }))}>
              {(voice.available || []).map((v) => (
                <option key={v} value={v}>{v}</option>
              ))}
            </select>
          </label>
          <label className="dash-label">
            English
            <select className="dash-select" value={voice.en} onChange={(e) => setVoice((v) => ({ ...v, en: e.target.value }))}>
              {(voice.available || []).map((v) => (
                <option key={v} value={v}>{v}</option>
              ))}
            </select>
          </label>
          <label className="dash-label">
            Volume — مستوى الصوت ({Math.round((voice.volume ?? 1) * 100)}%)
            <input
              type="range" min="0" max="150" step="5"
              value={Math.round((voice.volume ?? 1) * 100)}
              onChange={(e) => setVoice((v) => ({ ...v, volume: Number(e.target.value) / 100 }))}
              style={{ minWidth: 220 }}
              aria-label="Voice output volume"
            />
          </label>
          <button className="dash-btn dash-btn-gold" onClick={saveVoice}>Save voices + volume</button>
          <button className="dash-btn" onClick={async () => { await fetch('/api/voice/mute', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ muted: true }) }); setVoiceMsg('Voice loop muted — Ramalah will not speak until unmuted.'); }}>🔇 Mute voice</button>
          <button className="dash-btn" onClick={async () => { await fetch('/api/voice/mute', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ muted: false }) }); setVoiceMsg('Voice loop unmuted.'); }}>🔊 Unmute voice</button>
        </div>
        {voiceMsg && <p className="dash-msg">{voiceMsg}</p>}
        {voice.loop_status && voice.loop_status.brain && voice.loop_status.brain.mode === 'mock' && (
          <p className="dash-error">Voice loop is in MOCK ECHO mode — no real brain connected, replies parrot the user. Run voice/zaky-voice.bat to connect the real brain.</p>
        )}
        {voice.loop_status && voice.loop_status.last_fallback_at && (
          <p className="dash-note">Last brain fallback: {voice.loop_status.last_fallback_at} ({voice.loop_status.fallback_count || 0} total) — the loop answered with a mock echo then.</p>
        )}
      </section>

      <section>
        <h2>Greeting</h2>
        <p className="dash-note">The line Ramalah uses when greeting for the first time (calls + orb).</p>
        <textarea
          className="dash-textarea"
          value={greeting}
          onChange={(e) => setGreeting(e.target.value)}
          rows={2}
          maxLength={500}
          placeholder="أهلاً بيك! معاك رمالة، مساعد كريم…"
        />
        <div className="dash-row">
          <button className="dash-btn dash-btn-gold" onClick={saveGreeting}>Save greeting</button>
        </div>
        {greetingMsg && <p className="dash-msg">{greetingMsg}</p>}
      </section>

      <section>
        <h2>Brain tools — أدوات رمالة</h2>
        <p className="dash-note">
          The 23 built-in tools the brain can call, plus extra tools from brain/tool_defs/. Read-only list — it matches brain/tools.json + tool_defs.
        </p>
        <ul className="dash-list">
          {BRAIN_TOOLS.map((t) => (
            <li key={t.name}>
              <strong>{t.ar}</strong> · <code>{t.name}</code> — {t.desc}
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h2>Memory — ذاكرة رمالة</h2>
        <p className="dash-note">
          Facts the brain remembers about Karim (brain/memory.json). The brain's remember_fact /
          recall_facts tools read the same file. Never put keys, tokens or passwords here —
          they are rejected.
        </p>
        {facts.length > 0 ? (
          <ul className="dash-list">
            {facts.map((f, i) => (
              <li key={i} className="dash-fact-row">
                <span>{typeof f === 'string' ? f : f.text}</span>
                <button className="dash-btn dash-btn-small" onClick={() => deleteFact(i)}>🗑 Delete</button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="dash-note">No facts saved yet — لا توجد حقائق محفوظة بعد.</p>
        )}
        <div className="dash-row" style={{ marginTop: 12 }}>
          <input
            className="dash-input"
            value={newFact}
            onChange={(e) => setNewFact(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') addFact(); }}
            placeholder="حقيقة جديدة عن كريم… (max 500 chars)"
            maxLength={500}
            aria-label="New fact"
          />
          <button className="dash-btn dash-btn-gold" onClick={addFact}>+ Add fact</button>
        </div>
        {memoryMsg && <p className="dash-msg">{memoryMsg}</p>}
      </section>

      <section>
        <h2>Team — فريق رمالة</h2>
        <p className="dash-note">
          4 وكلاء يساعدون رمالة: شريف باحث، مازن مطوّر، مؤمن محتوى، أحمد دعم. اضغط على وكيل
          لتفعيله، أو غيّر اسمه من هنا. الأسماء تظهر أيضاً في غرفة VR.
        </p>
        {team.length > 0 ? (
          <ul className="dash-list">
            {team.map((a) => (
              <li key={a.id} className="dash-fact-row">
                <span>
                  <strong>{a.name_ar || a.name}</strong> ({a.name}) · {a.role_ar || a.role}
                  {a.id === activeAgent ? ' ★ نشط' : ''}
                  <br />
                  <span className="dash-note">{a.description_ar || a.description || ''}</span>
                </span>
                <span style={{ display: 'flex', gap: 6 }}>
                  {a.id !== activeAgent && (
                    <button className="dash-btn dash-btn-small" onClick={() => setActiveTeamAgent(a.id)}>تفعيل</button>
                  )}
                  <button className="dash-btn dash-btn-small" onClick={() => renameTeamAgent(a)}>✏️ اسم</button>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="dash-note">لا يوجد فريق بعد — لم يتم تحميل الوكلاء.</p>
        )}
        {teamMsg && <p className="dash-msg">{teamMsg}</p>}
      </section>

      <section>
        <h2>Versions — نسخ رمالة</h2>
        <p className="dash-note">
          نسخة احتياطية من كل ملفات رمالة قبل أي تحديث (آخر 10 نسخ + آخر نسخة سليمة).
          ملفات .env والذاكرة والمحادثات مستثناة — لا تُنسخ ولا تُسترجع أبداً.
        </p>
        {versions.length > 0 ? (
          <ul className="dash-list">
            {versions.map((v) => (
              <li key={v.id} className="dash-fact-row">
                <span>
                  <strong>{v.id}</strong> · {v.created || ''}
                  {v.id === lastGood ? ' ★ آخر نسخة سليمة' : ''}
                  {v.tag ? ' · ' + v.tag : ''}
                </span>
                <button className="dash-btn dash-btn-small" onClick={() => restoreVersion(v.id)}>↩️ استرجاع</button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="dash-note">لا توجد نسخ بعد — أول نسخة بتتاخد عند تشغيل ملف الإعداد.</p>
        )}
        {versionsMsg && <p className="dash-msg">{versionsMsg}</p>}
      </section>

      <section>
        <h2>Backup &amp; migration — النسخ الاحتياطي والترحيل</h2>
        <p className="dash-note">Backups are encrypted with a passphrase you set (never stored — lose it and the file cannot be opened). Backups never contain keys; migration files do (encrypted).</p>
        <div className="dash-row">
          <input className="dash-input" type="password" placeholder="Passphrase (8+ chars, never stored)" value={passphrase} onChange={(e) => setPassphrase(e.target.value)} autoComplete="off" />
          <button className="dash-btn dash-btn-gold" onClick={async () => { const d = await (await fetch('/api/backup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'backup', passphrase, to: 'local' }) })).json(); setBackupMsg(d.ok ? `Backup saved: ${d.file} (${d.files_backed_up} files)` : `Backup failed: ${d.error}`); setTimeout(loadAll, 500); }}>Backup now (local)</button>
          <button className="dash-btn" onClick={async () => { const d = await (await fetch('/api/backup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'backup', passphrase, to: 'drive' }) })).json(); setBackupMsg(d.ok ? `Backup saved + Drive: ${JSON.stringify(d.drive)}` : `Backup failed: ${d.error}`); }}>Backup to Drive</button>
          <button className="dash-btn" onClick={async () => { const d = await (await fetch('/api/migrate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'export', passphrase, includeKeys: true }) })).json(); setBackupMsg(d.ok ? `Migration file: ${d.file} — keys included, encrypted. Never share it.` : `Export failed: ${d.error}`); }}>Export migration (with keys)</button>
        </div>
        {backupMsg && <p className="dash-msg">{backupMsg}</p>}
        <ul className="dash-list">{(backups || []).map((b) => (<li key={b.file} className="dash-fact-row"><span>{b.file} — {Math.round(b.size_bytes / 1024)} KB</span><button className="dash-btn dash-btn-small" onClick={async () => { if (!window.confirm(`Restore ${b.file}? A pre-restore snapshot is taken first.`)) return; const d = await (await fetch('/api/backup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'restore', passphrase, file: b.file }) })).json(); setBackupMsg(d.ok ? `Restored ${d.count} files (snapshot: ${d.pre_restore_snapshot})` : `Restore failed: ${d.error}`); }}>Restore</button></li>))}</ul>
        <p className="dash-note">If the laptop dies: install Ramalah on a new machine, download the newest .zaky-backup from Google Drive, restore here — that is the recovery path.</p>
      </section>

      <section>
        <h2>Privacy — الخصوصية</h2>
        <p className="dash-note">Face data, voice and memory never leave this laptop. Encryption at rest is DPAPI on Windows (only your Windows account can decrypt).</p>
        <div className="dash-row">
          <button className="dash-btn" onClick={async () => { const f = window.prompt('Fact to forget (substring):'); if (!f) return; const d = await (await fetch('/api/privacy', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'forget', fact: f }) })).json(); alert(d.ok ? `Forgot ${d.removed} fact(s).` : `Failed: ${d.error}`); }}>Forget this…</button>
          <button className="dash-btn danger" onClick={async () => { if (!window.confirm('DELETE ALL user state (memory, history, lessons, team logs)? Code and vault snapshots are NOT touched. This cannot be undone without a backup.')) return; const d = await (await fetch('/api/privacy', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'delete-all', confirm: 'YES', passphrase }) })).json(); alert(d.ok ? `Deleted ${d.count} files.` : `Failed: ${d.error}`); }}>Delete everything…</button>
        </div>
      </section>

      <section>
        <h2>Phone companion (PWA) &amp; satellites — الهاتف والأجهزة الأخرى</h2>
        <p className="dash-note">Pair the phone PWA or another Ramalah machine with a one-time code. Same Wi-Fi only; codes expire (PWA 24 h, satellite 10 min).</p>
        <div className="dash-row">
          <button className="dash-btn" onClick={async () => { const d = await (await fetch('/api/pair', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'create', label: "Karim's phone" }) })).json(); setPairCode(d.ok ? d : null); }}>Pair phone (PWA)</button>
          <button className="dash-btn" onClick={async () => { const name = window.prompt('Satellite name:', 'Office laptop'); if (!name) return; const d = await (await fetch('/api/satellites', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'create-code', name }) })).json(); setSatCode(d.ok ? d : null); }}>Add satellite</button>
        </div>
        {pairCode && <p className="dash-msg">PWA code: <strong>{pairCode.code}</strong> (expires {new Date(pairCode.expires_at).toLocaleTimeString('en-GB')}) — open {pairCode.pairing_url} on the phone, then Add to Home screen.</p>}
        {satCode && <p className="dash-msg">Satellite code: <strong>{satCode.code}</strong> — on the other machine run: python brain/satellite.py join --main http://{'<MAIN-IP>'}:3000 --code {satCode.code}</p>}
        <ul className="dash-list">{(satellites || []).map((s) => (<li key={s.id} className="dash-fact-row"><span>{s.name} — {s.url} — {s.status || 'unknown'}</span><span><button className="dash-btn dash-btn-small" onClick={async () => { const d = await (await fetch('/api/satellites', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'status', id: s.id }) })).json(); alert(d.ok ? 'Online.' : `Offline: ${d.error}`); }}>Check</button> <button className="dash-btn dash-btn-small" onClick={async () => { await fetch('/api/satellites', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'remove', id: s.id }) }); setTimeout(loadAll, 500); }}>Remove</button></span></li>))}</ul>
      </section>

      <section>
        <h2>VR &amp; phone live screen — الواقع الافتراضي والهاتف</h2>
        {vrInfo ? (<div><p className="dash-note">VR room (opens in the browser — WebXR): <a href={vrInfo.local_url}>{vrInfo.local_url}</a><br />Quest on the same Wi-Fi: {vrInfo.lan_url} {vrInfo.qr_data_url ? '' : '(QR code is generated by the desktop app)'}</p><a className="dash-btn" href="/vr">🥽 Open VR room</a></div>) : (<p className="dash-note">VR info unavailable.</p>)}
        <h3>Phone live screen (scrcpy)</h3>
        <p className="dash-note">Live stills at ~2.5 fps from the scrcpy endpoint — NOT live video (the real-time view is the scrcpy window). Start it with phone-control/scrcpy-launcher.bat first.</p>
        <div className="dash-row">
          <button className="dash-btn dash-btn-small" onClick={async () => { const r = await fetch('/api/phone-stream'); if (r.ok) setPhoneLive({ mode: 'stream', src: '/api/phone-stream' }); else { const d = await (await fetch('/api/phone', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'screenshot' }) })).json(); setPhoneLive({ mode: 'poll', src: d.image || '' }); } }}>▶ Show phone screen</button>
          <button className="dash-btn dash-btn-small" onClick={() => setPhoneLive({ mode: 'off', src: '' })}>■ Stop</button>
          <span className="dash-note">Mode: {phoneLive.mode}{phoneLive.mode === 'poll' ? ' (screenshot polling — scrcpy stream not running)' : phoneLive.mode === 'stream' ? ' (scrcpy MJPEG stills)' : ''}</span>
        </div>
        {phoneLive.src && <img src={phoneLive.src} alt="Live phone screen" style={{ maxWidth: 320, border: '1px solid #1b4a5e', borderRadius: 8, marginTop: 8 }} />}
        <h3>Laptop screen mirror</h3>
        <p className="dash-note">Screenshot slideshow at ~2 fps — not video. One screenshot round-trip per frame.</p>
        <div className="dash-row"><button className="dash-btn dash-btn-small" onClick={() => setScreenOn((v) => !v)}>{screenOn ? '■ Stop mirror' : '▶ Start mirror'}</button></div>
        {screenOn && <ScreenMirror onFrame={setScreenImg} />}
        {screenImg && <img src={screenImg} alt="Laptop screen" style={{ maxWidth: '100%', border: '1px solid #1b4a5e', borderRadius: 8, marginTop: 8 }} />}
        <p className="dash-note">Gestures: {(gestures && gestures.map) ? Object.entries(gestures.map).map(([g, a]) => `${g}→${a}`).join(' · ') : 'defaults (open_palm→WAKE, pinch→CONFIRM, fist→STOP, point→NEXT, peace→NEXT + 7 new: thumbs up/down, swipes, flat hand, OK, rock-on — see /api/gestures).'} <span>— edit in /api/gestures or gestures/config.json, then restart the gestures loop.</span></p>
      </section>

      <section>
        <h2>Approvals — صندوق الموافقات</h2>
        <p className="dash-note">Requests that need your yes (sends, posts, deletes, self-upgrade changes). Payments are NEVER approvable. {approvalsMsg}</p>
        {(approvals || []).length === 0 && <p className="dash-note">No pending approvals.</p>}
        <ul className="dash-list">{(approvals || []).map((a) => (<li key={a.id} className="dash-fact-row"><span><strong>{a.title || a.id}</strong> · {a.kind || ''}<br /><small>{a.summary_ar || a.summary || ''}</small><br /><small>by {a.requested_by || ''} · expires {a.expires_at || ''}</small></span><span><button className="dash-btn dash-btn-small" onClick={async () => { await fetch('/api/approvals', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'approve', id: a.id }) }); setTimeout(loadAll, 500); }}>Approve</button> <button className="dash-btn dash-btn-small" onClick={async () => { const reason = window.prompt('Reason (optional):', ''); await fetch('/api/approvals', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'reject', id: a.id, reason: reason || '' }) }); setTimeout(loadAll, 500); }}>Reject</button></span></li>))}</ul>
      </section>

      <section>
        <h2>Live action feed — سجل الأفعال الحي</h2>
        <p className="dash-note">Every tool call, click, keystroke batch and file change, the second it happens. Secrets are redacted at emit time.</p>
        <pre className="dash-log" style={{ maxHeight: 220, overflowY: 'auto' }}>{(feed || []).slice(-50).map((e) => `${e.ts || ''} [${e.component || ''}] ${e.action || ''} — ${e.detail || ''}${e.ok === false ? ' (FAILED)' : ''}`).join('\n') || '(no events yet)'}</pre>
        <button className="dash-btn dash-btn-small" onClick={async () => { try { setFeed((await (await fetch('/api/action-feed?format=json&limit=50')).json()).events || []); } catch {} }}>↻ Refresh feed</button>
      </section>

      <section>
        <h2>Windows admin — إدارة ويندوز</h2>
        {admin && admin.windows === false ? (<p className="dash-note">Windows-only panel — this dashboard is not running on Windows right now.</p>) : admin ? (<div>
          <h3>Disks</h3><ul className="dash-list">{((admin.disks && admin.disks.disks) || []).map((d) => (<li key={d.drive} className="dash-fact-row"><span>Drive {d.drive}: — {d.free_gb} GB free of {d.total_gb} GB ({d.free_pct}%)</span></li>))}</ul>
          <h3>Network</h3><p className="dash-note">Internet reachable: {admin.network && admin.network.internet_reachable ? 'yes' : 'no'} — {(admin.network && (admin.network.adapters || []).map((a) => `${a.name}: ${a.status}`).join(' · ')) || ''}</p>
          <h3>Windows Update</h3><p className="dash-note">Last install: {(admin.updates && admin.updates.last_install) || (admin.updates && admin.updates.reason) || 'unknown'}</p>
          <h3>Startup apps</h3><p className="dash-note">{((admin.startup && admin.startup.apps) || []).map((a) => a.name).join(', ') || (admin.startup && admin.startup.reason) || 'none listed'}</p>
        </div>) : (<p className="dash-note">Loading admin data…</p>)}
      </section>

      <section>
        <h2>Self-Improvement Proposals — اقتراحات تطوير رمالة</h2>
        <p className="dash-note">
          كل ليلة 03:00 رمالة بيراجع نفسه وبيقترح 1–3 تحسينات. التغييرات الآمنة بتتطبق
          لوحدها بعد نسخة احتياطية وفحص؛ التغييرات الخطيرة بتستنى مراجعة كريم.
        </p>
        <div className="dash-row">
          <button className="dash-btn" onClick={toggleProposalsPaused}>
            {proposalsPaused ? 'استئناف ▶' : 'إيقاف مؤقت ⏸'}
          </button>
          {proposalsMsg && <span className="dash-msg">{proposalsMsg}</span>}
        </div>
        {proposals.length > 0 ? (
          <ul className="dash-list">
            {proposals.map((p) => (
              <li key={p.id} className="dash-fact-row">
                <span>
                  <strong>{p.title_ar || p.title}</strong>{' '}
                  <span className="dash-note">
                    [{p.status}] {p.created ? '· ' + p.created : ''}
                  </span>
                  <br />
                  <span>{p.description || ''}</span>
                  {p.files && p.files.length > 0 && (
                    <><br /><span className="dash-note">{p.files.join(', ')}</span></>
                  )}
                  {p.error && (
                    <><br /><span className="dash-note">خطأ: {p.error}</span></>
                  )}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="dash-note">لا توجد مقترحات بعد — بتظهر هنا بعد المراجعة الليلية 03:00.</p>
        )}
      </section>

      <section>
        <h2>Receptionist — سكرتير رمالة</h2>
        <p className="dash-note">
          Ramalah answers Karim&apos;s phone when he is away or busy, talks to the caller and takes a
          message. The phone must be connected to the laptop (USB or wireless ADB) and Phone Link
          audio active — without that, calls just ring normally.
          الموبايل لازم يكون متصل باللابتوب (USB أو ADB لاسلكي) وصوت Phone Link شغال — من غير كده
          المكالمات هترن عادي ومحدش هيرد.
        </p>
        {recep ? (
          <>
            <div className="dash-row">
              <span className={`dot ${recep.running === true ? 'dot-green' : 'dot-grey'}`} />
              <span className="dash-card-status">
                {recep.enabled ? 'مفعّل' : 'متوقف'} ·{' '}
                {recep.mode === 'all'
                  ? 'يرد على كل المكالمات'
                  : recep.mode === 'allowlist'
                    ? 'أرقام مسموح بها فقط'
                    : 'متوقف'}
                {' · '}
                {recep.running === true ? 'يعمل الآن' : 'متوقف'}
              </span>
              <button className="dash-btn" onClick={toggleRecep}>
                {recep.enabled ? '⏸ Disable — إيقاف' : '▶ Enable — تشغيل'}
              </button>
            </div>
            <div className="dash-row">
              <label className="dash-label">
                الوضع — Mode
                <select
                  className="dash-select"
                  value={recepMode}
                  onChange={(e) => setRecepMode(e.target.value)}
                >
                  <option value="all">يرد على كل المكالمات</option>
                  <option value="allowlist">أرقام مسموح بها فقط</option>
                  <option value="off">متوقف</option>
                </select>
              </label>
              <button className="dash-btn dash-btn-gold" onClick={saveRecepMode}>Save mode</button>
            </div>
            <div className="dash-row">
              <input
                className="dash-input"
                value={recepAllowlist}
                onChange={(e) => setRecepAllowlist(e.target.value)}
                placeholder="01xxxxxxxxx, 01xxxxxxxxx…"
                aria-label="Allowed numbers, comma separated"
              />
              <button className="dash-btn dash-btn-gold" onClick={saveRecepAllowlist}>
                Save allowlist — حفظ الأرقام
              </button>
            </div>
            <p className="dash-note">
              الأرقام مفصولة بفاصلة — comma-separated. Only used when the mode is
              &ldquo;أرقام مسموح بها فقط&rdquo;.
            </p>
            <div className="dash-row">
              <input
                className="dash-input"
                value={recepGreeting}
                onChange={(e) => setRecepGreeting(e.target.value)}
                placeholder="رسالة الترحيب اللي يسمعها المتصل…"
                maxLength={500}
                aria-label="Receptionist greeting"
              />
              <button className="dash-btn dash-btn-gold" onClick={saveRecepGreeting}>
                Save greeting — حفظ الترحيب
              </button>
            </div>
            <div className="dash-row">
              <button className="dash-btn" onClick={startRecep}>
                ▶ Start receptionist
              </button>
              <button className="dash-btn" onClick={loadRecep}>↻ Refresh</button>
            </div>
            {recepMsg && <p className="dash-msg">{recepMsg}</p>}
            <h2 style={{ marginTop: 18 }}>اتصل بحد — مكالمة صادرة</h2>
            <div className="dash-row">
              <input
                className="dash-input"
                value={callNumber}
                onChange={(e) => setCallNumber(e.target.value)}
                placeholder="الرقم — 01xxxxxxxxx"
                aria-label="Number to call"
              />
              <input
                className="dash-input"
                value={callPurpose}
                onChange={(e) => setCallPurpose(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') makeOutboundCall(); }}
                placeholder="الغرض من المكالمة…"
                maxLength={500}
                aria-label="Purpose of the call"
              />
              <button className="dash-btn dash-btn-gold" disabled={callBusy} onClick={makeOutboundCall}>
                📞 اتصل
              </button>
            </div>
            <p className="dash-note">
              المكالمة الصادرة بتطلع من رقم كريم نفسه، والطرف التاني بيسمع صوت صناعي متقدَّم على
              إنه رمالة، مساعد كريم، ولازم الموبايل يكون متصل باللابتوب زي المكالمات الواردة بالظبط.
            </p>
            {callMsg && <p className="dash-msg">{callMsg}</p>}
            <h2 style={{ marginTop: 18 }}>Last message received — آخر رسالة</h2>
            {recep.last_message ? (
              <ul className="dash-list">
                <li>
                  {recep.last_message.time ? <strong>{recep.last_message.time}</strong> : null}
                  {recep.last_message.caller ? ` · ${recep.last_message.caller}` : ''}
                  {recep.last_message.summary ? ` — ${recep.last_message.summary}` : ''}
                </li>
              </ul>
            ) : (
              <p className="dash-note">لا توجد رسائل بعد.</p>
            )}
          </>
        ) : (
          <p className="dash-note">Loading…</p>
        )}
      </section>

      <section>
        <h2>⚡ Setup All</h2>
        <p className="dash-note">
          Re-runs the full setup — registration and verification — via zaky-setup-all.bat.
          The files must already be copied to the laptop; this button only launches the script.
        </p>
        <div className="dash-row">
          <button className="dash-btn dash-btn-gold" disabled={setupBusy} onClick={setupAll}>
            ⚡ Setup All — re-run setup / registration / verification (files must already be copied)
          </button>
        </div>
        {setupMsg && <p className="dash-msg">{setupMsg}</p>}
      </section>

      <p className="footer-note">
        Ramalah Control Panel v4.0.0 · runs locally on your laptop · no accounts, no keys shown, no payments
      </p>
    </main>
  );
}
