'use client';

import { useEffect, useState } from 'react';

// First-run keys wizard (v3 #46). Five steps + done:
// 1 welcome, 2 Gemini key, 3 Groq key (optional), 4 channels (optional),
// 5 voice test, 6 done. Every step explains WHY the key is needed and
// that it never leaves the machine. Keys are saved through the EXISTING
// /api/keys route (values never pass through /api/wizard). No step is
// mandatory except a brain key — without Gemini or Groq the assistant
// cannot answer, so the wizard offers Ollama (fully local, no key at
// all) as the zero-key fallback.

const KEY_LINKS = {
  google: 'https://aistudio.google.com/apikey',
  groq: 'https://console.groq.com/keys',
};

export default function Wizard() {
  const [data, setData] = useState(null);
  const [step, setStep] = useState(0);
  const [key, setKey] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const [useOllama, setUseOllama] = useState(false);

  useEffect(() => {
    fetch('/api/wizard').then((r) => r.json()).then(setData).catch(() => setData({ done: false, steps: [] }));
  }, []);

  if (!data) return <main><p>Loading wizard…</p></main>;
  if (data.done) {
    return (
      <main>
        <h1>Ramalah is ready — جاهز</h1>
        <p>The first-run wizard is done. <a href="/dashboard">Open the dashboard</a></p>
        <button onClick={async () => { await fetch('/api/wizard', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'reset' }) }); location.reload(); }}>Show the wizard again</button>
      </main>
    );
  }
  const steps = data.steps || [];
  const current = steps[step] || {};
  const ollama = data.ollama || {};

  async function saveKey(provider) {
    if (!key.trim()) { setMsg('Paste the key first — الصق المفتاح أولاً.'); return; }
    setBusy(true);
    setMsg('');
    try {
      const r = await fetch('/api/keys', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider, key: key.trim() }),
      });
      const d = await r.json();
      if (d.ok) { setMsg('Saved — the key works immediately, no restart. It never leaves this machine.'); setKey(''); }
      else setMsg(`Not saved: ${d.error || 'error'}`);
    } catch {
      setMsg('Not saved — could not reach the API.');
    }
    setBusy(false);
  }

  async function finish() {
    await fetch('/api/wizard', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'complete' }) });
    location.href = '/dashboard';
  }

  return (
    <main>
      <h1>Welcome to Ramalah — أهلاً بيك في رمالة</h1>
      <p>Step {step + 1} of {steps.length}: <strong>{current.title}</strong></p>
      <p>{current.why}</p>

      {current.id === 'gemini' && (
        <div>
          <p>Create a free key at <a href={KEY_LINKS.google} target="_blank" rel="noreferrer">Google AI Studio</a> (free, no payment card), then paste it here:</p>
          <input type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste your Gemini key" style={{ width: '100%' }} />
          <button disabled={busy} onClick={() => saveKey('google')}>Save Gemini key</button>
        </div>
      )}

      {current.id === 'groq' && (
        <div>
          <p>Optional — skip if you like. Free key at <a href={KEY_LINKS.groq} target="_blank" rel="noreferrer">Groq Console</a>:</p>
          <input type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste your Groq key (optional)" style={{ width: '100%' }} />
          <button disabled={busy} onClick={() => saveKey('groq')}>Save Groq key</button>
          <button onClick={() => setStep(step + 1)}>Skip — تخطي</button>
        </div>
      )}

      {current.id === 'channels' && (
        <div>
          <p>Telegram, Gmail, Facebook Page — all optional. Connect them later from the dashboard Keys section. Nothing is required here.</p>
          <button onClick={() => setStep(step + 1)}>Continue — متابعة</button>
        </div>
      )}

      {current.id === 'voice' && (
        <div>
          <p>Say “hello” to Ramalah and check you hear an answer. If there is no sound, check the mic/speakers in Windows Settings — the wizard cannot fix hardware.</p>
          <button onClick={() => setStep(step + 1)}>Voice works — الصوت شغال</button>
        </div>
      )}

      {current.id === 'done' && (
        <div>
          <p>No key at all? Ollama runs fully local models with no key: {ollama.available ? `Ollama is running (${(ollama.models || []).join(', ') || 'no models pulled yet'})` : 'Ollama is not running — install it free from ollama.com, then run: ollama pull qwen2.5:7b'}</p>
          <label><input type="checkbox" checked={useOllama} onChange={(e) => setUseOllama(e.target.checked)} /> Use Ollama (no key) as my brain</label>
          <br />
          <button onClick={finish}>Finish — open the orb</button>
        </div>
      )}

      {msg && <p>{msg}</p>}
      {step > 0 && current.id !== 'done' && <button onClick={() => setStep(step - 1)}>Back</button>}
      {current.id === 'welcome' && <button onClick={() => setStep(step + 1)}>Start — ابدأ</button>}
    </main>
  );
}
