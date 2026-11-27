'use client';

import { useEffect, useState } from 'react';

// Status readouts row: model, voice engine, phone link, clock, mode badge.
// Phone link is a placeholder until component 5 (phone control) exists:
// it reads NEXT_PUBLIC_PHONE_LINKED at build time, default 'off'.
//
// Hydration note: the clock and the voice-engine detection are client-only
// (server time != client time, and `window` does not exist on the server),
// so they render as placeholders until the component mounts. Rendering
// them during SSR caused the React hydration error badge.
export default function StatusBar({ mode, strings, lang }) {
  const [now, setNow] = useState(null);
  const [voiceEngine, setVoiceEngine] = useState(null);

  useEffect(() => {
    setNow(new Date());
    const t = setInterval(() => setNow(new Date()), 1000);
    setVoiceEngine(
      'SpeechRecognition' in window || 'webkitSpeechRecognition' in window
        ? 'Web Speech API'
        : 'Web Speech API (unavailable)',
    );
    return () => clearInterval(t);
  }, []);

  const clock = now
    ? now.toLocaleTimeString(lang === 'ar' ? 'ar-EG' : 'en-GB', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      })
    : '…';
  const date = now
    ? now.toLocaleDateString(lang === 'ar' ? 'ar-EG' : 'en-GB', {
        weekday: 'short',
        day: 'numeric',
        month: 'short',
      })
    : '…';
  const phoneLinked =
    typeof process !== 'undefined' &&
    process.env.NEXT_PUBLIC_PHONE_LINKED === 'true';
  const model = mode === 'live' ? 'Hermes (live)' : mode === 'demo' ? 'Hermes (mock)' : '…';

  const items = [
    { label: strings.model, value: model },
    { label: strings.voice, value: voiceEngine ?? '…' },
    {
      label: strings.phone,
      value: phoneLinked ? strings.phoneOn : strings.phoneOff,
    },
    { label: strings.time, value: `${date} · ${clock}` },
  ];

  return (
    <div className="status-bar" role="status">
      {items.map((it) => (
        <div className="status-item" key={it.label}>
          <span className="status-label">{it.label}</span>
          <span className="status-value">{it.value}</span>
        </div>
      ))}
      <div className={`mode-badge mode-${mode || 'unknown'}`}>
        {mode === 'live' ? strings.liveBadge : mode === 'demo' ? strings.demoBadge : '…'}
      </div>
    </div>
  );
}
