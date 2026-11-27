// Mock responder — used when no brain backend is configured.
// Clearly labelled demo mode in the UI. No network, no keys, no cost.
// The real brain (component 1) replaces this via /api/chat or WebSocket
// (see PROTOCOL.md). Keep replies short and bilingual-aware.

const FALLBACKS_EN = [
  'Demo mode: I heard you. The brain backend is not connected yet, so this is a simulated reply.',
  'Demo mode: noted. Once the brain is live, I will answer for real — right now this is a local mock.',
  'Demo mode: understood. Try asking about the time, the weather, or saying hello.',
];

const FALLBACKS_AR = [
  'وضع تجريبي: سمعتك. الباك-إند (المخ) لسه متوصلش، فده رد محاكاة محلي.',
  'وضع تجريبي: تمام، سجلتها. لما المخ يشتغل هرد بجد — دلوقتي ده رد تجريبي.',
  'وضع تجريبي: فهمت. جرّب تسأل عن الوقت أو تقول أهلاً.',
];

function pick(arr) {
  return arr[Math.floor(Math.random() * arr.length)];
}

export function mockReply(text, lang = 'en') {
  const t = (text || '').toLowerCase();
  const ar = lang === 'ar';

  if (/hello|hi\b|أهلاً|اهلا|سلام|مرحبا/.test(t)) {
    return ar
      ? 'أهلاً يا كريم، أنا ذكي. جاهز أساعدك — ده لسه وضع تجريبي.'
      : 'Hello Karim, Ramalah here. Ready when you are — this is still demo mode.';
  }
  if (/time|الوقت|الساعة/.test(t)) {
    const now = new Date().toLocaleTimeString(ar ? 'ar-EG' : 'en-GB');
    return ar
      ? `الوقت دلوقتي ${now} (وضع تجريبي).`
      : `The time is ${now} (demo mode).`;
  }
  if (/who are you|انت مين|إنت مين|مين انت/.test(t)) {
    return ar
      ? 'أنا رمالة، مساعدك الذكي. شغال محلي على اللابتوب بتاعك، ولسه في الوضع التجريبي.'
      : 'I am Ramalah, your personal AI assistant, running locally on your laptop — still in demo mode.';
  }
  if (/thank|شكرا|شكراً/.test(t)) {
    return ar ? 'العفو يا كريم، أي وقت.' : 'Anytime, Karim.';
  }
  return pick(ar ? FALLBACKS_AR : FALLBACKS_EN);
}
