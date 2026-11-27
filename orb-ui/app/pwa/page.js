'use client';

// Ramalah phone companion PWA — Batch G #158.
// Served at /pwa from the laptop (http://<LAN-IP>:3000/pwa). No app store,
// no fees. One screen: a big orb, a big mic button, voice + text chat.
// Talks to the laptop's Ramalah over the same Wi-Fi. Every request carries
// the pairing code (x-zaky-pair-code) — the laptop validates it
// (lib/pair-auth.js) and rejects unpaired phones.
// Pairing: dashboard -> "Pair phone" -> QR code -> scan -> code lands in
// ?code= on first open and is saved in localStorage. No code, no chat.
// Offline: the service worker (public/pwa-sw.js) caches this shell, so
// the page opens without the laptop — but chat honestly says
// "laptop unreachable" until the laptop is back on the same Wi-Fi.
// Microphone: Web Speech API (ar-EG) when the browser has it; plain text
// input always works. HTTPS note: getUserMedia/SpeechRecognition need a
// secure context — http://<LAN-IP> is NOT secure, so on a phone the mic
// may be unavailable and text is the fallback. (Chrome treats localhost
// as secure; a LAN IP is not. A free Cloudflare Tunnel would fix this;
// that is a later step, not this batch.)
import { useCallback, useEffect, useRef, useState } from 'react';

function loadCode() {
  try {
    const q = new URLSearchParams(window.location.search).get('code');
    if (q) { localStorage.setItem('zaky-pair-code', q); return q; }
    return localStorage.getItem('zaky-pair-code') || '';
  } catch { return ''; }
}

export default function PwaPage() {
  const [code, setCode] = useState('');
  const [paired, setPaired] = useState(null); // null = checking
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [listening, setListening] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const recRef = useRef(null);

  useEffect(() => {
    const c = loadCode();
    setCode(c);
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/pwa-sw.js').catch(() => {});
    }
    if (!c) { setPaired(false); return; }
    fetch(`/api/pair?code=${encodeURIComponent(c)}`)
      .then((r) => r.json())
      .then((d) => setPaired(!!d.valid))
      .catch(() => setPaired(false));
  }, []);

  const send = useCallback(async (text) => {
    const clean = (text || '').trim();
    if (!clean || !code) return;
    setBusy(true); setError('');
    setMessages((m) => [...m, { from: 'you', text: clean }]);
    try {
      const r = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'x-zaky-pair-code': code },
        body: JSON.stringify({ message: clean }),
      });
      if (r.status === 401 || r.status === 403) {
        setError('Pairing rejected — generate a new code on the dashboard.');
        setPaired(false);
        return;
      }
      const d = await r.json();
      setMessages((m) => [...m, { from: 'zaky', text: d.reply || d.answer || '…' }]);
    } catch {
      setError('Laptop unreachable — same Wi-Fi? Is the laptop awake?');
    } finally { setBusy(false); }
  }, [code]);

  const toggleMic = () => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) { setError('Voice input is not supported in this browser — type instead.'); return; }
    if (listening) { try { recRef.current && recRef.current.stop(); } catch {} setListening(false); return; }
    try {
      const rec = new SR();
      rec.lang = 'ar-EG'; rec.interimResults = false; rec.maxAlternatives = 1;
      rec.onresult = (e) => { const t = e.results[0][0].transcript; if (t) send(t); };
      rec.onerror = () => setListening(false);
      rec.onend = () => setListening(false);
      recRef.current = rec; rec.start(); setListening(true); setError('');
    } catch { setError('Could not start the microphone.'); }
  };

  return (
    <main style={{ minHeight: '100dvh', background: '#050b12', color: '#eaf8ff', display: 'flex', flexDirection: 'column', alignItems: 'center', padding: '20px 16px 28px', fontFamily: 'system-ui, sans-serif' }}>
      <h1 style={{ fontSize: 26, margin: '8px 0 2px' }}>Ramalah <span style={{ color: '#e3a93e' }}>•</span> رمالة</h1>
      <p style={{ color: '#7fb6c9', margin: '0 0 18px', fontSize: 14 }}>Phone companion — same Wi-Fi as the laptop</p>
      {paired === false && (
        <div style={{ background: '#2a1503', border: '1px solid #ff9a3c', borderRadius: 12, padding: 16, maxWidth: 420, textAlign: 'center' }}>
          <strong>Not paired — غير مقترن</strong>
          <p style={{ fontSize: 14 }}>On the laptop dashboard, open “Pair phone”, scan the QR code, then reopen this page.</p>
        </div>
      )}
      {paired && (
        <>
          <div aria-hidden="true" style={{ width: 150, height: 150, borderRadius: '50%', background: 'radial-gradient(circle at 35% 35%, #9beaff, #00d4ff 45%, #034a63 100%)', boxShadow: listening ? '0 0 60px #00d4ff' : '0 0 30px rgba(0,212,255,.5)', marginBottom: 18, animation: listening ? 'none' : 'pulse 3s infinite' }} />
          <button onClick={toggleMic} disabled={busy} aria-pressed={listening}
            style={{ width: 96, height: 96, borderRadius: '50%', fontSize: 38, border: '2px solid #00d4ff', background: listening ? '#ff9a3c' : '#0a2531', color: '#fff', cursor: 'pointer' }}>
            {listening ? '■' : '🎙'}
          </button>
          <p style={{ minHeight: 22, color: listening ? '#ff9a3c' : '#7fb6c9', fontSize: 14 }}>
            {listening ? 'Listening… • أستمع…' : busy ? 'Thinking… • أفكّر…' : 'Tap the mic and talk — اضغط الميك وتكلم'}
          </p>
          <div style={{ width: '100%', maxWidth: 480, flex: 1, overflowY: 'auto', marginBottom: 12 }}>
            {messages.map((m, i) => (
              <div key={i} style={{ background: m.from === 'you' ? '#12303e' : '#0a2531', border: '1px solid #1b4a5e', borderRadius: 12, padding: '10px 12px', marginBottom: 8, textAlign: m.from === 'you' ? 'right' : 'left' }}>{m.text}</div>
            ))}
          </div>
          {error && <p style={{ color: '#ff8a7a', fontSize: 14 }}>{error}</p>}
          <form onSubmit={(e) => { e.preventDefault(); send(input); setInput(''); }} style={{ display: 'flex', width: '100%', maxWidth: 480, gap: 8 }}>
            <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="اكتب لرمالة…"
              style={{ flex: 1, padding: '14px', borderRadius: 12, border: '1px solid #1b4a5e', background: '#0a2531', color: '#fff', fontSize: 16 }} />
            <button type="submit" disabled={busy} style={{ padding: '0 20px', borderRadius: 12, border: 'none', background: '#ff9a3c', color: '#1a0d00', fontWeight: 700, fontSize: 16 }}>Send</button>
          </form>
        </>
      )}
      <style>{`@keyframes pulse { 0%,100% { box-shadow: 0 0 30px rgba(0,212,255,.45);} 50% { box-shadow: 0 0 55px rgba(0,212,255,.8);} }`}</style>
    </main>
  );
}
